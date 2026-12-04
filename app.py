from __future__ import annotations

import os
import re
import unicodedata
from io import BytesIO
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from sqlalchemy import create_engine, text


st.set_page_config(
    page_title="Dashboard bénéficiaires | E‑Voucher",
    layout="wide",
    initial_sidebar_state="expanded",
)

COLORS = {
    "navy": "#123047",
    "green": "#1F7A5A",
    "lime": "#80B918",
    "orange": "#F4A261",
    "red": "#D95D39",
    "cream": "#F7F5EF",
    "ink": "#24343D",
    "muted": "#6B7C85",
    "white": "#FFFFFF",
}
PALETTE = [COLORS["green"], COLORS["orange"], "#4F86C6", COLORS["lime"], "#9B5DE5", "#00A6A6"]

# Colonne de la base Neon qui identifie le projet (124, 138cha, ...)
PROJECT_DB_COLUMN = "project_code"
ALL_PROJECTS = "Tous les projets"

st.markdown(
    f"""
    <style>
      .stApp {{ background: linear-gradient(180deg, #F7F5EF 0%, #FFFFFF 44%); color: {COLORS['ink']}; }}
      [data-testid="stSidebar"] {{ background: {COLORS['navy']}; }}
      [data-testid="stSidebar"] * {{ color: white; }}
      [data-testid="stSidebar"] .stSelectbox div[data-baseweb="select"] > div,
      [data-testid="stSidebar"] .stMultiSelect div[data-baseweb="select"] > div,
      [data-testid="stSidebar"] .stDateInput div[data-baseweb="input"] > div {{ background: rgba(255,255,255,.10); }}
      .hero {{
        padding: 1.25rem 1.5rem; border-radius: 18px;
        background: linear-gradient(120deg, {COLORS['navy']} 0%, {COLORS['green']} 72%, #2A9D8F 100%);
        color: white; box-shadow: 0 12px 35px rgba(18,48,71,.18); margin-bottom: 1rem;
      }}
      .hero h1 {{ margin: 0; font-size: 2rem; line-height: 1.15; color: white; }}
      .hero p {{ margin: .5rem 0 0; opacity: .90; }}
      .section-kicker {{ color: {COLORS['green']}; font-weight: 800; text-transform: uppercase; letter-spacing: .08em; font-size: .78rem; }}
      div[data-testid="stMetric"] {{ background: white; border: 1px solid #E5E9E7; padding: .9rem 1rem; border-radius: 14px; box-shadow: 0 5px 18px rgba(24,55,72,.06); }}
      div[data-testid="stMetricLabel"] {{ color: {COLORS['muted']}; }}
      .quality-good {{ padding:.8rem 1rem; border-left:5px solid {COLORS['green']}; background:#EDF8F3; border-radius:10px; }}
      .quality-warn {{ padding:.8rem 1rem; border-left:5px solid {COLORS['orange']}; background:#FFF5E8; border-radius:10px; }}
      .small-note {{ color: {COLORS['muted']}; font-size:.88rem; }}
      .block-container {{ padding-top: 1.3rem; padding-bottom: 2.5rem; }}
      [data-testid="stDataFrame"] {{ border: 1px solid #E3E8E6; border-radius: 12px; overflow: hidden; }}
    </style>
    """,
    unsafe_allow_html=True,
)


# ----------------------------
# Chargement et préparation
# ----------------------------
def normalize_text(value: object) -> str:
    text_value = "" if value is None else str(value)
    text_value = unicodedata.normalize("NFKD", text_value).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", text_value.lower()).strip()


def make_unique_columns(columns: Iterable[object]) -> list[str]:
    seen: dict[str, int] = {}
    result: list[str] = []
    for index, raw in enumerate(columns, start=1):
        base = str(raw).strip() if raw is not None else ""
        base = base if base and base.lower() != "nan" else f"colonne_{index}"
        count = seen.get(base, 0)
        seen[base] = count + 1
        result.append(base if count == 0 else f"{base}__{count + 1}")
    return result


@st.cache_data(show_spinner=False)
def read_excel_bytes(content: bytes) -> pd.DataFrame:
    frame = pd.read_excel(BytesIO(content), sheet_name=0, dtype=object)
    frame.columns = make_unique_columns(frame.columns)
    frame = frame.dropna(axis=0, how="all").dropna(axis=1, how="all")
    return frame


@st.cache_data(show_spinner=False)
def read_excel_path(path: str, modified_ns: int) -> pd.DataFrame:
    del modified_ns  # fait partie de la clé de cache
    frame = pd.read_excel(path, sheet_name=0, dtype=object)
    frame.columns = make_unique_columns(frame.columns)
    frame = frame.dropna(axis=0, how="all").dropna(axis=1, how="all")
    return frame


# ----------------------------
# Connexion Neon (PostgreSQL)
# ----------------------------
def get_secret(name: str, default: str = "") -> str:
    """Lit un secret Streamlit (secrets.toml) ou une variable d'environnement."""
    try:
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return os.getenv(name, default)


def normalize_db_url(url: str) -> str:
    url = str(url).strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def get_db_url() -> str:
    """URL unique (ancien mode) : NEON_DATABASE_URL."""
    return normalize_db_url(get_secret("NEON_DATABASE_URL"))


def get_db_sources() -> dict[str, str]:
    """Une base par projet : DB_BENEF124 -> '124', DB_BENEF138CHA -> '138cha'."""
    prefix = "DB_BENEF"
    names: set[str] = set(os.environ.keys())
    try:
        names |= set(st.secrets.keys())
    except Exception:
        pass
    sources: dict[str, str] = {}
    for name in sorted(names):
        if name.upper().startswith(prefix) and len(name) > len(prefix):
            url = normalize_db_url(get_secret(name))
            if url.startswith("postgresql"):
                sources[name[len(prefix):].lower()] = url
    return sources


