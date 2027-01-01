import importlib
import json
import math
import os
import sys
from datetime import datetime, timezone

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(
    page_title="FPL Ownership Analysis",
    layout="wide",
    initial_sidebar_state="expanded",
)

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import sidebar_icons

if "FPL_Ownership_Analysis" not in getattr(sidebar_icons, "_SIDEBAR_ICONS_CSS", ""):
    importlib.reload(sidebar_icons)
sidebar_icons.inject_sidebar_icons()

LOCAL_STREAMLIT_DIR = "/opt/streamlit"
PL_ICON_URI = f"data:image/png;base64,{sidebar_icons._PL_MASK_B64}"

from fpl_common import (
    API_BASE,
    COOKIE_FPL_LEAGUE_ID,
    COOKIE_FPL_RIVAL_ID,
    COOKIE_FPL_TEAM_ID,
    api_get,
    api_read_parquet,
    format_ts_user,
    get_cookie_int_str,
    inject_cookie_sync,
    load_shared_fpl_metadata,
    load_shared_fpl_players_df,
    render_api_error,
    render_data_health_banner,
    run_parallel,
    PL_FOTMOB_IDS,
    PL_COLOR_OVERRIDES_EXT as PL_COLOR_OVERRIDES,
    load_team_meta as _shared_load_team_meta,
)


TABS = [
    ("players", "Player Ownership"),
    ("clubs", "Club Exposure"),
    ("fixtures", "Fixture Exposure"),
    ("h2h", "Head-to-Head"),
]
TAB_KEYS = [t[0] for t in TABS]

