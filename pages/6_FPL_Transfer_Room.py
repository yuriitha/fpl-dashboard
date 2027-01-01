import importlib
import json
import math
import os
import sys

import numpy as np
import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(
    page_title="FPL Transfer Room",
    layout="wide",
    initial_sidebar_state="expanded",
)

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import sidebar_icons

if "FPL_Transfer_Room" not in getattr(sidebar_icons, "_SIDEBAR_ICONS_CSS", ""):
    importlib.reload(sidebar_icons)
sidebar_icons.inject_sidebar_icons()

LOCAL_STREAMLIT_DIR = "/opt/streamlit"
PL_ICON_URI = f"data:image/png;base64,{sidebar_icons._PL_MASK_B64}"

from fpl_common import (
    API_BASE,
    COOKIE_FPL_TEAM_ID,
    api_get,
    api_read_parquet,
    format_ts_user,
    get_cookie_int_str,
    get_user_tz,
    inject_cookie_sync,
    inject_tz_cookie_sync,
    load_shared_fpl_metadata,
    load_shared_fpl_players_df,
    render_api_error,
    render_data_health_banner,
    run_parallel,
    shift_iso_labels_to_user_tz,
    PL_FOTMOB_IDS,
    PL_COLOR_OVERRIDES_EXT as PL_COLOR_OVERRIDES,
    load_team_meta as _shared_load_team_meta,
)


TABS = [
    ("prices", "Price Changes"),
    ("myteam", "My Team"),
    ("history", "Price History"),
    ("activity", "Transfer Activity"),
]
TAB_KEYS = [t[0] for t in TABS]


def _inject_page_chrome_css() -> None:
    st.markdown(
        """
    <style>
        :root {
            --tr-card: var(--background-color, #ffffff);
            --tr-card-2: var(--secondary-background-color, #f8fafc);
            --tr-border: color-mix(in srgb, var(--text-color, #0f172a) 15%, transparent);
            --tr-text: var(--text-color, #0f172a);
            --tr-muted: color-mix(in srgb, var(--text-color, #0f172a) 62%, transparent);
            --tr-primary: #0369a1;
            --tr-primary-fg: #ffffff;
            --tr-shadow: 0 1px 3px rgba(15, 23, 42, 0.08);
        }
        html, body, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
            overscroll-behavior: none !important;
        }
        [data-testid="stHeaderActionElements"], a.header-anchor {
            display: none !important;
        }
        .block-container,
        [data-testid="stMainBlockContainer"] {
            padding-top: 3.4rem !important;
            padding-bottom: 1rem !important;
            padding-left: 1.5rem !important;
            padding-right: 1.5rem !important;
            max-width: 100% !important;
        }
        @media (min-width: 641px) {
            header[data-testid="stHeader"] {
                background: transparent !important;
                height: 2.5rem !important;
                pointer-events: none !important;
            }
            header[data-testid="stHeader"] button,
            header[data-testid="stHeader"] a,
            [data-testid="stToolbar"],
            [data-testid="stSidebarCollapsedControl"] {
                pointer-events: auto !important;
            }
            .block-container,
            [data-testid="stMainBlockContainer"] {
                padding-top: 2.8rem !important;
            }
        }
        @media (max-width: 640px) {
            .block-container,
            [data-testid="stMainBlockContainer"] {
                padding-top: 3.3rem !important;
                padding-left: 0.35rem !important;
                padding-right: 0.35rem !important;
            }
        }
        iframe[title="st.iframe"] {
            width: 100% !important;
            border: none !important;
            background: transparent !important;
        }
        div[data-testid="stElementContainer"]:has(iframe[title="st.iframe"]) {
            margin-top: -0.35rem !important;
        }

        /* Unified FPL header bar matching Main Hub / Player Matrix / Player Stats / Team Stats */
        .fpl-unified-nav {
            max-width: 1560px;
            margin: 0 auto 8px auto;
            background: var(--tr-card);
            border: 1px solid var(--tr-border);
            border-radius: 12px;
            box-shadow: var(--tr-shadow);
            padding: 8px 14px;
            min-height: 42px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 8px 14px;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
            font-variant-numeric: tabular-nums;
        }
        .fpl-nav-left {
            display: flex;
            align-items: center;
            gap: 10px;
            flex-wrap: wrap;
        }
        .fpl-pl-emblem {
            width: 24px;
            height: 24px;
            display: inline-block;
            background-color: var(--tr-text);
            -webkit-mask-size: contain;
            mask-size: contain;
            -webkit-mask-repeat: no-repeat;
            mask-repeat: no-repeat;
            -webkit-mask-position: center;
            mask-position: center;
            flex-shrink: 0;
        }
        .fpl-nav-title {
            font-size: 16.5px;
            font-weight: 800;
            letter-spacing: -0.02em;
            color: var(--tr-text);
            line-height: 1.2;
            white-space: nowrap;
        }
        .fpl-nav-pill {
            font-size: 11px;
            font-weight: 700;
            padding: 2px 8px;
            border-radius: 999px;
            background: var(--tr-card-2);
            border: 1px solid var(--tr-border);
            color: var(--tr-muted);
            line-height: 1.3;
            white-space: nowrap;
        }
        .fpl-upd-meta {
            font-size: 11.5px;
            color: var(--tr-muted);
            font-weight: 600;
            white-space: nowrap;
        }
        .fpl-upd-meta b {
            color: var(--tr-text);
            font-weight: 700;
        }

        /* Unified Tabs Bar (.card.tabs-bar + .main-tabs pill track) */
        .st-key-tr_nav_bar {
            background: var(--tr-card) !important;
            border: 1px solid var(--tr-border) !important;
            border-radius: 12px !important;
            box-shadow: var(--tr-shadow) !important;
            padding: 8px 14px 7px 14px !important;
            min-height: 0 !important;
            max-width: 1560px !important;
            margin: 0 auto 6px auto !important;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif !important;
        }
        .st-key-tr_nav_bar .fpl-unified-nav {
            background: transparent !important;
            border: none !important;
            border-bottom: 1px solid var(--tr-border) !important;
            border-radius: 0 !important;
            box-shadow: none !important;
            margin: 0 0 7px 0 !important;
            padding: 0 0 7px 0 !important;
            min-height: 0 !important;
            max-width: 100% !important;
        }
        .st-key-tr_nav_bar [data-testid="stVerticalBlock"],
        .st-key-tr_nav_bar [data-testid="stElementContainer"],
        .st-key-tr_nav_bar [data-testid="stLayoutWrapper"],
        .st-key-tr_tabs_row,
        .st-key-tr_tabs_row [data-testid="stColumn"],
        .st-key-tr_tabs_row [data-testid="stButton"] {
            gap: 0 !important;
            margin: 0 !important;
            padding: 0 !important;
            min-height: 0 !important;
            line-height: 1 !important;
        }
        .st-key-tr_tabs_row [data-testid="stHorizontalBlock"] {
            display: inline-flex !important;
            width: auto !important;
            flex-wrap: nowrap !important;
            align-items: center !important;
            background: var(--tr-card-2) !important;
            border: 1px solid var(--tr-border) !important;
            border-radius: 10px !important;
            padding: 3px !important;
            gap: 3px !important;
        }
        .st-key-tr_tabs_row [data-testid="stColumn"] {
            width: auto !important;
            flex: 0 0 auto !important;
            min-width: 0 !important;
        }
        .st-key-tr_tabs_row button {
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
            text-align: center !important;
            border: none !important;
            border-radius: 7.5px !important;
            padding: 0 14px !important;
            min-height: 28px !important;
            height: 28px !important;
            line-height: 1.25 !important;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif !important;
            font-size: 12.6px !important;
            font-weight: 800 !important;
            white-space: nowrap !important;
            transition: all 0.14s ease !important;
            box-shadow: none !important;
        }
        .st-key-tr_tabs_row button > div,
        .st-key-tr_tabs_row button [data-testid="stMarkdownContainer"] {
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.25 !important;
            overflow: visible !important;
        }
        .st-key-tr_tabs_row button[kind="secondary"],
        .st-key-tr_tabs_row [data-testid="stBaseButton-secondary"] {
            border: none !important;
            background: transparent !important;
            color: var(--tr-muted) !important;
        }
        .st-key-tr_tabs_row button[kind="secondary"]:hover,
        .st-key-tr_tabs_row [data-testid="stBaseButton-secondary"]:hover {
            color: var(--tr-text) !important;
            border: none !important;
            background: transparent !important;
        }
        .st-key-tr_tabs_row button[kind="primary"],
        .st-key-tr_tabs_row [data-testid="stBaseButton-primary"] {
            background: var(--tr-primary) !important;
            color: var(--tr-primary-fg) !important;
            border: none !important;
            box-shadow: 0 1px 2px rgba(0, 0, 0, 0.14) !important;
        }
        .st-key-tr_tabs_row button[kind="primary"] p,
        .st-key-tr_tabs_row button[kind="primary"] span,
        .st-key-tr_tabs_row [data-testid="stBaseButton-primary"] p,
        .st-key-tr_tabs_row [data-testid="stBaseButton-primary"] span {
            color: var(--tr-primary-fg) !important;
        }
        .st-key-tr_tabs_row button p {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif !important;
            font-size: 12.6px !important;
            font-weight: 800 !important;
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.25 !important;
            overflow: visible !important;
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
        }
        .st-key-tr_nav_bar [data-testid="stElementContainer"] {
            margin: 0 !important;
        }
        .st-key-tr_nav_bar [data-testid="stMarkdownContainer"],
        .st-key-tr_nav_bar [data-testid="stMarkdownContainer"] p {
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.4 !important;
        }

        /* My Team ID form card */
        .st-key-tr_myteam_bar {
            max-width: 1560px !important;
            margin: 0 auto 6px auto !important;
        }
        .st-key-tr_myteam_bar [data-testid="stForm"] {
            background: var(--tr-card) !important;
            border: 1px solid var(--tr-border) !important;
            border-radius: 12px !important;
            box-shadow: var(--tr-shadow) !important;
            padding: 8px 12px !important;
        }
        .st-key-tr_myteam_bar [data-testid="stHorizontalBlock"] {
            align-items: center !important;
            gap: 8px !important;
        }
        .st-key-tr_myteam_bar [data-testid="stTextInputRootElement"],
        .st-key-tr_myteam_bar [data-testid="stTextInputRootElement"] > div,
        .st-key-tr_myteam_bar [data-baseweb="input"],
        .st-key-tr_myteam_bar [data-baseweb="base-input"] {
            background: var(--tr-card-2) !important;
            border: 1px solid var(--tr-border) !important;
            border-radius: 8px !important;
            box-shadow: none !important;
            outline: none !important;
        }
        .st-key-tr_myteam_bar [data-testid="stTextInputRootElement"]:focus-within,
        .st-key-tr_myteam_bar [data-baseweb="input"]:focus-within {
            border-color: var(--tr-primary) !important;
            box-shadow: 0 0 0 1px var(--tr-primary) !important;
        }
        .st-key-tr_myteam_bar [data-testid="stTextInputRootElement"] > div:focus-within,
        .st-key-tr_myteam_bar [data-baseweb="base-input"]:focus-within {
            border-color: transparent !important;
            box-shadow: none !important;
        }
        .st-key-tr_myteam_bar input {
            background: transparent !important;
            color: var(--tr-text) !important;
            font-weight: 600 !important;
            font-size: 13px !important;
            caret-color: var(--tr-primary) !important;
        }
        .st-key-tr_myteam_bar input::placeholder {
            color: var(--tr-muted) !important;
            opacity: 0.8 !important;
        }
        .st-key-tr_myteam_bar [data-testid="InputInstructions"] {
            display: none !important;
        }
        .st-key-tr_myteam_bar [data-testid="stFormSubmitButton"] button {
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
            text-align: center !important;
            border-radius: 8px !important;
            padding: 0 14px !important;
            min-height: 34px !important;
            height: 34px !important;
            line-height: 1.3 !important;
            font-size: 12.5px !important;
            font-weight: 700 !important;
            box-shadow: none !important;
            transition: all 0.15s ease !important;
        }
        .st-key-tr_myteam_bar button > div,
        .st-key-tr_myteam_bar button [data-testid="stMarkdownContainer"] {
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.3 !important;
            overflow: visible !important;
        }
        .st-key-tr_myteam_bar [data-testid="stFormSubmitButton"] button[kind*="primary"],
        .st-key-tr_myteam_bar [data-testid="stBaseButton-primaryFormSubmit"] {
            background: var(--tr-primary) !important;
            color: var(--tr-primary-fg) !important;
            border: 1px solid var(--tr-primary) !important;
        }
        .st-key-tr_myteam_bar [data-testid="stFormSubmitButton"] button[kind*="primary"] p,
        .st-key-tr_myteam_bar [data-testid="stBaseButton-primaryFormSubmit"] p {
            color: var(--tr-primary-fg) !important;
            font-weight: 700 !important;
        }
        .st-key-tr_myteam_bar [data-testid="stFormSubmitButton"] button[kind*="secondary"],
        .st-key-tr_myteam_bar [data-testid="stBaseButton-secondaryFormSubmit"] {
            background: var(--tr-card-2) !important;
            color: var(--tr-muted) !important;
            border: 1px solid var(--tr-border) !important;
        }
        .st-key-tr_myteam_bar [data-testid="stFormSubmitButton"] button[kind*="secondary"]:hover,
        .st-key-tr_myteam_bar [data-testid="stBaseButton-secondaryFormSubmit"]:hover {
            color: var(--tr-text) !important;
            border-color: var(--tr-primary) !important;
        }
        .st-key-tr_myteam_bar [data-testid="stFormSubmitButton"] button p {
            font-size: 12.5px !important;
            font-weight: 700 !important;
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.3 !important;
            overflow: visible !important;
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
        }
        @media (max-width: 1024px) {
            .st-key-tr_tabs_row [data-testid="stHorizontalBlock"] {
                max-width: 100% !important;
                overflow-x: auto !important;
                -webkit-overflow-scrolling: touch !important;
                scrollbar-width: none !important;
            }
            .st-key-tr_tabs_row [data-testid="stHorizontalBlock"]::-webkit-scrollbar {
                display: none !important;
            }
            .st-key-tr_tabs_row button {
                padding: 0 10px !important;
                font-size: 11.8px !important;
            }
        }
        @media (max-width: 640px) {
            .fpl-unified-nav {
                padding: 7px 10px;
                gap: 6px 8px;
                min-height: 36px;
                margin-bottom: 5px;
            }
            .fpl-pl-emblem {
                width: 20px;
                height: 20px;
            }
            .fpl-nav-title {
                font-size: 14.2px;
            }
            .fpl-nav-pill {
                font-size: 10px;
                padding: 1.5px 7px;
            }
            .fpl-upd-meta {
                font-size: 10.5px;
            }
            .st-key-tr_nav_bar {
                padding: 5px 8px !important;
                margin-bottom: 5px !important;
            }
            .st-key-tr_tabs_row [data-testid="stHorizontalBlock"] {
                display: grid !important;
                grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
                width: 100% !important;
                gap: 3px !important;
                padding: 3px !important;
            }
            .st-key-tr_tabs_row [data-testid="stColumn"],
            .st-key-tr_tabs_row [data-testid="stVerticalBlock"],
            .st-key-tr_tabs_row [data-testid="stElementContainer"],
            .st-key-tr_tabs_row [data-testid="stButton"],
            .st-key-tr_tabs_row button {
                width: 100% !important;
                max-width: 100% !important;
                min-width: 0 !important;
            }
            .st-key-tr_tabs_row button {
                display: flex !important;
                align-items: center !important;
                justify-content: center !important;
                text-align: center !important;
                padding: 0 6px !important;
                min-height: 26px !important;
                height: 26px !important;
                font-size: 11px !important;
                font-weight: 800 !important;
                line-height: 1.25 !important;
            }
            .st-key-tr_tabs_row button p {
                font-size: 11px !important;
                font-weight: 800 !important;
                line-height: 1.25 !important;
            }
            .st-key-tr_myteam_bar [data-testid="stFormSubmitButton"] button {
                min-height: 32px !important;
                height: 32px !important;
                line-height: 1.3 !important;
                font-size: 11.5px !important;
            }
            .st-key-tr_myteam_bar [data-testid="stFormSubmitButton"] button p {
                font-size: 11.5px !important;
                line-height: 1.3 !important;
            }
        }
    </style>
    """,
        unsafe_allow_html=True,
    )


def _format_updated_ts(dt_raw) -> str:
    return format_ts_user(dt_raw, round_5min=True, include_tz=True, strip_day_zero=True)


def _safe_float(val, default: float = 0.0, ndigits: int | None = None) -> float:
    try:
        v = float(val)
        if math.isnan(v) or math.isinf(v):
            return default
        return round(v, ndigits) if ndigits is not None else v
    except Exception:
        return default


def _safe_int(val, default: int = 0) -> int:
    try:
        v = float(val)
        if math.isnan(v) or math.isinf(v):
            return default
        return int(round(v))
    except Exception:
        return default


def _safe_str(val, default: str = "") -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return default
    s = str(val).strip()
    return default if s.lower() in ("none", "nan", "nat") else s


def load_team_meta() -> dict[str, dict]:
    return _shared_load_team_meta(extended_colors=True)


def load_fpl_metadata() -> dict:
    return load_shared_fpl_metadata()


def load_players_df() -> pd.DataFrame:
    df = load_shared_fpl_players_df().copy()

    needs_ownership = (
        "top_10k" not in df.columns
        or "top_100k" not in df.columns
        or ((df["top_10k"].fillna(0) == 0).all() and (df["top_100k"].fillna(0) == 0).all())
    )
    if needs_ownership:
        for op in [
            os.path.join(_ROOT_DIR, "streamlit", "fpl_ownership.csv"),
            os.path.join(LOCAL_STREAMLIT_DIR, "fpl_ownership.csv"),
        ]:
            if os.path.exists(op):
                try:
                    df_own = pd.read_csv(op)
                    if "fpl_id" in df_own.columns and "id" in df.columns:
                        df["top_10k"] = df["id"].map(dict(zip(df_own["fpl_id"], df_own["top_10k"]))).fillna(0.0)
                        df["top_100k"] = df["id"].map(dict(zip(df_own["fpl_id"], df_own["top_100k"]))).fillna(0.0)
                    break
                except Exception:
                    pass
    return df


@st.cache_data(ttl=180, max_entries=2)
def load_transfers_history_df() -> pd.DataFrame:
    cols = ["ts", "id", "tin", "tout"]
    try:
        df = api_read_parquet(f"{API_BASE}/fpl_transfers_history", columns=cols)
        if df is not None:
            return df
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_transfers_history_14d.parquet")
    if os.path.exists(local_p):
        try:
            return pd.read_parquet(local_p, columns=cols)
        except Exception:
            pass
    return pd.DataFrame(columns=cols)


@st.cache_data(ttl=180, max_entries=2)
def load_transfers_spark_df() -> pd.DataFrame:
    cols = ["ts", "id", "pcp", "cost"]
    try:
        df = api_read_parquet(f"{API_BASE}/fpl_transfers_history_fine?hours=26&spark_only=true", columns=cols)
        if df is not None:
            return df
    except Exception:
        pass
    full = load_transfers_fine_df()
    if not full.empty:
        keep = [c for c in cols if c in full.columns]
        return full[keep].copy()
    return pd.DataFrame(columns=cols)