@st.cache_resource(show_spinner=False)
def get_engine(url: str):
    return create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=2)


_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def quote_table(table: str) -> str:
    """Valide et met entre guillemets un nom de table (schema.table accepté)."""
    parts = [part.strip() for part in table.strip().split(".")]
    if not parts or len(parts) > 2 or not all(_IDENT.match(part) for part in parts):
        raise ValueError("Nom de table invalide : utilisez uniquement lettres, chiffres et _ (schema.table accepté).")
    return ".".join(f'"{part}"' for part in parts)


@st.cache_data(ttl=600, show_spinner=False)
def load_projects(url: str, table: str) -> list[str]:
    query = text(
        f'SELECT DISTINCT "{PROJECT_DB_COLUMN}"::text AS project FROM {quote_table(table)} '
        f'WHERE "{PROJECT_DB_COLUMN}" IS NOT NULL ORDER BY 1'
    )
    with get_engine(url).connect() as connection:
        rows = connection.execute(query).fetchall()
    return [str(row[0]).strip() for row in rows if str(row[0]).strip()]


@st.cache_data(ttl=600, show_spinner="Chargement depuis Neon…")
def load_from_neon(url: str, table: str, project: str | None) -> pd.DataFrame:
    """Lecture seule. Le filtre projet est appliqué côté base de données."""
    table_sql = quote_table(table)
    if project:
        query = text(f'SELECT * FROM {table_sql} WHERE "{PROJECT_DB_COLUMN}"::text = :project')
        params = {"project": project}
    else:
        query = text(f"SELECT * FROM {table_sql}")
        params = {}
    with get_engine(url).connect() as connection:
        frame = pd.read_sql(query, connection, params=params)
    frame.columns = make_unique_columns(frame.columns)
    frame = frame.dropna(axis=0, how="all").dropna(axis=1, how="all").reset_index(drop=True)
    return frame


def resolve_column(frame: pd.DataFrame, candidates: list[str], contains: list[str] | None = None) -> str | None:
    normalized = {column: normalize_text(column) for column in frame.columns}
    candidate_norms = [normalize_text(item) for item in candidates]
    for candidate in candidate_norms:
        for column, norm in normalized.items():
            if norm == candidate:
                return column
    if contains:
        tokens = [normalize_text(token) for token in contains]
        for column, norm in normalized.items():
            if all(token in norm for token in tokens):
                return column
    return None


def build_schema(frame: pd.DataFrame) -> dict[str, str | None]:
    """Reconnaît les colonnes du fichier Excel (KoBo) ET celles de la base Neon."""
    return {
        "date": resolve_column(frame, ["Date de l'enregistrement", "today", "registered_at", "started_at"]),
        "start": resolve_column(frame, ["starttime", "started_at"]),
        "end": resolve_column(frame, ["endtime", "ended_at"]),
        "submission": resolve_column(frame, ["_submission_time"]),
        "project": resolve_column(frame, ["projet_source", PROJECT_DB_COLUMN, "project", "projet"]),
        "region": resolve_column(frame, ["region_name", "nom_region", "geo_level_1", "geo_level1"]),
        "district": resolve_column(frame, ["district_name", "nom_district", "name_district", "geo_level_2", "geo_level2", "district_name_alt"]),
        "commune": resolve_column(frame, ["commune_name", "nom_commune", "name_commune", "geo_level_3", "geo_level3", "commune_name_alt"]),
        "fokontany": resolve_column(frame, ["pactes_center_fkt", "nom_fokontany_centre_PACTES", "geo_level_4", "geo_level4", "pactes_satellite_fkt"]),
        "village": resolve_column(frame, ["village_name", "Village", "geo_level_5", "geo_level5"]),
        "enumerator": resolve_column(frame, ["enumerator_name", "Nom de l’enquêteur", "Nom de l'enquêteur"]),
        "enumerator_org": resolve_column(frame, ["enumerator_org"]),
        "device": resolve_column(frame, ["device_id"]),
        "consent": resolve_column(frame, ["consent_given"]),
        "beneficiary_name": resolve_column(frame, ["beneficiary_name", "Nom et prénom(s) du bénéficiaire"]),
        "gender": resolve_column(frame, ["beneficiary_gender", "Sexe du bénéficiaire"]),
        "age": resolve_column(frame, ["beneficiary_age", "Age du bénéficiaire"]),
        "beneficiary_id": resolve_column(frame, ["ben_unique_id", "farmer_id", "code_benef"]),
        "cin": resolve_column(frame, ["beneficiary_id_number", "Numero de CIN du bénéficiaire"]),
        "phone": resolve_column(frame, ["Numéro de téléphone du bénéficiaire"]),
        "marital": resolve_column(frame, ["État civil du bénéficiaire"]),
        "head": resolve_column(frame, ["Le bénéficiaire est-il le chef du ménage ?"]),
        "activity": resolve_column(frame, ["Activite principale du menage ?"]),
        "water": resolve_column(frame, ["Le ménage a-t-il accès à une ressource en eau?"]),
        "hh_size": resolve_column(frame, ["hh_size"]),
        "hh_check": resolve_column(frame, ["Combien de personnes composent ce ménage? (Vérification)"]),
        "female_total": resolve_column(frame, ["total_number_female"]),
        "male_total": resolve_column(frame, ["total_number_male"]),
        "disability": resolve_column(frame, ["Y a-t-il un membre du ménage qui souffre d'un handicap ?"]),
        "season": resolve_column(frame, ["season_id"]),
        "intervention": resolve_column(frame, ["intervention"]),
        "intervention_type": resolve_column(frame, ["intervention_type"]),
        "subsidy": resolve_column(frame, ["subsidy_amount"]),
        "copay": resolve_column(frame, ["copay_amount"]),
        "distribution": resolve_column(frame, ["distribution_point"]),
        "package": resolve_column(frame, ["package_name", "package_code"]),
        "latitude": resolve_column(frame, ["gps_lat", "_Coordonnées GPS_latitude"]),
        "longitude": resolve_column(frame, ["gps_lon", "_Coordonnées GPS_longitude"]),
        "gps_accuracy": resolve_column(frame, ["gps_accuracy_m"]),
        "system_id": resolve_column(frame, ["system_id", "_uuid", "_id"]),
        "status": resolve_column(frame, ["_status", "_validation_status"]),
    }


def numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series.astype(str).str.replace(" ", "", regex=False).str.replace(",", ".", regex=False), errors="coerce")


def smart_datetime(series: pd.Series) -> pd.Series:
    # Colonnes déjà typées date/heure (cas de la base PostgreSQL)
    if pd.api.types.is_datetime64_any_dtype(series):
        converted = pd.to_datetime(series, errors="coerce", utc=True)
        return converted.dt.tz_localize(None)
    numbers = pd.to_numeric(series, errors="coerce")
    output = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    excel_mask = numbers.between(20_000, 80_000, inclusive="both")
    output.loc[excel_mask] = pd.to_datetime(numbers.loc[excel_mask], unit="D", origin="1899-12-30", errors="coerce")
    other_mask = ~excel_mask
    output.loc[other_mask] = pd.to_datetime(series.loc[other_mask], errors="coerce", dayfirst=True, utc=True).dt.tz_localize(None)
    return output


def clean_label(value: object) -> str:
    if pd.isna(value):
        return "Non renseigné"
    text_value = str(value).strip()
    aliases = {"male": "Homme", "female": "Femme", "m": "Homme", "f": "Femme"}
    return aliases.get(text_value.lower(), text_value or "Non renseigné")


def format_number(value: float | int) -> str:
    return f"{value:,.0f}".replace(",", " ")


def format_money(value: float | int) -> str:
    return f"{format_number(value)} Ar"


def mask_value(value: object, kind: str = "text") -> object:
    if pd.isna(value) or str(value).strip() == "":
        return value
    text_value = str(value)
    if kind == "name":
        return re.sub(r"\b([^\W\d_])[^\W_]*", lambda match: match.group(1) + "***", text_value, flags=re.UNICODE)
    digits = re.sub(r"\D", "", text_value)
    if kind in {"phone", "id"}:
        return ("••••••" + digits[-4:]) if digits else "••••••"
    if kind == "url":
        return "[lien masqué]"
    return text_value[:2] + "***" if len(text_value) > 2 else "***"


def sensitive_columns(frame: pd.DataFrame, schema: dict[str, str | None]) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, kind in [("beneficiary_name", "name"), ("phone", "phone"), ("cin", "id"), ("beneficiary_id", "id")]:
        column = schema.get(key)
        if column:
            result[column] = kind
    for column in frame.columns:
        norm = normalize_text(column)
        if "url" in norm or "photo" in norm or "biomet" in norm:
            result[column] = "url"
        elif "telephone" in norm or "phone" in norm:
            result.setdefault(column, "phone")
        elif "nom du pere" in norm or "nom de la mere" in norm or "alternate name" in norm:
            result.setdefault(column, "name")
    return result


def masked_frame(frame: pd.DataFrame, schema: dict[str, str | None]) -> pd.DataFrame:
    output = frame.copy()
    for column, kind in sensitive_columns(output, schema).items():
        if column in output:
            output[column] = output[column].map(lambda value: mask_value(value, kind))
    return output


def categorical_counts(frame: pd.DataFrame, column: str, limit: int = 12) -> pd.DataFrame:
    counts = frame[column].map(clean_label).value_counts(dropna=False).head(limit).rename_axis("Catégorie").reset_index(name="Enregistrements")
    return counts


def column_profile(frame: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    total = len(frame)
    for column in frame.columns:
        series = frame[column]
        blank = series.isna() | series.fillna("").astype(str).str.strip().eq("")
        non_empty = int((~blank).sum())
        rows.append(
            {
                "Champ": column,
                "Type détecté": str(series.dtype),
                "Non vides": non_empty,
                "Manquants": total - non_empty,
                "Complétude (%)": round(100 * non_empty / total, 1) if total else 0.0,
                "Valeurs distinctes": int(series.dropna().astype(str).nunique()),
            }
        )
    return pd.DataFrame(rows).sort_values(["Complétude (%)", "Champ"], ascending=[True, True])


def build_issues(frame: pd.DataFrame, schema: dict[str, str | None]) -> pd.DataFrame:
    issues: list[pd.DataFrame] = []
    identifier = schema.get("beneficiary_id") or schema.get("system_id")

    def add(mask: pd.Series, issue: str, field: str, detail: pd.Series | str = "") -> None:
        mask = mask.fillna(False)
        if not mask.any():
            return
        if isinstance(detail, str):
            details = pd.Series(detail, index=frame.index)
        else:
            details = detail.astype(str)
        block = pd.DataFrame(
            {
                "Ligne source": frame.index[mask] + 2,
                "Identifiant": frame.loc[mask, identifier].map(lambda x: mask_value(x, "id")) if identifier else frame.index[mask] + 2,
                "Type d'anomalie": issue,
                "Champ": field,
                "Détail": details.loc[mask].values,
            }
        )
        issues.append(block)

    critical = [schema.get(key) for key in ["beneficiary_id", "beneficiary_name", "gender", "age", "region", "district"]]
    for column in [item for item in critical if item]:
        blank = frame[column].isna() | frame[column].astype(str).str.strip().eq("")
        add(blank, "Valeur critique manquante", column)

    id_column = schema.get("beneficiary_id")
    if id_column:
        present = frame[id_column].notna() & frame[id_column].astype(str).str.strip().ne("")
        add(present & frame[id_column].duplicated(keep=False), "Identifiant bénéficiaire dupliqué", id_column, frame[id_column])

    age_column = schema.get("age")
    if age_column:
        ages = numeric(frame[age_column])
        add(ages.notna() & ~ages.between(0, 120), "Âge hors plage plausible (0–120)", age_column, ages)

    phone_column = schema.get("phone")
    if phone_column:
        digits = frame[phone_column].fillna("").astype(str).str.replace(r"\D", "", regex=True)
        present = digits.ne("")
        add(present & ~digits.str.len().between(7, 15), "Numéro de téléphone invalide", phone_column, digits.str.len().astype(str) + " chiffres")

    hh_size = schema.get("hh_size")
    hh_check = schema.get("hh_check")
    if hh_size and hh_check:
        size, check = numeric(frame[hh_size]), numeric(frame[hh_check])
        valid = size.notna() & check.notna()
        add(valid & size.ne(check), "Taille du ménage incohérente", f"{hh_size} ↔ {hh_check}", size.astype(str) + " ≠ " + check.astype(str))

    start, end = schema.get("start"), schema.get("end")
    if start and end:
        start_dt, end_dt = smart_datetime(frame[start]), smart_datetime(frame[end])
        add(start_dt.notna() & end_dt.notna() & end_dt.lt(start_dt), "Heure de fin antérieure au début", f"{start} ↔ {end}")

    subsidy = schema.get("subsidy")
    if subsidy:
        values = numeric(frame[subsidy])
        add(values.notna() & values.lt(0), "Montant de subvention négatif", subsidy, values)

    if not issues:
        return pd.DataFrame(columns=["Ligne source", "Identifiant", "Type d'anomalie", "Champ", "Détail"])
    return pd.concat(issues, ignore_index=True).sort_values(["Type d'anomalie", "Ligne source"])


def apply_plot_style(fig: go.Figure, height: int = 360) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=20, r=20, t=55, b=20),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Arial", color=COLORS["ink"]),
        legend_title_text="",
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#E8ECEA", zeroline=False)
    return fig


