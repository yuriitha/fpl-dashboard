import os as _os
import sys as _sys

import streamlit as st

st.set_page_config(
    page_title="Premier League",
    layout="wide",
    initial_sidebar_state="expanded",
)

_ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _ROOT_DIR not in _sys.path:
    _sys.path.insert(0, _ROOT_DIR)

from sidebar_icons import inject_sidebar_icons
from league_dashboard import render_league_page

inject_sidebar_icons()

PL_FOTMOB_IDS = {
    # Current 20 PL clubs
    "ARS": 9825, "AVL": 10252, "BOU": 8678, "BRE": 9937, "BHA": 10204,
    "CHE": 8455, "COV": 8669, "CRY": 9826, "EVE": 8668, "FUL": 9879,
    "HUL": 8667, "IPS": 9902, "LEE": 8463, "LIV": 8650, "MCI": 8456,
    "MUN": 10260, "NEW": 10261, "NFO": 10203, "TOT": 8586, "SUN": 8472,
    # Historical PL clubs (2010/11-2025/26)
    "BIR": 8658, "BLB": 8655, "BLP": 8483, "BOL": 8559, "BUR": 8191,
    "CAR": 8344, "HUD": 9796, "LEI": 8197, "LUT": 8346, "MID": 8549,
    "NOR": 9850, "QPR": 10172, "REA": 9798, "SHU": 8657, "SOU": 8466,
    "STK": 10194, "SWA": 10003, "WAT": 9817, "WBA": 8659, "WHU": 8654,
    "WIG": 8528, "WOL": 8602,
}

# Contrast-verified colors for clubs whose raw FotMob shade falls below 2.5:1 on light (#f1f4f9) or dark (#161b26)
PL_COLOR_OVERRIDES = {
    "WOL": ("#c97a00", "#FBA71B"),
    "WAT": ("#b88200", "#FBEE23"),
    "COV": ("#2b82c9", "#6bb5ea"),
    "HUL": ("#c76f00", "#fd9416"),
    "MCI": ("#2e7db8", "#76b4e5"),
    "LIV": ("#911712", "#e02424"),
    "CHE": ("#051495", "#2563eb"),
    "WHU": ("#7B2B3A", "#b84a68"),
    "BUR": ("#5E1444", "#a8558c"),
    "AVL": ("#7D1142", "#c43c76"),
    "CRY": ("#0055A5", "#1d7be0"),
    "WBA": ("#002F68", "#3b7dd8"),
    "QPR": ("#0054A4", "#1d7be0"),
    "IPS": ("#0333A0", "#2974e6"),
    "BIR": ("#0032A0", "#2b78e4"),
}

render_league_page(
    league_name="Premier League",
    div_key="England__Premier League__1",
    fixtures_endpoint="/fpl_fixtures_model",
    fixtures_local_filename="fpl_fixtures_model.parquet",
    store_key="pl_strength_ui_state_v1",
    session_ver_key="pl_strength_data_ver",
    fallback_fotmob_ids=PL_FOTMOB_IDS,
    color_overrides=PL_COLOR_OVERRIDES,
    historical_slug="premier-league",
)
