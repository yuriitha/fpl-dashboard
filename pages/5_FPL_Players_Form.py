import streamlit as st
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import json
import urllib.request

st.set_page_config(
    page_title="FPL Players Form",
    layout="wide",
    initial_sidebar_state="expanded"
)
import os as _os, sys as _sys
_ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _ROOT_DIR not in _sys.path:
    _sys.path.insert(0, _ROOT_DIR)
import sidebar_icons
from sidebar_icons import inject_sidebar_icons
from fpl_common import (
    api_get,
    api_read_parquet,
    format_ts_user,
    load_shared_fpl_metadata,
    render_api_error,
    render_data_health_banner,
)
inject_sidebar_icons()

PL_ICON_URI = f"data:image/png;base64,{sidebar_icons._PL_MASK_B64}"


def load_fpl_updated_ts() -> tuple[str, str]:
    meta = load_shared_fpl_metadata()
    raw_ts = str(meta.get("scraped_at") or meta.get("last_updated") or meta.get("updated_at") or "")
    if not raw_ts:
        return "", ""
    return raw_ts, format_ts_user(raw_ts, fmt="%a, %d %b %H:%M", include_tz=True)



st.markdown("""
    <style>
        :root {
            --tr-card: var(--background-color, #ffffff);
            --tr-card-2: var(--secondary-background-color, #f8fafc);
            --tr-border: color-mix(in srgb, var(--text-color, #0f172a) 15%, transparent);
            --tr-text: var(--text-color, #0f172a);
            --tr-muted: color-mix(in srgb, var(--text-color, #0f172a) 62%, transparent);
            --tr-shadow: 0 1px 3px rgba(15, 23, 42, 0.08);
        }
        html, body, [data-testid="stAppViewContainer"], [data-testid="stMain"], [data-testid="stDataFrame"] {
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
        .fpl-unified-nav {
            max-width: 100%;
            margin: 0 auto 10px auto;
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
        @media (max-width: 640px) {
            .fpl-unified-nav {
                padding: 7px 10px;
                gap: 6px 8px;
                min-height: 36px;
                margin-bottom: 6px;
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
        }
        [data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: 0.5rem !important; }
        [data-testid="stSidebar"] button {
            min-width: 54px !important; width: auto !important; max-width: none !important;
            justify-content: center !important; padding: 2px 7px !important;
            font-size: 0.75rem !important; min-height: 26px !important; height: auto !important;
        }
        [data-testid="stSidebar"] button[kind="primary"] { width: 100% !important; max-width: none !important; }
        [data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button {
            width: 100% !important; max-width: none !important; min-width: 0px !important;
            min-height: 24px !important; height: auto !important; font-size: 0.72rem !important;
            padding: 2px 4px !important; line-height: 1.2 !important; border: none !important;
        }
        [data-testid="stSidebar"] [data-testid="stHorizontalBlock"] { gap: 0.1rem !important; }

        .playing-pos-wrapper button {
            width: 48px !important; min-width: 48px !important; max-width: 48px !important;
        }
    </style>
""", unsafe_allow_html=True)

@st.cache_data(ttl=300, max_entries=2)
def load_data():
    df = api_read_parquet("/fpl_players")

    pct_cols = [
        'min_played_1y', 'min_played_3y',
        'pct_mins_avail_1y', 'pct_mins_avail_3y',
        'pct_goals_1y', 'pct_goals_3y',
        'pct_assists_1y', 'pct_assists_3y',
        'pct_xg_1y', 'pct_xg_3y',
        'pct_xgot_1y', 'pct_xgot_3y',
        'pct_xa_1y', 'pct_xa_3y',
        'pct_shots_1y', 'pct_shots_3y',
        'pct_bcc_1y', 'pct_bcc_3y',
        'pct_clearances_1y', 'pct_clearances_3y',
        'pct_blocks_1y', 'pct_blocks_3y',
        'pct_interceptions_1y', 'pct_interceptions_3y',
        'pct_tackles_1y', 'pct_tackles_3y',
        'pct_recoveries_1y', 'pct_recoveries_3y'
    ]

    for col in pct_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0.0)
        else:
            df[col] = 0.0

    if 'av_rating' in df.columns:
        df['av_rating'] = pd.to_numeric(df['av_rating'], errors='coerce').fillna(0.0)

    sort_cols = [c for c in ['now_cost'] if c in df.columns]
    if sort_cols:
        df = df.sort_values(by=sort_cols, ascending=[False] * len(sort_cols))

    if 'transfers_in_24' in df.columns and 'transfers_out_24' in df.columns:
        df['transfer_activity'] = df['transfers_in_24'] + df['transfers_out_24']
        log_act = np.log1p(df['transfer_activity'])
        max_log = log_act.max()
        if max_log > 0:
            df['transfer_activity_pct'] = (log_act / max_log) * 100.0
        else:
            df['transfer_activity_pct'] = 0.0
    else:
        df['transfer_activity_pct'] = 0.0

    return df

try:
    df = load_data()
except Exception as e:
    render_api_error("FPL Players Form", e)
    st.stop()

_raw_updated_ts, _updated_str = load_fpl_updated_ts()
render_data_health_banner(_raw_updated_ts, sla_minutes=45, label="FPL data", data_empty=df.empty)
if df.empty:
    st.stop()


all_teams = sorted(df['team_short_name'].dropna().unique().tolist())
pos_order = ['GK', 'DEF', 'MID', 'FW']
actual_pos = df['element_type'].dropna().unique().tolist()
sorted_positions = [p for p in pos_order if p in actual_pos] + sorted([p for p in actual_pos if p not in pos_order])

pl_lines = [['GK'], ['RB', 'CB', 'LB'], ['RM', 'DM', 'CM', 'LM'], ['RW', 'AM', 'LW'], ['SS', 'CF']]
defined_pl_pos = [p for line in pl_lines for p in line]
actual_pl_pos = df['Play Pos'].dropna().unique().tolist()
others = sorted([p for p in actual_pl_pos if p not in defined_pl_pos])
if others: pl_lines.append(others)
all_pl_pos = [p for line in pl_lines for p in line if p in actual_pl_pos]

def _slider_bounds(min_val, max_val, default_span=1.0):
    mn = 0.0 if pd.isna(min_val) else float(min_val)
    mx = 0.0 if pd.isna(max_val) else float(max_val)
    if mn >= mx:
        mx = mn + default_span
    return (mn, mx)

def _get_max(col, default=1.0): return float(df[col].max()) if col in df.columns else default
def _get_min(col, default=0.0): return float(df[col].min()) if col in df.columns else default

df_outfield = df[df['element_type'] != 'GK'] if 'element_type' in df.columns else df

