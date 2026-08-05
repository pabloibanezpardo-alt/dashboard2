"""
Dashboard KPI Contact Center - RRSS
Lee el CSV consolidado (con secciones apiladas) y muestra gráficos interactivos.

Ejecutar con:
    streamlit run app.py
"""

import re
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="KPI Contact Center - RRSS",
    page_icon="📊",
    layout="wide",
)

# ----------------------------------------------------------------------------
# 1. PARSER: el CSV tiene varias "tablas" apiladas verticalmente, cada una
#    con su propio encabezado de meses (ene-25, feb-25, ...) y separadas por
#    filas vacías. Esta función las detecta y devuelve un dict {seccion: df}
# ----------------------------------------------------------------------------

MONTH_RE = re.compile(r"^[a-zA-Z]{3}-\d{2}$")


@st.cache_data
def parse_kpi_csv(file) -> dict[str, pd.DataFrame]:
    df_raw = pd.read_csv(file, sep=";", encoding="latin-1", header=None, dtype=str)

    sections: dict[str, pd.DataFrame] = {}
    current_name = None
    current_cols: list[str] = []
    current_rows: list[tuple[str, list[str]]] = []

    def flush():
        nonlocal current_name, current_cols, current_rows
        if current_name and current_rows:
            data = {label: values[: len(current_cols)] for label, values in current_rows}
            df = pd.DataFrame(data, index=current_cols).T
            sections[current_name.strip()] = df
        current_name, current_cols, current_rows = None, [], []

    for _, row in df_raw.iterrows():
        vals = [str(v).strip() if pd.notna(v) else "" for v in row.tolist()]
        if not any(vals):
            flush()
            continue

        rest = vals[1:]
        is_header = bool(vals[0]) and any(MONTH_RE.match(v) for v in rest)

        if is_header:
            flush()
            current_name = vals[0]
            current_cols = [v for v in rest if MONTH_RE.match(v)]
        elif current_name is not None:
            label = vals[0]
            if not label:
                continue
            # Evita que etiquetas repetidas (ej. "Efectividad...") se pisen
            if any(l == label for l, _ in current_rows):
                prev_label = current_rows[-1][0] if current_rows else ""
                label = f"{prev_label} - {label}"
            current_rows.append((label, rest))

    flush()
    return sections


def clean_value(v):
    """Convierte strings tipo '28,3%' / 'NA' / '1234' a float."""
    if v is None:
        return np.nan
    v = str(v).strip()
    if v == "" or v.upper() == "NA":
        return np.nan
    v = v.replace("%%", "%")
    v = v.replace("%", "").replace(",", ".").strip()
    try:
        return float(v)
    except ValueError:
        return np.nan


def to_numeric_df(df: pd.DataFrame) -> pd.DataFrame:
    return df.map(clean_value) if hasattr(df, "map") else df.applymap(clean_value)


def is_percentage_section(raw_df: pd.DataFrame) -> bool:
    sample = raw_df.astype(str).values.flatten()
    pct_count = sum("%" in s for s in sample)
    return pct_count > len(sample) * 0.2


# ----------------------------------------------------------------------------
# 2. CARGA DE DATOS
# ----------------------------------------------------------------------------

st.title("📊 KPI Contact Center — RRSS")
st.caption("Consolidado 2024–2026")

import os

uploaded = st.sidebar.file_uploader("Cargar CSV", type=["csv"])
# En Colab con Drive montado, seteá la variable de entorno KPI_CSV_PATH
# apuntando al archivo dentro de /content/drive/MyDrive/...
DEFAULT_PATH = os.environ.get(
    "KPI_CSV_PATH", "Consolidado_KPI_CONTACT_CENTER_2024-2025-2026_RRSS_.csv"
)

source = uploaded if uploaded is not None else DEFAULT_PATH
try:
    sections = parse_kpi_csv(source)
except FileNotFoundError:
    st.warning("No se encontró el archivo por defecto. Cargá tu CSV en la barra lateral →")
    st.stop()

# Filtra secciones vacías (sin ningún dato numérico)
valid_sections = {}
for name, df in sections.items():
    numeric = to_numeric_df(df)
    if numeric.notna().any().any():
        valid_sections[name] = df

if not valid_sections:
    st.error("No se encontraron datos numéricos en el archivo.")
    st.stop()

# ----------------------------------------------------------------------------
# 3. SIDEBAR: selección de sección y meses
# ----------------------------------------------------------------------------

section_name = st.sidebar.selectbox("Sección / KPI", list(valid_sections.keys()))
raw_df = valid_sections[section_name]
is_pct = is_percentage_section(raw_df)
num_df = to_numeric_df(raw_df)

all_months = list(num_df.columns)
month_range = st.sidebar.select_slider(
    "Rango de meses",
    options=all_months,
    value=(all_months[0], all_months[-1]),
)
start_idx = all_months.index(month_range[0])
end_idx = all_months.index(month_range[1])
months = all_months[start_idx : end_idx + 1]

series_options = list(num_df.index)
selected_series = st.sidebar.multiselect(
    "Categorías a mostrar", series_options, default=series_options
)

plot_df = num_df.loc[selected_series, months] if selected_series else num_df.loc[:, months]

# ----------------------------------------------------------------------------
# 4. KPIs (último mes con datos)
# ----------------------------------------------------------------------------

last_col = None
for m in reversed(months):
    if plot_df[m].notna().any():
        last_col = m
        break

if last_col:
    st.subheader(f"Resumen — {last_col}")
    cols = st.columns(min(len(plot_df.index), 5) or 1)
    for i, label in enumerate(plot_df.index):
        val = plot_df.loc[label, last_col]
        display_val = "s/d" if pd.isna(val) else (f"{val:.1f}%" if is_pct else f"{val:,.0f}")
        with cols[i % len(cols)]:
            st.metric(label, display_val)

st.divider()

# ----------------------------------------------------------------------------
# 5. GRÁFICO DE EVOLUCIÓN
# ----------------------------------------------------------------------------

plot_long = (
    plot_df.reset_index()
    .melt(id_vars="index", var_name="Mes", value_name="Valor")
    .rename(columns={"index": "Categoría"})
)
plot_long["Mes"] = pd.Categorical(plot_long["Mes"], categories=months, ordered=True)

fig = px.line(
    plot_long,
    x="Mes",
    y="Valor",
    color="Categoría",
    markers=True,
    title=f"{section_name} — evolución mensual",
)
if is_pct:
    fig.update_yaxes(ticksuffix="%")
fig.update_layout(hovermode="x unified", legend_title_text="")
st.plotly_chart(fig, use_container_width=True)

# ----------------------------------------------------------------------------
# 6. TABLA + HEATMAP
# ----------------------------------------------------------------------------

tab1, tab2 = st.tabs(["📋 Tabla", "🔥 Heatmap"])

with tab1:
    fmt = "{:.1f}%" if is_pct else "{:,.0f}"
    st.dataframe(plot_df.style.format(fmt, na_rep="s/d"), use_container_width=True)

with tab2:
    heat = go.Figure(
        data=go.Heatmap(
            z=plot_df.values,
            x=plot_df.columns,
            y=plot_df.index,
            colorscale="RdYlGn",
            text=plot_df.round(1).values,
            texttemplate="%{text}",
            hoverongaps=False,
        )
    )
    heat.update_layout(title=f"{section_name} — heatmap", height=100 + 40 * len(plot_df.index))
    st.plotly_chart(heat, use_container_width=True)

st.sidebar.divider()
st.sidebar.caption("Secciones detectadas en el archivo:")
st.sidebar.write(", ".join(valid_sections.keys()))