@st.cache_data(ttl=180, max_entries=2)
def load_transfers_fine_df() -> pd.DataFrame:
    cols = ["ts", "id", "tin", "tout", "cost", "pcp"]
    try:
        df = api_read_parquet(f"{API_BASE}/fpl_transfers_history_fine", columns=cols)
        if df is not None:
            return df
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_transfers_history_fine.parquet")
    if os.path.exists(local_p):
        try:
            return pd.read_parquet(local_p)
        except Exception:
            pass
    return pd.DataFrame(columns=cols)


@st.cache_data(ttl=180, max_entries=2)
def load_price_history() -> dict:
    try:
        r = api_get(f"{API_BASE}/fpl_price_history", timeout=10)
        if r.ok:
            return r.json()
    except Exception:
        pass
    out = {
        "current_gw": None,
        "daily_events": [],
        "gw_movers": [],
        "season_movers": [],
        "by_gw": {},
        "available_gws": [],
    }
    ph_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_price_changes_history.json")
    if os.path.exists(ph_p):
        try:
            with open(ph_p, "r", encoding="utf-8") as f:
                out["daily_events"] = json.load(f).get("events", []) or []
        except Exception:
            pass
    gw_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_gw_price_history.json")
    if os.path.exists(gw_p):
        try:
            with open(gw_p, "r", encoding="utf-8") as f:
                gdata = json.load(f)
            out["by_gw"] = gdata.get("by_gw", {}) or {}
            out["available_gws"] = sorted(
                [int(k) for k in out["by_gw"].keys() if str(k).isdigit()], reverse=True
            )
        except Exception:
            pass
    return out


@st.cache_data(ttl=120, max_entries=4)
def load_my_team(entry_id: int, _v: int = 2) -> tuple[dict | None, str | None]:
    try:
        r = api_get(f"{API_BASE}/fpl_my_team/{entry_id}", timeout=14)
        if r.ok:
            return r.json(), None
        try:
            detail = r.json().get("detail") or f"HTTP {r.status_code}"
        except Exception:
            detail = f"HTTP {r.status_code}"
        return None, detail
    except Exception as e:
        return None, str(e)


@st.cache_data(ttl=180, max_entries=2)
def build_sparkline_map(fine_df: pd.DataFrame, hourly_df: pd.DataFrame) -> dict[int, list[list]]:
    src = fine_df if not fine_df.empty else hourly_df
    if src.empty or "pcp" not in src.columns:
        return {}
    cols = ["id", "ts", "pcp"] + (["cost"] if "cost" in src.columns else [])
    df = src[cols].copy()
    df["ts"] = pd.to_datetime(df["ts"], errors="coerce")
    df = df.dropna(subset=["ts", "id", "pcp"]).sort_values(["id", "ts"])
    if df.empty:
        return {}
    cutoff = df["ts"].max() - pd.Timedelta(hours=24)
    df = df[df["ts"] >= cutoff]
    has_cost = "cost" in df.columns
    sparks: dict[int, list[list]] = {}
    for pid, grp in df.groupby("id"):
        ts_list = grp["ts"].tolist()
        v_list = grp["pcp"].tolist()
        c_list = grp["cost"].tolist() if has_cost else [None] * len(ts_list)

        pts: list[list] = []
        last_valid_cost: int | None = None
        for t, v, c in zip(ts_list, v_list, c_list):
            if pd.isna(v) or math.isinf(float(v)):
                continue
            pc = 0.0
            if c is not None and pd.notna(c):
                c_int = int(round(float(c)))
                if c_int > 0:
                    if last_valid_cost is not None and c_int != last_valid_cost:
                        pc = round((c_int - last_valid_cost) / 10.0, 1)
                    last_valid_cost = c_int
            lbl = pd.Timestamp(t).strftime("%Y-%m-%dT%H:%M")
            pts.append([lbl, round(float(v), 1), pc] if pc != 0.0 else [lbl, round(float(v), 1)])

        if len(pts) >= 2:
            if len(pts) > 24:
                step = (len(pts) - 1) / 23.0
                keep = {int(round(i * step)) for i in range(24)}
                for b_idx, pt in enumerate(pts):
                    if len(pt) > 2 and pt[2] != 0:
                        keep.add(b_idx)
                        if b_idx > 0:
                            keep.add(b_idx - 1)
                pts = [pts[i] for i in sorted(keep)]
            sparks[int(pid)] = pts
    return sparks


def build_players_payload(df: pd.DataFrame, spark_map: dict[int, list[list]]) -> list[dict]:
    _utz = get_user_tz()
    players = []
    for r in df.to_dict("records"):
        pid = _safe_int(r.get("id"))
        if pid <= 0:
            continue
        pcp = _safe_float(r.get("price_change_percent"), 0.0, 1)
        hr_pct = _safe_float(_safe_float(r.get("price_change_hourly_rate"), 0.0) / 1000.0, 0.0, 2)
        in24 = _safe_int(r.get("transfers_in_24"), 0)
        out24 = _safe_int(r.get("transfers_out_24"), 0)
        raw_sp = spark_map.get(pid, [])
        if raw_sp:
            sp_lbls = shift_iso_labels_to_user_tz([p[0] for p in raw_sp], out_fmt="%d %b %H:%M", user_tz=_utz)
            spark_pts = [[lbl, *pt[1:]] for lbl, pt in zip(sp_lbls, raw_sp)]
        else:
            spark_pts = []
        players.append({
            "id": pid,
            "name": _safe_str(r.get("web_name") or r.get("full_name")),
            "full": _safe_str(r.get("full_name") or r.get("web_name")),
            "team": _safe_str(r.get("team_short_name")).upper(),
            "pos": _safe_str(r.get("element_type")).upper(),
            "ppos": _safe_str(r.get("Play Pos")),
            "cost": _safe_float(r.get("now_cost"), 0.0, 1),
            "sel": _safe_float(r.get("selected_by_percent"), 0.0, 1),
            "t10k": _safe_float(r.get("top_10k"), 0.0, 1),
            "t100k": _safe_float(r.get("top_100k"), 0.0, 1),
            "in24": in24,
            "out24": out24,
            "net24": in24 - out24,
            "inev": _safe_int(r.get("transfers_in_event"), 0),
            "outev": _safe_int(r.get("transfers_out_event"), 0),
            "pcp": pcp,
            "hr": hr_pct,
            "pp1": _safe_float(r.get("pp1"), pcp, 1),
            "l1": _safe_int(r.get("likelihood1"), 0),
            "pp2": _safe_float(r.get("pp2"), pcp, 1),
            "l2": _safe_int(r.get("likelihood2"), 0),
            "pp3": _safe_float(r.get("pp3"), pcp, 1),
            "l3": _safe_int(r.get("likelihood3"), 0),
            "lock": _safe_str(r.get("price_change_locked_until")),
            "cal": bool(r.get("price_change_calibrating", False)),
            "news": _safe_str(r.get("news")),
            "inj": _safe_str(r.get("injury_name")),
            "ret": _safe_str(r.get("expected_return")),
            "yc": _safe_int(r.get("fpl_yellow_cards"), 0),
            "spark": spark_pts,
        })
    return players