def _get_max(col, default=1.0): return float(df_outfield[col].max()) if col in df_outfield.columns and not df_outfield[col].dropna().empty else default
def _get_min(col, default=0.0): return float(df_outfield[col].min()) if col in df_outfield.columns and not df_outfield[col].dropna().empty else default

rating_series = df_outfield[df_outfield['av_rating'] > 0]['av_rating'].dropna() if 'av_rating' in df_outfield.columns else pd.Series(dtype=float)
r_min = float(rating_series.min()) if not rating_series.empty else 0.0
r_max = float(rating_series.max()) if not rating_series.empty else 10.0


GB = {
    'f_cost_form':     _slider_bounds(_get_min('now_cost', 4.0), _get_max('now_cost', 15.0)),
    'f_matches_form':  (int(_get_min('matches_played', 0)), max(int(_get_max('matches_played', 45)), 1)),
    'f_rating_form':   _slider_bounds(r_min, r_max),
    'f_mins1y_form':   _slider_bounds(_get_min('min_played_1y', 0.0), _get_max('min_played_1y', 4000.0)),
    'f_mins3y_form':   _slider_bounds(_get_min('min_played_3y', 0.0), _get_max('min_played_3y', 12000.0)),
    'f_selected_form': _slider_bounds(_get_min('selected_by_percent', 0.0), _get_max('selected_by_percent', 100.0)),
    'f_activity_form': _slider_bounds(0.0, 100.0),
    'f_g1y_form':      _slider_bounds(0.0, _get_max('pct_goals_1y', 100.0)),
    'f_xg1y_form':     _slider_bounds(0.0, _get_max('pct_xg_1y', 100.0)),
    'f_a1y_form':      _slider_bounds(0.0, _get_max('pct_assists_1y', 100.0)),
    'f_xa1y_form':     _slider_bounds(0.0, _get_max('pct_xa_1y', 100.0)),
    'f_avail1y_form':  _slider_bounds(0.0, 100.0),
    'f_bcc1y_form':    _slider_bounds(0.0, _get_max('pct_bcc_1y', 100.0)),
    'f_g3y_form':      _slider_bounds(0.0, _get_max('pct_goals_3y', 100.0)),
    'f_xg3y_form':     _slider_bounds(0.0, _get_max('pct_xg_3y', 100.0)),
    'f_a3y_form':      _slider_bounds(0.0, _get_max('pct_assists_3y', 100.0)),
    'f_xa3y_form':     _slider_bounds(0.0, _get_max('pct_xa_3y', 100.0)),
    'f_avail3y_form':  _slider_bounds(0.0, 100.0),
    'f_bcc3y_form':    _slider_bounds(0.0, _get_max('pct_bcc_3y', 100.0)),
}


DEFAULTS = {
    'f_cost_form':     GB['f_cost_form'],
    'f_matches_form':  (min(5, GB['f_matches_form'][1]), GB['f_matches_form'][1]),
    'f_rating_form':   GB['f_rating_form'],
    'f_mins1y_form':   (min(180.0, GB['f_mins1y_form'][1]), GB['f_mins1y_form'][1]),
    'f_mins3y_form':   GB['f_mins3y_form'],
    'f_selected_form': GB['f_selected_form'],
    'f_activity_form': GB['f_activity_form'],
    'f_g1y_form':      GB['f_g1y_form'],
    'f_xg1y_form':     GB['f_xg1y_form'],
    'f_a1y_form':      GB['f_a1y_form'],
    'f_xa1y_form':     GB['f_xa1y_form'],
    'f_avail1y_form':  GB['f_avail1y_form'],
    'f_bcc1y_form':    GB['f_bcc1y_form'],
    'f_g3y_form':      GB['f_g3y_form'],
    'f_xg3y_form':     GB['f_xg3y_form'],
    'f_a3y_form':      GB['f_a3y_form'],
    'f_xa3y_form':     GB['f_xa3y_form'],
    'f_avail3y_form':  GB['f_avail3y_form'],
    'f_bcc3y_form':    GB['f_bcc3y_form'],
}


# Restore non-widget mirror after multipage navigation (Streamlit drops widget keys on page switch)
_saved_form = st.session_state.get("_persist_form_state")
if isinstance(_saved_form, dict):
    for _pk, _opts in [
        ("pills_teams_form", all_teams),
        ("pills_pos_form", sorted_positions),
        ("pills_pl_pos_form", all_pl_pos),
    ]:
        if _pk not in st.session_state and _pk in _saved_form and isinstance(_saved_form[_pk], list):
            st.session_state[_pk] = [v for v in _saved_form[_pk] if v in _opts]
    for _i, _line in enumerate(pl_lines):
        _lk = f"pills_pl_line_form_{_i}"
        _avail_l = [p for p in _line if p in actual_pl_pos]
        if _lk not in st.session_state and _lk in _saved_form and isinstance(_saved_form[_lk], list):
            st.session_state[_lk] = [v for v in _saved_form[_lk] if v in _avail_l]
    if "search_name_form" not in st.session_state and isinstance(_saved_form.get("search_name_form"), str):
        st.session_state["search_name_form"] = _saved_form["search_name_form"]
    if "window_mode_form" not in st.session_state and _saved_form.get("window_mode_form") in ("1Y", "3Y", "Both"):
        st.session_state["window_mode_form"] = _saved_form["window_mode_form"]
    for _sk, (_gmin, _gmax) in GB.items():
        if _sk not in st.session_state and _sk in _saved_form:
            _sv = _saved_form[_sk]
            if isinstance(_sv, (tuple, list)) and len(_sv) == 2:
                try:
                    _lo = max(float(_gmin), min(float(_gmax), float(_sv[0])))
                    _hi = max(float(_gmin), min(float(_gmax), float(_sv[1])))
                    if _lo < _hi:
                        _cast = int if isinstance(_gmin, int) and isinstance(_gmax, int) else float
                        st.session_state[_sk] = (_cast(_lo), _cast(_hi))
                except (TypeError, ValueError):
                    pass

if 'pills_teams_form'  not in st.session_state: st.session_state.pills_teams_form  = all_teams
if 'pills_pos_form'    not in st.session_state: st.session_state.pills_pos_form    = [p for p in sorted_positions if p != 'GK']
if 'pills_pl_pos_form' not in st.session_state: st.session_state.pills_pl_pos_form = all_pl_pos