OWN_COLS = [
    "top_1k", "top_10k", "top_50k", "top_100k", "top_250k", "top_500k",
    "top_1k_eo", "top_10k_eo", "top_50k_eo", "top_100k_eo", "top_250k_eo", "top_500k_eo",
]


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
        .st-key-oa_nav_bar {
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
        .st-key-oa_nav_bar .fpl-unified-nav {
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
        .st-key-oa_nav_bar [data-testid="stVerticalBlock"],
        .st-key-oa_nav_bar [data-testid="stElementContainer"],
        .st-key-oa_nav_bar [data-testid="stLayoutWrapper"],
        .st-key-oa_tabs_row,
        .st-key-oa_tabs_row [data-testid="stColumn"],
        .st-key-oa_tabs_row [data-testid="stButton"] {
            gap: 0 !important;
            margin: 0 !important;
            padding: 0 !important;
            min-height: 0 !important;
            line-height: 1 !important;
        }
        .st-key-oa_tabs_row [data-testid="stHorizontalBlock"] {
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
        .st-key-oa_tabs_row [data-testid="stColumn"] {
            width: auto !important;
            flex: 0 0 auto !important;
            min-width: 0 !important;
        }
        .st-key-oa_tabs_row button {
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
        .st-key-oa_tabs_row button > div,
        .st-key-oa_tabs_row button [data-testid="stMarkdownContainer"] {
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.25 !important;
            overflow: visible !important;
        }
        .st-key-oa_tabs_row button[kind="secondary"],
        .st-key-oa_tabs_row [data-testid="stBaseButton-secondary"] {
            border: none !important;
            background: transparent !important;
            color: var(--tr-muted) !important;
        }
        .st-key-oa_tabs_row button[kind="secondary"]:hover,
        .st-key-oa_tabs_row [data-testid="stBaseButton-secondary"]:hover {
            color: var(--tr-text) !important;
            border: none !important;
            background: transparent !important;
        }
        .st-key-oa_tabs_row button[kind="primary"],
        .st-key-oa_tabs_row [data-testid="stBaseButton-primary"] {
            background: var(--tr-primary) !important;
            color: var(--tr-primary-fg) !important;
            border: none !important;
            box-shadow: 0 1px 2px rgba(0, 0, 0, 0.14) !important;
        }
        .st-key-oa_tabs_row button[kind="primary"] p,
        .st-key-oa_tabs_row button[kind="primary"] span,
        .st-key-oa_tabs_row [data-testid="stBaseButton-primary"] p,
        .st-key-oa_tabs_row [data-testid="stBaseButton-primary"] span {
            color: var(--tr-primary-fg) !important;
        }
        .st-key-oa_tabs_row button p {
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
        .st-key-oa_nav_bar [data-testid="stElementContainer"] {
            margin: 0 !important;
        }
        .st-key-oa_nav_bar [data-testid="stMarkdownContainer"],
        .st-key-oa_nav_bar [data-testid="stMarkdownContainer"] p {
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.4 !important;
        }

        /* Control card bar (Manager ID + Mini-League selector) */
        .st-key-oa_ctrl_bar {
            max-width: 1560px !important;
            margin: 0 auto 6px auto !important;
            background: var(--tr-card) !important;
            border: 1px solid var(--tr-border) !important;
            border-radius: 12px !important;
            box-shadow: var(--tr-shadow) !important;
            padding: 8px 12px !important;
        }
        .st-key-oa_ctrl_bar [data-testid="stVerticalBlock"] {
            gap: 8px !important;
        }
        .st-key-oa_ctrl_bar [data-testid="stForm"] {
            border: none !important;
            padding: 0 !important;
            background: transparent !important;
            box-shadow: none !important;
        }
        .st-key-oa_ctrl_bar [data-testid="stHorizontalBlock"] {
            align-items: center !important;
            gap: 8px !important;
        }
        .st-key-oa_ctrl_bar [data-testid="InputInstructions"] {
            display: none !important;
        }
        .st-key-oa_ctrl_bar [data-testid="stTextInputRootElement"],
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] div:has(> input),
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] [data-baseweb="select"] > div {
            background: var(--tr-card-2) !important;
            background-color: var(--tr-card-2) !important;
            border: 1px solid var(--tr-border) !important;
            border-color: var(--tr-border) !important;
            border-radius: 8px !important;
            box-shadow: none !important;
            outline: none !important;
            min-height: 34px !important;
            height: 34px !important;
            color: var(--tr-text) !important;
        }
        .st-key-oa_ctrl_bar [data-testid="stTextInputRootElement"] > div,
        .st-key-oa_ctrl_bar [data-baseweb="input"],
        .st-key-oa_ctrl_bar [data-baseweb="base-input"],
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] [data-baseweb="select"] > div > div {
            background: transparent !important;
            background-color: transparent !important;
            border: none !important;
            box-shadow: none !important;
            outline: none !important;
            min-height: 0 !important;
        }
        .st-key-oa_ctrl_bar [data-testid="stTextInputRootElement"]:focus-within,
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] div:has(> input):hover,
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] div:has(> input):focus-within,
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] div:has(> input)[data-focus-within],
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] [data-baseweb="select"] > div:hover,
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] [data-baseweb="select"] > div:focus,
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] [data-baseweb="select"] > div:focus-within,
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] [data-baseweb="select"] > div[aria-expanded="true"] {
            background: var(--tr-card-2) !important;
            background-color: var(--tr-card-2) !important;
            border-color: var(--tr-primary) !important;
            box-shadow: 0 0 0 1px var(--tr-primary) !important;
        }
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] button[aria-label="Open"],
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] button[aria-label="Clear value"] {
            background: transparent !important;
            border: none !important;
            box-shadow: none !important;
            height: 100% !important;
            min-height: 0 !important;
            padding: 0 8px 0 4px !important;
            color: var(--tr-text) !important;
        }
        .st-key-oa_ctrl_bar [data-testid="stTextInputRootElement"] > div:focus-within,
        .st-key-oa_ctrl_bar [data-baseweb="input"]:focus-within,
        .st-key-oa_ctrl_bar [data-baseweb="base-input"]:focus-within,
        .st-key-oa_ctrl_bar [data-testid="stSelectbox"] [data-baseweb="select"] > div > div:focus-within {
            border: none !important;
            box-shadow: none !important;
            outline: none !important;
        }
        .st-key-oa_ctrl_bar input {
            background: transparent !important;
            color: var(--tr-text) !important;
            font-weight: 600 !important;
            font-size: 13px !important;
            caret-color: var(--tr-primary) !important;
        }
        .st-key-oa_ctrl_bar input::placeholder {
            color: var(--tr-muted) !important;
            opacity: 0.8 !important;
        }
        .st-key-oa_ctrl_bar [data-baseweb="select"] span {
            color: var(--tr-text) !important;
            font-weight: 600 !important;
            font-size: 13px !important;
        }
        .st-key-oa_ctrl_bar [data-testid="stFormSubmitButton"] button,
        .st-key-oa_ctrl_bar [data-testid="stButton"] button {
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
            text-align: center !important;
            line-height: 1.3 !important;
            border-radius: 8px !important;
            padding: 0 14px !important;
            min-height: 34px !important;
            height: 34px !important;
            font-size: 12.5px !important;
            font-weight: 700 !important;
            box-shadow: none !important;
            transition: all 0.15s ease !important;
        }
        .st-key-oa_ctrl_bar button[kind*="primary"],
        .st-key-oa_ctrl_bar [data-testid="stBaseButton-primaryFormSubmit"],
        .st-key-oa_ctrl_bar [data-testid="stBaseButton-primary"] {
            background: var(--tr-primary) !important;
            color: var(--tr-primary-fg) !important;
            border: 1px solid var(--tr-primary) !important;
        }
        .st-key-oa_ctrl_bar button[kind*="primary"] p,
        .st-key-oa_ctrl_bar [data-testid="stBaseButton-primaryFormSubmit"] p,
        .st-key-oa_ctrl_bar [data-testid="stBaseButton-primary"] p {
            color: var(--tr-primary-fg) !important;
            font-weight: 700 !important;
        }
        .st-key-oa_ctrl_bar button[kind*="secondary"],
        .st-key-oa_ctrl_bar [data-testid="stBaseButton-secondaryFormSubmit"],
        .st-key-oa_ctrl_bar [data-testid="stBaseButton-secondary"] {
            background: var(--tr-card-2) !important;
            color: var(--tr-muted) !important;
            border: 1px solid var(--tr-border) !important;
        }
        .st-key-oa_ctrl_bar button[kind*="secondary"]:hover,
        .st-key-oa_ctrl_bar [data-testid="stBaseButton-secondaryFormSubmit"]:hover,
        .st-key-oa_ctrl_bar [data-testid="stBaseButton-secondary"]:hover {
            color: var(--tr-text) !important;
            border-color: var(--tr-primary) !important;
        }
        .st-key-oa_ctrl_bar button > div,
        .st-key-oa_ctrl_bar button [data-testid="stMarkdownContainer"] {
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.3 !important;
            overflow: visible !important;
        }
        .st-key-oa_ctrl_bar button p {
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
            .st-key-oa_tabs_row [data-testid="stHorizontalBlock"] {
                max-width: 100% !important;
                overflow-x: auto !important;
                -webkit-overflow-scrolling: touch !important;
                scrollbar-width: none !important;
            }
            .st-key-oa_tabs_row [data-testid="stHorizontalBlock"]::-webkit-scrollbar {
                display: none !important;
            }
            .st-key-oa_tabs_row button {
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
            .st-key-oa_nav_bar {
                padding: 5px 8px !important;
                margin-bottom: 5px !important;
            }
            .st-key-oa_tabs_row [data-testid="stHorizontalBlock"] {
                display: grid !important;
                grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
                width: 100% !important;
                gap: 3px !important;
                padding: 3px !important;
            }
            .st-key-oa_tabs_row [data-testid="stColumn"],
            .st-key-oa_tabs_row [data-testid="stVerticalBlock"],
            .st-key-oa_tabs_row [data-testid="stElementContainer"],
            .st-key-oa_tabs_row [data-testid="stButton"],
            .st-key-oa_tabs_row button {
                width: 100% !important;
                max-width: 100% !important;
                min-width: 0 !important;
            }
            .st-key-oa_tabs_row button {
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
            .st-key-oa_tabs_row button p {
                font-size: 11px !important;
                font-weight: 800 !important;
                line-height: 1.25 !important;
            }
            .st-key-oa_ctrl_bar {
                padding: 6px 7px !important;
                margin-bottom: 3px !important;
            }
            .st-key-oa_ctrl_bar [data-testid="stVerticalBlock"] {
                gap: 4px !important;
            }
            .st-key-oa_ctrl_bar [data-testid="stElementContainer"] {
                margin: 0 !important;
            }
            .st-key-oa_ctrl_bar [data-testid="stForm"] [data-testid="stHorizontalBlock"] {
                display: grid !important;
                grid-template-columns: minmax(0, 1fr) auto auto !important;
                gap: 4px !important;
                align-items: center !important;
            }
            .st-key-oa_ctrl_bar [data-testid="stForm"] [data-testid="stColumn"] {
                width: auto !important;
                min-width: 0 !important;
                flex: none !important;
            }
            .st-key-oa_ctrl_bar [data-testid="stForm"] [data-testid="stColumn"]:first-child {
                width: 100% !important;
            }
            .st-key-oa_ctrl_bar [data-testid="stTextInputRootElement"],
            .st-key-oa_ctrl_bar [data-testid="stSelectbox"] > div,
            .st-key-oa_ctrl_bar [data-testid="stSelectbox"] div:has(> input),
            .st-key-oa_ctrl_bar [data-testid="stSelectbox"] [data-baseweb="select"],
            .st-key-oa_ctrl_bar [data-testid="stSelectbox"] [data-baseweb="select"] > div {
                min-height: 30px !important;
                height: 30px !important;
                max-height: 30px !important;
                margin: 0 !important;
            }
            .st-key-oa_ctrl_bar [data-testid="stSelectbox"] [data-baseweb="select"] > div {
                padding: 0 8px !important;
            }
            .st-key-oa_ctrl_bar [data-testid="stSelectbox"] [data-baseweb="select"] > div > div {
                min-height: 0 !important;
                height: 28px !important;
                padding: 0 !important;
                margin: 0 !important;
                display: flex !important;
                align-items: center !important;
            }
            .st-key-oa_ctrl_bar [data-testid="stSelectbox"] input {
                min-height: 0 !important;
                height: 28px !important;
                padding: 0 8px !important;
                margin: 0 !important;
                font-size: 11.2px !important;
                line-height: 1.2 !important;
            }
            .st-key-oa_ctrl_bar [data-testid="stSelectbox"] svg {
                width: 16px !important;
                height: 16px !important;
            }
            .st-key-oa_ctrl_bar [data-testid="stTextInputRootElement"] > div,
            .st-key-oa_ctrl_bar [data-baseweb="input"],
            .st-key-oa_ctrl_bar [data-baseweb="base-input"] {
                min-height: 0 !important;
                height: 100% !important;
            }
            .st-key-oa_ctrl_bar input,
            .st-key-oa_ctrl_bar [data-baseweb="select"] span {
                font-size: 11.2px !important;
                padding-top: 0 !important;
                padding-bottom: 0 !important;
                line-height: 1.2 !important;
            }
            .st-key-oa_ctrl_bar [data-testid="stFormSubmitButton"] button,
            .st-key-oa_ctrl_bar [data-testid="stButton"] button {
                display: inline-flex !important;
                align-items: center !important;
                justify-content: center !important;
                min-height: 30px !important;
                height: 30px !important;
                padding: 0 9px !important;
                width: auto !important;
                white-space: nowrap !important;
                font-size: 11px !important;
                line-height: 1.3 !important;
            }
            .st-key-oa_ctrl_bar button p {
                font-size: 11px !important;
                line-height: 1.3 !important;
                white-space: nowrap !important;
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

    missing_cols = [c for c in OWN_COLS if c not in df.columns]
    empty_eo = not missing_cols and all((df[c].fillna(0) == 0).all() for c in OWN_COLS if c.endswith("_eo"))
    if missing_cols or empty_eo:
        for op in [
            os.path.join(_ROOT_DIR, "streamlit", "fpl_ownership.csv"),
            os.path.join(LOCAL_STREAMLIT_DIR, "fpl_ownership.csv"),
        ]:
            if os.path.exists(op):
                try:
                    df_own = pd.read_csv(op)
                    if "fpl_id" in df_own.columns and "id" in df.columns:
                        for c in OWN_COLS:
                            if c in df_own.columns:
                                df[c] = df["id"].map(dict(zip(df_own["fpl_id"], df_own[c]))).fillna(0.0)
                    break
                except Exception:
                    pass
    for c in OWN_COLS:
        if c not in df.columns:
            df[c] = 0.0
    return df


@st.cache_data(ttl=120, max_entries=4)
def load_my_team(entry_id: int, _v: int = 4) -> tuple[dict | None, str | None]:
    try:
        r = api_get(f"{API_BASE}/fpl_my_team/{entry_id}", timeout=15)
        if r.ok:
            data = r.json()
            if isinstance(data, dict):
                data["fetched_at"] = datetime.now(timezone.utc).isoformat()
            return data, None
        try:
            detail = r.json().get("detail") or f"HTTP {r.status_code}"
        except Exception:
            detail = f"HTTP {r.status_code}"
        return None, detail
    except Exception as e:
        return None, str(e)


@st.cache_data(ttl=1800, max_entries=4)
def load_minileague_ownership(league_id: int, gw: int | None = None, _v: int = 2) -> tuple[dict | None, str | None]:
    try:
        params = {"gw": int(gw)} if gw else {}
        r = api_get(f"{API_BASE}/fpl_minileague_ownership/{league_id}", params=params, timeout=30)
        if r.ok:
            data = r.json()
            if isinstance(data, dict):
                data["fetched_at"] = datetime.now(timezone.utc).isoformat()
            return data, None
        try:
            detail = r.json().get("detail") or f"HTTP {r.status_code}"
        except Exception:
            detail = f"HTTP {r.status_code}"
        return None, detail
    except Exception as e:
        return None, str(e)


@st.cache_data(ttl=90, max_entries=4)
def load_gw_points(gw: int | None = None) -> tuple[int, dict[int, int]]:
    target_gw = int(gw) if gw and int(gw) > 0 else 0
    try:
        params = {"gw": target_gw} if target_gw else {}
        r = api_get(f"{API_BASE}/fpl_gw_points", params=params, timeout=10)
        if r.ok:
            data = r.json() or {}
            out_gw = int(data.get("gw") or target_gw)
            pts = {int(k): int(v) for k, v in (data.get("points") or {}).items()}
            return out_gw, pts
    except Exception:
        pass
    if target_gw:
        try:
            r = requests.get(
                f"https://fantasy.premierleague.com/api/event/{target_gw}/live/",
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=10,
            )
            if r.ok:
                data = r.json() or {}
                pts = {
                    int(el["id"]): int((el.get("stats") or {}).get("total_points") or 0)
                    for el in (data.get("elements") or [])
                    if el.get("id") is not None
                }
                return target_gw, pts
        except Exception:
            pass
    return target_gw, {}


def build_players_payload(df: pd.DataFrame, gw_pts_map: dict[int, int] | None = None) -> tuple[list[dict], bool]:
    eo_cols = ["top_1k_eo", "top_10k_eo", "top_50k_eo", "top_100k_eo", "top_250k_eo", "top_500k_eo"]
    has_global_eo = any(
        c in df.columns and float(pd.to_numeric(df[c], errors="coerce").fillna(0).sum()) > 0
        for c in eo_cols
    )
    gw_pts_lookup = gw_pts_map or {}
    players = []
    for r in df.to_dict("records"):
        pid = _safe_int(r.get("id"))
        if pid <= 0:
            continue
        players.append({
            "id": pid,
            "name": _safe_str(r.get("web_name") or r.get("full_name")),
            "full": _safe_str(r.get("full_name") or r.get("web_name")),
            "team": _safe_str(r.get("team_short_name")).upper(),
            "pos": _safe_str(r.get("element_type")).upper(),
            "ppos": _safe_str(r.get("Play Pos")),
            "cost": _safe_float(r.get("now_cost"), 0.0, 1),
            "pts": _safe_int(r.get("total_points"), 0),
            "gw_pts": int(gw_pts_lookup.get(pid, 0)),
            "all": _safe_float(r.get("selected_by_percent"), 0.0, 1),
            "t1k": _safe_float(r.get("top_1k"), 0.0, 1),
            "t10k": _safe_float(r.get("top_10k"), 0.0, 1),
            "t50k": _safe_float(r.get("top_50k"), 0.0, 1),
            "t100k": _safe_float(r.get("top_100k"), 0.0, 1),
            "t250k": _safe_float(r.get("top_250k"), 0.0, 1),
            "t500k": _safe_float(r.get("top_500k"), 0.0, 1),
            "t1k_eo": _safe_float(r.get("top_1k_eo"), 0.0, 1),
            "t10k_eo": _safe_float(r.get("top_10k_eo"), 0.0, 1),
            "t50k_eo": _safe_float(r.get("top_50k_eo"), 0.0, 1),
            "t100k_eo": _safe_float(r.get("top_100k_eo"), 0.0, 1),
            "t250k_eo": _safe_float(r.get("top_250k_eo"), 0.0, 1),
            "t500k_eo": _safe_float(r.get("top_500k_eo"), 0.0, 1),
            "yc": _safe_int(r.get("fpl_yellow_cards"), 0),
        })
    return players, has_global_eo


@st.cache_data(ttl=300, max_entries=2)
def load_fixtures_model_df() -> pd.DataFrame:
    try:
        return api_read_parquet(f"{API_BASE}/fpl_fixtures_model")
    except Exception:
        for lp in [
            os.path.join(LOCAL_STREAMLIT_DIR, "calendars", "fpl_fixtures_model.parquet"),
            os.path.join(_ROOT_DIR, "streamlit", "calendars", "fpl_fixtures_model.parquet"),
            os.path.join(_ROOT_DIR, "streamlit", "fpl_fixtures_model.parquet"),
            os.path.join(LOCAL_STREAMLIT_DIR, "fpl_fixtures_model.parquet"),
        ]:
            if os.path.exists(lp):
                try:
                    return pd.read_parquet(lp)
                except Exception:
                    pass
    return pd.DataFrame()


@st.cache_data(ttl=300, max_entries=2)
def load_pl_bookmaker_odds() -> dict[tuple[str, str], tuple[tuple[float, float], tuple[float, float]]]:
    cols = [
        "country", "league", "match_result",
        "home_team", "away_team",
        "home_xg_odds", "away_xg_odds",
        "home_cs_odds", "away_cs_odds",
    ]
    df_m = pd.DataFrame()
    for src in (
        f"{API_BASE}/team_strength_model/england_premier_league",
        os.path.join(LOCAL_STREAMLIT_DIR, "team_strength_leagues", "england_premier_league.parquet"),
    ):
        if src.startswith("/") and not os.path.exists(src):
            continue
        try:
            df_m = api_read_parquet(src, columns=cols) if src.startswith(("http://", "https://")) else pd.read_parquet(src, columns=cols)
            break
        except Exception:
            try:
                df_m = api_read_parquet(src) if src.startswith(("http://", "https://")) else pd.read_parquet(src)
                break
            except Exception:
                continue
    if df_m.empty or "home_xg_odds" not in df_m.columns or "away_xg_odds" not in df_m.columns:
        return {}
    pl = df_m[(df_m.get("country") == "England") & (df_m.get("league") == "Premier League")]
    if pl.empty:
        return {}
    name_to_code: dict[str, str] = {}
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) if "__file__" in globals() else os.getcwd()
    for tc_p in (
        os.path.join(base_dir, "team_colors.csv"),
        os.path.join(LOCAL_STREAMLIT_DIR, "team_colors.csv"),
    ):
        if os.path.exists(tc_p):
            try:
                tc_df = pd.read_csv(tc_p)
                for tr in tc_df.to_dict("records"):
                    tn = _safe_str(tr.get("team_name"))
                    ab = _safe_str(tr.get("abbr")).upper()
                    if tn and ab:
                        name_to_code[tn] = ab
                if name_to_code:
                    break
            except Exception:
                pass
    _pl_fallbacks = {
        "Arsenal": "ARS", "Aston Villa": "AVL", "Bournemouth": "BOU", "Brentford": "BRE",
        "Brighton": "BHA", "Burnley": "BUR", "Chelsea": "CHE", "Coventry": "COV",
        "Crystal Palace": "CRY", "Everton": "EVE", "Fulham": "FUL", "Hull City": "HUL",
        "Ipswich": "IPS", "Leeds": "LEE", "Leicester": "LEI", "Liverpool": "LIV",
        "Luton": "LUT", "Manchester City": "MCI", "Manchester United": "MUN",
        "Newcastle Utd": "NEW", "Nottingham": "NFO", "Sheffield Utd": "SHU",
        "Southampton": "SOU", "Sunderland": "SUN", "Tottenham": "TOT",
        "West Ham": "WHU", "Wolves": "WOL",
    }
    res_s = pl["match_result"].astype(str).str.strip().str.lower()
    unplayed = pl[pl["match_result"].isna() | res_s.isin(("", "none", "nan"))]
    out: dict[tuple[str, str], tuple[tuple[float, float], tuple[float, float]]] = {}
    for r in unplayed.to_dict("records"):
        ch = _safe_str(r.get("home_team_code")).upper()
        ca = _safe_str(r.get("away_team_code")).upper()
        if not ch:
            hn = _safe_str(r.get("home_team"))
            ch = name_to_code.get(hn) or _pl_fallbacks.get(hn, "")
        if not ca:
            an = _safe_str(r.get("away_team"))
            ca = name_to_code.get(an) or _pl_fallbacks.get(an, "")
        if not ch or not ca:
            continue
        hx = _safe_float(r.get("home_xg_odds"), 0.0)
        ax = _safe_float(r.get("away_xg_odds"), 0.0)
        if hx <= 0 or ax <= 0:
            continue
        h_xg_v = round(hx, 2)
        a_xg_v = round(ax, 2)
        hc_raw = r.get("home_cs_odds")
        ac_raw = r.get("away_cs_odds")
        h_cs_v = round(_safe_float(hc_raw), 1) if pd.notna(hc_raw) and _safe_float(hc_raw) > 0 else round(math.exp(-a_xg_v) * 100.0, 1)
        a_cs_v = round(_safe_float(ac_raw), 1) if pd.notna(ac_raw) and _safe_float(ac_raw) > 0 else round(math.exp(-h_xg_v) * 100.0, 1)
        out[(ch, ca)] = ((h_xg_v, h_cs_v), (a_xg_v, a_cs_v))
    return out


def build_fixtures_calendar_payload(
    df_fix: pd.DataFrame,
    pair_to_odds: dict[tuple[str, str], tuple[tuple[float, float], tuple[float, float]]] | None = None,
) -> dict:
    if df_fix is None or df_fix.empty or "event" not in df_fix.columns:
        return {"next_gw": 16, "max_gw": 38, "by_team": {}}

    df = df_fix.copy()
    df["event_num"] = pd.to_numeric(df["event"], errors="coerce")
    df = df[df["event_num"].notna() & (df["event_num"] > 0)].copy()
    if df.empty:
        return {"next_gw": 16, "max_gw": 38, "by_team": {}}

    df["event_num"] = df["event_num"].astype(int)
    events = sorted(df["event_num"].unique().tolist())
    max_gw = int(max(events))

    if "finished" in df.columns:
        fin_series = df["finished"].fillna(False).astype(bool)
    else:
        fin_series = pd.Series(False, index=df.index)
    df["_fin"] = fin_series

    next_gw = max_gw
    for ev in events:
        sub_fin = df.loc[df["event_num"] == ev, "_fin"]
        if not bool(sub_fin.all()):
            next_gw = int(ev)
            break

    if pair_to_odds is None:
        pair_to_odds = load_pl_bookmaker_odds()
    by_team: dict[str, list[dict]] = {}
    for r in df.to_dict("records"):
        ev = int(r["event_num"])
        fin = bool(r["_fin"])
        h_code = _safe_str(r.get("team_h_short")).upper()
        a_code = _safe_str(r.get("team_a_short")).upper()
        if not h_code or not a_code:
            continue

        m_h_xg = _safe_float(r.get("home_xg"), 0.0, 2)
        m_a_xg = _safe_float(r.get("away_xg"), 0.0, 2)
        m_h_cs = _safe_float(r.get("home_cs"), 0.0, 1)
        m_a_cs = _safe_float(r.get("away_cs"), 0.0, 1)
        m_h_xg_f = _safe_float(r.get("home_xg_fdr"), 1.0, 2)
        m_a_xg_f = _safe_float(r.get("away_xg_fdr"), 1.0, 2)
        m_h_cs_f = _safe_float(r.get("home_cs_fdr"), 1.0, 2)
        m_a_cs_f = _safe_float(r.get("away_cs_fdr"), 1.0, 2)

        odds_m = None if fin else pair_to_odds.get((h_code, a_code))
        if odds_m is not None:
            o_h_xg, o_h_cs = odds_m[0]
            o_a_xg, o_a_cs = odds_m[1]
            h_xg, h_cs = o_h_xg, o_h_cs
            a_xg, a_cs = o_a_xg, o_a_cs
            h_xg_f = round(m_h_xg_f * (o_h_xg / m_h_xg), 2) if m_h_xg > 0 else m_h_xg_f
            h_cs_f = round(m_h_cs_f * (o_h_cs / m_h_cs), 2) if m_h_cs > 0 else m_h_cs_f
            a_xg_f = round(m_a_xg_f * (o_a_xg / m_a_xg), 2) if m_a_xg > 0 else m_a_xg_f
            a_cs_f = round(m_a_cs_f * (o_a_cs / m_a_cs), 2) if m_a_cs > 0 else m_a_cs_f
            has_odds = True
        else:
            h_xg, h_cs, h_xg_f, h_cs_f = m_h_xg, m_h_cs, m_h_xg_f, m_h_cs_f
            a_xg, a_cs, a_xg_f, a_cs_f = m_a_xg, m_a_cs, m_a_xg_f, m_a_cs_f
            has_odds = False

        by_team.setdefault(h_code, []).append({
            "gw": ev,
            "opp": a_code,
            "ha": "H",
            "xg": h_xg,
            "cs": h_cs,
            "xg_fdr": h_xg_f,
            "cs_fdr": h_cs_f,
            "fin": fin,
            "has_odds": has_odds,
        })
        by_team.setdefault(a_code, []).append({
            "gw": ev,
            "opp": h_code,
            "ha": "A",
            "xg": a_xg,
            "cs": a_cs,
            "xg_fdr": a_xg_f,
            "cs_fdr": a_cs_f,
            "fin": fin,
            "has_odds": has_odds,
        })

    for code in by_team:
        by_team[code].sort(key=lambda x: (x["gw"], 0 if x["ha"] == "H" else 1, x["opp"]))

    return {
        "next_gw": int(next_gw),
        "max_gw": int(max_gw),
        "by_team": by_team,
    }


HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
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
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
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
  .bench-lbl {
    font-size: 11px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    margin-right: 2px;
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
  .pill-btn.ml-pill { max-width: 240px; overflow: hidden; text-overflow: ellipsis; }
  .bench-toolbar {
    justify-content: flex-start;
    gap: 6px;
  }
  .bench-mode-seg { margin-left: auto; }
  .club-search-row {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .seg {
    display: inline-flex;
    align-items: stretch;
    height: 29px;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 2px;
    gap: 2px;
  }
  .seg button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    text-align: center;
    line-height: 1.2;
    border: none;
    background: transparent;
    color: var(--muted);
    padding: 0 10px;
    border-radius: 6.5px;
    font-size: 11.6px;
    font-weight: 700;
    cursor: pointer;
    white-space: nowrap;
  }
  .seg button.active {
    background: var(--primary);
    color: var(--primary-fg);
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.12);
  }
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

  /* Banners & Info */
  .banner {
    padding: 9px 13px;
    border-radius: 10px;
    font-size: 12.2px;
    font-weight: 600;
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
  }
  .banner-warn { background: var(--amber-soft); color: var(--amber); border: 1px solid rgba(245,158,11,0.3); }
  .banner-info { background: var(--card); color: var(--muted); border: 1px solid var(--border); box-shadow: var(--shadow); }
  .team-hdr {
    padding: 12px 14px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }
  .team-hdr-title { font-size: 15px; font-weight: 800; }
  .team-hdr-sub { font-size: 12px; color: var(--muted); font-weight: 600; }

  /* Tables */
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
  table.tr-tbl tr.grp-head th {
    padding: 6px 10px;
    font-size: 10.5px;
    font-weight: 800;
    letter-spacing: 0.05em;
    background: var(--card-2);
    border-bottom: 1px solid var(--border);
  }
  .grp-sep { border-left: 1px solid var(--border); }
  table.tr-tbl tbody tr.p-row {
    border-bottom: 1px solid var(--border);
    cursor: pointer;
    transition: background 0.1s ease;
  }
  table.tr-tbl tbody tr.p-row:hover { background: var(--card-2); }
  table.tr-tbl tbody tr.p-row.owned-row { background: rgba(2, 132, 199, 0.045); }
  table.tr-tbl tbody tr.p-row.owned-row:hover { background: var(--card-2); }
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

  .badge {
    display: inline-flex;
    align-items: center;
    padding: 1px 6px;
    border-radius: 999px;
    font-size: 9.8px;
    font-weight: 700;
    letter-spacing: 0.02em;
  }
  .b-cap { background: var(--primary); color: var(--primary-fg); }
  .b-xi { background: var(--green-soft); color: var(--green); }
  .b-bench { background: var(--card-2); color: var(--muted); border: 1px solid var(--border); }
  .b-ml { background: var(--amber-soft); color: var(--amber); }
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

  /* Ownership bar */
  .own-wrap {
    display: flex;
    flex-direction: column;
    align-items: center;
    margin: 0 auto;
    gap: 3px;
    min-width: 96px;
  }
  .own-val { font-weight: 800; font-size: 12.5px; }
  .own-track {
    width: 94px;
    height: 6px;
    border-radius: 999px;
    background: var(--card-2);
    border: 1px solid var(--border);
    overflow: hidden;
  }
  .own-fill {
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, #0284c7, #38bdf8);
  }
  .diff-pill {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 66px;
    padding: 3px 8px;
    border-radius: 7px;
    font-size: 12px;
    font-weight: 800;
    border: 1px solid transparent;
  }
  .diff-pos { background: var(--green-soft); color: var(--green); border-color: rgba(16,185,129,0.28); }
  .diff-neg { background: var(--red-soft); color: var(--red); border-color: rgba(244,63,94,0.28); }
  .diff-neu { background: var(--card-2); color: var(--muted); border-color: var(--border); }

  /* Swap Button & Modal */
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
  .act-combo-left {
    display: flex;
    align-items: center;
    gap: 7px;
    min-width: 0;
    overflow: hidden;
  }
  .act-combo-name {
    font-weight: 700;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .act-combo-sub {
    font-size: 11px;
    color: var(--muted);
    font-weight: 600;
    white-space: nowrap;
  }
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

  /* Collapsible My Team drawer (Club Exposure & Fixture Exposure) */
  .my-team-drawer { overflow: hidden; }
  .my-team-hdr {
    padding: 8px 12px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    cursor: pointer;
    user-select: none;
    background: var(--card-2);
    font-size: 11.5px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
  }
  .my-team-hdr:hover { color: var(--text); }
  .my-team-hdr-l, .my-team-hdr-r {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }
  .my-team-title { color: var(--text); font-weight: 800; }
  .my-team-chev { font-size: 11px; color: var(--muted); line-height: 1; }
  .my-team-body {
    padding: 10px 12px;
    border-top: 1px solid var(--border);
    background: var(--card);
  }
  .my-team-cap-bar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px 16px;
    padding-bottom: 9px;
    margin-bottom: 9px;
    border-bottom: 1px dashed var(--border);
  }
  .my-team-cap-grp {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 11px;
    font-weight: 800;
    color: var(--muted);
  }
  .my-team-cap-sel {
    padding: 4px 8px;
    font-size: 11.8px;
    min-width: 155px;
    max-width: 220px;
  }
  .swap-role-row {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 7px;
  }
  .swap-role-btn {
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--text);
    border-radius: 8px;
    padding: 6px 9px;
    font-size: 11.8px;
    font-weight: 800;
    cursor: pointer;
    font-family: inherit;
    transition: border-color 0.12s ease, background 0.12s ease, color 0.12s ease;
  }
  .swap-role-btn:hover { border-color: var(--primary); color: var(--primary); }
  .swap-role-btn.is-active {
    background: var(--primary);
    border-color: var(--primary);
    color: var(--primary-fg);
  }
  .swap-role-btn.is-vc.is-active {
    background: var(--amber);
    border-color: var(--amber);
    color: #fff;
  }
  .my-team-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px;
    align-items: start;
  }
  @media (max-width: 960px) {
    .my-team-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  .my-team-col-hdr {
    font-size: 10px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    margin-bottom: 5px;
    padding: 0 2px;
  }
  .my-team-pos-list {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .my-team-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    padding: 5px 7px;
    border-radius: 8px;
    background: var(--card-2);
    border: 1px solid var(--border);
    cursor: pointer;
    width: 100%;
    text-align: left;
    color: var(--text);
    font-family: inherit;
    font-size: 12px;
    transition: border-color 0.12s ease, background 0.12s ease;
  }
  .my-team-item:hover { border-color: var(--primary); }
  .my-team-item.is-swapped {
    border-color: rgba(245, 158, 11, 0.55);
    background: var(--amber-soft);
  }
  .my-team-item-l {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    min-width: 0;
    overflow: hidden;
  }
  .my-team-item-name {
    font-weight: 700;
    font-size: 11.8px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .my-team-item-r {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    flex-shrink: 0;
    font-size: 10.8px;
    font-weight: 700;
    color: var(--muted);
  }
  .my-team-swap-ico {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 16px;
    height: 16px;
    border-radius: 4px;
    color: var(--primary);
  }
  .my-team-item.is-swapped .my-team-swap-ico { color: var(--amber); }
  .my-team-swap-ico svg { width: 11px; height: 11px; display: block; }
  @media (max-width: 640px) {
    .my-team-hdr { padding: 7px 9px; font-size: 10.5px; }
    .my-team-body { padding: 8px 9px; }
    .my-team-cap-bar { gap: 6px 10px; padding-bottom: 7px; margin-bottom: 7px; }
    .my-team-cap-grp { flex: 1 1 135px; justify-content: space-between; font-size: 10.5px; }
    .my-team-cap-sel { min-width: 0; width: 100%; flex: 1 1 auto; font-size: 11px; padding: 3.5px 6px; }
    .my-team-grid { grid-template-columns: 1fr; gap: 7px; }
    .my-team-pos-list {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 4px;
    }
    .my-team-item { padding: 4.5px 6px; }
    .my-team-item-name { font-size: 11px; }
    .my-team-item-r { font-size: 9.8px; gap: 3px; }
  }

  /* Club Exposure table */
  table.club-tbl {
    width: 100%;
    table-layout: fixed;
    font-size: 12.8px;
  }
  table.club-tbl th:first-child,
  table.club-tbl td:first-child {
    width: 195px;
  }
  table.club-tbl th, table.club-tbl td {
    padding: 7px 10px;
    font-size: 12.8px;
  }
  table.club-tbl tr.grp-head th {
    padding: 6px 10px;
    font-size: 10.8px;
  }
  table.club-tbl .p-cell {
    min-width: 0;
    gap: 8px;
  }

  /* Expandable detail rows */
  tr.det-row td {
    background: var(--card-2);
    padding: 10px 14px;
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

  .club-det-cols {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
  .club-det-box {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 8px 10px;
  }
  .club-det-hdr {
    font-size: 11px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    color: var(--muted);
    margin-bottom: 6px;
  }
  .club-chip-list {
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
  }
  .club-chip {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 3px 8px;
    border-radius: 7px;
    font-size: 11.5px;
    font-weight: 700;
    background: var(--card-2);
    border: 1px solid var(--border);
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
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    flex-wrap: wrap;
  }
  .eo-pts-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 8px 16px;
    padding: 8px 14px;
    background: var(--card-2);
    border-bottom: 1px solid var(--border);
    font-size: 12px;
  }
  .eo-pts-group {
    display: inline-flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px 18px;
  }
  .eo-pts-item {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-weight: 700;
    color: var(--muted);
  }
  .eo-pts-val { font-weight: 800; font-size: 12.8px; }
  .eo-pts-note { font-size: 11px; color: var(--muted); font-weight: 600; }
  .empty-box {
    padding: 28px 18px;
    text-align: center;
    color: var(--muted);
    font-size: 13px;
  }
  .mob-only { display: none; }
  .desk-only { display: block; }

  @media (max-width: 960px) {
    .hide-md { display: none !important; }
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 640px) {
    .hide-sm { display: none !important; }
    .mob-only { display: block; }
    .desk-only { display: none; }
    .shell { gap: 7px; padding-bottom: 10px; }
    .banner { padding: 7px 9px; font-size: 11.2px; gap: 5px; line-height: 1.35; }
    .team-hdr { padding: 8px 10px; gap: 6px; }
    .team-hdr-title { font-size: 13.5px; }
    .team-hdr-sub { font-size: 10.8px; }
    .eo-pts-bar { padding: 7px 10px; gap: 6px 10px; font-size: 11px; }
    .eo-pts-group { gap: 6px 12px; }
    .eo-pts-val { font-size: 11.8px; }
    .kpi-grid { gap: 6px; }
    .kpi-card { padding: 8px 9px; gap: 2px; }
    .kpi-lbl { font-size: 10.2px; }
    .kpi-val { font-size: 15.5px; }
    .kpi-sub { font-size: 10px; }
    .toolbar { padding: 7px 8px; gap: 5px; }
    .ctrl-group { gap: 4px; }
    .bench-lbl { display: none; }
    .pill-btn { height: auto; padding: 3.5px 7px; font-size: 10.8px; border-radius: 7px; }
    .seg { height: auto; }
    .seg button { padding: 3px 8px; font-size: 10.8px; }
    .inp, .sel { padding: 4px 8px; font-size: 11.5px; }
    .section-hdr { padding: 7px 9px; font-size: 10.5px; }
    .ctrl-group.mob-full { width: 100%; }
    .club-search-row { width: 100%; }
    .club-search-row .inp-search { flex: 1 1 0; width: auto; min-width: 0; }
    .inp-search { width: 100%; min-width: 0; }
    .p-cell { min-width: 0; gap: 5px; }
    .crest-ico { width: 17px !important; height: 17px !important; }
    .p-name { font-size: 11.4px; gap: 3px; white-space: nowrap; flex-wrap: nowrap; }
    .p-sub { font-size: 9.8px; }
    .badge { padding: 0 4px; font-size: 9.5px; }
    .own-wrap { min-width: 50px; gap: 2px; }
    .own-val { font-size: 11px; }
    .own-track { width: 48px; height: 4.5px; }
    .diff-pill { min-width: 46px; padding: 2px 5px; font-size: 10.4px; }
    table.tr-tbl th, table.tr-tbl td { padding: 5px 3px; font-size: 11px; }
    table.tr-tbl th:first-child, table.tr-tbl td:first-child { padding-left: 6px; white-space: normal; }
    table.tr-tbl th:last-child, table.tr-tbl td:last-child { padding-right: 6px; }
    table.club-tbl { table-layout: auto; }
    table.club-tbl th:first-child, table.club-tbl td:first-child { width: auto; white-space: nowrap; padding-left: 5px; }
    table.club-tbl th, table.club-tbl td { padding: 4px 2.5px; font-size: 10.6px; }
    table.club-tbl tr.grp-head th { padding: 4px 2.5px; font-size: 9.5px; }
    table.club-tbl .p-cell { min-width: 44px; gap: 3px; }
    table.club-tbl .crest-ico { width: 14px !important; height: 14px !important; }
    table.club-tbl .p-name { font-size: 10.6px; }
    .swap-btn { opacity: 0.72; width: 16px; height: 16px; border-radius: 4px; }
    .swap-btn svg { width: 10px; height: 10px; }
    .club-det-cols { grid-template-columns: 1fr; }
    .mob-grid-4 {
      display: grid !important;
      grid-template-columns: repeat(4, minmax(0, 1fr)) !important;
      width: 100% !important;
      gap: 4px !important;
    }
    .mob-grid-4 .pill-btn {
      width: 100% !important;
      text-align: center !important;
      padding: 4px 3px !important;
      font-size: 10.5px !important;
    }
    .mob-grid-5 {
      display: grid !important;
      grid-template-columns: repeat(5, minmax(0, 1fr)) !important;
      width: 100% !important;
      gap: 4px !important;
    }
    .mob-grid-5 .pill-btn {
      width: 100% !important;
      text-align: center !important;
      padding: 4px 3px !important;
      font-size: 10.5px !important;
    }
  }

  /* ── Fixture Exposure tab styles ─────────────────────────────── */
  .fix-ctrl-stack { width: 100%; display: flex; flex-direction: column; gap: 7px; }
  .fix-lbl {
    font-size: 10.5px; font-weight: 800; color: var(--muted);
    text-transform: uppercase; letter-spacing: 0.04em; white-space: nowrap;
  }
  .fix-controls-row {
    display: flex; align-items: center; justify-content: flex-start;
    gap: 7px 12px; flex-wrap: wrap; width: 100%;
  }
  .fix-grp-main,
  .fix-grp-horizon {
    display: flex; align-items: center; gap: 6px 10px; flex-wrap: wrap;
  }
  .fix-range-wrap {
    display: inline-flex; align-items: center; gap: 6px;
    background: var(--card-2); border: 1px solid var(--border);
    border-radius: 8px; padding: 3px 8px;
  }
  .fix-step {
    padding: 2px 6px; font-size: 10.5px; font-weight: 700; flex-shrink: 0;
    border-radius: 6px; border: 1px solid var(--border);
    background: var(--card); color: var(--text); cursor: pointer; line-height: 1.25;
  }
  .fix-step:hover:not(:disabled) { border-color: var(--primary); color: var(--primary); }
  .fix-step:disabled { opacity: 0.35; cursor: default; }
  .fix-range-box {
    position: relative; width: 165px; height: 20px;
    display: flex; align-items: center; touch-action: none;
  }
  .fix-range-rail {
    position: absolute; left: 0; right: 0; height: 4px;
    border-radius: 999px; background: var(--border);
  }
  .fix-range-fill {
    position: absolute; height: 4px; border-radius: 999px;
    background: var(--primary); pointer-events: none;
  }
  .fix-range-input {
    position: absolute; left: 0; top: 0; width: 100%; height: 100%;
    margin: 0; background: none; pointer-events: none;
    -webkit-appearance: none; appearance: none;
  }
  .fix-range-input::-webkit-slider-runnable-track { background: transparent; border: none; }
  .fix-range-input::-moz-range-track { background: transparent; border: none; }
  .fix-range-input::-webkit-slider-thumb {
    -webkit-appearance: none; pointer-events: auto;
    width: 14px; height: 14px; border-radius: 50%;
    background: var(--primary); border: 2px solid var(--card);
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.22); cursor: grab;
  }
  .fix-range-input::-webkit-slider-thumb:hover,
  .fix-range-input::-webkit-slider-thumb:active { box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.22); }
  .fix-range-input::-webkit-slider-thumb:active { cursor: grabbing; transform: scale(1.06); }
  .fix-range-input::-moz-range-thumb {
    pointer-events: auto; width: 14px; height: 14px; border-radius: 50%;
    background: var(--primary); border: 2px solid var(--card);
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.22); cursor: grab;
  }
  .fix-range-input::-moz-range-thumb:hover,
  .fix-range-input::-moz-range-thumb:active { box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.22); }
  .fix-range-input::-moz-range-thumb:active { cursor: grabbing; transform: scale(1.06); }
  .fix-range-val {
    font-size: 11px; font-weight: 800; color: var(--primary);
    font-variant-numeric: tabular-nums; white-space: nowrap; min-width: 74px; text-align: right;
  }

  .fix-gw-chips {
    display: flex; flex-wrap: wrap; gap: 4px; align-items: center;
    padding-top: 6px; border-top: 1px dashed var(--border);
  }
  .fix-gw-chip {
    display: inline-flex; align-items: center; gap: 2px;
    border: 1px solid var(--border); background: var(--card-2); color: var(--text);
    border-radius: 6px; padding: 2px 7px; font-size: 10.5px; font-weight: 700; cursor: pointer;
    transition: all 0.14s ease;
  }
  .fix-gw-chip:hover { border-color: var(--primary); }
  .fix-gw-chip.excluded {
    opacity: 0.45; text-decoration: line-through; background: transparent; color: var(--muted);
  }
  .fix-reset-btn {
    border: 1px dashed var(--border); background: transparent; color: var(--primary);
    border-radius: 6px; padding: 2px 7px; font-size: 10.5px; font-weight: 700; cursor: pointer;
  }
  .fix-reset-btn:hover { background: var(--primary-soft); }

  .fix-main-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.75fr) minmax(310px, 390px);
    gap: 10px;
    align-items: stretch;
  }
  @media (max-width: 1023px) {
    .fix-main-grid { grid-template-columns: 1fr; }
  }

  .fix-chart-card { display: flex; flex-direction: column; }
  .fix-chart-body { padding: 10px 12px; flex: 1; display: flex; flex-direction: column; }
  .fix-tbl-card { display: flex; flex-direction: column; }
  .fix-tbl-card .tbl-wrap { flex: 1 1 auto; display: flex; flex-direction: column; }
  @media (min-width: 1024px) {
    .fix-tbl-card table.fix-tbl { height: 100%; }
    .fix-tbl-card table.fix-tbl thead tr { height: 28px; }
  }
  .fix-quad-wrap { position: relative; width: 100%; overflow: visible; }
  .fix-quad-svg { width: 100%; height: 100%; display: block; overflow: visible; }
  .fq-node { cursor: pointer; }

  .fix-insp-card {
    margin-top: 8px; padding: 8px 10px; border-radius: 9px;
    border: 1px solid var(--border); background: var(--card-2);
  }
  .fix-insp-top {
    display: flex; align-items: center; justify-content: space-between;
    gap: 6px 10px; flex-wrap: wrap; margin-bottom: 6px;
  }
  .fix-insp-club { display: inline-flex; align-items: center; gap: 7px; font-size: 13px; font-weight: 800; }
  .fix-insp-stats { display: inline-flex; align-items: center; gap: 7px; flex-wrap: wrap; font-size: 11.5px; font-weight: 700; }
  .fix-insp-close {
    width: 22px; height: 22px; border-radius: 6px; border: 1px solid var(--border);
    background: var(--card); color: var(--muted); cursor: pointer; font-size: 14px;
    line-height: 1; display: inline-flex; align-items: center; justify-content: center;
  }
  .fix-insp-close:hover { color: var(--text); border-color: var(--primary); }
  .fix-run-pills { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 7px; }
  .fix-run-pill {
    display: inline-flex; align-items: center; gap: 4px;
    padding: 2px 6px; border-radius: 6px; font-size: 10.5px; font-weight: 700;
    border: 1px solid var(--border); background: var(--card);
  }
  .fix-run-pill.ease-hi { border-color: rgba(16, 185, 129, 0.45); background: rgba(16, 185, 129, 0.10); color: var(--green); }
  .fix-run-pill.ease-lo { border-color: rgba(244, 63, 94, 0.40); background: rgba(244, 63, 94, 0.08); color: var(--red); }

  .fix-cal-pill {
    display: inline-flex; align-items: center; justify-content: center;
    padding: 2px 6px; border-radius: 6px; font-size: 11px; font-weight: 800;
    background: var(--card); border: 1px solid var(--border); white-space: nowrap;
  }
  .fix-cal-pill.ease-hi { background: rgba(16, 185, 129, 0.13); border-color: rgba(16, 185, 129, 0.35); color: var(--green); }
  .fix-cal-pill.ease-lo { background: rgba(244, 63, 94, 0.11); border-color: rgba(244, 63, 94, 0.32); color: var(--red); }

  table.fix-tbl { table-layout: auto; }
  table.fix-tbl th, table.fix-tbl td { padding: 4.8px 6px; font-size: 11.5px; }
  table.fix-tbl th:first-child, table.fix-tbl td:first-child { padding-left: 9px; white-space: nowrap; }
  table.fix-tbl th:last-child, table.fix-tbl td:last-child { padding-right: 9px; }
  table.fix-tbl .p-cell { min-width: 0; gap: 5px; }
  table.fix-tbl .p-name { font-size: 11.5px; white-space: nowrap; }

  @media (max-width: 640px) {
    .fix-chart-body { padding: 8px 8px; }
    .fix-controls-row { gap: 6px; }
    .fix-grp-main {
      width: 100%; flex-wrap: nowrap; justify-content: space-between; gap: 5px;
    }
    .fix-grp-main .fix-lbl { display: none; }
    .fix-grp-main .seg button { padding: 3px 8px; font-size: 10.5px; }
    .fix-grp-horizon {
      width: 100%; flex-wrap: nowrap; gap: 5px;
    }
    .fix-grp-horizon .fix-lbl { display: none; }
    .fix-grp-horizon .seg button { padding: 2.5px 5.5px; font-size: 10px; }
    .fix-range-wrap {
      flex: 1; min-width: 0; width: auto; justify-content: space-between;
      padding: 2px 6px; gap: 4px;
    }
    .fix-range-wrap .fix-lbl { display: none; }
    .fix-step { padding: 1.5px 5px; font-size: 9.8px; }
    .fix-range-box { flex: 1; width: auto; min-width: 56px; }
    .fix-range-val { min-width: auto; font-size: 10px; }
    .fix-insp-card { padding: 7px 8px; }
    .fix-insp-club { font-size: 12px; }
    .fix-insp-stats { font-size: 10.8px; gap: 5px; }
    .fix-run-pill { font-size: 10px; padding: 2px 5px; }
    .fix-cal-pill { font-size: 10.2px; padding: 2px 5px; }
    .fix-gw-chip { padding: 2px 5.5px; font-size: 10px; }
    table.fix-tbl th, table.fix-tbl td { padding: 4px 3px; font-size: 10.8px; }
    table.fix-tbl .p-name { font-size: 10.8px; }
  }

  /* ── Head-to-Head tab styles ─────────────────────────────────── */
  .h2h-vs-card {
    padding: 10px 16px;
    display: grid;
    grid-template-columns: minmax(0, 380px) auto minmax(0, 380px);
    justify-content: center;
    align-items: center;
    gap: 8px 28px;
  }
  .h2h-side { min-width: 0; display: flex; flex-direction: column; gap: 2px; justify-content: center; text-align: right; align-items: flex-end; }
  .h2h-side.right { text-align: left; align-items: flex-start; }
  .h2h-side-tag {
    font-size: 10px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.04em;
    display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; min-height: 18px;
  }
  .h2h-side:not(.right) .h2h-side-tag { flex-direction: row-reverse; }
  .h2h-ft-pill {
    font-size: 9.5px; font-weight: 800; letter-spacing: 0.02em; text-transform: uppercase;
    padding: 1px 6px; border-radius: 999px;
    background: var(--card-2); border: 1px solid var(--border); color: var(--text);
    line-height: 1.3; white-space: nowrap;
  }
  .h2h-dot-you { width: 8px; height: 8px; border-radius: 999px; background: var(--primary); display: inline-block; flex-shrink: 0; }
  .h2h-dot-riv { width: 8px; height: 8px; border-radius: 999px; background: var(--amber); display: inline-block; flex-shrink: 0; }
  .h2h-side-name { font-size: 15px; font-weight: 800; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 100%; line-height: 1.25; }
  .h2h-side-info {
    display: inline-flex; align-items: center; gap: 6px; max-width: 100%; overflow: hidden;
  }
  .h2h-side:not(.right) .h2h-side-info { justify-content: flex-end; }
  .h2h-side-sub {
    font-size: 11.5px; color: var(--muted); font-weight: 600;
    display: flex; align-items: center; max-width: 100%; overflow: hidden; white-space: nowrap; line-height: 1.25; min-width: 0;
  }
  .h2h-mgr-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
  .h2h-side-stats {
    font-size: 11.5px; color: var(--muted); font-weight: 600; flex-shrink: 0;
    white-space: nowrap; line-height: 1.25;
  }
  .h2h-info-sep { color: var(--muted); opacity: 0.65; flex-shrink: 0; }
  .h2h-vs-mid { display: flex; flex-direction: column; align-items: center; gap: 3px; flex-shrink: 0; }
  .h2h-vs-badge {
    font-size: 10.5px; font-weight: 800; letter-spacing: 0.06em; color: var(--muted);
    background: var(--card-2); border: 1px solid var(--border); border-radius: 999px; padding: 2px 9px;
  }
  .h2h-pts-gap { font-size: 12px; font-weight: 800; }

  .h2h-cal-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.0fr) minmax(0, 1.08fr);
    gap: 10px;
    align-items: stretch;
  }
  @media (max-width: 1023px) {
    .h2h-cal-grid { grid-template-columns: 1fr; }
  }
  .h2h-left-col { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
  .h2h-gw-card { display: flex; flex-direction: column; }
  .h2h-pts-card { flex: 1 1 auto; }
  .h2h-club-card { display: flex; flex-direction: column; }
  .h2h-club-card .tbl-wrap { flex: 1 1 auto; display: flex; flex-direction: column; }
  @media (min-width: 1024px) {
    table.h2h-club-tbl { height: 100%; }
    table.h2h-club-tbl thead tr { height: 28px; }
    table.h2h-club-tbl tbody td { padding-top: 6px; padding-bottom: 6px; }
  }
  .h2h-gw-body { padding: 10px 12px; }
  .h2h-gw-svg { width: 100%; height: auto; display: block; overflow: visible; }
  .h2h-sub-hdr {
    display: flex; align-items: center; justify-content: space-between;
    font-size: 10.8px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.03em;
    color: var(--muted); padding: 2px 2px 3px; border-bottom: 1px dashed var(--border); margin-bottom: 4px;
  }
  .h2h-pts-wrap { position: relative; }
  .h2h-pts-tip {
    display: none;
    position: absolute;
    z-index: 35;
    pointer-events: none;
    min-width: 190px;
    max-width: 245px;
    padding: 8px 10px;
    border-radius: 9px;
    background: var(--card);
    border: 1px solid var(--border);
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.22);
    font-size: 11.2px;
    line-height: 1.38;
    color: var(--text);
  }
  .h2h-pts-tip-hdr {
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
    font-weight: 800; font-size: 11.5px; padding-bottom: 4px; margin-bottom: 4px;
    border-bottom: 1px solid var(--border);
  }
  .h2h-pts-tip-row {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    margin-top: 2px;
  }
  table.h2h-club-tbl th, table.h2h-club-tbl td { padding: 5px 4.5px; font-size: 11.6px; }
  table.h2h-club-tbl th:first-child, table.h2h-club-tbl td:first-child { width: 125px; padding-left: 8px; }
  table.h2h-club-tbl th:last-child, table.h2h-club-tbl td:last-child { padding-right: 8px; }
  table.h2h-club-tbl tr.grp-head th { padding: 5px 4.5px; font-size: 10px; }
  table.h2h-club-tbl .p-name { font-size: 11.5px; }
  table.h2h-club-tbl .fix-cal-pill { font-size: 10.6px; padding: 1.5px 5px; }
  .h2h-chips-bar {
    display: flex; align-items: center; justify-content: space-between;
    flex-wrap: wrap; gap: 6px 12px; margin-bottom: 6px; font-size: 11px;
  }
  .h2h-chip-grp { display: inline-flex; align-items: center; gap: 5px; flex-wrap: wrap; }
  .h2h-chip-pill {
    display: inline-flex; align-items: center; gap: 3px;
    padding: 1.5px 6px; border-radius: 999px; font-size: 10px; font-weight: 800;
  }
  .h2h-chip-pill.you { background: var(--primary-soft); color: var(--primary); border: 1px solid rgba(2, 132, 199, 0.30); }
  .h2h-chip-pill.riv { background: var(--amber-soft); color: var(--amber); border: 1px solid rgba(217, 119, 6, 0.30); }
  .h2h-legend { display: flex; align-items: center; gap: 12px; font-size: 11px; font-weight: 700; color: var(--muted); flex-wrap: wrap; }
  .h2h-leg-item { display: inline-flex; align-items: center; gap: 5px; }

  table.tr-tbl tbody tr.p-row.h2h-you-row { background: rgba(2, 132, 199, 0.055); }
  table.tr-tbl tbody tr.p-row.h2h-riv-row { background: rgba(217, 119, 6, 0.06); }
  table.tr-tbl tbody tr.p-row.h2h-sh-row { background: transparent; }
  table.tr-tbl tbody tr.p-row.h2h-you-row:hover,
  table.tr-tbl tbody tr.p-row.h2h-riv-row:hover { background: var(--card-2); }

  .h2h-tbl-split {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
    padding: 8px 10px;
    align-items: start;
  }
  .h2h-tbl-pane {
    border: 1px solid var(--border);
    border-radius: 9px;
    overflow: hidden;
  }
  table.h2h-tbl { table-layout: auto; }
  table.h2h-tbl th, table.h2h-tbl td { padding: 4.5px 6px; font-size: 11.8px; }
  table.h2h-tbl th:first-child, table.h2h-tbl td:first-child { padding-left: 8px; }
  table.h2h-tbl th:last-child, table.h2h-tbl td:last-child { padding-right: 8px; }
  table.h2h-tbl .p-cell { min-width: 0; gap: 6px; }
  table.h2h-tbl .p-name { font-size: 11.8px; white-space: nowrap; }
  table.h2h-tbl .p-sub { font-size: 10px; white-space: nowrap; }
  table.h2h-tbl .own-wrap { min-width: 58px; gap: 2px; }
  table.h2h-tbl .own-val { font-size: 11.5px; }
  table.h2h-tbl .own-track { width: 54px; height: 4.5px; }

  .h2h-pitch-wrap { padding: 10px 12px; display: flex; flex-direction: column; gap: 10px; }
  .h2h-pitch-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
    align-items: start;
  }
  @media (max-width: 820px) {
    .h2h-pitch-grid { grid-template-columns: 1fr; }
    .h2h-pitch-wrap { padding: 8px 8px; }
  }
  .h2h-pitch-col { display: flex; flex-direction: column; gap: 7px; min-width: 0; }
  .h2h-pitch-hdr {
    display: flex; align-items: center; justify-content: space-between;
    font-size: 12px; font-weight: 800; padding: 0 2px;
  }
  .h2h-pitch {
    position: relative;
    border-radius: 12px;
    border: 1px solid rgba(16, 185, 129, 0.32);
    background: rgba(16, 185, 129, 0.08);
    padding: 26px 10px;
    min-height: 510px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 20px;
    overflow: hidden;
  }
  .h2h-pitch-bg {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
    z-index: 0;
  }
  .h2h-pitch-row {
    display: flex;
    justify-content: center;
    gap: 10px;
    flex-wrap: nowrap;
    position: relative;
    z-index: 1;
  }
  .h2h-ptile {
    flex: 1 1 0;
    max-width: 106px;
    min-width: 0;
    border-radius: 8px;
    background: var(--card);
    border: 1.5px solid var(--border);
    padding: 8px 6px 9px;
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
    gap: 4px;
    box-shadow: 0 1px 4px rgba(15, 23, 42, 0.08);
    position: relative;
  }
  .h2h-pitch .h2h-ptile {
    max-width: 138px;
    min-height: 92px;
    padding: 10px 8px 11px;
    gap: 5px;
    justify-content: center;
    border-radius: 10px;
  }
  .h2h-ptile.is-diff-you { border-color: var(--primary); background: rgba(2, 132, 199, 0.10); }
  .h2h-ptile.is-diff-riv { border-color: var(--amber); background: rgba(217, 119, 6, 0.11); }
  .h2h-ptile-top { position: relative; display: flex; align-items: center; justify-content: center; min-height: 20px; }
  .h2h-pitch .h2h-ptile-top { min-height: 26px; }
  .h2h-pcap {
    position: absolute; top: -3px; right: -11px;
    font-size: 9.5px; font-weight: 800; padding: 0 3.5px; border-radius: 999px;
    background: var(--primary); color: var(--primary-fg); line-height: 1.35;
  }
  .h2h-pitch .h2h-pcap {
    font-size: 9.5px; padding: 0.5px 4.5px; top: -4px; right: -13px;
  }
  .h2h-ptile.is-diff-riv .h2h-pcap { background: var(--amber); }
  .h2h-pname {
    font-size: 10.6px; font-weight: 800; white-space: nowrap;
    overflow: hidden; text-overflow: ellipsis; max-width: 100%; line-height: 1.15;
  }
  .h2h-pitch .h2h-pname { font-size: 12.2px; }
  .h2h-pmeta { font-size: 9.5px; font-weight: 700; color: var(--muted); white-space: nowrap; line-height: 1.15; }
  .h2h-pitch .h2h-pmeta { font-size: 10.6px; }
  .h2h-bench-strip {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 5px;
    padding: 6px;
    border-radius: 9px;
    background: var(--card-2);
    border: 1px solid var(--border);
  }
  .h2h-bench-strip .h2h-ptile { max-width: none; }

  @media (max-width: 640px) {
    .h2h-vs-card {
      grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
      justify-content: stretch;
      padding: 8px 9px;
      gap: 6px;
    }
    .h2h-side { text-align: left; align-items: flex-start; }
    .h2h-side.right { text-align: right; align-items: flex-end; }
    .h2h-side:not(.right) .h2h-side-tag { flex-direction: row; }
    .h2h-side-info { display: flex; flex-direction: column; gap: 1px; width: 100%; align-items: flex-start; }
    .h2h-side:not(.right) .h2h-side-info { justify-content: flex-start; }
    .h2h-side.right .h2h-side-info { align-items: flex-end; }
    .h2h-side.right .h2h-side-sub { justify-content: flex-end; }
    .h2h-vs-mid { flex-direction: column; align-items: center; gap: 2px; }
    .h2h-side-name { font-size: 12px; }
    .h2h-side-sub { font-size: 10.2px; }
    .h2h-side-stats { font-size: 10px; max-width: 100%; overflow: hidden; text-overflow: ellipsis; }
    .h2h-ft-pill { font-size: 9.5px; padding: 0.5px 5px; }
    .h2h-vs-badge { font-size: 9.5px; padding: 1.5px 7px; }
    .h2h-pts-gap { font-size: 10.5px; }
    .h2h-gw-body { padding: 8px 8px; }
    .h2h-pts-tip { min-width: 168px; max-width: 215px; padding: 6px 8px; font-size: 10.5px; }
    .h2h-seg-mob {
      display: grid !important;
      grid-template-columns: repeat(3, minmax(0, 1fr)) !important;
      width: 100% !important;
    }
    .h2h-seg-mob button { padding: 3px 4px !important; font-size: 10.5px !important; text-align: center; }
    table.h2h-tbl th, table.h2h-tbl td { padding: 4px 2.5px; font-size: 10.4px; }
    table.h2h-tbl th:first-child, table.h2h-tbl td:first-child { padding-left: 5px; }
    table.h2h-tbl th:last-child, table.h2h-tbl td:last-child { padding-right: 5px; }
    table.h2h-tbl .crest-ico { width: 15px !important; height: 15px !important; }
    table.h2h-tbl .p-cell { gap: 4px; }
    table.h2h-tbl .p-name { font-size: 10.5px; }
    table.h2h-tbl .p-sub { font-size: 9.2px; }
    table.h2h-tbl .own-wrap { min-width: 40px; gap: 2px; }
    table.h2h-tbl .own-val { font-size: 10.2px; }
    table.h2h-tbl .own-track { width: 38px; height: 4px; }
    table.h2h-tbl .fix-cal-pill { font-size: 9.6px; padding: 1.5px 4px; }
    .h2h-pitch { min-height: 430px; padding: 20px 4px; gap: 14px; }
    .h2h-pitch-row { gap: 5px; }
    .h2h-pitch-row.is-five { gap: 3px; }
    .h2h-ptile { padding: 6px 4px 7px; gap: 3px; }
    .h2h-pitch .h2h-ptile { max-width: 96px; min-height: 76px; padding: 7px 4px 8px; gap: 3px; }
    .h2h-pitch-row.is-five .h2h-ptile { padding: 6px 2px 7px; border-radius: 8px; }
    .h2h-pitch .h2h-ptile-top { min-height: 20px; }
    .h2h-pname { font-size: 9.8px; }
    .h2h-pitch .h2h-pname { font-size: 10.2px; }
    .h2h-pitch-row.is-five .h2h-pname {
      font-size: 9.2px; letter-spacing: -0.025em; line-height: 1.12;
      white-space: normal; overflow-wrap: break-word; hyphens: auto;
      display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
    }
    .h2h-pmeta { font-size: 9.5px; }
    .h2h-pitch-row.is-five .h2h-pmeta { font-size: 8.8px; letter-spacing: -0.02em; }
    .h2h-pitch .h2h-pmeta { font-size: 9.5px; }
    .mob-inline { display: inline !important; }
  }
  .mob-inline { display: none; }
