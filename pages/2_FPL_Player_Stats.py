import importlib
import json
import math
import os
import sys

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(
    page_title="FPL Player Stats",
    layout="wide",
    initial_sidebar_state="expanded",
)

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import sidebar_icons

if "FPL_Player_Stats" not in getattr(sidebar_icons, "_SIDEBAR_ICONS_CSS", ""):
    importlib.reload(sidebar_icons)
sidebar_icons.inject_sidebar_icons()

LOCAL_STREAMLIT_DIR = "/opt/streamlit"
PL_ICON_URI = f"data:image/png;base64,{sidebar_icons._PL_MASK_B64}"

from fpl_common import (
    API_BASE,
    COOKIE_FPL_TEAM_ID,
    api_get,
    format_ts_user,
    get_cookie_int_str,
    inject_cookie_sync,
    inject_tz_cookie_sync,
    load_shared_fpl_metadata,
    render_api_error,
    render_data_health_banner,
    PL_FOTMOB_IDS,
    PL_COLOR_OVERRIDES,
    load_team_meta as _shared_load_team_meta,
)



def _inject_page_chrome_css() -> None:
    st.markdown(
        """
    <style>
        html, body, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
            overscroll-behavior: none !important;
        }
        [data-testid="stHeaderActionElements"], a.header-anchor {
            display: none !important;
        }
        .block-container,
        [data-testid="stMainBlockContainer"] {
            padding-top: 2.8rem !important;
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
        .st-key-ps_tid_bridge,
        [data-testid="stElementContainer"]:has(input[aria-label="fpl_tid_bridge"]),
        [data-testid="stTextInput"]:has(input[aria-label="fpl_tid_bridge"]) {
            position: fixed !important;
            left: -9999px !important;
            width: 1px !important;
            height: 1px !important;
            overflow: hidden !important;
            opacity: 0 !important;
            pointer-events: none !important;
            margin: 0 !important;
            padding: 0 !important;
        }
    </style>
    """,
        unsafe_allow_html=True,
    )


def _safe_int(val, default: int = 0) -> int:
    try:
        v = float(val)
        return default if math.isnan(v) or math.isinf(v) else int(round(v))
    except Exception:
        return default


def _safe_str(val, default: str = "") -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return default
    s = str(val).strip()
    return default if s.lower() in ("none", "nan", "nat") else s


def _format_updated_ts(raw_ts: str | None) -> str:
    if not raw_ts:
        return ""
    res = format_ts_user(raw_ts, fmt="%a, %d %b %H:%M", include_tz=True)
    return res or str(raw_ts)


def load_team_meta() -> dict[str, dict]:
    return _shared_load_team_meta(extended_colors=False)


def load_fpl_metadata() -> dict:
    return load_shared_fpl_metadata()


@st.cache_data(ttl=180, max_entries=2)
def load_player_stats_bundle() -> dict:
    try:
        r = api_get(f"{API_BASE}/fpl_player_stats", timeout=15)
        if r.ok:
            return r.json()
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_player_stats_windows.json")
    if os.path.exists(local_p):
        with open(local_p, "r", encoding="utf-8") as f:
            return json.load(f)
    raise FileNotFoundError("Could not load fpl_player_stats_windows.json from API or local disk")


@st.cache_data(ttl=120, max_entries=4)
def load_my_team(entry_id: int) -> tuple[dict | None, str | None]:
    try:
        r = api_get(f"{API_BASE}/fpl_my_team/{entry_id}", timeout=12)
        if r.ok:
            data = r.json() or {}
            return {
                "entry_id": int(data.get("entry_id") or entry_id),
                "team_name": _safe_str(data.get("team_name")),
                "picks_gw": _safe_int(data.get("picks_gw")),
                "picks": data.get("picks") or [],
            }, None
        try:
            detail = r.json().get("detail") or f"HTTP {r.status_code}"
        except Exception:
            detail = f"HTTP {r.status_code}"
        return None, detail
    except Exception as e:
        return None, str(e)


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
    --text: #0f172a;
    --muted: #64748b;
    --border: rgba(15, 23, 42, 0.11);
    --primary: #0369a1;
    --primary-fg: #ffffff;
    --primary-soft: rgba(2, 132, 199, 0.12);
    --green: #047857;
    --green-soft: rgba(5, 150, 105, 0.13);
    --amber: #b45309;
    --amber-soft: rgba(217, 119, 6, 0.13);
    --red: #dc2626;
    --red-soft: rgba(220, 38, 38, 0.12);
    --shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    background: transparent;
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    -webkit-font-smoothing: antialiased;
  }
  .ps-root {
    max-width: 1560px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding-bottom: 12px;
  }
  .tabular { font-variant-numeric: tabular-nums; }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: var(--shadow);
  }

  /* Nav Bar */
  .nav-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 8px 14px;
    padding: 8px 14px;
    min-height: 42px;
  }
  .nav-left {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .pl-emblem {
    width: 24px;
    height: 24px;
    display: inline-block;
    background-color: var(--text);
    -webkit-mask-size: contain;
    mask-size: contain;
    -webkit-mask-repeat: no-repeat;
    mask-repeat: no-repeat;
    -webkit-mask-position: center;
    mask-position: center;
    flex-shrink: 0;
  }
  .nav-title {
    font-size: 16.5px;
    font-weight: 800;
    letter-spacing: -0.02em;
    line-height: 1.2;
    color: var(--text);
    white-space: nowrap;
  }
  .nav-count-pill {
    font-size: 11px;
    font-weight: 700;
    padding: 2px 8px;
    line-height: 1.3;
    border-radius: 999px;
    background: var(--card-2);
    border: 1px solid var(--border);
    color: var(--muted);
    white-space: nowrap;
  }
  .upd-meta {
    font-size: 11.5px;
    color: var(--muted);
    font-weight: 600;
    white-space: nowrap;
  }
  .upd-meta b { color: var(--text); font-weight: 700; }

  /* Tabs Bar */
  .tabs-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 8px;
    padding: 7px 12px;
  }
  .main-tabs {
    display: inline-flex;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 3px;
    gap: 3px;
    flex-wrap: nowrap;
  }
  .main-tabs button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    height: 28px;
    border: none;
    background: transparent;
    color: var(--muted);
    font-family: inherit;
    font-size: 12.6px;
    font-weight: 800;
    padding: 0 14px;
    border-radius: 7.5px;
    cursor: pointer;
    white-space: nowrap;
    transition: all 0.14s ease;
    line-height: 1.25;
  }
  .main-tabs button:hover { color: var(--text); }
  .main-tabs button.active {
    background: var(--primary);
    color: var(--primary-fg);
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.14);
  }

  /* Controls Toolbar */
  .toolbar {
    padding: 9px 12px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .ctrl-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 7px 12px;
  }
  .ctrl-grp {
    display: inline-flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
  .lbl {
    font-size: 10.5px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    white-space: nowrap;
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
    flex-wrap: nowrap;
  }
  .seg button {
    border: none;
    background: transparent;
    color: var(--muted);
    font-family: inherit;
    font-size: 11.8px;
    font-weight: 700;
    padding: 0 10px;
    border-radius: 7px;
    cursor: pointer;
    white-space: nowrap;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    transition: all 0.14s ease;
    line-height: 1;
  }
  .seg button:hover { color: var(--text); }
  .seg button.active {
    background: var(--primary);
    color: var(--primary-fg);
  }
  .pill-btn {
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--muted);
    font-family: inherit;
    font-size: 11.8px;
    font-weight: 700;
    height: 29px;
    padding: 0 11px;
    border-radius: 8px;
    cursor: pointer;
    white-space: nowrap;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 5px;
    transition: all 0.14s ease;
    line-height: 1;
  }
  .pill-btn:hover { color: var(--text); border-color: var(--primary); }
  .pill-btn.active {
    background: var(--primary);
    color: var(--primary-fg);
    border-color: var(--primary);
  }
  .pill-btn.myteam-on {
    background: var(--amber-soft);
    color: var(--amber);
    border-color: rgba(217, 119, 6, 0.45);
  }
  .inp, .sel {
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--text);
    font-family: inherit;
    font-size: 12px;
    font-weight: 600;
    padding: 4.5px 8px;
    border-radius: 8px;
    outline: none;
  }
  .inp:focus, .sel:focus { border-color: var(--primary); }
  .inp-search { width: 165px; }

  .tid-inline {
    display: inline-flex;
    align-items: center;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 2px;
    gap: 2px;
    height: 28px;
  }
  .tid-inline:focus-within { border-color: var(--primary); }
  .tid-inline input {
    border: none;
    background: transparent;
    color: var(--text);
    font-family: inherit;
    font-size: 11.5px;
    font-weight: 700;
    width: 68px;
    padding: 0 6px;
    outline: none;
    font-variant-numeric: tabular-nums;
  }
  .tid-inline input::placeholder { color: var(--muted); opacity: 0.8; font-weight: 600; }
  .tid-btn {
    border: 1px solid var(--border);
    background: var(--card);
    color: var(--text);
    font-family: inherit;
    font-size: 11px;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 6px;
    cursor: pointer;
    height: 22px;
    line-height: 1;
    white-space: nowrap;
  }
  .tid-btn:hover { border-color: var(--primary); color: var(--primary); }

  /* Dual range slider (GW & Price) */
  .gw-ctrl {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 3px 9px;
    height: 29px;
  }
  .gw-lbl {
    font-size: 11.2px;
    font-weight: 800;
    color: var(--primary);
    white-space: nowrap;
    min-width: 74px;
    text-align: center;
  }
  .dual-wrap {
    position: relative;
    height: 16px;
    width: 150px;
    display: flex;
    align-items: center;
  }
  .dual-rail {
    position: relative;
    width: 100%;
    height: 4px;
    background: #d1d5db;
    border-radius: 999px;
  }
  .dual-fill {
    position: absolute;
    top: 0;
    bottom: 0;
    background: var(--primary);
    border-radius: 999px;
  }
  .dual-input {
    position: absolute;
    left: 0;
    top: 0;
    width: 100%;
    height: 16px;
    margin: 0;
    -webkit-appearance: none;
    appearance: none;
    background: transparent;
    pointer-events: none;
  }
  .dual-input:focus { outline: none; }
  .dual-input::-webkit-slider-runnable-track { height: 4px; background: transparent; border: none; }
  .dual-input::-webkit-slider-thumb {
    -webkit-appearance: none;
    appearance: none;
    pointer-events: auto;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--primary);
    border: 2px solid #ffffff;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.32);
    margin-top: -5px;
    cursor: pointer;
  }
  .dual-input::-moz-range-track { height: 4px; background: transparent; border: none; }
  .dual-input::-moz-range-thumb {
    pointer-events: auto;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--primary);
    border: 2px solid #ffffff;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.32);
    cursor: pointer;
  }

  /* More Filters panel */
  .more-box {
    border-top: 1px dashed var(--border);
    padding-top: 8px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .sliders-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(195px, 1fr));
    gap: 8px 14px;
    align-items: stretch;
  }
  .flt-box {
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 3px;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 6px 9px;
  }
  .flt-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 10.8px;
    font-weight: 700;
    color: var(--muted);
  }
  .flt-top b { color: var(--primary); font-weight: 800; }
  .flt-range {
    width: 100%;
    accent-color: var(--primary);
    cursor: pointer;
    height: 16px;
    margin: 0;
  }

  /* Table Card */
  .tbl-card { overflow: hidden; }
  .section-hdr {
    padding: 8px 12px;
    font-size: 11.4px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    border-bottom: 1px solid var(--border);
    background: var(--card-2);
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 6px;
  }
  .tbl-wrap {
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
  }
  table.ps-tbl {
    width: 100%;
    border-collapse: collapse;
    font-size: 12.2px;
  }
  table.ps-tbl thead th {
    padding: 7px 6px;
    text-align: right;
    font-size: 10.5px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    color: var(--muted);
    background: var(--card-2);
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
    user-select: none;
  }
  table.ps-tbl thead th.l { text-align: left; padding-left: 12px; }
  table.ps-tbl thead th.c { text-align: center; }
  table.ps-tbl thead th.sortable { cursor: pointer; }
  table.ps-tbl thead th.sortable:hover { color: var(--primary); }
  table.ps-tbl thead th.sorted { color: var(--primary); }
  table.ps-tbl tbody tr.p-row {
    border-bottom: 1px solid var(--border);
    cursor: pointer;
    transition: background 0.1s ease;
  }
  table.ps-tbl tbody tr.p-row:hover { background: var(--card-2); }
  table.ps-tbl tbody tr.p-row.is-myteam { background: rgba(2, 132, 199, 0.05); }
  table.ps-tbl tbody tr.p-row.is-open { background: var(--primary-soft); }
  table.ps-tbl tbody td {
    padding: 6px 6px;
    text-align: right;
    white-space: nowrap;
    vertical-align: middle;
  }
  table.ps-tbl tbody td.l { text-align: left; padding-left: 12px; }
  table.ps-tbl tbody td.c { text-align: center; }
  table.ps-tbl tbody td:last-child,
  table.ps-tbl thead th:last-child { padding-right: 12px; }

  .p-cell {
    display: flex;
    align-items: center;
    gap: 7px;
    min-width: 150px;
  }
  .crest-ico {
    position: relative;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }
  .crest-img { width: 100%; height: 100%; object-fit: contain; display: block; filter: drop-shadow(0 0 1px rgba(128, 128, 128, 0.45)); }
  .team-dot { width: 9px; height: 9px; border-radius: 999px; display: inline-block; }
  .p-txt { display: flex; flex-direction: column; min-width: 0; }
  .p-top {
    display: flex;
    align-items: center;
    gap: 4px;
    min-width: 0;
  }
  .p-name {
    font-weight: 700;
    font-size: 12.4px;
    color: var(--text);
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .p-sub {
    font-size: 10.3px;
    color: var(--muted);
    font-weight: 600;
  }
  .badge-sp {
    font-size: 9px;
    font-weight: 800;
    padding: 0.5px 4px;
    border-radius: 4px;
    line-height: 1.3;
    letter-spacing: 0.02em;
    flex-shrink: 0;
  }
  .sp-pk { background: var(--green-soft); color: var(--green); }
  .sp-ck { background: var(--primary-soft); color: var(--primary); }
  .sp-fk { background: var(--amber-soft); color: var(--amber); }
  .inj-dot {
    width: 6.5px;
    height: 6.5px;
    border-radius: 999px;
    display: inline-block;
    flex-shrink: 0;
  }
  .you-tag {
    font-size: 8.8px;
    font-weight: 800;
    padding: 0.5px 4px;
    border-radius: 4px;
    background: var(--primary);
    color: var(--primary-fg);
    flex-shrink: 0;
  }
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
  .h-pill {
    display: inline-block;
    padding: 1.5px 6px;
    border-radius: 6px;
    font-weight: 700;
  }

  /* Expandable detail drawer */
  tr.det-row td {
    padding: 0 !important;
    background: var(--card-2);
    border-bottom: 1px solid var(--border);
    text-align: left !important;
    white-space: normal !important;
  }
  .det-box {
    padding: 9px 14px;
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
    gap: 8px 16px;
    font-size: 11.4px;
  }
  .det-grp {
    display: flex;
    flex-direction: column;
    gap: 3px;
  }
  .det-hdr {
    font-size: 10px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--primary);
  }
  .det-line { color: var(--muted); font-weight: 600; }
  .det-line b { color: var(--text); font-weight: 700; }

  .tbl-more {
    padding: 8px 12px;
    text-align: center;
    background: var(--card-2);
    border-top: 1px solid var(--border);
  }
  .empty-box { padding: 28px 16px; text-align: center; color: var(--muted); font-size: 13px; }
  .c-primary { color: var(--primary); }
  .c-green { color: var(--green); }
  .c-amber { color: var(--amber); }
  .c-red { color: var(--red); }
  .c-muted { color: var(--muted); }
  .banner-warn {
    padding: 8px 12px;
    border-radius: 10px;
    background: var(--amber-soft);
    border: 1px solid rgba(217, 119, 6, 0.35);
    color: var(--text);
    font-size: 12px;
    font-weight: 600;
  }

  @media (max-width: 960px) {
    .toolbar { padding: 8px 10px; gap: 6px; }
    .tb-row, .filter-row { flex-wrap: wrap; gap: 6px; }
  }
  @media (max-width: 640px) {
    .hide-sm { display: none !important; }
    .nav-bar { padding: 7px 10px; gap: 6px 8px; min-height: 36px; }
    .nav-title { font-size: 14.2px; }
    .pl-emblem { width: 20px; height: 20px; }
    .nav-count-pill { font-size: 10px; padding: 1.5px 7px; }
    .upd-meta { font-size: 10.5px; }
    .tabs-bar { padding: 5px 8px; }
    .main-tabs { width: 100%; }
    .main-tabs button { flex: 1 1 0; height: 26px; padding: 0 4px; font-size: 11px; text-align: center; }
    .toolbar { padding: 7px 9px; gap: 5px; }
    .mob-row { display: flex; align-items: center; gap: 5px; width: 100%; flex-wrap: nowrap; }
    .mob-row .seg { height: 28px; align-items: stretch; flex-shrink: 0; }
    .mob-row .seg button { display: inline-flex; align-items: center; justify-content: center; padding: 0 6px; font-size: 10.6px; line-height: 1; }
    .mob-row .seg.mob-grow { flex: 1 1 auto; min-width: 0; }
    .mob-row .seg.mob-grow button { flex: 1 1 0; padding: 0 3px; }
    .mob-row .pill-btn { height: 28px; padding: 0 8px; font-size: 10.6px; justify-content: center; flex-shrink: 0; }
    .mob-row .sel { height: 28px; padding: 0 6px; font-size: 11px; flex: 0 0 auto; max-width: 106px; }
    .mob-row .inp-search { height: 28px; padding: 0 8px; font-size: 11.2px; flex: 1 1 auto; min-width: 0; width: auto; }
    .mob-row .tid-inline { height: 28px; flex: 1 1 auto; min-width: 0; }
    .mob-row .tid-inline input { flex: 1 1 0; min-width: 44px; width: 0; font-size: 11px; padding: 0 5px; }
    .mob-row .tid-btn { height: 22px; padding: 0 7px; font-size: 10.5px; display: inline-flex; align-items: center; justify-content: center; }
    .mob-row .gw-ctrl { flex: 1 1 auto; height: 28px; padding: 2px 7px; gap: 6px; min-width: 0; }
    .mob-row .dual-wrap { flex: 1 1 auto; width: auto; min-width: 60px; }
    .mob-row .gw-lbl { min-width: 64px; font-size: 10.6px; }
    table.ps-tbl th, table.ps-tbl td { padding: 5px 4px; font-size: 11px; }
    table.ps-tbl thead th.l, table.ps-tbl tbody td.l {
      position: sticky;
      left: 0;
      z-index: 2;
      background: var(--card);
      padding-left: 8px;
      border-right: 1px solid var(--border);
    }
    table.ps-tbl thead th.l { background: var(--card-2); z-index: 3; }
    table.ps-tbl tbody tr.p-row.is-open td.l { background: var(--card-2); }
    .p-cell { min-width: 122px; gap: 5px; }
    .p-name { font-size: 11.2px; }
    .p-sub { font-size: 9.5px; }
    .crest-ico { width: 16px !important; height: 16px !important; }
  }