def _pills_snapshot():
    snap = {
        'pos':    tuple(sorted(st.session_state.get('pills_pos_form',   [p for p in sorted_positions if p != 'GK']) or [])),
        'teams':  tuple(sorted(st.session_state.get('pills_teams_form', all_teams) or [])),
        'search': st.session_state.get('search_name_form', ''),
    }
    for i, line in enumerate(pl_lines):
        avail = [p for p in line if p in actual_pl_pos]
        snap[f'pl_{i}'] = tuple(sorted(st.session_state.get(f'pills_pl_line_form_{i}', avail)))
    return snap

def _safe_range(key, default):
    val = st.session_state.get(key, default)
    if isinstance(val, (tuple, list)) and len(val) == 2:
        if val[0] < val[1]:
            return val
    return default

def get_available(exclude_key=None):
    """Повертає підмножину df за всіма фільтрами, крім exclude_key."""
    cv_pos      = st.session_state.get('pills_pos_form',   [p for p in sorted_positions if p != 'GK']) or []
    cv_teams    = st.session_state.get('pills_teams_form', all_teams) or []
    cv_search   = st.session_state.get('search_name_form', '')

    cv_pl_pos = []
    for i, line in enumerate(pl_lines):
        avail = [p for p in line if p in actual_pl_pos]
        cv_pl_pos.extend(st.session_state.get(f'pills_pl_line_form_{i}', avail))

    mask = pd.Series([True] * len(df), index=df.index)
    if exclude_key != 'pills_pos_form':   mask &= df['element_type'].isin(cv_pos)
    if exclude_key != 'pills_teams_form': mask &= df['team_short_name'].isin(cv_teams)
    if exclude_key != 'pills_pl_form':
        if cv_pl_pos:
            if len(cv_pl_pos) == len(all_pl_pos):
                mask &= (df['Play Pos'].isin(cv_pl_pos) | df['Play Pos'].isna())
            else:
                mask &= df['Play Pos'].isin(cv_pl_pos)
    if exclude_key != 'search_name_form': mask &= df['full_name'].str.contains(cv_search, case=False, na=False)

    _slider_cols = {
        'f_matches_form':  ('matches_played',        DEFAULTS['f_matches_form']),
        'f_mins1y_form':   ('min_played_1y',         DEFAULTS['f_mins1y_form']),
        'f_mins3y_form':   ('min_played_3y',         DEFAULTS['f_mins3y_form']),
        'f_cost_form':     ('now_cost',              DEFAULTS['f_cost_form']),
        'f_rating_form':   ('av_rating',             DEFAULTS['f_rating_form']),
        'f_selected_form': ('selected_by_percent',   DEFAULTS['f_selected_form']),
        'f_activity_form': ('transfer_activity_pct', DEFAULTS['f_activity_form']),
        'f_g1y_form':      ('pct_goals_1y',          DEFAULTS['f_g1y_form']),
        'f_xg1y_form':     ('pct_xg_1y',             DEFAULTS['f_xg1y_form']),
        'f_a1y_form':      ('pct_assists_1y',        DEFAULTS['f_a1y_form']),
        'f_xa1y_form':     ('pct_xa_1y',             DEFAULTS['f_xa1y_form']),
        'f_g3y_form':      ('pct_goals_3y',          DEFAULTS['f_g3y_form']),
        'f_xg3y_form':     ('pct_xg_3y',             DEFAULTS['f_xg3y_form']),
        'f_a3y_form':      ('pct_assists_3y',        DEFAULTS['f_a3y_form']),
        'f_xa3y_form':     ('pct_xa_3y',             DEFAULTS['f_xa3y_form']),
    }
    for k, (col_name, d) in _slider_cols.items():
        if k != exclude_key and col_name in df.columns:
            val = _safe_range(k, d)
            if val[0] > GB[k][0] + 1e-4:
                mask &= (df[col_name] >= val[0])
            if val[1] < GB[k][1] - 1e-4:
                mask &= (df[col_name] <= val[1])

    return df[mask]

def get_base_df(exclude_key=None):
    """Базовий набір даних для розрахунку діапазонів слайдерів."""
    cv_pos    = st.session_state.get('pills_pos_form',   [p for p in sorted_positions if p != 'GK']) or []
    cv_teams  = st.session_state.get('pills_teams_form', all_teams) or []
    cv_search = st.session_state.get('search_name_form', '')

    cv_pl_pos = []
    for i, line in enumerate(pl_lines):
        avail = [p for p in line if p in actual_pl_pos]
        cv_pl_pos.extend(st.session_state.get(f'pills_pl_line_form_{i}', avail))

    mask = (
        df['element_type'].isin(cv_pos) &
        df['team_short_name'].isin(cv_teams) &
        df['full_name'].str.contains(cv_search, case=False, na=False)
    )

    if cv_pl_pos:
        if len(cv_pl_pos) == len(all_pl_pos):
            mask &= (df['Play Pos'].isin(cv_pl_pos) | df['Play Pos'].isna())
        else:
            mask &= df['Play Pos'].isin(cv_pl_pos)

    return df[mask]

def auto_update_slider(key, col, cast=float, only_positive=False):
    if col not in df.columns or key not in DEFAULTS:
        return
    hash_key = f'_hash_{key}'
    current_hash = str(_pills_snapshot())
    prev_hash = st.session_state.get(hash_key)

    if prev_hash == current_hash and key in st.session_state:
        return

    series = get_base_df(key)[col].dropna()
    if only_positive:
        series = series[series > 0]

    if series.empty:
        st.session_state[hash_key] = current_hash
        if key not in st.session_state:
            st.session_state[key] = DEFAULTS[key]
        return

    avail_min = cast(series.min())
    avail_max = cast(series.max())
    def_lower = cast(DEFAULTS[key][0])
    gb_upper  = cast(GB[key][1])

    new_lower = max(def_lower, avail_min)
    new_upper = min(gb_upper, avail_max)

    if new_lower > new_upper:
        new_lower = def_lower
        new_upper = gb_upper

    st.session_state[key] = (new_lower, new_upper)
    st.session_state[hash_key] = current_hash

def filter_header(label, options, key_prefix):
    cols = st.sidebar.columns([1.4, 0.8, 0.8])
    cols[0].markdown(f"<p style='font-size:0.875rem;margin-bottom:0'>{label}</p>", unsafe_allow_html=True)
    if cols[1].button("All", key=f"btn_all_{key_prefix}", width="stretch"):
        st.session_state[f"pills_{key_prefix}"] = options
        if key_prefix == "pl_pos_form":
            for i, line in enumerate(pl_lines):
                st.session_state[f"pills_pl_line_form_{i}"] = [p for p in options if p in line]
        st.rerun()
    if cols[2].button("None", key=f"btn_none_{key_prefix}", width="stretch"):
        st.session_state[f"pills_{key_prefix}"] = []
        if key_prefix == "pl_pos_form":
            for i, line in enumerate(pl_lines):
                st.session_state[f"pills_pl_line_form_{i}"] = []
        st.rerun()

