import importlib as _importlib
import os as _os
import sys as _sys

import streamlit as st

st.set_page_config(
    page_title="Azerbaijan Premier League",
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
    league_name="Premier League",
    div_key="Azerbaijan__Premier League__1",
    fixtures_endpoint="/azerbaijan_premier_league_fixtures_model",
    fixtures_local_filename="azerbaijan_premier_league_fixtures_model.parquet",
    store_key="azerbaijan_premier_league_strength_ui_state_v1",
    session_ver_key="azerbaijan_premier_league_strength_data_ver",
    historical_slug="azerbaijan-premier-league",
)
