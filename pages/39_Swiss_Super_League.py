import os as _os
import sys as _sys

import streamlit as st

st.set_page_config(
    page_title="Super League",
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
    league_name="Super League",
    div_key="Switzerland__Super League__1",
    fixtures_endpoint="/swiss_super_league_fixtures_model",
    fixtures_local_filename="swiss_super_league_fixtures_model.parquet",
    store_key="swiss_super_league_strength_ui_state_v1",
    session_ver_key="swiss_super_league_strength_data_ver",
    historical_slug="swiss-super-league",
)
