import os as _os
import sys as _sys

import streamlit as st

st.set_page_config(
    page_title="Ligue 1",
    layout="wide",
    initial_sidebar_state="expanded",
)

_ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _ROOT_DIR not in _sys.path:
    _sys.path.insert(0, _ROOT_DIR)

from sidebar_icons import inject_sidebar_icons
from league_dashboard import render_league_page

inject_sidebar_icons()

render_league_page(
    league_name="Ligue 1",
    div_key="France__Ligue 1__1",
    fixtures_endpoint="/ligue1_fixtures_model",
    fixtures_local_filename="ligue1_fixtures_model.parquet",
    store_key="ligue1_strength_ui_state_v1",
    session_ver_key="ligue1_strength_data_ver",
    historical_slug="ligue-1",
)