# ----------------------------
# Source de données
# ----------------------------
st.sidebar.markdown("## Pilotage bénéficiaires")
st.sidebar.caption("E‑Voucher · Tableau de bord Streamlit")

DB_SOURCES = get_db_sources()
DB_URL = get_db_url()
db_available = bool(DB_SOURCES or DB_URL)
source_options = (["Base Neon (PostgreSQL)"] if db_available else []) + ["Fichier Excel"]
source_mode = st.sidebar.radio("Source des données", source_options)
if not db_available:
    st.sidebar.caption("Base Neon non configurée : ajoutez DB_BENEF124 et DB_BENEF138CHA (ou NEON_DATABASE_URL) dans les secrets.")

selected_project: str | None = None
default_path = Path(os.getenv("DASHBOARD_DATA_PATH", "data/source.xlsx"))

try:
    if source_mode == "Base Neon (PostgreSQL)":
        db_table = st.sidebar.text_input(
            "Table par défaut",
            value=get_secret("NEON_TABLE", "public.beneficiaries"),
            help="Utilisée pour tout projet sans secret TABLE_BENEF<projet> (ex. TABLE_BENEF124). schema.table accepté.",
        )
        if st.sidebar.button("Actualiser les données"):
            st.cache_data.clear()
            st.rerun()
        if DB_SOURCES:
            # Une base par projet : le choix du projet choisit la base
            project_choice = st.sidebar.selectbox("Projet", [ALL_PROJECTS] + list(DB_SOURCES))
            selected_project = None if project_choice == ALL_PROJECTS else project_choice
            targets = {selected_project: DB_SOURCES[selected_project]} if selected_project else DB_SOURCES
            frames: list[pd.DataFrame] = []
            tables_used: list[str] = []
            for label, url in targets.items():
                # Table propre au projet (TABLE_BENEF124, TABLE_BENEF138CHA) sinon table par défaut
                project_table = get_secret(f"TABLE_BENEF{label.upper()}", "").strip() or db_table
                try:
                    part = load_from_neon(url, project_table, None)
                    frames.append(part.assign(projet_source=label))
                    tables_used.append(project_table)
                except Exception as part_exc:
                    detail = " ".join(str(part_exc).split())[:400]
                    st.sidebar.warning(f"Projet {label} (table {project_table}) indisponible : {type(part_exc).__name__} — {detail}")
            if not frames:
                raise RuntimeError("Aucune base de projet n'a pu être lue.")
            df = pd.concat(frames, ignore_index=True, sort=False)
        else:
            # Ancien mode : une seule base avec une colonne project_code
            projects = load_projects(DB_URL, db_table)
            project_choice = st.sidebar.selectbox("Projet", [ALL_PROJECTS] + projects)
            selected_project = None if project_choice == ALL_PROJECTS else project_choice
            df = load_from_neon(DB_URL, db_table, selected_project)
        shown_tables = ", ".join(sorted(set(tables_used))) if DB_SOURCES else db_table
        source_label = f"Neon · {shown_tables}" + (f" · projet {selected_project}" if selected_project else " · tous les projets")
    else:
        uploaded = st.sidebar.file_uploader("Charger le fichier Excel", type=["xlsx", "xlsm"], help="Le fichier reste dans la session Streamlit.")
        if uploaded is not None:
            df = read_excel_bytes(uploaded.getvalue())
            source_label = uploaded.name
        elif default_path.exists():
            df = read_excel_path(str(default_path), default_path.stat().st_mtime_ns)
            source_label = default_path.name
        else:
            st.markdown(
                """
                <div class="hero"><h1>Dashboard bénéficiaires & qualité des données</h1>
                <p>Chargez le classeur Excel dans la barre latérale, ou connectez la base Neon, pour ouvrir le tableau de bord.</p></div>
                """,
                unsafe_allow_html=True,
            )
            st.info("Aucune donnée n’est incluse dans le dépôt afin de protéger les informations personnelles. Utilisez le bouton « Charger le fichier Excel » ou configurez la base Neon.")
            st.markdown(
                """
                **Le dashboard comprend :** vue d’ensemble, filtres géographiques, analyses bénéficiaires et ménages,
                suivi E‑Voucher, explorateur de données, dictionnaire et contrôle de qualité exportable.
                """
            )
            st.stop()
