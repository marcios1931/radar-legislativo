import time
import httpx
from trafilatura import extract
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Document

HEADERS = {"User-Agent": "Mozilla/5.0 (RadarLegislativo/0.1)"}

def fetch_text(url: str) -> str:
    # Descarga y limpia el HTML -> texto plano
    with httpx.Client(timeout=30.0, follow_redirects=True, headers=HEADERS) as c:
        r = c.get(url)
        r.raise_for_status()
        html = r.text
    txt = extract(html, include_comments=False, include_links=False) or ""
    return txt.strip()

def run(limit: int = 200):
    s = SessionLocal()
    updated = 0
    try:
        # Selecciona documentos del BOE sin texto
        stmt = select(Document).where(
            (Document.source == "BOE") &
            ((Document.text_content == None) | (Document.text_content == ""))  # noqa
        ).limit(limit)
        docs = list(s.execute(stmt).scalars())
        print(f"Pendientes de texto: {len(docs)}")
        for i, d in enumerate(docs, 1):
            try:
                text = fetch_text(d.url)
                if not text:
                    print(f"[{i}/{len(docs)}] vacío → {d.url}")
                    continue
                d.text_content = text[:2_000_000]  # tope seguridad
                s.add(d)
                updated += 1
                if updated % 10 == 0:
                    s.commit()
                    print(f"Commit parcial ({updated})")
                time.sleep(0.5)  # cortesía
            except Exception as ex:
                print(f"[WARN] {d.url} -> {ex}")
        s.commit()
        print(f"Backfill completado. Actualizados: {updated}")
    finally:
        s.close()

if __name__ == "__main__":
    run(limit=200)  # ajusta el límite si quieres
