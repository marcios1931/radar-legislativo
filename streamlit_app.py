import os
from datetime import datetime, timedelta, date
from typing import Optional, List

import pandas as pd
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

import streamlit as st
import altair as alt

# -----------------------------------
# Config / conexión
# -----------------------------------
load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg2://radar:radarpass@localhost:5432/radar")
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

st.set_page_config(page_title="Radar Legislativo", page_icon="📜", layout="wide")

# -----------------------------------
# Utilidades
# -----------------------------------
@st.cache_data(ttl=60)
def get_sources() -> List[str]:
    q = text("SELECT DISTINCT source FROM document ORDER BY 1;")
    with engine.begin() as conn:
        rows = conn.execute(q).fetchall()
    return [r[0] for r in rows if r[0]]

@st.cache_data(ttl=60)
def get_date_bounds():
    q = text("SELECT min(published_at), max(published_at) FROM document WHERE published_at IS NOT NULL;")
    with engine.begin() as conn:
        mn, mx = conn.execute(q).fetchone()
    return mn.date() if mn else None, mx.date() if mx else None

def _labels_to_list(s: Optional[str]) -> List[str]:
    if not s: return []
    return [x.strip() for x in s.split(",") if x.strip()]

def _like_param(s: str) -> str:
    return f"%{s.lower()}%"

@st.cache_data(ttl=60, show_spinner=False)
def fetch_data(
    dt_from: Optional[date],
    dt_to: Optional[date],
    source: Optional[str],
    label: Optional[str],
    ml_label: Optional[str],
    q: str,
    limit: int,
):
    where = []
    params = {}

    if dt_from:
        where.append("published_at >= :dt_from")
        params["dt_from"] = datetime.combine(dt_from, datetime.min.time())
    if dt_to:
        where.append("published_at < :dt_to")
        params["dt_to"] = datetime.combine(dt_to + timedelta(days=1), datetime.min.time())

    if source:
        where.append("source = :source")
        params["source"] = source

    if label:
        where.append("(labels IS NOT NULL AND (','||labels||',') ILIKE :label_pat)")
        params["label_pat"] = f"%,{label.lower()},%"

    if ml_label:
        where.append("(ml_labels IS NOT NULL AND (','||ml_labels||',') ILIKE :ml_label_pat)")
        params["ml_label_pat"] = f"%,{ml_label.lower()},%"

    if q.strip():
        where.append("(LOWER(title) LIKE :q OR LOWER(text_content) LIKE :q)")
        params["q"] = _like_param(q.strip())

    where_sql = " WHERE " + " AND ".join(where) if where else ""
    sql = f"""
        SELECT id, title, url, source, published_at, labels, ml_labels,
               LEFT(text_content, 800) AS preview
        FROM document
        {where_sql}
        ORDER BY COALESCE(published_at, '1900-01-01') DESC, id DESC
        LIMIT :limit
    """
    params["limit"] = limit

    with engine.begin() as conn:
        df = pd.read_sql(text(sql), conn, params=params)

    df["labels_list"] = df["labels"].apply(_labels_to_list)
    df["ml_labels_list"] = df["ml_labels"].apply(_labels_to_list)
    return df

def explode_counts(df: pd.DataFrame, column: str) -> pd.DataFrame:
    """Cuenta apariciones de etiquetas (labels o ml_labels)."""
    if df.empty or column not in df:
        return pd.DataFrame(columns=["tag", "count"])
    rows = []
    for arr in df[column]:
        for x in (arr or []):
            rows.append(x)
    if not rows:
        return pd.DataFrame(columns=["tag", "count"])
    s = pd.Series(rows).value_counts().reset_index()
    s.columns = ["tag", "count"]
    return s