</style>
</head>
<body>
  <div id="app" class="ps-root"></div>
  <script>
    const DATA = __BUNDLE_JSON__;
    const PLAYERS = DATA.players || [];
    const GW_ROWS = DATA.gw_rows || {};
    const WINDOWS = DATA.windows || {};
    const TEAMS = DATA.teams || {};
    const MAX_GW = Number(DATA.max_gw || 15);
    const MY_TEAM = DATA.my_team || null;
    const MY_TEAM_ERR = DATA.my_team_err || null;

    function buildMyTeamSet() {
      const s = new Set();
      if (!MY_TEAM || !Array.isArray(MY_TEAM.picks)) return s;
      const suffix = `${MY_TEAM.entry_id}_gw${MY_TEAM.picks_gw}`;
      let savedSwaps = {};
      try {
        const raw = window.localStorage.getItem(`tr_swaps_v1_${suffix}`);
        if (raw) savedSwaps = JSON.parse(raw) || {};
      } catch (_) {}
      MY_TEAM.picks.forEach(p => {
        const origId = Number(p.element || p.id);
        const effId = savedSwaps[String(origId)] ? Number(savedSwaps[String(origId)]) : origId;
        if (effId > 0) s.add(effId);
      });
      return s;
    }
    function getSwapCount() {
      if (!MY_TEAM) return 0;
      try {
        const suffix = `${MY_TEAM.entry_id}_gw${MY_TEAM.picks_gw}`;
        const raw = window.localStorage.getItem(`tr_swaps_v1_${suffix}`);
        return raw ? Object.keys(JSON.parse(raw) || {}).length : 0;
      } catch (_) { return 0; }
    }
    let MY_TEAM_SET = buildMyTeamSet();

    const COST_MIN = PLAYERS.length ? Math.floor(Math.min(...PLAYERS.map(p => p.cost)) * 10) / 10 : 3.8;
    const COST_MAX = PLAYERS.length ? Math.ceil(Math.max(...PLAYERS.map(p => p.cost)) * 10) / 10 : 15.8;

    const STORE_KEY = "fpl_player_stats_ui_v1";
    const ui = {
      isLight: true,
      themeSig: "",
      tab: "att",        // att | def | gk | fpl
      tf: "season",      // season | 2s | 2y | 3y
      scope: "pl",       // pl | all (for 2s/2y/3y)
      origin: "all",     // all | pl50 | other50
      gwMin: 1,
      gwMax: MAX_GW,
      mode: "p90",       // p90 | tot
      posGrp: "ALL",     // ALL | FW | MID | DEF
      club: "ALL",
      search: "",
      onlyMyTeam: false,
      showMore: false,
      minMins: 180,
      minOwn100k: 0,
      costMin: COST_MIN,
      costMax: COST_MAX,
      sortCol: "xgi",
      sortAsc: false,
      openId: null,
      limit: 60,
    };

    const TAB_DEFAULT_SORT = { att: "xgi", def: "dc", gk: "svs", fpl: "ovw_pts" };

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
        if (["att", "def", "gk", "fpl"].includes(s.tab)) ui.tab = s.tab;
        if (["season", "2s", "2y", "3y"].includes(s.tf)) ui.tf = s.tf;
        if (s.scope === "pl" || s.scope === "all") ui.scope = s.scope;
        if (["all", "pl50", "other50"].includes(s.origin)) ui.origin = s.origin;
        if (Number.isFinite(Number(s.gwMin))) ui.gwMin = Math.max(1, Math.min(MAX_GW, Number(s.gwMin)));
        if (Number.isFinite(Number(s.gwMax))) ui.gwMax = Math.max(ui.gwMin, Math.min(MAX_GW, Number(s.gwMax)));
        if (s.mode === "p90" || s.mode === "tot") ui.mode = s.mode;
        if (["ALL", "FW", "MID", "DEF"].includes(s.posGrp)) ui.posGrp = s.posGrp;
        if (typeof s.club === "string") ui.club = s.club;
        if (typeof s.search === "string") ui.search = s.search;
        if (typeof s.onlyMyTeam === "boolean") ui.onlyMyTeam = s.onlyMyTeam;
        if (typeof s.showMore === "boolean") ui.showMore = s.showMore;
        if (Number.isFinite(Number(s.minMins))) ui.minMins = Math.max(0, Number(s.minMins));
        if (Number.isFinite(Number(s.minOwn100k))) ui.minOwn100k = Math.max(0, Number(s.minOwn100k));
        if (Number.isFinite(Number(s.costMin))) ui.costMin = Number(s.costMin);
        if (Number.isFinite(Number(s.costMax))) ui.costMax = Number(s.costMax);
        if (typeof s.sortCol === "string") {
          const alias = { pts: "ovw_pts", ppg: "ovw_ppg", ptsPerM: "ovw_pts_m", starts: "ovw_starts", api_mins: "ovw_mins" };
          ui.sortCol = alias[s.sortCol] || s.sortCol;
        }
        if (typeof s.sortAsc === "boolean") ui.sortAsc = s.sortAsc;
        if (Number.isFinite(Number(s.limit)) && Number(s.limit) >= 60) ui.limit = Number(s.limit);
        if (s.openId === null || Number.isFinite(Number(s.openId))) ui.openId = s.openId === null ? null : Number(s.openId);
      } catch (_) {}
    })();

    function saveUi() {
      const store = getStore();
      if (!store) return;
      try {
        store.setItem(STORE_KEY, JSON.stringify({
          tab: ui.tab, tf: ui.tf, scope: ui.scope, origin: ui.origin,
          gwMin: ui.gwMin, gwMax: ui.gwMax, mode: ui.mode, posGrp: ui.posGrp,
          club: ui.club, search: ui.search, onlyMyTeam: ui.onlyMyTeam, showMore: ui.showMore,
          minMins: ui.minMins, minOwn100k: ui.minOwn100k, costMin: ui.costMin, costMax: ui.costMax,
          sortCol: ui.sortCol, sortAsc: ui.sortAsc, limit: ui.limit, openId: ui.openId,
        }));
      } catch (_) {}
    }

    function esc(s) {
      return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }
    const NEXT_GW = Number(DATA.next_gw || (Number(DATA.max_gw || 15) + 1));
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
    function parseRgba(str) {
      const m = String(str || "").match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([0-9.]+))?\)/i);
      if (!m) return null;
      return [parseInt(m[1], 10), parseInt(m[2], 10), parseInt(m[3], 10), m[4] !== undefined ? parseFloat(m[4]) : 1];
    }
    function syncParentTheme(forceRender) {
      try {
        const doc = window.parent && window.parent.document;
        let bgRgb = null, textRgb = null, bg = "", text = "";
        if (doc) {
          for (const el of [
            doc.querySelector('[data-testid="stMain"]'),
            doc.querySelector('[data-testid="stApp"]'),
            doc.querySelector('[data-testid="stAppViewContainer"]'),
            doc.querySelector(".stApp"),
            doc.body,
          ]) {
            if (!el) continue;
            const cs = window.parent.getComputedStyle(el);
            const parsed = parseRgba(cs.backgroundColor);
            if (!bgRgb && parsed && parsed[3] > 0.05) {
              bgRgb = parsed;
              bg = cs.backgroundColor;
            }
            const tParsed = parseRgba(cs.color);
            if (!textRgb && tParsed && tParsed[3] > 0.05) {
              textRgb = tParsed;
              text = cs.color;
            }
          }
        }
        let isLight;
        if (bgRgb) {
          const lum = (0.299 * bgRgb[0] + 0.587 * bgRgb[1] + 0.114 * bgRgb[2]) / 255;
          isLight = lum > 0.55;
        } else {
          isLight = !(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
        }
        const sig = `${isLight}|${bg || "mm"}|${text}`;
        if (sig === ui.themeSig) return;
        ui.themeSig = sig;
        ui.isLight = isLight;
        const root = document.documentElement;
        if (isLight) {
          root.style.setProperty("--bg", "#ffffff");
          root.style.setProperty("--card", "#ffffff");
          root.style.setProperty("--card-2", "#f8fafc");
          root.style.setProperty("--text", "#0f172a");
          root.style.setProperty("--muted", "#64748b");
          root.style.setProperty("--border", "rgba(15, 23, 42, 0.11)");
          root.style.setProperty("--primary", "#0369a1");
          root.style.setProperty("--primary-fg", "#ffffff");
          root.style.setProperty("--primary-soft", "rgba(2, 132, 199, 0.12)");
          root.style.setProperty("--green", "#047857");
          root.style.setProperty("--green-soft", "rgba(5, 150, 105, 0.13)");
          root.style.setProperty("--amber", "#b45309");
          root.style.setProperty("--amber-soft", "rgba(217, 119, 6, 0.13)");
          root.style.setProperty("--red", "#dc2626");
          root.style.setProperty("--red-soft", "rgba(220, 38, 38, 0.12)");
          root.style.setProperty("--shadow", "0 1px 3px rgba(15, 23, 42, 0.05)");
        } else {
          root.style.setProperty("--bg", "#0e1117");
          root.style.setProperty("--card", "#161b26");
          root.style.setProperty("--card-2", "#1e2536");
          root.style.setProperty("--text", "#f1f5f9");
          root.style.setProperty("--muted", "#94a3b8");
          root.style.setProperty("--border", "rgba(255, 255, 255, 0.11)");
          root.style.setProperty("--primary", "#38bdf8");
          root.style.setProperty("--primary-fg", "#082f49");
          root.style.setProperty("--primary-soft", "rgba(56, 189, 248, 0.14)");
          root.style.setProperty("--green", "#34d399");
          root.style.setProperty("--green-soft", "rgba(52, 211, 153, 0.15)");
          root.style.setProperty("--amber", "#fbbf24");
          root.style.setProperty("--amber-soft", "rgba(251, 191, 36, 0.14)");
          root.style.setProperty("--red", "#f87171");
          root.style.setProperty("--red-soft", "rgba(248, 113, 113, 0.14)");
          root.style.setProperty("--shadow", "0 1px 3px rgba(0, 0, 0, 0.25)");
        }
        if (forceRender) render();
      } catch (_) {}
    }

    function updateFrameHeight() {
      const app = document.getElementById("app");
      const h = Math.max(480, (app ? app.scrollHeight : document.body.scrollHeight) + 12);
      try {
        const frame = window.frameElement;
        if (frame) {
          frame.style.height = h + "px";
          frame.style.minHeight = h + "px";
        }
      } catch (_) {}
      try {
        window.parent.postMessage({ isStreamlitMessage: true, type: "streamlit:setFrameHeight", height: h }, "*");
      } catch (_) {}
    }

    function crestHTML(code, size = 18) {
      const t = TEAMS[code];
      if (!t || !t.logo) return `<span class="team-dot" style="background:var(--primary);"></span>`;
      const col = ui.isLight ? t.color_light : t.color_dark;
      return `<span class="crest-ico" style="width:${size}px;height:${size}px;"><img class="crest-img" src="${t.logo}" alt="${esc(code)}" onerror="this.style.display='none';this.nextElementSibling.style.display='inline-block';" /><span class="team-dot" style="display:none;background:${col};"></span></span>`;
    }

    function defaultMinMinsForWindow() {
      if (ui.tab === "fpl") return 0;
      if (ui.tf === "season") {
        const span = Math.max(1, ui.gwMax - ui.gwMin + 1);
        return Math.min(span * 45, Math.max(45, Math.round((span * 25) / 15) * 15));
      }
      if (ui.tf === "2s") return 450;
      if (ui.tf === "2y") return 600;
      return 900;
    }

    function maxMinsSliderCap() {
      if (ui.tf === "season") return Math.max(180, (ui.gwMax - ui.gwMin + 1) * 90);
      if (ui.tf === "2s") return 4500;
      if (ui.tf === "2y") return 6000;
      return 9000;
    }

    // Aggregate raw stats from gw_rows (season) or precomputed windows (2s/2y/3y)
    function aggregatePlayerStats(p) {
      let mp = 0, mins = 0, st = 0, r = 0;
      let g = 0, npg = 0, a = 0, npxg = 0, xgot = 0, xa = 0;
      let sh = 0, sot = 0, kp = 0, bcc = 0;
      let clr = 0, blk = 0, int_ = 0, tck = 0, rec = 0, dc = 0, dc_hit = 0;
      let cs = 0, gc = 0, xgc = 0, svs = 0, svsb = 0, xgp = 0, ps = 0;
      let yc = 0, rc = 0, aw = 0, at = 0, dw = 0, dl = 0, xg_mins = 0, pl_pct = 100;
      let est_bps = 0, bbps = 0, xcs_sum = 0, xg_mp = 0;

      let gwPts = 0, svPtsSum = 0;

      if (ui.tf === "season" || ui.tab === "fpl") {
        const list = GW_ROWS[String(p.id)] || [];
        let rSum = 0, rMins = 0, rCnt = 0;
        for (let i = 0; i < list.length; i++) {
          const row = list[i];
          const gw = row[0];
          if (gw < ui.gwMin || gw > ui.gwMax) continue;
          mp++;
          const m = row[1];
          mins += m;
          st += row[2];
          if (row[3] > 0) { rSum += row[3] * (m > 0 ? m : 1); rMins += (m > 0 ? m : 1); rCnt++; }
          g += row[4]; npg += row[5]; a += row[6];
          npxg += row[7]; xgot += row[8]; xa += row[9];
          sh += row[10]; sot += row[11]; kp += row[12]; bcc += row[13];
          clr += row[14]; blk += row[15]; int_ += row[16]; tck += row[17]; rec += row[18];
          dc += row[19]; dc_hit += row[20]; cs += row[21]; gc += row[22]; xgc += row[23];
          svs += row[24]; svsb += row[25]; xgp += row[26]; ps += row[27];
          yc += row[28]; rc += row[29]; aw += row[30]; at += row[31]; dw += row[32]; dl += row[33];
          if (row[34] === 1) { xg_mins += m; xcs_sum += (row[37] || 0); xg_mp++; }
          est_bps += (row[35] || 0);
          bbps += (row[36] || 0);
          if (m > 0) {
            const gPt = (p.pos === "GK" || p.pos === "DEF") ? 6 : (p.pos === "MID" ? 5 : 4);
            const csPt = (p.pos === "GK" || p.pos === "DEF") ? (row[21] * 4) : (p.pos === "MID" ? row[21] : 0);
            const gcPen = (p.pos === "GK" || p.pos === "DEF") ? -Math.floor(row[22] / 2) : 0;
            const svPt = p.pos === "GK" ? Math.floor(row[24] / 3) : 0;
            if (p.pos === "GK") svPtsSum += svPt;
            const psPt = p.pos === "GK" ? (row[27] * 5) : 0;
            const dcPt = row[20] * 2;
            gwPts += (m >= 60 ? 2 : 1) + row[4] * gPt + row[6] * 3 + csPt + gcPen + svPt + psPt + dcPt - row[28] - row[29] * 3;
          }
        }
        r = rMins > 0 ? (rSum / rMins) : (rCnt > 0 ? rSum / rCnt : 0);
      } else {
        const winObj = WINDOWS[ui.tf] || {};
        const scMap = winObj[ui.scope] || winObj["all"] || {};
        const v = scMap[String(p.id)];
        if (v) {
          mp = v[0]; mins = v[1]; st = v[2]; r = v[3];
          g = v[4]; npg = v[5]; a = v[6];
          npxg = v[7]; xgot = v[8]; xa = v[9];
          sh = v[10]; sot = v[11]; kp = v[12]; bcc = v[13];
          clr = v[14]; blk = v[15]; int_ = v[16]; tck = v[17]; rec = v[18];
          dc = v[19]; dc_hit = v[20]; cs = v[21]; gc = v[22]; xgc = v[23];
          svs = v[24]; svsb = v[25]; xgp = v[26]; ps = v[27];
          yc = v[28]; rc = v[29]; aw = v[30]; at = v[31]; dw = v[32]; dl = v[33];
          xg_mins = v[34]; pl_pct = v[35];
          est_bps = v[36] || 0; bbps = v[37] || 0;
          xcs_sum = v[38] || 0; xg_mp = v[39] || 0;
        }
      }

      const dMins = mins > 0 ? mins : 1;
      const dXgMins = xg_mins > 0 ? xg_mins : dMins;
      const per90 = (v, m = dMins) => (mins > 0 && m > 0) ? (v / m) * 90.0 : 0.0;
      const val = (v, m = dMins) => ui.mode === "p90" ? per90(v, m) : v;

      const npxg90 = per90(npxg, dXgMins);
      const xgot90 = per90(xgot, dXgMins);
      const xa90 = per90(xa, dXgMins);
      const xgi90 = (xgot90 * 0.10 + npxg90 * 0.50 + xa90 * 0.40) * 2.0;
      const xgiTot = (xgot * 0.10 + npxg * 0.50 + xa * 0.40) * 2.0;

      const cbi = clr + blk + int_;
      const ga = g + a;
      const isFullSeasonPl = (ui.tf === "season" || ui.tab === "fpl") && ui.gwMin === 1 && ui.gwMax === MAX_GW;
      const eff_bps_90 = isFullSeasonPl ? (p.api_mins > 0 ? (p.bps / p.api_mins) * 90.0 : 0.0) : per90(est_bps);
      const m_bps = ui.mode === "p90" ? eff_bps_90 : (isFullSeasonPl ? p.bps : est_bps);
      const bbps90 = per90(bbps);
      const m_bbps = val(bbps);
      const isFullGw = ui.gwMin === 1 && ui.gwMax === MAX_GW;
      const ovw_pts = isFullGw ? p.pts : gwPts;
      const ovw_ppg = isFullGw ? p.ppg : (mp > 0 ? (gwPts / mp) : 0.0);
      const ovw_pts_m = p.cost > 0 ? (ovw_pts / p.cost) : 0.0;
      const ovw_starts = isFullGw ? p.starts : st;
      const ovw_mins = isFullGw ? p.api_mins : mins;

      return {
        ...p,
        mp, mins, st, r, pl_pct,
        g, npg, a, ga, npxg, xgot, xa,
        cbi, clr, blk, int_, tck, rec, dc, dc_hit,
        cs, gc, xgc, svs, svsb, xgp, ps, yc, rc, aw, at, dw, dl,
        isYou: MY_TEAM_SET.has(p.id),
        // Display metrics (respecting Per 90 vs Totals)
        xgi: ui.mode === "p90" ? xgi90 : xgiTot,
        xgi90,
        m_npxg: val(npxg, dXgMins),
        m_xgot: val(xgot, dXgMins),
        m_xa: val(xa, dXgMins),
        m_g: val(g),
        m_a: val(a),
        m_fin: ui.mode === "p90" ? (per90(npg) - npxg90) : (npg - npxg),
        m_xgsh: sh > 0 ? (npxg / sh) : null,
        m_sh: val(sh, dXgMins),
        m_sot_pct: sh > 0 ? (sot / sh) * 100.0 : null,
        m_kp: val(kp),
        m_bcc: val(bcc),
        m_ga_min: ga > 0 && mins > 0 ? (mins / ga) : null,
        m_dc: val(dc),
        dc90: per90(dc),
        m_dc_hit_pct: mp > 0 ? (dc_hit / mp) * 100.0 : null,
        m_dc_pts: val(dc_hit * 2.0),
        m_cs: cs,
        m_cs_pct: mp > 0 ? (cs / mp) * 100.0 : null,
        m_xcs_pct: xg_mp > 0 ? (xcs_sum / xg_mp) * 100.0 : null,
        m_gc: val(gc),
        m_xgc: val(xgc, dXgMins),
        m_cbi: val(cbi),
        m_tck: val(tck),
        m_rec: val(rec),
        m_aer_pct: at > 0 ? (aw / at) * 100.0 : null,
        m_duel_pct: (dw + dl) > 0 ? (dw / (dw + dl)) * 100.0 : null,
        m_yc: val(yc),
        m_svs: val(svs),
        m_sv_pct: (svs + gc) > 0 ? (svs / (svs + gc)) * 100.0 : null,
        m_svsb: val(svsb),
        m_xgp: val(xgp, dXgMins),
        m_sv_pts: (ui.tf === "season" || ui.tab === "fpl")
          ? (ui.mode === "p90" ? per90(svPtsSum) : svPtsSum)
          : (ui.mode === "p90" ? per90(svs / 3.0) : Math.floor(svs / 3.0)),
        m_ps: ps,
        bps90: eff_bps_90,
        m_bps,
        bbps90,
        m_bbps,
        ovw_pts,
        ovw_ppg,
        ovw_pts_m,
        ovw_starts,
        ovw_mins,
      };
    }

    function buildRows() {
      const q = ui.search.trim().toLowerCase();
      const out = [];
      for (let i = 0; i < PLAYERS.length; i++) {
        const p = PLAYERS[i];
        // Tab position filter
        if (ui.tab === "gk") {
          if (p.pos !== "GK") continue;
        } else if (ui.tab === "def") {
          if (p.pos !== "DEF" && p.pos !== "MID") continue;
          if (ui.posGrp === "DEF" && p.pos !== "DEF") continue;
          if (ui.posGrp === "MID" && p.pos !== "MID") continue;
        } else if (ui.tab === "att") {
          if (p.pos === "GK") continue;
          if (["FW", "MID", "DEF"].includes(ui.posGrp) && p.pos !== ui.posGrp) continue;
        } else {
          // fpl overview
          if (ui.posGrp !== "ALL" && p.pos !== ui.posGrp) continue;
        }

        if (ui.club !== "ALL" && p.team !== ui.club) continue;
        if (ui.onlyMyTeam && !MY_TEAM_SET.has(p.id)) continue;
        if (p.cost < ui.costMin - 0.01 || p.cost > ui.costMax + 0.01) continue;
        if (p.t100k < ui.minOwn100k) continue;

        if (q && !(p.name.toLowerCase().includes(q) || p.full.toLowerCase().includes(q) || p.team.toLowerCase().includes(q))) {
          continue;
        }

        const row = aggregatePlayerStats(p);
        if (ui.tab === "fpl") {
          const isFullGw = ui.gwMin === 1 && ui.gwMax === MAX_GW;
          if (!isFullGw && row.ovw_mins <= 0 && !q && !ui.onlyMyTeam) continue;
          if (row.ovw_mins < ui.minMins && !q && !ui.onlyMyTeam) continue;
        } else {
          if (row.mins <= 0) continue;
          if (ui.tf !== "season" && ui.scope === "all") {
            if (ui.origin === "pl50" && row.pl_pct < 50) continue;
            if (ui.origin === "other50" && row.pl_pct >= 50) continue;
          }
          if (row.mins < ui.minMins && !q && !ui.onlyMyTeam) continue;
        }
        out.push(row);
      }

      // Sort
      const col = ui.sortCol;
      const asc = ui.sortAsc;
      out.sort((a, b) => {
        if (col === "name") return asc ? a.name.localeCompare(b.name) : b.name.localeCompare(a.name);
        const av = a[col];
        const bv = b[col];
        const na = (av === null || av === undefined || av === "") ? NaN : Number(av);
        const nb = (bv === null || bv === undefined || bv === "") ? NaN : Number(bv);
        const fa = Number.isFinite(na), fb = Number.isFinite(nb);
        if (!fa && !fb) return b.mins - a.mins;
        if (!fa) return 1;
        if (!fb) return -1;
        const diff = na - nb;
        if (Math.abs(diff) > 1e-9) return asc ? diff : -diff;
        return (b.mins - a.mins) || (b.pts - a.pts);
      });
      return out;
    }

    function computeBounds(rows, cols) {
      const b = {};
      cols.forEach(c => {
        const vals = rows.map(r => r[c.key]).filter(v => typeof v === "number" && Number.isFinite(v)).sort((x, y) => x - y);
        if (vals.length < 4) return;
        const q20 = vals[Math.floor(vals.length * 0.25)];
        const q95 = vals[Math.min(vals.length - 1, Math.floor(vals.length * 0.96))];
        b[c.key] = { q20, q95 };
      });
      return b;
    }

    function pillStyle(val, bound, inv = false) {
      if (!bound || val === null || !Number.isFinite(val)) return "";
      const { q20, q95 } = bound;
      if (q95 <= q20) return "";
      let t = (val - q20) / (q95 - q20);
      t = Math.max(0, Math.min(1, t));
      if (inv) t = 1 - t;
      if (t < 0.22) return "";
      const alpha = ui.isLight ? (0.06 + t * 0.20) : (0.08 + t * 0.24);
      const col = inv && t > 0.7 ? "color:var(--green);" : "";
      return `background:rgba(16, 185, 129, ${alpha.toFixed(3)});${col}`;
    }

    const f2 = v => v === null || !Number.isFinite(v) ? "—" : v.toFixed(2);
    const f1 = v => v === null || !Number.isFinite(v) ? "—" : v.toFixed(1);
    const f0 = v => v === null || !Number.isFinite(v) ? "—" : String(Math.round(v));
    const fPct = v => v === null || !Number.isFinite(v) ? "—" : v.toFixed(0) + "%";
    const fPct1 = v => v === null || !Number.isFinite(v) ? "—" : v.toFixed(1) + "%";
    const fSgn = v => {
      if (v === null || !Number.isFinite(v)) return "—";
      const s = v >= 0 ? "+" : "";
      const c = v > 0.04 ? "c-green" : (v < -0.04 ? "c-red" : "c-muted");
      return `<span class="${c}">${s}${v.toFixed(2)}</span>`;
    };

    function getColumns() {
      const p90 = ui.mode === "p90";
      const sfx = p90 ? "/90" : "";
      const uTxt = p90 ? " (per 90 mins)" : " (total)";
      if (ui.tab === "att") {
        return [
          { key: "mins", lbl: "Mins", fmt: f0, cls: "c-muted", title: "Minutes played in selected sample" },
          { key: "r", lbl: "Rating", fmt: f2, heat: 1, title: "Average FotMob match rating" },
          { key: "xgi", lbl: "xGI" + sfx, fmt: f2, heat: 1, bold: 1, title: "Non-penalty expected goal involvements (npxG + xA)" + uTxt },
          { key: "m_npxg", lbl: "npxG" + sfx, fmt: f2, heat: 1, title: "Non-penalty expected goals" + uTxt },
          { key: "m_xgot", lbl: "xGoT" + sfx, fmt: f2, title: "Expected goals on target" + uTxt },
          { key: "m_xa", lbl: "xA" + sfx, fmt: f2, heat: 1, title: "Expected assists" + uTxt },
          { key: "m_g", lbl: "G" + sfx, fmt: p90 ? f2 : f0, title: "Goals scored" + uTxt },
          { key: "m_a", lbl: "A" + sfx, fmt: p90 ? f2 : f0, title: "Assists" + uTxt },
          { key: "m_fin", lbl: "npG−xG", fmt: fSgn, title: "Non-penalty Goals minus npxG" },
          { key: "m_ga_min", lbl: "Mins/GI", fmt: f0, inv: 1, title: "Minutes per Goal or Assist (lower is better)" },
          { key: "m_sh", lbl: "Sh" + sfx, fmt: p90 ? f1 : f0, title: "Shots attempted" + uTxt },
          { key: "m_sot_pct", lbl: "SoT%", fmt: fPct, title: "Shots on target %" },
          { key: "m_xgsh", lbl: "xG/Sh", fmt: f2, title: "Average shot quality (npxG / Shot)" },
          { key: "m_kp", lbl: "KP" + sfx, fmt: p90 ? f1 : f0, title: "Key passes" + uTxt },
          { key: "m_bcc", lbl: "BCC" + sfx, fmt: p90 ? f2 : f0, title: "Big chances created" + uTxt },
          { key: "m_bps", lbl: "BPS" + sfx, fmt: p90 ? f1 : f0, hideSm: 1, title: "Estimated FPL Bonus Point System score" + uTxt },
          { key: "m_bbps", lbl: "BPSB" + sfx, fmt: p90 ? f1 : f0, hideSm: 1, title: "Baseline BPS excluding Goals, Assists, CS, GC & Pen Saves" + uTxt },
        ];
      }
      if (ui.tab === "def") {
        return [
          { key: "mins", lbl: "Mins", fmt: f0, cls: "c-muted", title: "Minutes played in selected sample" },
          { key: "r", lbl: "Rating", fmt: f2, heat: 1, title: "Average FotMob match rating" },
          { key: "m_dc", lbl: "DC" + sfx, fmt: p90 ? f1 : f0, heat: 1, bold: 1, title: "Defensive Contributions (CBIT for DEF; CBIT+Rec for MID)" + uTxt },
          { key: "m_dc_hit_pct", lbl: "DC Hit%", fmt: fPct, heat: 1, title: "% of appearances reaching DefCon bonus threshold" },
          { key: "m_dc_pts", lbl: "DC Pts" + sfx, fmt: p90 ? f2 : f0, heat: 1, title: "FPL DefCon bonus points (2 pts per hit)" + uTxt },
          { key: "m_cs", lbl: "CS", fmt: f0, title: "Clean sheets (≥60 mins & 0 goals conceded)" },
          { key: "m_cs_pct", lbl: "CS%", fmt: fPct, title: "Clean sheet rate (% of appearances ≥60m)" },
          { key: "m_xcs_pct", lbl: "xCS%", fmt: fPct, heat: 1, title: "Average team Clean Sheet probability exp(-xGA)" },
          { key: "m_xgc", lbl: "Tm xGC" + sfx, fmt: f2, inv: 1, title: "Minute-weighted team xG conceded" + uTxt },
          { key: "m_cbi", lbl: "CBI" + sfx, fmt: p90 ? f1 : f0, title: "Clearances + Blocks + Interceptions" + uTxt },
          { key: "m_tck", lbl: "Tck" + sfx, fmt: p90 ? f1 : f0, title: "Tackles" + uTxt },
          { key: "m_rec", lbl: "Rec" + sfx, fmt: p90 ? f1 : f0, title: "Ball recoveries" + uTxt },
          { key: "xgi", lbl: "xGI" + sfx, fmt: f2, heat: 1, title: "Non-penalty expected goal involvements" + uTxt },
          { key: "m_bbps", lbl: "BPSB" + sfx, fmt: p90 ? f1 : f0, heat: 1, title: "Baseline BPS excluding Goals, Assists, CS, GC & Pen Saves" + uTxt },
          { key: "m_aer_pct", lbl: "Aer%", fmt: fPct, hideSm: 1, title: "Aerial duels won %" },
          { key: "m_duel_pct", lbl: "Duel%", fmt: fPct, hideSm: 1, title: "Total duels won %" },
          { key: "m_yc", lbl: "YC" + sfx, fmt: p90 ? f2 : f0, hideSm: 1, title: "Yellow cards" + uTxt },
        ];
      }
      if (ui.tab === "gk") {
        return [
          { key: "mins", lbl: "Mins", fmt: f0, cls: "c-muted", title: "Minutes played in selected sample" },
          { key: "r", lbl: "Rating", fmt: f2, heat: 1, title: "Average FotMob match rating" },
          { key: "m_svs", lbl: "Saves" + sfx, fmt: p90 ? f2 : f0, heat: 1, bold: 1, title: "Total saves made" + uTxt },
          { key: "m_sv_pct", lbl: "Save%", fmt: fPct1, heat: 1, title: "Save percentage" },
          { key: "m_svsb", lbl: "Box Sv" + sfx, fmt: p90 ? f2 : f0, title: "Saves from shots inside the box" + uTxt },
          { key: "m_sv_pts", lbl: "Sv Pts" + sfx, fmt: p90 ? f2 : f0, title: "FPL Save Points (1 pt per 3 saves)" + uTxt },
          { key: "m_xgp", lbl: "xGP" + sfx, fmt: fSgn, title: "Goals Prevented (xGOT faced minus Goals conceded)" + uTxt },
          { key: "m_cs", lbl: "CS", fmt: f0, heat: 1, title: "Clean sheets (≥60 mins & 0 goals conceded)" },
          { key: "m_cs_pct", lbl: "CS%", fmt: fPct, title: "Clean sheet rate (% of appearances ≥60m)" },
          { key: "m_xcs_pct", lbl: "xCS%", fmt: fPct, heat: 1, title: "Average team Clean Sheet probability exp(-xGA)" },
          { key: "m_gc", lbl: "GC" + sfx, fmt: p90 ? f2 : f0, title: "Goals conceded" + uTxt },
          { key: "m_xgc", lbl: "xGC" + sfx, fmt: f2, inv: 1, title: "Expected goals conceded" + uTxt },
          { key: "m_ps", lbl: "Pen Sv", fmt: f0, title: "Penalties saved" },
          { key: "m_bps", lbl: "BPS" + sfx, fmt: p90 ? f1 : f0, heat: 1, title: "Estimated FPL Bonus Point System score" + uTxt },
          { key: "m_bbps", lbl: "BPSB" + sfx, fmt: p90 ? f1 : f0, heat: 1, title: "Baseline BPS excluding CS, Goals Conceded & Pen Saves" + uTxt },
        ];
      }
      // FPL Overview (Official FPL API + GW-sliced calculation)
      const isFullGw = ui.gwMin === 1 && ui.gwMax === MAX_GW;
      return [
        { key: "cost", lbl: "Price", fmt: v => "£" + v.toFixed(1) + "m", title: "Current FPL price (£m)" },
        { key: "ovw_starts", lbl: "Starts", fmt: f0, title: "Matches started in selected GW range" },
        { key: "ovw_mins", lbl: "Mins", fmt: f0, cls: "c-muted", title: "Minutes played in selected GW range" },
        { key: "ovw_pts", lbl: isFullGw ? "Pts" : "Pts*", fmt: f0, heat: 1, bold: 1, title: isFullGw ? "Official FPL Total Points" : "Calculated FPL pts for selected GW range (excl. bonus)" },
        { key: "ovw_ppg", lbl: "PPG", fmt: f2, heat: 1, title: "Points per game in selected GW range" },
        { key: "form", lbl: "Form", fmt: f1, heat: 1, title: "Official FPL recent form" },
        { key: "ovw_pts_m", lbl: "Pts/£m", fmt: f1, heat: 1, title: "FPL points per £1m price" },
        { key: "xgi90", lbl: "xGI/90", fmt: f2, heat: 1, title: "Non-penalty expected goal involvements per 90 mins" },
        { key: "dc90", lbl: "DC/90", fmt: f1, title: "Defensive contributions per 90 mins" },
        { key: "m_xcs_pct", lbl: "xCS%", fmt: fPct, heat: 1, title: "Average team Clean Sheet probability exp(-xGA)" },
        { key: "bps90", lbl: "BPS/90", fmt: f1, heat: 1, title: "Estimated BPS per 90 mins" },
        { key: "bbps90", lbl: "BPSB/90", fmt: f1, heat: 1, title: "Baseline BPS/90 excluding G, A, CS, GC & Pen Saves" },
        { key: "bonus", lbl: "Bonus", fmt: f0, title: "Official FPL bonus points this season" },
        { key: "ict", lbl: "ICT", fmt: f1, title: "Official FPL ICT index" },
        { key: "t100k", lbl: "100K%", fmt: fPct1, title: "Ownership (%) among Top 100k managers" },
      ];
    }

    function renderDetailDrawer(d, colCount) {
      const spList = [];
      if (d.pk === 1) spList.push("Penalties (#1)");
      else if (d.pk === 2) spList.push("Penalties (#2+)");
      if (d.ck === 1) spList.push("Corners (#1)");
      if (d.fk === 1) spList.push("Free Kicks (#1)");
      const spTxt = spList.length ? spList.join(" · ") : "None";
      const bioTxt = [d.age ? `Age ${d.age}` : "", d.foot ? `${d.foot}` : "", d.m_price ? `MV ${d.m_price}` : "", d.contract ? `Until ${d.contract}` : ""].filter(Boolean).join(" · ") || "—";
      return `
        <tr class="det-row"><td colspan="${colCount}">
          <div class="det-box tabular">
            <div class="det-grp">
              <div class="det-hdr">Attacking (${d.mp} apps · ${fmtNum(d.mins)}m · ${d.st} starts)</div>
              <div class="det-line">Goals: <b>${d.g}</b> (${d.npg} npG) · Assists: <b>${d.a}</b> · npxG: <b>${d.npxg.toFixed(2)}</b> · xGoT: <b>${d.xgot.toFixed(2)}</b> · xA: <b>${d.xa.toFixed(2)}</b></div>
              <div class="det-line">Shots: <b>${d.sh}</b> (${d.sot} SoT) · Key Passes: <b>${d.kp}</b> · Big Chances Created: <b>${d.bcc}</b></div>
            </div>
            <div class="det-grp">
              <div class="det-hdr">Defensive &amp; Duels</div>
              <div class="det-line">CBI: <b>${d.cbi}</b> (${d.clr} Clr / ${d.blk} Blk / ${d.int_} Int) · Tackles: <b>${d.tck}</b> · Recoveries: <b>${d.rec}</b></div>
              <div class="det-line">DC Total: <b>${d.dc}</b> (${d.dc_hit} hits) · CS: <b>${d.cs}</b> · Aerial: <b>${d.aw}/${d.at}</b> · Duels Won: <b>${d.dw}/${d.dw + d.dl}</b> · Cards: <b>${d.yc}Y/${d.rc}R</b></div>
            </div>
            <div class="det-grp">
              <div class="det-hdr">FPL API &amp; Profile</div>
              <div class="det-line">Pts: <b>${d.pts}</b> · Est. BPS/90: <b>${d.bps90.toFixed(1)}</b> · BPSB/90: <b>${d.bbps90.toFixed(1)}</b> · xCS%: <b>${d.m_xcs_pct !== null ? d.m_xcs_pct.toFixed(1) + "%" : "—"}</b> · Top 100K: <b>${d.t100k.toFixed(1)}%</b></div>
              <div class="det-line">Set Pieces: <b>${esc(spTxt)}</b> · ${esc(bioTxt)}</div>
              ${d.news ? `<div class="det-line" style="color:var(--amber);">News: ${esc(d.news)}</div>` : ""}
            </div>
          </div>
        </td></tr>
      `;
    }

    function render() {
      saveUi();
      const app = document.getElementById("app");
      if (!app) return;

      const winW = window.innerWidth || 1200;
      const isMob = winW <= 640;
      const rows = buildRows();
      const cols = getColumns();
      const bounds = computeBounds(rows, cols);
      const shown = rows.slice(0, ui.limit);
      const clubs = Object.keys(TEAMS).sort();
      const swappedCount = getSwapCount();
      const minCap = maxMinsSliderCap();
      const dispMinMins = Math.min(minCap, ui.minMins);

      const gwSpan = Math.max(1, MAX_GW - 1);
      const gwL = Math.max(0, Math.min(100, ((ui.gwMin - 1) / gwSpan) * 100));
      const gwR = Math.max(gwL, Math.min(100, ((ui.gwMax - 1) / gwSpan) * 100));
      const gwMinOnTop = ui.gwMin >= MAX_GW;

      const cSpan = Math.max(0.5, COST_MAX - COST_MIN);
      const pL = Math.max(0, Math.min(100, ((ui.costMin - COST_MIN) / cSpan) * 100));
      const pR = Math.max(pL, Math.min(100, ((ui.costMax - COST_MIN) / cSpan) * 100));
      const cMinOnTop = ui.costMin >= COST_MAX - 0.5;

      const tfLabels = { season: `GW${ui.gwMin}–GW${ui.gwMax}`, "2s": "2 Seasons", "2y": "2 Years", "3y": "3 Years" };
      const gwTxt = ui.gwMin === ui.gwMax ? `GW${ui.gwMin}` : `GW${ui.gwMin}–GW${ui.gwMax}`;
      const isL4 = ui.gwMax === MAX_GW && ui.gwMin === Math.max(1, MAX_GW - 3);
      const isL6 = ui.gwMax === MAX_GW && ui.gwMin === Math.max(1, MAX_GW - 5);
      const isL8 = ui.gwMax === MAX_GW && ui.gwMin === Math.max(1, MAX_GW - 7);
      const isAllGw = ui.gwMin === 1 && ui.gwMax === MAX_GW;
      const tfTxt = ui.tab === "fpl" ? `FPL Overview · ${gwTxt}${isAllGw ? "" : " (Excl. Bonus)"}` : (tfLabels[ui.tf] || "");

      const posButtonsHtml = ui.tab === "gk"
        ? `<span class="pill-btn active" style="cursor:default;">Goalkeepers</span>`
        : (ui.tab === "def"
          ? `<div class="seg">
               <button type="button" class="${ui.posGrp === "ALL" ? "active" : ""}" data-pgrp="ALL">All</button>
               <button type="button" class="${ui.posGrp === "DEF" ? "active" : ""}" data-pgrp="DEF">DEF</button>
               <button type="button" class="${ui.posGrp === "MID" ? "active" : ""}" data-pgrp="MID">MID</button>
             </div>`
          : `<div class="seg ${isMob ? "mob-grow" : ""}">
               <button type="button" class="${ui.posGrp === "ALL" ? "active" : ""}" data-pgrp="ALL">All</button>
               <button type="button" class="${ui.posGrp === "FW" ? "active" : ""}" data-pgrp="FW">FW</button>
               <button type="button" class="${ui.posGrp === "MID" ? "active" : ""}" data-pgrp="MID">MID</button>
               <button type="button" class="${ui.posGrp === "DEF" ? "active" : ""}" data-pgrp="DEF">DEF</button>
             </div>`);

      const thHtml = `
        <th class="l sortable ${ui.sortCol === "name" ? "sorted" : ""}" data-sort="name">Player ${ui.sortCol === "name" ? (ui.sortAsc ? "▲" : "▼") : ""}</th>
        ${cols.map(c => {
          const act = ui.sortCol === c.key;
          const arr = act ? (ui.sortAsc ? "▲" : "▼") : "";
          return `<th class="sortable ${act ? "sorted" : ""} ${c.hideSm ? "hide-sm" : ""}" data-sort="${c.key}" title="${esc(c.title || c.lbl)}">${esc(c.lbl)}${arr ? " " + arr : ""}</th>`;
        }).join("")}
      `;

      const totalCols = 1 + cols.length;
      const bodyHtml = shown.length ? shown.map(d => {
        const badges = [
          ycBadgeHTML(d.fpl_yc),
          d.isYou ? `<span class="you-tag">YOU</span>` : "",
          d.pk === 1 ? `<span class="badge-sp sp-pk" title="First-choice penalty taker">PK</span>` : "",
          d.ck === 1 ? `<span class="badge-sp sp-ck" title="Primary corners taker">CK</span>` : "",
          d.fk === 1 ? `<span class="badge-sp sp-fk" title="Primary direct free-kick taker">FK</span>` : "",
          (d.status !== "a" && d.status) ? `<span class="inj-dot" style="background:${d.chance === 0 ? "var(--red)" : "var(--amber)"};" title="${esc(d.news || "Flagged")}"></span>` : "",
        ].filter(Boolean).join("");
        const isOpen = ui.openId === d.id;
        const cells = cols.map(c => {
          const rawVal = d[c.key];
          const txt = c.fmt(rawVal);
          const hs = c.heat ? pillStyle(rawVal, bounds[c.key], Boolean(c.inv)) : "";
          const cls = [c.cls || "", c.bold ? "c-primary" : "", c.hideSm ? "hide-sm" : ""].filter(Boolean).join(" ");
          const inner = hs ? `<span class="h-pill" style="${hs}">${txt}</span>` : txt;
          return `<td class="tabular ${cls}" ${c.bold ? 'style="font-weight:800;"' : ""}>${inner}</td>`;
        }).join("");
        return `
          <tr class="p-row ${isOpen ? "is-open" : (d.isYou ? "is-myteam" : "")}" data-pid="${d.id}">
            <td class="l">
              <div class="p-cell">
                ${crestHTML(d.team, 18)}
                <div class="p-txt">
                  <div class="p-top"><span class="p-name">${esc(d.name)}</span>${badges}</div>
                  <div class="p-sub tabular">${esc(d.team)} · ${esc(d.pos)} · £${d.cost.toFixed(1)}m · ${d.t100k.toFixed(1)}%</div>
                </div>
              </div>
            </td>
            ${cells}
          </tr>
          ${isOpen ? renderDetailDrawer(d, totalCols) : ""}
        `;
      }).join("") : `<tr><td colspan="${totalCols}"><div class="empty-box">No players match the current filters. Try lowering Min Mins or expanding the GW range.</div></td></tr>`;

      const showMultiScope = ui.tab !== "fpl" && ui.tf !== "season";
      const showModeSeg = ui.tab !== "fpl";

      app.innerHTML = `
        ${MY_TEAM_ERR ? `<div class="banner-warn">Team ID error: ${esc(MY_TEAM_ERR)}</div>` : ""}
        <section class="card nav-bar">
          <div class="nav-left">
            <span class="pl-emblem" style="-webkit-mask-image:url('${DATA.pl_icon}');mask-image:url('${DATA.pl_icon}');"></span>
            <span class="nav-title">FPL Player Stats</span>
            <span class="nav-count-pill tabular">${rows.length} players</span>
          </div>
          <div class="upd-meta">Updated: <b>${esc(DATA.updated_at)}</b></div>
        </section>

        <section class="card tabs-bar">
          <div class="main-tabs">
            <button type="button" class="${ui.tab === "att" ? "active" : ""}" data-tab="att">Attacking</button>
            <button type="button" class="${ui.tab === "def" ? "active" : ""}" data-tab="def">Defensive</button>
            <button type="button" class="${ui.tab === "gk" ? "active" : ""}" data-tab="gk">Goalkeepers</button>
            <button type="button" class="${ui.tab === "fpl" ? "active" : ""}" data-tab="fpl">FPL Overview</button>
          </div>
          ${showModeSeg ? `
            <div class="ctrl-grp">
              <div class="seg">
                <button type="button" class="${ui.mode === "p90" ? "active" : ""}" data-mode="p90">Per 90</button>
                <button type="button" class="${ui.mode === "tot" ? "active" : ""}" data-mode="tot">Totals</button>
              </div>
              ${showMultiScope ? `
                <div class="seg">
                  <button type="button" class="${ui.scope === "pl" ? "active" : ""}" data-scope="pl">PL Only</button>
                  <button type="button" class="${ui.scope === "all" ? "active" : ""}" data-scope="all">All Leagues</button>
                </div>
              ` : ""}
            </div>
          ` : `<span class="c-muted hide-sm" style="font-size:11px;font-weight:700;">Official FPL API + Underlying Per 90</span>`}
        </section>

        <section class="card toolbar">
          ${isMob ? `
            ${ui.tab !== "fpl" ? `
              <div class="mob-row">
                <div class="seg mob-grow">
                  <button type="button" class="${ui.tf === "season" ? "active" : ""}" data-tf="season">Season</button>
                  <button type="button" class="${ui.tf === "2s" ? "active" : ""}" data-tf="2s">2 Seasons</button>
                  <button type="button" class="${ui.tf === "2y" ? "active" : ""}" data-tf="2y">2Y</button>
                  <button type="button" class="${ui.tf === "3y" ? "active" : ""}" data-tf="3y">3Y</button>
                </div>
              </div>
            ` : ""}
            ${(ui.tab === "fpl" || ui.tf === "season") ? `
              <div class="mob-row">
                <div class="gw-ctrl">
                  <span class="gw-lbl tabular" id="lbl-gw">${gwTxt}</span>
                  <div class="dual-wrap">
                    <div class="dual-rail"><div class="dual-fill" id="gw-fill" style="left:${gwL.toFixed(2)}%;width:${Math.max(0, gwR - gwL).toFixed(2)}%;"></div></div>
                    <input type="range" class="dual-input" id="rng-gwmin" min="1" max="${MAX_GW}" step="1" value="${ui.gwMin}" style="z-index:${gwMinOnTop ? 4 : 3};" />
                    <input type="range" class="dual-input" id="rng-gwmax" min="1" max="${MAX_GW}" step="1" value="${ui.gwMax}" style="z-index:${gwMinOnTop ? 3 : 4};" />
                  </div>
                </div>
                <div class="seg">
                  <button type="button" class="${isL4 ? "active" : ""}" data-gwp="4">L4</button>
                  <button type="button" class="${isL6 ? "active" : ""}" data-gwp="6">L6</button>
                  <button type="button" class="${isL8 ? "active" : ""}" data-gwp="8">L8</button>
                  <button type="button" class="${isAllGw ? "active" : ""}" data-gwp="all">All</button>
                </div>
              </div>
            ` : ""}
            <div class="mob-row">
              ${posButtonsHtml}
              <select class="sel" id="sel-club" aria-label="Club filter">
                <option value="ALL">All Clubs</option>
                ${clubs.map(c => `<option value="${esc(c)}" ${ui.club === c ? "selected" : ""}>${esc(c)}</option>`).join("")}
              </select>
            </div>
            <div class="mob-row">
              <input type="text" class="inp inp-search" id="inp-search" placeholder="Search player or club..." value="${esc(ui.search)}" />
              <div class="tid-inline">
                <input type="text" inputmode="numeric" id="inp-tid" placeholder="Team ID" value="${esc(DATA.active_team_id || "")}" />
                <button type="button" class="tid-btn" id="btn-tid-load">Load</button>
                ${swappedCount > 0 ? `<button type="button" class="tid-btn" id="btn-tid-reset" title="Reset swaps">↺</button>` : ""}
              </div>
              ${MY_TEAM_SET.size > 0 ? `<button type="button" class="pill-btn ${ui.onlyMyTeam ? "myteam-on" : ""}" id="btn-myteam">My Team</button>` : ""}
              <button type="button" class="pill-btn ${ui.showMore ? "active" : ""}" id="btn-more">Filters</button>
            </div>
          ` : `
            <div class="ctrl-row">
              ${ui.tab !== "fpl" ? `
                <div class="ctrl-grp">
                  <span class="lbl">Period</span>
                  <div class="seg">
                    <button type="button" class="${ui.tf === "season" ? "active" : ""}" data-tf="season">This Season</button>
                    <button type="button" class="${ui.tf === "2s" ? "active" : ""}" data-tf="2s">This + Prev Season</button>
                    <button type="button" class="${ui.tf === "2y" ? "active" : ""}" data-tf="2y">2 Years</button>
                    <button type="button" class="${ui.tf === "3y" ? "active" : ""}" data-tf="3y">3 Years</button>
                  </div>
                </div>
              ` : `<div class="ctrl-grp"><span class="lbl">GW Slice</span></div>`}
              ${(ui.tab === "fpl" || ui.tf === "season") ? `
                <div class="ctrl-grp">
                  <div class="gw-ctrl">
                    <span class="lbl">GW</span>
                    <div class="dual-wrap">
                      <div class="dual-rail"><div class="dual-fill" id="gw-fill" style="left:${gwL.toFixed(2)}%;width:${Math.max(0, gwR - gwL).toFixed(2)}%;"></div></div>
                      <input type="range" class="dual-input" id="rng-gwmin" min="1" max="${MAX_GW}" step="1" value="${ui.gwMin}" style="z-index:${gwMinOnTop ? 4 : 3};" />
                      <input type="range" class="dual-input" id="rng-gwmax" min="1" max="${MAX_GW}" step="1" value="${ui.gwMax}" style="z-index:${gwMinOnTop ? 3 : 4};" />
                    </div>
                    <span class="gw-lbl tabular" id="lbl-gw">${gwTxt}</span>
                  </div>
                  <div class="seg">
                    <button type="button" class="${isL4 ? "active" : ""}" data-gwp="4">L4</button>
                    <button type="button" class="${isL6 ? "active" : ""}" data-gwp="6">L6</button>
                    <button type="button" class="${isL8 ? "active" : ""}" data-gwp="8">L8</button>
                    <button type="button" class="${isAllGw ? "active" : ""}" data-gwp="all">All GWs</button>
                  </div>
                </div>
              ` : ""}
            </div>

            <div class="ctrl-row">
              <div class="ctrl-grp">
                ${posButtonsHtml}
                <select class="sel" id="sel-club" aria-label="Club filter">
                  <option value="ALL">All Clubs</option>
                  ${clubs.map(c => `<option value="${esc(c)}" ${ui.club === c ? "selected" : ""}>${esc(c)}</option>`).join("")}
                </select>
                ${showMultiScope && ui.scope === "all" ? `
                  <div class="seg">
                    <button type="button" class="${ui.origin === "all" ? "active" : ""}" data-origin="all">All Origin</button>
                    <button type="button" class="${ui.origin === "pl50" ? "active" : ""}" data-origin="pl50">PL ≥50%</button>
                    <button type="button" class="${ui.origin === "other50" ? "active" : ""}" data-origin="other50">Other &lt;50%</button>
                  </div>
                ` : ""}
              </div>
              <div class="ctrl-grp" style="flex:1 1 auto;justify-content:flex-end;">
                <input type="text" class="inp inp-search" id="inp-search" placeholder="Search player or club..." value="${esc(ui.search)}" />
                <div class="tid-inline" title="Synced FPL Manager ID">
                  <input type="text" inputmode="numeric" id="inp-tid" placeholder="Team ID" value="${esc(DATA.active_team_id || "")}" />
                  <button type="button" class="tid-btn" id="btn-tid-load">Load</button>
                  ${swappedCount > 0 ? `<button type="button" class="tid-btn" id="btn-tid-reset" title="Clear swaps">↺</button>` : ""}
                </div>
                ${MY_TEAM_SET.size > 0 ? `<button type="button" class="pill-btn ${ui.onlyMyTeam ? "myteam-on" : ""}" id="btn-myteam">My Team</button>` : ""}
                <button type="button" class="pill-btn ${ui.showMore ? "active" : ""}" id="btn-more">More Filters</button>
              </div>
            </div>
          `}

          ${ui.showMore ? `
            <div class="more-box">
              <div class="sliders-grid">
                <div class="flt-box">
                  <div class="flt-top"><span>Min Minutes</span><b class="tabular" id="lbl-mins">≥ ${ui.minMins}m</b></div>
                  <input type="range" class="flt-range" id="rng-mins" min="0" max="${minCap}" step="15" value="${dispMinMins}" />
                </div>
                <div class="flt-box">
                  <div class="flt-top"><span>Min Top 100K Own%</span><b class="tabular" id="lbl-own">≥ ${ui.minOwn100k}%</b></div>
                  <input type="range" class="flt-range" id="rng-own" min="0" max="50" step="1" value="${ui.minOwn100k}" />
                </div>
                <div class="flt-box">
                  <div class="flt-top"><span>Price Range</span><b class="tabular" id="lbl-price">£${ui.costMin.toFixed(1)}m – £${ui.costMax.toFixed(1)}m</b></div>
                  <div class="dual-wrap" style="width:100%;">
                    <div class="dual-rail"><div class="dual-fill" id="price-fill" style="left:${pL.toFixed(2)}%;width:${Math.max(0, pR - pL).toFixed(2)}%;"></div></div>
                    <input type="range" class="dual-input" id="rng-cmin" min="${COST_MIN}" max="${COST_MAX}" step="0.5" value="${ui.costMin.toFixed(1)}" style="z-index:${cMinOnTop ? 4 : 3};" />
                    <input type="range" class="dual-input" id="rng-cmax" min="${COST_MIN}" max="${COST_MAX}" step="0.5" value="${ui.costMax.toFixed(1)}" style="z-index:${cMinOnTop ? 3 : 4};" />
                  </div>
                </div>
                <div class="flt-box" style="justify-content:center;align-items:center;">
                  <button type="button" class="pill-btn" id="btn-reset-all" style="width:100%;justify-content:center;">Reset All Filters</button>
                </div>
              </div>
            </div>
          ` : ""}
        </section>

        <section class="card tbl-card">
          <div class="section-hdr">
            <span>${esc(tfTxt)} · ${ui.tab === "fpl" ? "FPL Overview" : (ui.mode === "p90" ? "Per 90" : "Totals")} · ≥${ui.minMins}m</span>
            <span class="c-muted hide-sm">Click column header to sort · Click player row for breakdown</span>
          </div>
          <div class="tbl-wrap">
            <table class="ps-tbl">
              <thead><tr>${thHtml}</tr></thead>
              <tbody>${bodyHtml}</tbody>
            </table>
          </div>
          ${rows.length > shown.length ? `
            <div class="tbl-more">
              <button type="button" class="pill-btn" id="btn-more-rows">Show more (${shown.length} of ${rows.length})</button>
            </div>
          ` : ""}
        </section>
      `;

      bindEvents();
      updateFrameHeight();
    }

    function bindEvents() {
      document.querySelectorAll("[data-tab]").forEach(b => b.addEventListener("click", () => {
        ui.tab = b.dataset.tab;
        ui.sortCol = TAB_DEFAULT_SORT[ui.tab] || "xgi";
        ui.sortAsc = false;
        ui.posGrp = "ALL";
        ui.openId = null;
        ui.limit = 60;
        if (ui.tab === "fpl") {
          ui.tf = "season";
          ui.minMins = (ui.gwMin === 1 && ui.gwMax === MAX_GW) ? 0 : defaultMinMinsForWindow();
        } else if (ui.minMins === 0) {
          ui.minMins = defaultMinMinsForWindow();
        }
        render();
      }));

      document.querySelectorAll("[data-tf]").forEach(b => b.addEventListener("click", () => {
        ui.tf = b.dataset.tf;
        ui.minMins = defaultMinMinsForWindow();
        ui.limit = 60;
        render();
      }));
      document.querySelectorAll("[data-mode]").forEach(b => b.addEventListener("click", () => {
        ui.mode = b.dataset.mode;
        render();
      }));
      document.querySelectorAll("[data-scope]").forEach(b => b.addEventListener("click", () => {
        ui.scope = b.dataset.scope;
        render();
      }));
      document.querySelectorAll("[data-origin]").forEach(b => b.addEventListener("click", () => {
        ui.origin = b.dataset.origin;
        render();
      }));
      document.querySelectorAll("[data-pgrp]").forEach(b => b.addEventListener("click", () => {
        ui.posGrp = b.dataset.pgrp;
        ui.limit = 60;
        render();
      }));

      document.querySelectorAll("[data-gwp]").forEach(b => b.addEventListener("click", () => {
        const v = b.dataset.gwp;
        if (v === "all") { ui.gwMin = 1; ui.gwMax = MAX_GW; }
        else { const n = Number(v); ui.gwMax = MAX_GW; ui.gwMin = Math.max(1, MAX_GW - n + 1); }
        ui.minMins = defaultMinMinsForWindow();
        render();
      }));

      // GW dual slider
      const gMin = document.getElementById("rng-gwmin");
      const gMax = document.getElementById("rng-gwmax");
      const syncGwUI = (movedMin) => {
        if (!gMin || !gMax) return;
        let sv = Number(gMin.value), ev = Number(gMax.value);
        if (sv > ev) {
          if (movedMin) { sv = ev; gMin.value = sv; }
          else { ev = sv; gMax.value = ev; }
        }
        const lbl = document.getElementById("lbl-gw");
        if (lbl) lbl.textContent = sv === ev ? `GW${sv}` : `GW${sv}–GW${ev}`;
        const fill = document.getElementById("gw-fill");
        const span = Math.max(1, MAX_GW - 1);
        if (fill) {
          const l = ((sv - 1) / span) * 100;
          const r = ((ev - 1) / span) * 100;
          fill.style.left = l.toFixed(2) + "%";
          fill.style.width = Math.max(0, r - l).toFixed(2) + "%";
        }
        gMin.style.zIndex = sv >= MAX_GW ? "4" : "3";
        gMax.style.zIndex = sv >= MAX_GW ? "3" : "4";
      };
      if (gMin) {
        gMin.addEventListener("input", () => syncGwUI(true));
        gMin.addEventListener("change", () => { syncGwUI(true); ui.gwMin = Number(gMin.value); ui.gwMax = Number(gMax.value); ui.minMins = defaultMinMinsForWindow(); render(); });
      }
      if (gMax) {
        gMax.addEventListener("input", () => syncGwUI(false));
        gMax.addEventListener("change", () => { syncGwUI(false); ui.gwMin = Number(gMin.value); ui.gwMax = Number(gMax.value); ui.minMins = defaultMinMinsForWindow(); render(); });
      }

      const clubSel = document.getElementById("sel-club");
      if (clubSel) clubSel.addEventListener("change", () => { ui.club = clubSel.value; ui.limit = 60; render(); });
      const searchInp = document.getElementById("inp-search");
      if (searchInp) searchInp.addEventListener("input", () => {
        const pos = searchInp.selectionStart || 0;
        ui.search = searchInp.value;
        render();
        const el = document.getElementById("inp-search");
        if (el) { el.focus(); try { el.setSelectionRange(pos, pos); } catch (_) {} }
      });

      const tidInp = document.getElementById("inp-tid");
      const tidLoadBtn = document.getElementById("btn-tid-load");
      let tidBusy = false;
      const applyTid = () => {
        if (!tidInp || tidBusy) return;
        const raw = tidInp.value.trim();
        if (raw && !/^\d+$/.test(raw)) { tidInp.focus(); return; }
        tidBusy = true;
        if (tidLoadBtn) { tidLoadBtn.disabled = true; tidLoadBtn.textContent = "…"; }
        setTimeout(() => {
          tidBusy = false;
          if (tidLoadBtn) { tidLoadBtn.disabled = false; tidLoadBtn.textContent = "Load"; }
        }, 12000);
        try {
          const doc = window.parent.document;
          const bridge = doc && doc.querySelector('input[aria-label="fpl_tid_bridge"]');
          if (bridge) {
            const nextVal = raw ? String(parseInt(raw, 10)) : "__CLEAR__";
            const desc = Object.getOwnPropertyDescriptor(window.parent.HTMLInputElement.prototype, "value");
            if (desc && desc.set) desc.set.call(bridge, nextVal);
            else bridge.value = nextVal;
            bridge.dispatchEvent(new window.parent.Event("input", { bubbles: true }));
            bridge.dispatchEvent(new window.parent.Event("change", { bubbles: true }));
            bridge.dispatchEvent(new window.parent.KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true }));
            return;
          }
        } catch (_) {}
        try {
          const url = new URL(window.parent.location.href);
          url.searchParams.set("team_id", raw ? String(parseInt(raw, 10)) : "clear");
          window.parent.location.href = url.toString();
        } catch (_) {}
      };
      if (tidLoadBtn) tidLoadBtn.addEventListener("click", applyTid);
      if (tidInp) tidInp.addEventListener("keydown", ev => { if (ev.key === "Enter") { ev.preventDefault(); applyTid(); } });
      const tidRst = document.getElementById("btn-tid-reset");
      if (tidRst && MY_TEAM) tidRst.addEventListener("click", () => {
        const suffix = `${MY_TEAM.entry_id}_gw${MY_TEAM.picks_gw}`;
        try { localStorage.removeItem(`tr_swaps_v1_${suffix}`); localStorage.removeItem(`oa_cap_v1_${suffix}`); } catch (_) {}
        MY_TEAM_SET = buildMyTeamSet();
        render();
      });

      const myBtn = document.getElementById("btn-myteam");
      if (myBtn) myBtn.addEventListener("click", () => { ui.onlyMyTeam = !ui.onlyMyTeam; render(); });
      const moreBtn = document.getElementById("btn-more");
      if (moreBtn) moreBtn.addEventListener("click", () => { ui.showMore = !ui.showMore; render(); });

      const rMins = document.getElementById("rng-mins");
      if (rMins) {
        rMins.addEventListener("input", () => { const l = document.getElementById("lbl-mins"); if (l) l.textContent = `≥ ${rMins.value}m`; });
        rMins.addEventListener("change", () => { ui.minMins = Number(rMins.value); render(); });
      }
      const rOwn = document.getElementById("rng-own");
      if (rOwn) {
        rOwn.addEventListener("input", () => { const l = document.getElementById("lbl-own"); if (l) l.textContent = `≥ ${rOwn.value}%`; });
        rOwn.addEventListener("change", () => { ui.minOwn100k = Number(rOwn.value); render(); });
      }
      const rCmin = document.getElementById("rng-cmin");
      const rCmax = document.getElementById("rng-cmax");
      const syncCostUI = (movedMin) => {
        if (!rCmin || !rCmax) return;
        let sv = Number(rCmin.value), ev = Number(rCmax.value);
        if (sv > ev) {
          if (movedMin) { sv = ev; rCmin.value = sv.toFixed(1); }
          else { ev = sv; rCmax.value = ev.toFixed(1); }
        }
        const lbl = document.getElementById("lbl-price");
        if (lbl) lbl.textContent = `£${sv.toFixed(1)}m – £${ev.toFixed(1)}m`;
        const fill = document.getElementById("price-fill");
        const span = Math.max(0.5, COST_MAX - COST_MIN);
        if (fill) {
          const l = ((sv - COST_MIN) / span) * 100;
          const r = ((ev - COST_MIN) / span) * 100;
          fill.style.left = l.toFixed(2) + "%";
          fill.style.width = Math.max(0, r - l).toFixed(2) + "%";
        }
        rCmin.style.zIndex = sv >= COST_MAX - 0.5 ? "4" : "3";
        rCmax.style.zIndex = sv >= COST_MAX - 0.5 ? "3" : "4";
      };
      if (rCmin) {
        rCmin.addEventListener("input", () => syncCostUI(true));
        rCmin.addEventListener("change", () => { syncCostUI(true); ui.costMin = Number(rCmin.value); ui.costMax = Number(rCmax.value); render(); });
      }
      if (rCmax) {
        rCmax.addEventListener("input", () => syncCostUI(false));
        rCmax.addEventListener("change", () => { syncCostUI(false); ui.costMin = Number(rCmin.value); ui.costMax = Number(rCmax.value); render(); });
      }
      const rstAll = document.getElementById("btn-reset-all");
      if (rstAll) rstAll.addEventListener("click", () => {
        ui.tf = "season"; ui.scope = "pl"; ui.origin = "all"; ui.gwMin = 1; ui.gwMax = MAX_GW;
        ui.mode = "p90"; ui.posGrp = "ALL"; ui.club = "ALL"; ui.search = ""; ui.onlyMyTeam = false;
        ui.costMin = COST_MIN; ui.costMax = COST_MAX; ui.minOwn100k = 0; ui.openId = null;
        ui.minMins = defaultMinMinsForWindow(); ui.sortCol = TAB_DEFAULT_SORT[ui.tab] || "xgi"; ui.sortAsc = false;
        render();
      });

      document.querySelectorAll("th[data-sort]").forEach(th => th.addEventListener("click", () => {
        const col = th.dataset.sort;
        if (ui.sortCol === col) ui.sortAsc = !ui.sortAsc;
        else { ui.sortCol = col; ui.sortAsc = (col === "name" || col === "m_ga_min" || col === "m_xgc" || col === "m_gc"); }
        render();
      }));
      document.querySelectorAll("tr.p-row[data-pid]").forEach(tr => tr.addEventListener("click", () => {
        const pid = Number(tr.dataset.pid);
        ui.openId = (ui.openId === pid) ? null : pid;
        render();
      }));
      const moreRows = document.getElementById("btn-more-rows");
      if (moreRows) moreRows.addEventListener("click", () => { ui.limit += 80; render(); });
    }

    syncParentTheme(false);
    try {
      new ResizeObserver(() => updateFrameHeight()).observe(document.getElementById("app"));
      const pObs = new MutationObserver(() => syncParentTheme(true));
      pObs.observe(window.parent.document.documentElement, { attributes: true, attributeFilter: ["class", "style"] });
      pObs.observe(window.parent.document.body, { attributes: true, attributeFilter: ["class", "style"] });
      const stApp = window.parent.document.querySelector('[data-testid="stApp"]');
      if (stApp) pObs.observe(stApp, { attributes: true, attributeFilter: ["class", "style"] });
      const stView = window.parent.document.querySelector('[data-testid="stAppViewContainer"]');
      if (stView) pObs.observe(stView, { attributes: true, attributeFilter: ["class", "style"] });
      if (window.matchMedia) {
        window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => syncParentTheme(true));
      }
    } catch (_) {}
    setInterval(() => syncParentTheme(true), 3000);
    window.addEventListener("resize", () => { render(); });
    render();
  </script>
