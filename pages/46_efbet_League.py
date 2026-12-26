import os as _os
import sys as _sys

import streamlit as st

st.set_page_config(
    page_title="efbet League",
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
    league_name="efbet League",
    div_key="Bulgaria__efbet League__1",
    fixtures_endpoint="/efbet_league_fixtures_model",
    fixtures_local_filename="efbet_league_fixtures_model.parquet",
    store_key="efbet_league_strength_ui_state_v1",
    session_ver_key="efbet_league_strength_data_ver",
    historical_slug="first-professional-league",
)