def inject_sidebar_layout(inactive_all: list):
    js = f"""
    <script>
    (function() {{
        var inactiveList = {json.dumps(inactive_all)};
        function forceLayout() {{
            try {{
                var doc = window.parent.document;
                var sidebar = doc.querySelector('[data-testid="stSidebar"]');
                if (!sidebar) return;
                var btns = sidebar.querySelectorAll('button');
                var plHeader = null;
                var ps = sidebar.querySelectorAll('p');
                ps.forEach(function(p) {{
                    if (p.innerText.trim() === 'Playing Position') {{  plHeader = p; }}
                }} );
                var headerBottom = plHeader ? plHeader.getBoundingClientRect().bottom : 99999;
                btns.forEach(function(b) {{
                    var txt = b.innerText.trim();
                    if (!txt) return;
                    if (txt === "Reset All Filters" || txt === "All" || txt === "None") return;
                    var p = b.parentElement;
                    for (var i = 0; i < 3; i++) {{
                        if (p && p.tagName === 'DIV') {{
                            p.style.setProperty('display', 'flex', 'important');
                            p.style.setProperty('justify-content', 'center', 'important');
                            p.style.setProperty('flex-wrap', 'wrap', 'important');
                            p.style.setProperty('width', '100%', 'important');
                            p = p.parentElement;
                        }}
                    }}
                    if (b.getBoundingClientRect().top > headerBottom) {{
                        b.style.setProperty('width', '48px', 'important');
                        b.style.setProperty('min-width', '48px', 'important');
                        b.style.setProperty('max-width', '48px', 'important');
                        var stPills = b.closest('[data-testid="stPills"]');
                        if (stPills) {{
                            var wrapper = stPills.closest('.stElementContainer') || stPills.closest('[data-testid="stElementContainer"]');
                            if (wrapper && !wrapper.classList.contains('playing-pos-wrapper')) {{
                                wrapper.classList.add('playing-pos-wrapper');
                            }}
                        }}
                    }}  else {{
                        b.style.setProperty('width', '60px', 'important');
                        b.style.setProperty('min-width', '60px', 'important');
                        b.style.setProperty('max-width', '60px', 'important');
                    }}
                    var expectedOpacity = inactiveList.includes(txt) ? '0.3' : '';
                    if (b.style.opacity !== expectedOpacity) {{
                        b.style.opacity = expectedOpacity;
                    }}
                }} );
            }}  catch(e) {{ }}
        }}
        forceLayout();
        try {{
            var target = window.parent.document.querySelector('[data-testid="stSidebar"]') || window.parent.document.body;
            if (window.parent.__fplSidebarObs) {{
                try {{ window.parent.__fplSidebarObs.disconnect(); }} catch(e) {{ }}
            }}
            var rafPending = false;
            var obs = new MutationObserver(function() {{
                if (rafPending) return;
                rafPending = true;
                window.requestAnimationFrame(function() {{
                    rafPending = false;
                    forceLayout();
                }});
            }});
            obs.observe(target, {{ childList: true, subtree: true }});
            window.parent.__fplSidebarObs = obs;
        }} catch(e) {{ }}
    }} )();
    </script>
    """
    st.html(js, unsafe_allow_javascript=True)


auto_update_slider('f_cost_form',     'now_cost',            float)
auto_update_slider('f_matches_form',  'matches_played',      int)
auto_update_slider('f_rating_form',   'av_rating',           float, only_positive=True)
auto_update_slider('f_mins1y_form',   'min_played_1y',       float)
auto_update_slider('f_mins3y_form',   'min_played_3y',       float)
auto_update_slider('f_selected_form', 'selected_by_percent', float)
auto_update_slider('f_activity_form', 'transfer_activity_pct', float)
auto_update_slider('f_g1y_form',      'pct_goals_1y',        float)
auto_update_slider('f_xg1y_form',     'pct_xg_1y',           float)
auto_update_slider('f_a1y_form',      'pct_assists_1y',      float)
auto_update_slider('f_xa1y_form',     'pct_xa_1y',           float)
auto_update_slider('f_avail1y_form',  'pct_mins_avail_1y',   float)
auto_update_slider('f_bcc1y_form',    'pct_bcc_1y',          float)
auto_update_slider('f_g3y_form',      'pct_goals_3y',        float)
auto_update_slider('f_xg3y_form',     'pct_xg_3y',           float)
auto_update_slider('f_a3y_form',      'pct_assists_3y',      float)
auto_update_slider('f_xa3y_form',     'pct_xa_3y',           float)
auto_update_slider('f_avail3y_form',  'pct_mins_avail_3y',   float)
auto_update_slider('f_bcc3y_form',    'pct_bcc_3y',          float)


def _reset_form_filters():
    keep_keys = {"window_mode_form"}
    keys_to_delete = [k for k in st.session_state.keys() if '_form' in k and k not in keep_keys]
    for key in keys_to_delete:
        del st.session_state[key]
    st.session_state.pop("_persist_form_state", None)


if st.sidebar.button("Reset All Filters", width="stretch", type="primary"):
    _reset_form_filters()
    st.rerun()

search_name = st.sidebar.text_input("Search Player", placeholder="Enter name...", key="search_name_form")


avail_pos = set(get_available('pills_pos_form')['element_type'].unique())
filter_header("FPL Position", sorted_positions, "pos_form")
selected_positions = st.sidebar.pills(
    "FPL Position", options=sorted_positions, key="pills_pos_form",
    selection_mode="multi", label_visibility="collapsed"
)


f_cost = st.sidebar.slider(
    "FPL Price", GB['f_cost_form'][0], GB['f_cost_form'][1], step=0.1, format="%.1f", key="f_cost_form"
)


avail_teams = set(get_available('pills_teams_form')['team_short_name'].unique())
filter_header("Team", all_teams, "teams_form")
selected_teams = st.sidebar.pills(
    "Team", options=all_teams, key="pills_teams_form",
    selection_mode="multi", label_visibility="collapsed"
)


avail_pl = set(get_available('pills_pl_form')['Play Pos'].dropna().unique()) if 'Play Pos' in df.columns else set()
filter_header("Playing Position", all_pl_pos, "pl_pos_form")
selected_pl_pos = []

for idx, line in enumerate(pl_lines):
    available_in_line = [p for p in line if p in actual_pl_pos]
    if not available_in_line:
        continue
    line_key = f"pills_pl_line_form_{idx}"
    if line_key not in st.session_state:
        st.session_state[line_key] = [p for p in st.session_state.pills_pl_pos_form if p in available_in_line]

    line_res = st.sidebar.pills(
        label=f"pl_line_{idx}", options=available_in_line, key=line_key,
        selection_mode="multi", label_visibility="collapsed"
    )
    if line_res:
        selected_pl_pos.extend(line_res)