@st.cache_data(ttl=180, max_entries=2)
def build_activity_series(hourly_df: pd.DataFrame, fine_df: pd.DataFrame) -> dict:
    # 1) Hourly 14d series
    hourly_out = {"ts": [], "series": {}}
    if not hourly_df.empty:
        df = hourly_df[["ts", "id", "tin", "tout"]].copy()
        df["ts"] = pd.to_datetime(df["ts"], errors="coerce")
        df = df.dropna(subset=["ts", "id"]).sort_values(["id", "ts"])
        if not df.empty:
            ts_unique = sorted(df["ts"].unique())
            ts_idx_map = {t: i for i, t in enumerate(ts_unique)}
            ts_labels = [pd.Timestamp(t).strftime("%Y-%m-%dT%H:%M") for t in ts_unique]
            df["in_hr"] = df.groupby("id")["tin"].diff().fillna(0).clip(lower=0).astype(int)
            df["out_hr"] = df.groupby("id")["tout"].diff().fillna(0).clip(lower=0).astype(int)
            df["ts_i"] = df["ts"].map(ts_idx_map).astype(int)

            h_series: dict[str, list[list[int]]] = {}
            for pid, grp in df.groupby("id"):
                active = grp[(grp["in_hr"] > 0) | (grp["out_hr"] > 0)]
                if not active.empty:
                    h_series[str(int(pid))] = [
                        [int(r.ts_i), int(r.in_hr), int(r.out_hr)]
                        for r in active.itertuples(index=False)
                    ]
            hourly_out = {"ts": ts_labels, "series": h_series}

    # 2) Exact 15-minute marks (:00, :15, :30, :45) up to 72h
    fine_out = {"ts": [], "series": {}}
    if not fine_df.empty:
        fdf = fine_df[["ts", "id", "tin", "tout"]].copy()
        fdf["ts"] = pd.to_datetime(fdf["ts"], errors="coerce")
        fdf = fdf.dropna(subset=["ts", "id"]).sort_values(["id", "ts"])
        if not fdf.empty:
            t_max = fdf["ts"].max()
            fdf = fdf[fdf["ts"] >= t_max - pd.Timedelta(hours=72)].copy()
            fdf["ts_15"] = fdf["ts"].dt.floor("15min")
            # Keep the earliest snapshot inside each 15-minute slot so :00/:15/:30/:45 align to exact boundaries
            fdf = fdf.sort_values(["id", "ts"]).drop_duplicates(subset=["id", "ts_15"], keep="first")
            ts_totals = fdf.groupby("ts_15")["tin"].sum().sort_index()
            if len(ts_totals) >= 2:
                keep_mask = [True] + [
                    bool(ts_totals.iloc[i] > ts_totals.iloc[i - 1])
                    for i in range(1, len(ts_totals))
                ]
                kept_ts = list(ts_totals.index[keep_mask])
                if len(kept_ts) >= 2:
                    fdf = fdf[fdf["ts_15"].isin(kept_ts)].sort_values(["id", "ts_15"]).copy()
                    fdf["in_15"] = fdf.groupby("id")["tin"].diff().fillna(0).clip(lower=0).astype(int)
                    fdf["out_15"] = fdf.groupby("id")["tout"].diff().fillna(0).clip(lower=0).astype(int)
                    # Drop baseline timestamp so index 0 is the first 15m interval
                    base_ts = kept_ts[0]
                    update_ts = kept_ts[1:]
                    ts_idx_15 = {t: i for i, t in enumerate(update_ts)}
                    f_labels = [pd.Timestamp(t).strftime("%Y-%m-%dT%H:%M") for t in update_ts]
                    fdf = fdf[fdf["ts_15"] > base_ts].copy()
                    fdf["ts_i"] = fdf["ts_15"].map(ts_idx_15).astype(int)

                    f_series: dict[str, list[list[int]]] = {}
                    for pid, grp in fdf.groupby("id"):
                        active = grp[(grp["in_15"] > 0) | (grp["out_15"] > 0)]
                        if not active.empty:
                            f_series[str(int(pid))] = [
                                [int(r.ts_i), int(r.in_15), int(r.out_15)]
                                for r in active.itertuples(index=False)
                            ]
                    fine_out = {"ts": f_labels, "series": f_series}

    return {"hourly": hourly_out, "fine15": fine_out}


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<style>
  :root {
    --bg: #ffffff;
    --card: #ffffff;
    --card-2: #f8fafc;
    --border: rgba(15, 23, 42, 0.11);
    --text: #0f172a;
    --muted: #64748b;
    --primary: #0369a1;
    --primary-fg: #ffffff;
    --green: #047857;
    --green-soft: rgba(5, 150, 105, 0.13);
    --amber: #b45309;
    --amber-soft: rgba(217, 119, 6, 0.13);
    --red: #dc2626;
    --red-soft: rgba(220, 38, 38, 0.12);
    --shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    font-size: 13px;
    line-height: 1.4;
    font-variant-numeric: tabular-nums;
    -webkit-font-smoothing: antialiased;
    overflow-x: hidden;
  }
  button, input, select { font-family: inherit; }
  .tabular { font-variant-numeric: tabular-nums; }
  .shell {
    width: 100%;
    max-width: 1560px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 2px 1px 14px 1px;
  }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: var(--shadow);
  }
  .tbl-card { overflow: hidden; }
  .spark-td { padding: 6px 6px !important; width: 104px; white-space: nowrap; }
  .spark-hit {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 5px;
    padding: 2px 4px;
    border-radius: 6px;
    cursor: crosshair;
  }
  .spark-delta {
    font-size: 10.8px;
    font-weight: 700;
    min-width: 40px;
    text-align: right;
    line-height: 1;
  }
  .spark-hit:hover { background: var(--card-2); }
  .spark-tip {
    position: fixed;
    pointer-events: none;
    background: var(--card);
    border: 1px solid var(--border);
    box-shadow: 0 6px 20px rgba(15, 23, 42, 0.16);
    border-radius: 10px;
    padding: 9px 11px;
    font-size: 11.5px;
    z-index: 999;
    display: none;
    min-width: 196px;
  }

  /* KPI Grid */
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px;
  }
  .kpi-card {
    padding: 11px 13px;
    display: flex;
    flex-direction: column;
    gap: 4px;
    cursor: default;
    transition: border-color 0.15s ease, transform 0.12s ease;
  }
  .kpi-card.clickable { cursor: pointer; }
  .kpi-card.clickable:hover { border-color: var(--primary); transform: translateY(-1px); }
  .kpi-card.active-kpi { border-color: var(--primary); background: var(--card-2); }
  .kpi-lbl {
    font-size: 10.4px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .kpi-val {
    font-size: 20px;
    font-weight: 800;
    letter-spacing: -0.02em;
    line-height: 1.15;
  }
  .kpi-sub {
    font-size: 11.2px;
    color: var(--muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .c-green { color: var(--green); }
  .c-red { color: var(--red); }
  .c-amber { color: var(--amber); }
  .c-primary { color: var(--primary); }
  .c-muted { color: var(--muted); }

  /* Filter Toolbar */
  .toolbar {
    padding: 10px 12px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .ctrl-group {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
  .mob-flex-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
  .pill-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    text-align: center;
    line-height: 1.2;
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--muted);
    height: 29px;
    padding: 0 11px;
    border-radius: 8px;
    font-size: 11.6px;
    font-weight: 700;
    cursor: pointer;
    transition: all 0.14s ease;
    white-space: nowrap;
  }
  .pill-btn:hover { color: var(--text); border-color: var(--primary); }
  .pill-btn.active {
    background: var(--primary);
    color: var(--primary-fg);
    border-color: var(--primary);
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.12);
  }
  .pill-btn.green.active { background: var(--green); border-color: var(--green); color: #fff; }
  .pill-btn.red.active { background: var(--red); border-color: var(--red); color: #fff; }
  .inp, .sel {
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--text);
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12.5px;
    font-weight: 600;
    font-family: inherit;
    outline: none;
  }
  .inp:focus, .sel:focus { border-color: var(--primary); }
  .inp-search { min-width: 190px; }

  /* Table */
  .tbl-wrap { overflow-x: auto; }
  table.tr-tbl {
    width: 100%;
    border-collapse: collapse;
    font-size: 12.8px;
  }
  table.tr-tbl th {
    text-align: left;
    padding: 8px 10px;
    font-size: 10.6px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    background: var(--card-2);
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
    user-select: none;
  }
  table.tr-tbl th.sortable { cursor: pointer; }
  table.tr-tbl th.sortable:hover { color: var(--text); }
  table.tr-tbl th.num, table.tr-tbl td.num { text-align: right; }
  table.tr-tbl th.ctr, table.tr-tbl td.ctr { text-align: center; }
  table.tr-tbl tbody tr.p-row {
    border-bottom: 1px solid var(--border);
    cursor: pointer;
    transition: background 0.1s ease;
  }
  table.tr-tbl tbody tr.p-row:hover { background: var(--card-2); }
  table.tr-tbl td {
    padding: 8px 10px;
    vertical-align: middle;
    white-space: nowrap;
  }
  .p-cell {
    display: flex;
    align-items: center;
    gap: 9px;
    min-width: 160px;
  }
  .crest-ico {
    position: relative;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 22px;
    height: 22px;
    flex-shrink: 0;
  }
  .crest-img {
    width: 100%;
    height: 100%;
    object-fit: contain;
    display: block;
    filter: drop-shadow(0 0 1px rgba(128, 128, 128, 0.45));
  }
  .team-dot {
    width: 10px;
    height: 10px;
    border-radius: 999px;
    display: inline-block;
    flex-shrink: 0;
  }
  .p-meta { display: flex; flex-direction: column; line-height: 1.25; }
  .p-name { font-weight: 700; color: var(--text); display: flex; align-items: center; gap: 5px; }
  .p-sub { font-size: 11px; color: var(--muted); font-weight: 600; }
  .swap-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 18px;
    height: 18px;
    padding: 0;
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--primary);
    border-radius: 5px;
    cursor: pointer;
    opacity: 0;
    flex-shrink: 0;
    transition: opacity 0.12s ease, border-color 0.12s ease, background 0.12s ease;
  }
  .swap-btn svg { display: block; width: 11px; height: 11px; }
  .swap-btn.is-swapped {
    opacity: 1;
    background: var(--amber-soft);
    color: var(--amber);
    border-color: rgba(245, 158, 11, 0.4);
  }
  tr.p-row:hover .swap-btn, .swap-btn:focus-visible { opacity: 1; }
  .swap-btn:hover { border-color: var(--primary); background: var(--primary); color: var(--primary-fg); }
  .swap-modal {
    position: fixed;
    inset: 0;
    background: rgba(15, 23, 42, 0.48);
    display: none;
    align-items: flex-start;
    justify-content: center;
    padding: 40px 14px 14px 14px;
    z-index: 1000;
  }
  .swap-modal.open { display: flex; }
  .swap-dialog {
    width: 100%;
    max-width: 420px;
    max-height: 82vh;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: 0 16px 38px rgba(15, 23, 42, 0.28);
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }
  .swap-dlg-hdr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 11px 14px;
    border-bottom: 1px solid var(--border);
    background: var(--card-2);
    font-weight: 800;
    font-size: 13px;
  }
  .swap-dlg-close {
    border: none;
    background: none;
    color: var(--muted);
    font-size: 18px;
    font-weight: 700;
    cursor: pointer;
    line-height: 1;
    padding: 2px 6px;
  }
  .swap-dlg-close:hover { color: var(--text); }
  .swap-dlg-body {
    padding: 10px 12px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    overflow: hidden;
  }
  .swap-list {
    overflow-y: auto;
    max-height: 330px;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .swap-opt {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 7px 9px;
    border-radius: 8px;
    background: var(--card-2);
    border: 1px solid transparent;
    cursor: pointer;
    font-size: 12.2px;
  }
  .swap-opt:hover { border-color: var(--primary); }
  .swap-restore {
    border: 1px dashed var(--primary);
    background: transparent;
    color: var(--primary);
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
    text-align: left;
  }
  .swap-restore:hover { background: var(--card-2); }
  .badge {
    display: inline-flex;
    align-items: center;
    padding: 1px 6px;
    border-radius: 999px;
    font-size: 9.8px;
    font-weight: 700;
    letter-spacing: 0.02em;
  }
  .b-lock { background: var(--amber-soft); color: var(--amber); }
  .b-cal { background: var(--card-2); color: var(--muted); border: 1px solid var(--border); }
  .b-inj { background: var(--red-soft); color: var(--red); }
  .b-cap { background: var(--primary); color: var(--primary-fg); }
  .b-xi { background: rgba(16, 185, 129, 0.14); color: var(--green); }
  .b-bench { background: var(--card-2); color: var(--muted); border: 1px solid var(--border); }
  .yc-risk {
    display: inline-block;
    width: 8.5px;
    height: 11.5px;
    border-radius: 2px;
    background: #facc15;
    border: 1px solid #ca8a04;
    vertical-align: -1.5px;
    flex-shrink: 0;
    box-shadow: 0 0.5px 1px rgba(0, 0, 0, 0.18);
  }
  table.tr-tbl tbody tr.p-row.owned-row { background: rgba(2, 132, 199, 0.055); }
  table.tr-tbl tbody tr.p-row.owned-row:hover { background: var(--card-2); }

  /* Progress Bar */
  .prog-wrap {
    display: flex;
    flex-direction: column;
    align-items: center;
    margin: 0 auto;
    gap: 3px;
    min-width: 110px;
  }
  .prog-val { font-weight: 800; font-size: 12.5px; }
  .prog-track {
    width: 108px;
    height: 6px;
    border-radius: 999px;
    background: var(--card-2);
    border: 1px solid var(--border);
    overflow: hidden;
  }
  .prog-fill {
    height: 100%;
    border-radius: 999px;
    transition: width 0.2s ease;
  }
  .fill-pos { background: linear-gradient(90deg, #10b981, #059669); }
  .fill-neg { background: linear-gradient(90deg, #fb7185, #e11d48); }
  .fill-hot { box-shadow: 0 0 8px rgba(16, 185, 129, 0.5); }

  /* Forecast Pill */
  .fc-pill {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 8px;
    border-radius: 7px;
    font-size: 11.5px;
    font-weight: 700;
    border: 1px solid var(--border);
    background: var(--card-2);
  }
  .fc-tonight-pos { background: var(--green-soft); color: var(--green); border-color: rgba(16,185,129,0.35); }
  .fc-tonight-neg { background: var(--red-soft); color: var(--red); border-color: rgba(244,63,94,0.35); }
  .fc-soon { background: var(--amber-soft); color: var(--amber); border-color: rgba(245,158,11,0.35); }

  /* Expandable detail row */
  tr.det-row td {
    background: var(--card-2);
    padding: 9px 14px;
    border-bottom: 1px solid var(--border);
    white-space: normal;
  }
  .det-grid {
    display: flex;
    flex-wrap: wrap;
    gap: 14px;
    align-items: center;
    font-size: 12px;
  }
  .det-item { display: flex; flex-direction: column; gap: 1px; }
  .det-k { font-size: 10.5px; color: var(--muted); font-weight: 700; text-transform: uppercase; }
  .det-v { font-weight: 700; }

  /* Banner & Empty states */
  .banner {
    padding: 10px 14px;
    border-radius: 10px;
    font-size: 12.5px;
    font-weight: 600;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .banner-warn { background: var(--amber-soft); color: var(--amber); border: 1px solid rgba(245,158,11,0.3); }
  .empty-box {
    padding: 32px 18px;
    text-align: center;
    color: var(--muted);
    font-size: 13px;
  }
  .section-hdr {
    padding: 8px 12px;
    font-size: 11.4px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    background: var(--card-2);
    border-bottom: 1px solid var(--border);
    border-radius: 11px 11px 0 0;
  }

  /* Price History two-col feed */
  .hist-day-card { padding: 12px 14px; display: flex; flex-direction: column; gap: 10px; }
  .hist-day-hdr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-weight: 800;
    font-size: 13.5px;
    border-bottom: 1px solid var(--border);
    padding-bottom: 7px;
  }
  .hist-cols {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
  .hist-col-hdr {
    font-size: 11.5px;
    font-weight: 800;
    text-transform: uppercase;
    margin-bottom: 6px;
    display: flex;
    align-items: center;
    gap: 5px;
  }
  .hist-list { display: flex; flex-direction: column; gap: 5px; }
  .hist-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: nowrap;
    gap: 8px;
    padding: 6px 9px;
    border-radius: 8px;
    background: var(--card-2);
    border: 1px solid transparent;
    font-size: 12.5px;
  }
  .hist-item.owned-row {
    background: rgba(2, 132, 199, 0.065);
    border-color: rgba(2, 132, 199, 0.30);
  }
  .hist-left {
    display: flex;
    align-items: center;
    gap: 7px;
    min-width: 0;
    flex: 1;
    overflow: hidden;
  }
  .hist-name-wrap {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .hist-right {
    flex-shrink: 0;
    white-space: nowrap;
    font-weight: 700;
  }

  /* Transfer Activity chart */
  .chart-card { padding: 14px; display: flex; flex-direction: column; gap: 12px; }
  .chart-head {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .act-top-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px 12px;
    width: 100%;
  }
  .act-ctrl-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
  .act-combo {
    position: relative;
    flex: 0 1 265px;
    min-width: 210px;
  }
  .act-combo-inp {
    width: 100%;
    padding-right: 26px;
  }
  .act-combo-inp:focus {
    border-color: var(--primary);
  }
  .act-combo-arrow {
    position: absolute;
    right: 9px;
    top: 50%;
    transform: translateY(-50%);
    pointer-events: none;
    color: var(--muted);
    font-size: 10px;
  }
  .act-combo-menu {
    position: absolute;
    top: calc(100% + 4px);
    left: 0;
    right: 0;
    min-width: 255px;
    max-height: 270px;
    overflow-y: auto;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    box-shadow: 0 10px 26px rgba(15, 23, 42, 0.16);
    padding: 4px;
    z-index: 60;
    display: none;
  }
  .act-combo-opt {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 6px 8px;
    border-radius: 7px;
    cursor: pointer;
    font-size: 12px;
  }
  .act-combo-opt:hover, .act-combo-opt.hi {
    background: var(--card-2);
  }
  .act-combo-left {
    display: flex;
    align-items: center;
    gap: 7px;
    min-width: 0;
    flex: 1;
    overflow: hidden;
  }
  .act-combo-name {
    font-weight: 700;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .act-combo-sub {
    font-size: 10.5px;
    color: var(--muted);
    font-weight: 600;
    white-space: nowrap;
  }
  .chip-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    width: 100%;
    padding-top: 7px;
    border-top: 1px dashed var(--border);
  }
  .cmp-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 9px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 700;
    background: var(--card-2);
    border: 1px solid var(--border);
  }
  .cmp-dot { width: 8px; height: 8px; border-radius: 999px; display: inline-block; }
  .cmp-x {
    cursor: pointer;
    opacity: 0.7;
    font-weight: 900;
    border: none;
    background: none;
    color: inherit;
    font-size: 13px;
    line-height: 1;
  }
  .cmp-x:hover { opacity: 1; }
  .svg-wrap { position: relative; width: 100%; }
  .act-svg {
    width: 100%;
    height: auto;
    display: block;
  }
  .chart-tip {
    position: absolute;
    pointer-events: none;
    background: var(--card);
    border: 1px solid var(--border);
    box-shadow: var(--shadow);
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 11.5px;
    z-index: 20;
    display: none;
    min-width: 165px;
  }
  .show-more-bar {
    padding: 10px;
    text-align: center;
    border-top: 1px solid var(--border);
  }

  @media (max-width: 900px) {
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .hide-md { display: none !important; }
  }
  @media (max-width: 640px) {
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; }
    .kpi-card { padding: 8px 10px; }
    .kpi-val { font-size: 17.5px; }
    .kpi-sub { font-size: 10.2px; }
    .toolbar { padding: 8px 9px; gap: 6px; }
    .pill-btn { height: auto; padding: 3.5px 7px; font-size: 10.8px; }
    .ctrl-group { width: 100%; gap: 5px; }
    .mob-grid-3 { display: grid !important; grid-template-columns: repeat(3, minmax(0, 1fr)) !important; width: 100%; }
    .mob-grid-4 { display: grid !important; grid-template-columns: repeat(4, minmax(0, 1fr)) !important; width: 100%; }
    .mob-grid-5 { display: grid !important; grid-template-columns: repeat(5, minmax(0, 1fr)) !important; width: 100%; }
    .mob-grid-3 .pill-btn, .mob-grid-4 .pill-btn, .mob-grid-5 .pill-btn {
      width: 100%;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      text-align: center;
      line-height: 1.2;
      padding: 6px 3px;
      font-size: 11px;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .mob-flex-row { display: flex; flex-wrap: nowrap; width: 100%; gap: 5px; align-items: center; }
    .mob-flex-row .pill-btn { flex: 1; display: inline-flex; align-items: center; justify-content: center; text-align: center; line-height: 1.2; padding: 6px 4px; font-size: 11px; }
    .mob-flex-row .sel { flex: 0 0 auto; padding: 5px 7px; font-size: 11.5px; }
    .mob-flex-row .inp-search { min-width: 0; flex: 1; width: auto; }
    .chart-card { padding: 10px; gap: 10px; }
    .chart-head { gap: 7px; }
    .act-top-bar { flex-direction: column; align-items: stretch; gap: 6px; }
    .act-combo { flex: 1 1 auto; width: 100%; max-width: 100%; min-width: 0; }
    .act-combo-menu { min-width: 100%; }
    .chip-row { width: 100%; padding-top: 6px; }
    .act-ctrl-bar { width: 100%; flex-direction: column; align-items: stretch; gap: 6px; }
    .act-spacer { display: none; }
    .hide-sm { display: none !important; }
    .inp-search { min-width: 0; width: 100%; flex: 1 1 100%; }
    .hist-cols { grid-template-columns: 1fr; }
    table.tr-tbl td, table.tr-tbl th { padding: 7px 6px; font-size: 12px; }
    .prog-wrap { min-width: 78px; }
    .prog-track { width: 74px; }
    .p-cell { min-width: 130px; gap: 7px; }
    .swap-btn { opacity: 0.72; width: 16px; height: 16px; border-radius: 4px; }
    .swap-btn svg { width: 10px; height: 10px; }
    .hist-item { padding: 6px 8px; font-size: 11.8px; }
    .hist-right { font-size: 11.3px; }
  }
</style>
</head>
<body>
  <div id="app" class="shell"></div>
  <div id="spark-tip" class="spark-tip"></div>
  <div id="swap-modal" class="swap-modal"></div>
  <script>
    const DATA = __BUNDLE_JSON__;
    const PLAYERS = DATA.players || [];
    const PMAP = Object.fromEntries(PLAYERS.map(p => [p.id, p]));
    const TEAMS = DATA.teams || {};
    const TAB = DATA.tab || "prices";

    const actRoot = DATA.activity || {};
    const actHourly = actRoot.hourly || { ts: [], series: {} };
    const actFine15 = actRoot.fine15 || { ts: [], series: {} };

    const phRoot = DATA.price_history || {};
    const availGws = phRoot.available_gws || [];
    const defGw = phRoot.current_gw || (availGws.length ? availGws[0] : null);

    const TR_STORE_KEY = "fpl_transfer_room_ui_v1";
    const ui = {
      isLight: true,
      themeSig: "",
      // Price changes / My team shared table controls
      dir: "all",       // all | risers | fallers | tonight | locked
      pos: "ALL",
      team: "ALL",
      search: "",
      sortCol: "pcp",
      sortAsc: false,
      showAll: false,
      expandedId: null,
      // Price history
      histView: "daily",
      histGw: defGw ? String(defGw) : "",
      histDir: "all",
      histSearch: "",
      // Transfer activity
      actPlayers: [],
      actMode: (actFine15.ts || []).length >= 2 ? "fine15" : "hourly",
      actWindow: (actHourly.ts || []).length <= 30 ? 24 : 168,
      actWin15: 24,        // 6 | 12 | 24 | 48 (hours)
      leadTab: "in24",     // in24 | out24 | netIn | netOut
      actSearch: "",
      actTeam: "ALL",
    };

    function getStore() {
      try {
        if (window.parent && window.parent !== window && window.parent.sessionStorage) {
          return window.parent.sessionStorage;
        }
      } catch (_) {}
      try { return window.sessionStorage; } catch (_) {}
      return null;
    }

    let hasSavedActPlayers = false;
    (function loadUi() {
      const store = getStore();
      if (!store) return;
      try {
        const raw = store.getItem(TR_STORE_KEY);
        if (!raw) return;
        const s = JSON.parse(raw);
        if (!s || typeof s !== "object") return;
        if (s.dir) ui.dir = s.dir;
        if (s.pos) ui.pos = s.pos;
        if (s.team) ui.team = s.team;
        if (typeof s.search === "string") ui.search = s.search;
        if (s.sortCol) ui.sortCol = (s.sortCol === "sel") ? "t10k" : s.sortCol;
        if (typeof s.sortAsc === "boolean") ui.sortAsc = s.sortAsc;
        if (typeof s.showAll === "boolean") ui.showAll = s.showAll;
        if (Number(s.histViewVer || 0) >= 2 && (s.histView === "daily" || s.histView === "gw" || s.histView === "season")) ui.histView = s.histView;
        if (typeof s.histGw === "string" && s.histGw) ui.histGw = s.histGw;
        if (s.histDir) ui.histDir = s.histDir;
        if (typeof s.histSearch === "string") ui.histSearch = s.histSearch;
        if (Array.isArray(s.actPlayers)) {
          ui.actPlayers = s.actPlayers.map(Number).filter(id => PMAP[id]).slice(0, 10);
          hasSavedActPlayers = true;
        }
        if (Number(s.actModeVer || 0) >= 2 && (s.actMode === "hourly" || s.actMode === "cumulative" || (s.actMode === "fine15" && (actFine15.ts || []).length >= 2))) {
          ui.actMode = s.actMode;
        }
        if (Number.isFinite(Number(s.actWindow)) && Number(s.actWindow) > 0) ui.actWindow = Number(s.actWindow);
        if (Number.isFinite(Number(s.actWin15)) && Number(s.actWin15) > 0) ui.actWin15 = Number(s.actWin15);
        if (["in24", "out24", "netIn", "netOut"].includes(s.leadTab)) ui.leadTab = s.leadTab;
        if (typeof s.actSearch === "string") ui.actSearch = s.actSearch;
        if (s.actTeam) ui.actTeam = s.actTeam;
      } catch (_) {}
    })();

    function saveUi() {
      const store = getStore();
      if (!store) return;
      try {
        store.setItem(TR_STORE_KEY, JSON.stringify({
          dir: ui.dir,
          pos: ui.pos,
          team: ui.team,
          search: ui.search,
          sortCol: ui.sortCol,
          sortAsc: ui.sortAsc,
          showAll: ui.showAll,
          histView: ui.histView,
          histViewVer: 2,
          histGw: ui.histGw,
          histDir: ui.histDir,
          histSearch: ui.histSearch,
          actPlayers: ui.actPlayers,
          actMode: ui.actMode,
          actModeVer: 2,
          actWindow: ui.actWindow,
          actWin15: ui.actWin15,
          leadTab: ui.leadTab,
          actSearch: ui.actSearch,
          actTeam: ui.actTeam,
        }));
      } catch (_) {}
    }

    if (!hasSavedActPlayers && !ui.actPlayers.length && PLAYERS.length > 0) {
      const topDefault = [...PLAYERS].sort((a, b) => (b.in24 + b.out24) - (a.in24 + a.out24))[0];
      if (topDefault) ui.actPlayers = [topDefault.id];
    }

    const CMP_COLORS = [
      "#0369a1", "#c2410c", "#15803d", "#dc2626", "#7c3aed",
      "#be185d", "#0f766e", "#a16207", "#8b5a2b", "#475569"
    ];

    function esc(s) {
      return String(s ?? "").replace(/[&<>"']/g, m => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[m]));
    }
    const NEXT_GW = Number(DATA.next_gw || (Number(DATA.current_gw || 15) + 1));
    function ycRiskInfo(yc) {
      const n = Number(yc || 0);
      if (n === 4 && NEXT_GW <= 19) return "4 yellow cards · 1 away from 1-match ban (through GW19)";
      if (n === 9 && NEXT_GW <= 32) return "9 yellow cards · 1 away from 2-match ban (through GW32)";
      if (n === 14) return "14 yellow cards · 1 away from 3-match ban";
      return "";
    }
    function ycBadgeHTML(yc) {
      const tip = ycRiskInfo(yc);
      return tip ? `<span class="yc-risk" title="${esc(tip)}"></span>` : "";
    }
    function fmtNum(n) {
      return Number(n || 0).toLocaleString("en-US");
    }
    function fmtSignedPct(v, digits = 1) {
      const n = Number(v || 0);
      return (n > 0 ? "+" : "") + n.toFixed(digits) + "%";
    }
    function fmtSignedInt(n) {
      const v = Math.round(Number(n || 0));
      return (v > 0 ? "+" : "") + fmtNum(v);
    }

    function parseRgba(str) {
      const m = String(str || "").match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([0-9.]+))?\)/i);
      if (!m) return null;
      return [parseInt(m[1], 10), parseInt(m[2], 10), parseInt(m[3], 10), m[4] !== undefined ? parseFloat(m[4]) : 1];
    }
    function detectParentTheme() {
      let bgRgb = null, textRgb = null, secRgb = null;
      try {
        const doc = window.parent && window.parent.document;
        if (doc) {
          for (const el of [
            doc.querySelector('[data-testid="stMain"]'),
            doc.querySelector('[data-testid="stApp"]'),
            doc.querySelector('[data-testid="stAppViewContainer"]'),
            doc.body,
          ]) {
            if (!el) continue;
            const cs = window.parent.getComputedStyle(el);
            const parsed = parseRgba(cs.backgroundColor);
            if (parsed && parsed[3] >= 0.1) {
              bgRgb = parsed;
              textRgb = parseRgba(cs.color);
              break;
            }
          }
          const sb = doc.querySelector('[data-testid="stSidebar"] > div') || doc.querySelector('[data-testid="stSidebar"]');
          if (sb) {
            const pSb = parseRgba(window.parent.getComputedStyle(sb).backgroundColor);
            if (pSb && pSb[3] >= 0.1) secRgb = pSb;
          }
        }
      } catch (_) {}
      let isLight;
      if (bgRgb) {
        const lum = (0.299 * bgRgb[0] + 0.587 * bgRgb[1] + 0.114 * bgRgb[2]) / 255;
        isLight = lum > 0.55;
      } else {
        isLight = !(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
      }
      const bgStr = bgRgb ? `rgb(${bgRgb[0]},${bgRgb[1]},${bgRgb[2]})` : (isLight ? "#ffffff" : "#0e1117");
      const textStr = textRgb ? `rgb(${textRgb[0]},${textRgb[1]},${textRgb[2]})` : (isLight ? "#1e293b" : "#fafafa");
      const secStr = secRgb ? `rgb(${secRgb[0]},${secRgb[1]},${secRgb[2]})` : (isLight ? "#f1f4f9" : "#262730");
      return { isLight, bgStr, textStr, secStr, sig: `${isLight}|${bgStr}|${secStr}` };
    }
    function applyTheme(shouldRerender = true) {
      const info = detectParentTheme();
      const changed = info.sig !== ui.themeSig;
      ui.themeSig = info.sig;
      ui.isLight = info.isLight;

      const cardCol = info.isLight ? "#ffffff" : "#161b26";
      const card2Col = info.isLight ? "#f8fafc" : "#1e2536";
      const textCol = info.isLight ? "#0f172a" : "#f1f5f9";
      const borderCol = info.isLight ? "rgba(15, 23, 42, 0.11)" : "rgba(255, 255, 255, 0.11)";
      const mutedCol = info.isLight ? "#64748b" : "#94a3b8";
      const priCol = info.isLight ? "#0284c7" : "#38bdf8";
      const priFg = info.isLight ? "#ffffff" : "#082f49";
      const shadowCol = info.isLight ? "0 1px 3px rgba(15, 23, 42, 0.05)" : "0 1px 3px rgba(0, 0, 0, 0.25)";

      const r = document.documentElement.style;
      r.setProperty("--bg", info.bgStr);
      r.setProperty("--text", textCol);
      r.setProperty("--card-2", card2Col);
      r.setProperty("--card", cardCol);
      r.setProperty("--border", borderCol);
      r.setProperty("--muted", mutedCol);
      r.setProperty("--primary", priCol);
      r.setProperty("--primary-fg", priFg);
      r.setProperty("--shadow", shadowCol);
      if (info.isLight) {
        r.setProperty("--green", "#047857");
        r.setProperty("--green-soft", "rgba(5, 150, 105, 0.13)");
        r.setProperty("--amber", "#b45309");
        r.setProperty("--amber-soft", "rgba(217, 119, 6, 0.13)");
        r.setProperty("--red", "#dc2626");
        r.setProperty("--red-soft", "rgba(220, 38, 38, 0.12)");
      } else {
        r.setProperty("--green", "#10b981");
        r.setProperty("--green-soft", "rgba(16, 185, 129, 0.16)");
        r.setProperty("--amber", "#fbbf24");
        r.setProperty("--amber-soft", "rgba(251, 191, 36, 0.16)");
        r.setProperty("--red", "#fb7185");
        r.setProperty("--red-soft", "rgba(251, 113, 133, 0.16)");
      }

      // Sync exact nav-bar tokens to Streamlit parent document
      try {
        const pr = window.parent.document.documentElement.style;
        pr.setProperty("--tr-card", cardCol);
        pr.setProperty("--tr-card-2", card2Col);
        pr.setProperty("--tr-border", borderCol);
        pr.setProperty("--tr-text", textCol);
        pr.setProperty("--tr-muted", mutedCol);
        pr.setProperty("--tr-primary", priCol);
        pr.setProperty("--tr-primary-fg", priFg);
        pr.setProperty("--tr-shadow", shadowCol);
      } catch (_) {}

      if (shouldRerender && changed) render();
    }

    function updateFrameHeight() {
      const app = document.getElementById("app");
      if (!app) return;
      const h = Math.ceil(app.scrollHeight) + 18;
      try { if (window.frameElement) window.frameElement.style.height = h + "px"; } catch (_) {}
      try { window.parent.postMessage({ isStreamlitMessage: true, type: "streamlit:setFrameHeight", height: h }, "*"); } catch (_) {}
    }

    function teamColor(code) {
      const t = TEAMS[code];
      if (!t) return ui.isLight ? "#0284c7" : "#38bdf8";
      return ui.isLight ? t.color_light : t.color_dark;
    }
    function crestHTML(code, size = 22) {
      const t = TEAMS[code];
      const dot = `<span class="team-dot" style="background:${teamColor(code)};"></span>`;
      if (!t || !t.logo) return `<span class="crest-ico" style="width:${size}px;height:${size}px;">${dot}</span>`;
      return `<span class="crest-ico" style="width:${size}px;height:${size}px;"><img class="crest-img" src="${t.logo}" alt="${esc(code)}" onerror="this.style.display='none';this.nextElementSibling.style.display='inline-block';" /><span class="team-dot" style="display:none;background:${teamColor(code)};"></span></span>`;
    }
    const _FPL_FLAG_SLUGS = { EN: "gb-eng", SC: "gb-sct", WA: "gb-wls", NI: "gb-nir" };
    function flagHTML(code, name, w = 18) {
      const c = String(code || "").trim().toUpperCase();
      if (!c) return "";
      const slug = _FPL_FLAG_SLUGS[c] || c.toLowerCase();
      const h = Math.round(w * 0.72);
      const title = esc(name || c);
      return `<img src="https://flagcdn.com/w40/${slug}.png" srcset="https://flagcdn.com/w80/${slug}.png 2x" width="${w}" height="${h}" alt="${title}" title="${title}" style="object-fit:cover;vertical-align:-2px;border-radius:2px;box-shadow:0 0 0 1px rgba(15,23,42,0.12);margin-right:6px;flex-shrink:0;" onerror="this.style.display='none'" />`;
    }

    function parseSparkPts(arr) {
      return (arr || []).map(pt =>
        Array.isArray(pt)
          ? { t: pt[0] || "", v: Number(pt[1]), pc: Number(pt[2] || 0) }
          : { t: "", v: Number(pt), pc: 0 }
      );
    }

    function splitSparkSegments(pts) {
      const segs = [];
      let cur = [];
      pts.forEach((pt, idx) => {
        if (idx > 0 && pt.pc !== 0 && cur.length > 0) {
          segs.push(cur);
          cur = [];
        }
        cur.push({ ...pt, idx });
      });
      if (cur.length > 0) segs.push(cur);
      return segs;
    }

    function sparklineSVG(arr, pcp, pid) {
      const pts = parseSparkPts(arr);
      if (pts.length < 2) {
        return `<span style="color:var(--muted);font-size:11px;" title="24h trend builds from 10-minute snapshots">—</span>`;
      }
      const w = 48, h = 18, pad = 2;
      const vals = pts.map(x => x.v);
      const mn = Math.min(...vals), mx = Math.max(...vals);
      const span = mx - mn;
      const denom = Math.max(1, pts.length - 1);
      const xOf = idx => pad + (idx / denom) * (w - 2 * pad);
      const yOf = v => span < 0.05 ? h / 2 : (h - pad) - ((v - mn) / span) * (h - 2 * pad);

      const segs = splitSparkSegments(pts);
      const shapes = segs.map((seg, sIdx) => {
        const isLastSeg = sIdx === segs.length - 1;
        const d = seg[seg.length - 1].v - seg[0].v;
        const isPos = d > 0.05 || (Math.abs(d) <= 0.05 && (isLastSeg ? pcp >= 0 : seg[0].v >= 0));
        const col = isPos ? "var(--green)" : "var(--red)";
        const opAttr = isLastSeg ? "" : ` stroke-opacity="0.38"`;
        if (seg.length === 1) {
          const cx = xOf(seg[0].idx).toFixed(1), cy = yOf(seg[0].v).toFixed(1);
          return `<circle cx="${cx}" cy="${cy}" r="1.6" fill="${col}"${isLastSeg ? "" : ` fill-opacity="0.38"`} />`;
        }
        const poly = seg.map(pt => `${xOf(pt.idx).toFixed(1)},${yOf(pt.v).toFixed(1)}`).join(" ");
        return `<polyline fill="none" stroke="${col}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"${opAttr} points="${poly}" />`;
      }).join("");

      const lastSeg = segs[segs.length - 1] || pts;
      const delta = lastSeg[lastSeg.length - 1].v - lastSeg[0].v;
      const dCls = delta > 0.05 ? "c-green" : (delta < -0.05 ? "c-red" : "c-muted");

      return `<span class="spark-hit" data-spid="${pid}"><svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="display:block;">
        ${shapes}
      </svg><span class="spark-delta tabular ${dCls}">${fmtSignedPct(delta, 1)}</span></span>`;
    }

    function buildSparkPopoverHTML(p) {
      const pts = parseSparkPts(p.spark || []);
      if (pts.length < 2) return "";
      let lastBreakIdx = -1;
      for (let i = pts.length - 1; i > 0; i--) {
        if (pts[i].pc !== 0) { lastBreakIdx = i; break; }
      }
      const hasBreak = lastBreakIdx > 0;
      const activePts = hasBreak ? pts.slice(lastBreakIdx) : pts;
      const activeVals = activePts.map(x => x.v);
      const first = activeVals[0], last = activeVals[activeVals.length - 1];
      const delta = last - first;
      const mn = Math.min(...activeVals), mx = Math.max(...activeVals);
      const col = (delta > 0.05 || (Math.abs(delta) <= 0.05 && p.pcp >= 0)) ? "var(--green)" : "var(--red)";

      const w = 172, h = 48, pad = 5;
      const span = mx - mn;
      const denom = Math.max(1, activePts.length - 1);
      const coords = activeVals.map((v, i) => {
        const x = activePts.length === 1 ? w / 2 : pad + (i / denom) * (w - 2 * pad);
        const y = span < 0.05 ? h / 2 : (h - pad) - ((v - mn) / span) * (h - 2 * pad);
        return [x, y];
      });
      const polyHtml = coords.length >= 2
        ? `<polyline fill="none" stroke="${col}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" points="${coords.map(c => `${c[0].toFixed(1)},${c[1].toFixed(1)}`).join(" ")}" />`
        : "";
      const lastC = coords[coords.length - 1];
      const firstC = coords[0];
      const dCls = delta > 0.05 ? "c-green" : (delta < -0.05 ? "c-red" : "c-muted");
      const timeRange = (activePts[0].t && activePts[activePts.length - 1].t)
        ? (activePts.length === 1 ? esc(activePts[0].t) : `${esc(activePts[0].t)} → ${esc(activePts[activePts.length - 1].t)}`)
        : "";
      const pcVal = hasBreak ? pts[lastBreakIdx].pc : 0;
      const pcBadge = hasBreak
        ? `<span class="badge ${pcVal > 0 ? "b-xi" : "b-inj"}" style="margin-left:4px;">${pcVal > 0 ? "+£" : "-£"}${Math.abs(pcVal).toFixed(1)}m</span>`
        : "";

      return `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:4px;">
          <span><b>${esc(p.name)}</b> <span style="color:var(--muted);font-weight:600;">(${esc(p.team)})</span>${pcBadge}</span>
          <span class="tabular ${dCls}" style="font-weight:800;">${fmtSignedPct(delta, 1)}</span>
        </div>
        ${timeRange ? `<div style="font-size:10.5px;color:var(--muted);margin-bottom:5px;">${hasBreak ? "Since price change: " : ""}${timeRange}</div>` : ""}
        <svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="display:block;margin-bottom:5px;background:var(--card-2);border-radius:6px;">
          ${polyHtml}
          <circle cx="${firstC[0].toFixed(1)}" cy="${firstC[1].toFixed(1)}" r="2.3" fill="var(--muted)" />
          <circle cx="${lastC[0].toFixed(1)}" cy="${lastC[1].toFixed(1)}" r="2.8" fill="${col}" />
        </svg>
        <div class="tabular" style="display:flex;justify-content:space-between;font-size:10.8px;color:var(--muted);">
          <span>Start: <b style="color:var(--text);">${fmtSignedPct(first, 1)}</b></span>
          <span>Now: <b style="color:var(--text);">${fmtSignedPct(last, 1)}</b></span>
        </div>
        <div class="tabular" style="display:flex;justify-content:space-between;font-size:10.5px;color:var(--muted);margin-top:2px;">
          <span>Low: ${fmtSignedPct(mn, 1)}</span>
          <span>High: ${fmtSignedPct(mx, 1)}</span>
        </div>
      `;
    }

    function forecastInfo(p) {
      const a1 = Math.abs(p.pp1), a2 = Math.abs(p.pp2), a3 = Math.abs(p.pp3);
      const al2 = Math.abs(p.l2), al3 = Math.abs(p.l3);
      let label = ">2d", cls = "";
      if (a1 >= 100) {
        label = "Tonight";
        cls = p.pp1 >= 0 ? "fc-tonight-pos" : "fc-tonight-neg";
      } else if (a1 >= 95) {
        label = "Close";
        cls = "fc-soon";
      } else if (a2 >= 100 || al2 >= 5) {
        label = "Tomorrow";
        cls = "fc-soon";
      } else if (a3 >= 100 || al3 >= 5) {
        label = "2 days";
      }
      const valStr = fmtSignedPct(p.pp1, 1);
      return { label, cls, valStr };
    }

    function fmtDayForecast(pp, l) {
      const lv = Number(l || 0);
      const arrow = lv === 5 ? ` <span class="c-green">▲</span>` : (lv === -5 ? ` <span class="c-red">▼</span>` : "");
      return `${fmtSignedPct(pp)}${arrow}`;
    }

    function rateHTML(hr) {
      const v = Number(hr || 0);
      const sign = v > 0 ? "+" : "";
      const col = v > 0.005 ? "c-green" : (v < -0.005 ? "c-red" : "");
      const av = Math.abs(v);
      let chev = "";
      if (av >= 0.45) chev = v > 0 ? " ▲▲▲" : " ▼▼▼";
      else if (av >= 0.15) chev = v > 0 ? " ▲▲" : " ▼▼";
      else if (av >= 0.01) chev = v > 0 ? " ▲" : " ▼";
      return `<span class="tabular ${col}" style="font-weight:700;">${sign}${v.toFixed(2)}%${chev}</span>`;
    }

    function nextPriceWindowText() {
      try {
        const parts = new Intl.DateTimeFormat("en-GB", {
          timeZone: "Europe/Kyiv",
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
          hour12: false,
        }).formatToParts(new Date());
        const getP = t => parseInt((parts.find(x => x.type === t) || {}).value || "0", 10);
        const hh = getP("hour") % 24, mm = getP("minute"), ss = getP("second");
        const kyivSec = hh * 3600 + mm * 60 + ss;
        const targetSec = 2 * 3600; // 02:00 Kyiv time
        let diffSec = targetSec - kyivSec;
        if (diffSec <= 0) diffSec += 86400;
        const hrs = Math.floor(diffSec / 3600);
        const mins = Math.floor((diffSec % 3600) / 60);
        const secs = diffSec % 60;
        return `${String(hrs).padStart(2, "0")}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
      } catch (_) {
        const now = new Date();
        const target = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), 0, 0, 0));
        if (now.getTime() >= target.getTime()) target.setUTCDate(target.getUTCDate() + 1);
        const diffSec = Math.floor((target.getTime() - now.getTime()) / 1000);
        const hrs = Math.floor(diffSec / 3600);
        const mins = Math.floor((diffSec % 3600) / 60);
        const secs = diffSec % 60;
        return `${String(hrs).padStart(2, "0")}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
      }
    }

    function isTonight(p) {
      return Math.abs(p.pp1) >= 95;
    }

    function numSortCmp(va, vb, asc) {
      const na = (va === null || va === undefined || va === "") ? NaN : Number(va);
      const nb = (vb === null || vb === undefined || vb === "") ? NaN : Number(vb);
      const fa = Number.isFinite(na), fb = Number.isFinite(nb);
      if (!fa && !fb) return 0;
      if (!fa) return 1;
      if (!fb) return -1;
      return asc ? (na - nb) : (nb - na);
    }

    function sortPlayersList(list) {
      return [...list].sort((a, b) => {
        let va = a[ui.sortCol], vb = b[ui.sortCol];
        if (ui.sortCol === "name") {
          return ui.sortAsc ? String(va).localeCompare(String(vb)) : String(vb).localeCompare(String(va));
        }
        const cmp = numSortCmp(va, vb, ui.sortAsc);
        if (cmp !== 0) return cmp;
        return (Math.abs(Number(b.pcp || 0)) - Math.abs(Number(a.pcp || 0))) || String(a.name).localeCompare(String(b.name));
      });
    }

    function swapKeys(mt) {
      const suffix = `${mt.entry_id}_gw${mt.picks_gw}`;
      return { store: `tr_swaps_v1_${suffix}`, nonce: `tr_swaps_nonce_${suffix}` };
    }
    function getSquadSwaps(mt) {
      if (!mt) return {};
      const keys = swapKeys(mt);
      try {
        const srvNonce = Number(DATA.clear_swaps_nonce || 0);
        const seenNonce = Number(localStorage.getItem(keys.nonce) || "0");
        if (srvNonce > seenNonce) {
          localStorage.removeItem(keys.store);
          localStorage.removeItem(`oa_cap_v1_${mt.entry_id}_gw${mt.picks_gw}`);
          localStorage.setItem(keys.nonce, String(srvNonce));
          return {};
        }
        const raw = localStorage.getItem(keys.store);
        return raw ? (JSON.parse(raw) || {}) : {};
      } catch (_) {
        return {};
      }
    }
    function saveSquadSwap(mt, origId, newId) {
      if (!mt) return;
      const keys = swapKeys(mt);
      const swaps = getSquadSwaps(mt);
      if (!newId || Number(newId) === Number(origId)) {
        delete swaps[String(origId)];
      } else {
        swaps[String(origId)] = Number(newId);
      }
      try {
        localStorage.setItem(keys.store, JSON.stringify(swaps));
      } catch (_) {}
    }

    function getOwnedPickMap() {
      const mt = DATA.my_team;
      if (!mt || !Array.isArray(mt.picks)) return {};
      const swaps = getSquadSwaps(mt);
      const map = {};
      mt.picks.forEach(pk => {
        const origId = Number(pk.element || 0);
        const repId = swaps[String(origId)];
        const effId = (repId && PMAP[repId]) ? Number(repId) : origId;
        if (effId > 0) map[effId] = pk;
      });
      return map;
    }

    function ownedBadgeHtml(pid, ownedMap) {
      const pk = ownedMap ? ownedMap[pid] : null;
      if (!pk) return "";
      const parts = [];
      if (pk.is_captain) parts.push(`<span class="badge b-cap">${Number(pk.multiplier) >= 3 ? "TC" : "C"}</span>`);
      else if (pk.is_vice_captain) parts.push(`<span class="badge b-bench">VC</span>`);
      parts.push(Number(pk.position || 99) <= 11 ? `<span class="badge b-xi">XI</span>` : `<span class="badge b-bench">B</span>`);
      return parts.join(" ");
    }

    function renderPlayerRows(list, opts = {}) {
      const showAllLimit = opts.limit ? list.slice(0, opts.limit) : list;
      const showCapMap = opts.capMap || null;
      const swapMetaMap = opts.swapMetaMap || null;
      const allowSwap = Boolean(opts.allowSwap);
      const ownedMap = (!showCapMap && TAB !== "myteam") ? getOwnedPickMap() : {};
      let html = "";
      showAllLimit.forEach(p => {
        const posPct = Math.min(100, Math.abs(p.pcp));
        const isPos = p.pcp >= 0;
        const fc = forecastInfo(p);
        const capInfo = showCapMap ? showCapMap[p.id] : null;
        const capBadge = capInfo && capInfo.is_captain
          ? `<span class="badge b-cap">C</span>`
          : (capInfo && capInfo.is_vice_captain ? `<span class="badge b-cap" style="opacity:0.78">VC</span>` : "");
        const ownedInfo = ownedMap[p.id];
        const ownedBadges = ownedInfo ? ownedBadgeHtml(p.id, ownedMap) : "";
        const sMeta = swapMetaMap ? swapMetaMap[p.id] : null;
        const swappedBadge = (sMeta && sMeta.swapped)
          ? `<span class="badge b-lock" title="Replaces ${esc(sMeta.origName || "")}">New</span>`
          : "";
        const swapIconSvg = `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 5.5h9.5l-2.5-2.5"/><path d="M13 10.5H3.5L6 13"/></svg>`;
        const swapBtn = (allowSwap && sMeta)
          ? `<button type="button" class="swap-btn ${sMeta.swapped ? "is-swapped" : ""}" data-swap-orig="${sMeta.origId}" data-swap-cur="${p.id}" title="${sMeta.swapped ? "Swapped (click to change)" : "Replace player"}" aria-label="Swap player">${swapIconSvg}</button>`
          : "";
        const lockBadge = p.lock ? `<span class="badge b-lock" title="Locked until ${esc(p.lock)}">Locked</span>` : "";
        const calBadge = p.cal ? `<span class="badge b-cal" title="Calibrating">Calib</span>` : "";
        const injBadge = (p.news || p.inj) ? `<span class="badge b-inj" title="${esc(p.inj || p.news)}">!</span>` : "";
        const netCls = p.net24 > 0 ? "c-green" : (p.net24 < 0 ? "c-red" : "c-muted");

        html += `
          <tr class="p-row ${ownedInfo ? "owned-row" : ""}" data-pid="${p.id}">
            <td>
              <div class="p-cell">
                ${crestHTML(p.team, 22)}
                <div class="p-meta">
                  <div class="p-name">${esc(p.name)} ${ycBadgeHTML(p.yc)} ${capBadge}${ownedBadges}${swappedBadge}${lockBadge}${calBadge}${injBadge}${swapBtn}</div>
                  <div class="p-sub">${esc(p.team)} · ${esc(p.pos)} · <span class="tabular">£${p.cost.toFixed(1)}m</span></div>
                </div>
              </div>
            </td>
            <td class="num tabular" style="font-weight:700;">£${p.cost.toFixed(1)}m</td>
            <td class="ctr hide-sm spark-td">${sparklineSVG(p.spark, p.pcp, p.id)}</td>
            <td class="ctr">
              <div class="prog-wrap">
                <span class="prog-val tabular ${isPos ? "c-green" : "c-red"}">${fmtSignedPct(p.pcp, 1)}</span>
                <div class="prog-track">
                  <div class="prog-fill ${isPos ? "fill-pos" : "fill-neg"} ${posPct >= 99 ? "fill-hot" : ""}" style="width:${posPct.toFixed(1)}%"></div>
                </div>
              </div>
            </td>
            <td class="ctr hide-sm">${rateHTML(p.hr)}</td>
            <td class="ctr">
              <span class="fc-pill tabular ${fc.cls}">${fc.valStr} <span style="opacity:0.78;font-weight:600">· ${fc.label}</span></span>
            </td>
            <td class="num tabular hide-md ${p.in24 > 0 ? "c-green" : ""}">${fmtNum(p.in24)}</td>
            <td class="num tabular hide-md ${p.out24 > 0 ? "c-red" : ""}">${fmtNum(p.out24)}</td>
            <td class="num tabular hide-md ${netCls}" style="font-weight:700;">${fmtSignedInt(p.net24)}</td>
            <td class="num tabular hide-md">${p.t10k.toFixed(1)}%</td>
            <td class="num tabular hide-md">${p.t100k.toFixed(1)}%</td>
          </tr>
        `;
        if (ui.expandedId === p.id) {
          html += `
            <tr class="det-row">
              <td colspan="11">
                <div class="det-grid">
                  <div class="det-item"><span class="det-k">Full Name</span><span class="det-v">${esc(p.full)} (${esc(p.ppos || p.pos)})</span></div>
                  <div class="det-item"><span class="det-k">Day 1 / 2 / 3 Forecast</span><span class="det-v tabular">${fmtDayForecast(p.pp1, p.l1)} · ${fmtDayForecast(p.pp2, p.l2)} · ${fmtDayForecast(p.pp3, p.l3)}</span></div>
                  <div class="det-item"><span class="det-k">24h Transfers (In / Out / Net)</span><span class="det-v tabular">+${fmtNum(p.in24)} / -${fmtNum(p.out24)} / ${fmtSignedInt(p.net24)}</span></div>
                  <div class="det-item"><span class="det-k">GW Transfers (In / Out)</span><span class="det-v tabular">+${fmtNum(p.inev)} / -${fmtNum(p.outev)}</span></div>
                  <div class="det-item"><span class="det-k">Ownership (All / T100k / T10k)</span><span class="det-v tabular">${p.sel.toFixed(1)}% / ${p.t100k.toFixed(1)}% / ${p.t10k.toFixed(1)}%</span></div>
                  ${p.lock ? `<div class="det-item"><span class="det-k">Locked Until</span><span class="det-v c-amber">${esc(p.lock)}</span></div>` : ""}
                  ${(p.inj || p.news) ? `<div class="det-item"><span class="det-k">Status / News</span><span class="det-v c-red">${esc(p.inj ? (p.inj + (p.ret ? " (" + p.ret + ")" : "")) : p.news)}</span></div>` : ""}
                </div>
              </td>
            </tr>
          `;
        }
      });
      return html;
    }

    function thSort(col, label, cls = "", tip = "") {
      const arrow = ui.sortCol === col ? (ui.sortAsc ? " ▲" : " ▼") : "";
      const titleAttr = tip ? ` title="${esc(tip)}"` : "";
      return `<th class="sortable ${cls}" data-sort="${col}"${titleAttr}>${label}${arrow}</th>`;
    }

    function playerTableHeaders() {
      return `
        <tr>
          ${thSort("name", "Player")}
          ${thSort("cost", "Price", "num", "Current FPL price (£m)")}
          <th class="ctr hide-sm" title="24-hour transfer progress trend">24h Trend</th>
          ${thSort("pcp", "Progress", "ctr", "Current progress toward ±£0.1m price threshold (±100%)")}
          ${thSort("hr", "Per hr", "ctr hide-sm", "Estimated hourly progress velocity")}
          ${thSort("pp1", "Forecast", "ctr", "Projected progress at tonight's price change run")}
          ${thSort("in24", "In 24h", "num hide-md", "Transfers in over the last 24 hours")}
          ${thSort("out24", "Out 24h", "num hide-md", "Transfers out over the last 24 hours")}
          ${thSort("net24", "Net 24h", "num hide-md", "Net transfers (In − Out) over last 24 hours")}
          ${thSort("t10k", "Top 10k", "num hide-md", "Ownership (%) among Top 10k managers")}
          ${thSort("t100k", "Top 100k", "num hide-md", "Ownership (%) among Top 100k managers")}
        </tr>
      `;
    }

    function renderPriceChangesTab() {
      const risesTonight = PLAYERS.filter(p => p.pp1 >= 100).length;
      const fallsTonight = PLAYERS.filter(p => p.pp1 <= -100).length;
      const lockedCount = PLAYERS.filter(p => Boolean(p.lock)).length;

      const teamOpts = Object.keys(TEAMS).sort().map(c =>
        `<option value="${c}" ${ui.team === c ? "selected" : ""}>${c}</option>`
      ).join("");

      const filtered = PLAYERS.filter(p => {
        if (ui.dir === "risers" && p.pcp <= 0) return false;
        if (ui.dir === "fallers" && p.pcp >= 0) return false;
        if (ui.dir === "tonight" && !isTonight(p)) return false;
        if (ui.dir === "locked" && !p.lock) return false;
        if (ui.pos !== "ALL" && p.pos !== ui.pos) return false;
        if (ui.team !== "ALL" && p.team !== ui.team) return false;
        if (ui.search) {
          const q = ui.search.toLowerCase();
          if (!p.name.toLowerCase().includes(q) && !p.full.toLowerCase().includes(q) && !p.team.toLowerCase().includes(q)) return false;
        }
        return true;
      });
      const list = sortPlayersList(filtered);

      const limit = (ui.showAll || ui.search || ui.team !== "ALL" || ui.dir === "tonight" || ui.dir === "locked") ? 0 : 80;
      const rowsHtml = renderPlayerRows(list, { limit });

      return `
        <div class="kpi-grid">
          <div class="card kpi-card clickable ${ui.dir === "risers" ? "active-kpi" : ""}" data-kpi-dir="risers">
            <div class="kpi-lbl"><span>Likely Rises Tonight</span><span>▲</span></div>
            <div class="kpi-val c-green tabular">${risesTonight}</div>
            <div class="kpi-sub">Target ≥ +100%</div>
          </div>
          <div class="card kpi-card clickable ${ui.dir === "fallers" ? "active-kpi" : ""}" data-kpi-dir="fallers">
            <div class="kpi-lbl"><span>Likely Falls Tonight</span><span>▼</span></div>
            <div class="kpi-val c-red tabular">${fallsTonight}</div>
            <div class="kpi-sub">Target ≤ -100%</div>
          </div>
          <div class="card kpi-card clickable ${ui.dir === "locked" ? "active-kpi" : ""}" data-kpi-dir="locked">
            <div class="kpi-lbl"><span>Price Locked</span></div>
            <div class="kpi-val c-amber tabular">${lockedCount}</div>
            <div class="kpi-sub">Red-flag return · price frozen 7d</div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Next Price Change</span></div>
            <div class="kpi-val tabular" id="countdown-val">${nextPriceWindowText()}</div>
            <div class="kpi-sub">${PLAYERS.length} tracked · GW${DATA.current_gw || "-"}</div>
          </div>
        </div>

        <div class="card toolbar">
          <div class="ctrl-group mob-grid-5">
            <button type="button" class="pill-btn ${ui.dir === "all" ? "active" : ""}" data-dir="all">All</button>
            <button type="button" class="pill-btn green ${ui.dir === "risers" ? "active" : ""}" data-dir="risers">Risers ▲</button>
            <button type="button" class="pill-btn red ${ui.dir === "fallers" ? "active" : ""}" data-dir="fallers">Fallers ▼</button>
            <button type="button" class="pill-btn ${ui.dir === "tonight" ? "active" : ""}" data-dir="tonight">Tonight</button>
            <button type="button" class="pill-btn ${ui.dir === "locked" ? "active" : ""}" data-dir="locked">Locked</button>
          </div>
          <div class="ctrl-group">
            <div class="ctrl-group mob-grid-5">
              ${["ALL","GK","DEF","MID","FW"].map(pos => `<button type="button" class="pill-btn ${ui.pos === pos ? "active" : ""}" data-pos="${pos}">${pos === "ALL" ? "All Pos" : pos}</button>`).join("")}
            </div>
            <div class="mob-flex-row">
              <select class="sel" id="team-sel">
                <option value="ALL">All Teams</option>
                ${teamOpts}
              </select>
              <input type="text" class="inp inp-search" id="pc-search" placeholder="Search player or club..." value="${esc(ui.search)}" />
            </div>
          </div>
        </div>

        <div class="card tbl-card">
          <div class="tbl-wrap">
            <table class="tr-tbl">
              <thead>${playerTableHeaders()}</thead>
              <tbody>
                ${rowsHtml || `<tr><td colspan="11" class="empty-box">No players match your filters.</td></tr>`}
              </tbody>
            </table>
          </div>
          ${(limit > 0 && list.length > limit) ? `
            <div class="show-more-bar">
              <button type="button" class="pill-btn" id="btn-show-all">Show all ${list.length} players</button>
            </div>
          ` : (ui.showAll && list.length > 80 ? `
            <div class="show-more-bar">
              <button type="button" class="pill-btn" id="btn-show-less">Show top 80</button>
            </div>
          ` : "")}
        </div>
      `;
    }

    function renderMyTeamTab() {
      const mt = DATA.my_team;
      const err = DATA.my_team_error;
      if (err) {
        return `<div class="card"><div class="banner banner-warn">Could not load Manager ID: ${esc(err)}</div></div>`;
      }
      if (!mt) {
        return `
          <div class="card empty-box">
            Enter your official <b>FPL Manager ID</b> above and click <b>Load Team</b> to inspect price-change risk for your squad.<br/>
            <span style="font-size:11.5px;">If Free Hit is active in the current Gameweek, your permanent squad from the previous Gameweek is loaded automatically.</span>
          </div>
        `;
      }
      const picks = [...(mt.picks || [])];
      const swaps = getSquadSwaps(mt);
      const capMap = {};
      const swapMetaMap = {};
      const squadRaw = [];
      let swapCount = 0;

      picks.forEach(pk => {
        const origId = pk.element;
        const repId = swaps[String(origId)];
        const effId = (repId && PMAP[repId]) ? Number(repId) : origId;
        const p = PMAP[effId];
        if (!p) return;
        const isSwapped = effId !== origId;
        if (isSwapped) swapCount++;
        capMap[effId] = pk;
        swapMetaMap[effId] = {
          origId,
          swapped: isSwapped,
          origName: PMAP[origId] ? PMAP[origId].name : "",
        };
        squadRaw.push(p);
      });
      const squadPlayers = sortPlayersList(squadRaw);

      const nearRise = squadPlayers.filter(p => p.pcp >= 75 || p.pp1 >= 90).length;
      const nearFall = squadPlayers.filter(p => p.pcp <= -75 || p.pp1 <= -90).length;

      const fhBanner = mt.free_hit_active
        ? `<div class="banner banner-warn"><span class="badge b-lock">FH</span> Free Hit active in GW${mt.current_gw} — showing your permanent <b>GW${mt.picks_gw}</b> squad.</div>`
        : "";

      return `
        ${fhBanner}
        <div class="kpi-grid">
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>${esc(mt.team_name || "Manager Squad")}</span><span>GW${mt.picks_gw}</span></div>
            <div class="kpi-val" style="font-size:17px;display:flex;align-items:center;">${flagHTML(mt.region_code, mt.region_name, 18)}<span style="overflow:hidden;text-overflow:ellipsis;">${esc(mt.manager_name)}</span></div>
            <div class="kpi-sub tabular">Pts: ${fmtNum(mt.overall_points)} · Rank: ${fmtNum(mt.overall_rank)}</div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Squad Value &amp; Bank</span></div>
            <div class="kpi-val tabular">£${Number(mt.team_value || 0).toFixed(1)}m</div>
            <div class="kpi-sub tabular">In the bank: £${Number(mt.bank || 0).toFixed(1)}m</div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Near Price Rise</span><span>▲</span></div>
            <div class="kpi-val c-green tabular">${nearRise}</div>
            <div class="kpi-sub">Prog ≥ +75% · Fcst ≥ +90%</div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Near Price Fall</span><span>▼</span></div>
            <div class="kpi-val c-red tabular">${nearFall}</div>
            <div class="kpi-sub">Prog ≤ -75% · Fcst ≤ -90%</div>
          </div>
        </div>

        <div class="card tbl-card">
          <div class="section-hdr">${squadPlayers.length} Squad Players${swapCount > 0 ? ` · ${swapCount} Pre-Deadline Swap(s)` : ""} · Hover player to replace</div>
          <div class="tbl-wrap">
            <table class="tr-tbl">
              <thead>${playerTableHeaders()}</thead>
              <tbody>${renderPlayerRows(squadPlayers, { capMap, swapMetaMap, allowSwap: true })}</tbody>
            </table>
          </div>
        </div>
      `;
    }

    function renderPriceHistoryTab() {
      const ph = phRoot;
      const daily = ph.daily_events || [];
      const byGw = ph.by_gw || {};
      const seasonMovers = ph.season_movers || [];
      const curGw = ph.current_gw || DATA.current_gw || "-";
      const gwChoices = availGws.length ? availGws : (curGw !== "-" ? [curGw] : []);

      const q = ui.histSearch.toLowerCase();
      const filterItem = (item, deltaKey) => {
        const d = Number(item[deltaKey] || 0);
        if (ui.histDir === "rises" && d <= 0) return false;
        if (ui.histDir === "falls" && d >= 0) return false;
        if (q && !String(item.web_name || "").toLowerCase().includes(q) && !String(item.team || "").toLowerCase().includes(q)) return false;
        return true;
      };

      const ownedMap = getOwnedPickMap();
      const nameTeamIdMap = {};
      PLAYERS.forEach(p => { nameTeamIdMap[`${p.name}|${p.team}`] = p.id; });

      const renderMoverItem = (x, isRise, deltaVal, showOldCost) => {
        const pid = Number(x.id || x.fpl_id || x.element || nameTeamIdMap[`${x.web_name}|${x.team}`] || 0);
        const plObj = pid ? PMAP[pid] : null;
        const isOwned = Boolean(pid && ownedMap[pid]);
        const oBadges = isOwned ? ownedBadgeHtml(pid, ownedMap) : "";
        return `
        <div class="hist-item ${isOwned ? "owned-row" : ""}">
          <div class="hist-left">
            ${crestHTML(x.team, 18)}
            <div class="hist-name-wrap">
              <b>${esc(x.web_name)}</b> ${plObj ? ycBadgeHTML(plObj.yc) : ""} ${oBadges}
              <span style="font-size:11px;color:var(--muted);margin-left:3px;">${esc(x.team)} · ${esc(x.pos)}</span>
            </div>
          </div>
          <div class="tabular hist-right">
            ${showOldCost
              ? `<span style="color:var(--muted);">£${Number(x.old_cost).toFixed(1)}→</span><span class="${isRise ? "c-green" : "c-red"}">${Number(x.new_cost).toFixed(1)} (${isRise ? "+" : ""}${Number(deltaVal).toFixed(1)})</span>`
              : `<span class="${isRise ? "c-green" : "c-red"}">£${Number(x.now_cost).toFixed(1)} (${isRise ? "+" : ""}${Number(deltaVal).toFixed(1)})</span>`
            }
          </div>
        </div>
      `; };

      let contentHtml = "";
      if (ui.histView === "daily") {
        const filtered = daily.filter(e => filterItem(e, "delta"));
        if (filtered.length === 0) {
          contentHtml = `
            <div class="card empty-box">
              <b>Daily Price Change Log is active and records every nightly rise &amp; fall going forward.</b><br/>
              Past gameweek and full-season changes are available right now in <b>GW Movers</b> and <b>Season Movers</b>.<br/><br/>
              <button type="button" class="pill-btn active" id="btn-switch-gw-movers">Open GW${ui.histGw || curGw} Movers</button>
            </div>
          `;
        } else {
          const byDate = {};
          for (const ev of filtered) {
            const d = ev.date || "Unknown";
            (byDate[d] = byDate[d] || []).push(ev);
          }
          const dates = Object.keys(byDate).sort().reverse();
          contentHtml = dates.map(d => {
            const evs = byDate[d];
            const sortByPriceDesc = (a, b) =>
              (Number(b.new_cost ?? b.now_cost ?? 0) - Number(a.new_cost ?? a.now_cost ?? 0)) ||
              String(a.web_name || "").localeCompare(String(b.web_name || ""));
            const rises = evs.filter(x => x.delta > 0).sort(sortByPriceDesc);
            const falls = evs.filter(x => x.delta < 0).sort(sortByPriceDesc);
            return `
              <div class="card hist-day-card">
                <div class="hist-day-hdr">
                  <span>${esc(d)}</span>
                  <span style="font-size:12px;color:var(--muted);">+${rises.length} Rises · -${falls.length} Falls</span>
                </div>
                <div class="hist-cols">
                  <div>
                    <div class="hist-col-hdr c-green">▲ Price Rises (${rises.length})</div>
                    <div class="hist-list">${rises.length ? rises.map(x => renderMoverItem(x, true, x.delta, true)).join("") : `<div style="font-size:12px;color:var(--muted);">No rises recorded</div>`}</div>
                  </div>
                  <div>
                    <div class="hist-col-hdr c-red">▼ Price Falls (${falls.length})</div>
                    <div class="hist-list">${falls.length ? falls.map(x => renderMoverItem(x, false, x.delta, true)).join("") : `<div style="font-size:12px;color:var(--muted);">No falls recorded</div>`}</div>
                  </div>
                </div>
              </div>
            `;
          }).join("");
        }
      } else if (ui.histView === "gw") {
        const selGw = ui.histGw || (gwChoices.length ? String(gwChoices[0]) : String(curGw));
        const rawList = byGw[selGw] || (String(selGw) === String(curGw) ? (ph.gw_movers || []) : []);
        const deltaKey = (rawList[0] && rawList[0].delta !== undefined) ? "delta" : "gw_change";
        const showOld = deltaKey === "delta";
        const filtered = rawList.filter(item => filterItem(item, deltaKey));
        const rises = filtered.filter(x => x[deltaKey] > 0);
        const falls = filtered.filter(x => x[deltaKey] < 0).sort((a, b) => a[deltaKey] - b[deltaKey]);
        contentHtml = `
          <div class="card hist-day-card">
            <div class="hist-day-hdr">
              <span>Gameweek ${esc(selGw)} Price Movers</span>
              <span style="font-size:12px;color:var(--muted);">${rises.length} Risers · ${falls.length} Fallers</span>
            </div>
            <div class="hist-cols">
              <div>
                <div class="hist-col-hdr c-green">▲ Risers (${rises.length})</div>
                <div class="hist-list">${rises.length ? rises.map(x => renderMoverItem(x, true, x[deltaKey], showOld)).join("") : `<div style="font-size:12px;color:var(--muted);">None</div>`}</div>
              </div>
              <div>
                <div class="hist-col-hdr c-red">▼ Fallers (${falls.length})</div>
                <div class="hist-list">${falls.length ? falls.map(x => renderMoverItem(x, false, x[deltaKey], showOld)).join("") : `<div style="font-size:12px;color:var(--muted);">None</div>`}</div>
              </div>
            </div>
          </div>
        `;
      } else {
        const filtered = seasonMovers.filter(item => filterItem(item, "season_change"));
        const rises = filtered.filter(x => x.season_change > 0);
        const falls = filtered.filter(x => x.season_change < 0).sort((a, b) => a.season_change - b.season_change);
        contentHtml = `
          <div class="card hist-day-card">
            <div class="hist-day-hdr">
              <span>Season Total Price Movers</span>
              <span style="font-size:12px;color:var(--muted);">${rises.length} Risers · ${falls.length} Fallers</span>
            </div>
            <div class="hist-cols">
              <div>
                <div class="hist-col-hdr c-green">▲ Risers (${rises.length})</div>
                <div class="hist-list">${rises.length ? rises.map(x => renderMoverItem(x, true, x.season_change, false)).join("") : `<div style="font-size:12px;color:var(--muted);">None</div>`}</div>
              </div>
              <div>
                <div class="hist-col-hdr c-red">▼ Fallers (${falls.length})</div>
                <div class="hist-list">${falls.length ? falls.map(x => renderMoverItem(x, false, x.season_change, false)).join("") : `<div style="font-size:12px;color:var(--muted);">None</div>`}</div>
              </div>
            </div>
          </div>
        `;
      }

      const gwSelectHtml = ui.histView === "gw" && gwChoices.length ? `
        <select class="sel" id="hist-gw-sel">
          ${gwChoices.map(g => `<option value="${g}" ${String(ui.histGw) === String(g) ? "selected" : ""}>GW ${g}</option>`).join("")}
        </select>
      ` : "";

      return `
        <div class="card toolbar">
          <div class="ctrl-group mob-grid-3">
            <button type="button" class="pill-btn ${ui.histView === "daily" ? "active" : ""}" data-hview="daily">Daily (${daily.length})</button>
            <button type="button" class="pill-btn ${ui.histView === "gw" ? "active" : ""}" data-hview="gw">GW Movers</button>
            <button type="button" class="pill-btn ${ui.histView === "season" ? "active" : ""}" data-hview="season">Season (${seasonMovers.length})</button>
          </div>
          <div class="ctrl-group">
            <div class="mob-flex-row">
              ${gwSelectHtml}
              <button type="button" class="pill-btn ${ui.histDir === "all" ? "active" : ""}" data-hdir="all">All</button>
              <button type="button" class="pill-btn green ${ui.histDir === "rises" ? "active" : ""}" data-hdir="rises">Rises ▲</button>
              <button type="button" class="pill-btn red ${ui.histDir === "falls" ? "active" : ""}" data-hdir="falls">Falls ▼</button>
            </div>
            <input type="text" class="inp inp-search" id="hist-search" placeholder="Search player or club..." value="${esc(ui.histSearch)}" />
          </div>
        </div>
        ${contentHtml}
      `;
    }

    function expandPlayerWindow(pid) {
      const isFine = ui.actMode === "fine15";
      const src = isFine ? actFine15 : actHourly;
      const ts = src.ts || [];
      const n = ts.length;
      if (n === 0) return [];
      const binsCount = isFine ? (ui.actWin15 * 4) : ui.actWindow;
      const startIdx = Math.max(0, n - binsCount);
      const pts = [];
      for (let i = startIdx; i < n; i++) {
        pts.push({ idx: i, label: ts[i], inH: 0, outH: 0, netH: 0 });
      }
      const sparse = (src.series || {})[String(pid)] || [];
      for (const [ti, inv, outv] of sparse) {
        if (ti >= startIdx && ti < n) {
          const p = pts[ti - startIdx];
          p.inH = inv;
          p.outH = outv;
          p.netH = inv - outv;
        }
      }
      let cIn = 0, cOut = 0;
      for (const p of pts) {
        cIn += p.inH;
        cOut += p.outH;
        p.cumIn = cIn;
        p.cumOut = cOut;
        p.cumNet = cIn - cOut;
      }
      return pts;
    }

    function fmtAxisLabel(iso) {
      if (!iso) return "";
      const [d, hm] = iso.split("T");
      return `${d.slice(5)} ${hm}`;
    }

    function buildActivityChartSVG(selectedIds) {
      const isFine = ui.actMode === "fine15";
      const isHourly = ui.actMode === "hourly";
      const isFlow = isFine || isHourly;
      const src = isFine ? actFine15 : actHourly;
      if ((src.ts || []).length < 2 || selectedIds.length === 0) {
        return `<div class="empty-box">Collecting snapshots — check back after the next 10-minute update.</div>`;
      }

      const seriesList = selectedIds.map(pid => ({
        pid,
        player: PMAP[pid],
        pts: expandPlayerWindow(pid),
      }));
      const len = seriesList[0].pts.length;
      if (len === 0) return `<div class="empty-box">No transfer points in this window.</div>`;

      const appEl = document.getElementById("app");
      const rawW = (appEl && appEl.clientWidth) ? appEl.clientWidth : (window.innerWidth || 920);
      const W = Math.max(300, Math.min(1480, Math.round(rawW - 30)));
      const single = seriesList.length === 1;
      const isMobChart = W <= 560;
      const H = isMobChart ? (single ? 290 : 465) : (single ? 380 : 485);
      const pad = { l: isMobChart ? 42 : 52, r: 12, t: 18, b: 30 };
      const cw = W - pad.l - pad.r;
      const ch = H - pad.t - pad.b;
      ui.lastChartW = W;

      let minY = 0, maxY = 10;
      if (single) {
        for (const pt of seriesList[0].pts) {
          if (isFlow) {
            maxY = Math.max(maxY, pt.inH);
            minY = Math.min(minY, -pt.outH);
          } else {
            maxY = Math.max(maxY, pt.cumIn, pt.cumNet);
            minY = Math.min(minY, -pt.cumOut, pt.cumNet);
          }
        }
      } else {
        for (const s of seriesList) {
          for (const pt of s.pts) {
            const v = isFlow ? pt.netH : pt.cumNet;
            maxY = Math.max(maxY, v);
            minY = Math.min(minY, v);
          }
        }
      }
      if (maxY === minY) { maxY += 10; minY -= 10; }
      const rangeY = maxY - minY;
      maxY += rangeY * 0.08;
      if (minY < 0) minY -= rangeY * 0.08;
      const totalSpan = maxY - minY || 1;
      const yOf = val => pad.t + ((maxY - val) / totalSpan) * ch;
      const xOf = idx => pad.l + (len === 1 ? cw / 2 : (idx / (len - 1)) * cw);
      const yZero = yOf(0);

      const gridTicks = single ? 5 : 7;
      const fontSz = isMobChart ? 10.5 : 11.5;
      let gridHtml = "";
      for (let g = 0; g <= gridTicks; g++) {
        const val = minY + (g / gridTicks) * (maxY - minY);
        const y = yOf(val);
        gridHtml += `<line x1="${pad.l}" y1="${y.toFixed(1)}" x2="${W - pad.r}" y2="${y.toFixed(1)}" stroke="var(--border)" stroke-dasharray="3,3" />`;
        const lbl = Math.abs(val) >= 1000 ? `${(val / 1000).toFixed(1)}k` : Math.round(val);
        gridHtml += `<text x="${pad.l - 6}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="var(--text)" fill-opacity="0.72" font-size="${fontSz}" font-weight="600">${lbl}</text>`;
      }
      gridHtml += `<line x1="${pad.l}" y1="${yZero.toFixed(1)}" x2="${W - pad.r}" y2="${yZero.toFixed(1)}" stroke="var(--muted)" stroke-opacity="0.45" />`;

      const xDesired = isMobChart ? 3 : 6;
      const xStep = Math.max(1, Math.floor(len / xDesired));
      for (let i = 0; i < len; i += xStep) {
        const x = xOf(i);
        gridHtml += `<text x="${x.toFixed(1)}" y="${H - 8}" text-anchor="middle" fill="var(--text)" fill-opacity="0.72" font-size="${fontSz}" font-weight="600">${fmtAxisLabel(seriesList[0].pts[i].label)}</text>`;
      }

      let bodyHtml = "";
      if (single && isFlow) {
        const pts = seriesList[0].pts;
        const barW = Math.max(2, Math.min(16, (cw / len) * 0.65));
        for (let i = 0; i < len; i++) {
          const x = xOf(i) - barW / 2;
          const pt = pts[i];
          if (pt.inH > 0) {
            const yTop = yOf(pt.inH);
            bodyHtml += `<rect x="${x.toFixed(1)}" y="${yTop.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(1, yZero - yTop).toFixed(1)}" rx="1.2" fill="var(--green)" fill-opacity="0.72" />`;
          }
          if (pt.outH > 0) {
            const yBot = yOf(-pt.outH);
            bodyHtml += `<rect x="${x.toFixed(1)}" y="${yZero.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(1, yBot - yZero).toFixed(1)}" rx="1.2" fill="var(--red)" fill-opacity="0.72" />`;
          }
        }
        const netPath = pts.map((pt, i) => `${xOf(i).toFixed(1)},${yOf(pt.netH).toFixed(1)}`).join(" ");
        bodyHtml += `<polyline fill="none" stroke="var(--text)" stroke-width="1.35" vector-effect="non-scaling-stroke" stroke-opacity="0.85" points="${netPath}" />`;
      } else if (single && !isFlow) {
        const pts = seriesList[0].pts;
        const inPath = pts.map((pt, i) => `${xOf(i).toFixed(1)},${yOf(pt.cumIn).toFixed(1)}`).join(" ");
        const outPath = pts.map((pt, i) => `${xOf(i).toFixed(1)},${yOf(-pt.cumOut).toFixed(1)}`).join(" ");
        const netPath = pts.map((pt, i) => `${xOf(i).toFixed(1)},${yOf(pt.cumNet).toFixed(1)}`).join(" ");
        bodyHtml += `<polyline fill="none" stroke="var(--green)" stroke-width="1.4" vector-effect="non-scaling-stroke" points="${inPath}" />`;
        bodyHtml += `<polyline fill="none" stroke="var(--red)" stroke-width="1.4" vector-effect="non-scaling-stroke" points="${outPath}" />`;
        bodyHtml += `<polyline fill="none" stroke="var(--primary)" stroke-width="1.6" vector-effect="non-scaling-stroke" points="${netPath}" />`;
      } else {
        const netLbl = isFine ? "Net/15m" : (isHourly ? "Net/hr" : "Cum. Net");
        seriesList.forEach((s, si) => {
          const col = CMP_COLORS[si % CMP_COLORS.length];
          const poly = s.pts.map((pt, i) => `${xOf(i).toFixed(1)},${yOf(isFlow ? pt.netH : pt.cumNet).toFixed(1)}`).join(" ");
          bodyHtml += `<polyline fill="none" stroke="${col}" stroke-width="1.4" vector-effect="non-scaling-stroke" points="${poly}" />`;
        });
      }

      let hoverHtml = `<line id="act-xhair" x1="-10" y1="${pad.t}" x2="-10" y2="${H - pad.b}" stroke="var(--primary)" stroke-width="1" stroke-dasharray="3,3" style="display:none;" />`;
      const sliceW = cw / len;
      for (let i = 0; i < len; i++) {
        const rx = Math.max(pad.l, xOf(i) - sliceW / 2);
        hoverHtml += `<rect class="act-hit" data-i="${i}" x="${rx.toFixed(1)}" y="${pad.t}" width="${sliceW.toFixed(1)}" height="${ch}" fill="transparent" />`;
      }

      const unitLbl = isFine ? "15m" : "hr";
      let legendHtml = "";
      if (single && isFlow) {
        legendHtml = `<span style="color:var(--green);font-weight:700;">■ In / ${unitLbl}</span> &nbsp; <span style="color:var(--red);font-weight:700;">■ Out / ${unitLbl}</span> &nbsp; <span style="color:var(--text);font-weight:700;">— Net / ${unitLbl}</span>`;
      } else if (single && !isFlow) {
        legendHtml = `<span style="color:var(--green);font-weight:700;">— Cum. In</span> &nbsp; <span style="color:var(--red);font-weight:700;">— Cum. Out</span> &nbsp; <span style="color:var(--primary);font-weight:700;">— Cum. Net</span>`;
      } else {
        const netLbl = isFine ? "Net/15m" : (isHourly ? "Net/hr" : "Cum. Net");
        legendHtml = seriesList.map((s, si) =>
          `<span style="color:${CMP_COLORS[si % CMP_COLORS.length]};font-weight:700;">— ${esc(s.player ? s.player.name : s.pid)} (${netLbl})</span>`
        ).join(" &nbsp; ");
      }

      return `
        <div style="font-size:11.5px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;">
          <div>${legendHtml}</div>
          <div style="color:var(--muted);">Hover chart for exact interval numbers</div>
        </div>
        <div class="svg-wrap" id="act-svg-wrap" data-w="${W}" data-padl="${pad.l}" data-padr="${pad.r}">
          <svg class="act-svg" viewBox="0 0 ${W} ${H}">
            ${gridHtml}
            ${bodyHtml}
            ${hoverHtml}
          </svg>
          <div class="chart-tip" id="act-tip"></div>
        </div>
      `;
    }

    function renderTransferActivityTab() {
      const selIds = ui.actPlayers.filter(id => PMAP[id]);
      const primary = selIds.length ? PMAP[selIds[0]] : null;
      const primaryPts = primary ? expandPlayerWindow(primary.id) : [];
      const peakIn = primaryPts.reduce((mx, pt) => Math.max(mx, pt.inH), 0);
      const peakOut = primaryPts.reduce((mx, pt) => Math.max(mx, pt.outH), 0);
      const isFine = ui.actMode === "fine15";

      const chipsHtml = selIds.map((pid, idx) => {
        const p = PMAP[pid];
        return `
          <span class="cmp-chip">
            <span class="cmp-dot" style="background:${CMP_COLORS[idx % CMP_COLORS.length]};"></span>
            ${crestHTML(p.team, 16)}
            <span>${esc(p.name)}</span>
            ${selIds.length > 1 ? `<button type="button" class="cmp-x" data-rm-pid="${pid}" title="Remove">×</button>` : ""}
          </span>
        `;
      }).join("");

      const teamOpts = Object.keys(TEAMS).sort().map(c =>
        `<option value="${c}" ${ui.actTeam === c ? "selected" : ""}>${c}</option>`
      ).join("");

      let leaders = PLAYERS.filter(p => {
        if (ui.actTeam !== "ALL" && p.team !== ui.actTeam) return false;
        if (ui.actSearch) {
          const q = ui.actSearch.toLowerCase();
          if (!p.name.toLowerCase().includes(q) && !p.full.toLowerCase().includes(q) && !p.team.toLowerCase().includes(q)) return false;
        }
        return true;
      });
      if (ui.leadTab === "in24") leaders.sort((a, b) => b.in24 - a.in24);
      else if (ui.leadTab === "out24") leaders.sort((a, b) => b.out24 - a.out24);
      else if (ui.leadTab === "netIn") leaders.sort((a, b) => b.net24 - a.net24);
      else leaders.sort((a, b) => a.net24 - b.net24);

      const ownedMap = getOwnedPickMap();
      const leaderRows = leaders.slice(0, 40).map((p, i) => {
        const posPct = Math.min(100, Math.abs(p.pcp));
        const isPos = p.pcp >= 0;
        const fc = forecastInfo(p);
        const isOwned = Boolean(ownedMap[p.id]);
        const oBadges = isOwned ? ownedBadgeHtml(p.id, ownedMap) : "";
        const lockBadge = p.lock ? `<span class="badge b-lock" title="Locked until ${esc(p.lock)}">Locked</span>` : "";
        const calBadge = p.cal ? `<span class="badge b-cal" title="Calibrating">Calib</span>` : "";
        const injBadge = (p.news || p.inj) ? `<span class="badge b-inj" title="${esc(p.inj || p.news)}">!</span>` : "";
        return `
        <tr class="p-row ${isOwned ? "owned-row" : ""}" data-act-pid="${p.id}" title="Click to add to chart">
          <td class="ctr tabular" style="color:var(--muted);font-weight:700;">${i + 1}</td>
          <td>
            <div class="p-cell">
              ${crestHTML(p.team, 20)}
              <div class="p-meta">
                <div class="p-name">${esc(p.name)} ${ycBadgeHTML(p.yc)} ${selIds.includes(p.id) ? `<span class="badge b-cap">Chart</span>` : ""}${oBadges}${lockBadge}${calBadge}${injBadge}</div>
                <div class="p-sub">${esc(p.team)} · ${esc(p.pos)} · £${p.cost.toFixed(1)}m</div>
              </div>
            </div>
          </td>
          <td class="num tabular c-green" style="font-weight:700;">+${fmtNum(p.in24)}</td>
          <td class="num tabular c-red" style="font-weight:700;">-${fmtNum(p.out24)}</td>
          <td class="num tabular ${p.net24 >= 0 ? "c-green" : "c-red"}" style="font-weight:800;">${fmtSignedInt(p.net24)}</td>
          <td class="ctr hide-sm spark-td">${sparklineSVG(p.spark, p.pcp, p.id)}</td>
          <td class="ctr hide-sm">
            <div class="prog-wrap">
              <span class="prog-val tabular ${isPos ? "c-green" : "c-red"}">${fmtSignedPct(p.pcp, 1)}</span>
              <div class="prog-track">
                <div class="prog-fill ${isPos ? "fill-pos" : "fill-neg"} ${posPct >= 99 ? "fill-hot" : ""}" style="width:${posPct.toFixed(1)}%"></div>
              </div>
            </div>
          </td>
          <td class="ctr hide-md">
            <span class="fc-pill tabular ${fc.cls}">${fc.valStr} <span style="opacity:0.78;font-weight:600">· ${fc.label}</span></span>
          </td>
          <td class="num tabular hide-md">+${fmtNum(p.inev)} / -${fmtNum(p.outev)}</td>
        </tr>
      `; }).join("");

      const winButtons = isFine
        ? [[6,"6h"],[12,"12h"],[24,"24h"],[48,"48h"]].map(([hrs, lbl]) =>
            `<button type="button" class="pill-btn ${ui.actWin15 === hrs ? "active" : ""}" data-awin15="${hrs}">${lbl}</button>`
          ).join("")
        : [[24,"24h"],[72,"3d"],[168,"7d"],[336,"14d"]].map(([hrs, lbl]) =>
            `<button type="button" class="pill-btn ${ui.actWindow === hrs ? "active" : ""}" data-awin="${hrs}">${lbl}</button>`
          ).join("");

      return `
        <div class="card chart-card" id="act-chart-anchor">
          <div class="chart-head">
            <div class="act-top-bar">
              <div class="act-combo" id="act-combo">
                <input type="text" class="inp act-combo-inp" id="act-add-input" autocomplete="off"
                       placeholder="${selIds.length < 10 ? `+ Compare (${selIds.length}/10) · Search...` : "Max 10 players"}"
                       ${selIds.length >= 10 ? "disabled" : ""} />
                <span class="act-combo-arrow">▾</span>
                <div class="act-combo-menu" id="act-combo-menu"></div>
              </div>
              <div class="act-ctrl-bar">
                <div class="ctrl-group mob-grid-3">
                  <button type="button" class="pill-btn ${ui.actMode === "fine15" ? "active" : ""}" data-amode="fine15">15m Flow</button>
                  <button type="button" class="pill-btn ${ui.actMode === "hourly" ? "active" : ""}" data-amode="hourly">1h Flow</button>
                  <button type="button" class="pill-btn ${ui.actMode === "cumulative" ? "active" : ""}" data-amode="cumulative">Cumulative<span class="hide-sm"> / Net</span></button>
                </div>
                <span class="act-spacer" style="width:2px;"></span>
                <div class="ctrl-group mob-grid-4">
                  ${winButtons}
                </div>
              </div>
            </div>
            <div class="chip-row">
              ${chipsHtml}
            </div>
          </div>

          ${(primary && selIds.length === 1) ? `
            <div class="kpi-grid">
              <div class="card kpi-card">
                <div class="kpi-lbl"><span>In 24h (${esc(primary.name)})</span><span>▲</span></div>
                <div class="kpi-val c-green tabular">+${fmtNum(primary.in24)}</div>
                <div class="kpi-sub tabular">GW Total: +${fmtNum(primary.inev)}</div>
              </div>
              <div class="card kpi-card">
                <div class="kpi-lbl"><span>Out 24h</span><span>▼</span></div>
                <div class="kpi-val c-red tabular">-${fmtNum(primary.out24)}</div>
                <div class="kpi-sub tabular">GW Total: -${fmtNum(primary.outev)}</div>
              </div>
              <div class="card kpi-card">
                <div class="kpi-lbl"><span>Net 24h</span></div>
                <div class="kpi-val tabular ${primary.net24 >= 0 ? "c-green" : "c-red"}">${fmtSignedInt(primary.net24)}</div>
                <div class="kpi-sub tabular">Progress: ${fmtSignedPct(primary.pcp, 1)}</div>
              </div>
              <div class="card kpi-card">
                <div class="kpi-lbl"><span>Window Peak / ${isFine ? "15m" : "hr"}</span></div>
                <div class="kpi-val tabular" style="font-size:17px;">+${fmtNum(peakIn)} / -${fmtNum(peakOut)}</div>
                <div class="kpi-sub tabular">${isFine ? (actFine15.ts || []).length + " 15m updates" : (actHourly.ts || []).length + " hourly bins"}</div>
              </div>
            </div>
          ` : ""}

          ${buildActivityChartSVG(selIds)}
        </div>

        <div class="card toolbar">
          <div class="ctrl-group mob-grid-4">
            <button type="button" class="pill-btn green ${ui.leadTab === "in24" ? "active" : ""}" data-ltab="in24">Top In 24h</button>
            <button type="button" class="pill-btn red ${ui.leadTab === "out24" ? "active" : ""}" data-ltab="out24">Top Out 24h</button>
            <button type="button" class="pill-btn ${ui.leadTab === "netIn" ? "active" : ""}" data-ltab="netIn">Net Gainers</button>
            <button type="button" class="pill-btn ${ui.leadTab === "netOut" ? "active" : ""}" data-ltab="netOut">Net Losers</button>
          </div>
          <div class="mob-flex-row">
            <select class="sel" id="act-team-sel">
              <option value="ALL">All Teams</option>
              ${teamOpts}
            </select>
            <input type="text" class="inp inp-search" id="act-search" placeholder="Filter leaders..." value="${esc(ui.actSearch)}" />
          </div>
        </div>

        <div class="card tbl-card">
          <div class="section-hdr">24h Transfer Leaders · Click any player to add to chart</div>
          <div class="tbl-wrap">
            <table class="tr-tbl">
              <thead>
                <tr>
                  <th class="ctr">#</th>
                  <th>Player</th>
                  <th class="num">In 24h</th>
                  <th class="num">Out 24h</th>
                  <th class="num">Net 24h</th>
                  <th class="ctr hide-sm">24h Trend</th>
                  <th class="ctr hide-sm">Progress</th>
                  <th class="ctr hide-md">Forecast</th>
                  <th class="num hide-md">GW In / Out</th>
                </tr>
              </thead>
              <tbody>${leaderRows || `<tr><td colspan="9" class="empty-box">No matching players.</td></tr>`}</tbody>
            </table>
          </div>
          ${leaders.length > 40 ? `<div class="show-more-bar" style="color:var(--muted);font-size:11.5px;">Showing top 40 of ${leaders.length} players — use team/search filters to narrow.</div>` : ""}
        </div>
      `;
    }

    function bindEvents() {
      document.querySelectorAll("[data-dir]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.dir = btn.dataset.dir;
          if (ui.dir === "fallers") { ui.sortCol = "pcp"; ui.sortAsc = true; }
          else if (ui.dir === "risers") { ui.sortCol = "pcp"; ui.sortAsc = false; }
          else if (ui.dir === "tonight") { ui.sortCol = "pp1"; ui.sortAsc = false; }
          render();
        });
      });
      document.querySelectorAll("[data-kpi-dir]").forEach(card => {
        card.addEventListener("click", () => {
          const d = card.dataset.kpiDir;
          ui.dir = ui.dir === d ? "all" : d;
          if (ui.dir === "fallers") { ui.sortCol = "pcp"; ui.sortAsc = true; }
          else if (ui.dir === "risers") { ui.sortCol = "pcp"; ui.sortAsc = false; }
          render();
        });
      });
      document.querySelectorAll("[data-pos]").forEach(btn => {
        btn.addEventListener("click", () => { ui.pos = btn.dataset.pos; render(); });
      });
      const teamSel = document.getElementById("team-sel");
      if (teamSel) teamSel.addEventListener("change", () => { ui.team = teamSel.value; render(); });
      const pcSearch = document.getElementById("pc-search");
      if (pcSearch) {
        pcSearch.addEventListener("input", () => {
          ui.search = pcSearch.value;
          const pos = pcSearch.selectionStart;
          render();
          const el = document.getElementById("pc-search");
          if (el) { el.focus(); el.setSelectionRange(pos, pos); }
        });
      }
      document.querySelectorAll("th[data-sort]").forEach(th => {
        th.addEventListener("click", () => {
          const col = th.dataset.sort;
          if (ui.sortCol === col) ui.sortAsc = !ui.sortAsc;
          else { ui.sortCol = col; ui.sortAsc = col === "name"; }
          render();
        });
      });
      document.querySelectorAll(".swap-btn[data-swap-orig]").forEach(btn => {
        btn.addEventListener("click", ev => {
          ev.stopPropagation();
          openSwapModal(parseInt(btn.dataset.swapOrig, 10), parseInt(btn.dataset.swapCur, 10), ev.clientY);
        });
      });
      document.querySelectorAll("tr.p-row[data-pid]").forEach(tr => {
        tr.addEventListener("click", () => {
          const pid = parseInt(tr.dataset.pid, 10);
          ui.expandedId = ui.expandedId === pid ? null : pid;
          render();
        });
      });
      const btnAll = document.getElementById("btn-show-all");
      if (btnAll) btnAll.addEventListener("click", () => { ui.showAll = true; render(); });
      const btnLess = document.getElementById("btn-show-less");
      if (btnLess) btnLess.addEventListener("click", () => { ui.showAll = false; render(); });

      // Price History
      document.querySelectorAll("[data-hview]").forEach(btn => {
        btn.addEventListener("click", () => { ui.histView = btn.dataset.hview; render(); });
      });
      const gwSel = document.getElementById("hist-gw-sel");
      if (gwSel) gwSel.addEventListener("change", () => { ui.histGw = gwSel.value; render(); });
      document.querySelectorAll("[data-hdir]").forEach(btn => {
        btn.addEventListener("click", () => { ui.histDir = btn.dataset.hdir; render(); });
      });
      const btnSwitchGw = document.getElementById("btn-switch-gw-movers");
      if (btnSwitchGw) btnSwitchGw.addEventListener("click", () => { ui.histView = "gw"; render(); });
      const histSearch = document.getElementById("hist-search");
      if (histSearch) {
        histSearch.addEventListener("input", () => {
          ui.histSearch = histSearch.value;
          const pos = histSearch.selectionStart;
          render();
          const el = document.getElementById("hist-search");
          if (el) { el.focus(); el.setSelectionRange(pos, pos); }
        });
      }

      // Transfer Activity
      document.querySelectorAll("[data-amode]").forEach(btn => {
        btn.addEventListener("click", () => { ui.actMode = btn.dataset.amode; render(); });
      });
      document.querySelectorAll("[data-awin]").forEach(btn => {
        btn.addEventListener("click", () => { ui.actWindow = parseInt(btn.dataset.awin, 10); render(); });
      });
      document.querySelectorAll("[data-awin15]").forEach(btn => {
        btn.addEventListener("click", () => { ui.actWin15 = parseInt(btn.dataset.awin15, 10); render(); });
      });
      document.querySelectorAll("[data-ltab]").forEach(btn => {
        btn.addEventListener("click", () => { ui.leadTab = btn.dataset.ltab; render(); });
      });
      const actInp = document.getElementById("act-add-input");
      const actMenu = document.getElementById("act-combo-menu");
      if (actInp && actMenu) {
        const sortedPool = [...PLAYERS]
          .filter(p => !ui.actPlayers.includes(p.id))
          .sort((a, b) => (b.in24 + b.out24) - (a.in24 + a.out24));

        const renderComboMenu = (query) => {
          const q = String(query || "").trim().toLowerCase();
          const matches = (q
            ? sortedPool.filter(p =>
                p.name.toLowerCase().includes(q) ||
                p.full.toLowerCase().includes(q) ||
                p.team.toLowerCase().includes(q)
              )
            : sortedPool
          ).slice(0, 30);

          if (matches.length === 0) {
            actMenu.innerHTML = `<div style="padding:8px 10px;color:var(--muted);font-size:12px;">No matching players</div>`;
          } else {
            actMenu.innerHTML = matches.map((p, idx) => {
              const netCls = p.net24 > 0 ? "c-green" : (p.net24 < 0 ? "c-red" : "c-muted");
              return `
                <div class="act-combo-opt ${idx === 0 && q ? "hi" : ""}" data-add-pid="${p.id}">
                  <div class="act-combo-left">
                    ${crestHTML(p.team, 16)}
                    <div class="act-combo-name">${esc(p.name)}</div>
                    <span class="act-combo-sub">${esc(p.team)} · £${p.cost.toFixed(1)}m</span>
                  </div>
                  <span class="tabular ${netCls}" style="font-weight:700;flex-shrink:0;">${fmtSignedInt(p.net24)}</span>
                </div>
              `;
            }).join("");
          }
          actMenu.style.display = "block";
          actMenu.querySelectorAll(".act-combo-opt[data-add-pid]").forEach(opt => {
            opt.addEventListener("mousedown", ev => {
              ev.preventDefault();
              const pid = parseInt(opt.dataset.addPid, 10);
              if (pid && !ui.actPlayers.includes(pid) && ui.actPlayers.length < 10) {
                ui.actPlayers.push(pid);
                render();
              }
            });
          });
        };

        actInp.addEventListener("focus", () => renderComboMenu(actInp.value));
        actInp.addEventListener("input", () => renderComboMenu(actInp.value));
        actInp.addEventListener("keydown", ev => {
          if (ev.key === "Escape") {
            actMenu.style.display = "none";
            actInp.blur();
          } else if (ev.key === "Enter") {
            ev.preventDefault();
            const firstOpt = actMenu.querySelector(".act-combo-opt[data-add-pid]");
            if (firstOpt) {
              const pid = parseInt(firstOpt.dataset.addPid, 10);
              if (pid && !ui.actPlayers.includes(pid) && ui.actPlayers.length < 10) {
                ui.actPlayers.push(pid);
                render();
              }
            }
          }
        });
        actInp.addEventListener("blur", () => {
          setTimeout(() => { actMenu.style.display = "none"; }, 120);
        });
      }
      document.querySelectorAll("[data-rm-pid]").forEach(btn => {
        btn.addEventListener("click", () => {
          const pid = parseInt(btn.dataset.rmPid, 10);
          ui.actPlayers = ui.actPlayers.filter(x => x !== pid);
          render();
        });
      });
      document.querySelectorAll("tr.p-row[data-act-pid]").forEach(tr => {
        tr.addEventListener("click", () => {
          const pid = parseInt(tr.dataset.actPid, 10);
          if (!ui.actPlayers.includes(pid) && ui.actPlayers.length < 10) {
            ui.actPlayers.push(pid);
          }
          render();
          const anc = document.getElementById("act-chart-anchor");
          if (anc) anc.scrollIntoView({ behavior: "smooth", block: "start" });
        });
      });
      const actTeamSel = document.getElementById("act-team-sel");
      if (actTeamSel) actTeamSel.addEventListener("change", () => { ui.actTeam = actTeamSel.value; render(); });
      const actSearch = document.getElementById("act-search");
      if (actSearch) {
        actSearch.addEventListener("input", () => {
          ui.actSearch = actSearch.value;
          const pos = actSearch.selectionStart;
          render();
          const el = document.getElementById("act-search");
          if (el) { el.focus(); el.setSelectionRange(pos, pos); }
        });
      }

      // Sparkline hover popover
      const sparkTip = document.getElementById("spark-tip");
      if (sparkTip) {
        sparkTip.style.display = "none";
        document.querySelectorAll(".spark-hit[data-spid]").forEach(el => {
          el.addEventListener("mouseenter", ev => {
            const p = PMAP[parseInt(el.dataset.spid, 10)];
            if (!p) return;
            const html = buildSparkPopoverHTML(p);
            if (!html) return;
            sparkTip.innerHTML = html;
            sparkTip.style.display = "block";
            const x = Math.min(window.innerWidth - 220, ev.clientX + 14);
            const y = Math.min(window.innerHeight - 165, ev.clientY + 12);
            sparkTip.style.left = Math.max(6, x) + "px";
            sparkTip.style.top = Math.max(6, y) + "px";
          });
          el.addEventListener("mousemove", ev => {
            const x = Math.min(window.innerWidth - 220, ev.clientX + 14);
            const y = Math.min(window.innerHeight - 165, ev.clientY + 12);
            sparkTip.style.left = Math.max(6, x) + "px";
            sparkTip.style.top = Math.max(6, y) + "px";
          });
          el.addEventListener("pointerdown", ev => {
            const p = PMAP[parseInt(el.dataset.spid, 10)];
            if (!p) return;
            const html = buildSparkPopoverHTML(p);
            if (!html) return;
            sparkTip.innerHTML = html;
            sparkTip.style.display = "block";
            const x = Math.min(window.innerWidth - 220, (ev.clientX || 12) + 10);
            const y = Math.min(window.innerHeight - 165, (ev.clientY || 12) + 10);
            sparkTip.style.left = Math.max(6, x) + "px";
            sparkTip.style.top = Math.max(6, y) + "px";
          }, { passive: true });
          el.addEventListener("mouseleave", () => { sparkTip.style.display = "none"; });
        });
      }

      // Activity SVG hover tooltip
      const wrap = document.getElementById("act-svg-wrap");
      const tip = document.getElementById("act-tip");
      const xhair = document.getElementById("act-xhair");
      if (wrap && tip) {
        const selIds = ui.actPlayers.filter(id => PMAP[id]);
        const sList = selIds.map(pid => ({ pid, player: PMAP[pid], pts: expandPlayerWindow(pid) }));
        const len = sList[0] ? sList[0].pts.length : 0;
        const padL = parseFloat(wrap.dataset.padl || "52");
        const padR = parseFloat(wrap.dataset.padr || "12");
        const W = parseFloat(wrap.dataset.w || "920");
        const cw = W - padL - padR;
        const isFlow = ui.actMode === "hourly" || ui.actMode === "fine15";
        const uLbl = ui.actMode === "fine15" ? "15m" : "hr";

        wrap.querySelectorAll(".act-hit").forEach(rect => {
          rect.addEventListener("mouseenter", () => {
            const i = parseInt(rect.dataset.i, 10);
            if (!len || !sList[0].pts[i]) return;
            const xSvg = padL + (len === 1 ? cw / 2 : (i / (len - 1)) * cw);
            if (xhair) { xhair.setAttribute("x1", xSvg); xhair.setAttribute("x2", xSvg); xhair.style.display = "block"; }
            const lbl = fmtAxisLabel(sList[0].pts[i].label);
            let rows = "";
            if (sList.length === 1) {
              const pt = sList[0].pts[i];
              rows = isFlow
                ? `<div class="c-green">In/${uLbl}: +${fmtNum(pt.inH)}</div><div class="c-red">Out/${uLbl}: -${fmtNum(pt.outH)}</div><div><b>Net/${uLbl}: ${fmtSignedInt(pt.netH)}</b></div>`
                : `<div class="c-green">Cum In: +${fmtNum(pt.cumIn)}</div><div class="c-red">Cum Out: -${fmtNum(pt.cumOut)}</div><div class="c-primary"><b>Cum Net: ${fmtSignedInt(pt.cumNet)}</b></div>`;
            } else {
              rows = sList.map((s, si) => {
                const pt = s.pts[i];
                const v = isFlow ? pt.netH : pt.cumNet;
                return `<div style="color:${CMP_COLORS[si % CMP_COLORS.length]};font-weight:700;">${esc(s.player.name)}: ${fmtSignedInt(v)}</div>`;
              }).join("");
            }
            tip.innerHTML = `<div style="font-weight:800;margin-bottom:4px;">${lbl}</div>${rows}`;
            tip.style.display = "block";
          });
          rect.addEventListener("mousemove", ev => {
            const box = wrap.getBoundingClientRect();
            const relX = ev.clientX - box.left;
            const relY = ev.clientY - box.top;
            const left = relX > box.width * 0.65 ? relX - 175 : relX + 12;
            tip.style.left = Math.max(4, left) + "px";
            tip.style.top = Math.max(4, relY - 35) + "px";
          });
          rect.addEventListener("pointerdown", ev => {
            const i = parseInt(rect.dataset.i, 10);
            if (!len || !sList[0].pts[i]) return;
            const xSvg = padL + (len === 1 ? cw / 2 : (i / (len - 1)) * cw);
            if (xhair) { xhair.setAttribute("x1", xSvg); xhair.setAttribute("x2", xSvg); xhair.style.display = "block"; }
            const lbl = fmtAxisLabel(sList[0].pts[i].label);
            let rows = "";
            if (sList.length === 1) {
              const pt = sList[0].pts[i];
              rows = isFlow
                ? `<div class="c-green">In/${uLbl}: +${fmtNum(pt.inH)}</div><div class="c-red">Out/${uLbl}: -${fmtNum(pt.outH)}</div><div><b>Net/${uLbl}: ${fmtSignedInt(pt.netH)}</b></div>`
                : `<div class="c-green">Cum In: +${fmtNum(pt.cumIn)}</div><div class="c-red">Cum Out: -${fmtNum(pt.cumOut)}</div><div class="c-primary"><b>Cum Net: ${fmtSignedInt(pt.cumNet)}</b></div>`;
            } else {
              rows = sList.map((s, si) => {
                const pt = s.pts[i];
                const v = isFlow ? pt.netH : pt.cumNet;
                return `<div style="color:${CMP_COLORS[si % CMP_COLORS.length]};font-weight:700;">${esc(s.player.name)}: ${fmtSignedInt(v)}</div>`;
              }).join("");
            }
            tip.innerHTML = `<div style="font-weight:800;margin-bottom:4px;">${lbl}</div>${rows}`;
            tip.style.display = "block";
            const box = wrap.getBoundingClientRect();
            const relX = ev.clientX - box.left;
            const relY = ev.clientY - box.top;
            const left = relX > box.width * 0.65 ? relX - 175 : relX + 12;
            tip.style.left = Math.max(4, left) + "px";
            tip.style.top = Math.max(4, relY - 35) + "px";
          }, { passive: true });
        });
        wrap.addEventListener("mouseleave", () => {
          if (tip) tip.style.display = "none";
          if (xhair) xhair.style.display = "none";
        });
      }
    }

    function closeSwapModal() {
      const modal = document.getElementById("swap-modal");
      if (modal) {
        modal.classList.remove("open");
        modal.innerHTML = "";
      }
    }

    function openSwapModal(origId, curId, clickY = 120) {
      const modal = document.getElementById("swap-modal");
      const mt = DATA.my_team;
      const curP = PMAP[curId] || PMAP[origId];
      const origP = PMAP[origId];
      if (!modal || !mt || !curP) return;

      const padTop = Math.max(16, Math.min((window.innerHeight || 700) - 430, Math.round((clickY || 140) - 90)));
      modal.style.paddingTop = padTop + "px";

      const targetPos = (origP || curP).pos;
      const swaps = getSquadSwaps(mt);
      const activeIds = new Set(
        (mt.picks || []).map(pk => {
          const r = swaps[String(pk.element)];
          return (r && PMAP[r]) ? Number(r) : Number(pk.element);
        })
      );
      const pool = PLAYERS
        .filter(p => p.pos === targetPos && !activeIds.has(p.id))
        .sort((a, b) => (b.in24 + b.out24) - (a.in24 + a.out24));

      const restoreHtml = (origId !== curId && origP)
        ? `<button type="button" class="swap-restore" id="swap-restore-btn">Restore original: ${esc(origP.name)} (${esc(origP.team)} · £${origP.cost.toFixed(1)}m)</button>`
        : "";

      modal.innerHTML = `
        <div class="swap-dialog" role="dialog" aria-modal="true">
          <div class="swap-dlg-hdr">
            <span>Replace ${esc(curP.name)} (${esc(targetPos)})</span>
            <button type="button" class="swap-dlg-close" id="swap-dlg-close" title="Close">×</button>
          </div>
          <div class="swap-dlg-body">
            ${restoreHtml}
            <input type="text" class="inp" id="swap-search-inp" placeholder="Search ${esc(targetPos)} by name or club..." autocomplete="off" />
            <div class="swap-list" id="swap-opt-list"></div>
          </div>
        </div>
      `;
      modal.classList.add("open");

      const listEl = document.getElementById("swap-opt-list");
      const searchEl = document.getElementById("swap-search-inp");
      const renderList = (query) => {
        const q = String(query || "").trim().toLowerCase();
        const matches = (q
          ? pool.filter(p => p.name.toLowerCase().includes(q) || p.full.toLowerCase().includes(q) || p.team.toLowerCase().includes(q))
          : pool
        ).slice(0, 60);

        if (!matches.length) {
          listEl.innerHTML = `<div style="padding:12px;text-align:center;color:var(--muted);font-size:12px;">No matching ${esc(targetPos)} players</div>`;
          return;
        }
        listEl.innerHTML = matches.map(p => {
          const pCls = p.pcp >= 0 ? "c-green" : "c-red";
          return `
            <div class="swap-opt" data-pick-pid="${p.id}">
              <div class="act-combo-left">
                ${crestHTML(p.team, 18)}
                <div class="act-combo-name">${esc(p.name)}</div>
                <span class="act-combo-sub">${esc(p.team)} · £${p.cost.toFixed(1)}m</span>
              </div>
              <span class="tabular ${pCls}" style="font-weight:800;flex-shrink:0;">${fmtSignedPct(p.pcp, 1)}</span>
            </div>
          `;
        }).join("");

        listEl.querySelectorAll(".swap-opt[data-pick-pid]").forEach(el => {
          el.addEventListener("click", () => {
            const newId = parseInt(el.dataset.pickPid, 10);
            saveSquadSwap(mt, origId, newId);
            closeSwapModal();
            render();
          });
        });
      };

      renderList("");
      if (searchEl) {
        searchEl.focus();
        searchEl.addEventListener("input", () => renderList(searchEl.value));
        searchEl.addEventListener("keydown", ev => {
          if (ev.key === "Escape") closeSwapModal();
          else if (ev.key === "Enter") {
            ev.preventDefault();
            const first = listEl.querySelector(".swap-opt[data-pick-pid]");
            if (first) first.click();
          }
        });
      }
      const closeBtn = document.getElementById("swap-dlg-close");
      if (closeBtn) closeBtn.addEventListener("click", closeSwapModal);
      const restoreBtn = document.getElementById("swap-restore-btn");
      if (restoreBtn) {
        restoreBtn.addEventListener("click", () => {
          saveSquadSwap(mt, origId, origId);
          closeSwapModal();
          render();
        });
      }
      modal.onclick = ev => { if (ev.target === modal) closeSwapModal(); };
    }

    function render() {
      saveUi();
      const app = document.getElementById("app");
      if (!app) return;
      if (TAB === "myteam") app.innerHTML = renderMyTeamTab();
      else if (TAB === "history") app.innerHTML = renderPriceHistoryTab();
      else if (TAB === "activity") app.innerHTML = renderTransferActivityTab();
      else app.innerHTML = renderPriceChangesTab();
      bindEvents();
      updateFrameHeight();
    }

    applyTheme(false);
    try {
      new ResizeObserver(() => updateFrameHeight()).observe(document.getElementById("app"));
      const pObs = new MutationObserver(() => applyTheme(true));
      pObs.observe(window.parent.document.documentElement, { attributes: true, attributeFilter: ["class", "style"] });
      pObs.observe(window.parent.document.body, { attributes: true, attributeFilter: ["class", "style"] });
      const stApp = window.parent.document.querySelector('[data-testid="stApp"]');
      if (stApp) pObs.observe(stApp, { attributes: true, attributeFilter: ["class", "style"] });
    } catch (_) {}
    setInterval(() => applyTheme(true), 3000);
    if (window._trCdTimer) clearInterval(window._trCdTimer);
    window._trCdTimer = setInterval(() => {
      const cd = document.getElementById("countdown-val");
      if (cd) cd.textContent = nextPriceWindowText();
    }, 1000);

    let resizeTimer = null;
    window.addEventListener("resize", () => {
      if (TAB === "activity") {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(() => {
          const curW = (document.getElementById("app") && document.getElementById("app").clientWidth) || window.innerWidth;
          if (!ui.lastChartW || Math.abs((curW - 30) - ui.lastChartW) > 18) render();
        }, 120);
      } else {
        updateFrameHeight();
      }
    });

    render();
  </script>
</body>
</html>
"""


def _fetch_latest_scraped_at() -> str:
    try:
        r = api_get(f"{API_BASE}/fpl_metadata", timeout=5)
        if r.ok:
            return str((r.json() or {}).get("scraped_at") or "")
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_metadata.json")
    if os.path.exists(local_p):
        try:
            with open(local_p, "r", encoding="utf-8") as f:
                return str((json.load(f) or {}).get("scraped_at") or "")
        except Exception:
            pass
    return ""


@st.fragment(run_every=60)
def _watch_data_updates(rendered_ts: str) -> None:
    latest_ts = _fetch_latest_scraped_at()
    if (
        latest_ts
        and rendered_ts
        and latest_ts != rendered_ts
        and st.session_state.get("_tr_last_refresh_ts") != latest_ts
    ):
        st.session_state["_tr_last_refresh_ts"] = latest_ts
        load_shared_fpl_metadata.clear()
        load_shared_fpl_players_df.clear()
        load_transfers_history_df.clear()
        load_transfers_spark_df.clear()
        load_transfers_fine_df.clear()
        load_price_history.clear()
        build_sparkline_map.clear()
        build_activity_series.clear()
        st.rerun(scope="app")


def main() -> None:
    _inject_page_chrome_css()

    meta = load_fpl_metadata()
    updated_str = _format_updated_ts(meta.get("scraped_at"))

    raw_qp_tab = st.query_params.get("tr_tab") or st.query_params.get("tab") or ""
    qp_tab = raw_qp_tab if raw_qp_tab in TAB_KEYS else "prices"
    if "tr_active_tab" not in st.session_state or st.session_state["tr_active_tab"] not in TAB_KEYS:
        st.session_state["tr_active_tab"] = qp_tab
    elif raw_qp_tab in TAB_KEYS and raw_qp_tab != st.session_state.get("_tr_last_qp_tab"):
        st.session_state["tr_active_tab"] = raw_qp_tab
    active_tab = st.session_state["tr_active_tab"]
    st.session_state["_tr_last_qp_tab"] = active_tab

    gw_num = meta.get("current_gameweek")
    gw_pill_html = f'<span class="fpl-nav-pill tabular">GW{int(gw_num)}</span>' if gw_num else ""
    upd_html = f'<div class="fpl-upd-meta">Updated: <b>{updated_str}</b></div>' if updated_str else ""
    with st.container(key="tr_nav_bar"):
        st.markdown(
            f"""
            <div class="fpl-unified-nav">
              <div class="fpl-nav-left">
                <span class="fpl-pl-emblem" style="-webkit-mask-image:url('{PL_ICON_URI}');mask-image:url('{PL_ICON_URI}');"></span>
                <span class="fpl-nav-title">FPL Transfer Room</span>
                {gw_pill_html}
              </div>
              {upd_html}
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.container(key="tr_tabs_row"):
            t_cols = st.columns(len(TABS))
            for col, (t_key, t_lbl) in zip(t_cols, TABS):
                with col:
                    if st.button(
                        t_lbl,
                        key=f"tr_tab_btn_{t_key}",
                        type="primary" if active_tab == t_key else "secondary",
                    ):
                        st.session_state["tr_active_tab"] = t_key
                        st.session_state["_tr_last_qp_tab"] = t_key
                        st.query_params["tr_tab"] = t_key
                        if "tab" in st.query_params:
                            del st.query_params["tab"]
                        st.rerun()

    if st.query_params.get("tr_tab") != active_tab:
        st.query_params["tr_tab"] = active_tab
    if "tab" in st.query_params:
        del st.query_params["tab"]

    try:
        tasks = {
            "df_players": load_players_df,
            "teams_meta": load_team_meta,
            "spark_df": load_transfers_spark_df,
        }
        if active_tab == "activity":
            tasks["th_df"] = load_transfers_history_df
            tasks["fine_df"] = load_transfers_fine_df
        elif active_tab == "history":
            tasks["price_history"] = load_price_history
        res = run_parallel(tasks, max_workers=4)
        df_players = res["df_players"]
        teams_meta = res["teams_meta"]
        spark_df = res["spark_df"]
        if active_tab == "activity":
            th_df = res["th_df"]
            fine_df = res["fine_df"]
        else:
            th_df = pd.DataFrame(columns=["ts", "id", "tin", "tout"])
            fine_df = spark_df
        prefetched_price_history = res.get("price_history")
        spark_map = build_sparkline_map(spark_df, th_df)
        players_payload = build_players_payload(df_players, spark_map)
        render_data_health_banner(meta.get("scraped_at"), sla_minutes=45, label="FPL data", data_empty=df_players.empty)
    except Exception as e:
        render_api_error("FPL Transfer Room", e)
        st.stop()

    if "tr_team_id" not in st.session_state:
        qp_tid = str(st.query_params.get("team_id", "") or "").strip()
        if qp_tid.isdigit() and int(qp_tid) > 0:
            st.session_state["tr_team_id"] = qp_tid
        else:
            st.session_state["tr_team_id"] = get_cookie_int_str(COOKIE_FPL_TEAM_ID)

    my_team_data = None
    my_team_err = st.session_state.get("tr_team_err")
    if active_tab == "myteam":
        if st.session_state.pop("tr_clear_pending", False):
            st.session_state["tr_team_id_input"] = ""
        elif "tr_team_id_input" not in st.session_state:
            st.session_state["tr_team_id_input"] = st.session_state["tr_team_id"]

        with st.container(key="tr_myteam_bar"):
            with st.form("my_team_form", clear_on_submit=False):
                f_col1, f_col2, f_col3 = st.columns([2.1, 0.85, 1.05], vertical_alignment="center")
                with f_col1:
                    st.text_input(
                        "FPL Manager ID",
                        placeholder="Enter FPL Manager ID (e.g. 123456)",
                        label_visibility="collapsed",
                        key="tr_team_id_input",
                    )
                with f_col2:
                    load_clicked = st.form_submit_button("Load Team", type="primary", width="stretch")
                with f_col3:
                    clear_clicked = st.form_submit_button("Clear Transfers", width="stretch")

        if clear_clicked:
            st.session_state["tr_clear_swaps_nonce"] = int(st.session_state.get("tr_clear_swaps_nonce", 0)) + 1
            st.rerun()
        elif load_clicked:
            cleaned = str(st.session_state.get("tr_team_id_input", "") or "").strip()
            if cleaned.isdigit() and int(cleaned) > 0:
                st.session_state["tr_team_id"] = cleaned
                st.session_state["tr_team_err"] = None
                st.query_params["team_id"] = cleaned
                st.rerun()
            elif cleaned:
                st.session_state["tr_team_err"] = "Please enter a valid numeric FPL Manager ID."
                st.rerun()
            else:
                st.session_state["tr_team_id"] = ""
                st.session_state["tr_team_err"] = None
                if "team_id" in st.query_params:
                    del st.query_params["team_id"]
                st.rerun()

        my_team_err = st.session_state.get("tr_team_err")

    active_tid = str(st.session_state.get("tr_team_id", "") or "").strip()
    if not my_team_err and active_tid.isdigit() and int(active_tid) > 0:
        if st.query_params.get("team_id") != active_tid:
            st.query_params["team_id"] = active_tid
        with st.spinner("Loading FPL squad..."):
            my_team_data, my_team_err = load_my_team(int(active_tid))

    price_history_data = prefetched_price_history if active_tab == "history" else None
    if active_tab == "activity":
        _act_cached = build_activity_series(th_df, fine_df)
        _utz = get_user_tz()
        activity_data = {
            "hourly": {
                "ts": shift_iso_labels_to_user_tz(_act_cached["hourly"]["ts"], user_tz=_utz),
                "series": _act_cached["hourly"]["series"],
            },
            "fine15": {
                "ts": shift_iso_labels_to_user_tz(_act_cached["fine15"]["ts"], user_tz=_utz),
                "series": _act_cached["fine15"]["series"],
            },
        }
    else:
        activity_data = None

    cur_gw = _safe_int(meta.get("current_gameweek"), 15)
    next_gw = _safe_int(meta.get("next_gameweek"), cur_gw + 1)
    bundle = {
        "tab": active_tab,
        "current_gw": meta.get("current_gameweek"),
        "next_gw": next_gw,
        "players": players_payload,
        "teams": teams_meta,
        "my_team": my_team_data,
        "my_team_error": my_team_err,
        "clear_swaps_nonce": int(st.session_state.get("tr_clear_swaps_nonce", 0)),
        "price_history": price_history_data,
        "activity": activity_data,
    }
    bundle_json = json.dumps(bundle, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("</", "<\\/")
    html = HTML_TEMPLATE.replace("__BUNDLE_JSON__", bundle_json)
    if not active_tid or not my_team_err:
        html = inject_cookie_sync(html, {COOKIE_FPL_TEAM_ID: active_tid})
    else:
        html = inject_tz_cookie_sync(html)
    components.html(html, height=820, scrolling=False)
    _watch_data_updates(str(meta.get("scraped_at") or ""))


main()
