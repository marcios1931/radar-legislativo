from sqlalchemy import text
from app.db import SessionLocal

s = SessionLocal()
try:
    print("== Resumen general ==")
    row = s.execute(text("SELECT COUNT(*) FROM document")).scalar()
    print("Total documentos:", row)

    mn, mx = s.execute(text("SELECT MIN(published_at), MAX(published_at) FROM document")).one()
    print("Fecha mínima:", mn)
    print("Fecha máxima:", mx)

    print("\n== Últimos 30 días (conteo por día) ==")
    for d, n in s.execute(text("""
        SELECT DATE(published_at) AS dia, COUNT(*) AS n
        FROM document
        WHERE published_at IS NOT NULL
        GROUP BY dia
        ORDER BY dia DESC
        LIMIT 30
    """)).all():
        print(d, n)

    print("\n== Últimos 30 días con ML (conteo por día) ==")
    for d, n in s.execute(text("""
        SELECT DATE(published_at) AS dia, COUNT(*) AS n
        FROM document
        WHERE published_at IS NOT NULL
          AND ml_labels IS NOT NULL AND ml_labels <> ''
        GROUP BY dia
        ORDER BY dia DESC
        LIMIT 30
    """)).all():
        print(d, n)

    print("\n== Top 10 etiquetas ML ==")
    for lab, n in s.execute(text("""
        WITH tokens AS (
          SELECT TRIM(x) AS lab
          FROM document, LATERAL regexp_split_to_table(COALESCE(ml_labels,''), ',') AS x
          WHERE TRIM(x) <> ''
        )
        SELECT lab, COUNT(*) AS n
        FROM tokens
        GROUP BY lab
        ORDER BY n DESC
        LIMIT 10
    """)).all():
        print(lab, n)
finally:
    s.close()
