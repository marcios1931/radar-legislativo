from sqlalchemy import text
from app.db import engine

with engine.connect() as conn:
    conn.execute(text("""
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM information_schema.columns
                WHERE table_name = 'document' AND column_name = 'labels'
            ) THEN
                ALTER TABLE document ADD COLUMN labels TEXT;
            END IF;
        END$$;
    """))
print("Columna 'labels' lista")
