from sqlalchemy import Column, BigInteger, Text, TIMESTAMP
from sqlalchemy.sql import func, text
from app.db import Base, engine

class Document(Base):
    __tablename__ = "document"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    url = Column(Text, nullable=False, unique=True)
    source = Column(Text, nullable=False)
    title = Column(Text)
    published_at = Column(TIMESTAMP(timezone=False))
    retrieved_at = Column(TIMESTAMP(timezone=False), server_default=func.now())
    language = Column(Text)
    labels = Column(Text)  # etiquetas separadas por comas, p.ej. "energia,fiscalidad"
    text_content = Column(Text)
    ml_labels = Column(Text)

def init_db():
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
    Base.metadata.create_all(bind=engine)