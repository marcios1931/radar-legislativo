import re
import unicodedata
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Document

# Mapa de temas -> lista de patrones (subcadenas). Ajusta/añade lo que necesites.
TOPICS = {
    "energia": [
        "energia", "eléctric", "electric", "renovable", "fotovolta", "eolica",
        "gas", "hidrogen", "nuclear", "tarifa", "peaje", "mercado electrico"
    ],
    "fiscalidad": [
        "impuesto", "tribut", "iva", "irpf", "sociedades", "tasas", "arancel", "fiscal"
    ],
    "salud": [
        "sanidad", "salud", "medicament", "farmaceut", "hospital", "epidemi", "oms"
    ],
    "digital": [
        "digital", "dato", "ciber", "ciberseguridad", "inteligencia artificial", "ia",
        "algoritmo", "plataforma", "internet", "telecomunicaciones", "5g", "blockchain"
    ],
    "laboral": [
        "laboral", "empleo", "contrato", "cotizacion", "seguridad social", "erte", "ere", "salario"
    ],
    "medioambiente": [
        "medio ambiente", "ambiental", "emision", "co2", "clima", "residuo", "agua", "biodiversidad"
    ],
    "educacion": [
        "educacion", "universidad", "escuela", "formacion", "fp", "docente", "alumn"
    ],
}

def normalize(s: str) -> str:
    if not s:
        return ""
    s = s.lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))  # quita acentos
    s = re.sub(r"\s+", " ", s).strip()
    return s

def detect_labels(title: str, text: str) -> list[str]:
    hay = set()
    nt = normalize(title) + " " + normalize(text)
    for topic, patterns in TOPICS.items():
        for p in patterns:
            if normalize(p) in nt:
                hay.add(topic)
                break
    return sorted(hay)

def run(limit: int = 500):
    s = SessionLocal()
    actualizados = 0
    try:
        # Clasifica solo los que no tienen labels (o están vacías)
        stmt = select(Document).where((Document.labels == None) | (Document.labels == " " ) | (Document.labels == ""))
        docs = list(s.execute(stmt).scalars())
        print(f"Por clasificar: {len(docs)}")
        for i, d in enumerate(docs, 1):
            labels = detect_labels(d.title or "", d.text_content or "")
            d.labels = ",".join(labels) if labels else ""
            s.add(d)
            if i % 50 == 0:
                s.commit()
                print(f"Commit parcial {i}")
                actualizados += 50
        s.commit()
        print(f"Clasificación completada.")
    finally:
        s.close()

if __name__ == "__main__":
    run()