except Exception as exc:
    st.error(f"Impossible de charger les données : {type(exc).__name__} — {exc}")
    st.stop()

if df.empty:
    st.warning("Aucune ligne trouvée pour cette sélection.")
    st.stop()

schema = build_schema(df)

# Filtre projet pour la source Excel (pour Neon, il est déjà appliqué dans la requête SQL)
if source_mode == "Fichier Excel" and schema.get("project"):
    excel_projects = sorted(df[schema["project"]].dropna().astype(str).str.strip().replace("", np.nan).dropna().unique().tolist())
    if len(excel_projects) > 1:
        project_choice = st.sidebar.selectbox("Projet", [ALL_PROJECTS] + excel_projects)
        if project_choice != ALL_PROJECTS:
            df = df[df[schema["project"]].astype(str).str.strip() == project_choice].reset_index(drop=True)
            selected_project = project_choice

working = df.copy()
if schema["date"]:
    working["__date__"] = smart_datetime(working[schema["date"]])

st.sidebar.success(f"{format_number(len(working))} lignes · {format_number(len(working.columns))} champs")
st.sidebar.caption(f"Source : {source_label}")

navigation = st.sidebar.radio(
    "Navigation",
    ["Vue d’ensemble", "Données", "Qualité des données", "Bénéficiaires", "Géographie", "E‑Voucher", "Dictionnaire"],
)

st.sidebar.markdown("---")
st.sidebar.markdown("### Filtres")
filtered = working.copy()

if "__date__" in filtered and filtered["__date__"].notna().any():
    min_date = filtered["__date__"].min().date()
    max_date = filtered["__date__"].max().date()
    selected_dates = st.sidebar.date_input("Période", value=(min_date, max_date), min_value=min_date, max_value=max_date)
    if isinstance(selected_dates, tuple) and len(selected_dates) == 2:
        filtered = filtered[filtered["__date__"].dt.date.between(selected_dates[0], selected_dates[1])]

for key, label in [("region", "Région"), ("district", "District"), ("commune", "Commune"), ("fokontany", "Fokontany"), ("enumerator", "Enquêteur"), ("gender", "Sexe")]:
    column = schema.get(key)
    if column and column in filtered:
        choices = sorted(filtered[column].dropna().astype(str).str.strip().replace("", np.nan).dropna().unique().tolist())
        if 1 < len(choices) <= 80:
            selected = st.sidebar.multiselect(label, choices)
            if selected:
                filtered = filtered[filtered[column].astype(str).isin(selected)]

st.sidebar.caption(f"Résultat filtré : {format_number(len(filtered))} / {format_number(len(working))} lignes")

project_badge = f"Projet {selected_project}" if selected_project else "Tous les projets"
st.markdown(
    f"""
    <div class="hero">
      <div class="section-kicker" style="color:#D9F4E8">Pilotage opérationnel · {project_badge}</div>
      <h1>Dashboard des bénéficiaires</h1>
      <p>Enregistrement, profil des ménages, E‑Voucher et qualité des données — avec filtres interactifs et exports.</p>
    </div>
    """,
    unsafe_allow_html=True,
)


# ----------------------------
# Indicateurs partagés
# ----------------------------
def metric_values(frame: pd.DataFrame) -> dict[str, float]:
    result: dict[str, float] = {"records": float(len(frame))}
    id_column = schema.get("beneficiary_id")
    result["beneficiaries"] = float(frame[id_column].dropna().astype(str).nunique()) if id_column else float(len(frame))
    if schema.get("gender"):
        genders = frame[schema["gender"]].map(clean_label)
        result["female_share"] = float(genders.str.lower().eq("femme").mean() * 100) if len(frame) else 0.0
    else:
        result["female_share"] = np.nan
    result["avg_age"] = float(numeric(frame[schema["age"]]).mean()) if schema.get("age") else np.nan
    result["households"] = float(numeric(frame[schema["hh_size"]]).sum()) if schema.get("hh_size") else np.nan
    result["subsidy"] = float(numeric(frame[schema["subsidy"]]).sum()) if schema.get("subsidy") else np.nan
    return result