def time_series(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty or "published_at" not in df:
        return pd.DataFrame(columns=["date", "n"])
    s = df.copy()
    s = s[s["published_at"].notna()]
    if s.empty:
        return pd.DataFrame(columns=["date", "n"])
    s["date"] = pd.to_datetime(s["published_at"]).dt.date
    return s.groupby("date").size().reset_index(name="n").sort_values("date")

def chipify(arr: List[str], bg="#eef6ff", fg="#1f4b99"):
    if not arr: return ""
    return " ".join([
        f"<span style='background:{bg}; color:{fg}; padding:2px 6px; border-radius:10px; font-size:12px; margin-right:4px'>{x}</span>"
        for x in arr
    ])

# -----------------------------------
# Sidebar (filtros)
# -----------------------------------
st.sidebar.header("Filtros")

min_dt, max_dt = get_date_bounds()

# Si no hay fechas en BD, desactiva los date_input
if not min_dt or not max_dt or min_dt > max_dt:
    date_from = None
    date_to = None
    st.sidebar.info("No hay fechas publicadas en la base de datos todavía.")
else:
    # Por defecto, últimos 7 días desde max_dt; clamp dentro del rango real
    default_from = max(min_dt, max_dt - timedelta(days=7))
    if default_from < min_dt:
        default_from = min_dt
    if default_from > max_dt:
        default_from = max_dt

    date_from = st.sidebar.date_input(
        "Desde",
        value=default_from,
        min_value=min_dt,
        max_value=max_dt,
    )
    date_to = st.sidebar.date_input(
        "Hasta",
        value=max_dt,
        min_value=min_dt,
        max_value=max_dt,
    )
    if date_from > date_to:
        st.sidebar.warning("La fecha 'Desde' es posterior a 'Hasta'. Ajustando…")
        date_from, date_to = date_to, date_from

sources = ["(cualquiera)"] + get_sources()
source  = st.sidebar.selectbox("Fuente", sources, index=0)
source  = None if source == "(cualquiera)" else source

label    = st.sidebar.text_input("Label (reglas) p.ej. energia", value="")
label    = label.strip() or None
ml_label = st.sidebar.text_input("ML Label p.ej. energia", value="")
ml_label = ml_label.strip() or None

q = st.sidebar.text_input("Buscar texto (título/contenido)", value="")
limit = st.sidebar.slider("Límite", min_value=20, max_value=1000, value=200, step=20)

# -----------------------------------
# Datos
# -----------------------------------
st.title("📜 Radar Legislativo — Dashboard")
df = fetch_data(date_from, date_to, source, label, ml_label, q, limit)

st.caption(f"{len(df)} resultados (máx {limit})")

# -----------------------------------
# KPIs
# -----------------------------------
kpi1, kpi2, kpi3 = st.columns(3)
kpi1.metric("Documentos", len(df))
kpi2.metric("Con labels", int((df["labels"].fillna("") != "").sum()))
kpi3.metric("Con ml_labels", int((df["ml_labels"].fillna("") != "").sum()))

# -----------------------------------
# Gráficas
# -----------------------------------
left, right = st.columns((1,1))

with left:
    st.subheader("Etiquetas (reglas)")
    cnt = explode_counts(df[["labels_list"]].rename(columns={"labels_list":"labels_list"}), "labels_list")
    if not cnt.empty:
        chart = alt.Chart(cnt).mark_bar().encode(
            x=alt.X("count:Q", title="Número de docs"),
            y=alt.Y("tag:N", sort="-x", title="Etiqueta")
        )
        st.altair_chart(chart, use_container_width=True)
    else:
        st.info("No hay etiquetas por reglas en el conjunto filtrado.")

with right:
    st.subheader("Etiquetas (ML)")
    cnt_ml = explode_counts(df[["ml_labels_list"]].rename(columns={"ml_labels_list":"ml_labels_list"}), "ml_labels_list")
    if not cnt_ml.empty:
        chart2 = alt.Chart(cnt_ml).mark_bar().encode(
            x=alt.X("count:Q", title="Número de docs"),
            y=alt.Y("tag:N", sort="-x", title="Etiqueta (ML)")
        )
        st.altair_chart(chart2, use_container_width=True)
    else:
        st.info("No hay etiquetas ML en el conjunto filtrado.")

st.subheader("Serie temporal (por día)")
ts = time_series(df)
if not ts.empty:
    line = alt.Chart(ts).mark_line(point=True).encode(
        x=alt.X("date:T", title="Fecha"),
        y=alt.Y("n:Q", title="Documentos")
    )
    st.altair_chart(line, use_container_width=True)
else:
    st.info("No hay fechas publicadas en el rango/consulta actual.")

# -----------------------------------
# Tabla
# -----------------------------------
st.subheader("Resultados")
if df.empty:
    st.warning("Sin resultados para los filtros actuales.")
else:
    show_cols = ["id","published_at","source","title","url","labels_list","ml_labels_list","preview"]
    view = df[show_cols].copy()
    view = view.rename(columns={
        "labels_list":"labels",
        "ml_labels_list":"ml_labels",
        "preview":"extracto"
    })

    st.write(
        view.to_html(
            escape=False,
            formatters={
                "labels":   lambda x: chipify(x, "#ecfdf5", "#065f46"),   # verde
                "ml_labels":lambda x: chipify(x, "#eef2ff", "#3730a3"),   # violeta
                "url":      lambda u: f'<a href="{u}" target="_blank">Abrir</a>' if u else "",
            },
            index=False
        ),
        unsafe_allow_html=True
    )

# -----------------------------------
# Detalle y export
# -----------------------------------
with st.expander("🔎 Ver detalle por ID"):
    sel_id = st.number_input("ID de documento", min_value=0, step=1)
    if st.button("Cargar detalle"):
        with engine.begin() as conn:
            row = conn.execute(text("SELECT * FROM document WHERE id=:id"), {"id": int(sel_id)}).mappings().fetchone()
        if not row:
            st.error("No existe ese ID")
        else:
            st.json(dict(row))

st.download_button(
    "⬇️ Exportar resultados a CSV",
    data=df.to_csv(index=False).encode("utf-8"),
    file_name="radar_export.csv",
    mime="text/csv"
)
