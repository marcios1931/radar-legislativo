from fastapi import FastAPI, Query
from sqlalchemy import select, desc
from app.db import SessionLocal
from app.models import Document

app = FastAPI(title="Radar API")

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/search")
def search(
    q: str = Query("", description="palabra a buscar"),
    label: str = Query("", description="etiqueta exacta (ej. energia)"),
    limit: int = 20,
):
    db = SessionLocal()
    try:
        # Pedimos más de lo que vamos a devolver y filtramos en Python (MVP)
        stmt = select(Document).order_by(
            desc(Document.published_at.is_(None)),  # los que no tienen fecha al final
            desc(Document.published_at),
            desc(Document.id),
        ).limit(limit * 3)

        out = []
        qk = (q or "").strip().lower()
        ql = (label or "").strip().lower()

        for d in db.execute(stmt).scalars():
            # Filtro por etiqueta si viene label=
            if ql:
                ls = (d.labels or "")
                have_label = any(x.strip().lower() == ql for x in ls.split(",") if x)
                if not have_label:
                    continue
            # Filtro por palabra si viene q=
            if qk:
                hay_q = (qk in (d.title or "").lower()) or (qk in (d.text_content or "").lower())
                if not hay_q:
                    continue

            preview = (d.text_content or "")[:200]
            out.append({
                "id": d.id,
                "title": d.title,
                "url": d.url,
                "source": d.source,
                "published_at": d.published_at,
                "labels": d.labels,  # <-- AQUÍ incluimos labels
                "preview": preview + ("…" if d.text_content and len(d.text_content) > 200 else "")
            })

            if len(out) >= limit:
                break

        return {"results": out}
    finally:
        db.close()

@app.get("/docs/{doc_id}")
def get_doc(doc_id: int):
    db = SessionLocal()
    try:
        d = db.get(Document, doc_id)
        if not d:
            return {"error": "not found"}
        return {
            "id": d.id,
            "title": d.title,
            "url": d.url,
            "source": d.source,
            "published_at": d.published_at,
            "language": d.language,
            "labels": d.labels,  # <-- también en el detalle
            "text": (d.text_content or "")[:5000],
        }
    finally:
        db.close()
