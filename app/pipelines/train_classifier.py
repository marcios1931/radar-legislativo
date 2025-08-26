import re, unicodedata, json, os
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import MultiLabelBinarizer
from sklearn.linear_model import LogisticRegression
from sklearn.multiclass import OneVsRestClassifier
from sklearn.model_selection import cross_val_score
from sklearn.pipeline import Pipeline
import os, json, re, unicodedata
import numpy as np
from joblib import dump
from sqlalchemy import select

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import MultiLabelBinarizer
from sklearn.linear_model import LogisticRegression
from sklearn.multiclass import OneVsRestClassifier
from sklearn.pipeline import Pipeline
from sklearn.model_selection import cross_val_score

from app.db import SessionLocal
from app.models import Document

# Stopwords en castellano (lista mínima)
SPANISH_STOPWORDS = [
    "de","la","que","el","en","y","a","los","del","se","las","por","un","para","con",
    "no","una","su","al","lo","como","más","pero","sus","le","ya","o","este","sí",
    "porque","esta","entre","cuando","muy","sin","sobre","también","me","hasta",
    "hay","donde","quien","desde","todo","nos","durante","todos","uno","les",
    "ni","contra","otros","ese","eso","ante","ellos","e","esto","mí","antes",
    "algunos","qué","unos","yo","otro","otras","otra","él","tanto","esa","estos",
    "mucho","quienes","nada","muchos","cual","poco","ella","estar","estas",
    "algunas","algo","nosotros","mi","mis","tú","te","ti","tu","tus","ellas",
    "nosotras","vosostros","vosostras","os","mío","mía","míos","mías","tuyo",
    "tuya","tuyos","tuyas","suyo","suya","suyos","suyas","nuestro","nuestra",
    "nuestros","nuestras","vuestro","vuestra","vuestros","vuestras","esos",
    "esas","estoy","estás","está","estamos","estáis","están","esté","estés",
    "estemos","estéis","estén","estaré","estarás","estará","estaremos",
    "estaréis","estarán","estaría","estarías","estaríamos","estaríais",
    "estarían","estaba","estabas","estábamos","estabais","estaban","estuve",
    "estuviste","estuvo","estuvimos","estuvisteis","estuvieron"
]

# Etiquetas del sistema (mismas familias que las reglas)
ALL_LABELS = ["energia","fiscalidad","salud","digital","laboral","medioambiente","educacion"]

def normalize(s: str) -> str:
    if not s: 
        return ""
    s = s.lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s).strip()

def load_training_data(min_len=200):
    s = SessionLocal()
    try:
        docs = list(s.execute(select(Document).where(Document.text_content != None)).scalars())
        X, Y = [], []
        for d in docs:
            labs = (d.labels or "").strip()
            if not labs:
                continue
            labs_list = [x.strip() for x in labs.split(",") if x.strip() in ALL_LABELS]
            if not labs_list:
                continue
            text = (d.title or "") + " . " + (d.text_content or "")
            text = normalize(text)
            if len(text) < min_len:
                continue
            X.append(text)
            Y.append(labs_list)
        return X, Y
    finally:
        s.close()

def main():
    X, Y = load_training_data()
    if not X:
        print("No hay datos de entrenamiento suficientes.")
        return

    print(f"Muestras: {len(X)}")
    mlb = MultiLabelBinarizer(classes=ALL_LABELS)
    Y_bin = mlb.fit_transform(Y)

    # Pipeline: TF-IDF (con stopwords ES) + One-vs-Rest(LogReg)
    clf = Pipeline([
        ("tfidf", TfidfVectorizer(
            stop_words=SPANISH_STOPWORDS, 
            max_df=0.9, min_df=2, ngram_range=(1,2)
        )),
        ("ovr", OneVsRestClassifier(LogisticRegression(max_iter=1000), n_jobs=-1))
    ])

    # Validación rápida (f1_micro)
    try:
        scores = cross_val_score(clf, X, Y_bin, cv=3, scoring="f1_micro")
        print("CV f1_micro:", np.round(scores, 3), "→ media:", round(scores.mean(), 3))
    except Exception as ex:
        print("[WARN] cross_val_score:", ex)

    # Entrena con todo
    clf.fit(X, Y_bin)

    # Guarda modelo y clases
    os.makedirs("models", exist_ok=True)
    dump(clf, "models/ml_classifier.joblib")
    with open("models/ml_labels.json", "w", encoding="utf-8") as f:
        json.dump({"classes": mlb.classes_.tolist()}, f, ensure_ascii=False)
    print("Modelo guardado en models/ml_classifier.joblib")

if __name__ == "__main__":
    main()

