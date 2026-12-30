import importlib as _importlib
import os as _os
import sys as _sys

import streamlit as st

st.set_page_config(
    page_title="WWIN Liga BiH",
    layout="wide",
    initial_sidebar_state="expanded",
)

_ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _ROOT_DIR not in _sys.path:
    _sys.path.insert(0, _ROOT_DIR)

import sidebar_icons as _sidebar_icons
from league_dashboard import render_league_page

try:
    _si_mtime = _os.path.getmtime(_sidebar_icons.__file__)
except OSError:
    _si_mtime = None
if _si_mtime is not None and getattr(_sidebar_icons, "_LOADED_MTIME", None) != _si_mtime:
    _importlib.reload(_sidebar_icons)
_sidebar_icons.inject_sidebar_icons()

render_league_page(
    league_name="WWIN Liga BiH",
    div_key="Bosnia and Herzegovina__WWIN Liga BiH__1",
    fixtures_endpoint="/wwin_liga_bih_fixtures_model",
    fixtures_local_filename="wwin_liga_bih_fixtures_model.parquet",
    store_key="wwin_liga_bih_strength_ui_state_v1",
    session_ver_key="wwin_liga_bih_strength_data_ver",
    historical_slug="wwin-liga-bih",
)
