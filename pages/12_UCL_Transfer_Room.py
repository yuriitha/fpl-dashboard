import html as html_mod
import importlib
import json
import math
import os
import re
import sys
from datetime import datetime, timezone

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(
    page_title="UCL Transfer Room",
    layout="wide",
    initial_sidebar_state="expanded",
)

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import sidebar_icons

if "UCL_Transfer_Room" not in getattr(sidebar_icons, "_SIDEBAR_ICONS_CSS", ""):
    importlib.reload(sidebar_icons)
sidebar_icons.inject_sidebar_icons()

from fpl_common import (
    API_BASE,
    COOKIE_UCL_GUID,
    api_get,
    api_read_parquet,
    format_ts_user,
    get_cookie_val,
    get_user_tz,
    inject_cookie_sync,
    inject_tz_cookie_sync,
    load_shared_ucl_metadata,
    load_shared_ucl_players_df,
    render_api_error,
    render_data_health_banner,
    run_parallel,
    shift_iso_labels_to_user_tz,
)
LOCAL_STREAMLIT_DIR = "/opt/streamlit"
UEFA_ICON_URI = f"data:image/png;base64,{sidebar_icons._UEFA_MASK_B64}"

TABS = [
    ("prices", "Price Forecast"),
    ("myteam", "My Team"),
    ("history", "Price History"),
    ("activity", "Transfer Activity"),
]
TAB_KEYS = [t[0] for t in TABS]

