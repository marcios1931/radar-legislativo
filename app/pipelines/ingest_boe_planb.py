import httpx, feedparser, html, re, time, unicodedata, json, os, argparse
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from trafilatura import extract
from joblib import load

from app.db import SessionLocal
from app.models import Document

# -------- Config --------
FEED = "https://www.boe.es/rss/boe.php"
HEADERS = {"User-Agent": "Mozilla/5.0 (RadarLegislativo/0.1)"}

# -------- Clasificación (keywords) --------
TOPICS = {
    "energia": ["energia","eléctric","electric","renovable","fotovolta","eolica","gas","hidrogen","nuclear","tarifa","peaje","mercado electrico"],
    "fiscalidad": ["impuesto","tribut","iva","irpf","sociedades","tasas","arancel","fiscal"],
    "salud": ["sanidad","salud","medicament","farmaceut","hospital","epidemi","oms"],
    "digital": ["digital","dato","ciber","ciberseguridad","inteligencia artificial","ia","algoritmo","plataforma","internet","telecomunicaciones","5g","blockchain"],
    "laboral": ["laboral","empleo","contrato","cotizacion","seguridad social","erte","ere","salario"],
    "medioambiente": ["medio ambiente","ambiental","emision","co2","clima","residuo","agua","biodiversidad"],
    "educacion": ["educacion","universidad","escuela","formacion","fp","docente","alumn"],
}

def _normalize(s: str) -> str:
    if not s:
        return ""
    s = s.lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s).strip()

def detect_labels(title: str, text: str) -> list[str]:
    hay = set()
    nt = _normalize(title) + " " + _normalize(text)
    for topic, patterns in TOPICS.items():
        for p in patterns:
            if _normalize(p) in nt:
                hay.add(topic)
                break
    return sorted(hay)

# -------- ML helpers (modelo entrenado) --------
_ML = None  # cache del modelo por ejecución

def ml_load():
    """Carga el clasificador entrenado y sus clases, una sola vez por ejecución."""
    global _ML
    if _ML is not None:
        return _ML
    try:
        clf = load("models/ml_classifier.joblib")
        with open("models/ml_labels.json", "r", encoding="utf-8") as f:
            classes = json.load(f)["classes"]
        _ML = (clf, classes)
    except Exception as ex:
        print(f"[WARN] ML no disponible: {ex}")
        _ML = None
    return _ML

def ml_predict_labels(title: str, text: str, threshold: float = 0.35) -> str:
    """Devuelve etiquetas ML separadas por comas (o vacío si no hay modelo)."""
    ml = ml_load()
    if ml is None:
        return ""
    clf, classes = ml
    sample = [(title or "") + " . " + (text or "")]
    try:
        proba = clf.predict_proba(sample)[0]
    except Exception:
        # Fallback a decision_function + sigmoide
        import numpy as np
        scores = clf.decision_function(sample)[0]
        proba = 1 / (1 + np.exp(-scores))
    labs = [classes[j] for j, p in enumerate(proba) if p >= threshold]
    if not labs:
        # asegúrate de devolver al menos la mejor
        import numpy as np
        labs = [classes[int(np.argmax(proba))]]
    return ",".join(sorted(set(labs)))

# -------- Feed & extracción --------
def parse_date(entry):
    if getattr(entry, "published_parsed", None):
        return datetime(*entry.published_parsed[:6])
    return None

def fetch_feed():
    with httpx.Client(timeout=30.0, follow_redirects=True, headers=HEADERS) as c:
        r = c.get(FEED)
        r.raise_for_status()
        f = feedparser.parse(r.content)
        if len(f.entries) > 0 and not getattr(f, "bozo", 0):
            return f
        # fallback: desescapar entidades
        txt = html.unescape(r.text)
        txt = re.sub(r"&[A-Za-z0-9#]+;", " ", txt)
        return feedparser.parse(txt.encode("utf-8"))

def fetch_text(url: str) -> str:
    with httpx.Client(timeout=30.0, follow_redirects=True, headers=HEADERS) as c:
        r = c.get(url)
        r.raise_for_status()
        html_page = r.text
    text = extract(html_page, include_comments=False, include_links=False) or ""
    return text.strip()

def fetch_text_with_client(c: httpx.Client, url: str) -> str:
    r = c.get(url)
    r.raise_for_status()
    html_page = r.text
    text = extract(html_page, include_comments=False, include_links=False) or ""
    return text.strip()