avail_df    = get_available(exclude_key=None)
avail_pos   = avail_df['element_type'].unique().tolist()   if 'element_type' in avail_df.columns   else []
avail_teams = avail_df['team_short_name'].unique().tolist() if 'team_short_name' in avail_df.columns else []
avail_pl    = avail_df['Play Pos'].dropna().unique().tolist() if 'Play Pos' in df.columns else []


all_inactive = []
all_inactive.extend([p for p in sorted_positions if p not in avail_pos])
all_inactive.extend([t for t in all_teams if t not in avail_teams])
all_inactive.extend([p for p in all_pl_pos if p not in avail_pl])

inject_sidebar_layout(all_inactive)


with st.sidebar.expander("Performance Stats", expanded=False):
    f_matches = st.slider("Matches", GB['f_matches_form'][0], GB['f_matches_form'][1], step=1, key="f_matches_form")
    f_mins1y  = st.slider("Mins 1y",  GB['f_mins1y_form'][0],  GB['f_mins1y_form'][1],  step=50.0, key="f_mins1y_form")
    f_mins3y  = st.slider("Mins 3y",  GB['f_mins3y_form'][0],  GB['f_mins3y_form'][1],  step=100.0, key="f_mins3y_form")


with st.sidebar.expander("Market & Popularity", expanded=False):
    f_selected = st.slider("Selected %",        GB['f_selected_form'][0], GB['f_selected_form'][1], step=0.1, key="f_selected_form")
    f_activity = st.slider("Transfer Activity", GB['f_activity_form'][0], GB['f_activity_form'][1], step=1.0, format="%d%%", key="f_activity_form")


with st.sidebar.expander("1-Year Percentages", expanded=True):
    f_g1y     = st.slider("G 1y %",     GB['f_g1y_form'][0],     GB['f_g1y_form'][1],     step=0.5, format="%.1f%%", key="f_g1y_form")
    f_xg1y    = st.slider("xG 1y %",    GB['f_xg1y_form'][0],    GB['f_xg1y_form'][1],    step=0.5, format="%.1f%%", key="f_xg1y_form")
    f_a1y     = st.slider("A 1y %",     GB['f_a1y_form'][0],     GB['f_a1y_form'][1],     step=0.5, format="%.1f%%", key="f_a1y_form")
    f_xa1y    = st.slider("xA 1y %",    GB['f_xa1y_form'][0],    GB['f_xa1y_form'][1],    step=0.5, format="%.1f%%", key="f_xa1y_form")
    f_avail1y = st.slider("Avail 1y %", GB['f_avail1y_form'][0], GB['f_avail1y_form'][1], step=0.5, format="%.1f%%", key="f_avail1y_form")
    f_bcc1y   = st.slider("BCC 1y %",   GB['f_bcc1y_form'][0],   GB['f_bcc1y_form'][1],   step=0.5, format="%.1f%%", key="f_bcc1y_form")


with st.sidebar.expander("3-Year Percentages", expanded=False):
    f_g3y     = st.slider("G 3y %",     GB['f_g3y_form'][0],     GB['f_g3y_form'][1],     step=0.5, format="%.1f%%", key="f_g3y_form")
    f_xg3y    = st.slider("xG 3y %",    GB['f_xg3y_form'][0],    GB['f_xg3y_form'][1],    step=0.5, format="%.1f%%", key="f_xg3y_form")
    f_a3y     = st.slider("A 3y %",     GB['f_a3y_form'][0],     GB['f_a3y_form'][1],     step=0.5, format="%.1f%%", key="f_a3y_form")
    f_xa3y    = st.slider("xA 3y %",    GB['f_xa3y_form'][0],    GB['f_xa3y_form'][1],    step=0.5, format="%.1f%%", key="f_xa3y_form")
    f_avail3y = st.slider("Avail 3y %", GB['f_avail3y_form'][0], GB['f_avail3y_form'][1], step=0.5, format="%.1f%%", key="f_avail3y_form")
    f_bcc3y   = st.slider("BCC 3y %",   GB['f_bcc3y_form'][0],   GB['f_bcc3y_form'][1],   step=0.5, format="%.1f%%", key="f_bcc3y_form")


if selected_pl_pos and len(selected_pl_pos) == len(all_pl_pos):
    play_pos_mask = df['Play Pos'].isin(selected_pl_pos) | df['Play Pos'].isna()
else:
    play_pos_mask = df['Play Pos'].isin(selected_pl_pos if selected_pl_pos else [])

mask = (
    df['element_type'].isin(selected_positions if selected_positions else []) &
    df['team_short_name'].isin(selected_teams  if selected_teams  else []) &
    play_pos_mask &
    (df['full_name'].str.contains(search_name, case=False, na=False))
)

filter_vars = [
    ('matches_played',        f_matches,  GB['f_matches_form']),
    ('min_played_1y',         f_mins1y,   GB['f_mins1y_form']),
    ('min_played_3y',         f_mins3y,   GB['f_mins3y_form']),
    ('now_cost',              f_cost,     GB['f_cost_form']),
    ('selected_by_percent',   f_selected, GB['f_selected_form']),
    ('transfer_activity_pct', f_activity, GB['f_activity_form']),
    ('pct_goals_1y',          f_g1y,      GB['f_g1y_form']),
    ('pct_xg_1y',             f_xg1y,     GB['f_xg1y_form']),
    ('pct_assists_1y',        f_a1y,      GB['f_a1y_form']),
    ('pct_xa_1y',             f_xa1y,     GB['f_xa1y_form']),
    ('pct_mins_avail_1y',     f_avail1y,  GB['f_avail1y_form']),
    ('pct_bcc_1y',            f_bcc1y,    GB['f_bcc1y_form']),
    ('pct_goals_3y',          f_g3y,      GB['f_g3y_form']),
    ('pct_xg_3y',             f_xg3y,     GB['f_xg3y_form']),
    ('pct_assists_3y',        f_a3y,      GB['f_a3y_form']),
    ('pct_xa_3y',             f_xa3y,     GB['f_xa3y_form']),
    ('pct_mins_avail_3y',     f_avail3y,  GB['f_avail3y_form']),
    ('pct_bcc_3y',            f_bcc3y,    GB['f_bcc3y_form']),
]