POS_NORM = {"GK": "GK", "GKP": "GK", "DEF": "DEF", "MID": "MID", "FW": "FWD", "FWD": "FWD"}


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
                padding-top: 3.4rem !important;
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

        /* Unified header bar matching FPL Transfer Room / Main Hub / Matrix / Stats */
        .fpl-unified-nav {
            max-width: 1560px;
            margin: 0 auto 8px auto;
            background: var(--tr-card);
            border: 1px solid var(--tr-border);
            border-radius: 12px;
            box-shadow: var(--tr-shadow);
            padding: 8px 14px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 6px 14px;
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

        /* Unified Tabs Bar */
        .st-key-utr_nav_bar {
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
        .st-key-utr_nav_bar .fpl-unified-nav {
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
        .st-key-utr_nav_bar [data-testid="stVerticalBlock"],
        .st-key-utr_nav_bar [data-testid="stElementContainer"],
        .st-key-utr_nav_bar [data-testid="stLayoutWrapper"],
        .st-key-utr_tabs_row,
        .st-key-utr_tabs_row [data-testid="stColumn"],
        .st-key-utr_tabs_row [data-testid="stButton"] {
            gap: 0 !important;
            margin: 0 !important;
            padding: 0 !important;
            min-height: 0 !important;
            line-height: 1 !important;
        }
        .st-key-utr_tabs_row [data-testid="stHorizontalBlock"] {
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
        .st-key-utr_tabs_row [data-testid="stColumn"] {
            width: auto !important;
            flex: 0 0 auto !important;
            min-width: 0 !important;
        }
        .st-key-utr_tabs_row button {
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
        .st-key-utr_tabs_row button > div,
        .st-key-utr_tabs_row button [data-testid="stMarkdownContainer"] {
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.25 !important;
            overflow: visible !important;
        }
        .st-key-utr_tabs_row button[kind="secondary"],
        .st-key-utr_tabs_row [data-testid="stBaseButton-secondary"] {
            border: none !important;
            background: transparent !important;
            color: var(--tr-muted) !important;
        }
        .st-key-utr_tabs_row button[kind="secondary"]:hover,
        .st-key-utr_tabs_row [data-testid="stBaseButton-secondary"]:hover {
            color: var(--tr-text) !important;
            border: none !important;
            background: transparent !important;
        }
        .st-key-utr_tabs_row button[kind="primary"],
        .st-key-utr_tabs_row [data-testid="stBaseButton-primary"] {
            background: var(--tr-primary) !important;
            color: var(--tr-primary-fg) !important;
            border: none !important;
            box-shadow: 0 1px 2px rgba(0, 0, 0, 0.14) !important;
        }
        .st-key-utr_tabs_row button[kind="primary"] p,
        .st-key-utr_tabs_row button[kind="primary"] span,
        .st-key-utr_tabs_row [data-testid="stBaseButton-primary"] p,
        .st-key-utr_tabs_row [data-testid="stBaseButton-primary"] span {
            color: var(--tr-primary-fg) !important;
        }
        .st-key-utr_tabs_row button p {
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
        .st-key-utr_nav_bar [data-testid="stElementContainer"] {
            margin: 0 !important;
        }
        .st-key-utr_nav_bar [data-testid="stMarkdownContainer"],
        .st-key-utr_nav_bar [data-testid="stMarkdownContainer"] p {
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.4 !important;
        }

        /* My Team GUID / URL form card */
        .st-key-utr_myteam_bar {
            max-width: 1560px !important;
            margin: 0 auto 6px auto !important;
        }
        .st-key-utr_myteam_bar [data-testid="stForm"] {
            background: var(--tr-card) !important;
            border: 1px solid var(--tr-border) !important;
            border-radius: 12px !important;
            box-shadow: var(--tr-shadow) !important;
            padding: 8px 12px !important;
        }
        .st-key-utr_myteam_bar [data-testid="stHorizontalBlock"] {
            align-items: center !important;
            gap: 8px !important;
        }
        .st-key-utr_myteam_bar [data-testid="stTextInputRootElement"],
        .st-key-utr_myteam_bar [data-testid="stTextInputRootElement"] > div,
        .st-key-utr_myteam_bar [data-baseweb="input"],
        .st-key-utr_myteam_bar [data-baseweb="base-input"] {
            background: var(--tr-card-2) !important;
            border: 1px solid var(--tr-border) !important;
            border-radius: 8px !important;
            box-shadow: none !important;
            outline: none !important;
        }
        .st-key-utr_myteam_bar [data-testid="stTextInputRootElement"]:focus-within,
        .st-key-utr_myteam_bar [data-baseweb="input"]:focus-within {
            border-color: var(--tr-primary) !important;
            box-shadow: 0 0 0 1px var(--tr-primary) !important;
        }
        .st-key-utr_myteam_bar [data-testid="stTextInputRootElement"] > div:focus-within,
        .st-key-utr_myteam_bar [data-baseweb="base-input"]:focus-within {
            border-color: transparent !important;
            box-shadow: none !important;
        }
        .st-key-utr_myteam_bar input {
            background: transparent !important;
            color: var(--tr-text) !important;
            font-weight: 600 !important;
            font-size: 13px !important;
            caret-color: var(--tr-primary) !important;
        }
        .st-key-utr_myteam_bar input::placeholder {
            color: var(--tr-muted) !important;
            opacity: 0.8 !important;
        }
        .st-key-utr_myteam_bar [data-testid="InputInstructions"] {
            display: none !important;
        }
        .st-key-utr_myteam_bar [data-testid="stFormSubmitButton"] button {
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
        .st-key-utr_myteam_bar button > div,
        .st-key-utr_myteam_bar button [data-testid="stMarkdownContainer"] {
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.3 !important;
            overflow: visible !important;
        }
        .st-key-utr_myteam_bar [data-testid="stFormSubmitButton"] button[kind*="primary"],
        .st-key-utr_myteam_bar [data-testid="stBaseButton-primaryFormSubmit"] {
            background: var(--tr-primary) !important;
            color: var(--tr-primary-fg) !important;
            border: 1px solid var(--tr-primary) !important;
        }
        .st-key-utr_myteam_bar [data-testid="stFormSubmitButton"] button[kind*="primary"] p,
        .st-key-utr_myteam_bar [data-testid="stBaseButton-primaryFormSubmit"] p {
            color: var(--tr-primary-fg) !important;
            font-weight: 700 !important;
        }
        .st-key-utr_myteam_bar [data-testid="stFormSubmitButton"] button[kind*="secondary"],
        .st-key-utr_myteam_bar [data-testid="stBaseButton-secondaryFormSubmit"] {
            background: var(--tr-card-2) !important;
            color: var(--tr-muted) !important;
            border: 1px solid var(--tr-border) !important;
        }
        .st-key-utr_myteam_bar [data-testid="stFormSubmitButton"] button[kind*="secondary"]:hover,
        .st-key-utr_myteam_bar [data-testid="stBaseButton-secondaryFormSubmit"]:hover {
            color: var(--tr-text) !important;
            border-color: var(--tr-primary) !important;
        }
        .st-key-utr_myteam_bar [data-testid="stFormSubmitButton"] button p {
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
        .st-key-utr_search_results {
            background: var(--tr-card) !important;
            border: 1px solid var(--tr-border) !important;
            border-radius: 12px !important;
            padding: 10px 14px !important;
            margin-top: -2px !important;
            margin-bottom: 10px !important;
            box-shadow: var(--tr-shadow) !important;
        }
        .st-key-utr_search_results [data-testid="stVerticalBlock"] {
            gap: 0.32rem !important;
        }
        .st-key-utr_search_results [data-testid="stHorizontalBlock"] {
            align-items: center !important;
            gap: 0.5rem !important;
            padding: 4px 6px !important;
            border-radius: 8px !important;
            background: var(--tr-card-2) !important;
            border: 1px solid var(--tr-border) !important;
        }
        .utr-sr-hdr {
            font-size: 11.8px;
            font-weight: 700;
            color: var(--tr-muted);
            margin-bottom: 2px;
        }
        .utr-sr-row {
            display: flex;
            flex-direction: column;
            gap: 1px;
            line-height: 1.25;
        }
        .utr-sr-name {
            font-size: 13px;
            font-weight: 800;
            color: var(--tr-text);
        }
        .utr-sr-meta {
            font-size: 11.3px;
            color: var(--tr-muted);
        }
        .st-key-utr_search_results button {
            min-height: 30px !important;
            height: 30px !important;
            border-radius: 8px !important;
            padding: 0 12px !important;
            font-size: 12px !important;
            font-weight: 700 !important;
            box-shadow: none !important;
            background: var(--tr-primary) !important;
            color: var(--tr-primary-fg) !important;
            border: 1px solid var(--tr-primary) !important;
        }
        .st-key-utr_search_results button p {
            color: var(--tr-primary-fg) !important;
            font-size: 12px !important;
            font-weight: 700 !important;
            margin: 0 !important;
            line-height: 1.2 !important;
        }
        .st-key-utr_search_results button[kind="secondary"] {
            background: var(--tr-card-2) !important;
            color: var(--tr-muted) !important;
            border: 1px solid var(--tr-border) !important;
        }
        .st-key-utr_search_results button[kind="secondary"] p {
            color: var(--tr-muted) !important;
        }
        @media (max-width: 1024px) {
            .st-key-utr_tabs_row [data-testid="stHorizontalBlock"] {
                max-width: 100% !important;
                overflow-x: auto !important;
                -webkit-overflow-scrolling: touch !important;
                scrollbar-width: none !important;
            }
            .st-key-utr_tabs_row [data-testid="stHorizontalBlock"]::-webkit-scrollbar {
                display: none !important;
            }
            .st-key-utr_tabs_row button {
                padding: 0 10px !important;
                font-size: 11.8px !important;
            }
        }
        @media (max-width: 640px) {
            .fpl-unified-nav {
                padding: 7px 10px;
                gap: 4px 8px;
                margin-bottom: 5px;
            }
            .fpl-pl-emblem { width: 20px; height: 20px; }
            .fpl-nav-title { font-size: 14.2px; }
            .fpl-nav-pill { font-size: 10px; padding: 1.5px 7px; }
            .fpl-upd-meta { font-size: 10.2px; }
            .st-key-utr_nav_bar { padding: 5px 8px !important; margin-bottom: 5px !important; }
            .st-key-utr_tabs_row [data-testid="stHorizontalBlock"] {
                display: grid !important;
                grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
                width: 100% !important;
                gap: 3px !important;
                padding: 3px !important;
            }
            .st-key-utr_tabs_row [data-testid="stColumn"],
            .st-key-utr_tabs_row [data-testid="stVerticalBlock"],
            .st-key-utr_tabs_row [data-testid="stElementContainer"],
            .st-key-utr_tabs_row [data-testid="stButton"],
            .st-key-utr_tabs_row button {
                width: 100% !important;
                max-width: 100% !important;
                min-width: 0 !important;
            }
            .st-key-utr_tabs_row button {
                padding: 0 6px !important;
                min-height: 26px !important;
                height: 26px !important;
                font-size: 11px !important;
                line-height: 1.25 !important;
            }
            .st-key-utr_tabs_row button p {
                font-size: 11px !important;
                line-height: 1.25 !important;
            }
            .st-key-utr_myteam_bar [data-testid="stFormSubmitButton"] button {
                min-height: 32px !important;
                height: 32px !important;
                font-size: 11.5px !important;
            }
            .st-key-utr_myteam_bar [data-testid="stFormSubmitButton"] button p {
                font-size: 11.5px !important;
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


def _deadline_iso_kyiv(meta: dict) -> str:
    raw = _safe_str(meta.get("next_deadline_kyiv"))
    m = re.search(r"(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}:\d{2})", raw)
    if m:
        # Kyiv winter is UTC+2, summer UTC+3; metadata already reflects Kyiv wall clock
        # Use Europe/Kyiv offset via zoneinfo if available
        dt_naive = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M:%S")
        try:
            from zoneinfo import ZoneInfo
            return dt_naive.replace(tzinfo=ZoneInfo("Europe/Kyiv")).isoformat()
        except Exception:
            return dt_naive.strftime("%Y-%m-%dT%H:%M:%S+02:00")
    return ""


def load_ucl_metadata() -> dict:
    return load_shared_ucl_metadata()


def load_ucl_players_df() -> pd.DataFrame:
    return load_shared_ucl_players_df()


@st.cache_data(ttl=300, max_entries=2)
def load_ucl_price_history() -> dict:
    try:
        r = api_get(f"{API_BASE}/ucl_price_history", timeout=12)
        if r.ok:
            return r.json()
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "ucl_price_history.json")
    if os.path.exists(local_p):
        try:
            with open(local_p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"current_md": 7, "algorithm_summary": {}, "transitions": [], "forecast_next_md": {"players": {}, "summary": {}}}


@st.cache_data(ttl=180, max_entries=2)
def load_ucl_transfers_14d_df() -> pd.DataFrame:
    cols = ["ts", "id", "tin", "tout"]
    try:
        df = api_read_parquet(f"{API_BASE}/ucl_transfers_history_14d", columns=cols)
        if df is not None:
            return df
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "ucl_transfers_history_14d.parquet")
    if os.path.exists(local_p):
        try:
            return pd.read_parquet(local_p, columns=cols)
        except Exception:
            pass
    return pd.DataFrame(columns=cols)


@st.cache_data(ttl=180, max_entries=2)
def load_ucl_transfers_fine_df() -> pd.DataFrame:
    cols = ["ts", "id", "tin", "tout"]
    try:
        df = api_read_parquet(f"{API_BASE}/ucl_transfers_history_fine", columns=cols)
        if df is not None:
            return df
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "ucl_transfers_history_fine.parquet")
    if os.path.exists(local_p):
        try:
            return pd.read_parquet(local_p, columns=cols)
        except Exception:
            pass
    return pd.DataFrame(columns=cols)


@st.cache_data(ttl=180, max_entries=2)
def build_ucl_activity_series(hourly_df: pd.DataFrame, fine_df: pd.DataFrame) -> dict:
    # 1) Hourly up to 14d series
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
            fdf = fdf.sort_values(["id", "ts"]).drop_duplicates(subset=["id", "ts_15"], keep="first")
            ts_totals = fdf.groupby("ts_15")["tin"].sum().sort_index()
            if len(ts_totals) >= 2:
                keep_mask = [True] + [
                    bool(ts_totals.iloc[i] != ts_totals.iloc[i - 1])
                    for i in range(1, len(ts_totals))
                ]
                kept_ts = list(ts_totals.index[keep_mask])
                if len(kept_ts) >= 2:
                    fdf = fdf[fdf["ts_15"].isin(kept_ts)].sort_values(["id", "ts_15"]).copy()
                    fdf["in_15"] = fdf.groupby("id")["tin"].diff().fillna(0).clip(lower=0).astype(int)
                    fdf["out_15"] = fdf.groupby("id")["tout"].diff().fillna(0).clip(lower=0).astype(int)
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


def _extract_ucl_guid(raw: str) -> str:
    m = re.search(
        r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
        str(raw or ""),
    )
    return m.group(0).lower() if m else ""


@st.cache_data(ttl=120, max_entries=4)
def _fetch_ucl_my_team_cached(clean_guid: str) -> dict:
    r = api_get(f"{API_BASE}/ucl_my_team/{clean_guid}", timeout=28)
    if r.ok:
        return r.json()
    raise RuntimeError(f"HTTP {r.status_code}")


def load_ucl_my_team(guid_or_url: str) -> dict:
    clean_guid = _extract_ucl_guid(guid_or_url)
    if not clean_guid:
        return {"ok": False, "error": "Could not find a valid 36-char UEFA GUID in your input or URL."}
    try:
        return _fetch_ucl_my_team_cached(clean_guid)
    except Exception as e:
        return {"ok": False, "error": str(e)}


def search_ucl_managers(query: str, limit: int = 12) -> dict:
    q = str(query or "").strip()
    if len(q) < 2:
        return {"results": [], "total_indexed": 0, "error": "Enter at least 2 characters to search."}
    try:
        r = api_get(
            f"{API_BASE}/ucl_managers_search",
            params={"q": q, "limit": int(limit)},
            timeout=12,
        )
        if r.ok:
            data = r.json()
            if isinstance(data, dict):
                return data
        return {"results": [], "total_indexed": 0, "error": f"Search HTTP {r.status_code}"}
    except Exception as e:
        return {"results": [], "total_indexed": 0, "error": str(e)}


def build_players_payload(df_players: pd.DataFrame, ph_data: dict) -> list[dict]:
    fc_root = (ph_data or {}).get("forecast_next_md") or {}
    fc_players = fc_root.get("players") or {}

    pq_by_id: dict[str, dict] = {}
    for r in df_players.to_dict("records"):
        pid = _safe_str(r.get("id"))
        if pid:
            pq_by_id[pid] = r

    all_ids = list(dict.fromkeys(list(pq_by_id.keys()) + list(fc_players.keys())))
    out: list[dict] = []

    for pid in all_ids:
        pq = pq_by_id.get(pid) or {}
        fc = fc_players.get(pid) or {}

        pos_raw = _safe_str(pq.get("Pos") or fc.get("pos")).upper()
        pos = POS_NORM.get(pos_raw, pos_raw or "MID")
        price = _safe_float(pq.get("Price") if pq else fc.get("curr_price"), 0.0, 1)
        if price <= 0:
            price = _safe_float(fc.get("curr_price"), 0.0, 1)
        if price <= 0:
            continue

        t_in = _safe_int(pq.get("In"), 0)
        t_out = _safe_int(pq.get("Out"), 0)
        in24 = _safe_int(pq.get("In 24"), 0)
        out24 = _safe_int(pq.get("Out 24"), 0)

        name = _safe_str(fc.get("name") or pq.get("Player") or pid)
        full_name = _safe_str(pq.get("Player") or fc.get("name") or pid)
        team = _safe_str(pq.get("Team") or fc.get("team")).upper()
        team_name = _safe_str(pq.get("Team Name") or team)
        tid = _safe_str(fc.get("tId"))

        status_flag = _safe_str(pq.get("Status"))
        injury_name = _safe_str(pq.get("injury_name"))
        expected_ret = _safe_str(pq.get("expected_return"))
        tr_status = _safe_str(pq.get("Training Status"))

        out.append({
            "id": pid,
            "name": name,
            "full": full_name,
            "team": team,
            "team_name": team_name,
            "tId": tid,
            "pos": pos,
            "ppos": _safe_str(pq.get("Pl Pos") or pos),
            "price": price,
            "start_price": _safe_float(fc.get("start_price"), price, 1),
            "season_delta": _safe_float(fc.get("season_delta"), 0.0, 1),
            "last_dv": _safe_float(fc.get("last_dv"), 0.0, 1),
            "p_a": _safe_int(fc.get("p_a"), 0),
            "p_b": _safe_int(fc.get("p_b"), 0),
            "sum2": _safe_int(fc.get("sum2"), 0),
            "pred_delta": _safe_float(fc.get("pred_delta"), 0.0, 1),
            "fc_status": _safe_str(fc.get("status"), "Stable"),
            "fc_conf": _safe_str(fc.get("confidence"), "High"),
            "pts_hist": fc.get("pts_history") or [],
            "price_hist": fc.get("price_history") or [price],
            "sel": _safe_float(pq.get("Selected"), 0.0, 1),
            "t1k": _safe_float(pq.get("Top 1K"), 0.0, 1),
            "t2_5k": _safe_float(pq.get("Top 2.5K"), 0.0, 1),
            "t5k": _safe_float(pq.get("Top 5K"), 0.0, 1),
            "t10k": _safe_float(pq.get("Top 10K"), 0.0, 1),
            "t50k": _safe_float(pq.get("Top 50K"), 0.0, 1),
            "cap": _safe_float(pq.get("Captain"), 0.0, 2),
            "mins": _safe_int(pq.get("Mins"), 0),
            "g": _safe_int(pq.get("G"), 0),
            "a": _safe_int(pq.get("A"), 0),
            "ppm": _safe_float(pq.get("PPM"), 0.0, 1),
            "tin": t_in,
            "tout": t_out,
            "tnet": t_in - t_out,
            "in24": in24,
            "out24": out24,
            "net24": in24 - out24,
            "status_flag": status_flag,
            "injury": injury_name,
            "expected_ret": expected_ret,
            "training": tr_status,
        })

    return out


def _build_team_palette(players: list[dict]) -> dict[str, dict]:
    teams: dict[str, dict] = {}
    palette = [
        "#0284c7", "#dc2626", "#059669", "#d97706", "#7c3aed",
        "#0891b2", "#db2777", "#4f46e5", "#0d9488", "#ea580c",
    ]
    for p in players:
        c = p["team"]
        if not c or c in teams:
            continue
        col = palette[sum(ord(ch) for ch in c) % len(palette)]
        tid = p.get("tId") or ""
        teams[c] = {
            "code": c,
            "name": p.get("team_name") or c,
            "tId": tid,
            "color": col,
            "logo": f"https://img.uefa.com/imgml/TP/teams/logos/70x70/{tid}.png" if tid else "",
        }
    return teams


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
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
    padding: 2px 1px 16px 1px;
  }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: var(--shadow);
  }
  .tbl-card { overflow: hidden; }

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

  /* Collapsible info box */
  .algo-card {
    padding: 9px 13px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .algo-hdr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    cursor: pointer;
    user-select: none;
  }
  .algo-title {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    font-size: 12.2px;
    font-weight: 700;
    color: var(--text);
  }
  .algo-tag {
    display: inline-flex;
    align-items: center;
    padding: 1.5px 7px;
    border-radius: 999px;
    font-size: 10.2px;
    font-weight: 800;
    background: var(--green-soft);
    color: var(--green);
  }
  .algo-body {
    font-size: 12px;
    color: var(--muted);
    border-top: 1px solid var(--border);
    padding-top: 8px;
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px;
  }
  .algo-box {
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 10px;
  }
  .algo-box b { color: var(--text); display: block; margin-bottom: 3px; font-size: 11.6px; }

  /* Toolbar */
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
  .pill-btn.amber.active { background: var(--amber); border-color: var(--amber); color: #fff; }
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
  .inp-search { min-width: 175px; }

  /* Table */
  .tbl-wrap { overflow-x: auto; }
  table.tr-tbl {
    width: 100%;
    border-collapse: collapse;
    font-size: 12.7px;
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
  table.tr-tbl tbody tr.p-row.owned-row { background: rgba(2, 132, 199, 0.065); }
  table.tr-tbl tbody tr.p-row.owned-row:hover { background: var(--card-2); }
  table.tr-tbl td {
    padding: 7.5px 10px;
    vertical-align: middle;
    white-space: nowrap;
  }
  .p-cell {
    display: flex;
    align-items: center;
    gap: 9px;
    min-width: 158px;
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
  .club-fallback {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    border-radius: 6px;
    font-size: 8.5px;
    font-weight: 800;
    color: #fff;
    letter-spacing: -0.02em;
  }
  .p-meta { display: flex; flex-direction: column; line-height: 1.25; }
  .p-name { font-weight: 700; color: var(--text); display: flex; align-items: center; gap: 5px; }
  .p-sub { font-size: 11px; color: var(--muted); font-weight: 600; }

  .badge {
    display: inline-flex;
    align-items: center;
    padding: 1px 6px;
    border-radius: 999px;
    font-size: 9.8px;
    font-weight: 700;
    letter-spacing: 0.02em;
  }
  .b-xi { background: rgba(16, 185, 129, 0.14); color: var(--green); }
  .b-cap { background: var(--primary); color: var(--primary-fg); font-weight: 800; }
  .b-bench { background: var(--card-2); color: var(--muted); border: 1px solid var(--border); }
  .b-inj { background: var(--red-soft); color: var(--red); }
  .b-warn { background: var(--amber-soft); color: var(--amber); }

  /* Manager Info Card */
  .mgr-card {
    padding: 12px 15px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px 18px;
  }
  .mgr-main { display: flex; flex-direction: column; gap: 2px; }
  .mgr-name { font-size: 15.5px; font-weight: 800; letter-spacing: -0.015em; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .mgr-sub { font-size: 11.6px; color: var(--muted); font-weight: 600; }
  .mgr-stats { display: flex; flex-wrap: wrap; align-items: center; gap: 14px; }
  .mgr-stat { display: flex; flex-direction: column; gap: 1px; }
  .mgr-stat-k { font-size: 10px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); }
  .mgr-stat-v { font-size: 14px; font-weight: 800; color: var(--text); }
  .copy-mini-btn {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--muted);
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 10.6px;
    font-weight: 700;
    cursor: pointer;
    margin-left: 4px;
    transition: all 0.14s ease;
  }
  .copy-mini-btn:hover { color: var(--text); border-color: var(--primary); }
  .ext-link-btn {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    border: 1px solid var(--primary);
    background: var(--primary);
    color: var(--primary-fg);
    border-radius: 7.5px;
    padding: 4px 10px;
    font-size: 11.4px;
    font-weight: 700;
    text-decoration: none;
    white-space: nowrap;
  }
  .ext-link-btn:hover { opacity: 0.92; }
  .guid-help {
    padding: 10px 14px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .guid-help-hdr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    cursor: pointer;
    user-select: none;
  }
  .guid-help-steps {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    font-size: 11.8px;
    color: var(--muted);
    border-top: 1px solid var(--border);
    padding-top: 8px;
  }
  .guid-help-steps code {
    background: var(--card-2);
    border: 1px solid var(--border);
    padding: 1px 5px;
    border-radius: 5px;
    font-size: 10.8px;
    color: var(--text);
  }

  /* Forecast Pill */
  .fc-pill {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 8px;
    border-radius: 7px;
    font-size: 11.4px;
    font-weight: 700;
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--muted);
  }
  .fc-pos2 { background: var(--green-soft); color: var(--green); border-color: rgba(16,185,129,0.5); font-weight: 800; }
  .fc-pos1 { background: var(--green-soft); color: var(--green); border-color: rgba(16,185,129,0.3); }
  .fc-near { background: var(--amber-soft); color: var(--amber); border-color: rgba(245,158,11,0.35); }
  .fc-neg1 { background: var(--red-soft); color: var(--red); border-color: rgba(244,63,94,0.35); }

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
  .det-k { font-size: 10.3px; color: var(--muted); font-weight: 700; text-transform: uppercase; }
  .det-v { font-weight: 700; }

  .banner {
    padding: 10px 14px;
    border-radius: 10px;
    font-size: 12.4px;
    font-weight: 600;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .banner-warn { background: var(--amber-soft); color: var(--amber); border: 1px solid rgba(245,158,11,0.3); }
  .banner-ok { background: var(--green-soft); color: var(--green); border: 1px solid rgba(16,185,129,0.3); }
  .empty-box {
    padding: 28px 18px;
    text-align: center;
    color: var(--muted);
    font-size: 12.8px;
  }
  .show-more-bar {
    padding: 10px;
    display: flex;
    justify-content: center;
    border-top: 1px solid var(--border);
  }

  /* My Team Builder */
  .builder-card {
    padding: 12px 14px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .builder-top {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .quota-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
  .quota-pill {
    font-size: 11.2px;
    font-weight: 800;
    padding: 3px 9px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--muted);
  }
  .quota-pill.full {
    background: var(--green-soft);
    color: var(--green);
    border-color: rgba(16, 185, 129, 0.35);
  }
  .picker-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 7px;
    max-height: 285px;
    overflow-y: auto;
    padding-right: 2px;
  }
  .pick-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 7px 9px;
    border-radius: 9px;
    border: 1px solid var(--border);
    background: var(--card-2);
  }
  .pick-item.picked {
    border-color: var(--primary);
    background: rgba(2, 132, 199, 0.08);
  }
  .pick-btn {
    border: 1px solid var(--border);
    background: var(--card);
    color: var(--text);
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 800;
    cursor: pointer;
    flex-shrink: 0;
  }
  .pick-btn:hover { border-color: var(--primary); color: var(--primary); }
  .pick-btn.rem { background: var(--red-soft); color: var(--red); border-color: rgba(220,38,38,0.28); }
  .pick-btn:disabled { opacity: 0.4; cursor: not-allowed; }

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

  /* Transfer Activity chart matching FPL Transfer Room */
  .chart-card { padding: 14px; display: flex; flex-direction: column; gap: 12px; }
  .chart-head { display: flex; flex-direction: column; gap: 8px; }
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
  .act-combo-inp { width: 100%; padding-right: 26px; }
  .act-combo-inp:focus { border-color: var(--primary); }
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
  .act-combo-opt:hover, .act-combo-opt.hi { background: var(--card-2); }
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
  .act-svg { width: 100%; height: auto; display: block; }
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

  @media (max-width: 900px) {
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .algo-body { grid-template-columns: 1fr; }
    .picker-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 640px) {
    .shell { gap: 8px; }
    .kpi-grid { gap: 7px; }
    .kpi-card { padding: 8px 10px; }
    .kpi-val { font-size: 17px; }
    .kpi-sub { font-size: 10.5px; }
    .toolbar { padding: 8px 9px; gap: 7px; }
    .ctrl-group { width: 100%; }
    .mob-grid-3 { display: grid !important; grid-template-columns: repeat(3, minmax(0, 1fr)) !important; gap: 4px !important; width: 100%; }
    .mob-grid-4 { display: grid !important; grid-template-columns: repeat(4, minmax(0, 1fr)) !important; gap: 4px !important; width: 100%; }
    .mob-grid-5 {
      display: grid !important;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 4px !important;
      width: 100%;
    }
    .mob-grid-3 .pill-btn, .mob-grid-4 .pill-btn, .mob-grid-5 .pill-btn {
      width: 100%;
      padding: 0 3px;
      height: 27px;
      font-size: 10.5px;
    }
    .mob-flex-row { width: 100%; }
    .mob-flex-row .sel, .mob-flex-row .inp-search {
      flex: 1 1 0;
      min-width: 0;
      width: 100%;
    }
    .chart-card { padding: 10px; gap: 10px; }
    .chart-head { gap: 7px; }
    .act-top-bar { flex-direction: column; align-items: stretch; gap: 6px; }
    .act-combo { flex: 1 1 auto; width: 100%; max-width: 100%; min-width: 0; }
    .act-combo-menu { min-width: 100%; }
    .chip-row { width: 100%; padding-top: 6px; }
    .act-ctrl-bar { width: 100%; flex-direction: column; align-items: stretch; gap: 6px; }
    .act-spacer { display: none; }
    .picker-grid { grid-template-columns: 1fr; }
    .hide-md { display: none !important; }
    .hide-sm { display: none !important; }
    table.tr-tbl td, table.tr-tbl th { padding: 6.5px 6px; font-size: 12px; }
    .p-cell { min-width: 128px; gap: 7px; }
  }
</style>
</head>
<body>
  <div class="shell" id="app"></div>
  <script>
    const DATA = __BUNDLE_JSON__;
    const TAB = DATA.tab || "prices";
    const PLAYERS = DATA.players || [];
    const PMAP = Object.fromEntries(PLAYERS.map(p => [String(p.id), p]));
    const TEAMS = DATA.teams || {};
    const PH = DATA.price_history || {};
    const TRANSITIONS = PH.transitions || [];
    const ACTIVE_TRS = TRANSITIONS.filter(tr => Number(tr.total || 0) > 0).sort((a, b) => b.to_md - a.to_md);
    const LATEST_HIST_MD = ACTIVE_TRS.length ? String(ACTIVE_TRS[0].to_md) : "ALL";
    const FC_META = PH.forecast_next_md || {};
    const FC_SUMMARY = FC_META.summary || {};
    const ALGO = PH.algorithm_summary || {};
    const actRoot = DATA.activity || {};
    const actHourly = actRoot.hourly || { ts: [], series: {} };
    const actFine15 = actRoot.fine15 || { ts: [], series: {} };

    const CUR_MD = Number(DATA.current_md || PH.current_md || 7);
    const NEXT_MD = Number(FC_META.to_md || (CUR_MD + 1));
    const WIN_MDS = FC_META.window_mds || [Math.max(1, CUR_MD - 2), Math.max(1, CUR_MD - 1)];
    const WIN_A = WIN_MDS[0] || Math.max(1, CUR_MD - 2);
    const WIN_B = WIN_MDS.length > 1 ? WIN_MDS[1] : WIN_A;

    const UI_KEY = "ucl_transfer_room_ui_v1";
    const SQUAD_KEY = "ucl_my_squad_v1";

    const ui = {
      isLight: true,
      themeSig: "",
      algoOpen: false,
      dir: "all",       // all | rises | near | falls | risk | squad
      pos: "ALL",
      team: "ALL",
      minSel: 0,
      benchTier: "t5k", // t1k | t2_5k | t5k | t10k | t50k
      search: "",
      sortCol: "sum2",
      sortAsc: false,
      showAll: false,
      expandedId: null,
      // My team builder
      builderOpen: false,
      guidHelpOpen: false,
      pickSearch: "",
      pickPos: "ALL",
      pickTeam: "ALL",
      // Price history
      histMd: LATEST_HIST_MD,
      histDir: "all",
      histPos: "ALL",
      histTeam: "ALL",
      histSearch: "",
      histSort: "delta",
      histAsc: false,
      // Transfer activity (matching FPL Transfer Room)
      actPlayers: [],
      actMode: (actFine15.ts || []).length >= 2 ? "fine15" : "hourly",
      actWindow: (actHourly.ts || []).length <= 30 ? 24 : 168,
      actWin15: 24,
      leadTab: "in24",
      actSearch: "",
      actTeam: "ALL",
      lastChartW: 0,
    };

    const BENCH_TIERS = [
      ["t1k", "Top 1K"],
      ["t2_5k", "Top 2.5K"],
      ["t5k", "Top 5K"],
      ["t10k", "Top 10K"],
      ["t50k", "Top 50K"],
    ];
    function benchTierMeta() {
      return BENCH_TIERS.find(([k]) => k === ui.benchTier) || ["t5k", "Top 5K"];
    }

    const CMP_COLORS = [
      "#0369a1", "#c2410c", "#15803d", "#dc2626", "#7c3aed",
      "#be185d", "#0f766e", "#a16207", "#8b5a2b", "#475569"
    ];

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

    try {
      const _st = getStore();
      const rawUi = _st ? _st.getItem(UI_KEY) : null;
      if (rawUi) {
        const s = JSON.parse(rawUi);
        if (s && typeof s === "object") {
          Object.keys(ui).forEach(k => {
            if (k === "actPlayers" && Array.isArray(s.actPlayers)) {
              ui.actPlayers = s.actPlayers.map(String).filter(id => Boolean(PMAP[id])).slice(0, 10);
              hasSavedActPlayers = ui.actPlayers.length > 0;
            } else if (k === "actMode") {
              if (Number(s.actModeVer || 0) >= 2 && (s.actMode === "hourly" || s.actMode === "cumulative" || (s.actMode === "fine15" && (actFine15.ts || []).length >= 2))) {
                ui.actMode = s.actMode;
              }
            } else if (k === "histMd") {
              if (Number(s.histMdVer || 0) >= 2 && s.histMd !== undefined && (s.histMd === "ALL" || ACTIVE_TRS.some(tr => String(tr.to_md) === String(s.histMd)))) {
                ui.histMd = String(s.histMd);
              }
            } else if (k in s && k !== "isLight" && k !== "themeSig" && k !== "lastChartW" && s[k] !== undefined) {
              ui[k] = s[k];
            }
          });
        }
      }
    } catch (_) {}

    function saveUi() {
      const _st = getStore();
      if (!_st) return;
      try {
        const copy = { ...ui, actModeVer: 2, histMdVer: 2 };
        delete copy.isLight;
        delete copy.themeSig;
        _st.setItem(UI_KEY, JSON.stringify(copy));
      } catch (_) {}
    }

    function loadSavedSquad() {
      try {
        const raw = localStorage.getItem(SQUAD_KEY);
        const arr = raw ? JSON.parse(raw) : [];
        if (Array.isArray(arr)) {
          return arr.map(String).filter(id => Boolean(PMAP[id])).slice(0, 15);
        }
      } catch (_) {}
      return [];
    }
    function saveSquad(ids) {
      try {
        localStorage.setItem(SQUAD_KEY, JSON.stringify(ids.map(String).filter(id => Boolean(PMAP[id])).slice(0, 15)));
      } catch (_) {}
    }
    let mySquadIds = loadSavedSquad();

    function hasLoadedGuidTeam() {
      const mt = DATA.my_team;
      return Boolean(mt && mt.ok && Array.isArray(mt.player_ids) && mt.player_ids.length > 0);
    }
    function activeSquadIds() {
      if (hasLoadedGuidTeam()) {
        return DATA.my_team.player_ids.map(String).filter(id => Boolean(PMAP[id]));
      }
      return mySquadIds;
    }
    function pickMetaMap() {
      const map = {};
      if (hasLoadedGuidTeam() && Array.isArray(DATA.my_team.picks)) {
        DATA.my_team.picks.forEach(pk => {
          if (pk && pk.id) map[String(pk.id)] = pk;
        });
      }
      return map;
    }

    // Auto-pick top transferred player for Transfer Activity default
    if (!hasSavedActPlayers && !ui.actPlayers.length && PLAYERS.length > 0) {
      const topDefault = [...PLAYERS].sort((a, b) => (b.in24 + b.out24) - (a.in24 + a.out24))[0];
      if (topDefault) ui.actPlayers = [String(topDefault.id)];
    }

    function esc(s) {
      return String(s ?? "").replace(/[&<>"']/g, m => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[m]));
    }
    function fmtNum(n) { return Math.round(Number(n || 0)).toLocaleString("en-US"); }
    function fmtSignedInt(n) {
      const v = Math.round(Number(n || 0));
      return (v > 0 ? "+" : "") + fmtNum(v);
    }
    function fmtDeltaEuro(d) {
      const v = Number(d || 0);
      if (Math.abs(v) < 0.01) return "€0.0m";
      return (v > 0 ? "+€" : "-€") + Math.abs(v).toFixed(1) + "m";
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
      const h = Math.ceil(app.scrollHeight) + 20;
      try { if (window.frameElement) window.frameElement.style.height = h + "px"; } catch (_) {}
      try { window.parent.postMessage({ isStreamlitMessage: true, type: "streamlit:setFrameHeight", height: h }, "*"); } catch (_) {}
    }

    function crestHTML(code, tid, size = 22) {
      const t = TEAMS[code] || {};
      const useTid = tid || t.tId || "";
      const col = t.color || "#0284c7";
      const fb = `<span class="club-fallback" style="width:${size}px;height:${size}px;background:${col};">${esc(String(code || "?").slice(0, 3))}</span>`;
      if (!useTid) return `<span class="crest-ico" style="width:${size}px;height:${size}px;">${fb}</span>`;
      const url = `https://img.uefa.com/imgml/TP/teams/logos/70x70/${encodeURIComponent(useTid)}.png`;
      return `<span class="crest-ico" style="width:${size}px;height:${size}px;"><img class="crest-img" src="${url}" alt="${esc(code)}" onerror="this.style.display='none';this.nextElementSibling.style.display='inline-flex';" /><span class="club-fallback" style="display:none;width:${size}px;height:${size}px;background:${col};">${esc(String(code || "?").slice(0, 3))}</span></span>`;
    }

    function deadlineCountdownText() {
      const iso = DATA.deadline_iso;
      if (!iso) return "TBD";
      const target = Date.parse(iso);
      if (Number.isNaN(target)) return "TBD";
      const diffSec = Math.max(0, Math.floor((target - Date.now()) / 1000));
      if (diffSec === 0) return "Locked";
      const d = Math.floor(diffSec / 86400);
      const h = Math.floor((diffSec % 86400) / 3600);
      const m = Math.floor((diffSec % 3600) / 60);
      const s = diffSec % 60;
      if (d > 0) return `${d}d ${String(h).padStart(2, "0")}h ${String(m).padStart(2, "0")}m`;
      return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    }

    function fcPillHTML(p) {
      const st = p.fc_status || "Stable";
      if (st === "Likely +0.2") return `<span class="fc-pill fc-pos2 tabular">+€0.2m <span style="opacity:.82;font-weight:600">· High</span></span>`;
      if (st === "Rise (+0.1/+0.2)") return `<span class="fc-pill fc-pos1 tabular">+€0.1/+0.2m</span>`;
      if (st === "Likely Rise") return `<span class="fc-pill fc-pos1 tabular">+€0.1m <span style="opacity:.82;font-weight:600">· High</span></span>`;
      if (st === "Near Rise") return `<span class="fc-pill fc-near tabular">Near +0.1</span>`;
      if (st === "Likely Fall") return `<span class="fc-pill fc-neg1 tabular">-€0.1m <span style="opacity:.82;font-weight:600">· 100%</span></span>`;
      if (st === "Fall Risk") return `<span class="fc-pill fc-near tabular">Fall Risk</span>`;
      return `<span class="fc-pill tabular">Stable</span>`;
    }

    function statusBadgesHTML(p, ownedSet, pickMap = null) {
      const parts = [];
      const pid = String(p.id);
      if (ownedSet && ownedSet.has(pid)) {
        const pk = pickMap ? pickMap[pid] : null;
        if (pk) {
          if (pk.is_captain) parts.push(`<span class="badge b-cap" title="Captain">C</span>`);
          parts.push(pk.is_bench ? `<span class="badge b-bench" title="Bench">B</span>` : `<span class="badge b-xi" title="Starting XI">XI</span>`);
        } else {
          parts.push(`<span class="badge b-xi">MY</span>`);
        }
      }
      const fl = String(p.status_flag || "").toUpperCase();
      if (p.injury || fl === "I" || fl === "S" || fl === "U") {
        const tip = p.injury ? `${p.injury}${p.expected_ret ? " (" + p.expected_ret + ")" : ""}` : (p.training || "Flagged");
        parts.push(`<span class="badge b-inj" title="${esc(tip)}">!</span>`);
      } else if (fl === "D" || (p.training && p.training.toLowerCase().includes("doubt"))) {
        parts.push(`<span class="badge b-warn" title="${esc(p.training || "Doubtful")}">?</span>`);
      }
      return parts.join(" ");
    }

    function renderKpiBar() {
      const mt = hasLoadedGuidTeam() ? DATA.my_team : null;
      const actIds = activeSquadIds();
      const risesCount = Number(FC_SUMMARY.likely_rise_02 || 0) + Number(FC_SUMMARY.likely_rise_01 || 0);
      const nearCount = Number(FC_SUMMARY.near_rise || 0);
      const fallsCount = Number(FC_SUMMARY.likely_fall || 0);

      const topIn = [...PLAYERS].sort((a, b) => b.tnet - a.tnet)[0];
      const topOut = [...PLAYERS].sort((a, b) => a.tnet - b.tnet)[0];

      const sqPlayers = actIds.map(id => PMAP[String(id)]).filter(Boolean);
      const calcVal = sqPlayers.reduce((s, p) => s + Number(p.price || 0), 0);
      const sqVal = (mt && Number(mt.team_value) > 0) ? Number(mt.team_value) : calcVal;
      const sqRise = sqPlayers.filter(p => p.pred_delta > 0 && p.fc_status !== "Near Rise").length;
      const sqFall = sqPlayers.filter(p => p.pred_delta < 0).length;
      const sqLabel = mt && mt.team_name ? `${mt.team_name} · ` : "";

      return `
        <div class="kpi-grid">
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>MD${CUR_MD} DEADLINE</span></div>
            <div class="kpi-val c-primary tabular" id="countdown-val">${deadlineCountdownText()}</div>
            <div class="kpi-sub">${esc(DATA.deadline_display || "UEFA Champions League")}</div>
          </div>
          <div class="card kpi-card ${TAB === "prices" ? "clickable" : ""}" id="kpi-forecast">
            <div class="kpi-lbl"><span>MD${CUR_MD}→MD${NEXT_MD} PRICE FORECAST</span><span>±</span></div>
            <div class="kpi-val tabular">
              <span class="c-green">▲ ${risesCount}</span>
              <span style="opacity:.4;margin:0 5px;">·</span>
              <span class="c-red">▼ ${fallsCount}</span>
            </div>
            <div class="kpi-sub">Window: MD${WIN_A} + MD${WIN_B} · ${nearCount} borderline rises</div>
          </div>
          <div class="card kpi-card ${TAB === "activity" ? "clickable" : ""}" id="kpi-transfers">
            <div class="kpi-lbl"><span>TOP NET TRANSFERS (MD${CUR_MD})</span></div>
            <div class="kpi-val tabular" style="font-size:15.5px;line-height:1.25;">
              ${topIn ? `<span class="c-green">${esc(topIn.name)} ${fmtSignedInt(topIn.tnet)}</span>` : "—"}
            </div>
            <div class="kpi-sub">
              ${topOut ? `Out: <span class="c-red" style="font-weight:700;">${esc(topOut.name)} ${fmtSignedInt(topOut.tnet)}</span>` : `${PLAYERS.length} tracked players`}
            </div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>MY UCL SQUAD</span>${mt ? `<span style="font-size:9.5px;color:var(--green);">MD${mt.md} LIVE</span>` : ""}</div>
            <div class="kpi-val tabular">${sqPlayers.length}/15 <span style="font-size:14px;font-weight:700;color:var(--muted);">· €${sqVal.toFixed(1)}m</span></div>
            <div class="kpi-sub">
              ${sqPlayers.length ? `${esc(sqLabel)}<span class="c-green">▲ ${sqRise} rise</span> · <span class="c-red">▼ ${sqFall} fall</span>` : `Build or load squad in My Team tab`}
            </div>
          </div>
        </div>
      `;
    }

    function thSort(col, label, cls = "", sortKey = "sortCol", ascKey = "sortAsc", tip = "") {
      const arrow = ui[sortKey] === col ? (ui[ascKey] ? " ▲" : " ▼") : "";
      const titleAttr = tip ? ` title="${esc(tip)}"` : "";
      return `<th class="sortable ${cls}" data-sort="${col}" data-sort-target="${sortKey}" data-asc-target="${ascKey}"${titleAttr}>${label}${arrow}</th>`;
    }

    function renderForecastRows(list, ownedSet, limit = 0, pickMap = null) {
      const show = limit > 0 ? list.slice(0, limit) : list;
      const pMap = pickMap || pickMetaMap();
      let html = "";
      show.forEach(p => {
        const isOwned = ownedSet.has(String(p.id));
        const sDeltaStr = Math.abs(p.season_delta) >= 0.05
          ? `<span class="${p.season_delta > 0 ? "c-green" : "c-red"}" style="font-weight:700;">(${p.season_delta > 0 ? "+" : ""}${p.season_delta.toFixed(1)})</span>`
          : "";
        const netCls = p.tnet > 0 ? "c-green" : (p.tnet < 0 ? "c-red" : "c-muted");
        const n24Cls = p.net24 > 0 ? "c-green" : (p.net24 < 0 ? "c-red" : "c-muted");
        const mdHist = (p.pts_hist || []).map((pts, i) => `MD${i + 1}: <b>${pts}</b>`).join(" · ");

        html += `
          <tr class="p-row ${isOwned ? "owned-row" : ""}" data-pid="${esc(p.id)}">
            <td>
              <div class="p-cell">
                ${crestHTML(p.team, p.tId, 22)}
                <div class="p-meta">
                  <div class="p-name">${esc(p.name)} ${statusBadgesHTML(p, ownedSet, pMap)}</div>
                  <div class="p-sub">${esc(p.team)} · ${esc(p.pos)} · ${p.mins}' played</div>
                </div>
              </div>
            </td>
            <td class="ctr tabular"><b>€${p.price.toFixed(1)}m</b> ${sDeltaStr}</td>
            <td class="ctr tabular hide-sm">${p.p_a}</td>
            <td class="ctr tabular hide-sm">${p.p_b}</td>
            <td class="ctr tabular" style="font-weight:800;">${p.sum2}</td>
            <td class="ctr">${fcPillHTML(p)}</td>
            <td class="num tabular hide-md ${p.in24 > 0 ? "c-green" : "c-muted"}">${p.in24 > 0 ? "+" : ""}${fmtNum(p.in24)}</td>
            <td class="num tabular hide-md ${p.out24 > 0 ? "c-red" : "c-muted"}">${p.out24 > 0 ? "-" : ""}${fmtNum(p.out24)}</td>
            <td class="num tabular hide-md ${n24Cls}" style="font-weight:700;">${fmtSignedInt(p.net24)}</td>
            <td class="num tabular hide-md">${p.sel.toFixed(1)}%</td>
            <td class="num tabular hide-md">${Number(p[benchTierMeta()[0]] || 0).toFixed(1)}%</td>
          </tr>
        `;
        if (ui.expandedId === String(p.id)) {
          html += `
            <tr class="det-row">
              <td colspan="11">
                <div class="det-grid">
                  <div class="det-item"><span class="det-k">Full Name</span><span class="det-v">${esc(p.full)} (${esc(p.team_name || p.team)})</span></div>
                  <div class="det-item"><span class="det-k">Season Price Path</span><span class="det-v tabular">Start €${p.start_price.toFixed(1)}m → Now €${p.price.toFixed(1)}m (${fmtDeltaEuro(p.season_delta)})</span></div>
                  <div class="det-item"><span class="det-k">Matchday Points History</span><span class="det-v tabular">${mdHist || "—"}</span></div>
                  <div class="det-item"><span class="det-k">Stats (G / A / PPM)</span><span class="det-v tabular">${p.g}G / ${p.a}A · ${p.ppm.toFixed(1)} pts/MD</span></div>
                  <div class="det-item"><span class="det-k">MD${CUR_MD} Transfers (In / Out)</span><span class="det-v tabular">+${fmtNum(p.tin)} / -${fmtNum(p.tout)}</span></div>
                  <div class="det-item"><span class="det-k">Ownership (All / 50K / 10K / 5K / 2.5K / 1K / C%)</span><span class="det-v tabular">${p.sel.toFixed(1)}% / ${p.t50k.toFixed(1)}% / ${p.t10k.toFixed(1)}% / ${p.t5k.toFixed(1)}% / ${p.t2_5k.toFixed(1)}% / ${p.t1k.toFixed(1)}% / ${p.cap.toFixed(2)}%</span></div>
                  ${p.injury ? `<div class="det-item"><span class="det-k">Injury / Status</span><span class="det-v c-red">${esc(p.injury)}${p.expected_ret ? " · " + esc(p.expected_ret) : ""}</span></div>` : ""}
                </div>
              </td>
            </tr>
          `;
        }
      });
      return html;
    }

    function renderPriceForecastTab() {
      const actIds = activeSquadIds();
      const ownedSet = new Set(actIds.map(String));
      const teamOpts = Object.keys(TEAMS).sort().map(c =>
        `<option value="${esc(c)}" ${ui.team === c ? "selected" : ""}>${esc(c)}</option>`
      ).join("");

      const filtered = PLAYERS.filter(p => {
        if (ui.dir === "rises" && !(p.fc_status === "Likely +0.2" || p.fc_status === "Likely Rise" || p.fc_status === "Rise (+0.1/+0.2)")) return false;
        if (ui.dir === "near" && p.fc_status !== "Near Rise") return false;
        if (ui.dir === "falls" && p.fc_status !== "Likely Fall") return false;
        if (ui.dir === "risk" && p.fc_status !== "Fall Risk") return false;
        if (ui.dir === "squad" && !ownedSet.has(String(p.id))) return false;
        if (ui.pos !== "ALL" && p.pos !== ui.pos) return false;
        if (ui.team !== "ALL" && p.team !== ui.team) return false;
        if (ui.minSel > 0 && p.sel < ui.minSel) return false;
        if (ui.search) {
          const q = ui.search.toLowerCase();
          if (!p.name.toLowerCase().includes(q) && !p.full.toLowerCase().includes(q) && !p.team.toLowerCase().includes(q)) return false;
        }
        return true;
      });

      const list = [...filtered].sort((a, b) => {
        if (ui.sortCol === "name") {
          return ui.sortAsc ? a.name.localeCompare(b.name) : b.name.localeCompare(a.name);
        }
        const av = a[ui.sortCol], bv = b[ui.sortCol];
        const na = (av === null || av === undefined || av === "") ? NaN : Number(av);
        const nb = (bv === null || bv === undefined || bv === "") ? NaN : Number(bv);
        if (!Number.isFinite(na) && !Number.isFinite(nb)) return 0;
        if (!Number.isFinite(na)) return 1;
        if (!Number.isFinite(nb)) return -1;
        return ui.sortAsc ? na - nb : nb - na;
      });

      const limit = (ui.showAll || ui.search || ui.team !== "ALL" || ui.dir !== "all") ? 0 : 85;
      const rowsHtml = renderForecastRows(list, ownedSet, limit);

      return `
        ${renderKpiBar()}

        <div class="card toolbar">
          <div class="ctrl-group">
            <button type="button" class="pill-btn ${ui.dir === "all" ? "active" : ""}" data-dir="all">All</button>
            <button type="button" class="pill-btn green ${ui.dir === "rises" ? "active" : ""}" data-dir="rises">Likely Rises ▲</button>
            <button type="button" class="pill-btn amber ${ui.dir === "near" ? "active" : ""}" data-dir="near">Near Rise</button>
            <button type="button" class="pill-btn red ${ui.dir === "falls" ? "active" : ""}" data-dir="falls">Likely Falls ▼</button>
            <button type="button" class="pill-btn ${ui.dir === "risk" ? "active" : ""}" data-dir="risk">Fall Risk</button>
            <button type="button" class="pill-btn ${ui.dir === "squad" ? "active" : ""}" data-dir="squad">My Squad (${actIds.length})</button>
          </div>
          <div class="ctrl-group">
            <div class="ctrl-group mob-grid-5">
              ${["ALL", "GK", "DEF", "MID", "FWD"].map(pos => `<button type="button" class="pill-btn ${ui.pos === pos ? "active" : ""}" data-pos="${pos}">${pos === "ALL" ? "All Pos" : pos}</button>`).join("")}
            </div>
            <div class="mob-flex-row">
              <select class="sel" id="team-sel">
                <option value="ALL">All Clubs</option>
                ${teamOpts}
              </select>
              <select class="sel" id="own-sel" title="Min Ownership %">
                <option value="0" ${ui.minSel === 0 ? "selected" : ""}>All Own%</option>
                <option value="1" ${ui.minSel === 1 ? "selected" : ""}>≥ 1% Own</option>
                <option value="5" ${ui.minSel === 5 ? "selected" : ""}>≥ 5% Own</option>
                <option value="10" ${ui.minSel === 10 ? "selected" : ""}>≥ 10% Own</option>
              </select>
              <select class="sel" id="bench-sel" title="Rank Benchmark Sample">
                ${BENCH_TIERS.map(([k, lbl]) => `<option value="${k}" ${ui.benchTier === k ? "selected" : ""}>${lbl}</option>`).join("")}
              </select>
              <input type="text" class="inp inp-search" id="pc-search" placeholder="Search player or club..." value="${esc(ui.search)}" />
            </div>
          </div>
        </div>

        <div class="card tbl-card">
          <div class="tbl-wrap">
            <table class="tr-tbl">
              <thead>
                <tr>
                  ${thSort("name", "Player")}
                  ${thSort("price", "Price", "ctr", "sortCol", "sortAsc", "Current UCL Fantasy price (€m)")}
                  ${thSort("p_a", "MD" + WIN_A, "ctr hide-sm", "sortCol", "sortAsc", "Fantasy points in Matchday " + WIN_A)}
                  ${thSort("p_b", "MD" + WIN_B, "ctr hide-sm", "sortCol", "sortAsc", "Fantasy points in Matchday " + WIN_B)}
                  ${thSort("sum2", "2-MD Sum", "ctr", "sortCol", "sortAsc", "Combined points across the 2-MD pricing window")}
                  ${thSort("pred_delta", "MD" + NEXT_MD + " Forecast", "ctr", "sortCol", "sortAsc", "Projected price change for Matchday " + NEXT_MD)}
                  ${thSort("in24", "In 24h", "num hide-md", "sortCol", "sortAsc", "Transfers in over the last 24 hours")}
                  ${thSort("out24", "Out 24h", "num hide-md", "sortCol", "sortAsc", "Transfers out over the last 24 hours")}
                  ${thSort("net24", "Net 24h", "num hide-md", "sortCol", "sortAsc", "Net transfers (In − Out) over last 24 hours")}
                  ${thSort("sel", "Sel %", "num hide-md", "sortCol", "sortAsc", "Overall UCL Fantasy ownership (%)")}
                  ${thSort(benchTierMeta()[0], benchTierMeta()[1], "num hide-md", "sortCol", "sortAsc", "Benchmark rank-tier ownership (%)")}
                </tr>
              </thead>
              <tbody>
                ${rowsHtml || `<tr><td colspan="11" class="empty-box">No players match your filters.</td></tr>`}
              </tbody>
            </table>
          </div>
          ${(limit > 0 && list.length > limit) ? `
            <div class="show-more-bar">
              <button type="button" class="pill-btn" id="btn-show-all">Show all ${list.length} players</button>
            </div>
          ` : (ui.showAll && list.length > 85 ? `
            <div class="show-more-bar">
              <button type="button" class="pill-btn" id="btn-show-less">Show top 85</button>
            </div>
          ` : "")}
        </div>

        <div class="card algo-card">
          <div class="algo-hdr" id="toggle-algo">
            <div class="algo-title">
              <span class="algo-tag">${ALGO.exact_acc || 97.7}% Backtest Match</span>
              <span>UCL Fantasy Price Algorithm: 2-MD Lagged Points (MD${WIN_A} + MD${WIN_B}), NOT Transfer Volume</span>
            </div>
            <span style="font-size:11.5px;font-weight:700;color:var(--primary);">${ui.algoOpen ? "Hide ▲" : "Details ▼"}</span>
          </div>
          ${ui.algoOpen ? `
            <div class="algo-body">
              <div class="algo-box">
                <b>1. Lagged 2-Matchday Window</b>
                Prices for MD[n+1] are set using points from MD[n-2] + MD[n-1] (so MD${NEXT_MD} changes depend on MD${WIN_A} + MD${WIN_B}, already final!). Transfer In/Out correlation is only an indirect effect of managers buying recent scorers.
              </div>
              <div class="algo-box">
                <b>2. Price Rises (+€0.1m / +€0.2m)</b>
                Low-tier (GK ≤€4.9m, DEF &lt;€5.0m, MID &lt;€7.0m, FW &lt;€7.5m): +€0.1m around 11–13 pts, +€0.2m at ≥16–17 pts (capped once per consecutive transition). Premium tier: +€0.1m at ≥16–20 pts.
              </div>
              <div class="algo-box">
                <b>3. Price Falls (-€0.1m, 100% Precision)</b>
                Any player above €3.8m who scores ≤2 pts across the 2-MD window and made ≥1 appearance drops by -€0.1m. Unused 0+0 players do not drop; €3.8m is the hard price floor.
              </div>
            </div>
          ` : ""}
        </div>
      `;
    }

    function renderMyTeamTab() {
      const mt = DATA.my_team;
      const err = DATA.my_team_error;
      const hasGuid = hasLoadedGuidTeam();
      const pMap = pickMetaMap();
      const actIds = activeSquadIds();
      const ownedSet = new Set(actIds.map(String));

      let apiStatusBanner = "";
      if (err) {
        apiStatusBanner = `<div class="banner banner-warn">UEFA GUID lookup note: ${esc(err)}</div>`;
      } else if (hasGuid) {
        const fetchedIds = (mt.player_ids || []).map(String).filter(id => Boolean(PMAP[id]));
        apiStatusBanner = `
          <div class="card mgr-card">
            <div class="mgr-main">
              <div class="mgr-name">
                <span>${esc(mt.team_name || "My UEFA Squad")}</span>
                <span class="badge b-xi">MD${mt.md} Live</span>
              </div>
              <div class="mgr-sub">${mt.username ? `@${esc(mt.username)} · ` : ""}GUID: <code>${esc(mt.guid)}</code> <button type="button" class="copy-mini-btn" id="btn-copy-guid" data-copy="${esc(mt.guid)}">Copy GUID</button></div>
            </div>
            <div class="mgr-stats">
              <div class="mgr-stat"><span class="mgr-stat-k">Overall Rank</span><span class="mgr-stat-v tabular">${fmtNum(mt.ov_rank)}</span></div>
              <div class="mgr-stat"><span class="mgr-stat-k">Total Pts</span><span class="mgr-stat-v tabular">${fmtNum(mt.ov_points)}</span></div>
              <div class="mgr-stat"><span class="mgr-stat-k">MD${mt.md} Pts</span><span class="mgr-stat-v tabular">${fmtNum(mt.gd_points)}</span></div>
              <div class="mgr-stat"><span class="mgr-stat-k">Team Value</span><span class="mgr-stat-v tabular">€${Number(mt.team_value || 0).toFixed(1)}m</span></div>
              <div class="mgr-stat"><span class="mgr-stat-k">ITB</span><span class="mgr-stat-v tabular c-green">€${Number(mt.team_balance || 0).toFixed(1)}m</span></div>
              <button type="button" class="pill-btn" id="btn-import-guid" title="Also save copy into browser local builder">Save Locally (${fetchedIds.length})</button>
            </div>
          </div>
        `;
      }

      const sqPlayers = actIds.map(id => PMAP[String(id)]).filter(Boolean);
      const sqSorted = [...sqPlayers].sort((a, b) => {
        const pa = pMap[String(a.id)];
        const pb = pMap[String(b.id)];
        if (pa && pb) {
          if (Boolean(pa.is_bench) !== Boolean(pb.is_bench)) return pa.is_bench ? 1 : -1;
          if ((pa.order || 99) !== (pb.order || 99)) return (pa.order || 99) - (pb.order || 99);
        }
        const ord = { GK: 1, DEF: 2, MID: 3, FWD: 4 };
        return (ord[a.pos] || 9) - (ord[b.pos] || 9) || b.price - a.price;
      });
      const sqRowsHtml = renderForecastRows(sqSorted, ownedSet, 0, pMap);

      const builderPlayers = mySquadIds.map(id => PMAP[String(id)]).filter(Boolean);
      const builderSet = new Set(mySquadIds.map(String));
      const qCounts = { GK: 0, DEF: 0, MID: 0, FWD: 0 };
      const qMax = { GK: 2, DEF: 5, MID: 5, FWD: 3 };
      builderPlayers.forEach(p => { if (p.pos in qCounts) qCounts[p.pos]++; });

      const teamOpts = Object.keys(TEAMS).sort().map(c =>
        `<option value="${esc(c)}" ${ui.pickTeam === c ? "selected" : ""}>${esc(c)}</option>`
      ).join("");

      const pickerAll = PLAYERS.filter(p => {
        if (ui.pickPos !== "ALL" && p.pos !== ui.pickPos) return false;
        if (ui.pickTeam !== "ALL" && p.team !== ui.pickTeam) return false;
        if (ui.pickSearch) {
          const q = ui.pickSearch.toLowerCase();
          if (!p.name.toLowerCase().includes(q) && !p.full.toLowerCase().includes(q) && !p.team.toLowerCase().includes(q)) return false;
        }
        return true;
      }).sort((a, b) => (b.sel - a.sel) || (b.sum2 - a.sum2));
      const pool = pickerAll.slice(0, 60);
      const totalPickerCount = pickerAll.length;

      const showBuilder = !hasGuid || ui.builderOpen;

      const squadTableCard = `
        <div class="card tbl-card">
          ${sqRowsHtml ? `
            <div class="tbl-wrap">
              <table class="tr-tbl">
                <thead>
                  <tr>
                    <th>My Squad Player</th>
                    <th class="ctr">Price</th>
                    <th class="ctr hide-sm">MD${WIN_A}</th>
                    <th class="ctr hide-sm">MD${WIN_B}</th>
                    <th class="ctr">2-MD Sum</th>
                    <th class="ctr">MD${NEXT_MD} Forecast</th>
                    <th class="num hide-md">In 24h</th>
                    <th class="num hide-md">Out 24h</th>
                    <th class="num hide-md">Net 24h</th>
                    <th class="num hide-md">Sel %</th>
                    <th class="num hide-md">${benchTierMeta()[1]}</th>
                  </tr>
                </thead>
                <tbody>${sqRowsHtml}</tbody>
              </table>
            </div>
          ` : `
            <div class="empty-box">No players in your UCL squad yet — paste your UEFA GUID above or click <b>+ Add</b> below.</div>
          `}
        </div>
      `;

      const builderCard = `
        <div class="card builder-card">
          <div class="builder-top" ${hasGuid ? `id="toggle-builder" style="cursor:pointer;"` : ""}>
            <div>
              <div style="font-size:13.5px;font-weight:800;">
                ${hasGuid ? "Manual 15-Man Squad Builder (Fallback / Sandbox)" : "Instant 15-Man UCL Squad Builder"}
                <span style="font-size:11px;font-weight:600;color:var(--muted);">· Saved in browser</span>
              </div>
              <div style="font-size:11.4px;color:var(--muted);">
                ${hasGuid ? (ui.builderOpen ? "Hide manual squad picker ▲" : "Click to edit local fallback squad ▼") : "Pick your 15 UCL players below (or paste your UEFA GUID above). Selected players are highlighted across every tab."}
              </div>
            </div>
            <div class="quota-row">
              ${["GK", "DEF", "MID", "FWD"].map(pos => `
                <span class="quota-pill ${qCounts[pos] === qMax[pos] ? "full" : ""}">${pos} ${qCounts[pos]}/${qMax[pos]}</span>
              `).join("")}
              ${showBuilder ? `<button type="button" class="pill-btn red" id="btn-clear-squad">Clear Squad</button>` : ""}
            </div>
          </div>

          ${showBuilder ? `
            <div class="ctrl-group">
              <div class="ctrl-group mob-grid-5">
                ${["ALL", "GK", "DEF", "MID", "FWD"].map(pos => `<button type="button" class="pill-btn ${ui.pickPos === pos ? "active" : ""}" data-ppos="${pos}">${pos === "ALL" ? "All" : pos}</button>`).join("")}
              </div>
              <div class="mob-flex-row">
                <select class="sel" id="pick-team-sel">
                  <option value="ALL">All Clubs</option>
                  ${teamOpts}
                </select>
                <input type="text" class="inp inp-search" id="pick-search" placeholder="Add player to squad..." value="${esc(ui.pickSearch)}" />
              </div>
            </div>

            <div class="picker-grid">
              ${pool.map(p => {
                const inSq = builderSet.has(String(p.id));
                const fullSquad = mySquadIds.length >= 15;
                const fullPos = (qCounts[p.pos] || 0) >= (qMax[p.pos] || 5);
                const disabled = !inSq && (fullSquad || fullPos);
                return `
                  <div class="pick-item ${inSq ? "picked" : ""}">
                    <div style="display:flex;align-items:center;gap:7px;min-width:0;">
                      ${crestHTML(p.team, p.tId, 18)}
                      <div style="min-width:0;">
                        <div style="font-weight:700;font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(p.name)}</div>
                        <div style="font-size:10.6px;color:var(--muted);font-weight:600;">${esc(p.team)} · ${esc(p.pos)} · €${p.price.toFixed(1)}m · ${p.sum2}pts</div>
                      </div>
                    </div>
                    <button type="button" class="pick-btn ${inSq ? "rem" : ""}" data-toggle-sq="${esc(p.id)}" ${disabled ? "disabled" : ""}>${inSq ? "Remove" : "+ Add"}</button>
                  </div>
                `;
              }).join("")}
            </div>
            ${totalPickerCount > 60 ? `<div class="show-more-bar" style="color:var(--muted);font-size:11.5px;">Showing top 60 of ${totalPickerCount} matching players — refine search or club filter.</div>` : ""}
          ` : ""}
        </div>
      `;

      const showGuidHelp = ui.guidHelpOpen;
      const guidHelpCard = `
        <div class="card guid-help">
          <div class="guid-help-hdr" id="toggle-guid-help">
            <div style="font-size:12.2px;font-weight:700;display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <span>How to find your UEFA Fantasy team (Search or GUID)</span>
              <span class="badge b-xi">Team Search · Mobile Friendly</span>
            </div>
            <span style="font-size:11.4px;font-weight:700;color:var(--primary);">${showGuidHelp ? "Hide ▲" : "Show ▼"}</span>
          </div>
          ${showGuidHelp ? `
            <div class="guid-help-steps">
              <div style="display:flex;flex-direction:column;gap:4px;min-width:260px;flex:1;">
                <div>1. <b>Easiest (Desktop &amp; Mobile):</b> Type your <b>Team Name</b> or <b>Account Name</b> into the search box above and click <b>Search / Load</b> — pick your squad from the indexed UEFA managers list.</div>
                <div>2. <b>Or paste GUID / Link:</b> On desktop UEFA Fantasy → <b>Leagues / World Leaderboard</b>, click your team name and copy the URL (<code>.../uclfantasy/team/&lt;GUID&gt;/...</code>).</div>
                <div>3. Paste either the full link, the 36-char GUID, or your team name above — your squad syncs automatically.</div>
              </div>
              <a class="ext-link-btn" href="https://gaming.uefa.com/en/uclfantasy/leagues" target="_blank" rel="noopener noreferrer">Open UEFA Leagues ↗</a>
            </div>
          ` : ""}
        </div>
      `;

      return `
        ${renderKpiBar()}
        ${apiStatusBanner}
        ${hasGuid ? `${squadTableCard}${guidHelpCard}${builderCard}` : `${guidHelpCard}${builderCard}${squadTableCard}`}
      `;
    }

    function renderPriceHistoryTab() {
      const ownedSet = new Set(activeSquadIds().map(String));
      const pMap = pickMetaMap();
      const allEvents = [];
      TRANSITIONS.forEach(tr => {
        (tr.events || []).forEach(ev => {
          allEvents.push({
            ...ev,
            from_md: tr.from_md,
            to_md: tr.to_md,
            tr_label: `MD${tr.from_md}→MD${tr.to_md}`,
          });
        });
      });

      const activeTrs = TRANSITIONS.filter(tr => tr.total > 0).sort((a, b) => b.to_md - a.to_md);
      const teamOpts = Object.keys(TEAMS).sort().map(c =>
        `<option value="${esc(c)}" ${ui.histTeam === c ? "selected" : ""}>${esc(c)}</option>`
      ).join("");

      const filtered = allEvents.filter(e => {
        if (ui.histMd !== "ALL" && String(e.to_md) !== String(ui.histMd)) return false;
        if (ui.histDir === "rises" && e.delta <= 0) return false;
        if (ui.histDir === "falls" && e.delta >= 0) return false;
        if (ui.histDir === "r02" && e.delta < 0.15) return false;
        if (ui.histPos !== "ALL" && e.pos !== ui.histPos) return false;
        if (ui.histTeam !== "ALL" && e.team !== ui.histTeam) return false;
        if (ui.histSearch) {
          const q = ui.histSearch.toLowerCase();
          if (!String(e.name || "").toLowerCase().includes(q) && !String(e.team || "").toLowerCase().includes(q)) return false;
        }
        return true;
      }).sort((a, b) => {
        const byChangeAndPrice = () =>
          (Math.abs(Number(b.delta || 0)) - Math.abs(Number(a.delta || 0))) ||
          (Number(b.delta || 0) - Number(a.delta || 0)) ||
          (Number(b.new_price || 0) - Number(a.new_price || 0)) ||
          (b.to_md - a.to_md) ||
          (Number(b.sum2 || 0) - Number(a.sum2 || 0)) ||
          String(a.name || "").localeCompare(String(b.name || ""));
        if (ui.histSort === "name") return ui.histAsc ? a.name.localeCompare(b.name) : b.name.localeCompare(a.name);
        if (ui.histSort === "delta") {
          if (!ui.histAsc) return byChangeAndPrice();
          const da = Number(a.delta || 0), db = Number(b.delta || 0);
          if (da !== db) return da - db;
          return (Number(b.new_price || 0) - Number(a.new_price || 0)) || (b.to_md - a.to_md) || (Number(b.sum2 || 0) - Number(a.sum2 || 0));
        }
        const av = a[ui.histSort], bv = b[ui.histSort];
        const na = (av === null || av === undefined || av === "") ? NaN : Number(av);
        const nb = (bv === null || bv === undefined || bv === "") ? NaN : Number(bv);
        if (!Number.isFinite(na) && !Number.isFinite(nb)) return byChangeAndPrice();
        if (!Number.isFinite(na)) return 1;
        if (!Number.isFinite(nb)) return -1;
        if (na !== nb) return ui.histAsc ? na - nb : nb - na;
        return byChangeAndPrice();
      });

      const totalR02 = activeTrs.reduce((s, t) => s + Number(t.rises_02 || 0), 0);
      const totalR01 = activeTrs.reduce((s, t) => s + Number(t.rises_01 || 0), 0);
      const totalF01 = activeTrs.reduce((s, t) => s + Number(t.falls_01 || 0), 0);

      return `
        ${renderKpiBar()}

        <div class="card toolbar">
          <div class="ctrl-group">
            <button type="button" class="pill-btn ${ui.histMd === "ALL" ? "active" : ""}" data-hmd="ALL">All MDs (${allEvents.length})</button>
            ${activeTrs.map(tr => `
              <button type="button" class="pill-btn ${String(ui.histMd) === String(tr.to_md) ? "active" : ""}" data-hmd="${tr.to_md}">
                MD${tr.from_md}→${tr.to_md} (${tr.total})
              </button>
            `).join("")}
          </div>
          <div class="ctrl-group">
            <button type="button" class="pill-btn ${ui.histDir === "all" ? "active" : ""}" data-hdir="all">All</button>
            <button type="button" class="pill-btn green ${ui.histDir === "rises" ? "active" : ""}" data-hdir="rises">Rises (${totalR01 + totalR02})</button>
            <button type="button" class="pill-btn green ${ui.histDir === "r02" ? "active" : ""}" data-hdir="r02">+€0.2m (${totalR02})</button>
            <button type="button" class="pill-btn red ${ui.histDir === "falls" ? "active" : ""}" data-hdir="falls">Falls (${totalF01})</button>
          </div>
          <div class="mob-flex-row">
            <select class="sel" id="hist-pos-sel">
              <option value="ALL">All Pos</option>
              ${["GK", "DEF", "MID", "FWD"].map(pos => `<option value="${pos}" ${ui.histPos === pos ? "selected" : ""}>${pos}</option>`).join("")}
            </select>
            <select class="sel" id="hist-team-sel">
              <option value="ALL">All Clubs</option>
              ${teamOpts}
            </select>
            <input type="text" class="inp inp-search" id="hist-search" placeholder="Search player..." value="${esc(ui.histSearch)}" />
          </div>
        </div>

        <div class="card tbl-card">
          <div class="tbl-wrap">
            <table class="tr-tbl">
              <thead>
                <tr>
                  ${thSort("name", "Player", "", "histSort", "histAsc")}
                  ${thSort("to_md", "Transition", "ctr", "histSort", "histAsc", "Matchday transition when price updated")}
                  <th class="ctr" title="Old price → New price (€m)">Price Move</th>
                  ${thSort("delta", "Δ", "ctr", "histSort", "histAsc", "Price change (€m)")}
                  ${thSort("sum2", "2-MD Pts Window", "ctr", "histSort", "histAsc", "2-matchday points window used for price change")}
                  ${thSort("season_delta", "Season Δ", "num hide-sm", "histSort", "histAsc", "Cumulative season price change (€m)")}
                  ${thSort("sel", "Sel %", "num hide-md", "histSort", "histAsc", "Overall UCL Fantasy ownership (%)")}
                </tr>
              </thead>
              <tbody>
                ${filtered.slice(0, 220).map(e => {
                  const isOwned = ownedSet.has(String(e.id));
                  const dCls = e.delta >= 0.15 ? "fc-pos2" : (e.delta > 0 ? "fc-pos1" : "fc-neg1");
                  const sCls = e.season_delta > 0 ? "c-green" : (e.season_delta < 0 ? "c-red" : "c-muted");
                  return `
                    <tr class="p-row ${isOwned ? "owned-row" : ""}">
                      <td>
                        <div class="p-cell">
                          ${crestHTML(e.team, e.tId, 20)}
                          <div class="p-meta">
                            <div class="p-name">${esc(e.name)} ${isOwned ? `<span class="badge b-xi">${pMap[String(e.id)] ? (pMap[String(e.id)].is_bench ? "B" : "XI") : "MY"}</span>` : ""}</div>
                            <div class="p-sub">${esc(e.team)} · ${esc(e.pos)}</div>
                          </div>
                        </div>
                      </td>
                      <td class="ctr tabular" style="font-weight:700;">${esc(e.tr_label)}</td>
                      <td class="ctr tabular">€${Number(e.old_price).toFixed(1)}m → <b>€${Number(e.new_price).toFixed(1)}m</b></td>
                      <td class="ctr"><span class="fc-pill ${dCls} tabular">${fmtDeltaEuro(e.delta)}</span></td>
                      <td class="ctr tabular">${e.to_md >= 4 ? `${e.pts_a} + ${e.pts_b} = <b>${e.sum2}</b>` : `MD1: <b>${e.sum2}</b>`}</td>
                      <td class="num tabular hide-sm ${sCls}" style="font-weight:700;">${fmtDeltaEuro(e.season_delta)}</td>
                      <td class="num tabular hide-md">${Number(e.sel || 0).toFixed(1)}%</td>
                    </tr>
                  `;
                }).join("") || `<tr><td colspan="7" class="empty-box">No historical price moves match your filters.</td></tr>`}
              </tbody>
            </table>
          </div>
          ${filtered.length > 220 ? `<div class="show-more-bar" style="color:var(--muted);font-size:11.5px;">Showing top 220 of ${filtered.length} price changes — use MD / club / search filters to narrow.</div>` : ""}
        </div>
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
        return `<div class="empty-box">Collecting snapshots — check back after the next update.</div>`;
      }

      const seriesList = selectedIds.map(pid => ({
        pid,
        player: PMAP[String(pid)],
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
      const selIds = ui.actPlayers.filter(id => PMAP[String(id)]);
      const primary = selIds.length ? PMAP[String(selIds[0])] : null;
      const primaryPts = primary ? expandPlayerWindow(primary.id) : [];
      const peakIn = primaryPts.reduce((mx, pt) => Math.max(mx, pt.inH), 0);
      const peakOut = primaryPts.reduce((mx, pt) => Math.max(mx, pt.outH), 0);
      const isFine = ui.actMode === "fine15";

      const chipsHtml = selIds.map((pid, idx) => {
        const p = PMAP[String(pid)];
        return `
          <span class="cmp-chip">
            <span class="cmp-dot" style="background:${CMP_COLORS[idx % CMP_COLORS.length]};"></span>
            ${crestHTML(p.team, p.tId, 16)}
            <span>${esc(p.name)}</span>
            ${selIds.length > 1 ? `<button type="button" class="cmp-x" data-rm-pid="${esc(pid)}" title="Remove">×</button>` : ""}
          </span>
        `;
      }).join("");

      const teamOpts = Object.keys(TEAMS).sort().map(c =>
        `<option value="${esc(c)}" ${ui.actTeam === c ? "selected" : ""}>${esc(c)}</option>`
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

      const ownedSet = new Set(activeSquadIds().map(String));
      const pMap = pickMetaMap();
      const leaderRows = leaders.slice(0, 40).map((p, i) => {
        const pidStr = String(p.id);
        const isOwned = ownedSet.has(pidStr);
        return `
        <tr class="p-row ${isOwned ? "owned-row" : ""}" data-act-pid="${esc(pidStr)}" title="Click to add to chart">
          <td class="ctr tabular" style="color:var(--muted);font-weight:700;">${i + 1}</td>
          <td>
            <div class="p-cell">
              ${crestHTML(p.team, p.tId, 20)}
              <div class="p-meta">
                <div class="p-name">${esc(p.name)} ${selIds.includes(pidStr) ? `<span class="badge b-cap">Chart</span>` : ""}${statusBadgesHTML(p, ownedSet, pMap)}</div>
                <div class="p-sub">${esc(p.team)} · ${esc(p.pos)} · €${p.price.toFixed(1)}m</div>
              </div>
            </div>
          </td>
          <td class="num tabular c-green" style="font-weight:700;">+${fmtNum(p.in24)}</td>
          <td class="num tabular c-red" style="font-weight:700;">-${fmtNum(p.out24)}</td>
          <td class="num tabular ${p.net24 >= 0 ? "c-green" : "c-red"}" style="font-weight:800;">${fmtSignedInt(p.net24)}</td>
          <td class="ctr hide-sm tabular" style="font-weight:800;">${p.sum2}</td>
          <td class="ctr hide-md">${fcPillHTML(p)}</td>
          <td class="num tabular hide-md">${p.sel.toFixed(1)}%</td>
          <td class="num tabular hide-md">${Number(p[benchTierMeta()[0]] || 0).toFixed(1)}%</td>
          <td class="num tabular hide-md">+${fmtNum(p.tin)} / -${fmtNum(p.tout)}</td>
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
                <div class="kpi-sub tabular">MD${CUR_MD} Total: +${fmtNum(primary.tin)}</div>
              </div>
              <div class="card kpi-card">
                <div class="kpi-lbl"><span>Out 24h</span><span>▼</span></div>
                <div class="kpi-val c-red tabular">-${fmtNum(primary.out24)}</div>
                <div class="kpi-sub tabular">MD${CUR_MD} Total: -${fmtNum(primary.tout)}</div>
              </div>
              <div class="card kpi-card">
                <div class="kpi-lbl"><span>Net 24h</span></div>
                <div class="kpi-val tabular ${primary.net24 >= 0 ? "c-green" : "c-red"}">${fmtSignedInt(primary.net24)}</div>
                <div class="kpi-sub tabular">2-MD Sum: ${primary.sum2} pts · ${esc(primary.fc_status)}</div>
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
              <option value="ALL">All Clubs</option>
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
                  <th class="ctr hide-sm">2-MD Sum</th>
                  <th class="ctr hide-md">MD${NEXT_MD} Forecast</th>
                  <th class="num hide-md">Sel %</th>
                  <th class="num hide-md">${benchTierMeta()[1]}</th>
                  <th class="num hide-md">MD In / Out</th>
                </tr>
              </thead>
              <tbody>${leaderRows || `<tr><td colspan="10" class="empty-box">No matching players.</td></tr>`}</tbody>
            </table>
          </div>
          ${leaders.length > 40 ? `<div class="show-more-bar" style="color:var(--muted);font-size:11.5px;">Showing top 40 of ${leaders.length} players — use club/search filters to narrow.</div>` : ""}
        </div>
      `;
    }

    function bindEvents() {
      const toggleAlgo = document.getElementById("toggle-algo");
      if (toggleAlgo) toggleAlgo.onclick = () => { ui.algoOpen = !ui.algoOpen; render(); };

      const kpiFc = document.getElementById("kpi-forecast");
      if (kpiFc) kpiFc.onclick = () => { ui.dir = ui.dir === "rises" ? "all" : "rises"; render(); };

      document.querySelectorAll("[data-dir]").forEach(el => {
        el.onclick = () => { ui.dir = el.dataset.dir; ui.expandedId = null; render(); };
      });
      document.querySelectorAll("[data-pos]").forEach(el => {
        el.onclick = () => { ui.pos = el.dataset.pos; render(); };
      });

      const teamSel = document.getElementById("team-sel");
      if (teamSel) teamSel.onchange = () => { ui.team = teamSel.value; render(); };
      const ownSel = document.getElementById("own-sel");
      if (ownSel) ownSel.onchange = () => { ui.minSel = Number(ownSel.value || 0); render(); };
      const benchSel = document.getElementById("bench-sel");
      if (benchSel) benchSel.onchange = () => {
        const nextTier = benchSel.value || "t5k";
        if (BENCH_TIERS.some(([k]) => k === ui.sortCol)) ui.sortCol = nextTier;
        ui.benchTier = nextTier;
        render();
      };
      const pcSearch = document.getElementById("pc-search");
      if (pcSearch) {
        pcSearch.oninput = () => {
          ui.search = pcSearch.value;
          const pos = pcSearch.selectionStart;
          render();
          const el = document.getElementById("pc-search");
          if (el) { el.focus(); if (pos !== null) el.setSelectionRange(pos, pos); }
        };
      }

      const btnAll = document.getElementById("btn-show-all");
      if (btnAll) btnAll.onclick = () => { ui.showAll = true; render(); };
      const btnLess = document.getElementById("btn-show-less");
      if (btnLess) btnLess.onclick = () => { ui.showAll = false; render(); };

      document.querySelectorAll("th[data-sort]").forEach(th => {
        th.onclick = () => {
          const col = th.dataset.sort;
          const sKey = th.dataset.sortTarget || "sortCol";
          const aKey = th.dataset.ascTarget || "sortAsc";
          if (ui[sKey] === col) ui[aKey] = !ui[aKey];
          else { ui[sKey] = col; ui[aKey] = col === "name"; }
          render();
        };
      });

      document.querySelectorAll("tr.p-row[data-pid]").forEach(tr => {
        tr.onclick = () => {
          const pid = tr.dataset.pid;
          ui.expandedId = ui.expandedId === pid ? null : pid;
          render();
        };
      });

      // My Team tab bindings
      const toggleGuidHelp = document.getElementById("toggle-guid-help");
      if (toggleGuidHelp) {
        toggleGuidHelp.onclick = () => { ui.guidHelpOpen = !ui.guidHelpOpen; render(); };
      }
      const btnCopyGuid = document.getElementById("btn-copy-guid");
      if (btnCopyGuid) {
        btnCopyGuid.onclick = () => {
          const val = btnCopyGuid.dataset.copy || "";
          if (val && navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(val).then(() => {
              btnCopyGuid.textContent = "Copied ✓";
              setTimeout(() => { btnCopyGuid.textContent = "Copy GUID"; }, 1400);
            }).catch(() => {});
          }
        };
      }
      const toggleBuilder = document.getElementById("toggle-builder");
      if (toggleBuilder) {
        toggleBuilder.onclick = ev => {
          if (ev.target && ev.target.closest("#btn-clear-squad")) return;
          ui.builderOpen = !ui.builderOpen;
          render();
        };
      }
      const btnImport = document.getElementById("btn-import-guid");
      if (btnImport && DATA.my_team && Array.isArray(DATA.my_team.player_ids)) {
        btnImport.onclick = () => {
          mySquadIds = DATA.my_team.player_ids.map(String).filter(id => Boolean(PMAP[id])).slice(0, 15);
          saveSquad(mySquadIds);
          render();
        };
      }
      const btnClearSq = document.getElementById("btn-clear-squad");
      if (btnClearSq) btnClearSq.onclick = () => { mySquadIds = []; saveSquad(mySquadIds); render(); };

      document.querySelectorAll("[data-ppos]").forEach(el => {
        el.onclick = () => { ui.pickPos = el.dataset.ppos; render(); };
      });
      const pickTeamSel = document.getElementById("pick-team-sel");
      if (pickTeamSel) pickTeamSel.onchange = () => { ui.pickTeam = pickTeamSel.value; render(); };
      const pickSearch = document.getElementById("pick-search");
      if (pickSearch) {
        pickSearch.oninput = () => {
          ui.pickSearch = pickSearch.value;
          const pos = pickSearch.selectionStart;
          render();
          const el = document.getElementById("pick-search");
          if (el) { el.focus(); if (pos !== null) el.setSelectionRange(pos, pos); }
        };
      }
      document.querySelectorAll("[data-toggle-sq]").forEach(btn => {
        btn.onclick = () => {
          const pid = String(btn.dataset.toggleSq);
          if (mySquadIds.includes(pid)) {
            mySquadIds = mySquadIds.filter(x => x !== pid);
          } else if (mySquadIds.length < 15) {
            mySquadIds = [...mySquadIds, pid];
          }
          saveSquad(mySquadIds);
          render();
        };
      });

      // Price history tab bindings
      document.querySelectorAll("[data-hmd]").forEach(el => {
        el.onclick = () => { ui.histMd = el.dataset.hmd; render(); };
      });
      document.querySelectorAll("[data-hdir]").forEach(el => {
        el.onclick = () => { ui.histDir = el.dataset.hdir; render(); };
      });
      const hPos = document.getElementById("hist-pos-sel");
      if (hPos) hPos.onchange = () => { ui.histPos = hPos.value; render(); };
      const hTeam = document.getElementById("hist-team-sel");
      if (hTeam) hTeam.onchange = () => { ui.histTeam = hTeam.value; render(); };
      const hSearch = document.getElementById("hist-search");
      if (hSearch) {
        hSearch.oninput = () => {
          ui.histSearch = hSearch.value;
          const pos = hSearch.selectionStart;
          render();
          const el = document.getElementById("hist-search");
          if (el) { el.focus(); if (pos !== null) el.setSelectionRange(pos, pos); }
        };
      }

      // Transfer Activity bindings (matching FPL Transfer Room)
      document.querySelectorAll("[data-amode]").forEach(btn => {
        btn.onclick = () => { ui.actMode = btn.dataset.amode; render(); };
      });
      document.querySelectorAll("[data-awin]").forEach(btn => {
        btn.onclick = () => { ui.actWindow = parseInt(btn.dataset.awin, 10); render(); };
      });
      document.querySelectorAll("[data-awin15]").forEach(btn => {
        btn.onclick = () => { ui.actWin15 = parseInt(btn.dataset.awin15, 10); render(); };
      });
      document.querySelectorAll("[data-ltab]").forEach(btn => {
        btn.onclick = () => { ui.leadTab = btn.dataset.ltab; render(); };
      });

      const actInp = document.getElementById("act-add-input");
      const actMenu = document.getElementById("act-combo-menu");
      if (actInp && actMenu) {
        const sortedPool = [...PLAYERS]
          .filter(p => !ui.actPlayers.includes(String(p.id)))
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
                <div class="act-combo-opt ${idx === 0 && q ? "hi" : ""}" data-add-pid="${esc(p.id)}">
                  <div class="act-combo-left">
                    ${crestHTML(p.team, p.tId, 16)}
                    <div class="act-combo-name">${esc(p.name)}</div>
                    <span class="act-combo-sub">${esc(p.team)} · €${p.price.toFixed(1)}m</span>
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
              const pid = String(opt.dataset.addPid);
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
              const pid = String(firstOpt.dataset.addPid);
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
        btn.onclick = () => {
          const pid = String(btn.dataset.rmPid);
          ui.actPlayers = ui.actPlayers.filter(x => x !== pid);
          render();
        };
      });
      document.querySelectorAll("tr.p-row[data-act-pid]").forEach(tr => {
        tr.onclick = () => {
          const pid = String(tr.dataset.actPid);
          if (pid && !ui.actPlayers.includes(pid) && ui.actPlayers.length < 10) {
            ui.actPlayers.push(pid);
          }
          render();
          const anc = document.getElementById("act-chart-anchor");
          if (anc) anc.scrollIntoView({ behavior: "smooth", block: "start" });
        };
      });
      const actTeam = document.getElementById("act-team-sel");
      if (actTeam) actTeam.onchange = () => { ui.actTeam = actTeam.value; render(); };
      const actSearch = document.getElementById("act-search");
      if (actSearch) {
        actSearch.oninput = () => {
          ui.actSearch = actSearch.value;
          const pos = actSearch.selectionStart;
          render();
          const el = document.getElementById("act-search");
          if (el) { el.focus(); if (pos !== null) el.setSelectionRange(pos, pos); }
        };
      }

      const wrap = document.getElementById("act-svg-wrap");
      const tip = document.getElementById("act-tip");
      const xhair = document.getElementById("act-xhair");
      if (wrap && tip) {
        const selIds = ui.actPlayers.filter(id => PMAP[String(id)]);
        const sList = selIds.map(pid => ({ pid, player: PMAP[String(pid)], pts: expandPlayerWindow(pid) }));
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
          tip.style.display = "none";
          if (xhair) xhair.style.display = "none";
        });
      }
    }

    function render() {
      saveUi();
      const app = document.getElementById("app");
      if (!app) return;
      if (TAB === "myteam") app.innerHTML = renderMyTeamTab();
      else if (TAB === "history") app.innerHTML = renderPriceHistoryTab();
      else if (TAB === "activity") app.innerHTML = renderTransferActivityTab();
      else app.innerHTML = renderPriceForecastTab();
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
      const stView = window.parent.document.querySelector('[data-testid="stAppViewContainer"]');
      if (stView) pObs.observe(stView, { attributes: true, attributeFilter: ["class", "style"] });
    } catch (_) {}
    if (window.matchMedia) {
      try { window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => applyTheme(true)); } catch (_) {}
    }
    setInterval(() => applyTheme(true), 3000);
    if (window._utrCdTimer) clearInterval(window._utrCdTimer);
    window._utrCdTimer = setInterval(() => {
      const cd = document.getElementById("countdown-val");
      if (cd) cd.textContent = deadlineCountdownText();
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
        r = api_get(f"{API_BASE}/ucl_metadata", timeout=5)
        if r.ok:
            return str((r.json() or {}).get("scraped_at") or "")
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "ucl_metadata.json")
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
        and st.session_state.get("_utr_last_refresh_ts") != latest_ts
    ):
        st.session_state["_utr_last_refresh_ts"] = latest_ts
        load_shared_ucl_metadata.clear()
        load_shared_ucl_players_df.clear()
        load_ucl_price_history.clear()
        load_ucl_transfers_14d_df.clear()
        load_ucl_transfers_fine_df.clear()
        build_ucl_activity_series.clear()
        st.rerun(scope="app")


def main() -> None:
    _inject_page_chrome_css()

    meta = load_ucl_metadata()
    updated_str = _format_updated_ts(meta.get("scraped_at"))
    render_data_health_banner(meta.get("scraped_at"), sla_minutes=45, label="UCL data")

    raw_qp_tab = st.query_params.get("utr_tab") or st.query_params.get("tab") or ""
    qp_tab = raw_qp_tab if raw_qp_tab in TAB_KEYS else "prices"
    if "utr_active_tab" not in st.session_state or st.session_state["utr_active_tab"] not in TAB_KEYS:
        st.session_state["utr_active_tab"] = qp_tab
    elif raw_qp_tab in TAB_KEYS and raw_qp_tab != st.session_state.get("_utr_last_qp_tab"):
        st.session_state["utr_active_tab"] = raw_qp_tab
    active_tab = st.session_state["utr_active_tab"]
    st.session_state["_utr_last_qp_tab"] = active_tab

    cur_md = _safe_int(meta.get("current_matchday"), 7)
    md_pill_html = f'<span class="fpl-nav-pill tabular">MD{cur_md}</span>'
    upd_html = f'<div class="fpl-upd-meta">Updated: <b>{updated_str}</b></div>' if updated_str else ""

    with st.container(key="utr_nav_bar"):
        st.markdown(
            f"""
            <div class="fpl-unified-nav">
              <div class="fpl-nav-left">
                <span class="fpl-pl-emblem" style="-webkit-mask-image:url('{UEFA_ICON_URI}');mask-image:url('{UEFA_ICON_URI}');"></span>
                <span class="fpl-nav-title">UCL Transfer Room</span>
                {md_pill_html}
              </div>
              {upd_html}
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.container(key="utr_tabs_row"):
            t_cols = st.columns(len(TABS))
            for col, (t_key, t_lbl) in zip(t_cols, TABS):
                with col:
                    if st.button(
                        t_lbl,
                        key=f"utr_tab_btn_{t_key}",
                        type="primary" if active_tab == t_key else "secondary",
                    ):
                        st.session_state["utr_active_tab"] = t_key
                        st.session_state["_utr_last_qp_tab"] = t_key
                        st.query_params["utr_tab"] = t_key
                        if "tab" in st.query_params:
                            del st.query_params["tab"]
                        st.rerun()

    if st.query_params.get("utr_tab") != active_tab:
        st.query_params["utr_tab"] = active_tab
    if "tab" in st.query_params:
        del st.query_params["tab"]

    try:
        tasks = {
            "df_players": load_ucl_players_df,
            "ph_data": load_ucl_price_history,
        }
        if active_tab == "activity":
            tasks["th_14d_df"] = load_ucl_transfers_14d_df
            tasks["th_fine_df"] = load_ucl_transfers_fine_df
        res = run_parallel(tasks, max_workers=4)
        df_players = res["df_players"]
        ph_data = res["ph_data"]
        players_payload = build_players_payload(df_players, ph_data)
        teams_meta = _build_team_palette(players_payload)
        if active_tab == "activity":
            th_14d_df = res["th_14d_df"]
            th_fine_df = res["th_fine_df"]
            _uact_cached = build_ucl_activity_series(th_14d_df, th_fine_df)
            _utz = get_user_tz()
            activity_data = {
                "hourly": {
                    "ts": shift_iso_labels_to_user_tz(_uact_cached["hourly"]["ts"], user_tz=_utz),
                    "series": _uact_cached["hourly"]["series"],
                },
                "fine15": {
                    "ts": shift_iso_labels_to_user_tz(_uact_cached["fine15"]["ts"], user_tz=_utz),
                    "series": _uact_cached["fine15"]["series"],
                },
            }
        else:
            activity_data = None
    except Exception as e:
        render_api_error("UCL Transfer Room", e)
        st.stop()

    if "utr_guid_val" not in st.session_state:
        qp_guid = _extract_ucl_guid(st.query_params.get("guid", ""))
        st.session_state["utr_guid_val"] = qp_guid or _extract_ucl_guid(get_cookie_val(COOKIE_UCL_GUID))

    my_team_data = None
    my_team_err = st.session_state.get("utr_guid_err")
    if active_tab == "myteam":
        if st.session_state.pop("utr_guid_clear_pending", False):
            st.session_state["utr_guid_input"] = ""
        elif "utr_guid_set_pending" in st.session_state:
            st.session_state["utr_guid_input"] = _safe_str(st.session_state.pop("utr_guid_set_pending"))
        elif "utr_guid_input" not in st.session_state:
            st.session_state["utr_guid_input"] = st.session_state["utr_guid_val"]

        with st.container(key="utr_myteam_bar"):
            with st.form("ucl_my_team_form", clear_on_submit=False):
                f_col1, f_col2, f_col3 = st.columns([2.3, 0.85, 0.75], vertical_alignment="center")
                with f_col1:
                    st.text_input(
                        "Team / Account Name or UEFA GUID",
                        placeholder="Search by Team Name, Account Name, or paste UEFA GUID / link",
                        label_visibility="collapsed",
                        key="utr_guid_input",
                    )
                with f_col2:
                    load_clicked = st.form_submit_button("Search / Load", type="primary", width="stretch")
                with f_col3:
                    clear_clicked = st.form_submit_button("Clear", width="stretch")

        if clear_clicked:
            st.session_state["utr_guid_val"] = ""
            st.session_state["utr_guid_err"] = None
            st.session_state["utr_mgr_results"] = []
            st.session_state["utr_guid_clear_pending"] = True
            if "guid" in st.query_params:
                del st.query_params["guid"]
            st.rerun()
        elif load_clicked:
            raw_inp = _safe_str(st.session_state.get("utr_guid_input", ""))
            extracted = _extract_ucl_guid(raw_inp)
            if extracted:
                st.session_state["utr_guid_val"] = extracted
                st.session_state["utr_guid_err"] = None
                st.session_state["utr_mgr_results"] = []
                st.query_params["guid"] = extracted
                st.rerun()
            elif len(raw_inp) >= 2:
                s_res = search_ucl_managers(raw_inp, limit=12)
                matches = s_res.get("results") or []
                if len(matches) == 1:
                    chosen_guid = _safe_str(matches[0].get("guid"))
                    st.session_state["utr_guid_val"] = chosen_guid
                    st.session_state["utr_guid_err"] = None
                    st.session_state["utr_mgr_results"] = []
                    st.query_params["guid"] = chosen_guid
                    st.rerun()
                elif len(matches) > 1:
                    st.session_state["utr_mgr_results"] = matches
                    st.session_state["utr_mgr_total"] = _safe_int(s_res.get("total_indexed"), 0)
                    st.session_state["utr_guid_err"] = None
                    st.rerun()
                else:
                    st.session_state["utr_mgr_results"] = []
                    st.session_state["utr_guid_err"] = (
                        s_res.get("error")
                        or f'No indexed UEFA teams found matching "{raw_inp}". Try another Team / Account Name or paste your UEFA GUID / link.'
                    )
                    st.rerun()
            else:
                st.session_state["utr_mgr_results"] = []
                st.session_state["utr_guid_err"] = "Enter at least 2 characters of your Team / Account Name, or paste your UEFA GUID / link."
                st.rerun()

        mgr_results = st.session_state.get("utr_mgr_results") or []
        if mgr_results:
            total_idx = _safe_int(st.session_state.get("utr_mgr_total"), 0)
            idx_note = f" · {total_idx:,} indexed" if total_idx > 0 else ""
            with st.container(key="utr_search_results"):
                hdr_c1, hdr_c2 = st.columns([4.5, 0.7], vertical_alignment="center")
                with hdr_c1:
                    st.markdown(
                        f'<div class="utr-sr-hdr">Select your UEFA Fantasy team ({len(mgr_results)} matches{idx_note})</div>',
                        unsafe_allow_html=True,
                    )
                with hdr_c2:
                    if st.button("Close", key="utr_sr_close_btn", type="secondary", width="stretch"):
                        st.session_state["utr_mgr_results"] = []
                        st.rerun()
                for idx, m in enumerate(mgr_results):
                    m_guid = _safe_str(m.get("guid"))
                    m_team = _safe_str(m.get("team_name") or "UEFA Squad")
                    m_acc = _safe_str(m.get("full_name"))
                    m_pts = _safe_int(m.get("overall_points"), 0)
                    w_rk = _safe_int(m.get("world_rank"), 0)
                    est_rk = _safe_int(m.get("est_rank"), 0)
                    rk_str = f"World #{w_rk:,}" if w_rk > 0 else (f"Est. #{est_rk:,}" if est_rk > 0 else "Unranked")
                    acc_str = f"@{html_mod.escape(m_acc)} · " if m_acc else ""
                    r_c1, r_c2 = st.columns([4.5, 0.7], vertical_alignment="center")
                    with r_c1:
                        st.markdown(
                            f'<div class="utr-sr-row">'
                            f'<span class="utr-sr-name">{html_mod.escape(m_team)}</span>'
                            f'<span class="utr-sr-meta">{acc_str}{rk_str} · {m_pts:,} pts</span>'
                            f'</div>',
                            unsafe_allow_html=True,
                        )
                    with r_c2:
                        if st.button("Load", key=f"utr_pick_mgr_{idx}_{m_guid[:8]}", type="primary", width="stretch"):
                            st.session_state["utr_guid_val"] = m_guid
                            st.session_state["utr_guid_err"] = None
                            st.session_state["utr_mgr_results"] = []
                            st.session_state["utr_guid_set_pending"] = m_guid
                            st.query_params["guid"] = m_guid
                            st.rerun()

        active_guid = _safe_str(st.session_state.get("utr_guid_val"))
        if not active_guid:
            my_team_data = None
    else:
        active_guid = _safe_str(st.session_state.get("utr_guid_val"))

    if active_guid:
        if st.query_params.get("guid") != active_guid:
            st.query_params["guid"] = active_guid
        with st.spinner("Loading UCL squad..."):
            res = load_ucl_my_team(active_guid)
        if res.get("ok"):
            my_team_data = res
            my_team_err = None
        elif active_tab == "myteam":
            my_team_data = None
            my_team_err = res.get("error") or "Could not fetch UEFA squad."
        else:
            my_team_data = None
            my_team_err = None

    dl_iso = _deadline_iso_kyiv(meta)
    dl_display = (
        format_ts_user(dl_iso, fmt="%a, %d %b · %H:%M", include_tz=True)
        if dl_iso
        else _safe_str(meta.get("next_deadline_kyiv")).replace(" (Kyiv Time)", "")
    )
    bundle = {
        "tab": active_tab,
        "current_md": cur_md,
        "deadline_iso": dl_iso,
        "deadline_display": dl_display,
        "players": players_payload,
        "teams": teams_meta,
        "price_history": ph_data,
        "activity": activity_data,
        "extra_series": {},
        "my_team": my_team_data,
        "my_team_error": my_team_err,
    }
    bundle_json = json.dumps(bundle, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("</", "<\\/")
    html = HTML_TEMPLATE.replace("__BUNDLE_JSON__", bundle_json)
    if not active_guid or not my_team_err:
        html = inject_cookie_sync(html, {COOKIE_UCL_GUID: active_guid})
    else:
        html = inject_tz_cookie_sync(html)
    components.html(html, height=820, scrolling=False)
    _watch_data_updates(str(meta.get("scraped_at") or ""))


main()