# -------- Main --------
STATE_DIR = "state"
LAST_RUN_FILE = os.path.join(STATE_DIR, "last_ingest.txt")

def ensure_state_dir():
    os.makedirs(STATE_DIR, exist_ok=True)

def save_last_run(ts: datetime):
    ensure_state_dir()
    with open(LAST_RUN_FILE, "w", encoding="utf-8") as f:
        f.write(ts.strftime("%Y-%m-%dT%H:%M:%S"))

def load_last_run():
    try:
        with open(LAST_RUN_FILE, "r", encoding="utf-8") as f:
            return datetime.fromisoformat(f.read().strip())
    except Exception:
        return None

def compute_cutoff(args):
    """
    Prioridad: --since > --days > --from-last-run
    Devuelve datetime (UTC naive) o None.
    """
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if getattr(args, "since", None):
        try:
            return datetime.fromisoformat(args.since)  # YYYY-MM-DD
        except Exception:
            print(f"[WARN] Formato --since inválido: {args.since} (usa YYYY-MM-DD)")
    if getattr(args, "days", None):
        if args.days and args.days > 0:
            return now - timedelta(days=args.days)
    if getattr(args, "from_last_run", False):
        return load_last_run()
    return None

def is_recent_enough(entry_dt, cutoff):
    if cutoff is None:
        return True
    if entry_dt is None:
        return False  # descarta sin fecha si filtramos
    return entry_dt >= cutoff


def run_once(args=None):
    db = SessionLocal()
    nuevos = 0
    con_texto = 0
    try:
        feed = fetch_feed()
        print(f"Entradas RSS: {len(feed.entries)}  bozo={getattr(feed,'bozo',None)}")
        if getattr(feed, "bozo_exception", None):
            print("bozo_exception:", feed.bozo_exception)

        cutoff = compute_cutoff(args)
        if cutoff:
            print(f"Filtrando desde: {cutoff.isoformat()}")

        # Filtra por fecha y recolecta URLs candidatas
        filtered_entries, feed_urls = [], []
        for e in feed.entries:
            pub = parse_date(e)
            if not is_recent_enough(pub, cutoff):
                continue
            url = getattr(e, "link", None)
            if url:
                filtered_entries.append(e)
                feed_urls.append(url)

        if not filtered_entries:
            print("No hay entradas tras aplicar el filtro.")
            return

        # URLs ya existentes en BD (una sola query)
        existing_rows = db.execute(
            select(Document.url).where(Document.url.in_(feed_urls))
        ).all()
        existing = set(r[0] for r in existing_rows)
        print(f"Ya en BD (en rango): {len(existing)}")

        # Un único cliente HTTP para todo
        with httpx.Client(timeout=30.0, follow_redirects=True, headers=HEADERS) as c:
            for e in filtered_entries:
                url = getattr(e, "link", None)
                if not url or url in existing:
                    continue

                # Texto completo
                text_content = ""
                try:
                    text_content = fetch_text_with_client(c, url)
                    if text_content:
                        con_texto += 1
                except Exception as ex:
                    print(f"[WARN] texto {url} -> {ex}")

                title = getattr(e, "title", None) or ""
                labels = detect_labels(title, text_content or "")
                ml_labels = ml_predict_labels(title, text_content or "")

                doc = Document(
                    url=url,
                    source="BOE",
                    title=title,
                    published_at=parse_date(e),
                    language="es",
                    text_content=text_content[:2_000_000] if text_content else "",
                    labels=",".join(labels),
                    ml_labels=ml_labels
                )
                db.add(doc)
                nuevos += 1

                if nuevos % 50 == 0:
                    db.commit()
                    print(f"Commit parcial. Nuevos={nuevos}, con_texto={con_texto}")

        db.commit()
        print(f"Ingesta completada. Nuevos: {nuevos}, con texto: {con_texto}")

        # Guarda marca de última ejecución si procede
        if args and getattr(args, "from_last_run", False):
            save_last_run(datetime.utcnow())
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingesta BOE con filtro por fecha")
    parser.add_argument("--since", type=str, default=None, help="YYYY-MM-DD (incluido)")
    parser.add_argument("--days", type=int, default=None, help="Últimos N días")
    parser.add_argument("--from-last-run", action="store_true", help="Usar marca de última ejecución")
    args = parser.parse_args()
    run_once(args)