for col_name, val, limit in filter_vars:
    if col_name in df.columns:
        lo_chg = val[0] > limit[0] + 1e-4
        hi_chg = val[1] < limit[1] - 1e-4
        if lo_chg and hi_chg:
            mask &= (df[col_name] >= val[0]) & (df[col_name] <= val[1])
        elif lo_chg:
            mask &= (df[col_name] >= val[0])
        elif hi_chg:
            mask &= (df[col_name] <= val[1]) | df[col_name].isna()

filtered_df = df[mask].copy()
if "Play Pos" in filtered_df.columns:
    filtered_df["Play Pos"] = filtered_df["Play Pos"].fillna("—").replace("", "—")
sort_cols = [c for c in ['now_cost'] if c in filtered_df.columns]
if sort_cols:
    filtered_df = filtered_df.sort_values(by=sort_cols, ascending=[False] * len(sort_cols))


_pill_txt = f"{len(filtered_df)} / {len(df)} players" if len(filtered_df) < len(df) else f"{len(df)} players"
_upd_html = f'<div class="fpl-upd-meta">Updated: <b>{_updated_str}</b></div>' if _updated_str else ""
st.markdown(
    f"""
    <div class="fpl-unified-nav">
      <div class="fpl-nav-left">
        <span class="fpl-pl-emblem" style="-webkit-mask-image:url('{PL_ICON_URI}');mask-image:url('{PL_ICON_URI}');"></span>
        <span class="fpl-nav-title">FPL Players Form</span>
        <span class="fpl-nav-pill tabular">{_pill_txt}</span>
      </div>
      {_upd_html}
    </div>
    """,
    unsafe_allow_html=True,
)

# Compact main-area window toggle + active filters summary + quick reset
_ctrl_c1, _ctrl_c2, _ctrl_c3 = st.columns([1.35, 3.25, 0.9], vertical_alignment="center")
with _ctrl_c1:
    _win_sel = st.segmented_control(
        "Window",
        options=["1Y", "3Y", "Both"],
        default="1Y",
        key="window_mode_form",
        label_visibility="collapsed",
    ) or "1Y"

_active_chips = []
if search_name and search_name.strip():
    _active_chips.append(f'Search: "{search_name.strip()}"')
if selected_positions and len(selected_positions) < len(sorted_positions):
    _active_chips.append("Pos: " + ", ".join(selected_positions))
elif not selected_positions:
    _active_chips.append("Pos: none")
if selected_teams and len(selected_teams) < len(all_teams):
    _teams_lbl = ", ".join(selected_teams[:4]) + (f" +{len(selected_teams)-4}" if len(selected_teams) > 4 else "")
    _active_chips.append("Team: " + _teams_lbl)
elif not selected_teams:
    _active_chips.append("Team: none")
if selected_pl_pos and len(selected_pl_pos) < len(all_pl_pos):
    _pl_lbl = ", ".join(selected_pl_pos[:4]) + (f" +{len(selected_pl_pos)-4}" if len(selected_pl_pos) > 4 else "")
    _active_chips.append("Pl Pos: " + _pl_lbl)

_slider_labels = {
    'matches_played': 'Matches',
    'min_played_1y': 'Mins 1y',
    'min_played_3y': 'Mins 3y',
    'now_cost': 'Price',
    'selected_by_percent': 'Sel %',
    'transfer_activity_pct': 'Activity %',
    'pct_goals_1y': 'G 1y%',
    'pct_xg_1y': 'xG 1y%',
    'pct_assists_1y': 'A 1y%',
    'pct_xa_1y': 'xA 1y%',
    'pct_mins_avail_1y': 'Avail 1y%',
    'pct_bcc_1y': 'BCC 1y%',
    'pct_goals_3y': 'G 3y%',
    'pct_xg_3y': 'xG 3y%',
    'pct_assists_3y': 'A 3y%',
    'pct_xa_3y': 'xA 3y%',
    'pct_mins_avail_3y': 'Avail 3y%',
    'pct_bcc_3y': 'BCC 3y%',
}
for _cn, _val, _lim in filter_vars:
    _lo_chg = _val[0] > _lim[0] + 1e-4
    _hi_chg = _val[1] < _lim[1] - 1e-4
    if _lo_chg or _hi_chg:
        _lbl = _slider_labels.get(_cn, _cn)
        _fmt_v = (lambda x: f"{int(round(x))}") if _cn in ('matches_played', 'min_played_1y', 'min_played_3y', 'transfer_activity_pct') else (lambda x: f"{x:.1f}")
        if _lo_chg and _hi_chg:
            _active_chips.append(f"{_lbl}: {_fmt_v(_val[0])}–{_fmt_v(_val[1])}")
        elif _lo_chg:
            _active_chips.append(f"{_lbl} ≥{_fmt_v(_val[0])}")
        else:
            _active_chips.append(f"{_lbl} ≤{_fmt_v(_val[1])}")

with _ctrl_c2:
    if _active_chips:
        st.caption("Active filters: " + " · ".join(_active_chips))
    else:
        st.caption("Showing all players (no active filters)")

with _ctrl_c3:
    if _active_chips:
        if st.button("Reset filters", key="btn_reset_inline_form", type="secondary", width="stretch"):
            _reset_form_filters()
            st.rerun()

base_cols = [
    "full_name", "team_short_name", "element_type", "now_cost", "selected_by_percent",
    "scoring_potential", "creative_potential", "defensive_potential", "nxP_90",
    "Play Pos", "Age",
]
cols_1y = [
    "min_played_1y", "pct_mins_avail_1y", "pct_goals_1y", "pct_xg_1y", "pct_xgot_1y",
    "pct_assists_1y", "pct_xa_1y", "pct_clearances_1y", "pct_blocks_1y",
    "pct_interceptions_1y", "pct_tackles_1y", "pct_recoveries_1y",
]
cols_3y = [
    "min_played_3y", "pct_mins_avail_3y", "pct_goals_3y", "pct_xg_3y", "pct_xgot_3y",
    "pct_assists_3y", "pct_xa_3y", "pct_clearances_3y", "pct_blocks_3y",
    "pct_interceptions_3y", "pct_tackles_3y", "pct_recoveries_3y",
]
if _win_sel == "1Y":
    display_columns = base_cols + cols_1y
elif _win_sel == "3Y":
    display_columns = base_cols + cols_3y
else:
    display_columns = base_cols + cols_1y + cols_3y

existing_cols = [c for c in display_columns if c in filtered_df.columns]