# ----------------------------
# Pages
# ----------------------------
if navigation == "Vue d’ensemble":
    st.markdown('<div class="section-kicker">Synthèse</div>', unsafe_allow_html=True)
    st.subheader("Situation en un coup d’œil")
    metrics = metric_values(filtered)
    cols = st.columns(6)
    cols[0].metric("Enregistrements", format_number(metrics["records"]))
    cols[1].metric("Bénéficiaires uniques", format_number(metrics["beneficiaries"]))
    cols[2].metric("Femmes", "—" if np.isnan(metrics["female_share"]) else f"{metrics['female_share']:.1f} %")
    cols[3].metric("Âge moyen", "—" if np.isnan(metrics["avg_age"]) else f"{metrics['avg_age']:.1f} ans")
    cols[4].metric("Population ménages", "—" if np.isnan(metrics["households"]) else format_number(metrics["households"]))
    cols[5].metric("Subvention totale", "—" if np.isnan(metrics["subsidy"]) else format_money(metrics["subsidy"]))

    left, right = st.columns([1.6, 1])
    with left:
        if "__date__" in filtered and filtered["__date__"].notna().any():
            daily = filtered.dropna(subset=["__date__"]).assign(Jour=lambda x: x["__date__"].dt.date).groupby("Jour").size().reset_index(name="Enregistrements")
            fig = px.area(daily, x="Jour", y="Enregistrements", title="Rythme des enregistrements", color_discrete_sequence=[COLORS["green"]], markers=True)
            fig.update_traces(line=dict(width=3), fillcolor="rgba(31,122,90,.14)")
            st.plotly_chart(apply_plot_style(fig), use_container_width=True)
        elif schema.get("commune"):
            counts = categorical_counts(filtered, schema["commune"], 15)
            fig = px.bar(counts, x="Enregistrements", y="Catégorie", orientation="h", title="Enregistrements par commune", color_discrete_sequence=[COLORS["green"]])
            st.plotly_chart(apply_plot_style(fig), use_container_width=True)
    with right:
        if schema.get("gender"):
            counts = categorical_counts(filtered, schema["gender"], 8)
            fig = px.pie(counts, names="Catégorie", values="Enregistrements", hole=.58, title="Répartition par sexe", color_discrete_sequence=PALETTE)
            fig.update_traces(textposition="inside", textinfo="percent+label")
            st.plotly_chart(apply_plot_style(fig), use_container_width=True)

    left, right = st.columns(2)
    with left:
        location_col = schema.get("fokontany") or schema.get("commune") or schema.get("district")
        if location_col:
            counts = categorical_counts(filtered, location_col, 12).sort_values("Enregistrements")
            fig = px.bar(counts, x="Enregistrements", y="Catégorie", orientation="h", title=f"Top localités · {location_col}", color="Enregistrements", color_continuous_scale=[[0, "#BFE3D5"], [1, COLORS["green"]]])
            fig.update_layout(coloraxis_showscale=False)
            st.plotly_chart(apply_plot_style(fig), use_container_width=True)
    with right:
        if schema.get("age"):
            ages = numeric(filtered[schema["age"]]).dropna()
            if not ages.empty:
                age_frame = pd.DataFrame({"Âge": ages})
                fig = px.histogram(age_frame, x="Âge", nbins=14, title="Distribution des âges", color_discrete_sequence=[COLORS["orange"]])
                st.plotly_chart(apply_plot_style(fig), use_container_width=True)

    profile = column_profile(filtered.drop(columns=["__date__"], errors="ignore"))
    completeness = float(profile["Complétude (%)"].mean()) if not profile.empty else 0.0
    issue_count = len(build_issues(filtered, schema))
    message_class = "quality-good" if completeness >= 80 and issue_count == 0 else "quality-warn"
    st.markdown(
        f'<div class="{message_class}"><b>Signal qualité :</b> complétude moyenne de <b>{completeness:.1f} %</b> et <b>{format_number(issue_count)}</b> anomalie(s) détectée(s) selon les règles intégrées. Consultez la page « Qualité des données » pour le détail.</div>',
        unsafe_allow_html=True,
    )

elif navigation == "Données":
    st.markdown('<div class="section-kicker">Exploration</div>', unsafe_allow_html=True)
    st.subheader("Données filtrées")
    show_sensitive = st.toggle("Afficher les informations personnelles", value=False, help="Désactivé par défaut : noms, téléphones, identifiants, photos et liens sont masqués.")
    safe_defaults = [schema.get(key) for key in ["project", "date", "region", "district", "commune", "fokontany", "beneficiary_id", "beneficiary_name", "gender", "age", "hh_size", "season", "subsidy"]]
    safe_defaults = [item for item in safe_defaults if item in filtered.columns][:12]
    selected_columns = st.multiselect("Colonnes à afficher", filtered.drop(columns=["__date__"], errors="ignore").columns.tolist(), default=safe_defaults)
    search = st.text_input("Recherche plein texte", placeholder="Nom, identifiant, localité…")
    display = filtered.drop(columns=["__date__"], errors="ignore").copy()
    if search:
        columns_for_search = selected_columns or display.columns.tolist()
        mask = display[columns_for_search].fillna("").astype(str).apply(lambda col: col.str.contains(search, case=False, regex=False)).any(axis=1)
        display = display.loc[mask]
    if selected_columns:
        display = display[selected_columns]
    if not show_sensitive:
        display = masked_frame(display, schema)
    page_size = st.slider("Nombre de lignes affichées", 10, 150, 50, 10)
    st.caption(f"{format_number(len(display))} ligne(s) après recherche · {format_number(len(display.columns))} colonne(s)")
    st.dataframe(display.head(page_size), use_container_width=True, hide_index=True, height=520)
    csv = display.to_csv(index=False).encode("utf-8-sig")
    st.download_button("Télécharger la sélection en CSV", csv, "donnees_filtrees.csv", "text/csv")
    if not show_sensitive:
        st.caption("Export anonymisé : les champs personnels et les URL de photos sont masqués.")

