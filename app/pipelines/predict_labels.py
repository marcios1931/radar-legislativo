import json
from joblib import load
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Document

def load_model():
    clf = load("models/ml_classifier.joblib")
    with open("models/ml_labels.json", "r", encoding="utf-8") as f:
        classes = json.load(f)["classes"]
    return clf, classes

def predict_texts(texts, clf, classes, threshold=0.35):
    # LogisticRegression da decision_function o predict_proba según configuración;
    # con OneVsRest + LogReg podemos usar predict_proba:
    try:
        proba = clf.predict_proba(texts)
    except Exception:
        # fallback: decision_function → lo pasamos por sigmoide aproximada
        import numpy as np
        scores = clf.decision_function(texts)
        proba = 1 / (1 + np.exp(-scores))
    out = []
    for row in proba:
        labs = [classes[j] for j, p in enumerate(row) if p >= threshold]
        if not labs:
            # coge la mejor, aunque sea menor al umbral
            j = int(row.argmax())
            labs = [classes[j]]
        out.append(labs)
    return out

def run(limit=300):
    clf, classes = load_model()
    s = SessionLocal()
    updated = 0
    try:
        stmt = select(Document).where(
            ((Document.ml_labels == None) | (Document.ml_labels == "")) &
            (Document.text_content != None) &
            (Document.text_content != "")
        ).limit(limit)
        docs = list(s.execute(stmt).scalars())
        print("Por predecir:", len(docs))
        if not docs:
            return
        texts = []
        for d in docs:
            t = (d.title or "") + " . " + (d.text_content or "")
            texts.append(t)
        preds = predict_texts(texts, clf, classes)
        for d, labs in zip(docs, preds):
            d.ml_labels = ",".join(sorted(set(labs)))
            s.add(d); updated += 1
            if updated % 50 == 0:
                s.commit(); print("Commit", updated)
        s.commit()
        print("Predicciones guardadas:", updated)
    finally:
        s.close()

if __name__ == "__main__":
    run()