def soft_gradient(s, cmap_name='Blues', alpha=0.25, max_cap=None, reverse=False):
    if s.empty:
        return ['' for _ in s]
    s_min, s_max = s.min(), s.max()
    if max_cap is not None and not pd.isna(s_max):
        s_max = min(s_max, max_cap)
    if pd.isna(s_min) or pd.isna(s_max) or s_min >= s_max:
        return ['' for _ in s]

    cmap = plt.get_cmap(cmap_name)
    norm = mcolors.Normalize(vmin=s_min, vmax=s_max)

    styles = []
    for val in s:
        if pd.isna(val):
            styles.append('')
        else:
            val_clamped = min(val, s_max) if max_cap is not None else val
            norm_val = norm(val_clamped)
            if reverse:
                norm_val = 1.0 - norm_val
            r, g, b, _ = cmap(norm_val)
            styles.append(f'background-color: rgba({int(r*255)}, {int(g*255)}, {int(b*255)}, {alpha})')
    return styles


def soft_blue_gradient(s, min_alpha=0.05, max_alpha=0.36, max_cap=None):
    if s.empty:
        return ['' for _ in s]
    s_min, s_max = s.min(), s.max()
    if max_cap is not None and not pd.isna(s_max):
        s_max = min(s_max, max_cap)
    if pd.isna(s_min) or pd.isna(s_max) or s_min >= s_max:
        return ['' for _ in s]

    styles = []
    for val in s:
        if pd.isna(val):
            styles.append('')
        else:
            val_clamped = min(val, s_max)
            norm_val = (val_clamped - s_min) / (s_max - s_min)
            r = int(60  + norm_val * (0   - 60))
            g = int(130 + norm_val * (180 - 130))
            b = int(200 + norm_val * (255 - 200))
            alpha = min_alpha + norm_val * (max_alpha - min_alpha)
            styles.append(f'background-color: rgba({r}, {g}, {b}, {alpha:.2f})')
    return styles


def soft_green_gradient(s, min_alpha=0.05, max_alpha=0.36, max_cap=None):
    if s.empty:
        return ['' for _ in s]
    s_min, s_max = s.min(), s.max()
    if max_cap is not None and not pd.isna(s_max):
        s_max = min(s_max, max_cap)
    if pd.isna(s_min) or pd.isna(s_max) or s_min >= s_max:
        return ['' for _ in s]

    styles = []
    for val in s:
        if pd.isna(val):
            styles.append('')
        else:
            val_clamped = min(val, s_max)
            norm_val = (val_clamped - s_min) / (s_max - s_min)
            r = int(45  + norm_val * (15  - 45))
            g = int(185 + norm_val * (215 - 185))
            b = int(65  + norm_val * (55  - 65))
            alpha = min_alpha + norm_val * (max_alpha - min_alpha)
            styles.append(f'background-color: rgba({r}, {g}, {b}, {alpha:.2f})')
    return styles


def soft_teal_gradient(s, min_alpha=0.05, max_alpha=0.30, power=1.0, max_cap=None):
    if s.empty:
        return ['' for _ in s]
    s_min, s_max = s.min(), s.max()
    if max_cap is not None and not pd.isna(s_max):
        s_max = min(s_max, max_cap)
    if pd.isna(s_min) or pd.isna(s_max) or s_min >= s_max:
        return ['' for _ in s]

    styles = []
    for val in s:
        if pd.isna(val):
            styles.append('')
        else:
            val_clamped = min(val, s_max)
            norm_val = max(0.0, (val_clamped - s_min) / (s_max - s_min))
            norm_power = norm_val ** power
            r = int(20  + norm_power * (13  - 20))
            g = int(165 + norm_power * (148 - 165))
            b = int(160 + norm_power * (136 - 160))
            alpha = min_alpha + norm_power * (max_alpha - min_alpha)
            styles.append(f'background-color: rgba({r}, {g}, {b}, {alpha:.2f})')
    return styles


styled_df = filtered_df[existing_cols].style\
    .apply(soft_teal_gradient, subset=[c for c in ['pct_mins_avail_1y', 'pct_mins_avail_3y'] if c in existing_cols])\
    .apply(soft_green_gradient, subset=[c for c in ['scoring_potential', 'creative_potential', 'nxP_90', 'pct_goals_1y', 'pct_xg_1y', 'pct_xgot_1y', 'pct_assists_1y', 'pct_xa_1y', 'pct_goals_3y', 'pct_xg_3y', 'pct_xgot_3y', 'pct_assists_3y', 'pct_xa_3y'] if c in existing_cols])\
    .apply(soft_blue_gradient, subset=[c for c in ['defensive_potential', 'pct_clearances_1y', 'pct_blocks_1y', 'pct_interceptions_1y', 'pct_tackles_1y', 'pct_recoveries_1y', 'pct_clearances_3y', 'pct_blocks_3y', 'pct_interceptions_3y', 'pct_tackles_3y', 'pct_recoveries_3y'] if c in existing_cols])

base_widths = {}
for col in existing_cols:
    if not filtered_df.empty and col in filtered_df.columns:
        val_series = filtered_df[col].dropna().astype(str)
        max_val_len = int(val_series.str.len().max()) if not val_series.empty else 1
    else:
        max_val_len = 1

    bw = max_val_len * 7
    if col == "full_name":
        bw = min(bw, 140)
    else:
        bw = min(bw, 48)
    base_widths[col] = max(bw, 12)

inv_weights = {col: 1.0 / (w ** 0.5) for col, w in base_widths.items()}
sum_inv_weights = sum(inv_weights.values())
TOTAL_PADDING_BUDGET = 420 if _win_sel in ("1Y", "3Y") else 650