elif navigation == "Qualité des données":
    st.markdown('<div class="section-kicker">Contrôle</div>', unsafe_allow_html=True)
    st.subheader("Qualité des données")
    base = filtered.drop(columns=["__date__"], errors="ignore")
    profile = column_profile(base)
    issues = build_issues(filtered, schema)
    completeness = float(profile["Complétude (%)"].mean()) if not profile.empty else 0.0
    id_col = schema.get("beneficiary_id")
    duplicated_ids = int(base[id_col].dropna().astype(str).duplicated(keep=False).sum()) if id_col else 0
    empty_columns = int((profile["Non vides"] == 0).sum())
    gps_coverage = np.nan
    if schema.get("latitude") and schema.get("longitude"):
        gps_coverage = float((numeric(base[schema["latitude"]]).notna() & numeric(base[schema["longitude"]]).notna()).mean() * 100)

    cols = st.columns(5)
    cols[0].metric("Complétude moyenne", f"{completeness:.1f} %")
    cols[1].metric("Anomalies", format_number(len(issues)))
    cols[2].metric("ID en doublon", format_number(duplicated_ids))
    cols[3].metric("Colonnes entièrement vides", format_number(empty_columns))
    cols[4].metric("Couverture GPS", "Non disponible" if np.isnan(gps_coverage) else f"{gps_coverage:.1f} %")

    left, right = st.columns([1, 1.6])
    with left:
        gauge = go.Figure(go.Indicator(
            mode="gauge+number",
            value=completeness,
            number={"suffix": " %"},
            title={"text": "Score de complétude"},
            gauge={"axis": {"range": [0, 100]}, "bar": {"color": COLORS["green"]}, "steps": [
                {"range": [0, 60], "color": "#F9D5CC"},
                {"range": [60, 80], "color": "#FFE6BA"},
                {"range": [80, 100], "color": "#D8F0E6"},
            ], "threshold": {"line": {"color": COLORS["navy"], "width": 4}, "value": 80}},
        ))
        st.plotly_chart(apply_plot_style(gauge, 310), use_container_width=True)
    with right:
        low = profile.head(15).sort_values("Complétude (%)")
        fig = px.bar(low, x="Complétude (%)", y="Champ", orientation="h", title="15 champs les moins complets", color="Complétude (%)", color_continuous_scale=[[0, COLORS["red"]], [.65, COLORS["orange"]], [1, COLORS["green"]]], range_x=[0, 100])
        fig.update_layout(coloraxis_showscale=False)
        st.plotly_chart(apply_plot_style(fig, 420), use_container_width=True)

    st.markdown("#### Anomalies détectées")
    if issues.empty:
        st.success("Aucune anomalie détectée avec les règles actives.")
    else:
        issue_summary = issues["Type d'anomalie"].value_counts().rename_axis("Type").reset_index(name="Nombre")
        left, right = st.columns([1, 2])
        with left:
            st.dataframe(issue_summary, use_container_width=True, hide_index=True)
        with right:
            st.dataframe(issues, use_container_width=True, hide_index=True, height=320)
        st.download_button("Télécharger le rapport d’anomalies", issues.to_csv(index=False).encode("utf-8-sig"), "rapport_anomalies.csv", "text/csv")

    st.markdown("#### Profil par champ")
    st.dataframe(
        profile,
        use_container_width=True,
        hide_index=True,
        height=520,
        column_config={"Complétude (%)": st.column_config.ProgressColumn("Complétude (%)", min_value=0, max_value=100, format="%.1f %%")},
    )
    st.download_button("Télécharger le profil des champs", profile.to_csv(index=False).encode("utf-8-sig"), "profil_qualite.csv", "text/csv")
    st.caption("Règles intégrées : champs critiques manquants, identifiants dupliqués, âge hors 0–120 ans, téléphone de longueur invalide, taille de ménage incohérente, chronologie invalide et montant négatif.")

elif navigation == "Bénéficiaires":
    st.markdown('<div class="section-kicker">Profil</div>', unsafe_allow_html=True)
    st.subheader("Bénéficiaires et ménages")
    metrics = metric_values(filtered)
    cols = st.columns(4)
    cols[0].metric("Bénéficiaires", format_number(metrics["beneficiaries"]))
    cols[1].metric("Part des femmes", "—" if np.isnan(metrics["female_share"]) else f"{metrics['female_share']:.1f} %")
    cols[2].metric("Âge moyen", "—" if np.isnan(metrics["avg_age"]) else f"{metrics['avg_age']:.1f} ans")
    avg_hh = numeric(filtered[schema["hh_size"]]).mean() if schema.get("hh_size") else np.nan
    cols[3].metric("Taille moyenne du ménage", "—" if np.isnan(avg_hh) else f"{avg_hh:.1f}")

    left, right = st.columns(2)
    with left:
        if schema.get("age"):
            ages = numeric(filtered[schema["age"]])
            bins = pd.cut(ages, bins=[-1, 17, 24, 34, 44, 54, 64, 120], labels=["<18", "18–24", "25–34", "35–44", "45–54", "55–64", "65+"])
            age_groups = bins.value_counts(sort=False).rename_axis("Tranche d'âge").reset_index(name="Bénéficiaires")
            fig = px.bar(age_groups, x="Tranche d'âge", y="Bénéficiaires", title="Bénéficiaires par tranche d’âge", color_discrete_sequence=[COLORS["green"]])
            st.plotly_chart(apply_plot_style(fig), use_container_width=True)
    with right:
        if schema.get("hh_size"):
            hh = numeric(filtered[schema["hh_size"]]).dropna()
            fig = px.histogram(pd.DataFrame({"Taille du ménage": hh}), x="Taille du ménage", nbins=max(8, min(20, int(hh.nunique()))), title="Distribution de la taille des ménages", color_discrete_sequence=[COLORS["orange"]])
            st.plotly_chart(apply_plot_style(fig), use_container_width=True)

    chart_keys = [("marital", "État civil"), ("head", "Bénéficiaire chef de ménage"), ("activity", "Activité principale"), ("water", "Accès à l’eau"), ("disability", "Handicap dans le ménage")]
    available = [(schema.get(key), title) for key, title in chart_keys if schema.get(key)]
    for start in range(0, len(available), 2):
        cols = st.columns(2)
        for target, (column, title) in zip(cols, available[start:start + 2]):
            with target:
                counts = categorical_counts(filtered, column, 12).sort_values("Enregistrements")
                fig = px.bar(counts, x="Enregistrements", y="Catégorie", orientation="h", title=title, color_discrete_sequence=[PALETTE[start % len(PALETTE)]])
                st.plotly_chart(apply_plot_style(fig), use_container_width=True)

