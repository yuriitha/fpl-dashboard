import streamlit as st

st.set_page_config(page_title="UCL Attacking Stats", layout="wide")
import os as _os, sys as _sys
_ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _ROOT_DIR not in _sys.path:
    _sys.path.insert(0, _ROOT_DIR)
from sidebar_icons import inject_sidebar_icons
inject_sidebar_icons()


st.title("UCL Attacking Stats 📊")
st.info("### 🏗️ Work In Progress")
st.write("This page is currently under development. Come back soon!")

if st.button("Back to Main"):
    st.switch_page("FPL_Main_Info.py")
