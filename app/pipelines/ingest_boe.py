import feedparser
import httpx
from trafilatura import extract
from langdetect import detect
from datetime import datetime
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Document

FEED = "https://www.boe.es/diario_boe/rss.php"

def fetch_html(url: str) -> str:
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        r = client.get(url)
        r.raise_for_status()
        return r.text

def parse_date(entry):
    if getattr(entry, "published_parsed", None):
        return datetime(*entry.published_parsed[:6])
    return None

def run_once():
    db = SessionLocal()
    nuevos = 0
    try:
        feed = feedparser.parse(FEED)
        print(f"Entradas RSS: {len(feed.entries)}")
        for e in feed.entries:
            url = e.link
            exists = db.execute(select(Document.id).where(Document.url == url)).first()
            if exists:
                continue
            try:
                html = fetch_html(url)
                text = extract(html, include_comments=False, include_links=False) or ""
                try:
                    lang = detect(text) if text else ""
                except Exception:
                    lang = ""
                doc = Document(
                    url=url,
                    source="BOE",
                    title=getattr(e, "title", None),
                    published_at=parse_date(e),
                    language=lang,
                    text_content=text[:2_000_000],
                )
                db.add(doc)
                nuevos += 1
                if nuevos % 5 == 0:
                    print(f"Añadidos {nuevos}…")
            except Exception as ex:
                print(f"[WARN] Fallo con {url}: {ex}")
        db.commit()
        print(f"Ingesta completada. Nuevos: {nuevos}")
    finally:
        db.close()