elif navigation == "Géographie":
    st.markdown('<div class="section-kicker">Couverture</div>', unsafe_allow_html=True)
    st.subheader("Répartition géographique")
    geo_cols = [schema.get(key) for key in ["region", "district", "commune", "fokontany", "village"] if schema.get(key)]
    if geo_cols:
        hierarchy = filtered[geo_cols].copy().fillna("Non renseigné")
        hierarchy["Enregistrements"] = 1
        fig = px.sunburst(hierarchy, path=geo_cols, values="Enregistrements", title="Hiérarchie de couverture", color_discrete_sequence=PALETTE)
        st.plotly_chart(apply_plot_style(fig, 520), use_container_width=True)
        chosen_geo = st.selectbox("Niveau à comparer", geo_cols, index=min(len(geo_cols) - 1, 3))
        counts = categorical_counts(filtered, chosen_geo, 25).sort_values("Enregistrements")
        fig = px.bar(counts, x="Enregistrements", y="Catégorie", orientation="h", title=f"Enregistrements par {chosen_geo}", color="Enregistrements", color_continuous_scale=[[0, "#D7EEE5"], [1, COLORS["green"]]])
        fig.update_layout(coloraxis_showscale=False)
        st.plotly_chart(apply_plot_style(fig, max(360, 24 * len(counts) + 110)), use_container_width=True)
    else:
        st.info("Aucun champ géographique reconnu dans le fichier.")

    if schema.get("latitude") and schema.get("longitude"):
        map_data = pd.DataFrame({
            "lat": numeric(filtered[schema["latitude"]]),
            "lon": numeric(filtered[schema["longitude"]]),
        }).dropna()
        map_data = map_data[map_data["lat"].between(-90, 90) & map_data["lon"].between(-180, 180)]
        if not map_data.empty:
            st.markdown("#### Carte des points GPS")
            st.map(map_data)
        else:
            st.info("Les colonnes GPS existent mais ne contiennent aucun point exploitable dans la sélection.")
    else:
        st.info("Aucune paire latitude/longitude n’a été reconnue ; la carte GPS n’est pas affichée.")

elif navigation == "E‑Voucher":
    st.markdown('<div class="section-kicker">Intervention</div>', unsafe_allow_html=True)
    st.subheader("Suivi E‑Voucher")
    subsidy = numeric(filtered[schema["subsidy"]]) if schema.get("subsidy") else pd.Series(dtype=float)
    copay = numeric(filtered[schema["copay"]]) if schema.get("copay") else pd.Series(dtype=float)
    cols = st.columns(4)
    cols[0].metric("Dossiers", format_number(len(filtered)))
    cols[1].metric("Subvention totale", "—" if subsidy.empty else format_money(subsidy.sum()))
    cols[2].metric("Subvention moyenne", "—" if subsidy.empty else format_money(subsidy.mean()))
    cols[3].metric("Co‑paiement total", "—" if copay.empty else format_money(copay.sum()))

    group_candidates = [("season", "Saison"), ("intervention", "Intervention"), ("package", "Package"), ("distribution", "Point de distribution")]
    available = [(schema.get(key), label) for key, label in group_candidates if schema.get(key)]
    if available:
        selected_col, selected_label = st.selectbox("Ventiler par", available, format_func=lambda item: item[1])
        summary = filtered.assign(__subsidy__=numeric(filtered[schema["subsidy"]]) if schema.get("subsidy") else 0).groupby(selected_col, dropna=False).agg(Dossiers=(selected_col, "size"), Subvention=("__subsidy__", "sum")).reset_index()
        summary[selected_col] = summary[selected_col].map(clean_label)
        left, right = st.columns(2)
        with left:
            fig = px.bar(summary.sort_values("Dossiers"), x="Dossiers", y=selected_col, orientation="h", title=f"Dossiers par {selected_label.lower()}", color_discrete_sequence=[COLORS["green"]])
            st.plotly_chart(apply_plot_style(fig), use_container_width=True)
        with right:
            fig = px.bar(summary.sort_values("Subvention"), x="Subvention", y=selected_col, orientation="h", title=f"Subvention par {selected_label.lower()}", color_discrete_sequence=[COLORS["orange"]])
            fig.update_xaxes(tickformat=",.0f")
            st.plotly_chart(apply_plot_style(fig), use_container_width=True)
        summary = summary.rename(columns={selected_col: selected_label})
        st.dataframe(summary, use_container_width=True, hide_index=True, column_config={"Subvention": st.column_config.NumberColumn("Subvention", format="%.0f Ar")})
    else:
        st.info("Les champs saison, intervention, package et point de distribution n’ont pas été reconnus.")

elif navigation == "Dictionnaire":
    st.markdown('<div class="section-kicker">Structure</div>', unsafe_allow_html=True)
    st.subheader("Dictionnaire des données")
    base = filtered.drop(columns=["__date__"], errors="ignore")
    profile = column_profile(base)
    sensitive = sensitive_columns(base, schema)
    samples = []
    for column in profile["Champ"]:
        values = base[column].dropna().astype(str)
        sample = values.iloc[0] if not values.empty else ""
        samples.append(mask_value(sample, sensitive[column]) if column in sensitive else sample[:120])
    profile["Exemple"] = samples
    profile["Catégorie"] = profile["Champ"].map(lambda c: "Sensible" if c in sensitive else "Standard")
    query = st.text_input("Rechercher un champ", placeholder="âge, ménage, localisation, subvention…")
    if query:
        profile = profile[profile["Champ"].str.contains(query, case=False, regex=False)]
    st.dataframe(
        profile,
        use_container_width=True,
        hide_index=True,
        height=650,
        column_config={"Complétude (%)": st.column_config.ProgressColumn("Complétude (%)", min_value=0, max_value=100, format="%.1f %%")},
    )
    st.download_button("Télécharger le dictionnaire", profile.to_csv(index=False).encode("utf-8-sig"), "dictionnaire_donnees.csv", "text/csv")

st.markdown("---")
st.caption("Dashboard Streamlit · Les informations personnelles sont masquées par défaut. Les indicateurs et contrôles s’adaptent automatiquement aux colonnes disponibles.")