</style>
</head>
<body>
  <div id="app" class="shell"></div>
  <div id="swap-modal" class="swap-modal"></div>
  <script>
    const DATA = __DATA_JSON__;
    const TAB = DATA.tab || "players";
    const PLAYERS = DATA.players || [];
    const TEAMS = DATA.teams || {};
    const HAS_GLOBAL_EO = Boolean(DATA.has_global_eo);
    const MY_TEAM = DATA.my_team || null;
    const MY_TEAM_ERR = DATA.my_team_error || null;
    const MINILEAGUE = DATA.minileague || null;
    const MINILEAGUE_ERR = DATA.minileague_error || null;
    const FIX_CAL = DATA.fixtures_cal || { next_gw: 16, max_gw: 38, by_team: {} };
    const RIVAL_TEAM = DATA.rival_team || null;
    const RIVAL_TEAM_ERR = DATA.rival_team_error || null;

    const PMAP = {};
    PLAYERS.forEach(p => { PMAP[p.id] = p; });

    const BENCH_DEFS = [
      { key: "t1k", eoKey: "t1k_eo", label: "Top 1k", short: "1k" },
      { key: "t10k", eoKey: "t10k_eo", label: "Top 10k", short: "10k" },
      { key: "t50k", eoKey: "t50k_eo", label: "Top 50k", short: "50k" },
      { key: "t100k", eoKey: "t100k_eo", label: "Top 100k", short: "100k" },
      { key: "t250k", eoKey: "t250k_eo", label: "Top 250k", short: "250k" },
      { key: "t500k", eoKey: "t500k_eo", label: "Top 500k", short: "500k" },
      { key: "all", eoKey: null, label: "All", short: "All" },
    ];

    const STORE_KEY = "fpl_ownership_analysis_ui_v6";
    const DEF_FIX_START = Math.max(1, Number(FIX_CAL.next_gw || 16));
    const DEF_FIX_MAX = Math.max(DEF_FIX_START, Number(FIX_CAL.max_gw || 38));
    const ui = {
      isLight: true,
      themeSig: "",
      bench: MINILEAGUE ? "ml" : "t10k",
      mode: "squad",       // squad | eo
      filter: "relevant",  // relevant | squad | threats | diffs
      pos: "ALL",
      club: "ALL",
      search: "",
      sortCol: "bench",
      sortAsc: false,
      limit: 80,
      expandedId: null,
      clubScope: "both",   // mobile club view: both (Atk & Def) | total
      clubSortCol: "tot_delta",
      clubSortAsc: false,
      expandedClub: null,
      lastMlKey: MINILEAGUE ? `${MINILEAGUE.league_id}:${MINILEAGUE.gw}` : "",
      squadDrawerOpen: false,
      fixGroup: "atk",     // atk | def
      fixMetric: "abs",    // abs | fdr
      fixStartGw: DEF_FIX_START,
      fixEndGw: Math.min(DEF_FIX_MAX, DEF_FIX_START + 5),
      fixExcludedGws: [],
      fixSelectedClub: null,
      fixSortCol: "cal",
      fixSortAsc: false,
      fixExpandedClub: null,
      h2hView: "pitch",       // pitch | table
      h2hFilter: "all",       // all | diffs | shared
      h2hPos: "ALL",          // ALL | GK | DEF | MID | FW
      h2hGwMode: "both",      // both | atk | def
      h2hClubMobGrp: "atk",   // atk | def (mobile club calendar view)
      h2hPtsMode: "gap",      // gap | gw
      h2hSortCol: "bench",
      h2hSortAsc: false,
      h2hClubSortCol: "att_cal",
      h2hClubSortAsc: false,
      h2hExpandedClub: null,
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

    (function loadUi() {
      const store = getStore();
      if (!store) return;
      try {
        const raw = store.getItem(STORE_KEY);
        if (!raw) return;
        const s = JSON.parse(raw);
        if (!s || typeof s !== "object") return;
        if (s.bench) ui.bench = s.bench;
        if (s.mode === "eo" || s.mode === "squad") ui.mode = s.mode;
        if (s.filter) ui.filter = s.filter;
        if (s.pos) ui.pos = s.pos;
        if (s.club) ui.club = s.club;
        if (typeof s.search === "string") ui.search = s.search;
        if (Number.isFinite(Number(s.limit)) && Number(s.limit) >= 60) ui.limit = Number(s.limit);
        if (s.expandedClub === null || typeof s.expandedClub === "string") ui.expandedClub = s.expandedClub;
        if (s.fixExpandedClub === null || typeof s.fixExpandedClub === "string") ui.fixExpandedClub = s.fixExpandedClub;
        if (s.h2hExpandedClub === null || typeof s.h2hExpandedClub === "string") ui.h2hExpandedClub = s.h2hExpandedClub;
        if (s.sortCol) ui.sortCol = s.sortCol;
        if (typeof s.sortAsc === "boolean") ui.sortAsc = s.sortAsc;
        if (s.clubScope) ui.clubScope = s.clubScope;
        if (s.clubSortCol) ui.clubSortCol = s.clubSortCol;
        if (typeof s.clubSortAsc === "boolean") ui.clubSortAsc = s.clubSortAsc;
        if (s.fixGroup === "atk" || s.fixGroup === "def") ui.fixGroup = s.fixGroup;
        if (s.fixMetric === "abs" || s.fixMetric === "fdr") ui.fixMetric = s.fixMetric;
        if (Number.isInteger(s.fixStartGw)) ui.fixStartGw = Math.max(DEF_FIX_START, Math.min(DEF_FIX_MAX, s.fixStartGw));
        if (Number.isInteger(s.fixEndGw)) ui.fixEndGw = Math.max(ui.fixStartGw, Math.min(DEF_FIX_MAX, s.fixEndGw));
        if (Array.isArray(s.fixExcludedGws)) {
          ui.fixExcludedGws = s.fixExcludedGws.map(n => parseInt(n, 10)).filter(n => Number.isInteger(n) && n >= DEF_FIX_START && n <= DEF_FIX_MAX);
        }
        if (s.fixSortCol) ui.fixSortCol = s.fixSortCol;
        if (typeof s.fixSortAsc === "boolean") ui.fixSortAsc = s.fixSortAsc;
        if (s.h2hView === "table" || s.h2hView === "pitch") ui.h2hView = s.h2hView;
        if (s.h2hFilter === "diffs" || s.h2hFilter === "shared" || s.h2hFilter === "all") ui.h2hFilter = s.h2hFilter;
        if (s.h2hPos) ui.h2hPos = s.h2hPos;
        if (s.h2hGwMode === "both" || s.h2hGwMode === "atk" || s.h2hGwMode === "def") ui.h2hGwMode = s.h2hGwMode;
        if (s.h2hClubMobGrp === "atk" || s.h2hClubMobGrp === "def") ui.h2hClubMobGrp = s.h2hClubMobGrp;
        if (s.h2hPtsMode === "gap" || s.h2hPtsMode === "gw") ui.h2hPtsMode = s.h2hPtsMode;
        if (s.h2hSortCol) ui.h2hSortCol = s.h2hSortCol;
        if (typeof s.h2hSortAsc === "boolean") ui.h2hSortAsc = s.h2hSortAsc;
        if (s.h2hClubSortCol) ui.h2hClubSortCol = (s.h2hClubSortCol === "cal" ? "att_cal" : s.h2hClubSortCol);
        if (typeof s.h2hClubSortAsc === "boolean") ui.h2hClubSortAsc = s.h2hClubSortAsc;
        if (MINILEAGUE && s.lastMlKey !== `${MINILEAGUE.league_id}:${MINILEAGUE.gw}`) {
          ui.bench = "ml";
          ui.lastMlKey = `${MINILEAGUE.league_id}:${MINILEAGUE.gw}`;
        }
        if (ui.bench === "ml" && !MINILEAGUE) ui.bench = "t10k";
      } catch (_) {}
    })();

    function saveUi() {
      const store = getStore();
      if (!store) return;
      try {
        store.setItem(STORE_KEY, JSON.stringify({
          bench: ui.bench,
          mode: ui.mode,
          filter: ui.filter,
          pos: ui.pos,
          club: ui.club,
          search: ui.search,
          limit: ui.limit,
          expandedClub: ui.expandedClub,
          fixExpandedClub: ui.fixExpandedClub,
          h2hExpandedClub: ui.h2hExpandedClub,
          sortCol: ui.sortCol,
          sortAsc: ui.sortAsc,
          clubScope: ui.clubScope,
          clubSortCol: ui.clubSortCol,
          clubSortAsc: ui.clubSortAsc,
          lastMlKey: ui.lastMlKey,
          fixGroup: ui.fixGroup,
          fixMetric: ui.fixMetric,
          fixStartGw: ui.fixStartGw,
          fixEndGw: ui.fixEndGw,
          fixExcludedGws: ui.fixExcludedGws,
          fixSortCol: ui.fixSortCol,
          fixSortAsc: ui.fixSortAsc,
          h2hView: ui.h2hView,
          h2hFilter: ui.h2hFilter,
          h2hPos: ui.h2hPos,
          h2hGwMode: ui.h2hGwMode,
          h2hClubMobGrp: ui.h2hClubMobGrp,
          h2hPtsMode: ui.h2hPtsMode,
          h2hSortCol: ui.h2hSortCol,
          h2hSortAsc: ui.h2hSortAsc,
          h2hClubSortCol: ui.h2hClubSortCol,
          h2hClubSortAsc: ui.h2hClubSortAsc,
        }));
      } catch (_) {}
    }

    function esc(s) {
      return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }
    const NEXT_GW = Number(DATA.next_gw || 16);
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
    function fmtNum(n) { return Math.round(Number(n || 0)).toLocaleString("en-US"); }
    function fmtCompactRank(n) {
      const v = Number(n || 0);
      if (v >= 1000000) return (v / 1000000).toFixed(1).replace(/\.0$/, "") + "M";
      if (v >= 1000) return Math.round(v / 1000) + "k";
      return String(Math.round(v));
    }
    function fmtSignedPct(v, dp = 1) {
      const n = Number(v || 0);
      return (n > 0 ? "+" : (n < 0 ? "-" : "")) + Math.abs(n).toFixed(dp) + "%";
    }
    function fmtSignedDec(v, dp = 2) {
      const n = Number(v || 0);
      if (Math.abs(n) < 0.005) return "0.00";
      return (n > 0 ? "+" : "-") + Math.abs(n).toFixed(dp);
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
    function flagHTML(code, name, w = 16) {
      const c = String(code || "").trim().toUpperCase();
      if (!c) return "";
      const slug = _FPL_FLAG_SLUGS[c] || c.toLowerCase();
      const h = Math.round(w * 0.72);
      const title = esc(name || c);
      return `<img src="https://flagcdn.com/w40/${slug}.png" srcset="https://flagcdn.com/w80/${slug}.png 2x" width="${w}" height="${h}" alt="${title}" title="${title}" style="object-fit:cover;vertical-align:-2px;border-radius:2px;box-shadow:0 0 0 1px rgba(15,23,42,0.12);margin-right:6px;flex-shrink:0;" onerror="this.style.display='none'" />`;
    }

    // Build My Team lookup maps with persistent swap + Captain/VC overrides
    function swapKeys(mt) {
      const suffix = `${mt.entry_id}_gw${mt.picks_gw}`;
      return {
        store: `tr_swaps_v1_${suffix}`,
        nonce: `tr_swaps_nonce_${suffix}`,
        cap: `oa_cap_v1_${suffix}`,
      };
    }
    function getSquadSwaps(mt) {
      if (!mt) return {};
      const keys = swapKeys(mt);
      try {
        const srvNonce = Number(DATA.clear_swaps_nonce || 0);
        const seenNonce = Number(localStorage.getItem(keys.nonce) || "0");
        if (srvNonce > seenNonce) {
          localStorage.removeItem(keys.store);
          localStorage.removeItem(keys.cap);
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
        if (Object.keys(swaps).length) localStorage.setItem(keys.store, JSON.stringify(swaps));
        else localStorage.removeItem(keys.store);
      } catch (_) {}
      rebuildPickMaps();
    }
    function getCapOverride(mt) {
      if (!mt) return {};
      const keys = swapKeys(mt);
      try {
        const raw = localStorage.getItem(keys.cap);
        const obj = raw ? JSON.parse(raw) : {};
        return (obj && typeof obj === "object") ? obj : {};
      } catch (_) {
        return {};
      }
    }
    function saveCapOverride(mt, role, playerId) {
      if (!mt || !playerId) return;
      const keys = swapKeys(mt);
      const ov = getCapOverride(mt);
      const pid = Number(playerId);
      const curCapEntry = Object.values(livePickMap).find(pk => pk && pk.is_captain);
      const curVcEntry = Object.values(livePickMap).find(pk => pk && pk.is_vice_captain);
      const curCapId = curCapEntry ? Number(curCapEntry.element) : null;
      const curVcId = curVcEntry ? Number(curVcEntry.element) : null;

      if (role === "cap") {
        ov.cap = pid;
        if (curVcId === pid && curCapId && curCapId !== pid) ov.vc = curCapId;
        else if (ov.vc === pid) delete ov.vc;
      } else if (role === "vc") {
        ov.vc = pid;
        if (curCapId === pid && curVcId && curVcId !== pid) ov.cap = curVcId;
        else if (ov.cap === pid) delete ov.cap;
      }
      try {
        if (ov.cap || ov.vc) localStorage.setItem(keys.cap, JSON.stringify(ov));
        else localStorage.removeItem(keys.cap);
      } catch (_) {}
      rebuildPickMaps();
    }
    function clearSquadSwaps(mt) {
      if (!mt) return;
      const keys = swapKeys(mt);
      try {
        localStorage.removeItem(keys.store);
        localStorage.removeItem(keys.cap);
      } catch (_) {}
      rebuildPickMaps();
    }

    let squadPickMap = {};
    let livePickMap = {};
    let origIdByCurId = {};
    let swappedOrigSet = new Set();
    let hasCapOverride = false;
    let hasTeam = false;

    function rebuildPickMaps() {
      squadPickMap = {};
      livePickMap = {};
      origIdByCurId = {};
      swappedOrigSet = new Set();
      hasCapOverride = false;
      if (!MY_TEAM) {
        hasTeam = false;
        return;
      }
      const swaps = getSquadSwaps(MY_TEAM);
      let origCapId = null;
      let origVcId = null;
      let origCapMult = 2;

      (MY_TEAM.picks || []).forEach(pk => {
        const origId = Number(pk.element);
        const repId = swaps[String(origId)];
        const curId = (repId && PMAP[repId]) ? Number(repId) : origId;
        squadPickMap[curId] = { ...pk, element: curId };
        origIdByCurId[curId] = origId;
        if (curId !== origId) swappedOrigSet.add(origId);
      });
      (MY_TEAM.live_picks || MY_TEAM.picks || []).forEach(pk => {
        const origId = Number(pk.element);
        const repId = swaps[String(origId)];
        const curId = (repId && PMAP[repId]) ? Number(repId) : origId;
        const copy = { ...pk, element: curId };
        livePickMap[curId] = copy;
        if (!origIdByCurId[curId]) origIdByCurId[curId] = origId;
        if (copy.is_captain) {
          origCapId = curId;
          if (Number(copy.multiplier || 0) >= 3) origCapMult = 3;
        }
        if (copy.is_vice_captain) origVcId = curId;
      });

      const capOv = getCapOverride(MY_TEAM);
      if (capOv.cap && livePickMap[capOv.cap]) {
        const newCapId = Number(capOv.cap);
        Object.values(livePickMap).forEach(pk => {
          if (pk.is_captain && Number(pk.element) !== newCapId) {
            pk.is_captain = false;
            if (Number(pk.multiplier || 0) >= 2) pk.multiplier = 1;
          }
        });
        Object.values(squadPickMap).forEach(pk => {
          if (pk.is_captain && Number(pk.element) !== newCapId) pk.is_captain = false;
        });
        livePickMap[newCapId].is_captain = true;
        livePickMap[newCapId].is_vice_captain = false;
        livePickMap[newCapId].multiplier = origCapMult;
        if (squadPickMap[newCapId]) {
          squadPickMap[newCapId].is_captain = true;
          squadPickMap[newCapId].is_vice_captain = false;
        }
        if (newCapId !== origCapId) hasCapOverride = true;
      }
      if (capOv.vc && livePickMap[capOv.vc]) {
        const newVcId = Number(capOv.vc);
        if (!livePickMap[newVcId].is_captain) {
          Object.values(livePickMap).forEach(pk => {
            if (Number(pk.element) !== newVcId) pk.is_vice_captain = false;
          });
          Object.values(squadPickMap).forEach(pk => {
            if (Number(pk.element) !== newVcId) pk.is_vice_captain = false;
          });
          livePickMap[newVcId].is_vice_captain = true;
          if (squadPickMap[newVcId]) squadPickMap[newVcId].is_vice_captain = true;
          if (newVcId !== origVcId) hasCapOverride = true;
        }
      }
      hasTeam = Object.keys(squadPickMap).length > 0;
    }
    rebuildPickMaps();

    let rivalSquadMap = {};
    let rivalLiveMap = {};
    let hasRival = false;
    (function buildRivalMaps() {
      rivalSquadMap = {};
      rivalLiveMap = {};
      if (!RIVAL_TEAM) {
        hasRival = false;
        return;
      }
      (RIVAL_TEAM.picks || []).forEach(pk => {
        const pid = Number(pk.element);
        if (pid > 0) rivalSquadMap[pid] = { ...pk, element: pid };
      });
      (RIVAL_TEAM.live_picks || RIVAL_TEAM.picks || []).forEach(pk => {
        const pid = Number(pk.element);
        if (pid > 0) rivalLiveMap[pid] = { ...pk, element: pid };
      });
      hasRival = Object.keys(rivalSquadMap).length > 0;
    })();

    function rivalPctFor(pid) {
      if (!hasRival) return 0;
      if (ui.mode === "eo") {
        const lp = rivalLiveMap[pid];
        return lp ? Number(lp.multiplier || 0) * 100.0 : 0.0;
      }
      return rivalSquadMap[pid] ? 100.0 : 0.0;
    }

    function pickMapBadgeHtml(pid, sqMap, lvMap, hasFlag) {
      if (!hasFlag) return "";
      const sq = sqMap[pid];
      const lv = lvMap[pid];
      if (!sq && !lv) return "";
      const parts = [];
      if (lv && lv.is_captain) parts.push(`<span class="badge b-cap">${Number(lv.multiplier) >= 3 ? "TC" : "C"}</span>`);
      else if (lv && lv.is_vice_captain) parts.push(`<span class="badge b-bench">VC</span>`);
      if (sq) {
        parts.push(sq.position <= 11 ? `<span class="badge b-xi">XI</span>` : `<span class="badge b-bench">B</span>`);
      } else if (lv) {
        parts.push(`<span class="badge b-ml">FH</span>`);
      }
      return parts.join(" ");
    }

    function rivalBadgeHtml(pid) {
      return pickMapBadgeHtml(pid, rivalSquadMap, rivalLiveMap, hasRival);
    }

    function myPctFor(pid) {
      if (!hasTeam) return 0;
      if (ui.mode === "eo") {
        const lp = livePickMap[pid];
        return lp ? Number(lp.multiplier || 0) * 100.0 : 0.0;
      }
      return squadPickMap[pid] ? 100.0 : 0.0;
    }

    function benchMeta() {
      if (ui.bench === "ml" && MINILEAGUE) {
        return {
          key: "ml",
          label: MINILEAGUE.league_name || `League ${MINILEAGUE.league_id}`,
          short: "Mini-League",
          isMl: true,
          eoAvailable: true,
        };
      }
      const def = BENCH_DEFS.find(b => b.key === ui.bench) || BENCH_DEFS[1];
      return {
        ...def,
        isMl: false,
        eoAvailable: Boolean(def.eoKey && HAS_GLOBAL_EO),
      };
    }

    function benchPctFor(p, meta = benchMeta()) {
      if (meta.isMl) {
        const rec = MINILEAGUE && MINILEAGUE.players ? MINILEAGUE.players[String(p.id)] : null;
        if (!rec) return 0.0;
        return ui.mode === "eo" ? Number(rec[1] || 0) : Number(rec[0] || 0);
      }
      if (ui.mode === "eo" && meta.eoKey && HAS_GLOBAL_EO) {
        return Number(p[meta.eoKey] || 0);
      }
      return Number(p[meta.key] || 0);
    }

    function mlStatsFor(pid) {
      if (!MINILEAGUE || !MINILEAGUE.players) return null;
      const rec = MINILEAGUE.players[String(pid)];
      if (!rec) return [0, 0, 0];
      return rec;
    }

    function computeKpis(meta) {
      if (!hasTeam) return null;
      const effectiveMode = (ui.mode === "eo" && meta.eoAvailable) ? "eo" : "squad";
      const myEntries = [];
      let sumBench = 0;
      let sharedSum = 0;
      let myTotalUnits = 0;

      const sourceMap = effectiveMode === "eo" ? livePickMap : squadPickMap;
      Object.entries(sourceMap).forEach(([pidStr, pk]) => {
        const pid = Number(pidStr);
        const p = PMAP[pid];
        if (!p) return;
        const unit = effectiveMode === "eo" ? Number(pk.multiplier || 0) : 1;
        const bp = (meta.isMl
          ? Number(((MINILEAGUE.players || {})[pidStr] || [0, 0])[effectiveMode === "eo" ? 1 : 0] || 0)
          : Number((effectiveMode === "eo" && meta.eoKey && HAS_GLOBAL_EO) ? p[meta.eoKey] : p[meta.key]) || 0);
        if (unit > 0) {
          myTotalUnits += unit;
          sharedSum += Math.min(unit, bp / 100.0);
          sumBench += bp * unit;
          myEntries.push({ p, bp, unit, isCap: Boolean(pk.is_captain) });
        }
      });

      const denom = effectiveMode === "eo" ? Math.max(myTotalUnits, 12) : 15;
      const overlapPct = denom > 0 ? Math.min(100, (sharedSum / denom) * 100.0) : 0;
      const avgOwn = myTotalUnits > 0 ? (sumBench / myTotalUnits) : 0;

      // Differential: lowest benchmark ownership among your owned picks (prefer XI/highest cost on ties)
      const ownedFull = Object.keys(squadPickMap).map(idStr => {
        const pid = Number(idStr);
        const p = PMAP[pid];
        if (!p) return null;
        return { p, bp: benchPctFor(p, meta), posOrd: Number(squadPickMap[pid]?.position || 99) };
      }).filter(Boolean);
      ownedFull.sort((a, b) => (a.bp - b.bp) || (a.posOrd - b.posOrd) || (b.p.cost - a.p.cost));
      const topDiff = ownedFull[0] || null;

      // Threat: highest benchmark ownership among players NOT in your squad
      const unowned = PLAYERS
        .filter(p => !squadPickMap[p.id])
        .map(p => ({ p, bp: benchPctFor(p, meta) }))
        .sort((a, b) => (b.bp - a.bp) || (b.p.cost - a.p.cost));
      const topThreat = unowned[0] || null;

      return {
        effectiveMode,
        overlapPct,
        sharedPicks: sharedSum,
        denom,
        avgOwn,
        topDiff,
        topThreat,
      };
    }

    function renderToolbarHtml(meta) {
      const mlPill = MINILEAGUE ? `
        <button type="button" class="pill-btn ml-pill ${ui.bench === "ml" ? "active" : ""}" data-bench="ml" title="${esc(MINILEAGUE.league_name)} · Top ${MINILEAGUE.sample_size} managers">
          ${esc(MINILEAGUE.league_name)} (${MINILEAGUE.capped_100 ? "Top 100" : MINILEAGUE.sample_size})
        </button>
      ` : "";

      const benchButtons = BENCH_DEFS.map(b => `
        <button type="button" class="pill-btn ${ui.bench === b.key ? "active" : ""}" data-bench="${b.key}">${b.label}</button>
      `).join("");

      const eoNote = (ui.mode === "eo" && !meta.eoAvailable)
        ? `<div class="banner banner-warn">EO% is live for any Mini-League right now; global tier EO% (${esc(meta.label)}) will activate automatically after the next ownership sync (currently displaying Squad%).</div>`
        : "";

      const mlWarn = MINILEAGUE_ERR
        ? `<div class="banner banner-warn">Mini-league error: ${esc(MINILEAGUE_ERR)}</div>`
        : "";

      const teamWarn = MY_TEAM_ERR
        ? `<div class="banner banner-warn">${esc(MY_TEAM_ERR)}</div>`
        : "";

      const fhBanner = (MY_TEAM && MY_TEAM.free_hit_active)
        ? `<div class="banner banner-warn"><span class="badge b-ml">FH</span> Free Hit active in GW${MY_TEAM.current_gw} — permanent GW${MY_TEAM.picks_gw} squad used for Squad%, GW${MY_TEAM.current_gw} picks used for EO%.</div>`
        : "";

      const teamPrompt = (!hasTeam && !MY_TEAM_ERR)
        ? `<div class="banner banner-info"><span>Enter your FPL Manager ID above to compare with <b>${esc(meta.label)}</b>, or explore ownership below.</span></div>`
        : "";

      const swapCnt = swappedOrigSet.size;
      const hasEdits = (swapCnt > 0 || hasCapOverride);
      const clearLabel = swapCnt > 0
        ? (hasCapOverride ? `Clear Changes (${swapCnt})` : `Clear Transfers (${swapCnt})`)
        : "Reset C / VC";
      const clearSwapsBtn = hasEdits
        ? `<button type="button" class="pill-btn" id="btn-clear-swaps" title="Restore original squad &amp; captain">${clearLabel}</button>`
        : "";

      const teamHeader = MY_TEAM ? `
        <div class="card team-hdr">
          <div>
            <div class="team-hdr-title">${esc(MY_TEAM.team_name)}</div>
            <div class="team-hdr-sub">${flagHTML(MY_TEAM.region_code, MY_TEAM.region_name, 15)}${esc(MY_TEAM.manager_name)} · GW${MY_TEAM.picks_gw} · OR: ${fmtNum(MY_TEAM.overall_rank)} · Pts: ${fmtNum(MY_TEAM.overall_points)}</div>
          </div>
          <div class="ctrl-group">
            ${clearSwapsBtn}
            ${MINILEAGUE ? `<span class="badge b-ml">Mini-League: ${esc(MINILEAGUE.league_name)} · ${MINILEAGUE.sample_size}${MINILEAGUE.capped_100 ? " (Top 100 cap)" : ""} teams · GW${MINILEAGUE.gw}${MINILEAGUE.fetched_at_str ? ` · cached ${esc(MINILEAGUE.fetched_at_str)}` : ""}</span>` : ""}
          </div>
        </div>
      ` : "";

      const kpis = computeKpis(meta);
      const kpiHtml = kpis ? `
        <div class="kpi-grid">
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Template Overlap</span><span>${esc(meta.short)}</span></div>
            <div class="kpi-val tabular c-primary">${kpis.overlapPct.toFixed(1)}%</div>
            <div class="kpi-sub tabular">${kpis.sharedPicks.toFixed(1)} / ${kpis.denom} shared ${kpis.effectiveMode === "eo" ? "EO" : "picks"}</div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Squad Avg Ownership</span>${kpis.effectiveMode === "eo" ? "<span>EO%</span>" : ""}</div>
            <div class="kpi-val tabular">${kpis.avgOwn.toFixed(1)}%</div>
            <div class="kpi-sub">Mean ${esc(meta.label)} backing</div>
          </div>
          <div class="card kpi-card clickable ${ui.filter === "diffs" ? "active-kpi" : ""}" data-kpi-filter="diffs">
            <div class="kpi-lbl"><span>Top Differential</span><span>▲</span></div>
            <div class="kpi-val c-green">${kpis.topDiff ? esc(kpis.topDiff.p.name) : "—"}</div>
            <div class="kpi-sub tabular">${kpis.topDiff ? `${kpis.topDiff.bp.toFixed(1)}% in ${esc(meta.short)} · You own` : "—"}</div>
          </div>
          <div class="card kpi-card clickable ${ui.filter === "threats" ? "active-kpi" : ""}" data-kpi-filter="threats">
            <div class="kpi-lbl"><span>Biggest Threat</span><span>▼</span></div>
            <div class="kpi-val c-red">${kpis.topThreat ? esc(kpis.topThreat.p.name) : "—"}</div>
            <div class="kpi-sub tabular">${kpis.topThreat ? `${kpis.topThreat.bp.toFixed(1)}% in ${esc(meta.short)} · Not owned` : "—"}</div>
          </div>
        </div>
      ` : "";

      const isH2H = (TAB === "h2h");
      return `
        ${teamWarn}
        ${mlWarn}
        ${isH2H ? "" : teamHeader}
        ${isH2H ? "" : fhBanner}
        ${isH2H ? "" : teamPrompt}
        <div class="card toolbar bench-toolbar">
          <span class="bench-lbl">Benchmark</span>
          ${benchButtons}
          ${mlPill}
          <div class="seg bench-mode-seg" title="Compare 15-player Squad% vs Effective Ownership (start + captaincy EO%)">
            <button type="button" class="${ui.mode === "squad" ? "active" : ""}" data-mode="squad">Squad %</button>
            <button type="button" class="${ui.mode === "eo" ? "active" : ""}" data-mode="eo">EO %</button>
          </div>
        </div>
        ${eoNote}
        ${isH2H ? "" : kpiHtml}
      `;
    }

    function renderMyTeamDrawerHtml(meta) {
      if (!hasTeam) return "";
      const swapCnt = swappedOrigSet.size;
      const hasEdits = (swapCnt > 0 || hasCapOverride);
      const chev = ui.squadDrawerOpen ? "▴" : "▾";
      const clearLabel = swapCnt > 0
        ? (hasCapOverride ? `Clear Changes (${swapCnt})` : `Clear Transfers (${swapCnt})`)
        : "Reset C / VC";
      const clearBtn = hasEdits
        ? `<button type="button" class="pill-btn" data-drawer-clear="1" style="padding:2px 8px;font-size:10.5px;text-transform:none;letter-spacing:0;">${clearLabel}</button>`
        : "";
      const badges = [];
      if (swapCnt > 0) badges.push(`<span class="badge b-cap" style="text-transform:none;letter-spacing:0;">${swapCnt} ${swapCnt === 1 ? "swap" : "swaps"}</span>`);
      if (hasCapOverride) badges.push(`<span class="badge b-ml" style="text-transform:none;letter-spacing:0;">C/VC</span>`);
      const swapBadge = badges.join(" ");

      let bodyHtml = "";
      if (ui.squadDrawerOpen) {
        const posOrder = ["GK", "DEF", "MID", "FW"];
        const groups = { GK: [], DEF: [], MID: [], FW: [] };
        const allItems = [];
        Object.entries(squadPickMap).forEach(([idStr, pk]) => {
          const p = PMAP[Number(idStr)];
          if (!p || !groups[p.pos]) return;
          const item = {
            p,
            posOrd: Number(pk.position || 99),
            origId: origIdByCurId[p.id] || p.id,
            bp: benchPctFor(p, meta),
          };
          groups[p.pos].push(item);
          allItems.push(item);
        });
        posOrder.forEach(k => groups[k].sort((a, b) => a.posOrd - b.posOrd));
        allItems.sort((a, b) => (posOrder.indexOf(a.p.pos) - posOrder.indexOf(b.p.pos)) || (a.posOrd - b.posOrd));

        const curCapPick = Object.values(livePickMap).find(pk => pk && pk.is_captain);
        const curVcPick = Object.values(livePickMap).find(pk => pk && pk.is_vice_captain);
        const curCapId = curCapPick ? Number(curCapPick.element) : null;
        const curVcId = curVcPick ? Number(curVcPick.element) : null;

        const capOptsHtml = allItems.map(x =>
          `<option value="${x.p.id}" ${x.p.id === curCapId ? "selected" : ""}>${esc(x.p.name)} (${esc(x.p.team)} · ${esc(x.p.pos)})</option>`
        ).join("");
        const vcOptsHtml = allItems.map(x =>
          `<option value="${x.p.id}" ${x.p.id === curVcId ? "selected" : ""}>${esc(x.p.name)} (${esc(x.p.team)} · ${esc(x.p.pos)})</option>`
        ).join("");

        const swapIconSvg = `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 5.5h9.5l-2.5-2.5"/><path d="M13 10.5H3.5L6 13"/></svg>`;

        bodyHtml = `
          <div class="my-team-body">
            <div class="my-team-cap-bar">
              <label class="my-team-cap-grp">
                <span class="badge b-cap">C</span>
                <span>Captain</span>
                <select class="sel my-team-cap-sel" id="sel-my-cap">${capOptsHtml}</select>
              </label>
              <label class="my-team-cap-grp">
                <span class="badge b-bench">VC</span>
                <span>Vice</span>
                <select class="sel my-team-cap-sel" id="sel-my-vc">${vcOptsHtml}</select>
              </label>
            </div>
            <div class="my-team-grid">
              ${posOrder.map(pos => `
                <div>
                  <div class="my-team-col-hdr">${pos} (${groups[pos].length})</div>
                  <div class="my-team-pos-list">
                    ${groups[pos].map(x => {
                      const isSwapped = (x.origId !== x.p.id);
                      return `
                        <button type="button" class="my-team-item ${isSwapped ? "is-swapped" : ""}" data-swap-orig="${x.origId}" data-swap-cur="${x.p.id}" title="Click to replace ${esc(x.p.name)}">
                          <span class="my-team-item-l">
                            ${crestHTML(x.p.team, 15)}
                            <span class="my-team-item-name">${esc(x.p.name)}</span>
                            ${ycBadgeHTML(x.p.yc)}
                            ${myBadgeHtml(x.p.id)}
                          </span>
                          <span class="my-team-item-r">
                            <span class="tabular">${x.bp.toFixed(0)}%</span>
                            <span class="my-team-swap-ico">${swapIconSvg}</span>
                          </span>
                        </button>
                      `;
                    }).join("")}
                  </div>
                </div>
              `).join("")}
            </div>
          </div>
        `;
      }

      return `
        <div class="card my-team-drawer">
          <div class="my-team-hdr" id="my-team-toggle" role="button" tabindex="0" aria-expanded="${ui.squadDrawerOpen ? "true" : "false"}">
            <span class="my-team-hdr-l">
              <span class="my-team-title">My Team</span>
              <span>(15)</span>
              ${swapBadge}
              <span class="hide-sm" style="font-weight:600;text-transform:none;letter-spacing:0;">· Click to edit squad &amp; simulate transfers</span>
            </span>
            <span class="my-team-hdr-r">
              ${clearBtn}
              <span class="my-team-chev">${chev}</span>
            </span>
          </div>
          ${bodyHtml}
        </div>
      `;
    }

    function myBadgeHtml(pid) {
      if (!hasTeam) return "";
      const sq = squadPickMap[pid];
      const lv = livePickMap[pid];
      const parts = [];
      if (lv && lv.is_captain) parts.push(`<span class="badge b-cap">${Number(lv.multiplier) >= 3 ? "TC" : "C"}</span>`);
      else if (lv && lv.is_vice_captain) parts.push(`<span class="badge b-bench">VC</span>`);
      if (sq) {
        parts.push(sq.position <= 11 ? `<span class="badge b-xi">XI</span>` : `<span class="badge b-bench">B</span>`);
      } else if (lv) {
        parts.push(`<span class="badge b-ml">FH</span>`);
      }
      return parts.join(" ");
    }

    function renderPlayersTab() {
      const meta = benchMeta();
      const effectiveMode = (ui.mode === "eo" && meta.eoAvailable) ? "eo" : "squad";
      const POINTS_GW = Number(DATA.points_gw || (MY_TEAM && MY_TEAM.current_gw) || 0);
      const clubOpts = Object.keys(TEAMS).sort().map(c =>
        `<option value="${c}" ${ui.club === c ? "selected" : ""}>${c}</option>`
      ).join("");

      const enriched = PLAYERS.map(p => {
        const myPct = myPctFor(p.id);
        const benchPct = benchPctFor(p, meta);
        const diff = myPct - benchPct;
        const owned = Boolean(squadPickMap[p.id] || (ui.mode === "eo" && livePickMap[p.id]));
        const squadOwned = Boolean(squadPickMap[p.id]);
        const gwPts = Number(p.gw_pts || 0);
        const eoPts = (effectiveMode === "eo" && hasTeam) ? ((diff / 100.0) * gwPts) : 0;
        return { p, myPct, benchPct, diff, owned, squadOwned, gwPts, eoPts };
      });

      let eoFor = 0, eoAgainst = 0;
      if (effectiveMode === "eo" && hasTeam) {
        enriched.forEach(r => {
          if (r.eoPts > 0) eoFor += r.eoPts;
          else if (r.eoPts < 0) eoAgainst += r.eoPts;
        });
      }
      const eoNet = eoFor + eoAgainst;

      const filtered = enriched.filter(row => {
        const { p, benchPct, owned } = row;
        if (ui.filter === "squad" && !owned) return false;
        if (ui.filter === "threats" && (owned || benchPct < 5.0)) return false;
        if (ui.filter === "diffs" && (!owned || benchPct >= 20.0)) return false;
        if (ui.filter === "relevant" && !owned && benchPct <= 0) return false;
        if (ui.pos !== "ALL" && p.pos !== ui.pos) return false;
        if (ui.club !== "ALL" && p.team !== ui.club) return false;
        if (ui.search) {
          const q = ui.search.toLowerCase();
          if (!p.name.toLowerCase().includes(q) && !p.full.toLowerCase().includes(q) && !p.team.toLowerCase().includes(q)) return false;
        }
        return true;
      });

      filtered.sort((a, b) => {
        let va, vb;
        switch (ui.sortCol) {
          case "name": va = a.p.name.toLowerCase(); vb = b.p.name.toLowerCase(); break;
          case "my": va = a.myPct; vb = b.myPct; break;
          case "bench": va = a.benchPct; vb = b.benchPct; break;
          case "diff": va = a.diff; vb = b.diff; break;
          case "t10k": va = (effectiveMode === "eo" && HAS_GLOBAL_EO) ? a.p.t10k_eo : a.p.t10k; vb = (effectiveMode === "eo" && HAS_GLOBAL_EO) ? b.p.t10k_eo : b.p.t10k; break;
          case "t100k": va = (effectiveMode === "eo" && HAS_GLOBAL_EO) ? a.p.t100k_eo : a.p.t100k; vb = (effectiveMode === "eo" && HAS_GLOBAL_EO) ? b.p.t100k_eo : b.p.t100k; break;
          case "gw_pts": va = a.gwPts; vb = b.gwPts; break;
          case "eo_pts": va = a.eoPts; vb = b.eoPts; break;
          default: va = a.diff; vb = b.diff;
        }
        if (typeof va === "string") return ui.sortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
        const na = (va === null || va === undefined || va === "") ? NaN : Number(va);
        const nb = (vb === null || vb === undefined || vb === "") ? NaN : Number(vb);
        if (!Number.isFinite(na) && !Number.isFinite(nb)) return 0;
        if (!Number.isFinite(na)) return 1;
        if (!Number.isFinite(nb)) return -1;
        return ui.sortAsc ? (na - nb) : (nb - na);
      });

      const shown = filtered.slice(0, ui.limit);
      const colSpan = effectiveMode === "eo" ? 8 : 7;
      const thSort = (col, lbl, cls = "", tip = "") => {
        const act = ui.sortCol === col;
        const arr = act ? (ui.sortAsc ? " ▲" : " ▼") : "";
        const titleAttr = tip ? ` title="${esc(tip)}"` : "";
        return `<th class="sortable ${cls}" data-sort="${col}"${titleAttr}>${lbl}${arr}</th>`;
      };

      let rowsHtml = "";
      if (!shown.length) {
        rowsHtml = `<tr><td colspan="${colSpan}"><div class="empty-box">No players match the current filters.</div></td></tr>`;
      } else {
        shown.forEach(row => {
          const { p, myPct, benchPct, diff, owned, gwPts, eoPts } = row;
          const barW = Math.min(100, Math.max(0, benchPct));
          const diffCls = diff > 0.4 ? "diff-pos" : (diff < -0.4 ? "diff-neg" : "diff-neu");
          const diffStr = hasTeam ? fmtSignedPct(diff, 1) : "—";
          const myStr = hasTeam ? `${myPct.toFixed(0)}%` : "—";
          const t10kVal = (effectiveMode === "eo" && HAS_GLOBAL_EO) ? p.t10k_eo : p.t10k;
          const t100kVal = (effectiveMode === "eo" && HAS_GLOBAL_EO) ? p.t100k_eo : p.t100k;
          const eoCls = !hasTeam ? "c-muted" : (eoPts > 0.04 ? "c-green" : (eoPts < -0.04 ? "c-red" : "c-muted"));
          const eoStr = !hasTeam ? "—" : `${eoPts > 0.04 ? "+" : ""}${eoPts.toFixed(1)}`;

          const origId = origIdByCurId[p.id];
          const isSwapped = Boolean(origId && origId !== p.id);
          const swapIconSvg = `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 5.5h9.5l-2.5-2.5"/><path d="M13 10.5H3.5L6 13"/></svg>`;
          const swapBtn = (squadPickMap[p.id] && origId)
            ? `<button type="button" class="swap-btn ${isSwapped ? "is-swapped" : ""}" data-swap-orig="${origId}" data-swap-cur="${p.id}" title="${isSwapped ? "Swapped (click to change)" : "Replace in squad"}" aria-label="Swap player">${swapIconSvg}</button>`
            : "";

          rowsHtml += `
            <tr class="p-row ${owned ? "owned-row" : ""}" data-pid="${p.id}">
              <td>
                <div class="p-cell">
                  ${crestHTML(p.team, 22)}
                  <div class="p-meta">
                    <span class="p-name">${esc(p.name)} ${ycBadgeHTML(p.yc)} ${myBadgeHtml(p.id)} ${swapBtn}</span>
                    <span class="p-sub">${esc(p.team)} · ${esc(p.pos)} · £${p.cost.toFixed(1)}m</span>
                  </div>
                </div>
              </td>
              <td class="ctr tabular" style="font-weight:800;">${myStr}</td>
              <td class="ctr">
                <div class="own-wrap">
                  <span class="own-val tabular">${benchPct.toFixed(1)}%</span>
                  <div class="own-track"><div class="own-fill" style="width:${barW.toFixed(1)}%"></div></div>
                </div>
              </td>
              <td class="ctr">
                <span class="diff-pill tabular ${hasTeam ? diffCls : "diff-neu"}">${diffStr}</span>
              </td>
              <td class="num tabular hide-sm">${t10kVal.toFixed(1)}%</td>
              <td class="num tabular hide-md">${t100kVal.toFixed(1)}%</td>
              <td class="num tabular" style="font-weight:700;${gwPts === 0 ? "color:var(--muted);" : ""}">${gwPts}</td>
              ${effectiveMode === "eo" ? `<td class="num tabular ${eoCls}" style="font-weight:800;">${eoStr}</td>` : ""}
            </tr>
          `;

          if (ui.expandedId === p.id) {
            const mlRec = mlStatsFor(p.id);
            rowsHtml += `
              <tr class="det-row">
                <td colspan="${colSpan}">
                  <div class="det-grid">
                    <div class="det-item"><span class="det-k">Full Name</span><span class="det-v">${esc(p.full)} (${esc(p.ppos || p.pos)})</span></div>
                    <div class="det-item"><span class="det-k">Season / GW${POINTS_GW || ""} Pts</span><span class="det-v tabular">${p.pts} total · ${gwPts} in GW${POINTS_GW || ""}</span></div>
                    <div class="det-item"><span class="det-k">Squad % (1k / 10k / 50k / 100k / 250k / 500k / All)</span><span class="det-v tabular">${p.t1k.toFixed(1)}% · ${p.t10k.toFixed(1)}% · ${p.t50k.toFixed(1)}% · ${p.t100k.toFixed(1)}% · ${p.t250k.toFixed(1)}% · ${p.t500k.toFixed(1)}% · ${p.all.toFixed(1)}%</span></div>
                    ${HAS_GLOBAL_EO ? `<div class="det-item"><span class="det-k">EO % (1k / 10k / 50k / 100k / 250k / 500k)</span><span class="det-v tabular">${p.t1k_eo.toFixed(1)}% · ${p.t10k_eo.toFixed(1)}% · ${p.t50k_eo.toFixed(1)}% · ${p.t100k_eo.toFixed(1)}% · ${p.t250k_eo.toFixed(1)}% · ${p.t500k_eo.toFixed(1)}%</span></div>` : ""}
                    ${mlRec ? `<div class="det-item"><span class="det-k">Mini-League (Squad / EO / Capt)</span><span class="det-v tabular">${Number(mlRec[0] || 0).toFixed(1)}% / ${Number(mlRec[1] || 0).toFixed(1)}% / ${Number(mlRec[2] || 0).toFixed(1)}%</span></div>` : ""}
                  </div>
                </td>
              </tr>
            `;
          }
        });
      }

      const moreHtml = filtered.length > ui.limit
        ? `<div style="padding:10px 14px;text-align:center;border-top:1px solid var(--border);"><button type="button" class="pill-btn" id="btn-show-more">Show more (${filtered.length - ui.limit} remaining)</button></div>`
        : "";

      const eoNetCls = eoNet > 0.04 ? "diff-pos" : (eoNet < -0.04 ? "diff-neg" : "diff-neu");
      const eoSummaryHtml = (effectiveMode === "eo" && hasTeam) ? `
        <div class="eo-pts-bar">
          <div class="eo-pts-group">
            <span class="eo-pts-item">EO For: <span class="eo-pts-val tabular c-green">+${eoFor.toFixed(1)}</span></span>
            <span class="eo-pts-item">EO Against: <span class="eo-pts-val tabular c-red">${eoAgainst.toFixed(1)}</span></span>
            <span class="eo-pts-item">Net vs ${esc(meta.short)}: <span class="diff-pill tabular ${eoNetCls}">${eoNet > 0.04 ? "+" : ""}${eoNet.toFixed(1)} pts</span></span>
          </div>
          <span class="eo-pts-note">GW${POINTS_GW || ""} · all players</span>
        </div>
      ` : "";

      return `
        ${renderToolbarHtml(meta)}
        <div class="card toolbar">
          <div class="ctrl-group mob-grid-4">
            <button type="button" class="pill-btn ${ui.filter === "relevant" ? "active" : ""}" data-filter="relevant">All Relevant</button>
            <button type="button" class="pill-btn ${ui.filter === "squad" ? "active" : ""}" data-filter="squad" ${!hasTeam ? "disabled" : ""}>My Squad</button>
            <button type="button" class="pill-btn red ${ui.filter === "threats" ? "active" : ""}" data-filter="threats" ${!hasTeam ? "disabled" : ""}>Threats</button>
            <button type="button" class="pill-btn green ${ui.filter === "diffs" ? "active" : ""}" data-filter="diffs" ${!hasTeam ? "disabled" : ""}>Differentials</button>
          </div>
          <div class="ctrl-group mob-full">
            <div class="ctrl-group mob-grid-5">
              ${["ALL","GK","DEF","MID","FW"].map(pos => `<button type="button" class="pill-btn ${ui.pos === pos ? "active" : ""}" data-pos="${pos}">${pos === "ALL" ? "All Pos" : pos}</button>`).join("")}
            </div>
            <div class="club-search-row">
              <select id="sel-club" class="sel">
                <option value="ALL">All Clubs</option>
                ${clubOpts}
              </select>
              <input type="text" class="inp inp-search" id="inp-search" placeholder="Search player or club..." value="${esc(ui.search)}" />
            </div>
          </div>
        </div>

        <div class="card tbl-card">
          <div class="section-hdr">
            <span>Player Comparison · ${esc(meta.label)} (${effectiveMode === "eo" ? "EO%" : "Squad%"})</span>
            <span class="tabular" style="font-weight:700;">${filtered.length} players</span>
          </div>
          ${eoSummaryHtml}
          <div class="tbl-wrap">
            <table class="tr-tbl">
              <thead>
                <tr>
                  ${thSort("name", "Player")}
                  ${thSort("my", effectiveMode === "eo" ? 'My<span class="hide-sm"> EO</span>' : 'My<span class="hide-sm"> Team</span>', "ctr", effectiveMode === "eo" ? "Your Effective Ownership (1 = XI, 2 = Captain, 3 = TC, 0 = not starting)" : "Whether the player is in your squad")}
                  ${thSort("bench", meta.short + (effectiveMode === "eo" ? " EO%" : " %"), "ctr", effectiveMode === "eo" ? "Benchmark Effective Ownership (Own% + Captain%)" : "Benchmark ownership (%)")}
                  ${thSort("diff", 'Diff<span class="hide-sm"> (Δ)</span>', "ctr", "Your exposure minus benchmark exposure (Δ)")}
                  ${thSort("t10k", effectiveMode === "eo" && HAS_GLOBAL_EO ? "10k EO" : "Top 10k", "num hide-sm", effectiveMode === "eo" && HAS_GLOBAL_EO ? "Top 10k Effective Ownership (Own% + Captain%)" : "Top 10k ownership (%)")}
                  ${thSort("t100k", effectiveMode === "eo" && HAS_GLOBAL_EO ? "100k EO" : "Top 100k", "num hide-md", effectiveMode === "eo" && HAS_GLOBAL_EO ? "Top 100k Effective Ownership (Own% + Captain%)" : "Top 100k ownership (%)")}
                  ${thSort("gw_pts", POINTS_GW ? `GW${POINTS_GW} Pts` : "GW Pts", "num", "Player FPL points in this gameweek")}
                  ${effectiveMode === "eo" ? thSort("eo_pts", 'EO<span class="hide-sm"> Pts</span>', "num", "Rank impact: (My EO − Benchmark EO) × GW Pts") : ""}
                </tr>
              </thead>
              <tbody>${rowsHtml}</tbody>
            </table>
          </div>
          ${moreHtml}
        </div>
      `;
    }

    function clubHeatStyle(delta) {
      if (!hasTeam) return "";
      const mag = Math.min(1, Math.abs(delta) / 1.5);
      if (Math.abs(delta) < 0.05) return "";
      if (delta > 0) {
        const a = (0.06 + 0.16 * mag).toFixed(3);
        return `background:rgba(16, 185, 129, ${a});color:var(--green);font-weight:800;`;
      }
      const a = (0.06 + 0.16 * mag).toFixed(3);
      return `background:rgba(244, 63, 94, ${a});color:var(--red);font-weight:800;`;
    }

    function computeClubRows(meta) {
      const effectiveMode = (ui.mode === "eo" && meta.eoAvailable) ? "eo" : "squad";
      const clubMap = {};
      Object.keys(TEAMS).forEach(code => {
        clubMap[code] = {
          code,
          name: (TEAMS[code] && TEAMS[code].name) || code,
          you_tot: 0, bench_tot: 0,
          you_atk: 0, bench_atk: 0,
          you_def: 0, bench_def: 0,
          ownedList: [],
          missingList: [],
        };
      });

      PLAYERS.forEach(p => {
        if (!clubMap[p.team]) {
          clubMap[p.team] = {
            code: p.team, name: p.team,
            you_tot: 0, bench_tot: 0,
            you_atk: 0, bench_atk: 0,
            you_def: 0, bench_def: 0,
            ownedList: [], missingList: [],
          };
        }
        const c = clubMap[p.team];
        const isAtk = (p.pos === "MID" || p.pos === "FW");
        const myUnit = hasTeam ? (myPctFor(p.id) / 100.0) : 0;
        const bUnit = benchPctFor(p, meta) / 100.0;

        c.you_tot += myUnit;
        c.bench_tot += bUnit;
        if (isAtk) {
          c.you_atk += myUnit;
          c.bench_atk += bUnit;
        } else {
          c.you_def += myUnit;
          c.bench_def += bUnit;
        }

        const isOwned = Boolean(squadPickMap[p.id] || (effectiveMode === "eo" && livePickMap[p.id]));
        if (isOwned && (myUnit > 0 || squadPickMap[p.id])) {
          c.ownedList.push({ p, myUnit, bp: bUnit * 100.0, isAtk });
        } else if (bUnit * 100.0 >= 1.5) {
          c.missingList.push({ p, bp: bUnit * 100.0, isAtk });
        }
      });

      return {
        effectiveMode,
        rows: Object.values(clubMap).map(c => ({
          ...c,
          tot_delta: c.you_tot - c.bench_tot,
          atk_delta: c.you_atk - c.bench_atk,
          def_delta: c.you_def - c.bench_def,
        })),
      };
    }

    function renderClubsTab() {
      const meta = benchMeta();
      const { effectiveMode, rows } = computeClubRows(meta);
      const unitLabel = effectiveMode === "eo" ? "EO players / squad" : "players / 15-man squad";

      rows.sort((a, b) => {
        let va, vb;
        switch (ui.clubSortCol) {
          case "name": va = a.name; vb = b.name; break;
          case "you_tot": va = a.you_tot; vb = b.you_tot; break;
          case "bench_tot": va = a.bench_tot; vb = b.bench_tot; break;
          case "tot_delta": va = a.tot_delta; vb = b.tot_delta; break;
          case "you_atk": va = a.you_atk; vb = b.you_atk; break;
          case "bench_atk": va = a.bench_atk; vb = b.bench_atk; break;
          case "atk_delta": va = a.atk_delta; vb = b.atk_delta; break;
          case "you_def": va = a.you_def; vb = b.you_def; break;
          case "bench_def": va = a.bench_def; vb = b.bench_def; break;
          case "def_delta": va = a.def_delta; vb = b.def_delta; break;
          default: va = a.tot_delta; vb = b.tot_delta;
        }
        if (typeof va === "string") return ui.clubSortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
        const na = (va === null || va === undefined || va === "") ? NaN : Number(va);
        const nb = (vb === null || vb === undefined || vb === "") ? NaN : Number(vb);
        if (!Number.isFinite(na) && !Number.isFinite(nb)) return 0;
        if (!Number.isFinite(na)) return 1;
        if (!Number.isFinite(nb)) return -1;
        return ui.clubSortAsc ? (na - nb) : (nb - na);
      });

      const cth = (col, lbl, cls = "", tip = "") => {
        const act = ui.clubSortCol === col;
        const arr = act ? (ui.clubSortAsc ? " ▲" : " ▼") : "";
        const titleAttr = tip ? ` title="${esc(tip)}"` : "";
        return `<th class="sortable ${cls}" data-csort="${col}"${titleAttr}>${lbl}${arr}</th>`;
      };
      const fmtYou = v => hasTeam ? (effectiveMode === "eo" ? v.toFixed(2) : String(Math.round(v))) : "—";

      const deskRowsHtml = rows.map(c => {
        let html = `
          <tr class="p-row" data-club="${esc(c.code)}">
            <td>
              <div class="p-cell">
                ${crestHTML(c.code, 19)}
                <span class="p-name">${esc(c.name)}</span>
              </div>
            </td>
            <td class="ctr tabular grp-sep" style="font-weight:800;">${fmtYou(c.you_tot)}</td>
            <td class="ctr tabular">${c.bench_tot.toFixed(2)}</td>
            <td class="ctr tabular" style="${clubHeatStyle(c.tot_delta)}">${hasTeam ? fmtSignedDec(c.tot_delta, 2) : "—"}</td>

            <td class="ctr tabular grp-sep" style="font-weight:800;">${fmtYou(c.you_atk)}</td>
            <td class="ctr tabular">${c.bench_atk.toFixed(2)}</td>
            <td class="ctr tabular" style="${clubHeatStyle(c.atk_delta)}">${hasTeam ? fmtSignedDec(c.atk_delta, 2) : "—"}</td>

            <td class="ctr tabular grp-sep" style="font-weight:800;">${fmtYou(c.you_def)}</td>
            <td class="ctr tabular">${c.bench_def.toFixed(2)}</td>
            <td class="ctr tabular" style="${clubHeatStyle(c.def_delta)}">${hasTeam ? fmtSignedDec(c.def_delta, 2) : "—"}</td>
          </tr>
        `;
        if (ui.expandedClub === c.code) {
          const ownedSorted = [...c.ownedList].sort((a, b) => (a.isAtk === b.isAtk ? (b.bp - a.bp) : (a.isAtk ? -1 : 1)));
          const missSorted = [...c.missingList].sort((a, b) => b.bp - a.bp).slice(0, 8);
          html += `
            <tr class="det-row">
              <td colspan="10">
                <div class="club-det-cols">
                  <div class="club-det-box">
                    <div class="club-det-hdr">${hasTeam ? "Your Players" : "Select a Manager ID to view owned picks"}</div>
                    <div class="club-chip-list">
                      ${ownedSorted.length ? ownedSorted.map(x => `
                        <span class="club-chip">
                          <span>${esc(x.p.name)}</span>
                          ${ycBadgeHTML(x.p.yc)}
                          <span class="c-muted" style="font-size:10.5px;">${x.p.pos}</span>
                          ${myBadgeHtml(x.p.id)}
                          <span class="tabular c-primary">${x.bp.toFixed(1)}%</span>
                        </span>
                      `).join("") : `<span class="c-muted" style="font-size:12px;">No players owned from ${esc(c.code)}</span>`}
                    </div>
                  </div>
                  <div class="club-det-box">
                    <div class="club-det-hdr">Notable ${esc(meta.short)} Picks Not Owned (≥1.5%)</div>
                    <div class="club-chip-list">
                      ${missSorted.length ? missSorted.map(x => `
                        <span class="club-chip">
                          <span>${esc(x.p.name)}</span>
                          ${ycBadgeHTML(x.p.yc)}
                          <span class="c-muted" style="font-size:10.5px;">${x.p.pos}</span>
                          <span class="tabular c-red">${x.bp.toFixed(1)}%</span>
                        </span>
                      `).join("") : `<span class="c-muted" style="font-size:12px;">No unowned picks ≥1.5%</span>`}
                    </div>
                  </div>
                </div>
              </td>
            </tr>
          `;
        }
        return html;
      }).join("");

      // Mobile view: default combined Attack + Defense ("both") or Total ("total")
      const mobBoth = ui.clubScope !== "total";
      const benchHdrMob = meta.isMl ? "ML" : meta.short;
      const mobRowsHtml = rows.map(c => {
        let html = "";
        if (mobBoth) {
          html = `
          <tr class="p-row" data-club="${esc(c.code)}">
            <td>
              <div class="p-cell">
                ${crestHTML(c.code, 14)}
                <span class="p-name">${esc(c.code)}</span>
              </div>
            </td>
            <td class="ctr tabular grp-sep" style="font-weight:800;">${fmtYou(c.you_atk)}</td>
            <td class="ctr tabular">${c.bench_atk.toFixed(2)}</td>
            <td class="ctr tabular" style="${clubHeatStyle(c.atk_delta)}">${hasTeam ? fmtSignedDec(c.atk_delta, 2) : "—"}</td>
            <td class="ctr tabular grp-sep" style="font-weight:800;">${fmtYou(c.you_def)}</td>
            <td class="ctr tabular">${c.bench_def.toFixed(2)}</td>
            <td class="ctr tabular" style="${clubHeatStyle(c.def_delta)}">${hasTeam ? fmtSignedDec(c.def_delta, 2) : "—"}</td>
          </tr>
        `;
        } else {
          html = `
          <tr class="p-row" data-club="${esc(c.code)}">
            <td>
              <div class="p-cell">
                ${crestHTML(c.code, 16)}
                <span class="p-name">${esc(c.code)}</span>
              </div>
            </td>
            <td class="ctr tabular" style="font-weight:800;">${fmtYou(c.you_tot)}</td>
            <td class="ctr tabular">${c.bench_tot.toFixed(2)}</td>
            <td class="ctr tabular" style="${clubHeatStyle(c.tot_delta)}">${hasTeam ? fmtSignedDec(c.tot_delta, 2) : "—"}</td>
          </tr>
        `;
        }
        if (ui.expandedClub === c.code) {
          const ownedSorted = [...c.ownedList].sort((a, b) => b.bp - a.bp);
          const missSorted = [...c.missingList].sort((a, b) => b.bp - a.bp).slice(0, 6);
          html += `
            <tr class="det-row">
              <td colspan="${mobBoth ? 7 : 4}">
                <div class="club-det-cols">
                  <div class="club-det-box">
                    <div class="club-det-hdr">Your ${esc(c.name)} Picks</div>
                    <div class="club-chip-list">
                      ${ownedSorted.length ? ownedSorted.map(x => `<span class="club-chip">${esc(x.p.name)} (${x.p.pos}) ${x.bp.toFixed(1)}%</span>`).join("") : `<span class="c-muted">None</span>`}
                    </div>
                  </div>
                  <div class="club-det-box">
                    <div class="club-det-hdr">Not Owned in ${esc(meta.short)}</div>
                    <div class="club-chip-list">
                      ${missSorted.length ? missSorted.map(x => `<span class="club-chip">${esc(x.p.name)} (${x.p.pos}) <b class="c-red">${x.bp.toFixed(1)}%</b></span>`).join("") : `<span class="c-muted">None ≥1.5%</span>`}
                    </div>
                  </div>
                </div>
              </td>
            </tr>
          `;
        }
        return html;
      }).join("");

      const sumTotYou = rows.reduce((a, c) => a + c.you_tot, 0);
      const sumTotBench = rows.reduce((a, c) => a + c.bench_tot, 0);
      const sumAtkYou = rows.reduce((a, c) => a + c.you_atk, 0);
      const sumAtkBench = rows.reduce((a, c) => a + c.bench_atk, 0);
      const sumDefYou = rows.reduce((a, c) => a + c.you_def, 0);
      const sumDefBench = rows.reduce((a, c) => a + c.bench_def, 0);

      const mobTableHeadHtml = mobBoth ? `
                <tr class="grp-head">
                  <th>Club</th>
                  <th class="ctr grp-sep" colspan="3">Attack (${hasTeam ? `${fmtYou(sumAtkYou)} vs ` : ""}${sumAtkBench.toFixed(1)})</th>
                  <th class="ctr grp-sep" colspan="3">Defense (${hasTeam ? `${fmtYou(sumDefYou)} vs ` : ""}${sumDefBench.toFixed(1)})</th>
                </tr>
                <tr>
                  ${cth("name", "Club")}
                  ${cth("you_atk", "You", "ctr grp-sep")}
                  ${cth("bench_atk", benchHdrMob, "ctr")}
                  ${cth("atk_delta", "Δ", "ctr")}
                  ${cth("you_def", "You", "ctr grp-sep")}
                  ${cth("bench_def", benchHdrMob, "ctr")}
                  ${cth("def_delta", "Δ", "ctr")}
                </tr>
      ` : `
                <tr>
                  ${cth("name", "Club")}
                  ${cth("you_tot", "You", "ctr")}
                  ${cth("bench_tot", benchHdrMob, "ctr")}
                  ${cth("tot_delta", "Diff Δ", "ctr")}
                </tr>
      `;

      return `
        ${renderToolbarHtml(meta)}
        ${renderMyTeamDrawerHtml(meta)}
        <div class="card tbl-card desk-only">
          <div class="section-hdr">
            <span>Club Exposure · Total, Attack (MID + FW) &amp; Defense (DEF + GK)</span>
            <span class="tabular">Scale: ${unitLabel} · Click any club to inspect players</span>
          </div>
          <div class="tbl-wrap">
            <table class="tr-tbl club-tbl">
              <thead>
                <tr class="grp-head">
                  <th>Club</th>
                  <th class="ctr grp-sep" colspan="3">Total (${hasTeam ? `${fmtYou(sumTotYou)} vs ` : ""}${sumTotBench.toFixed(1)})</th>
                  <th class="ctr grp-sep" colspan="3">Attack · MID + FW (${hasTeam ? `${fmtYou(sumAtkYou)} vs ` : ""}${sumAtkBench.toFixed(1)})</th>
                  <th class="ctr grp-sep" colspan="3">Defense · DEF + GK (${hasTeam ? `${fmtYou(sumDefYou)} vs ` : ""}${sumDefBench.toFixed(1)})</th>
                </tr>
                <tr>
                  ${cth("name", "Team")}
                  ${cth("you_tot", "You", "ctr grp-sep", "Your total exposure to this club")}
                  ${cth("bench_tot", meta.short, "ctr", "Benchmark total exposure to this club")}
                  ${cth("tot_delta", "Δ", "ctr", "Delta: You − Benchmark (total)")}
                  ${cth("you_atk", "You", "ctr grp-sep", "Your attacking exposure (MID + FW)")}
                  ${cth("bench_atk", meta.short, "ctr", "Benchmark attacking exposure (MID + FW)")}
                  ${cth("atk_delta", "Δ", "ctr", "Delta: You − Benchmark (attack)")}
                  ${cth("you_def", "You", "ctr grp-sep", "Your defensive exposure (DEF + GK)")}
                  ${cth("bench_def", meta.short, "ctr", "Benchmark defensive exposure (DEF + GK)")}
                  ${cth("def_delta", "Δ", "ctr", "Delta: You − Benchmark (defense)")}
                </tr>
              </thead>
              <tbody>${deskRowsHtml}</tbody>
            </table>
          </div>
        </div>

        <div class="card tbl-card mob-only">
          <div class="section-hdr">
            <span>Club Exposure</span>
            <div class="seg">
              <button type="button" class="${mobBoth ? "active" : ""}" data-cscope="both">Atk &amp; Def</button>
              <button type="button" class="${!mobBoth ? "active" : ""}" data-cscope="total">Total</button>
            </div>
          </div>
          <div class="tbl-wrap">
            <table class="tr-tbl club-tbl">
              <thead>${mobTableHeadHtml}</thead>
              <tbody>${mobRowsHtml}</tbody>
            </table>
          </div>
        </div>
      `;
    }

    function buildFixturesTabData(meta) {
      const { effectiveMode, rows: clubRows } = computeClubRows(meta);
      const minGw = DEF_FIX_START;
      const maxGw = DEF_FIX_MAX;
      const startGw = Math.max(minGw, Math.min(maxGw, Number(ui.fixStartGw || minGw)));
      const endGw = Math.max(startGw, Math.min(maxGw, Number(ui.fixEndGw || startGw + 5)));
      const excludedSet = new Set(
        (ui.fixExcludedGws || []).filter(g => g >= startGw && g <= endGw)
      );

      const rangeGws = [];
      const activeGws = [];
      for (let gw = startGw; gw <= endGw; gw++) {
        rangeGws.push(gw);
        if (!excludedSet.has(gw)) activeGws.push(gw);
      }
      const activeGwCount = Math.max(1, activeGws.length);
      const byTeam = FIX_CAL.by_team || {};
      const isAtk = (ui.fixGroup === "atk");
      const isFdr = (ui.fixMetric === "fdr");

      const rawRows = clubRows.map(c => {
        const allFix = Array.isArray(byTeam[c.code]) ? byTeam[c.code] : [];
        const winFix = allFix.filter(f => f.gw >= startGw && f.gw <= endGw && !excludedSet.has(f.gw));
        let calSum = 0;
        let xgSum = 0;
        let csSum = 0;
        let xgFdrSum = 0;
        let csFdrSum = 0;
        winFix.forEach(f => {
          xgSum += Number(f.xg || 0);
          csSum += Number(f.cs || 0);
          xgFdrSum += Number(f.xg_fdr || 0);
          csFdrSum += Number(f.cs_fdr || 0);
          if (isAtk) {
            calSum += isFdr ? Number(f.xg_fdr || 0) : Number(f.xg || 0);
          } else {
            calSum += isFdr ? Number(f.cs_fdr || 0) : Number(f.cs || 0);
          }
        });
        const denom = isFdr ? Math.max(1, winFix.length) : activeGwCount;
        const calScore = winFix.length ? (calSum / denom) : 0;

        const you = isAtk ? c.you_atk : c.you_def;
        const bench = isAtk ? c.bench_atk : c.bench_def;
        const delta = isAtk ? c.atk_delta : c.def_delta;

        const grpOwned = c.ownedList
          .filter(x => x.isAtk === isAtk)
          .sort((a, b) => b.bp - a.bp);
        const grpMissing = c.missingList
          .filter(x => x.isAtk === isAtk)
          .sort((a, b) => b.bp - a.bp)
          .slice(0, 8);

        return {
          ...c,
          winFix,
          games: winFix.length,
          calScore,
          avgXg: winFix.length ? (xgSum / activeGwCount) : 0,
          avgCs: winFix.length ? (csSum / activeGwCount) : 0,
          avgXgFdr: winFix.length ? (xgFdrSum / winFix.length) : 0,
          avgCsFdr: winFix.length ? (csFdrSum / winFix.length) : 0,
          you,
          bench,
          delta,
          yVal: hasTeam ? delta : bench,
          grpOwned,
          grpMissing,
        };
      });

      const n = Math.max(1, rawRows.length);
      const avgCal = rawRows.reduce((s, r) => s + r.calScore, 0) / n;
      const avgYou = rawRows.reduce((s, r) => s + r.you, 0) / n;
      const avgBench = rawRows.reduce((s, r) => s + r.bench, 0) / n;
      const avgY = hasTeam ? 0 : avgBench;
      const maxBarVal = Math.max(0.5, ...rawRows.map(r => Math.max(r.you, r.bench)));

      const calSorted = [...rawRows].sort((a, b) => (b.calScore - a.calScore) || a.name.localeCompare(b.name));
      const easeRankMap = {};
      calSorted.forEach((r, idx) => { easeRankMap[r.code] = idx + 1; });

      return {
        effectiveMode,
        minGw,
        maxGw,
        startGw,
        endGw,
        rangeGws,
        activeGws,
        excludedSet,
        isAtk,
        isFdr,
        rows: rawRows,
        calSorted,
        easeRankMap,
        avgCal,
        avgYou,
        avgBench,
        avgY,
        maxBarVal,
      };
    }

    function fmtCalVal(val, isAtk, isFdr) {
      if (isFdr) return Number(val || 0).toFixed(2);
      if (isAtk) return Number(val || 0).toFixed(2);
      return Number(val || 0).toFixed(1) + "%";
    }

    function calUnitShort(isAtk, isFdr) {
      if (isFdr) return isAtk ? "Att FDR" : "Def FDR";
      return isAtk ? "xG/GW" : "CS%/GW";
    }

    function calEaseClass(val, avgCal) {
      const ratio = avgCal > 0 ? (val / avgCal) : 1;
      if (ratio >= 1.07) return "ease-hi";
      if (ratio <= 0.93) return "ease-lo";
      return "";
    }

    function fixSingleMetricVal(f, isAtk, isFdr) {
      if (isAtk) return isFdr ? Number(f.xg_fdr || 0) : Number(f.xg || 0);
      return isFdr ? Number(f.cs_fdr || 0) : Number(f.cs || 0);
    }

    function renderFixtureRunPills(row, ctx, limit = 0) {
      const list = limit > 0 ? row.winFix.slice(0, limit) : row.winFix;
      if (!list.length) return `<span class="c-muted" style="font-size:11px;">No fixtures in range</span>`;
      return list.map(f => {
        const v = fixSingleMetricVal(f, ctx.isAtk, ctx.isFdr);
        const cls = calEaseClass(v, ctx.avgCal);
        const statTxt = ctx.isFdr
          ? v.toFixed(2)
          : (ctx.isAtk ? `${v.toFixed(2)} xG` : `${v.toFixed(0)}%`);
        const haOpp = `${f.ha === "H" ? "vs" : "@"} ${f.opp}`;
        return `<span class="fix-run-pill ${cls}"><span>GW${f.gw}</span><span>${esc(haOpp)}</span><span class="tabular">(${statTxt})</span></span>`;
      }).join("");
    }

    function renderFixtureClubPlayersHtml(row, meta) {
      const ownedHtml = row.grpOwned.length
        ? row.grpOwned.map(x => `
            <span class="club-chip">
              <span>${esc(x.p.name)}</span>
              ${ycBadgeHTML(x.p.yc)}
              <span class="c-muted" style="font-size:10.5px;">${x.p.pos}</span>
              ${myBadgeHtml(x.p.id)}
              <span class="tabular c-primary">${x.bp.toFixed(1)}%</span>
            </span>
          `).join("")
        : `<span class="c-muted" style="font-size:11.5px;">${hasTeam ? `No ${ui.fixGroup === "atk" ? "attackers" : "defenders/GKs"} owned` : "Enter FPL Manager ID above"}</span>`;

      const missHtml = row.grpMissing.length
        ? row.grpMissing.map(x => `
            <span class="club-chip">
              <span>${esc(x.p.name)}</span>
              ${ycBadgeHTML(x.p.yc)}
              <span class="c-muted" style="font-size:10.5px;">${x.p.pos}</span>
              <span class="tabular c-red">${x.bp.toFixed(1)}%</span>
            </span>
          `).join("")
        : `<span class="c-muted" style="font-size:11.5px;">No unowned ${esc(meta.short)} picks ≥1.5%</span>`;

      return `
        <div class="club-det-cols">
          <div class="club-det-box">
            <div class="club-det-hdr">Your ${ui.fixGroup === "atk" ? "MID + FW" : "DEF + GK"} Picks</div>
            <div class="club-chip-list">${ownedHtml}</div>
          </div>
          <div class="club-det-box">
            <div class="club-det-hdr">Notable ${esc(meta.short)} Picks Not Owned (≥1.5%)</div>
            <div class="club-chip-list">${missHtml}</div>
          </div>
        </div>
      `;
    }

    function renderFixtureQuadSVG(ctx, meta, selectedCode) {
      const rows = ctx.rows;
      const winW = window.innerWidth || 1200;
      const isMob = winW <= 640;
      const isWide = winW >= 1024;
      const rightColW = isWide ? Math.min(390, Math.max(310, Math.round(winW * 0.27))) : 0;
      const W = isMob
        ? Math.max(330, Math.round(winW - 24))
        : (isWide
            ? Math.max(620, Math.round(winW - rightColW - 50))
            : Math.max(580, Math.round(winW - 36)));
      const H = isMob
        ? Math.max(460, Math.min(570, Math.round(W * 1.18)))
        : (isWide
            ? 688
            : Math.max(540, Math.min(620, Math.round(W * 0.72))));
      const PL = isMob ? 34 : 50;
      const PR = isMob ? 8 : 14;
      const PT = isMob ? 10 : 14;
      const PB = isMob ? 20 : 34;
      const PW = W - PL - PR;
      const PH = H - PT - PB;

      const xVals = rows.map(r => r.calScore);
      const yVals = rows.map(r => r.yVal);
      let xMin = Math.min(...xVals, ctx.avgCal);
      let xMax = Math.max(...xVals, ctx.avgCal);
      const xPad = Math.max(0.08, (xMax - xMin) * 0.14);
      xMin = Math.max(0, xMin - xPad);
      xMax = xMax + xPad;

      let yMin = Math.min(...yVals, ctx.avgY);
      let yMax = Math.max(...yVals, ctx.avgY);
      if (hasTeam) {
        const absMax = Math.max(0.45, Math.abs(yMin), Math.abs(yMax)) * 1.16;
        yMin = -absMax;
        yMax = absMax;
      } else {
        const yPad = Math.max(0.15, (yMax - yMin) * 0.18);
        yMin = Math.max(0, yMin - yPad);
        yMax = yMax + yPad;
      }

      const sx = x => PL + ((x - xMin) / Math.max(1e-6, xMax - xMin)) * PW;
      const sy = y => PT + PH - ((y - yMin) / Math.max(1e-6, yMax - yMin)) * PH;

      const midX = sx(ctx.avgCal);
      const midY = sy(ctx.avgY);

      const xTicks = isMob ? 4 : 5;
      let gridHtml = "";
      for (let i = 0; i <= xTicks; i++) {
        const v = xMin + ((xMax - xMin) * i) / xTicks;
        const px = sx(v);
        gridHtml += `<line x1="${px.toFixed(1)}" y1="${PT}" x2="${px.toFixed(1)}" y2="${PT + PH}" stroke="currentColor" stroke-opacity="0.07" />`;
        gridHtml += `<text x="${px.toFixed(1)}" y="${PT + PH + (isMob ? 12 : 15)}" text-anchor="middle" font-size="${isMob ? 9.2 : 10.5}" font-weight="600" fill="var(--muted)">${fmtCalVal(v, ctx.isAtk, ctx.isFdr)}</text>`;
      }
      const yTicks = 4;
      for (let i = 0; i <= yTicks; i++) {
        const v = yMin + ((yMax - yMin) * i) / yTicks;
        const py = sy(v);
        gridHtml += `<line x1="${PL}" y1="${py.toFixed(1)}" x2="${PL + PW}" y2="${py.toFixed(1)}" stroke="currentColor" stroke-opacity="0.07" />`;
        const lbl = hasTeam ? fmtSignedDec(v, 2) : v.toFixed(2);
        gridHtml += `<text x="${PL - (isMob ? 4 : 7)}" y="${(py + 3.5).toFixed(1)}" text-anchor="end" font-size="${isMob ? 9.2 : 10.5}" font-weight="600" fill="var(--muted)">${lbl}</text>`;
      }

      // Iterative collision avoidance matching league_dashboard.py #quad-svg
      const crestSize = isMob ? 24 : 29;
      const half = crestSize / 2;
      const minDist = isMob ? 24 : 30;
      const nodes = [...rows]
        .sort((a, b) => (a.code === selectedCode ? 1 : (b.code === selectedCode ? -1 : a.calScore - b.calScore)))
        .map(r => {
          const tx = sx(r.calScore);
          const ty = sy(r.yVal);
          return { r, tx, ty, cx: tx, cy: ty };
        });

      const minX = PL + half + 2, maxX = PL + PW - half - 2;
      const minY = PT + half + 2, maxY = PT + PH - half - 2;
      for (let iter = 0; iter < 40; iter++) {
        for (let i = 0; i < nodes.length; i++) {
          for (let j = i + 1; j < nodes.length; j++) {
            const a = nodes[i], b = nodes[j];
            const dx = b.cx - a.cx, dy = b.cy - a.cy;
            const d = Math.hypot(dx, dy) || 0.1;
            if (d < minDist) {
              const push = (minDist - d) * 0.5;
              const ux = dx / d, uy = dy / d;
              a.cx -= ux * push; a.cy -= uy * push;
              b.cx += ux * push; b.cy += uy * push;
            }
          }
          nodes[i].cx += (nodes[i].tx - nodes[i].cx) * 0.04;
          nodes[i].cy += (nodes[i].ty - nodes[i].cy) * 0.04;
          nodes[i].cx = Math.max(minX, Math.min(maxX, nodes[i].cx));
          nodes[i].cy = Math.max(minY, Math.min(maxY, nodes[i].cy));
        }
      }

      const q1Label = hasTeam ? "Overweight · Easy" : `High ${meta.short} · Easy`;
      const q2Label = hasTeam ? "Target · Easy" : `Low ${meta.short} · Easy`;
      const q3Label = hasTeam ? "Low · Tough" : `Low ${meta.short} · Tough`;
      const q4Label = hasTeam ? "Overexposed · Tough" : `High ${meta.short} · Tough`;

      const nodesHtml = nodes.map(({ r, tx, ty, cx, cy }) => {
        const logo = (TEAMS[r.code] && TEAMS[r.code].logo) || "";
        const isSel = (r.code === selectedCode);
        const moved = Math.hypot(cx - tx, cy - ty) > 4;
        const c = (TEAMS[r.code] && (ui.isLight ? TEAMS[r.code].color_light : TEAMS[r.code].color_dark)) || "#0284c7";
        const tip = `${r.name}: ${fmtCalVal(r.calScore, ctx.isAtk, ctx.isFdr)} ${calUnitShort(ctx.isAtk, ctx.isFdr)} · You ${r.you.toFixed(2)} vs ${meta.short} ${r.bench.toFixed(2)}${hasTeam ? ` (Δ ${fmtSignedDec(r.delta, 2)})` : ""}`;
        return `
          <g class="fq-node" data-fqclub="${esc(r.code)}">
            <title>${esc(tip)}</title>
            ${moved ? `<line x1="${tx.toFixed(1)}" y1="${ty.toFixed(1)}" x2="${cx.toFixed(1)}" y2="${cy.toFixed(1)}" stroke="var(--muted)" stroke-opacity="0.30" stroke-width="1" /><circle cx="${tx.toFixed(1)}" cy="${ty.toFixed(1)}" r="2" fill="${esc(c)}" opacity="0.7" />` : ""}
            ${isSel ? `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(half + 4).toFixed(1)}" fill="rgba(2, 132, 199, 0.14)" stroke="var(--primary)" stroke-width="2.2" />` : ""}
            <circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(half + 3).toFixed(1)}" fill="transparent" />
            ${logo
              ? `<image href="${esc(logo)}" x="${(cx - half).toFixed(1)}" y="${(cy - half).toFixed(1)}" width="${crestSize}" height="${crestSize}" preserveAspectRatio="xMidYMid meet" />`
              : `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(half - 2).toFixed(1)}" fill="${esc(c)}" stroke="var(--card)" stroke-width="1.5" /><text x="${cx.toFixed(1)}" y="${(cy + 3.5).toFixed(1)}" text-anchor="middle" fill="var(--text)" font-size="9.5" font-weight="800">${esc(r.code)}</text>`}
          </g>
        `;
      }).join("");

      const xTitleDesk = `${ui.fixGroup === "atk" ? "Attacking" : "Defensive"} Calendar Ease (${calUnitShort(ctx.isAtk, ctx.isFdr)}) · Easier →`;
      const yTitleDesk = hasTeam ? `Exposure Δ vs ${meta.short}` : `${meta.short} Exposure (${ctx.effectiveMode === "eo" ? "EO" : "Squad"})`;

      return `
        <div class="fix-quad-wrap" style="height:${H}px;">
          <svg class="fix-quad-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Fixture Exposure Quadrant">
            <!-- Quadrant subtle tints -->
            <rect x="${midX.toFixed(1)}" y="${PT}" width="${Math.max(0, PL + PW - midX).toFixed(1)}" height="${Math.max(0, midY - PT).toFixed(1)}" fill="rgba(2,132,199,0.06)" />
            <rect x="${midX.toFixed(1)}" y="${midY.toFixed(1)}" width="${Math.max(0, PL + PW - midX).toFixed(1)}" height="${Math.max(0, PT + PH - midY).toFixed(1)}" fill="rgba(16,185,129,0.08)" />
            <rect x="${PL}" y="${PT}" width="${Math.max(0, midX - PL).toFixed(1)}" height="${Math.max(0, midY - PT).toFixed(1)}" fill="rgba(244,63,94,0.065)" />
            <rect x="${PL}" y="${midY.toFixed(1)}" width="${Math.max(0, midX - PL).toFixed(1)}" height="${Math.max(0, PT + PH - midY).toFixed(1)}" fill="rgba(100,116,139,0.03)" />

            <rect x="${PL}" y="${PT}" width="${PW}" height="${PH}" fill="none" stroke="var(--border)" stroke-width="1" />
            ${gridHtml}

            <!-- Reference lines -->
            <line x1="${midX.toFixed(1)}" y1="${PT}" x2="${midX.toFixed(1)}" y2="${PT + PH}" stroke="var(--muted)" stroke-width="1.2" stroke-dasharray="4 4" stroke-opacity="0.45" />
            <line x1="${PL}" y1="${midY.toFixed(1)}" x2="${PL + PW}" y2="${midY.toFixed(1)}" stroke="var(--muted)" stroke-width="1.2" stroke-dasharray="4 4" stroke-opacity="0.45" />

            <!-- Quadrant corner labels -->
            <text x="${PL + PW - 8}" y="${PT + 15}" text-anchor="end" font-size="${isMob ? 10 : 11.5}" font-weight="800" fill="var(--primary)" fill-opacity="0.88">${esc(q1Label)}</text>
            <text x="${PL + PW - 8}" y="${PT + PH - 7}" text-anchor="end" font-size="${isMob ? 10 : 11.5}" font-weight="800" fill="var(--green)" fill-opacity="0.92">${esc(q2Label)}</text>
            <text x="${PL + 8}" y="${PT + PH - 7}" text-anchor="start" font-size="${isMob ? 10 : 11.5}" font-weight="800" fill="var(--muted)" fill-opacity="0.85">${esc(q3Label)}</text>
            <text x="${PL + 8}" y="${PT + 15}" text-anchor="start" font-size="${isMob ? 10 : 11.5}" font-weight="800" fill="var(--red)" fill-opacity="0.88">${esc(q4Label)}</text>

            <!-- Axis titles -->
            ${isMob
              ? `<text x="${(PL + 10).toFixed(1)}" y="${(PT + PH / 2).toFixed(1)}" text-anchor="middle" font-size="9.5" font-weight="700" fill="var(--muted)" fill-opacity="0.85" transform="rotate(-90 ${PL + 10} ${(PT + PH / 2).toFixed(1)})">${esc(hasTeam ? "Δ vs " + meta.short : meta.short)} →</text>
                 <text x="${(PL + PW / 2).toFixed(1)}" y="${PT + PH - 5}" text-anchor="middle" font-size="9.5" font-weight="700" fill="var(--muted)" fill-opacity="0.85">${esc(calUnitShort(ctx.isAtk, ctx.isFdr))} →</text>`
              : `<text x="${(PL + PW / 2).toFixed(1)}" y="${H - 6}" text-anchor="middle" font-size="11" font-weight="700" fill="var(--muted)">${esc(xTitleDesk)}</text>
                 <text x="14" y="${(PT + PH / 2).toFixed(1)}" text-anchor="middle" font-size="11" font-weight="700" fill="var(--muted)" transform="rotate(-90 14 ${(PT + PH / 2).toFixed(1)})">${esc(yTitleDesk)}</text>`}

            ${nodesHtml}
          </svg>
        </div>
      `;
    }

    function renderFixControlsHtml(ctx) {
      const span = ctx.endGw - ctx.startGw + 1;
      const isP4 = (span === 4);
      const isP6 = (span === 6);
      const isP8 = (span === 8);
      const isPRest = (ctx.endGw === ctx.maxGw && span > 8);

      const totSpan = Math.max(1, ctx.maxGw - ctx.minGw);
      const leftPct = ((ctx.startGw - ctx.minGw) / totSpan) * 100;
      const rightPct = ((ctx.endGw - ctx.minGw) / totSpan) * 100;
      const rangeTxt = ctx.startGw === ctx.endGw ? `GW${ctx.startGw}` : `GW${ctx.startGw} – GW${ctx.endGw}`;

      const gwChipsHtml = ctx.rangeGws.map(g => {
        const isEx = ctx.excludedSet.has(g);
        return `<button type="button" class="fix-gw-chip ${isEx ? "excluded" : ""}" data-fex-gw="${g}" title="${isEx ? "Click to include GW" + g : "Click to exclude GW" + g}">GW${g}</button>`;
      }).join("");

      const resetExHtml = ctx.excludedSet.size > 0
        ? `<button type="button" class="fix-reset-btn" id="btn-fex-reset">Reset (${ctx.excludedSet.size})</button>`
        : "";

      return `
        <div class="card toolbar">
          <div class="fix-ctrl-stack">
            <div class="fix-controls-row">
              <div class="fix-grp-main">
                <div class="ctrl-group">
                  <span class="fix-lbl">Group</span>
                  <div class="seg">
                    <button type="button" class="${ctx.isAtk ? "active" : ""}" data-fgrp="atk">Attack<span class="hide-sm">&nbsp;(MID+FW)</span></button>
                    <button type="button" class="${!ctx.isAtk ? "active" : ""}" data-fgrp="def">Defense<span class="hide-sm">&nbsp;(DEF+GK)</span></button>
                  </div>
                </div>
                <div class="seg">
                  <button type="button" class="${!ctx.isFdr ? "active" : ""}" data-fmet="abs"><span class="hide-sm">Abs&nbsp;(</span>${ctx.isAtk ? "xG" : "CS%"}<span class="hide-sm">)</span></button>
                  <button type="button" class="${ctx.isFdr ? "active" : ""}" data-fmet="fdr"><span class="hide-sm">Pure&nbsp;</span>FDR</button>
                </div>
              </div>

              <div class="fix-grp-horizon">
                <div class="ctrl-group">
                  <span class="fix-lbl">Horizon</span>
                  <div class="seg">
                    <button type="button" class="${isP4 ? "active" : ""}" data-fpreset="4">4</button>
                    <button type="button" class="${isP6 ? "active" : ""}" data-fpreset="6">6</button>
                    <button type="button" class="${isP8 ? "active" : ""}" data-fpreset="8">8</button>
                    <button type="button" class="${isPRest ? "active" : ""}" data-fpreset="rest">Rest</button>
                  </div>
                </div>
                <div class="fix-range-wrap" id="fix-range-wrap" data-min="${ctx.minGw}" data-max="${ctx.maxGw}">
                  <span class="fix-lbl">Gameweeks</span>
                  <button type="button" class="fix-step" data-fshift="-1" ${ctx.startGw <= ctx.minGw ? "disabled" : ""} title="Shift window 1 GW earlier">◀</button>
                  <div class="fix-range-box">
                    <div class="fix-range-rail"></div>
                    <div class="fix-range-fill" id="fix-range-fill" style="left:${leftPct.toFixed(2)}%;width:${Math.max(0, rightPct - leftPct).toFixed(2)}%;"></div>
                    <input type="range" id="rng-fix-start" class="fix-range-input" min="${ctx.minGw}" max="${ctx.maxGw}" step="1" value="${ctx.startGw}" aria-label="Start Gameweek" style="z-index:${ctx.startGw >= ctx.maxGw ? 4 : 3};" />
                    <input type="range" id="rng-fix-end" class="fix-range-input" min="${ctx.minGw}" max="${ctx.maxGw}" step="1" value="${ctx.endGw}" aria-label="End Gameweek" style="z-index:${ctx.startGw >= ctx.maxGw ? 3 : 4};" />
                  </div>
                  <button type="button" class="fix-step" data-fshift="1" ${ctx.endGw >= ctx.maxGw ? "disabled" : ""} title="Shift window 1 GW later">▶</button>
                  <span class="fix-range-val" id="fix-range-val">${rangeTxt}</span>
                </div>
              </div>
            </div>

            <div class="fix-gw-chips">
              <span class="fix-lbl">Exclude:</span>
              ${gwChipsHtml}
              ${resetExHtml}
            </div>
          </div>
        </div>
      `;
    }

    function renderFixturesTab() {
      const meta = benchMeta();
      const ctx = buildFixturesTabData(meta);
      const unitLbl = calUnitShort(ctx.isAtk, ctx.isFdr);

      const selectedCode = (ui.fixSelectedClub && ctx.rows.some(r => r.code === ui.fixSelectedClub))
        ? ui.fixSelectedClub
        : null;
      const selRow = selectedCode ? (ctx.rows.find(r => r.code === selectedCode) || null) : null;

      const inspHtml = selRow ? `
        <div class="fix-insp-card">
          <div class="fix-insp-top">
            <div class="fix-insp-club">
              ${crestHTML(selRow.code, 20)}
              <span>${esc(selRow.name)}</span>
              <span class="badge b-bench">#${ctx.easeRankMap[selRow.code] || "—"} Cal</span>
            </div>
            <div class="fix-insp-stats tabular">
              <span>${esc(unitLbl)}: <strong class="c-primary">${fmtCalVal(selRow.calScore, ctx.isAtk, ctx.isFdr)}</strong></span>
              ${hasTeam ? `<span>You: <strong>${ctx.effectiveMode === "eo" ? selRow.you.toFixed(2) : Math.round(selRow.you)}</strong></span>` : ""}
              <span>${esc(meta.short)}: <strong>${selRow.bench.toFixed(2)}</strong></span>
              ${hasTeam ? `<span class="diff-pill ${selRow.delta > 0.05 ? "pos" : (selRow.delta < -0.05 ? "neg" : "neu")}">${fmtSignedDec(selRow.delta, 2)}</span>` : ""}
              <button type="button" class="fix-insp-close" id="btn-finsp-close" title="Close details">×</button>
            </div>
          </div>
          <div class="fix-run-pills">${renderFixtureRunPills(selRow, ctx)}</div>
          ${renderFixtureClubPlayersHtml(selRow, meta)}
        </div>
      ` : "";

      const tblRows = [...ctx.rows].sort((a, b) => {
        let va, vb;
        switch (ui.fixSortCol) {
          case "name": va = a.name; vb = b.name; break;
          case "you": va = a.you; vb = b.you; break;
          case "bench": va = a.bench; vb = b.bench; break;
          case "delta": va = a.delta; vb = b.delta; break;
          case "cal":
          default: va = a.calScore; vb = b.calScore; break;
        }
        if (typeof va === "string") return ui.fixSortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
        const na = (va === null || va === undefined || va === "") ? NaN : Number(va);
        const nb = (vb === null || vb === undefined || vb === "") ? NaN : Number(vb);
        if (!Number.isFinite(na) && !Number.isFinite(nb)) return 0;
        if (!Number.isFinite(na)) return 1;
        if (!Number.isFinite(nb)) return -1;
        return ui.fixSortAsc ? (na - nb) : (nb - na);
      });

      const fth = (col, lbl, cls = "", tip = "") => {
        const act = ui.fixSortCol === col;
        const arr = act ? (ui.fixSortAsc ? " ▲" : " ▼") : "";
        const titleAttr = tip ? ` title="${esc(tip)}"` : "";
        return `<th class="sortable ${cls}" data-fsort="${col}"${titleAttr}>${lbl}${arr}</th>`;
      };
      const fmtYouVal = v => hasTeam ? (ctx.effectiveMode === "eo" ? v.toFixed(2) : String(Math.round(v))) : "—";

      const tblBodyHtml = tblRows.map(r => {
        const isOpen = (ui.fixExpandedClub === r.code);
        const eCls = calEaseClass(r.calScore, ctx.avgCal);
        let html = `
          <tr class="p-row" data-fclub="${esc(r.code)}">
            <td>
              <div class="p-cell">
                ${crestHTML(r.code, 16)}
                <span class="p-name">${esc(r.name)}</span>
              </div>
            </td>
            <td class="ctr tabular"><span class="fix-cal-pill ${eCls}">${fmtCalVal(r.calScore, ctx.isAtk, ctx.isFdr)}</span></td>
            <td class="ctr tabular" style="font-weight:800;">${fmtYouVal(r.you)}</td>
            <td class="ctr tabular">${r.bench.toFixed(2)}</td>
            <td class="ctr tabular" style="${clubHeatStyle(r.delta)}">${hasTeam ? fmtSignedDec(r.delta, 2) : "—"}</td>
          </tr>
        `;
        if (isOpen) {
          html += `
            <tr class="det-row">
              <td colspan="5">
                <div class="fix-run-pills">${renderFixtureRunPills(r, ctx)}</div>
                ${renderFixtureClubPlayersHtml(r, meta)}
              </td>
            </tr>
          `;
        }
        return html;
      }).join("");

      const hdrTitle = `${ctx.isAtk ? "Attack" : "Defense"} · GW${ctx.startGw}–GW${ctx.endGw} (${ctx.activeGws.length} GWs)`;

      return `
        ${renderToolbarHtml(meta)}
        ${renderMyTeamDrawerHtml(meta)}
        ${renderFixControlsHtml(ctx)}

        <div class="fix-main-grid">
          <div class="card tbl-card fix-chart-card">
            <div class="section-hdr">
              <span>${esc(hdrTitle)}</span>
              <span class="tabular">Click crest to inspect / toggle</span>
            </div>
            <div class="fix-chart-body">
              ${renderFixtureQuadSVG(ctx, meta, selectedCode)}
              ${inspHtml}
            </div>
          </div>

          <div class="card tbl-card fix-tbl-card">
            <div class="section-hdr">
              <span>Fixture Exposure · ${esc(ctx.isAtk ? "Atk" : "Def")}</span>
              <span class="tabular">${esc(unitLbl)}</span>
            </div>
            <div class="tbl-wrap">
              <table class="tr-tbl fix-tbl">
                <thead>
                  <tr>
                    ${fth("name", "Club")}
                    ${fth("cal", unitLbl, "ctr", "Calendar fixture strength metric for selected GW window")}
                    ${fth("you", "You", "ctr", "Your exposure to this club")}
                    ${fth("bench", meta.short, "ctr", "Benchmark exposure to this club")}
                    ${fth("delta", "Δ", "ctr", "Delta: You − Benchmark")}
                  </tr>
                </thead>
                <tbody>${tblBodyHtml}</tbody>
              </table>
            </div>
          </div>
        </div>
      `;
    }

    function squadCalSummaryFor(sqMap, lvMap, isAtk, isFdr, ctx, effectiveMode) {
      const byTeam = FIX_CAL.by_team || {};
      const gwCount = Math.max(1, ctx.activeGws.length);
      let unitTotal = 0;
      let valSum = 0;
      let matchWtSum = 0;
      const src = (effectiveMode === "eo") ? lvMap : sqMap;
      Object.entries(src).forEach(([pidStr, pk]) => {
        const p = PMAP[Number(pidStr)];
        if (!p) return;
        const pIsAtk = (p.pos === "MID" || p.pos === "FW");
        if (pIsAtk !== isAtk) return;
        const unit = (effectiveMode === "eo") ? Number(pk.multiplier || 0) : 1;
        if (unit <= 0) return;
        unitTotal += unit;
        const winFix = (byTeam[p.team] || []).filter(f => f.gw >= ctx.startGw && f.gw <= ctx.endGw && !ctx.excludedSet.has(f.gw));
        if (isFdr) {
          winFix.forEach(f => {
            valSum += unit * Number(isAtk ? (f.xg_fdr || 0) : (f.cs_fdr || 0));
            matchWtSum += unit;
          });
        } else {
          winFix.forEach(f => {
            valSum += unit * Number(isAtk ? (f.xg || 0) : (f.cs || 0));
          });
        }
      });
      if (isFdr) return matchWtSum > 0 ? (valSum / matchWtSum) : 0;
      return unitTotal > 0 ? (valSum / (unitTotal * gwCount)) : 0;
    }

    function pickBestXIForGw(sqMap, gw, isFdr) {
      const byTeam = FIX_CAL.by_team || {};
      const byPos = { GK: [], DEF: [], MID: [], FW: [] };
      Object.keys(sqMap || {}).forEach(idStr => {
        const p = PMAP[Number(idStr)];
        if (!p || !byPos[p.pos]) return;
        const isAtk = (p.pos === "MID" || p.pos === "FW");
        const gwFixes = (byTeam[p.team] || []).filter(f => f.gw === gw);
        let raw = 0, norm = 0;
        if (gwFixes.length) {
          if (isAtk) {
            raw = isFdr
              ? (gwFixes.reduce((s, f) => s + Number(f.xg_fdr || 0), 0) / gwFixes.length)
              : gwFixes.reduce((s, f) => s + Number(f.xg || 0), 0);
            norm = isFdr ? raw : (raw / 1.35);
          } else {
            raw = isFdr
              ? (gwFixes.reduce((s, f) => s + Number(f.cs_fdr || 0), 0) / gwFixes.length)
              : gwFixes.reduce((s, f) => s + Number(f.cs || 0), 0);
            norm = isFdr ? raw : (raw / 28.0);
          }
        }
        byPos[p.pos].push({ p, raw, norm, isAtk });
      });

      const cmpCand = (a, b) => (b.norm - a.norm) || (b.raw - a.raw) || (b.p.cost - a.p.cost);
      Object.values(byPos).forEach(arr => arr.sort(cmpCand));

      const xi = [];
      const pickedIds = new Set();
      if (byPos.GK.length) {
        xi.push(byPos.GK[0]);
        pickedIds.add(byPos.GK[0].p.id);
      }

      const posCnt = { DEF: 0, MID: 0, FW: 0 };
      const posMax = { DEF: 5, MID: 5, FW: 3 };
      const takeMin = (pos, minN) => {
        for (let i = 0; i < byPos[pos].length && posCnt[pos] < minN; i++) {
          const c = byPos[pos][i];
          if (pickedIds.has(c.p.id)) continue;
          xi.push(c);
          pickedIds.add(c.p.id);
          posCnt[pos]++;
        }
      };
      takeMin("DEF", 3);
      takeMin("FW", 1);

      const outCands = [...byPos.DEF, ...byPos.MID, ...byPos.FW]
        .filter(c => !pickedIds.has(c.p.id))
        .sort(cmpCand);
      let outTotal = posCnt.DEF + posCnt.MID + posCnt.FW;
      for (let i = 0; i < outCands.length && outTotal < 10; i++) {
        const c = outCands[i];
        if (posCnt[c.p.pos] >= posMax[c.p.pos]) continue;
        xi.push(c);
        pickedIds.add(c.p.id);
        posCnt[c.p.pos]++;
        outTotal++;
      }

      let atkSum = 0, atkCount = 0, defSum = 0, defCount = 0;
      xi.forEach(c => {
        if (c.isAtk) { atkSum += c.raw; atkCount++; }
        else { defSum += c.raw; defCount++; }
      });
      return {
        atkAvg: atkCount > 0 ? (atkSum / atkCount) : 0,
        defAvg: defCount > 0 ? (defSum / defCount) : 0,
        atkCount,
        defCount,
      };
    }

    function renderH2HGwChartSVG(ctx, gwSeries, isAtkOverride = null, compact = false) {
      const grpAtk = (isAtkOverride !== null) ? Boolean(isAtkOverride) : ctx.isAtk;
      const winW = window.innerWidth || 1200;
      const isMob = winW <= 640;
      const W = isMob
        ? Math.max(320, Math.round(winW - 26))
        : (winW >= 1024 ? Math.max(520, Math.round(winW * 0.48)) : Math.max(520, Math.round(winW - 40)));
      const H = compact ? (isMob ? 156 : 178) : (isMob ? 248 : 298);
      const PL = isMob ? 38 : 46, PR = 14, PT = compact ? 18 : 24, PB = compact ? 26 : 30;
      const PW = W - PL - PR;
      const PH = H - PT - PB;

      const vals = gwSeries.flatMap(d => [d.youVal, d.rivVal]);
      const rawMin = vals.length ? Math.min(...vals) : 0;
      const rawMax = vals.length ? Math.max(...vals) : 1;
      const yMin = ctx.isFdr ? Math.max(0, Math.floor((rawMin - 0.12) * 10) / 10) : 0;
      const yMax = ctx.isFdr
        ? Math.max(yMin + 0.25, rawMax + 0.12)
        : Math.max(grpAtk ? 1.5 : 35, rawMax) * 1.15;
      const ySpan = Math.max(1e-6, yMax - yMin);
      const sy = v => PT + PH - ((Math.max(yMin, v) - yMin) / ySpan) * PH;

      const isCsAbs = (!grpAtk && !ctx.isFdr);
      const fmtY = v => isCsAbs ? `${v.toFixed(0)}%` : (ctx.isFdr ? v.toFixed(2) : v.toFixed(1));
      const fmtBar = v => isCsAbs ? `${v.toFixed(0)}%` : v.toFixed(2);

      let gridHtml = "";
      for (let i = 0; i <= 4; i++) {
        const v = yMin + (ySpan * i) / 4;
        const py = sy(v);
        gridHtml += `<line x1="${PL}" y1="${py.toFixed(1)}" x2="${PL + PW}" y2="${py.toFixed(1)}" stroke="currentColor" stroke-opacity="0.09" shape-rendering="crispEdges" />`;
        gridHtml += `<text x="${PL - 6}" y="${(py + 3.5).toFixed(1)}" text-anchor="end" font-size="${isMob ? 9.5 : 10.5}" font-weight="600" fill="var(--muted)">${fmtY(v)}</text>`;
      }

      const n = Math.max(1, gwSeries.length);
      const slotW = PW / n;
      const barW = Math.max(5, Math.min(28, slotW * 0.36));
      const gap = Math.max(2, Math.min(6, slotW * 0.08));
      const showNums = n <= 9;
      const unitHint = ctx.isFdr ? "FDR" : (grpAtk ? "xG/ply" : "CS%/ply");
      const numFs = compact ? (isMob ? 8.5 : 9.5) : (isMob ? 9.5 : 10.5);

      let barsHtml = "";
      gwSeries.forEach((d, idx) => {
        const cx = PL + slotW * (idx + 0.5);
        const y1 = sy(d.youVal);
        const h1 = Math.max(2, PT + PH - y1);
        const y2 = sy(d.rivVal);
        const h2 = Math.max(2, PT + PH - y2);
        const x1 = cx - gap * 0.5 - barW;
        const x2 = cx + gap * 0.5;
        const tip = `GW${d.gw}: You ${fmtBar(d.youVal)} ${unitHint} (${d.youCnt} ply) vs Rival ${fmtBar(d.rivVal)} ${unitHint} (${d.rivCnt} ply)`;
        barsHtml += `
          <g>
            <title>${esc(tip)}</title>
            <rect x="${x1.toFixed(1)}" y="${y1.toFixed(1)}" width="${barW.toFixed(1)}" height="${h1.toFixed(1)}" rx="3" fill="var(--primary)" fill-opacity="0.92" />
            <rect x="${x2.toFixed(1)}" y="${y2.toFixed(1)}" width="${barW.toFixed(1)}" height="${h2.toFixed(1)}" rx="3" fill="var(--amber)" fill-opacity="0.90" />
            ${showNums ? `
              <text x="${(x1 + barW / 2).toFixed(1)}" y="${Math.max(PT + 9, y1 - 4).toFixed(1)}" text-anchor="middle" font-size="${numFs}" font-weight="800" fill="var(--primary)">${fmtBar(d.youVal)}</text>
              <text x="${(x2 + barW / 2).toFixed(1)}" y="${Math.max(PT + 9, y2 - 4).toFixed(1)}" text-anchor="middle" font-size="${numFs}" font-weight="800" fill="var(--amber)">${fmtBar(d.rivVal)}</text>
            ` : ""}
            <text x="${cx.toFixed(1)}" y="${PT + PH + 15}" text-anchor="middle" font-size="${n > 14 ? 8.5 : (isMob ? 9.5 : 10.5)}" font-weight="700" fill="var(--muted)">GW${d.gw}</text>
          </g>
        `;
      });

      return `
        <svg class="h2h-gw-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="GW-by-GW Calendar Comparison">
          ${gridHtml}
          <line x1="${PL}" y1="${PT + PH}" x2="${PL + PW}" y2="${PT + PH}" stroke="var(--border)" stroke-width="1" shape-rendering="crispEdges" />
          ${barsHtml}
        </svg>
      `;
    }

    function chipShortName(name) {
      const s = String(name || "").toLowerCase();
      if (s === "wildcard") return "WC";
      if (s === "freehit") return "FH";
      if (s === "bboost") return "BB";
      if (s === "3xc") return "TC";
      return String(name || "").toUpperCase();
    }

    function renderPitchBgSVG(uid) {
      const clipId = `h2hPitchClip-${uid}`;
      const lineStroke = "rgba(255, 255, 255, 0.72)";
      const bandA = "rgba(16, 185, 129, 0.18)";
      const bandB = "rgba(5, 150, 105, 0.30)";
      const bands = [
        [14, 52, bandA], [52, 92, bandB], [92, 136, bandA], [136, 182, bandB], [182, 232, bandA],
        [232, 286, bandB], [286, 342, bandA], [342, 400, bandB], [400, 444, bandA], [444, 486, bandB],
      ];
      const stripes = bands.map(([y1, y2, fill]) =>
        `<rect x="0" y="${y1}" width="600" height="${y2 - y1}" fill="${fill}" />`
      ).join("");
      return `
        <svg class="h2h-pitch-bg" viewBox="0 0 600 500" preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <clipPath id="${clipId}">
              <polygon points="70,14 530,14 590,486 10,486" />
            </clipPath>
          </defs>
          <g clip-path="url(#${clipId})">
            ${stripes}
          </g>
          <g fill="none" stroke="${lineStroke}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round">
            <!-- Perspective outer field boundary -->
            <polygon points="70,14 530,14 590,486 10,486" stroke-width="2.1" />
            <!-- Halfway line & perspective center circle -->
            <line x1="42.3" y1="232" x2="557.7" y2="232" />
            <ellipse cx="300" cy="232" rx="64" ry="34" />
            <circle cx="300" cy="232" r="3" fill="${lineStroke}" stroke="none" />
            <!-- Top penalty area, 6-yard box & arc -->
            <polygon points="166.6,14 433.4,14 438.7,86 161.3,86" />
            <polygon points="240.2,14 359.8,14 360.6,38 239.4,38" />
            <circle cx="300" cy="62" r="2.6" fill="${lineStroke}" stroke="none" />
            <path d="M 248 86 Q 300 108 352 86" />
            <!-- Bottom penalty area, 6-yard box & arc (wider/closer in perspective) -->
            <polygon points="138.4,396 461.6,396 468.2,486 131.8,486" />
            <polygon points="225.7,454 374.3,454 375.4,486 224.6,486" />
            <circle cx="300" cy="424" r="3" fill="${lineStroke}" stroke="none" />
            <path d="M 240 396 Q 300 370 360 396" />
            <!-- Corner arcs -->
            <path d="M 84 14 Q 82 24 68 25" />
            <path d="M 516 14 Q 518 24 532 25" />
            <path d="M 11 471 Q 24 472 25 486" />
            <path d="M 589 471 Q 576 472 575 486" />
          </g>
        </svg>
      `;
    }

    let H2H_PTS_TIPS = [];

    function renderH2HSeasonPointsSVG(myTeam, rivTeam) {
      H2H_PTS_TIPS = [];
      const yHist = Array.isArray(myTeam?.history) ? myTeam.history : [];
      const rHist = Array.isArray(rivTeam?.history) ? rivTeam.history : [];
      const yChips = Array.isArray(myTeam?.chips) ? myTeam.chips : [];
      const rChips = Array.isArray(rivTeam?.chips) ? rivTeam.chips : [];

      const yMap = Object.fromEntries(yHist.map(h => [Number(h.gw), h]));
      const rMap = Object.fromEntries(rHist.map(h => [Number(h.gw), h]));
      const gws = [...new Set([...Object.keys(yMap), ...Object.keys(rMap)].map(Number).filter(g => g > 0))].sort((a, b) => a - b);

      if (!gws.length) {
        return `<div class="empty-box" style="padding:18px;">Season GW history is not available yet.</div>`;
      }

      const yChipByGw = {};
      yChips.forEach(c => {
        const g = Number(c.gw);
        if (!yChipByGw[g]) yChipByGw[g] = [];
        yChipByGw[g].push(chipShortName(c.name));
      });
      const rChipByGw = {};
      rChips.forEach(c => {
        const g = Number(c.gw);
        if (!rChipByGw[g]) rChipByGw[g] = [];
        rChipByGw[g].push(chipShortName(c.name));
      });

      const winW = window.innerWidth || 1200;
      const isMob = winW <= 640;
      const W = isMob
        ? Math.max(320, Math.round(winW - 26))
        : (winW >= 1024 ? Math.max(520, Math.round(winW * 0.48)) : Math.max(520, Math.round(winW - 40)));
      const H = isMob ? 235 : 275;
      const PL = isMob ? 38 : 48, PR = 28, PT = 26, PB = 30;
      const PW = W - PL - PR;
      const PH = H - PT - PB;
      const n = gws.length;
      const xFs = isMob ? (n > 22 ? 7.8 : (n > 12 ? 8.8 : 9.5)) : (n > 26 ? 8.8 : (n > 14 ? 9.8 : 10.5));
      const useNumX = n > 10;

      if (ui.h2hPtsMode === "gw") {
        // Paired GW points bars
        const vals = [];
        gws.forEach(g => {
          if (yMap[g]) vals.push(Number(yMap[g].points || 0));
          if (rMap[g]) vals.push(Number(rMap[g].points || 0));
        });
        const yMax = Math.max(40, ...(vals.length ? vals : [60])) * 1.18;
        const sy = v => PT + PH - (Math.max(0, v) / yMax) * PH;

        let gridHtml = "";
        for (let i = 0; i <= 4; i++) {
          const v = (yMax * i) / 4;
          const py = sy(v);
          gridHtml += `<line x1="${PL}" y1="${py.toFixed(1)}" x2="${PL + PW}" y2="${py.toFixed(1)}" stroke="currentColor" stroke-opacity="0.09" shape-rendering="crispEdges" />`;
          gridHtml += `<text x="${PL - 6}" y="${(py + 3.5).toFixed(1)}" text-anchor="end" font-size="${isMob ? 9.5 : 10.5}" font-weight="600" fill="var(--muted)">${Math.round(v)}</text>`;
        }

        const slotW = PW / Math.max(1, n);
        const barW = Math.max(3.5, Math.min(16, slotW * 0.34));
        const gap = Math.max(1.5, Math.min(4, slotW * 0.08));
        let barsHtml = "";
        let hitsHtml = "";

        gws.forEach((g, idx) => {
          const yh = yMap[g];
          const rh = rMap[g];
          const yPts = yh ? Number(yh.points || 0) : 0;
          const rPts = rh ? Number(rh.points || 0) : 0;
          const yTot = yh ? Number(yh.total_points || 0) : 0;
          const rTot = rh ? Number(rh.total_points || 0) : 0;
          const yHit = yh ? Number(yh.hit || 0) : 0;
          const rHit = rh ? Number(rh.hit || 0) : 0;
          const cx = PL + slotW * (idx + 0.5);
          const x1 = cx - gap * 0.5 - barW;
          const x2 = cx + gap * 0.5;
          const y1 = sy(yPts), h1 = Math.max(2, PT + PH - y1);
          const y2 = sy(rPts), h2 = Math.max(2, PT + PH - y2);
          const yC = yChipByGw[g] ? yChipByGw[g].join("+") : "";
          const rC = rChipByGw[g] ? rChipByGw[g].join("+") : "";

          const tipIdx = H2H_PTS_TIPS.length;
          H2H_PTS_TIPS.push({
            g, gap: yTot - rTot, yPts, rPts, gwDiff: (yPts - yHit) - (rPts - rHit),
            rawDiff: yPts - rPts, yTot, rTot, yC, rC, yHit, rHit,
            px: cx, py: Math.min(y1, y2), w: W, h: H, pt: PT, pb: PT + PH, dotColor: (yPts >= rPts ? "var(--primary)" : "var(--amber)"),
          });

          const chipOnBar = (chipTxt, bx, by, colorCss) => {
            if (!chipTxt) return "";
            const pw = Math.max(18, chipTxt.length * 6.5 + 6);
            const pyPos = Math.max(PT + 8, by - 9);
            return `<rect x="${(bx + barW / 2 - pw / 2).toFixed(1)}" y="${(pyPos - 7).toFixed(1)}" width="${pw}" height="12.5" rx="6" fill="${colorCss}" /><text x="${(bx + barW / 2).toFixed(1)}" y="${(pyPos + 2).toFixed(1)}" text-anchor="middle" font-size="8" font-weight="800" fill="#fff">${esc(chipTxt)}</text>`;
          };

          barsHtml += `
            <g>
              <rect x="${x1.toFixed(1)}" y="${y1.toFixed(1)}" width="${barW.toFixed(1)}" height="${h1.toFixed(1)}" rx="2.5" fill="var(--primary)" fill-opacity="0.92" />
              <rect x="${x2.toFixed(1)}" y="${y2.toFixed(1)}" width="${barW.toFixed(1)}" height="${h2.toFixed(1)}" rx="2.5" fill="var(--amber)" fill-opacity="0.90" />
              ${chipOnBar(yC, x1, y1, "var(--primary)")}
              ${chipOnBar(rC, x2, y2, "var(--amber)")}
              <text x="${cx.toFixed(1)}" y="${PT + PH + 16}" text-anchor="middle" font-size="${xFs}" font-weight="700" fill="var(--muted)">${useNumX ? g : "GW" + g}</text>
            </g>
          `;
          hitsHtml += `<rect class="h2h-pts-hit" data-h2h-ptsi="${tipIdx}" x="${(PL + slotW * idx).toFixed(1)}" y="${PT}" width="${slotW.toFixed(1)}" height="${PH}" fill="transparent" style="cursor:crosshair;" />`;
        });

        return `
          <div class="h2h-pts-wrap" id="h2h-pts-wrap">
            <svg class="h2h-gw-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="GW-by-GW Points and Chips">
              ${gridHtml}
              <line x1="${PL}" y1="${PT + PH}" x2="${PL + PW}" y2="${PT + PH}" stroke="var(--border)" stroke-width="1" shape-rendering="crispEdges" />
              ${useNumX ? `<text x="${PL - 12}" y="${PT + PH + 16}" text-anchor="end" font-size="${isMob ? 8.5 : 9.5}" font-weight="700" fill="var(--muted)">GW</text>` : ""}
              ${barsHtml}
              <line id="h2h-pts-vline" x1="0" y1="${PT}" x2="0" y2="${PT + PH}" stroke="var(--primary)" stroke-opacity="0.45" stroke-width="1.2" stroke-dasharray="3 2" visibility="hidden" pointer-events="none" />
              ${hitsHtml}
            </svg>
            <div class="h2h-pts-tip" id="h2h-pts-tip"></div>
          </div>
        `;
      }

      // Default mode: Cumulative Points Gap (You - Rival) with split area fill & chip markers
      const gapPts = [];
      gws.forEach((g, idx) => {
        const yh = yMap[g];
        const rh = rMap[g];
        if (!yh || !rh) return;
        const yTot = Number(yh.total_points || 0);
        const rTot = Number(rh.total_points || 0);
        gapPts.push({
          g, idx, gap: yTot - rTot, yTot, rTot,
          yPts: Number(yh.points || 0), rPts: Number(rh.points || 0),
          yHit: Number(yh.hit || 0), rHit: Number(rh.hit || 0),
          yC: yChipByGw[g] ? yChipByGw[g].join("+") : "",
          rC: rChipByGw[g] ? rChipByGw[g].join("+") : "",
        });
      });

      if (!gapPts.length) {
        return `<div class="empty-box" style="padding:18px;">Both managers need GW history to plot points gap.</div>`;
      }

      const gVals = gapPts.map(d => d.gap);
      const minG = Math.min(0, ...gVals);
      const maxG = Math.max(0, ...gVals);
      const padG = Math.max(12, Math.round((maxG - minG) * 0.22));
      const yMin = Math.floor((minG - padG) / 10) * 10;
      const yMax = Math.ceil((maxG + padG) / 10) * 10;
      const ySpan = Math.max(20, yMax - yMin);

      const sx = idx => n === 1 ? (PL + PW / 2) : (PL + (idx / (n - 1)) * PW);
      const sy = v => PT + PH - ((v - yMin) / ySpan) * PH;
      const zeroY = sy(0);

      let gridHtml = "";
      for (let i = 0; i <= 4; i++) {
        const v = Math.round(yMin + (ySpan * i) / 4);
        const py = sy(v);
        gridHtml += `<line x1="${PL}" y1="${py.toFixed(1)}" x2="${PL + PW}" y2="${py.toFixed(1)}" stroke="currentColor" stroke-opacity="0.08" shape-rendering="crispEdges" />`;
        const lbl = v > 0 ? `+${v}` : String(v);
        gridHtml += `<text x="${PL - 6}" y="${(py + 3.5).toFixed(1)}" text-anchor="end" font-size="${isMob ? 9.5 : 10.5}" font-weight="600" fill="var(--muted)">${lbl}</text>`;
      }

      const xLabelsHtml = gws.map((g, idx) =>
        `<text x="${sx(idx).toFixed(1)}" y="${PT + PH + 16}" text-anchor="middle" font-size="${xFs}" font-weight="700" fill="var(--muted)">${useNumX ? g : "GW" + g}</text>`
      ).join("");

      const lineCoords = gapPts.map(d => `${sx(d.idx).toFixed(1)},${sy(d.gap).toFixed(1)}`);
      const firstX = sx(gapPts[0].idx).toFixed(1);
      const lastX = sx(gapPts[gapPts.length - 1].idx).toFixed(1);
      const areaCoords = `${firstX},${zeroY.toFixed(1)} ${lineCoords.join(" ")} ${lastX},${zeroY.toFixed(1)}`;

      let nodesHtml = "";
      let hitsHtml = "";
      const hitStep = n > 1 ? (PW / (n - 1)) : PW;

      gapPts.forEach((d, i) => {
        const px = sx(d.idx);
        const py = sy(d.gap);
        const isPos = d.gap >= 0;
        const dotColor = isPos ? "var(--primary)" : "var(--amber)";
        const dotR = (d.yC || d.rC || i === gapPts.length - 1) ? 4.2 : 3.0;

        const tipIdx = H2H_PTS_TIPS.length;
        H2H_PTS_TIPS.push({
          g: d.g, gap: d.gap, yPts: d.yPts, rPts: d.rPts,
          gwDiff: (d.yPts - d.yHit) - (d.rPts - d.rHit), rawDiff: d.yPts - d.rPts,
          yTot: d.yTot, rTot: d.rTot, yC: d.yC, rC: d.rC, yHit: d.yHit, rHit: d.rHit,
          px, py, w: W, h: H, pt: PT, pb: PT + PH, dotColor,
        });

        const renderChipPill = (txt, colorCss, yOff) => {
          if (!txt) return "";
          const pillY = Math.max(PT + 9, Math.min(PT + PH - 6, py + yOff));
          const pw = Math.max(22, txt.length * 7 + 8);
          return `
            <rect x="${(px - pw / 2).toFixed(1)}" y="${(pillY - 7.5).toFixed(1)}" width="${pw}" height="14" rx="7" fill="${colorCss}" />
            <text x="${px.toFixed(1)}" y="${(pillY + 2.5).toFixed(1)}" text-anchor="middle" font-size="8.8" font-weight="800" fill="#ffffff">${esc(txt)}</text>
          `;
        };

        const endLabel = (i === gapPts.length - 1)
          ? `<text x="${(px + 6).toFixed(1)}" y="${(py + 3.5).toFixed(1)}" text-anchor="start" font-size="10.5" font-weight="800" fill="${dotColor}">${d.gap >= 0 ? "+" : ""}${d.gap}</text>`
          : "";

        nodesHtml += `
          <g>
            <circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="${dotR}" fill="${dotColor}" stroke="var(--card)" stroke-width="1.3" />
            ${renderChipPill(d.yC, "var(--primary)", -14)}
            ${renderChipPill(d.rC, "var(--amber)", 15)}
            ${endLabel}
          </g>
        `;

        const hx = Math.max(PL - 8, px - hitStep * 0.5);
        const hw = Math.min(PL + PW + 12, px + hitStep * 0.5) - hx;
        hitsHtml += `<rect class="h2h-pts-hit" data-h2h-ptsi="${tipIdx}" x="${hx.toFixed(1)}" y="${PT}" width="${Math.max(8, hw).toFixed(1)}" height="${PH}" fill="transparent" style="cursor:crosshair;" />`;
      });

      return `
        <div class="h2h-pts-wrap" id="h2h-pts-wrap">
          <svg class="h2h-gw-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Cumulative Points Gap and Chips">
            <defs>
              <clipPath id="h2hGapPosClip">
                <rect x="${PL}" y="${PT}" width="${PW}" height="${Math.max(0, zeroY - PT).toFixed(1)}" />
              </clipPath>
              <clipPath id="h2hGapNegClip">
                <rect x="${PL}" y="${zeroY.toFixed(1)}" width="${PW}" height="${Math.max(0, PT + PH - zeroY).toFixed(1)}" />
              </clipPath>
            </defs>
            ${gridHtml}
            <polygon points="${areaCoords}" fill="rgba(2, 132, 199, 0.16)" clip-path="url(#h2hGapPosClip)" />
            <polygon points="${areaCoords}" fill="rgba(217, 119, 6, 0.16)" clip-path="url(#h2hGapNegClip)" />
            <line x1="${PL}" y1="${zeroY.toFixed(1)}" x2="${PL + PW}" y2="${zeroY.toFixed(1)}" stroke="var(--muted)" stroke-width="1.3" stroke-dasharray="4 3" stroke-opacity="0.7" shape-rendering="crispEdges" />
            <line x1="${PL}" y1="${PT + PH}" x2="${PL + PW}" y2="${PT + PH}" stroke="var(--border)" stroke-width="1" shape-rendering="crispEdges" />
            ${useNumX ? `<text x="${PL - 12}" y="${PT + PH + 16}" text-anchor="end" font-size="${isMob ? 8.5 : 9.5}" font-weight="700" fill="var(--muted)">GW</text>` : ""}
            ${xLabelsHtml}
            ${gapPts.length >= 2 ? `<polyline fill="none" stroke="var(--text)" stroke-opacity="0.78" stroke-width="2.3" stroke-linejoin="round" stroke-linecap="round" points="${lineCoords.join(" ")}" />` : ""}
            <line id="h2h-pts-vline" x1="0" y1="${PT}" x2="0" y2="${PT + PH}" stroke="var(--primary)" stroke-opacity="0.45" stroke-width="1.2" stroke-dasharray="3 2" visibility="hidden" pointer-events="none" />
            ${nodesHtml}
            <circle id="h2h-pts-hdot" cx="0" cy="0" r="5.2" fill="var(--primary)" stroke="var(--card)" stroke-width="2" visibility="hidden" pointer-events="none" />
            ${hitsHtml}
          </svg>
          <div class="h2h-pts-tip" id="h2h-pts-tip"></div>
        </div>
      `;
    }

    function renderH2HTab() {
      const meta = benchMeta();
      const ctx = buildFixturesTabData(meta);
      const effectiveMode = ctx.effectiveMode;
      const byTeam = FIX_CAL.by_team || {};

      const rivWarn = RIVAL_TEAM_ERR
        ? `<div class="banner banner-warn">Rival team error: ${esc(RIVAL_TEAM_ERR)}</div>`
        : "";

      if (!hasTeam || !hasRival) {
        return `
          ${renderToolbarHtml(meta)}
          ${rivWarn}
          <div class="card empty-box">
            ${!hasTeam ? "Enter your <b>FPL Manager ID</b> above and load your squad.<br/>" : ""}
            ${!hasRival ? "Select a rival from your active <b>Mini-League</b> above or enter any <b>Rival FPL Manager ID</b> to compare both squads head-to-head against benchmark ownership and upcoming fixtures." : ""}
          </div>
        `;
      }

      // Compute H2H KPIs
      const youIds = new Set(Object.keys(squadPickMap).map(Number));
      const rivIds = new Set(Object.keys(rivalSquadMap).map(Number));
      let sharedCount = 0;
      youIds.forEach(id => { if (rivIds.has(id)) sharedCount++; });

      const teamAvgOwn = (sqMap, lvMap) => {
        const src = (effectiveMode === "eo") ? lvMap : sqMap;
        let wt = 0, sum = 0;
        Object.entries(src).forEach(([idStr, pk]) => {
          const p = PMAP[Number(idStr)];
          if (!p) return;
          const u = (effectiveMode === "eo") ? Number(pk.multiplier || 0) : 1;
          if (u <= 0) return;
          wt += u;
          sum += u * benchPctFor(p, meta);
        });
        return wt > 0 ? (sum / wt) : 0;
      };
      const youAvgOwn = teamAvgOwn(squadPickMap, livePickMap);
      const rivAvgOwn = teamAvgOwn(rivalSquadMap, rivalLiveMap);

      const gwPicks = ctx.activeGws.map(gw => ({
        gw,
        you: pickBestXIForGw(squadPickMap, gw, ctx.isFdr),
        riv: pickBestXIForGw(rivalSquadMap, gw, ctx.isFdr),
      }));
      const gwN = Math.max(1, gwPicks.length);
      const youAtkCal = gwPicks.reduce((s, d) => s + d.you.atkAvg, 0) / gwN;
      const rivAtkCal = gwPicks.reduce((s, d) => s + d.riv.atkAvg, 0) / gwN;
      const youDefCal = gwPicks.reduce((s, d) => s + d.you.defAvg, 0) / gwN;
      const rivDefCal = gwPicks.reduce((s, d) => s + d.riv.defAvg, 0) / gwN;
      const avgYouAtkCnt = gwPicks.reduce((s, d) => s + d.you.atkCount, 0) / gwN;
      const avgRivAtkCnt = gwPicks.reduce((s, d) => s + d.riv.atkCount, 0) / gwN;
      const avgYouDefCnt = gwPicks.reduce((s, d) => s + d.you.defCount, 0) / gwN;
      const avgRivDefCnt = gwPicks.reduce((s, d) => s + d.riv.defCount, 0) / gwN;

      const ptsGap = Number(MY_TEAM.overall_points || 0) - Number(RIVAL_TEAM.overall_points || 0);
      const fhWarnYou = MY_TEAM.free_hit_active ? `<span class="badge b-ml">FH GW${MY_TEAM.current_gw} → GW${MY_TEAM.picks_gw}</span>` : "";
      const fhWarnRiv = RIVAL_TEAM.free_hit_active ? `<span class="badge b-ml">FH GW${RIVAL_TEAM.current_gw} → GW${RIVAL_TEAM.picks_gw}</span>` : "";

      const winW = window.innerWidth || 1200;
      const isMob = winW <= 640;
      const rankStr = t => isMob ? fmtCompactRank(t.overall_rank) : fmtNum(t.overall_rank);
      const ftPill = t => (t && t.free_transfers != null)
        ? `<span class="h2h-ft-pill tabular" title="Estimated Free Transfers entering next GW">${Number(t.free_transfers)} FT</span>`
        : "";

      const matchupCard = `
        <div class="card h2h-vs-card">
          <div class="h2h-side">
            <span class="h2h-side-tag c-primary"><span class="h2h-dot-you"></span>You ${ftPill(MY_TEAM)} ${fhWarnYou}</span>
            <div class="h2h-side-name">${esc(MY_TEAM.team_name)}</div>
            <div class="h2h-side-info">
              <div class="h2h-side-sub">
                ${flagHTML(MY_TEAM.region_code, MY_TEAM.region_name, isMob ? 12 : 14)}<span class="h2h-mgr-name">${esc(MY_TEAM.manager_name)}</span>
              </div>
              <span class="h2h-info-sep hide-sm">·</span>
              <div class="h2h-side-stats tabular">
                <b>${fmtNum(MY_TEAM.overall_points)} pts</b> · OR ${rankStr(MY_TEAM)}
              </div>
            </div>
          </div>
          <div class="h2h-vs-mid">
            <span class="h2h-vs-badge">VS</span>
            <span class="h2h-pts-gap tabular ${ptsGap >= 0 ? "c-green" : "c-red"}">${ptsGap >= 0 ? "+" : "-"}${fmtNum(Math.abs(ptsGap))}<span class="hide-sm"> pts</span></span>
          </div>
          <div class="h2h-side right">
            <span class="h2h-side-tag" style="color:var(--amber);"><span class="h2h-dot-riv"></span>Rival ${ftPill(RIVAL_TEAM)} ${fhWarnRiv}</span>
            <div class="h2h-side-name">${esc(RIVAL_TEAM.team_name)}</div>
            <div class="h2h-side-info">
              <div class="h2h-side-sub">
                ${flagHTML(RIVAL_TEAM.region_code, RIVAL_TEAM.region_name, isMob ? 12 : 14)}<span class="h2h-mgr-name">${esc(RIVAL_TEAM.manager_name)}</span>
              </div>
              <span class="h2h-info-sep hide-sm">·</span>
              <div class="h2h-side-stats tabular">
                <b>${fmtNum(RIVAL_TEAM.overall_points)} pts</b> · OR ${rankStr(RIVAL_TEAM)}
              </div>
            </div>
          </div>
        </div>
      `;

      const kpisHtml = `
        <div class="kpi-grid">
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Squad Overlap</span></div>
            <div class="kpi-val tabular c-primary">${sharedCount} / 15</div>
            <div class="kpi-sub tabular">${((sharedCount / 15) * 100).toFixed(0)}% shared · ${15 - sharedCount} diffs each</div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Template Backing</span><span>${esc(meta.short)}</span></div>
            <div class="kpi-val tabular">${youAvgOwn.toFixed(1)}% vs ${rivAvgOwn.toFixed(1)}%</div>
            <div class="kpi-sub tabular">${fmtSignedPct(youAvgOwn - rivAvgOwn, 1)} vs rival</div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Attack Cal</span><span>GW${ctx.startGw}–${ctx.endGw}</span></div>
            <div class="kpi-val tabular">${youAtkCal.toFixed(2)} vs ${rivAtkCal.toFixed(2)}</div>
            <div class="kpi-sub tabular">${ctx.isFdr ? "Att FDR" : "Best-XI xG/ply"} · ${avgYouAtkCnt.toFixed(1)} vs ${avgRivAtkCnt.toFixed(1)} ply</div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Defense Cal</span><span>GW${ctx.startGw}–${ctx.endGw}</span></div>
            <div class="kpi-val tabular">${fmtCalVal(youDefCal, false, ctx.isFdr)} vs ${fmtCalVal(rivDefCal, false, ctx.isFdr)}</div>
            <div class="kpi-sub tabular">${ctx.isFdr ? "Def FDR" : "Best-XI CS%/ply"} · ${avgYouDefCnt.toFixed(1)} vs ${avgRivDefCnt.toFixed(1)} ply</div>
          </div>
        </div>
      `;

      // Unified player comparison rows
      const teamCalCache = {};
      const getPlayerCalVal = (p) => {
        const pAtk = (p.pos === "MID" || p.pos === "FW");
        const ck = `${p.team}|${pAtk ? 1 : 0}|${ctx.isFdr ? 1 : 0}`;
        if (teamCalCache[ck] !== undefined) return teamCalCache[ck];
        const winFix = (byTeam[p.team] || []).filter(f => f.gw >= ctx.startGw && f.gw <= ctx.endGw && !ctx.excludedSet.has(f.gw));
        let sum = 0;
        winFix.forEach(f => { sum += fixSingleMetricVal(f, pAtk, ctx.isFdr); });
        const denom = ctx.isFdr ? Math.max(1, winFix.length) : Math.max(1, ctx.activeGws.length);
        const val = winFix.length ? (sum / denom) : 0;
        teamCalCache[ck] = { val, pAtk, winFix };
        return teamCalCache[ck];
      };

      const unionRowsAll = [];
      PLAYERS.forEach(p => {
        const yHas = effectiveMode === "eo"
          ? Boolean((livePickMap[p.id] && Number(livePickMap[p.id].multiplier || 0) > 0) || squadPickMap[p.id])
          : Boolean(squadPickMap[p.id]);
        const rHas = effectiveMode === "eo"
          ? Boolean((rivalLiveMap[p.id] && Number(rivalLiveMap[p.id].multiplier || 0) > 0) || rivalSquadMap[p.id])
          : Boolean(rivalSquadMap[p.id]);
        if (!yHas && !rHas) return;
        const youPct = myPctFor(p.id);
        const rivPct = rivalPctFor(p.id);
        const bp = benchPctFor(p, meta);
        const calObj = getPlayerCalVal(p);
        const isDiff = (yHas !== rHas) || (effectiveMode === "eo" && Math.abs(youPct - rivPct) > 0.5);
        unionRowsAll.push({
          p, yHas, rHas, youPct, rivPct, bp, isDiff,
          calVal: calObj.val,
          pAtk: calObj.pAtk,
          winFix: calObj.winFix,
        });
      });

      const diffsCount = unionRowsAll.filter(r => r.isDiff).length;
      const sharedRowsCount = unionRowsAll.filter(r => r.yHas && r.rHas).length;

      let pFiltered = unionRowsAll.filter(r => {
        if (ui.h2hFilter === "diffs" && !r.isDiff) return false;
        if (ui.h2hFilter === "shared" && !(r.yHas && r.rHas)) return false;
        if (ui.h2hPos !== "ALL" && r.p.pos !== ui.h2hPos) return false;
        return true;
      });

      pFiltered.sort((a, b) => {
        let va, vb;
        switch (ui.h2hSortCol) {
          case "name": va = a.p.name; vb = b.p.name; break;
          case "you": va = a.youPct; vb = b.youPct; break;
          case "rival": va = a.rivPct; vb = b.rivPct; break;
          case "cal": va = a.calVal; vb = b.calVal; break;
          case "bench":
          default: va = a.bp; vb = b.bp; break;
        }
        if (typeof va === "string") return ui.h2hSortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
        const na = (va === null || va === undefined || va === "") ? NaN : Number(va);
        const nb = (vb === null || vb === undefined || vb === "") ? NaN : Number(vb);
        if (!Number.isFinite(na) && !Number.isFinite(nb)) return b.bp - a.bp;
        if (!Number.isFinite(na)) return 1;
        if (!Number.isFinite(nb)) return -1;
        const diff = ui.h2hSortAsc ? (na - nb) : (nb - na);
        return diff !== 0 ? diff : (b.bp - a.bp);
      });

      const hth = (col, lbl, cls = "", tip = "") => {
        const act = ui.h2hSortCol === col;
        const arr = act ? (ui.h2hSortAsc ? " ▲" : " ▼") : "";
        const titleAttr = tip ? ` title="${esc(tip)}"` : "";
        return `<th class="sortable ${cls}" data-h2h-sort="${col}"${titleAttr}>${lbl}${arr}</th>`;
      };

      const buildH2HRowsHtml = list => list.length ? list.map(r => {
        const p = r.p;
        const rowCls = (r.yHas && !r.rHas) ? "h2h-you-row" : ((!r.yHas && r.rHas) ? "h2h-riv-row" : "h2h-sh-row");
        const yBadge = r.yHas ? (myBadgeHtml(p.id) || `<span class="badge b-xi">XI</span>`) : `<span class="c-muted">—</span>`;
        const rBadge = r.rHas ? (rivalBadgeHtml(p.id) || `<span class="badge b-bench">R</span>`) : `<span class="c-muted">—</span>`;
        const bw = Math.max(0, Math.min(100, r.bp));
        const calText = ctx.isFdr
          ? (isMob ? r.calVal.toFixed(2) : `${r.calVal.toFixed(2)} ${r.pAtk ? "Att" : "Def"}`)
          : (r.pAtk
              ? (isMob ? `${r.calVal.toFixed(1)}xG` : `${r.calVal.toFixed(2)} xG`)
              : (isMob ? `${r.calVal.toFixed(0)}%` : `${r.calVal.toFixed(1)}% CS`));
        const avgRef = r.pAtk ? (ctx.isFdr ? 1.0 : 1.35) : (ctx.isFdr ? 1.0 : 28.0);
        const eCls = calEaseClass(r.calVal, avgRef);
        return `
          <tr class="p-row ${rowCls}">
            <td>
              <div class="p-cell">
                ${crestHTML(p.team, isMob ? 15 : 17)}
                <div class="p-meta">
                  <div class="p-name">${esc(p.name)} ${ycBadgeHTML(p.yc)}</div>
                  <div class="p-sub">${esc(p.team)} · ${esc(p.pos)} · £${p.cost.toFixed(1)}m</div>
                </div>
              </div>
            </td>
            <td class="ctr">${yBadge}${effectiveMode === "eo" && r.yHas ? `<div class="tabular c-primary" style="font-size:10px;font-weight:800;">${r.youPct.toFixed(0)}%</div>` : ""}</td>
            <td class="ctr">${rBadge}${effectiveMode === "eo" && r.rHas ? `<div class="tabular" style="font-size:10px;font-weight:800;color:var(--amber);">${r.rivPct.toFixed(0)}%</div>` : ""}</td>
            <td class="ctr">
              <div class="own-wrap">
                <div class="own-val tabular">${r.bp.toFixed(1)}%</div>
                <div class="own-track"><div class="own-fill" style="width:${bw.toFixed(1)}%;"></div></div>
              </div>
            </td>
            <td class="ctr"><span class="fix-cal-pill ${eCls} tabular">${calText}</span></td>
          </tr>
        `;
      }).join("") : `<tr><td colspan="5"><div class="empty-box">No matching players for current filter.</div></td></tr>`;

      const benchColLbl = (isMob && meta.isMl) ? "ML %" : (meta.short + " %");
      const calColLbl = isMob ? "Cal" : (ctx.isFdr ? "Cal FDR" : "Cal / GW");
      const buildH2HTableHtml = list => `
        <table class="tr-tbl h2h-tbl">
          <thead>
            <tr>
              ${hth("name", "Player")}
              ${hth("you", "You", "ctr")}
              ${hth("rival", isMob ? "Riv" : "Rival", "ctr")}
              ${hth("bench", benchColLbl, "ctr")}
              ${hth("cal", calColLbl, "ctr")}
            </tr>
          </thead>
          <tbody>${buildH2HRowsHtml(list)}</tbody>
        </table>
      `;

      const renderPitchSide = (label, dotCls, titleColor, teamObj, sqMap, lvMap, otherSqMap, isRivalSide) => {
        const picksSrc = (effectiveMode === "eo") ? lvMap : sqMap;
        const posOrder = ["GK", "DEF", "MID", "FW"];
        const xiGroups = { GK: [], DEF: [], MID: [], FW: [] };
        const benchList = [];

        Object.entries(sqMap || {}).forEach(([idStr, pk]) => {
          const p = PMAP[Number(idStr)];
          if (!p) return;
          const posNum = Number(pk.position || 99);
          const lv = lvMap[Number(idStr)] || pk;
          const calObj = getPlayerCalVal(p);
          const bp = benchPctFor(p, meta);
          const isDiff = !otherSqMap[p.id];
          const tile = { p, pk, lv, posNum, bp, calObj, isDiff };
          if (posNum <= 11 && xiGroups[p.pos]) xiGroups[p.pos].push(tile);
          else benchList.push(tile);
        });

        posOrder.forEach(k => xiGroups[k].sort((a, b) => a.posNum - b.posNum));
        benchList.sort((a, b) => a.posNum - b.posNum);

        const renderTile = (t, isBench = false) => {
          const diffCls = t.isDiff ? (isRivalSide ? "is-diff-riv" : "is-diff-you") : "";
          const capTxt = (t.lv && t.lv.is_captain)
            ? (Number(t.lv.multiplier) >= 3 ? "TC" : "C")
            : ((t.lv && t.lv.is_vice_captain) ? "VC" : "");
          const calShort = ctx.isFdr
            ? t.calObj.val.toFixed(2)
            : (t.calObj.pAtk ? `${t.calObj.val.toFixed(1)}xG` : `${t.calObj.val.toFixed(0)}%`);
          const crestSz = isBench ? (isMob ? 17 : 20) : (isMob ? 19 : 26);
          const ycTip = ycRiskInfo(t.p.yc);
          return `
            <div class="h2h-ptile ${diffCls}" title="${esc(t.p.name)} · ${t.bp.toFixed(1)}% · ${calShort}${ycTip ? ` · ⚠ ${esc(ycTip)}` : ""}">
              <div class="h2h-ptile-top">
                ${crestHTML(t.p.team, crestSz)}
                ${ycBadgeHTML(t.p.yc)}
                ${capTxt ? `<span class="h2h-pcap">${capTxt}</span>` : ""}
              </div>
              <div class="h2h-pname">${esc(t.p.name)}</div>
              <div class="h2h-pmeta tabular">${t.bp.toFixed(0)}% · ${calShort}</div>
            </div>
          `;
        };

        const rowsHtml = posOrder.map(k => `
          <div class="h2h-pitch-row${xiGroups[k].length >= 5 ? " is-five" : ""}">
            ${xiGroups[k].map(t => renderTile(t, false)).join("")}
          </div>
        `).join("");

        return `
          <div class="h2h-pitch-col">
            <div class="h2h-pitch-hdr">
              <span style="display:inline-flex;align-items:center;gap:5px;${titleColor}"><span class="${dotCls}"></span>${esc(label)}: ${esc(teamObj.team_name)}</span>
              <span class="tabular c-muted" style="font-size:11px;">${fmtNum(teamObj.overall_points)} pts</span>
            </div>
            <div class="h2h-pitch">${renderPitchBgSVG(isRivalSide ? "riv" : "you")}${rowsHtml}</div>
            <div class="h2h-bench-strip">${benchList.map(t => renderTile(t, true)).join("")}</div>
          </div>
        `;
      };

      // GW-by-GW calendar series (Optimal 1 GK + 10 Outfield per GW, for both Attack and Defense)
      const gwAtkSeries = gwPicks.map(d => ({
        gw: d.gw,
        youVal: d.you.atkAvg,
        rivVal: d.riv.atkAvg,
        youCnt: d.you.atkCount,
        rivCnt: d.riv.atkCount,
      }));
      const gwDefSeries = gwPicks.map(d => ({
        gw: d.gw,
        youVal: d.you.defAvg,
        rivVal: d.riv.defAvg,
        youCnt: d.you.defCount,
        rivCnt: d.riv.defCount,
      }));

      const gwAtkSummary = ctx.isFdr
        ? `${youAtkCal.toFixed(2)} vs ${rivAtkCal.toFixed(2)} Att FDR`
        : `${fmtCalVal(youAtkCal, true, false)} vs ${fmtCalVal(rivAtkCal, true, false)} xG/ply`;
      const gwDefSummary = ctx.isFdr
        ? `${youDefCal.toFixed(2)} vs ${rivDefCal.toFixed(2)} Def FDR`
        : `${fmtCalVal(youDefCal, false, false)} vs ${fmtCalVal(rivDefCal, false, false)} CS%/ply`;

      const gwTitleLabel = ui.h2hGwMode === "atk"
        ? "GW-by-GW Attack"
        : (ui.h2hGwMode === "def"
            ? "GW-by-GW Defense"
            : `GW-by-GW <span class="hide-sm">Attack &amp; Defense</span><span class="mob-inline">Atk &amp; Def</span>`);

      let gwChartsHtml = "";
      if (ui.h2hGwMode === "both") {
        gwChartsHtml = `
          <div class="h2h-sub-hdr">
            <span>Attack · MID + FW</span>
            <span class="tabular">${gwAtkSummary}</span>
          </div>
          ${renderH2HGwChartSVG(ctx, gwAtkSeries, true, true)}
          <div class="h2h-sub-hdr" style="margin-top:8px;">
            <span>Defense · DEF + GK</span>
            <span class="tabular">${gwDefSummary}</span>
          </div>
          ${renderH2HGwChartSVG(ctx, gwDefSeries, false, true)}
        `;
      } else if (ui.h2hGwMode === "atk") {
        gwChartsHtml = `
          <div class="h2h-sub-hdr">
            <span>Attack · MID + FW</span>
            <span class="tabular">${gwAtkSummary}</span>
          </div>
          ${renderH2HGwChartSVG(ctx, gwAtkSeries, true, false)}
        `;
      } else {
        gwChartsHtml = `
          <div class="h2h-sub-hdr">
            <span>Defense · DEF + GK</span>
            <span class="tabular">${gwDefSummary}</span>
          </div>
          ${renderH2HGwChartSVG(ctx, gwDefSeries, false, false)}
        `;
      }

      // Club-level H2H calendar table (ALL 20 clubs · Attack AND Defense together)
      const attUnitLbl = calUnitShort(true, ctx.isFdr);
      const defUnitLbl = calUnitShort(false, ctx.isFdr);
      const rivAttUnits = {};
      const rivDefUnits = {};
      const rivAttPlayers = {};
      const rivDefPlayers = {};
      const srcRivMap = (effectiveMode === "eo") ? rivalLiveMap : rivalSquadMap;
      Object.entries(srcRivMap).forEach(([idStr, pk]) => {
        const p = PMAP[Number(idStr)];
        if (!p) return;
        const pAtk = (p.pos === "MID" || p.pos === "FW");
        const u = (effectiveMode === "eo") ? Number(pk.multiplier || 0) : 1;
        if (u <= 0) return;
        if (pAtk) {
          rivAttUnits[p.team] = (rivAttUnits[p.team] || 0) + u;
          if (!rivAttPlayers[p.team]) rivAttPlayers[p.team] = [];
          rivAttPlayers[p.team].push({ p, u, bp: benchPctFor(p, meta) });
        } else {
          rivDefUnits[p.team] = (rivDefUnits[p.team] || 0) + u;
          if (!rivDefPlayers[p.team]) rivDefPlayers[p.team] = [];
          rivDefPlayers[p.team].push({ p, u, bp: benchPctFor(p, meta) });
        }
      });

      const clubH2hRows = ctx.rows.map(c => {
        const attCal = ctx.isFdr ? c.avgXgFdr : c.avgXg;
        const defCal = ctx.isFdr ? c.avgCsFdr : c.avgCs;
        const attYou = c.you_atk;
        const attRiv = rivAttUnits[c.code] || 0;
        const attDelta = attYou - attRiv;
        const defYou = c.you_def;
        const defRiv = rivDefUnits[c.code] || 0;
        const defDelta = defYou - defRiv;
        return {
          ...c,
          attCal, defCal,
          attYou, attRiv, attDelta,
          defYou, defRiv, defDelta,
          youAttPlayers: c.ownedList.filter(x => x.isAtk).sort((a, b) => b.bp - a.bp),
          youDefPlayers: c.ownedList.filter(x => !x.isAtk).sort((a, b) => b.bp - a.bp),
          rivAttPlayers: (rivAttPlayers[c.code] || []).sort((a, b) => b.bp - a.bp),
          rivDefPlayers: (rivDefPlayers[c.code] || []).sort((a, b) => b.bp - a.bp),
        };
      });

      const clubN = Math.max(1, clubH2hRows.length);
      const avgAttCal = clubH2hRows.reduce((s, r) => s + r.attCal, 0) / clubN;
      const avgDefCal = clubH2hRows.reduce((s, r) => s + r.defCal, 0) / clubN;

      clubH2hRows.sort((a, b) => {
        let va, vb;
        switch (ui.h2hClubSortCol) {
          case "name": va = a.name; vb = b.name; break;
          case "att_you": va = a.attYou; vb = b.attYou; break;
          case "att_riv": va = a.attRiv; vb = b.attRiv; break;
          case "att_delta": va = a.attDelta; vb = b.attDelta; break;
          case "def_cal": va = a.defCal; vb = b.defCal; break;
          case "def_you": va = a.defYou; vb = b.defYou; break;
          case "def_riv": va = a.defRiv; vb = b.defRiv; break;
          case "def_delta": va = a.defDelta; vb = b.defDelta; break;
          case "att_cal":
          default: va = a.attCal; vb = b.attCal; break;
        }
        if (typeof va === "string") return ui.h2hClubSortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
        const na = (va === null || va === undefined || va === "") ? NaN : Number(va);
        const nb = (vb === null || vb === undefined || vb === "") ? NaN : Number(vb);
        if (!Number.isFinite(na) && !Number.isFinite(nb)) return 0;
        if (!Number.isFinite(na)) return 1;
        if (!Number.isFinite(nb)) return -1;
        return ui.h2hClubSortAsc ? (na - nb) : (nb - na);
      });

      const hcth = (col, lbl, cls = "", tip = "") => {
        const act = ui.h2hClubSortCol === col;
        const arr = act ? (ui.h2hClubSortAsc ? " ▲" : " ▼") : "";
        const titleAttr = tip ? ` title="${esc(tip)}"` : "";
        return `<th class="sortable ${cls}" data-h2h-csort="${col}"${titleAttr}>${lbl}${arr}</th>`;
      };
      const fmtUnit = v => (effectiveMode === "eo" ? v.toFixed(2) : String(Math.round(v)));
      const mobClubAtk = (ui.h2hClubMobGrp !== "def");
      const clubColSpan = isMob ? 5 : 9;

      const clubRowsHtml = clubH2hRows.map(r => {
        const isOpen = (ui.h2hExpandedClub === r.code);
        const attECls = calEaseClass(r.attCal, avgAttCal);
        const defECls = calEaseClass(r.defCal, avgDefCal);
        let html = isMob ? `
          <tr class="p-row" data-h2h-club="${esc(r.code)}">
            <td><div class="p-cell">${crestHTML(r.code, 15)}<span class="p-name">${esc(r.name)}</span></div></td>
            <td class="ctr tabular"><span class="fix-cal-pill ${mobClubAtk ? attECls : defECls}">${fmtCalVal(mobClubAtk ? r.attCal : r.defCal, mobClubAtk, ctx.isFdr)}</span></td>
            <td class="ctr tabular c-primary" style="font-weight:800;">${fmtUnit(mobClubAtk ? r.attYou : r.defYou)}</td>
            <td class="ctr tabular" style="font-weight:800;color:var(--amber);">${fmtUnit(mobClubAtk ? r.attRiv : r.defRiv)}</td>
            <td class="ctr tabular" style="${clubHeatStyle(mobClubAtk ? r.attDelta : r.defDelta)}">${fmtSignedDec(mobClubAtk ? r.attDelta : r.defDelta, effectiveMode === "eo" ? 2 : 0)}</td>
          </tr>
        ` : `
          <tr class="p-row" data-h2h-club="${esc(r.code)}">
            <td><div class="p-cell">${crestHTML(r.code, 15)}<span class="p-name">${esc(r.name)}</span></div></td>
            <td class="ctr tabular grp-sep"><span class="fix-cal-pill ${attECls}">${fmtCalVal(r.attCal, true, ctx.isFdr)}</span></td>
            <td class="ctr tabular c-primary" style="font-weight:800;">${fmtUnit(r.attYou)}</td>
            <td class="ctr tabular" style="font-weight:800;color:var(--amber);">${fmtUnit(r.attRiv)}</td>
            <td class="ctr tabular" style="${clubHeatStyle(r.attDelta)}">${fmtSignedDec(r.attDelta, effectiveMode === "eo" ? 2 : 0)}</td>
            <td class="ctr tabular grp-sep"><span class="fix-cal-pill ${defECls}">${fmtCalVal(r.defCal, false, ctx.isFdr)}</span></td>
            <td class="ctr tabular c-primary" style="font-weight:800;">${fmtUnit(r.defYou)}</td>
            <td class="ctr tabular" style="font-weight:800;color:var(--amber);">${fmtUnit(r.defRiv)}</td>
            <td class="ctr tabular" style="${clubHeatStyle(r.defDelta)}">${fmtSignedDec(r.defDelta, effectiveMode === "eo" ? 2 : 0)}</td>
          </tr>
        `;
        if (isOpen) {
          const pillsCtx = isMob ? { ...ctx, isAtk: mobClubAtk } : ctx;
          html += `
            <tr class="det-row">
              <td colspan="${clubColSpan}">
                <div class="fix-run-pills">${renderFixtureRunPills(r, pillsCtx)}</div>
                <div class="club-det-cols">
                  <div class="club-det-box">
                    <div class="club-det-hdr">Your Squad · Atk (${r.youAttPlayers.length}) &amp; Def (${r.youDefPlayers.length})</div>
                    <div class="club-chip-list">
                      ${[...r.youAttPlayers, ...r.youDefPlayers].length ? [...r.youAttPlayers, ...r.youDefPlayers].map(x => `<span class="club-chip"><span>${esc(x.p.name)}</span><span class="c-muted" style="font-size:9.5px;">${x.p.pos}</span>${myBadgeHtml(x.p.id)}<span class="tabular c-primary">${x.bp.toFixed(1)}%</span></span>`).join("") : `<span class="c-muted" style="font-size:11px;">None</span>`}
                    </div>
                  </div>
                  <div class="club-det-box">
                    <div class="club-det-hdr">Rival Squad · Atk (${r.rivAttPlayers.length}) &amp; Def (${r.rivDefPlayers.length})</div>
                    <div class="club-chip-list">
                      ${[...r.rivAttPlayers, ...r.rivDefPlayers].length ? [...r.rivAttPlayers, ...r.rivDefPlayers].map(x => `<span class="club-chip"><span>${esc(x.p.name)}</span><span class="c-muted" style="font-size:9.5px;">${x.p.pos}</span>${rivalBadgeHtml(x.p.id)}<span class="tabular" style="color:var(--amber);">${x.bp.toFixed(1)}%</span></span>`).join("") : `<span class="c-muted" style="font-size:11px;">None</span>`}
                    </div>
                  </div>
                </div>
              </td>
            </tr>
          `;
        }
        return html;
      }).join("");

      const isDeskSplit = (!isMob && winW >= 1024 && pFiltered.length > 6);
      const midIdx = isDeskSplit ? Math.ceil(pFiltered.length / 2) : pFiltered.length;
      const squadCompBodyHtml = (ui.h2hView === "pitch")
        ? `
          <div class="h2h-pitch-wrap">
            <div class="h2h-legend">
              <span class="h2h-leg-item"><span class="h2h-dot-you"></span>Your Differential</span>
              <span class="h2h-leg-item"><span class="h2h-dot-riv"></span>Rival Differential</span>
              <span class="c-muted" style="font-size:10.5px;">Values: ${esc(meta.short)}% · ${ctx.isFdr ? "Cal FDR" : "Cal / GW"}</span>
            </div>
            <div class="h2h-pitch-grid">
              ${renderPitchSide("You", "h2h-dot-you", "color:var(--primary);", MY_TEAM, squadPickMap, livePickMap, rivalSquadMap, false)}
              ${renderPitchSide("Rival", "h2h-dot-riv", "color:var(--amber);", RIVAL_TEAM, rivalSquadMap, rivalLiveMap, squadPickMap, true)}
            </div>
          </div>
        `
        : (isDeskSplit
            ? `<div class="h2h-tbl-split">
                 <div class="h2h-tbl-pane">${buildH2HTableHtml(pFiltered.slice(0, midIdx))}</div>
                 <div class="h2h-tbl-pane">${buildH2HTableHtml(pFiltered.slice(midIdx))}</div>
               </div>`
            : `<div class="tbl-wrap">${buildH2HTableHtml(pFiltered)}</div>`);

      return `
        ${renderToolbarHtml(meta)}
        ${rivWarn}
        ${matchupCard}
        ${kpisHtml}
        ${renderFixControlsHtml(ctx)}

        <div class="card tbl-card">
          <div class="section-hdr">
            <span>Squad Comparison<span class="hide-sm"> · ${ui.h2hView === "pitch" ? "Pitch View" : "Player by Player"}</span></span>
            <div class="ctrl-group" style="gap:8px;">
              <span class="tabular hide-sm">${pFiltered.length} players · ${esc(meta.short)} (${effectiveMode === "eo" ? "EO%" : "Squad%"})</span>
              <div class="seg" style="text-transform:none;letter-spacing:0;">
                <button type="button" class="${ui.h2hView === "pitch" ? "active" : ""}" data-h2h-view="pitch">Pitch</button>
                <button type="button" class="${ui.h2hView === "table" ? "active" : ""}" data-h2h-view="table">Table</button>
              </div>
            </div>
          </div>
          ${ui.h2hView === "table" ? `
            <div class="toolbar" style="border:none;border-bottom:1px solid var(--border);border-radius:0;box-shadow:none;padding:7px 10px;">
              <div style="display:flex;align-items:center;justify-content:flex-start;gap:6px 12px;flex-wrap:wrap;width:100%;">
                <div class="seg h2h-seg-mob">
                  <button type="button" class="${ui.h2hFilter === "all" ? "active" : ""}" data-h2h-filter="all">All (${unionRowsAll.length})</button>
                  <button type="button" class="${ui.h2hFilter === "diffs" ? "active" : ""}" data-h2h-filter="diffs"><span class="hide-sm">Differentials</span><span class="mob-inline">Diffs</span> (${diffsCount})</button>
                  <button type="button" class="${ui.h2hFilter === "shared" ? "active" : ""}" data-h2h-filter="shared">Shared (${sharedRowsCount})</button>
                </div>
                <div class="ctrl-group mob-grid-5">
                  ${["ALL","GK","DEF","MID","FW"].map(pos =>
                    `<button type="button" class="pill-btn ${ui.h2hPos === pos ? "active" : ""}" data-h2h-pos="${pos}">${pos === "ALL" ? "All Pos" : pos}</button>`
                  ).join("")}
                </div>
              </div>
            </div>
          ` : ""}
          ${squadCompBodyHtml}
        </div>

        <div class="h2h-cal-grid">
          <div class="h2h-left-col">
            <div class="card tbl-card h2h-gw-card">
              <div class="section-hdr">
                <span>${gwTitleLabel} · GW${ctx.startGw}–${ctx.endGw}</span>
                <div class="seg" style="text-transform:none;letter-spacing:0;">
                  <button type="button" class="${ui.h2hGwMode === "both" ? "active" : ""}" data-h2h-gwmode="both">Both</button>
                  <button type="button" class="${ui.h2hGwMode === "atk" ? "active" : ""}" data-h2h-gwmode="atk">Atk</button>
                  <button type="button" class="${ui.h2hGwMode === "def" ? "active" : ""}" data-h2h-gwmode="def">Def</button>
                </div>
              </div>
              <div class="h2h-gw-body">
                <div class="h2h-legend" style="margin-bottom:6px;">
                  <span class="h2h-leg-item"><span class="h2h-dot-you"></span>You</span>
                  <span class="h2h-leg-item"><span class="h2h-dot-riv"></span>Rival</span>
                  <span class="c-muted" style="font-size:10.5px;">Best XI (1 GK + 10) · ${ctx.isFdr ? "Avg FDR" : "Mean xG &amp; CS%"}</span>
                </div>
                ${gwChartsHtml}
              </div>
            </div>

            <div class="card tbl-card h2h-gw-card h2h-pts-card">
              <div class="section-hdr">
                <span>${ui.h2hPtsMode === "gap" ? "Points Gap (You − Rival) &amp; Chips" : "GW Points &amp; Chips"}</span>
                <div class="ctrl-group" style="gap:8px;">
                  <span class="tabular hide-sm">${fmtNum(MY_TEAM.overall_points)} vs ${fmtNum(RIVAL_TEAM.overall_points)} pts</span>
                  <div class="seg" style="text-transform:none;letter-spacing:0;">
                    <button type="button" class="${ui.h2hPtsMode === "gap" ? "active" : ""}" data-h2h-pmode="gap">Gap (Δ)</button>
                    <button type="button" class="${ui.h2hPtsMode === "gw" ? "active" : ""}" data-h2h-pmode="gw">GW Pts</button>
                  </div>
                </div>
              </div>
              <div class="h2h-gw-body">
                <div class="h2h-chips-bar">
                  <div class="h2h-chip-grp">
                    <span class="h2h-dot-you"></span>
                    <span style="font-weight:700;">You:</span>
                    ${(MY_TEAM.chips && MY_TEAM.chips.length)
                      ? MY_TEAM.chips.map(c => `<span class="h2h-chip-pill you">${esc(chipShortName(c.name))} GW${c.gw}</span>`).join("")
                      : `<span class="c-muted">No chips</span>`}
                  </div>
                  <div class="h2h-chip-grp">
                    <span class="h2h-dot-riv"></span>
                    <span style="font-weight:700;">Rival:</span>
                    ${(RIVAL_TEAM.chips && RIVAL_TEAM.chips.length)
                      ? RIVAL_TEAM.chips.map(c => `<span class="h2h-chip-pill riv">${esc(chipShortName(c.name))} GW${c.gw}</span>`).join("")
                      : `<span class="c-muted">No chips</span>`}
                  </div>
                </div>
                ${renderH2HSeasonPointsSVG(MY_TEAM, RIVAL_TEAM)}
              </div>
            </div>
          </div>

          <div class="card tbl-card h2h-club-card">
            <div class="section-hdr">
              <span>Club Calendar H2H · 20 Clubs</span>
              ${isMob ? `
                <div class="seg" style="text-transform:none;letter-spacing:0;">
                  <button type="button" class="${mobClubAtk ? "active" : ""}" data-h2h-cmob="atk">Atk</button>
                  <button type="button" class="${!mobClubAtk ? "active" : ""}" data-h2h-cmob="def">Def</button>
                </div>
              ` : `<span class="tabular">Atk (${esc(attUnitLbl)}) &amp; Def (${esc(defUnitLbl)})</span>`}
            </div>
            <div class="tbl-wrap">
              <table class="tr-tbl fix-tbl h2h-club-tbl">
                ${isMob ? `
                  <thead>
                    <tr>
                      ${hcth("name", "Club")}
                      ${hcth(mobClubAtk ? "att_cal" : "def_cal", mobClubAtk ? attUnitLbl : defUnitLbl, "ctr")}
                      ${hcth(mobClubAtk ? "att_you" : "def_you", "You", "ctr")}
                      ${hcth(mobClubAtk ? "att_riv" : "def_riv", "Riv", "ctr")}
                      ${hcth(mobClubAtk ? "att_delta" : "def_delta", "Δ", "ctr")}
                    </tr>
                  </thead>
                ` : `
                  <thead>
                    <tr class="grp-head">
                      <th>Club</th>
                      <th class="ctr grp-sep" colspan="4">Attack · ${esc(attUnitLbl)}</th>
                      <th class="ctr grp-sep" colspan="4">Defense · ${esc(defUnitLbl)}</th>
                    </tr>
                    <tr>
                      ${hcth("name", "Team")}
                      ${hcth("att_cal", "Cal", "ctr grp-sep")}
                      ${hcth("att_you", "You", "ctr")}
                      ${hcth("att_riv", "Riv", "ctr")}
                      ${hcth("att_delta", "Δ", "ctr")}
                      ${hcth("def_cal", "Cal", "ctr grp-sep")}
                      ${hcth("def_you", "You", "ctr")}
                      ${hcth("def_riv", "Riv", "ctr")}
                      ${hcth("def_delta", "Δ", "ctr")}
                    </tr>
                  </thead>
                `}
                <tbody>${clubRowsHtml}</tbody>
              </table>
            </div>
          </div>
        </div>
      `;
    }

    function bindEvents() {
      document.querySelectorAll("[data-bench]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.bench = btn.dataset.bench;
          saveUi();
          render();
        });
      });
      document.querySelectorAll("[data-mode]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.mode = btn.dataset.mode;
          saveUi();
          render();
        });
      });
      document.querySelectorAll("[data-filter]").forEach(btn => {
        btn.addEventListener("click", () => {
          if (btn.disabled) return;
          ui.filter = btn.dataset.filter;
          ui.limit = 80;
          if (ui.filter === "threats") { ui.sortCol = "diff"; ui.sortAsc = true; }
          else if (ui.filter === "diffs") { ui.sortCol = "diff"; ui.sortAsc = false; }
          else { ui.sortCol = "bench"; ui.sortAsc = false; }
          saveUi();
          render();
        });
      });
      document.querySelectorAll("[data-kpi-filter]").forEach(card => {
        card.addEventListener("click", () => {
          const f = card.dataset.kpiFilter;
          ui.filter = ui.filter === f ? "relevant" : f;
          if (ui.filter === "threats") { ui.sortCol = "diff"; ui.sortAsc = true; }
          else if (ui.filter === "diffs") { ui.sortCol = "diff"; ui.sortAsc = false; }
          else { ui.sortCol = "bench"; ui.sortAsc = false; }
          saveUi();
          render();
        });
      });
      document.querySelectorAll("[data-pos]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.pos = btn.dataset.pos;
          ui.limit = 80;
          saveUi();
          render();
        });
      });
      const selClub = document.getElementById("sel-club");
      if (selClub) {
        selClub.addEventListener("change", e => {
          ui.club = e.target.value;
          ui.limit = 80;
          saveUi();
          render();
        });
      }
      const inpSearch = document.getElementById("inp-search");
      if (inpSearch) {
        inpSearch.addEventListener("input", e => {
          ui.search = e.target.value;
          ui.limit = 80;
          const pos = inpSearch.selectionStart;
          render();
          const re = document.getElementById("inp-search");
          if (re) { re.focus(); try { re.setSelectionRange(pos, pos); } catch (_) {} }
        });
      }
      document.querySelectorAll("th[data-sort]").forEach(th => {
        th.addEventListener("click", () => {
          const col = th.dataset.sort;
          if (ui.sortCol === col) ui.sortAsc = !ui.sortAsc;
          else {
            ui.sortCol = col;
            ui.sortAsc = (col === "name");
          }
          saveUi();
          render();
        });
      });
      document.querySelectorAll("tr.p-row[data-pid]").forEach(tr => {
        tr.addEventListener("click", () => {
          const pid = parseInt(tr.dataset.pid, 10);
          ui.expandedId = (ui.expandedId === pid) ? null : pid;
          render();
        });
      });
      const showMoreBtn = document.getElementById("btn-show-more");
      if (showMoreBtn) {
        showMoreBtn.addEventListener("click", () => {
          ui.limit += 80;
          render();
        });
      }
      document.querySelectorAll("[data-cscope]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.clubScope = btn.dataset.cscope;
          ui.clubSortCol = ui.clubScope === "total" ? "tot_delta" : "atk_delta";
          ui.clubSortAsc = false;
          saveUi();
          render();
        });
      });
      document.querySelectorAll("th[data-csort]").forEach(th => {
        th.addEventListener("click", () => {
          const col = th.dataset.csort;
          if (ui.clubSortCol === col) ui.clubSortAsc = !ui.clubSortAsc;
          else {
            ui.clubSortCol = col;
            ui.clubSortAsc = (col === "name");
          }
          saveUi();
          render();
        });
      });
      document.querySelectorAll("tr.p-row[data-club]").forEach(tr => {
        tr.addEventListener("click", () => {
          const code = tr.dataset.club;
          ui.expandedClub = (ui.expandedClub === code) ? null : code;
          render();
        });
      });
      const myTeamToggle = document.getElementById("my-team-toggle");
      if (myTeamToggle) {
        myTeamToggle.addEventListener("click", () => {
          ui.squadDrawerOpen = !ui.squadDrawerOpen;
          render();
        });
        myTeamToggle.addEventListener("keydown", ev => {
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            ui.squadDrawerOpen = !ui.squadDrawerOpen;
            render();
          }
        });
      }
      document.querySelectorAll("[data-drawer-clear]").forEach(btn => {
        btn.addEventListener("click", ev => {
          ev.stopPropagation();
          if (MY_TEAM) {
            clearSquadSwaps(MY_TEAM);
            render();
          }
        });
      });
      const selMyCap = document.getElementById("sel-my-cap");
      if (selMyCap && MY_TEAM) {
        selMyCap.addEventListener("change", () => {
          saveCapOverride(MY_TEAM, "cap", Number(selMyCap.value));
          render();
        });
      }
      const selMyVc = document.getElementById("sel-my-vc");
      if (selMyVc && MY_TEAM) {
        selMyVc.addEventListener("change", () => {
          saveCapOverride(MY_TEAM, "vc", Number(selMyVc.value));
          render();
        });
      }
      document.querySelectorAll("[data-swap-orig]").forEach(btn => {
        btn.addEventListener("click", ev => {
          ev.stopPropagation();
          const origId = parseInt(btn.dataset.swapOrig, 10);
          const curId = parseInt(btn.dataset.swapCur, 10);
          openSwapModal(origId, curId, ev.clientY || 140);
        });
      });
      const clearSwapsEl = document.getElementById("btn-clear-swaps");
      if (clearSwapsEl && MY_TEAM) {
        clearSwapsEl.addEventListener("click", () => {
          clearSquadSwaps(MY_TEAM);
          render();
        });
      }
      document.querySelectorAll("[data-fgrp]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.fixGroup = btn.dataset.fgrp;
          saveUi();
          render();
        });
      });
      document.querySelectorAll("[data-fmet]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.fixMetric = btn.dataset.fmet;
          saveUi();
          render();
        });
      });
      document.querySelectorAll("[data-fpreset]").forEach(btn => {
        btn.addEventListener("click", () => {
          const p = btn.dataset.fpreset;
          if (p === "rest") {
            ui.fixEndGw = DEF_FIX_MAX;
          } else {
            const len = parseInt(p, 10) || 6;
            ui.fixEndGw = Math.min(DEF_FIX_MAX, ui.fixStartGw + len - 1);
          }
          saveUi();
          render();
        });
      });
      document.querySelectorAll("[data-fshift]").forEach(btn => {
        btn.addEventListener("click", () => {
          const delta = parseInt(btn.dataset.fshift, 10) || 0;
          const minGw = DEF_FIX_START;
          const maxGw = DEF_FIX_MAX;
          const span = Math.max(0, ui.fixEndGw - ui.fixStartGw);
          let ns = ui.fixStartGw + delta;
          let ne = ui.fixEndGw + delta;
          if (ns < minGw) { ns = minGw; ne = Math.min(maxGw, ns + span); }
          if (ne > maxGw) { ne = maxGw; ns = Math.max(minGw, ne - span); }
          ui.fixStartGw = ns;
          ui.fixEndGw = ne;
          saveUi();
          render();
        });
      });
      const rngStart = document.getElementById("rng-fix-start");
      const rngEnd = document.getElementById("rng-fix-end");
      const rngWrap = document.getElementById("fix-range-wrap");
      if (rngStart && rngEnd && rngWrap) {
        const minG = parseInt(rngWrap.dataset.min, 10) || DEF_FIX_START;
        const maxG = parseInt(rngWrap.dataset.max, 10) || DEF_FIX_MAX;
        const fillEl = document.getElementById("fix-range-fill");
        const valEl = document.getElementById("fix-range-val");
        const syncSlider = (changedStart) => {
          let sv = Math.max(minG, parseInt(rngStart.value, 10) || minG);
          let ev = Math.min(maxG, Math.max(sv, parseInt(rngEnd.value, 10) || maxG));
          if (sv > ev) {
            if (changedStart) { ev = sv; rngEnd.value = String(ev); }
            else { sv = ev; rngStart.value = String(sv); }
          }
          rngStart.style.zIndex = (sv >= maxG) ? "4" : "3";
          rngEnd.style.zIndex = (sv >= maxG) ? "3" : "4";
          const tot = Math.max(1, maxG - minG);
          const lp = ((sv - minG) / tot) * 100;
          const rp = ((ev - minG) / tot) * 100;
          if (fillEl) {
            fillEl.style.left = lp.toFixed(2) + "%";
            fillEl.style.width = Math.max(0, rp - lp).toFixed(2) + "%";
          }
          if (valEl) {
            valEl.textContent = sv === ev ? `GW${sv}` : `GW${sv} – GW${ev}`;
          }
          return [sv, ev];
        };
        rngStart.addEventListener("input", () => syncSlider(true));
        rngEnd.addEventListener("input", () => syncSlider(false));
        const commitSlider = (changedStart) => {
          const [sv, ev] = syncSlider(changedStart);
          ui.fixStartGw = sv;
          ui.fixEndGw = ev;
          saveUi();
          render();
        };
        rngStart.addEventListener("change", () => commitSlider(true));
        rngEnd.addEventListener("change", () => commitSlider(false));
      }
      document.querySelectorAll("[data-fex-gw]").forEach(btn => {
        btn.addEventListener("click", () => {
          const g = parseInt(btn.dataset.fexGw, 10);
          if (!Number.isInteger(g)) return;
          const set = new Set(ui.fixExcludedGws || []);
          if (set.has(g)) {
            set.delete(g);
          } else {
            const activeLeft = (ui.fixEndGw - ui.fixStartGw + 1) - [...set].filter(x => x >= ui.fixStartGw && x <= ui.fixEndGw).length;
            if (activeLeft <= 1) return; // keep at least 1 active GW
            set.add(g);
          }
          ui.fixExcludedGws = [...set].sort((a, b) => a - b);
          saveUi();
          render();
        });
      });
      const resetExBtn = document.getElementById("btn-fex-reset");
      if (resetExBtn) {
        resetExBtn.addEventListener("click", () => {
          ui.fixExcludedGws = [];
          saveUi();
          render();
        });
      }
      document.querySelectorAll("[data-fqclub]").forEach(el => {
        el.addEventListener("click", () => {
          const code = el.dataset.fqclub;
          ui.fixSelectedClub = (ui.fixSelectedClub === code) ? null : code;
          render();
        });
      });
      const closeInspBtn = document.getElementById("btn-finsp-close");
      if (closeInspBtn) {
        closeInspBtn.addEventListener("click", () => {
          ui.fixSelectedClub = null;
          render();
        });
      }
      document.querySelectorAll("th[data-fsort]").forEach(th => {
        th.addEventListener("click", () => {
          const col = th.dataset.fsort;
          if (ui.fixSortCol === col) ui.fixSortAsc = !ui.fixSortAsc;
          else {
            ui.fixSortCol = col;
            ui.fixSortAsc = (col === "name");
          }
          saveUi();
          render();
        });
      });
      document.querySelectorAll("tr.p-row[data-fclub]").forEach(tr => {
        tr.addEventListener("click", () => {
          const code = tr.dataset.fclub;
          ui.fixExpandedClub = (ui.fixExpandedClub === code) ? null : code;
          render();
        });
      });
      document.querySelectorAll("[data-h2h-view]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.h2hView = btn.dataset.h2hView;
          saveUi();
          render();
        });
      });
      document.querySelectorAll("[data-h2h-pmode]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.h2hPtsMode = btn.dataset.h2hPmode;
          saveUi();
          render();
        });
      });
      document.querySelectorAll("[data-h2h-gwmode]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.h2hGwMode = btn.dataset.h2hGwmode;
          saveUi();
          render();
        });
      });
      document.querySelectorAll("[data-h2h-cmob]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.h2hClubMobGrp = btn.dataset.h2hCmob;
          if (ui.h2hClubSortCol !== "name") {
            const suf = ui.h2hClubSortCol.replace(/^(att|def)_/, "");
            ui.h2hClubSortCol = (ui.h2hClubMobGrp === "def" ? "def_" : "att_") + (suf || "cal");
          }
          saveUi();
          render();
        });
      });
      const ptsWrap = document.getElementById("h2h-pts-wrap");
      const ptsTip = document.getElementById("h2h-pts-tip");
      const ptsVline = document.getElementById("h2h-pts-vline");
      const ptsHdot = document.getElementById("h2h-pts-hdot");
      if (ptsWrap && ptsTip) {
        const hidePtsTip = () => {
          ptsTip.style.display = "none";
          if (ptsVline) ptsVline.setAttribute("visibility", "hidden");
          if (ptsHdot) ptsHdot.setAttribute("visibility", "hidden");
        };
        const showPtsTip = (idx) => {
          const d = H2H_PTS_TIPS[idx];
          if (!d) { hidePtsTip(); return; }
          if (ptsVline) {
            ptsVline.setAttribute("x1", d.px.toFixed(1));
            ptsVline.setAttribute("x2", d.px.toFixed(1));
            ptsVline.setAttribute("visibility", "visible");
          }
          if (ptsHdot) {
            ptsHdot.setAttribute("cx", d.px.toFixed(1));
            ptsHdot.setAttribute("cy", d.py.toFixed(1));
            ptsHdot.setAttribute("fill", d.dotColor || "var(--primary)");
            ptsHdot.setAttribute("visibility", "visible");
          }
          const gapSign = d.gap > 0 ? "+" : (d.gap < 0 ? "-" : "");
          const gapStatus = d.gap > 0
            ? `<span class="c-primary">+${d.gap} pts · You ahead</span>`
            : (d.gap < 0
                ? `<span style="color:var(--amber);font-weight:800;">−${Math.abs(d.gap)} pts · Rival ahead</span>`
                : `<span class="c-muted">0 pts · Level</span>`);
          const gwNetDiff = d.gwDiff;
          const gwDiffCls = gwNetDiff > 0 ? "c-green" : (gwNetDiff < 0 ? "c-red" : "c-muted");
          const gwDiffStr = gwNetDiff > 0 ? `+${gwNetDiff}` : (gwNetDiff < 0 ? `−${Math.abs(gwNetDiff)}` : "0");
          const chipsHtml = (d.yC || d.rC)
            ? `<span style="display:inline-flex;gap:4px;">${d.yC ? `<span class="h2h-chip-pill you" style="font-size:9px;padding:0.5px 5px;">You: ${esc(d.yC)}</span>` : ""}${d.rC ? `<span class="h2h-chip-pill riv" style="font-size:9px;padding:0.5px 5px;">Riv: ${esc(d.rC)}</span>` : ""}</span>`
            : "";

          ptsTip.innerHTML = `
            <div class="h2h-pts-tip-hdr">
              <span>Gameweek ${d.g}</span>
              ${chipsHtml}
            </div>
            <div class="h2h-pts-tip-row">
              <span class="c-muted">Cumulative Gap</span>
              <b class="tabular">${gapStatus}</b>
            </div>
            <div class="h2h-pts-tip-row">
              <span class="c-muted">GW${d.g} Score</span>
              <span class="tabular">
                <b class="c-primary">${d.yPts}</b>${d.yHit ? `<span class="c-red" style="font-size:9.5px;"> (-${d.yHit})</span>` : ""} vs
                <b style="color:var(--amber);">${d.rPts}</b>${d.rHit ? `<span class="c-red" style="font-size:9.5px;"> (-${d.rHit})</span>` : ""}
                <b class="${gwDiffCls}"> (${gwDiffStr})</b>
              </span>
            </div>
            <div class="h2h-pts-tip-row">
              <span class="c-muted">Season Total</span>
              <span class="tabular"><b>${fmtNum(d.yTot)}</b> vs <b>${fmtNum(d.rTot)}</b> pts</span>
            </div>
          `;
          ptsTip.style.display = "block";
          const wrapW = ptsWrap.clientWidth || d.w;
          const wrapH = ptsWrap.clientHeight || d.h;
          const xFrac = d.px / Math.max(1, d.w);
          const yFrac = d.py / Math.max(1, d.h);
          const tipW = ptsTip.offsetWidth || 205;
          const tipH = ptsTip.offsetHeight || 82;
          let leftPx = xFrac * wrapW + 12;
          if (leftPx + tipW > wrapW - 6) leftPx = xFrac * wrapW - tipW - 12;
          leftPx = Math.max(4, Math.min(wrapW - tipW - 4, leftPx));
          let topPx = yFrac * wrapH - tipH - 10;
          if (topPx < 4) topPx = Math.min(wrapH - tipH - 4, yFrac * wrapH + 14);
          ptsTip.style.left = Math.round(leftPx) + "px";
          ptsTip.style.top = Math.round(Math.max(4, topPx)) + "px";
        };
        ptsWrap.querySelectorAll(".h2h-pts-hit").forEach(rect => {
          rect.addEventListener("mouseenter", () => showPtsTip(Number(rect.dataset.h2hPtsi)));
          rect.addEventListener("click", (e) => { e.stopPropagation(); showPtsTip(Number(rect.dataset.h2hPtsi)); });
        });
        ptsWrap.addEventListener("mouseleave", hidePtsTip);
      }
      document.querySelectorAll("[data-h2h-filter]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.h2hFilter = btn.dataset.h2hFilter;
          saveUi();
          render();
        });
      });
      document.querySelectorAll("[data-h2h-pos]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.h2hPos = btn.dataset.h2hPos;
          saveUi();
          render();
        });
      });
      document.querySelectorAll("th[data-h2h-sort]").forEach(th => {
        th.addEventListener("click", () => {
          const col = th.dataset.h2hSort;
          if (ui.h2hSortCol === col) ui.h2hSortAsc = !ui.h2hSortAsc;
          else {
            ui.h2hSortCol = col;
            ui.h2hSortAsc = (col === "name");
          }
          saveUi();
          render();
        });
      });
      document.querySelectorAll("th[data-h2h-csort]").forEach(th => {
        th.addEventListener("click", () => {
          const col = th.dataset.h2hCsort;
          if (ui.h2hClubSortCol === col) ui.h2hClubSortAsc = !ui.h2hClubSortAsc;
          else {
            ui.h2hClubSortCol = col;
            ui.h2hClubSortAsc = (col === "name");
          }
          saveUi();
          render();
        });
      });
      document.querySelectorAll("tr.p-row[data-h2h-club]").forEach(tr => {
        tr.addEventListener("click", () => {
          const code = tr.dataset.h2hClub;
          ui.h2hExpandedClub = (ui.h2hExpandedClub === code) ? null : code;
          render();
        });
      });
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
      const curP = PMAP[curId] || PMAP[origId];
      const origP = PMAP[origId];
      if (!modal || !MY_TEAM || !curP) return;

      const meta = benchMeta();
      const padTop = Math.max(16, Math.min((window.innerHeight || 700) - 430, Math.round((clickY || 140) - 90)));
      modal.style.paddingTop = padTop + "px";

      const targetPos = (origP || curP).pos;
      const pool = PLAYERS
        .filter(p => p.pos === targetPos && !squadPickMap[p.id])
        .sort((a, b) => (benchPctFor(b, meta) - benchPctFor(a, meta)) || (b.pts - a.pts));

      const curLv = livePickMap[curId];
      const isCurCap = Boolean(curLv && curLv.is_captain);
      const isCurVc = Boolean(curLv && curLv.is_vice_captain);
      const roleRowHtml = `
        <div class="swap-role-row">
          <button type="button" class="swap-role-btn ${isCurCap ? "is-active" : ""}" id="btn-set-cap">${isCurCap ? "Captain (C) ✓" : "Set Captain (C)"}</button>
          <button type="button" class="swap-role-btn is-vc ${isCurVc ? "is-active" : ""}" id="btn-set-vc">${isCurVc ? "Vice-Captain (VC) ✓" : "Set Vice (VC)"}</button>
        </div>
      `;

      const restoreHtml = (origId !== curId && origP)
        ? `<button type="button" class="swap-restore" id="swap-restore-btn">Restore original: ${esc(origP.name)} (${esc(origP.team)} · £${origP.cost.toFixed(1)}m)</button>`
        : "";

      modal.innerHTML = `
        <div class="swap-dialog" role="dialog" aria-modal="true">
          <div class="swap-dlg-hdr">
            <span>${esc(curP.name)} (${esc(targetPos)}) · Manage Pick</span>
            <button type="button" class="swap-dlg-close" id="swap-dlg-close" title="Close">×</button>
          </div>
          <div class="swap-dlg-body">
            ${roleRowHtml}
            ${restoreHtml}
            <input type="text" class="inp" id="swap-search-inp" placeholder="Search ${esc(targetPos)} by name or club..." autocomplete="off" />
            <div class="swap-list" id="swap-opt-list"></div>
          </div>
        </div>
      `;
      modal.classList.add("open");

      const setCapBtn = document.getElementById("btn-set-cap");
      if (setCapBtn) {
        setCapBtn.addEventListener("click", () => {
          saveCapOverride(MY_TEAM, "cap", curId);
          closeSwapModal();
          render();
        });
      }
      const setVcBtn = document.getElementById("btn-set-vc");
      if (setVcBtn) {
        setVcBtn.addEventListener("click", () => {
          saveCapOverride(MY_TEAM, "vc", curId);
          closeSwapModal();
          render();
        });
      }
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
          const bp = benchPctFor(p, meta);
          return `
            <div class="swap-opt" data-pick-pid="${p.id}">
              <div class="act-combo-left">
                ${crestHTML(p.team, 18)}
                <div class="act-combo-name">${esc(p.name)}</div>
                <span class="act-combo-sub">${esc(p.team)} · £${p.cost.toFixed(1)}m</span>
              </div>
              <span class="tabular c-primary" style="font-weight:800;flex-shrink:0;">${bp.toFixed(1)}%</span>
            </div>
          `;
        }).join("");

        listEl.querySelectorAll(".swap-opt[data-pick-pid]").forEach(el => {
          el.addEventListener("click", () => {
            const newId = parseInt(el.dataset.pickPid, 10);
            saveSquadSwap(MY_TEAM, origId, newId);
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
          saveSquadSwap(MY_TEAM, origId, origId);
          closeSwapModal();
          render();
        });
      }
      modal.onclick = ev => { if (ev.target === modal) closeSwapModal(); };
    }

    function render() {
      const app = document.getElementById("app");
      if (!app) return;
      if (TAB === "clubs") app.innerHTML = renderClubsTab();
      else if (TAB === "fixtures") app.innerHTML = renderFixturesTab();
      else if (TAB === "h2h") app.innerHTML = renderH2HTab();
      else app.innerHTML = renderPlayersTab();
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
    let _lastWinW = window.innerWidth || 0;
    let _resizeTid = null;
    window.addEventListener("resize", () => {
      updateFrameHeight();
      if (TAB === "fixtures" || TAB === "h2h") {
        const w = window.innerWidth || 0;
        if (Math.abs(w - _lastWinW) > 20) {
          _lastWinW = w;
          clearTimeout(_resizeTid);
          _resizeTid = setTimeout(() => render(), 120);
        }
      }
    });
    render();
  </script>
</body>
</html>
"""


def _on_league_select() -> None:
    sel_val = st.session_state.get("oa_league_sel")
    if isinstance(sel_val, int) and sel_val > 0:
        st.session_state["oa_league_id"] = str(sel_val)
        st.session_state["oa_league_id_input"] = str(sel_val)
        st.session_state["oa_league_err"] = None
        st.query_params["league_id"] = str(sel_val)
    elif sel_val == 0:
        st.session_state["oa_league_id"] = ""
        st.session_state["oa_league_id_input"] = ""
        st.session_state["oa_league_err"] = None
        if "league_id" in st.query_params:
            del st.query_params["league_id"]


def _on_rival_select() -> None:
    sel_val = st.session_state.get("oa_rival_sel")
    if isinstance(sel_val, int) and sel_val > 0:
        st.session_state["oa_rival_id"] = str(sel_val)
        st.session_state["oa_rival_id_input"] = str(sel_val)
        st.session_state["oa_rival_err"] = None
        st.query_params["rival_id"] = str(sel_val)
    elif sel_val == 0:
        st.session_state["oa_rival_id"] = ""
        st.session_state["oa_rival_id_input"] = ""
        st.session_state["oa_rival_err"] = None
        if "rival_id" in st.query_params:
            del st.query_params["rival_id"]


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
        and st.session_state.get("_oa_last_refresh_ts") != latest_ts
    ):
        st.session_state["_oa_last_refresh_ts"] = latest_ts
        load_shared_fpl_metadata.clear()
        load_shared_fpl_players_df.clear()
        load_fixtures_model_df.clear()
        load_pl_bookmaker_odds.clear()
        load_gw_points.clear()
        st.rerun(scope="app")


def main() -> None:
    _inject_page_chrome_css()

    meta = load_fpl_metadata()
    updated_str = _format_updated_ts(meta.get("scraped_at"))
    render_data_health_banner(meta.get("scraped_at"), sla_minutes=45, label="FPL data")

    raw_qp_tab = st.query_params.get("oa_tab") or st.query_params.get("tab") or ""
    qp_tab = raw_qp_tab if raw_qp_tab in TAB_KEYS else "players"
    if "oa_active_tab" not in st.session_state or st.session_state["oa_active_tab"] not in TAB_KEYS:
        st.session_state["oa_active_tab"] = qp_tab
    elif raw_qp_tab in TAB_KEYS and raw_qp_tab != st.session_state.get("_oa_last_qp_tab"):
        st.session_state["oa_active_tab"] = raw_qp_tab
    active_tab = st.session_state["oa_active_tab"]
    st.session_state["_oa_last_qp_tab"] = active_tab

    gw_num = meta.get("current_gameweek")
    gw_pill_html = f'<span class="fpl-nav-pill tabular">GW{int(gw_num)}</span>' if gw_num else ""
    upd_html = f'<div class="fpl-upd-meta">Updated: <b>{updated_str}</b></div>' if updated_str else ""
    with st.container(key="oa_nav_bar"):
        st.markdown(
            f"""
            <div class="fpl-unified-nav">
              <div class="fpl-nav-left">
                <span class="fpl-pl-emblem" style="-webkit-mask-image:url('{PL_ICON_URI}');mask-image:url('{PL_ICON_URI}');"></span>
                <span class="fpl-nav-title">FPL Ownership Analysis</span>
                {gw_pill_html}
              </div>
              {upd_html}
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.container(key="oa_tabs_row"):
            t_cols = st.columns(len(TABS))
            for col, (t_key, t_lbl) in zip(t_cols, TABS):
                with col:
                    if st.button(
                        t_lbl,
                        key=f"oa_tab_btn_{t_key}",
                        type="primary" if active_tab == t_key else "secondary",
                    ):
                        st.session_state["oa_active_tab"] = t_key
                        st.session_state["_oa_last_qp_tab"] = t_key
                        st.query_params["oa_tab"] = t_key
                        if "tab" in st.query_params:
                            del st.query_params["tab"]
                        st.rerun()

    if st.query_params.get("oa_tab") != active_tab:
        st.query_params["oa_tab"] = active_tab
    if "tab" in st.query_params:
        del st.query_params["tab"]

    # Sync shared FPL Manager ID across Transfer Room & Ownership Analysis
    if "tr_team_id" not in st.session_state:
        qp_tid = str(st.query_params.get("team_id", "") or "").strip()
        st.session_state["tr_team_id"] = (
            qp_tid if (qp_tid.isdigit() and int(qp_tid) > 0) else get_cookie_int_str(COOKIE_FPL_TEAM_ID)
        )
    if "oa_league_id" not in st.session_state:
        qp_lid = str(st.query_params.get("league_id", "") or "").strip()
        st.session_state["oa_league_id"] = (
            qp_lid if (qp_lid.isdigit() and int(qp_lid) > 0) else get_cookie_int_str(COOKIE_FPL_LEAGUE_ID)
        )
    if "oa_rival_id" not in st.session_state:
        qp_rid = str(st.query_params.get("rival_id", "") or "").strip()
        st.session_state["oa_rival_id"] = (
            qp_rid if (qp_rid.isdigit() and int(qp_rid) > 0) else get_cookie_int_str(COOKIE_FPL_RIVAL_ID)
        )

    if st.session_state.pop("oa_clear_team_pending", False):
        st.session_state["oa_team_id_input"] = ""
    elif "oa_team_id_input" not in st.session_state:
        st.session_state["oa_team_id_input"] = st.session_state["tr_team_id"]

    clear_lg_pending = st.session_state.pop("oa_clear_league_pending", False)
    if clear_lg_pending:
        st.session_state["oa_league_id_input"] = ""
        st.session_state["oa_league_sel"] = 0
    elif "oa_league_id_input" not in st.session_state:
        st.session_state["oa_league_id_input"] = st.session_state["oa_league_id"]

    clear_rv_pending = st.session_state.pop("oa_clear_rival_pending", False)
    if clear_rv_pending:
        st.session_state["oa_rival_id_input"] = ""
        st.session_state["oa_rival_sel"] = 0
    elif "oa_rival_id_input" not in st.session_state:
        st.session_state["oa_rival_id_input"] = st.session_state["oa_rival_id"]

    active_tid = str(st.session_state.get("tr_team_id", "") or "").strip()
    my_team_data = None
    my_team_err = st.session_state.get("oa_team_err")

    # Resolve team first so we can list manager mini-leagues in the dropdown
    if not my_team_err and active_tid.isdigit() and int(active_tid) > 0:
        if st.query_params.get("team_id") != active_tid:
            st.query_params["team_id"] = active_tid
        with st.spinner("Loading FPL squad..."):
            my_team_data, my_team_err = load_my_team(int(active_tid))

    active_lid = str(st.session_state.get("oa_league_id", "") or "").strip()
    minileague_data = None
    minileague_err = st.session_state.get("oa_league_err")
    if not minileague_err and active_lid.isdigit() and int(active_lid) > 0:
        if st.query_params.get("league_id") != active_lid:
            st.query_params["league_id"] = active_lid
        gw_hint = (my_team_data or {}).get("current_gw") or meta.get("current_gameweek")
        with st.spinner("Loading mini-league standings & manager picks (up to Top 100)..."):
            minileague_data, minileague_err = load_minileague_ownership(int(active_lid), gw_hint)
        if isinstance(minileague_data, dict) and minileague_data.get("fetched_at"):
            minileague_data = {
                **minileague_data,
                "fetched_at_str": format_ts_user(minileague_data["fetched_at"], fmt="%H:%M", include_tz=True),
            }

    _h2h_rid_str = str(st.session_state.get("oa_rival_id", "") or "").strip()
    _h2h_compact = (
        active_tab == "h2h"
        and bool(active_tid)
        and bool(_h2h_rid_str)
        and not my_team_err
        and not minileague_err
        and not st.session_state.get("oa_rival_err")
    )
    with st.container(key="oa_ctrl_bar"):
        _ids_lbl = f"Squad & Rival IDs (Team {active_tid}" + (f" · League {active_lid}" if active_lid else "") + f" · Rival {_h2h_rid_str})"
        _ctrl_inner = st.expander(_ids_lbl, expanded=False) if _h2h_compact else st.container()
        with _ctrl_inner:
            with st.form("oa_team_form", clear_on_submit=False):
                t_col1, t_col2, t_col3 = st.columns([2.1, 0.85, 1.05], vertical_alignment="center")
                with t_col1:
                    st.text_input(
                        "FPL Manager ID",
                        placeholder="Enter FPL Manager ID (e.g. 123456)",
                        label_visibility="collapsed",
                        key="oa_team_id_input",
                    )
                with t_col2:
                    load_team_clicked = st.form_submit_button("Load Team", type="primary", width="stretch")
                with t_col3:
                    clear_team_clicked = st.form_submit_button("Clear Transfers", width="stretch")

            # Mini-league selector + manual ID form
            leagues_list = (my_team_data or {}).get("leagues") or []
            private_leagues = [lg for lg in leagues_list if lg.get("league_type") == "x"]
            other_leagues = [lg for lg in leagues_list if lg.get("league_type") != "x"][:12]
            league_choices = [0] + [int(lg["id"]) for lg in (private_leagues + other_leagues)]
            league_labels = {0: "Select manager mini-league..."}
            for lg in (private_leagues + other_leagues):
                lid = int(lg["id"])
                rk = lg.get("entry_rank")
                rc = lg.get("rank_count")
                suffix = f"#{rk}" + (f"/{rc}" if rc else "") if rk else ""
                prefix = "★ " if lg.get("league_type") == "x" else ""
                league_labels[lid] = f"{prefix}{lg.get('name', lid)}" + (f" ({suffix})" if suffix else "")

            cur_lid_str = str(st.session_state.get("oa_league_id", "") or "").strip()
            cur_lid_int = int(cur_lid_str) if cur_lid_str.isdigit() else 0
            if "oa_league_sel" not in st.session_state or st.session_state["oa_league_sel"] not in league_choices:
                st.session_state["oa_league_sel"] = cur_lid_int if cur_lid_int in league_choices else 0

            if league_choices and len(league_choices) > 1:
                l_sel_col, l_form_col = st.columns([1.55, 2.45], vertical_alignment="center")
            else:
                l_sel_col = None
                l_form_col = st.container()

            if l_sel_col is not None:
                with l_sel_col:
                    st.selectbox(
                        "Manager Mini-League",
                        options=league_choices,
                        format_func=lambda x: league_labels.get(x, str(x)),
                        label_visibility="collapsed",
                        key="oa_league_sel",
                        on_change=_on_league_select,
                    )

            with l_form_col:
                with st.form("oa_league_form", clear_on_submit=False):
                    lf1, lf2, lf3, lf4 = st.columns([1.35, 0.82, 0.82, 0.56], vertical_alignment="center")
                    with lf1:
                        st.text_input(
                            "Mini-League ID",
                            placeholder="Mini-League ID (max Top 100)",
                            label_visibility="collapsed",
                            key="oa_league_id_input",
                        )
                    with lf2:
                        load_lg_clicked = st.form_submit_button("Load League", type="secondary", width="stretch")
                    with lf3:
                        clear_lg_clicked = st.form_submit_button("Clear League", width="stretch")
                    with lf4:
                        refresh_lg_clicked = st.form_submit_button("↻", help="Force refresh mini-league picks", width="stretch", disabled=not bool(active_lid))

            load_rv_clicked = False
            clear_rv_clicked = False
            if active_tab == "h2h":
                ml_managers = [
                    m for m in ((minileague_data or {}).get("managers") or [])
                    if str(m.get("entry") or "") != active_tid
                ]
                rival_choices = [0] + [int(m["entry"]) for m in ml_managers if m.get("entry")]
                ml_title = (minileague_data or {}).get("league_name") or "Mini-League"
                rival_labels = {0: f"Select rival from {ml_title}..."}
                for m in ml_managers:
                    eid_m = int(m["entry"])
                    rk = m.get("rank")
                    pts = m.get("total")
                    e_name = m.get("entry_name") or f"Team {eid_m}"
                    p_name = m.get("player_name") or ""
                    rk_str = f"#{rk} " if rk else ""
                    pts_str = f" ({pts} pts)" if pts else ""
                    p_str = f" · {p_name}" if p_name else ""
                    rival_labels[eid_m] = f"{rk_str}{e_name}{p_str}{pts_str}"

                cur_rid_str = str(st.session_state.get("oa_rival_id", "") or "").strip()
                cur_rid_int = int(cur_rid_str) if cur_rid_str.isdigit() else 0
                if "oa_rival_sel" not in st.session_state or st.session_state["oa_rival_sel"] not in rival_choices:
                    st.session_state["oa_rival_sel"] = cur_rid_int if cur_rid_int in rival_choices else 0

                if len(rival_choices) > 1:
                    r_sel_col, r_form_col = st.columns([1.8, 2.2], vertical_alignment="center")
                else:
                    r_sel_col = None
                    r_form_col = st.container()

                if r_sel_col is not None:
                    with r_sel_col:
                        st.selectbox(
                            "Mini-League Rival",
                            options=rival_choices,
                            format_func=lambda x: rival_labels.get(x, str(x)),
                            label_visibility="collapsed",
                            key="oa_rival_sel",
                            on_change=_on_rival_select,
                        )

                with r_form_col:
                    with st.form("oa_rival_form", clear_on_submit=False):
                        rf1, rf2, rf3 = st.columns([1.5, 0.85, 0.85], vertical_alignment="center")
                        with rf1:
                            st.text_input(
                                "Rival FPL Manager ID",
                                placeholder="Rival FPL Manager ID",
                                label_visibility="collapsed",
                                key="oa_rival_id_input",
                            )
                        with rf2:
                            load_rv_clicked = st.form_submit_button("Load Rival", type="secondary", width="stretch")
                        with rf3:
                            clear_rv_clicked = st.form_submit_button("Clear Rival", width="stretch")

    if clear_team_clicked:
        st.session_state["tr_clear_swaps_nonce"] = int(st.session_state.get("tr_clear_swaps_nonce", 0)) + 1
        st.rerun()
    elif load_team_clicked:
        cleaned = str(st.session_state.get("oa_team_id_input", "") or "").strip()
        if cleaned.isdigit() and int(cleaned) > 0:
            st.session_state["tr_team_id"] = cleaned
            st.session_state["oa_team_err"] = None
            st.query_params["team_id"] = cleaned
            st.rerun()
        elif cleaned:
            st.session_state["oa_team_err"] = "Please enter a valid numeric FPL Manager ID."
            st.rerun()
        else:
            st.session_state["tr_team_id"] = ""
            st.session_state["oa_team_err"] = None
            if "team_id" in st.query_params:
                del st.query_params["team_id"]
            st.rerun()

    if refresh_lg_clicked and active_lid:
        load_minileague_ownership.clear()
        st.rerun()
    elif clear_lg_clicked:
        st.session_state["oa_league_id"] = ""
        st.session_state["oa_league_err"] = None
        st.session_state["oa_clear_league_pending"] = True
        if "league_id" in st.query_params:
            del st.query_params["league_id"]
        st.rerun()
    elif load_lg_clicked:
        cleaned_lg = str(st.session_state.get("oa_league_id_input", "") or "").strip()
        if cleaned_lg.isdigit() and int(cleaned_lg) > 0:
            st.session_state["oa_league_id"] = cleaned_lg
            st.session_state["oa_league_err"] = None
            st.query_params["league_id"] = cleaned_lg
            st.rerun()
        elif cleaned_lg:
            st.session_state["oa_league_err"] = "Please enter a valid numeric FPL Mini-League ID."
            st.rerun()
        else:
            st.session_state["oa_league_id"] = ""
            st.session_state["oa_league_err"] = None
            if "league_id" in st.query_params:
                del st.query_params["league_id"]
            st.rerun()

    if clear_rv_clicked:
        st.session_state["oa_rival_id"] = ""
        st.session_state["oa_rival_err"] = None
        st.session_state["oa_clear_rival_pending"] = True
        if "rival_id" in st.query_params:
            del st.query_params["rival_id"]
        st.rerun()
    elif load_rv_clicked:
        cleaned_rv = str(st.session_state.get("oa_rival_id_input", "") or "").strip()
        if cleaned_rv.isdigit() and int(cleaned_rv) > 0:
            st.session_state["oa_rival_id"] = cleaned_rv
            st.session_state["oa_rival_err"] = None
            st.query_params["rival_id"] = cleaned_rv
            st.rerun()
        elif cleaned_rv:
            st.session_state["oa_rival_err"] = "Please enter a valid numeric Rival FPL Manager ID."
            st.rerun()
        else:
            st.session_state["oa_rival_id"] = ""
            st.session_state["oa_rival_err"] = None
            if "rival_id" in st.query_params:
                del st.query_params["rival_id"]
            st.rerun()

    active_rid = str(st.session_state.get("oa_rival_id", "") or "").strip()
    rival_team_data = None
    rival_team_err = st.session_state.get("oa_rival_err")
    if active_tab == "h2h" and not rival_team_err and active_rid.isdigit() and int(active_rid) > 0:
        if st.query_params.get("rival_id") != active_rid:
            st.query_params["rival_id"] = active_rid
        with st.spinner("Loading rival squad..."):
            rival_team_data, rival_team_err = load_my_team(int(active_rid))

    cur_gw = _safe_int((my_team_data or {}).get("current_gw") or meta.get("current_gameweek"), 15)
    next_gw = _safe_int(meta.get("next_gameweek"), cur_gw + 1)
    try:
        tasks = {
            "df_players": load_players_df,
            "teams_meta": load_team_meta,
            "gw_pts": lambda gw=cur_gw: load_gw_points(gw),
        }
        if active_tab in ("fixtures", "h2h"):
            tasks["fx_df"] = load_fixtures_model_df
            tasks["odds"] = load_pl_bookmaker_odds
        res = run_parallel(tasks, max_workers=4)
        df_players = res["df_players"]
        teams_meta = res["teams_meta"]
        pts_gw, gw_pts_map = res["gw_pts"]
        players_payload, has_global_eo = build_players_payload(df_players, gw_pts_map)
        fixtures_cal = (
            build_fixtures_calendar_payload(res["fx_df"], pair_to_odds=res["odds"])
            if active_tab in ("fixtures", "h2h")
            else None
        )
    except Exception as e:
        render_api_error("FPL Ownership Analysis", e)
        st.stop()

    bundle = {
        "tab": active_tab,
        "next_gw": next_gw,
        "points_gw": int(pts_gw or cur_gw),
        "players": players_payload,
        "teams": teams_meta,
        "has_global_eo": has_global_eo,
        "my_team": my_team_data,
        "my_team_error": my_team_err,
        "clear_swaps_nonce": int(st.session_state.get("tr_clear_swaps_nonce", 0)),
        "minileague": minileague_data,
        "minileague_error": minileague_err,
        "fixtures_cal": fixtures_cal,
        "rival_team": rival_team_data,
        "rival_team_error": rival_team_err,
    }
    html = HTML_TEMPLATE.replace("__DATA_JSON__", json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    cookie_updates: dict[str, str] = {}
    if not active_tid or not my_team_err:
        cookie_updates[COOKIE_FPL_TEAM_ID] = active_tid
    if not active_lid or not minileague_err:
        cookie_updates[COOKIE_FPL_LEAGUE_ID] = active_lid
    if not active_rid or not rival_team_err:
        cookie_updates[COOKIE_FPL_RIVAL_ID] = active_rid
    html = inject_cookie_sync(html, cookie_updates)
    components.html(html, height=1300, scrolling=False)
    _watch_data_updates(str(meta.get("scraped_at") or ""))


if __name__ == "__main__":
    main()