</body>
</html>
"""


def main() -> None:
    _inject_page_chrome_css()

    qp_tid = str(st.query_params.get("team_id", "") or "").strip()
    if qp_tid == "clear":
        st.session_state["tr_team_id"] = ""
        st.session_state["oa_team_id_input"] = ""
        st.session_state["tr_team_id_input"] = ""
        try:
            if "team_id" in st.query_params:
                del st.query_params["team_id"]
        except Exception:
            pass
    elif qp_tid.isdigit() and int(qp_tid) > 0:
        st.session_state["tr_team_id"] = str(int(qp_tid))
        st.session_state["oa_team_id_input"] = st.session_state["tr_team_id"]
        st.session_state["tr_team_id_input"] = st.session_state["tr_team_id"]
    elif "tr_team_id" not in st.session_state:
        saved_tid = get_cookie_int_str(COOKIE_FPL_TEAM_ID)
        st.session_state["tr_team_id"] = saved_tid
        if saved_tid:
            st.session_state["oa_team_id_input"] = saved_tid
            st.session_state["tr_team_id_input"] = saved_tid

    def _on_tid_bridge() -> None:
        val = str(st.session_state.get("ps_tid_bridge", "") or "").strip()
        if val == "__CLEAR__":
            st.session_state["tr_team_id"] = ""
            st.session_state["oa_team_id_input"] = ""
            st.session_state["tr_team_id_input"] = ""
        elif val.isdigit() and int(val) > 0:
            clean = str(int(val))
            st.session_state["tr_team_id"] = clean
            st.session_state["oa_team_id_input"] = clean
            st.session_state["tr_team_id_input"] = clean

    st.session_state["ps_tid_bridge"] = _safe_str(st.session_state.get("tr_team_id", ""))
    st.text_input(
        "fpl_tid_bridge",
        key="ps_tid_bridge",
        on_change=_on_tid_bridge,
        label_visibility="collapsed",
    )

    active_tid = _safe_str(st.session_state.get("tr_team_id", ""))
    my_team_data = None
    my_team_err = None
    if active_tid.isdigit() and int(active_tid) > 0:
        with st.spinner("Loading FPL squad..."):
            my_team_data, my_team_err = load_my_team(int(active_tid))

    try:
        stats_data = load_player_stats_bundle()
        meta = load_fpl_metadata()
        teams_meta = load_team_meta()
    except Exception as e:
        render_api_error("FPL Player Stats", e)
        st.stop()

    raw_upd = stats_data.get("generated_at") or meta.get("scraped_at") or meta.get("last_updated_players") or meta.get("last_updated")
    upd_str = _format_updated_ts(raw_upd)
    render_data_health_banner(raw_upd, sla_minutes=90, label="FPL Player Stats", data_empty=not bool(stats_data.get("players")))

    cur_gw = _safe_int(meta.get("current_gameweek"), int(stats_data.get("max_gw") or 15))
    next_gw = _safe_int(meta.get("next_gameweek"), cur_gw + 1)
    bundle = {
        "updated_at": upd_str,
        "pl_icon": PL_ICON_URI,
        "max_gw": int(stats_data.get("max_gw") or 15),
        "next_gw": next_gw,
        "teams": teams_meta,
        "players": stats_data.get("players") or [],
        "gw_rows": stats_data.get("gw_rows") or {},
        "windows": stats_data.get("windows") or {},
        "my_team": my_team_data,
        "my_team_err": my_team_err,
        "active_team_id": active_tid,
    }
    bundle_json = json.dumps(bundle, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    html_str = HTML_TEMPLATE.replace("__BUNDLE_JSON__", bundle_json)
    if not active_tid or not my_team_err:
        html_str = inject_cookie_sync(html_str, {COOKIE_FPL_TEAM_ID: active_tid})
    else:
        html_str = inject_tz_cookie_sync(html_str)
    components.html(html_str, height=1300, scrolling=False)


if __name__ == "__main__":
    main()