smart_column_config = {}
format_map = {
    "full_name":              ("TextColumn",   None,        "Player",   "left",   "Player full name"),
    "Age":                    ("NumberColumn", "%d",        "Age",      "right",  "Player age"),
    "element_type":           ("TextColumn",   None,        "Pos",      "center", "FPL position (GK / DEF / MID / FW)"),
    "Play Pos":               ("TextColumn",   None,        "Pl Pos",   "left",   "Primary tactical playing position"),
    "team_short_name":        ("TextColumn",   None,        "Team",     "center", "Premier League club"),
    "now_cost":               ("NumberColumn", "£%.1fm",    "Price",    "right",  "Current FPL price (£m)"),
    "selected_by_percent":    ("NumberColumn", "%.1f%%",    "Sel %",    "right",  "Overall FPL ownership (%)"),
    "scoring_potential":      ("NumberColumn", "%.1f",      "SP",       "right",  "Weighted 1y/3y scoring potential index (higher = stronger goal threat)"),
    "creative_potential":     ("NumberColumn", "%.1f",      "CP",       "right",  "Weighted 1y/3y creative potential index (higher = stronger assist threat)"),
    "defensive_potential":    ("NumberColumn", "%.1f",      "DCP",      "right",  "Probability (%) of reaching FPL defensive contribution bonus threshold"),
    "nxP_90":                 ("NumberColumn", "%.2f",      "nxP/90",   "right",  "Non-penalty expected FPL points per 90 mins (can be negative when card/conceded penalties exceed returns)"),
    "min_played_1y":          ("NumberColumn", "localized", "Mins 1y",  "right",  "League minutes played over the last 1 year"),
    "pct_mins_avail_1y":      ("NumberColumn", "%.1f%%",    "Avail 1y", "right",  "% of available club league minutes played over last 1y"),
    "pct_goals_1y":           ("NumberColumn", "%.1f%%",    "G 1y",     "right",  "Player's % share of team's total goals over last 1y (not a percentile rank)"),
    "pct_xg_1y":              ("NumberColumn", "%.1f%%",    "xG 1y",    "right",  "Player's % share of team's total xG over last 1y (not a percentile rank)"),
    "pct_xgot_1y":            ("NumberColumn", "%.1f%%",    "xGOT 1y",  "right",  "Player's % share of team's total xGOT over last 1y (not a percentile rank)"),
    "pct_assists_1y":         ("NumberColumn", "%.1f%%",    "A 1y",     "right",  "Player's % share of team's total assists over last 1y (not a percentile rank)"),
    "pct_xa_1y":              ("NumberColumn", "%.1f%%",    "xA 1y",    "right",  "Player's % share of team's total xA over last 1y (not a percentile rank)"),
    "pct_clearances_1y":      ("NumberColumn", "%.1f%%",    "Clr 1y",   "right",  "Player's % share of team's total clearances over last 1y (not a percentile rank)"),
    "pct_blocks_1y":          ("NumberColumn", "%.1f%%",    "Blk 1y",   "right",  "Player's % share of team's total blocks over last 1y (not a percentile rank)"),
    "pct_interceptions_1y":   ("NumberColumn", "%.1f%%",    "Int 1y",   "right",  "Player's % share of team's total interceptions over last 1y (not a percentile rank)"),
    "pct_tackles_1y":         ("NumberColumn", "%.1f%%",    "Tck 1y",   "right",  "Player's % share of team's total tackles over last 1y (not a percentile rank)"),
    "pct_recoveries_1y":      ("NumberColumn", "%.1f%%",    "Rec 1y",   "right",  "Player's % share of team's total recoveries over last 1y (not a percentile rank)"),
    "min_played_3y":          ("NumberColumn", "localized", "Mins 3y",  "right",  "League minutes played over the last 3 years"),
    "pct_mins_avail_3y":      ("NumberColumn", "%.1f%%",    "Avail 3y", "right",  "% of available club league minutes played over last 3y"),
    "pct_goals_3y":           ("NumberColumn", "%.1f%%",    "G 3y",     "right",  "Player's % share of team's total goals over last 3y (not a percentile rank)"),
    "pct_xg_3y":              ("NumberColumn", "%.1f%%",    "xG 3y",    "right",  "Player's % share of team's total xG over last 3y (not a percentile rank)"),
    "pct_xgot_3y":            ("NumberColumn", "%.1f%%",    "xGOT 3y",  "right",  "Player's % share of team's total xGOT over last 3y (not a percentile rank)"),
    "pct_assists_3y":         ("NumberColumn", "%.1f%%",    "A 3y",     "right",  "Player's % share of team's total assists over last 3y (not a percentile rank)"),
    "pct_xa_3y":              ("NumberColumn", "%.1f%%",    "xA 3y",    "right",  "Player's % share of team's total xA over last 3y (not a percentile rank)"),
    "pct_clearances_3y":      ("NumberColumn", "%.1f%%",    "Clr 3y",   "right",  "Player's % share of team's total clearances over last 3y (not a percentile rank)"),
    "pct_blocks_3y":          ("NumberColumn", "%.1f%%",    "Blk 3y",   "right",  "Player's % share of team's total blocks over last 3y (not a percentile rank)"),
    "pct_interceptions_3y":   ("NumberColumn", "%.1f%%",    "Int 3y",   "right",  "Player's % share of team's total interceptions over last 3y (not a percentile rank)"),
    "pct_tackles_3y":         ("NumberColumn", "%.1f%%",    "Tck 3y",   "right",  "Player's % share of team's total tackles over last 3y (not a percentile rank)"),
    "pct_recoveries_3y":      ("NumberColumn", "%.1f%%",    "Rec 3y",   "right",  "Player's % share of team's total recoveries over last 3y (not a percentile rank)"),
}

for col in existing_cols:
    bw = base_widths[col]
    bonus = (inv_weights[col] / sum_inv_weights) * TOTAL_PADDING_BUDGET
    calc_w = int(round(bw + bonus))

    if col == "full_name":
        calc_w = max(calc_w, 140)
    else:
        calc_w = max(calc_w, 52)

    col_type, col_fmt, col_label, col_align, col_help = format_map.get(col, ("Column", None, col, "left", ""))

    kwargs = {"label": col_label, "width": calc_w}
    if col == "full_name":
        kwargs["pinned"] = True
    if col_fmt:
        kwargs["format"] = col_fmt
    if col_help:
        kwargs["help"] = col_help
    if col_type in ("NumberColumn", "TextColumn") and col_align:
        kwargs["alignment"] = col_align

    if col_type == "NumberColumn":
        smart_column_config[col] = st.column_config.NumberColumn(**kwargs)
    elif col_type == "TextColumn":
        smart_column_config[col] = st.column_config.TextColumn(**kwargs)
    else:
        smart_column_config[col] = st.column_config.Column(**kwargs)

if filtered_df.empty:
    st.info("No FPL players match the current filters. Try widening your filter ranges or clicking Reset All Filters.")
else:
    st.dataframe(
        styled_df,
        width="stretch",
        hide_index=True,
        height=min(640, max(180, 42 + len(filtered_df) * 35)),
        column_config=smart_column_config
    )

# Mirror current filter values into a non-widget key so they survive multipage navigation
_snap_form = {
    "pills_teams_form": list(selected_teams or []),
    "pills_pos_form": list(selected_positions or []),
    "pills_pl_pos_form": list(selected_pl_pos or []),
    "search_name_form": str(search_name or ""),
    "window_mode_form": _win_sel,
}
for _i in range(len(pl_lines)):
    _lk = f"pills_pl_line_form_{_i}"
    if _lk in st.session_state:
        _snap_form[_lk] = list(st.session_state[_lk] or [])
for _sk in GB.keys():
    if _sk in st.session_state:
        _snap_form[_sk] = tuple(st.session_state[_sk])
st.session_state["_persist_form_state"] = _snap_form
