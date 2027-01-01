import json
import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="UCL Players Stats",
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
    api_read_parquet,
    format_ts_user,
    inject_tz_cookie_sync,
    load_shared_ucl_metadata,
    load_shared_ucl_players_df,
    render_api_error,
    render_data_health_banner,
)
inject_sidebar_icons()

UEFA_ICON_URI = f"data:image/png;base64,{sidebar_icons._UEFA_MASK_B64}"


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
        .fpl-nav-left { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
        .fpl-pl-emblem {
            width: 24px; height: 24px; display: inline-block;
            background-color: var(--tr-text);
            -webkit-mask-size: contain; mask-size: contain;
            -webkit-mask-repeat: no-repeat; mask-repeat: no-repeat;
            -webkit-mask-position: center; mask-position: center;
            flex-shrink: 0;
        }
        .fpl-nav-title { font-size: 16.5px; font-weight: 800; letter-spacing: -0.02em; color: var(--tr-text); line-height: 1.2; white-space: nowrap; }
        .fpl-nav-pill {
            font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 999px;
            background: var(--tr-card-2); border: 1px solid var(--tr-border);
            color: var(--tr-muted); line-height: 1.3; white-space: nowrap;
        }
        .fpl-upd-meta { font-size: 11.5px; color: var(--tr-muted); font-weight: 600; white-space: nowrap; }
        .fpl-upd-meta b { color: var(--tr-text); font-weight: 700; }
        @media (max-width: 640px) {
            .fpl-unified-nav { padding: 7px 10px; gap: 6px 8px; min-height: 36px; margin-bottom: 6px; }
            .fpl-pl-emblem { width: 20px; height: 20px; }
            .fpl-nav-title { font-size: 14.2px; }
            .fpl-nav-pill { font-size: 10px; padding: 1.5px 7px; }
            .fpl-upd-meta { font-size: 10.5px; }
        }

        [data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
            gap: 0.4rem !important;
        }

        [data-testid="stSidebar"] button[kind="primary"] {
            width: 100% !important; max-width: none !important;
        }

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


def load_data():
    df = load_shared_ucl_players_df().copy()
    for col in ['Top 1K', 'Top 5K', 'Captain']:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0.0)
        else:
            df[col] = 0.0
    for c in ['injury_name', 'expected_return']:
        if c in df.columns:
            df[c] = df[c].fillna("").astype(str).replace({'None': '', 'nan': '', 'NaN': ''})
    if 'In 24' in df.columns and 'Out 24' in df.columns:
        df['Net 24'] = pd.to_numeric(df['In 24'], errors='coerce').fillna(0).astype(int) - pd.to_numeric(df['Out 24'], errors='coerce').fillna(0).astype(int)
    sort_cols = [c for c in ['Price', 'TM Value'] if c in df.columns]
    if sort_cols:
        df = df.sort_values(by=sort_cols, ascending=[False] * len(sort_cols))
    return df

try:
    df = load_data()
    ucl_meta = load_shared_ucl_metadata()
except Exception as e:
    render_api_error("UCL Players Stats", e)
    st.stop()

_raw_ucl_ts = str(ucl_meta.get("scraped_at") or ucl_meta.get("last_updated_players") or ucl_meta.get("last_updated") or "")
_ucl_upd_str = format_ts_user(_raw_ucl_ts, fmt="%a, %d %b %H:%M", include_tz=True) if _raw_ucl_ts else ""
render_data_health_banner(_raw_ucl_ts, sla_minutes=60, label="UCL data", data_empty=df.empty)
if df.empty:
    st.stop()

display_columns = [
    "Player", "Team", "Pos", "Pl Pos", "Price", "Selected", "Top 1K", "Top 5K",
    "Captain", "Mins", "G", "A", "PPM", "Value", "POTM", "In 24", "Out 24", "Net 24",
    "In", "Out", "injury_name", "expected_return", "Age", "Foot", "TM Value",
]

all_teams = sorted(df['Team'].dropna().unique().tolist())
pos_order = ['GK', 'DEF', 'MID', 'FW']
actual_pos = df['Pos'].dropna().unique().tolist()
sorted_positions = [p for p in pos_order if p in actual_pos] + sorted([p for p in actual_pos if p not in pos_order])

pl_lines = [
    ['GK'],
    ['RB', 'CB', 'LB'],
    ['RM', 'DM', 'CM', 'LM'],
    ['RW', 'AM', 'LW'],
    ['SS', 'CF']
]
defined_pl_pos = [item for sublist in pl_lines for item in sublist]
actual_pl_pos = df['Pl Pos'].dropna().unique().tolist()
others = sorted([p for p in actual_pl_pos if p not in defined_pl_pos])
if others:
    pl_lines.append(others)
all_pl_pos = [p for line in pl_lines for p in line if p in actual_pl_pos]

def _slider_bounds(min_val, max_val, default_span=1.0):
    mn = 0.0 if pd.isna(min_val) else float(min_val)
    mx = 0.0 if pd.isna(max_val) else float(max_val)
    if mn >= mx:
        mx = mn + default_span
    return (mn, mx)

GB = {
    'f_cost':     _slider_bounds(df['Price'].min(),    df['Price'].max(), 1.0),
    'f_mins':     (int(df['Mins'].min() if not pd.isna(df['Mins'].min()) else 0), max(int(df['Mins'].max() if not pd.isna(df['Mins'].max()) else 1), int(df['Mins'].min() if not pd.isna(df['Mins'].min()) else 0) + 1)),
    'f_selected': _slider_bounds(df['Selected'].min(), df['Selected'].max(), 1.0),
    'f_ppm':      _slider_bounds(df['PPM'].min(),      df['PPM'].max(), 1.0),
}

DEFAULTS = {
    'f_cost':     GB['f_cost'],
    'f_mins':     GB['f_mins'],
    'f_selected': GB['f_selected'],
    'f_ppm':      GB['f_ppm'],
}

# Restore non-widget mirror after multipage navigation (Streamlit drops widget keys on page switch)
_saved_ucl = st.session_state.get("_persist_ucl_state")
if isinstance(_saved_ucl, dict):
    for _pk, _opts in [
        ("pills_teams", all_teams),
        ("pills_pos", sorted_positions),
        ("pills_pl_pos", all_pl_pos),
    ]:
        if _pk not in st.session_state and _pk in _saved_ucl and isinstance(_saved_ucl[_pk], list):
            st.session_state[_pk] = [v for v in _saved_ucl[_pk] if v in _opts]
    for _i, _line in enumerate(pl_lines):
        _lk = f"pills_pl_line_{_i}"
        _avail_l = [p for p in _line if p in actual_pl_pos]
        if _lk not in st.session_state and _lk in _saved_ucl and isinstance(_saved_ucl[_lk], list):
            st.session_state[_lk] = [v for v in _saved_ucl[_lk] if v in _avail_l]
    if "search_name" not in st.session_state and isinstance(_saved_ucl.get("search_name"), str):
        st.session_state["search_name"] = _saved_ucl["search_name"]
    for _sk, (_gmin, _gmax) in GB.items():
        if _sk not in st.session_state and _sk in _saved_ucl:
            _sv = _saved_ucl[_sk]
            if isinstance(_sv, (tuple, list)) and len(_sv) == 2:
                try:
                    _lo = max(float(_gmin), min(float(_gmax), float(_sv[0])))
                    _hi = max(float(_gmin), min(float(_gmax), float(_sv[1])))
                    if _lo < _hi:
                        _cast = int if isinstance(_gmin, int) and isinstance(_gmax, int) else float
                        st.session_state[_sk] = (_cast(_lo), _cast(_hi))
                except (TypeError, ValueError):
                    pass

if 'pills_teams'  not in st.session_state: st.session_state.pills_teams  = all_teams
if 'pills_pos'    not in st.session_state: st.session_state.pills_pos    = sorted_positions
if 'pills_pl_pos' not in st.session_state: st.session_state.pills_pl_pos = all_pl_pos

def _pills_snapshot():
    snap = {
        'pos':    tuple(sorted(st.session_state.get('pills_pos',   sorted_positions) or [])),
        'teams':  tuple(sorted(st.session_state.get('pills_teams', all_teams) or [])),
        'search': st.session_state.get('search_name', ''),
    }
    for i, line in enumerate(pl_lines):
        avail = [p for p in line if p in actual_pl_pos]
        snap[f'pl_{i}'] = tuple(sorted(st.session_state.get(f'pills_pl_line_{i}', avail)))
    return snap

def _safe_range(key, default):
    val = st.session_state.get(key, default)
    if isinstance(val, (tuple, list)) and len(val) == 2:
        if val[0] < val[1]:
            return val
    return default

def get_available(exclude_key=None):
    cv_pos      = st.session_state.get('pills_pos',   sorted_positions) or []
    cv_teams    = st.session_state.get('pills_teams', all_teams) or []
    cv_cost     = _safe_range('f_cost',     DEFAULTS['f_cost'])
    cv_mins     = _safe_range('f_mins',     DEFAULTS['f_mins'])
    cv_selected = _safe_range('f_selected', DEFAULTS['f_selected'])
    cv_ppm      = _safe_range('f_ppm',      DEFAULTS['f_ppm'])
    cv_search   = st.session_state.get('search_name', '')

    cv_pl_pos = []
    for i, line in enumerate(pl_lines):
        avail = [p for p in line if p in actual_pl_pos]
        cv_pl_pos.extend(st.session_state.get(f'pills_pl_line_{i}', avail))

    mask = pd.Series([True] * len(df), index=df.index)
    if exclude_key != 'pills_pos':   mask &= df['Pos'].isin(cv_pos)
    if exclude_key != 'pills_teams': mask &= df['Team'].isin(cv_teams)
    if exclude_key != 'pills_pl':
        if cv_pl_pos:
            if len(cv_pl_pos) == len(all_pl_pos):
                mask &= (df['Pl Pos'].isin(cv_pl_pos) | df['Pl Pos'].isna())
            else:
                mask &= df['Pl Pos'].isin(cv_pl_pos)
    if exclude_key != 'f_cost':
        mask &= (df['Price'] >= cv_cost[0]) & (df['Price'] <= cv_cost[1])
    if exclude_key != 'f_mins':
        mask &= (df['Mins'] >= cv_mins[0]) & (df['Mins'] <= cv_mins[1])
    if exclude_key != 'f_selected':
        mask &= (df['Selected'] >= cv_selected[0]) & (df['Selected'] <= cv_selected[1])
    if exclude_key != 'f_ppm':
        mask &= (df['PPM'] >= cv_ppm[0]) & (df['PPM'] <= cv_ppm[1])
    if exclude_key != 'search':
        mask &= df['Player'].str.contains(cv_search, case=False, na=False, regex=False)
    return df[mask]

def get_base_df(exclude_key=None):
    cv_pos    = st.session_state.get('pills_pos',   sorted_positions) or []
    cv_teams  = st.session_state.get('pills_teams', all_teams) or []
    cv_search = st.session_state.get('search_name', '')

    cv_pl_pos = []
    for i, line in enumerate(pl_lines):
        avail = [p for p in line if p in actual_pl_pos]
        cv_pl_pos.extend(st.session_state.get(f'pills_pl_line_{i}', avail))

    mask = (
        df['Pos'].isin(cv_pos) &
        df['Team'].isin(cv_teams) &
        df['Player'].str.contains(cv_search, case=False, na=False, regex=False)
    )
    if cv_pl_pos:
        if len(cv_pl_pos) == len(all_pl_pos):
            mask &= (df['Pl Pos'].isin(cv_pl_pos) | df['Pl Pos'].isna())
        else:
            mask &= df['Pl Pos'].isin(cv_pl_pos)

    return df[mask]

def auto_update_slider(key, col, cast=float):
    hash_key = f'_hash_{key}'
    current_hash = str(_pills_snapshot())
    prev_hash = st.session_state.get(hash_key)

    if prev_hash == current_hash and key in st.session_state:
        return

    series = get_base_df(key)[col].dropna()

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
        if key_prefix == "pl_pos":
            for i, line in enumerate(pl_lines):
                st.session_state[f"pills_pl_line_{i}"] = [p for p in options if p in line]
        st.rerun()
    if cols[2].button("None", key=f"btn_none_{key_prefix}", width="stretch"):
        st.session_state[f"pills_{key_prefix}"] = []
        if key_prefix == "pl_pos":
            for i, line in enumerate(pl_lines):
                st.session_state[f"pills_pl_line_{i}"] = []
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

auto_update_slider('f_cost',     'Price',    float)
auto_update_slider('f_mins',     'Mins',     int)
auto_update_slider('f_selected', 'Selected', float)
auto_update_slider('f_ppm',      'PPM',      float)

def _reset_ucl_filters():
    _ucl_reset_keys = {
        "pills_teams", "pills_pos", "pills_pl_pos",
        "f_cost", "f_mins", "f_selected", "f_ppm", "search_name",
    }
    for key in list(st.session_state.keys()):
        if key in _ucl_reset_keys or key.startswith(("pills_pl_line_", "_hash_f_")):
            del st.session_state[key]
    st.session_state.pop("_persist_ucl_state", None)


if st.sidebar.button("Reset All Filters", width="stretch", type="primary"):
    _reset_ucl_filters()
    st.rerun()

search_name = st.sidebar.text_input("Search Player", placeholder="Enter name...", key="search_name")

avail_pos = set(get_available('pills_pos')['Pos'].dropna().unique())
filter_header("UCL Position", sorted_positions, "pos")
selected_positions = st.sidebar.pills(
    "UCL Position", options=sorted_positions, key="pills_pos",
    selection_mode="multi", label_visibility="collapsed"
)

f_cost = st.sidebar.slider(
    "UCL Price", GB['f_cost'][0], GB['f_cost'][1], step=0.1, format="%.1f", key="f_cost"
)

avail_teams = set(get_available('pills_teams')['Team'].dropna().unique())
filter_header("Team", all_teams, "teams")
selected_teams = st.sidebar.pills(
    "Team", options=all_teams, key="pills_teams",
    selection_mode="multi", label_visibility="collapsed"
)

avail_pl = set(get_available('pills_pl')['Pl Pos'].dropna().unique())
filter_header("Playing Position", all_pl_pos, "pl_pos")
selected_pl_pos = []

for idx, line in enumerate(pl_lines):
    available_in_line = [p for p in line if p in actual_pl_pos]
    if not available_in_line:
        continue
    line_key = f"pills_pl_line_{idx}"
    if line_key not in st.session_state:
        st.session_state[line_key] = [p for p in st.session_state.pills_pl_pos if p in available_in_line]

    line_res = st.sidebar.pills(
        label=f"pl_line_{idx}", options=available_in_line, key=line_key,
        selection_mode="multi", label_visibility="collapsed"
    )
    if line_res:
        selected_pl_pos.extend(line_res)

f_mins = st.sidebar.slider(
    "Minutes played", GB['f_mins'][0], GB['f_mins'][1], step=1, key="f_mins"
)

f_selected = st.sidebar.slider(
    "Selected %", GB['f_selected'][0], GB['f_selected'][1], step=0.1, key="f_selected"
)

f_ppm = st.sidebar.slider(
    "PPM (Points Per Match)", GB['f_ppm'][0], GB['f_ppm'][1], step=0.1, format="%.1f", key="f_ppm"
)

all_inactive = []
all_inactive.extend([p for p in sorted_positions if p not in avail_pos])
all_inactive.extend([t for t in all_teams if t not in avail_teams])
all_inactive.extend([p for p in all_pl_pos if p not in avail_pl])

inject_sidebar_layout(all_inactive)

if selected_pl_pos and len(selected_pl_pos) == len(all_pl_pos):
    play_pos_mask = df['Pl Pos'].isin(selected_pl_pos) | df['Pl Pos'].isna()
else:
    play_pos_mask = df['Pl Pos'].isin(selected_pl_pos if selected_pl_pos else [])

mask = (
    df['Pos'].isin(selected_positions if selected_positions else []) &
    df['Team'].isin(selected_teams if selected_teams else []) &
    play_pos_mask &
    (df['Player'].str.contains(search_name, case=False, na=False, regex=False))
)
for _cn, _val, _lim in [
    ('Price', f_cost, GB['f_cost']),
    ('Mins', f_mins, GB['f_mins']),
    ('Selected', f_selected, GB['f_selected']),
    ('PPM', f_ppm, GB['f_ppm']),
]:
    if _cn in df.columns:
        _lo_c = _val[0] > _lim[0] + 1e-4
        _hi_c = _val[1] < _lim[1] - 1e-4
        if _lo_c and _hi_c:
            mask &= (df[_cn] >= _val[0]) & (df[_cn] <= _val[1])
        elif _lo_c:
            mask &= (df[_cn] >= _val[0])
        elif _hi_c:
            mask &= (df[_cn] <= _val[1]) | df[_cn].isna()
filtered_df = df[mask].copy()
if "Mins" in filtered_df.columns:
    _zero_m = pd.to_numeric(filtered_df["Mins"], errors="coerce").fillna(0) == 0
    for _zc in ("PPM", "Value"):
        if _zc in filtered_df.columns:
            filtered_df.loc[_zero_m, _zc] = float("nan")
if "TM Value" in filtered_df.columns:
    filtered_df.loc[pd.to_numeric(filtered_df["TM Value"], errors="coerce") == 0, "TM Value"] = float("nan")
for _tc in ("Pl Pos", "Foot"):
    if _tc in filtered_df.columns:
        filtered_df[_tc] = filtered_df[_tc].fillna("—").replace({"": "—", "None": "—", "nan": "—", "NaN": "—"})
sort_cols = [c for c in ['Price', 'TM Value'] if c in filtered_df.columns]
if sort_cols:
    filtered_df = filtered_df.sort_values(by=sort_cols, ascending=[False] * len(sort_cols))


_pill_txt = f"{len(filtered_df)} / {len(df)} players" if len(filtered_df) < len(df) else f"{len(df)} players"
_upd_html = f'<div class="fpl-upd-meta">Updated: <b>{_ucl_upd_str}</b></div>' if _ucl_upd_str else ""
st.markdown(
    f"""
    <div class="fpl-unified-nav">
      <div class="fpl-nav-left">
        <span class="fpl-pl-emblem" style="-webkit-mask-image:url('{UEFA_ICON_URI}');mask-image:url('{UEFA_ICON_URI}');"></span>
        <span class="fpl-nav-title">UCL Main Info</span>
        <span class="fpl-nav-pill tabular">{_pill_txt}</span>
      </div>
      {_upd_html}
    </div>
    """,
    unsafe_allow_html=True,
)

# Inline active-filters summary + scoped quick reset
_ucl_chips = []
if search_name and search_name.strip():
    _ucl_chips.append(f'Search: "{search_name.strip()}"')
if selected_positions and len(selected_positions) < len(sorted_positions):
    _ucl_chips.append("Pos: " + ", ".join(selected_positions))
elif not selected_positions:
    _ucl_chips.append("Pos: none")
if selected_teams and len(selected_teams) < len(all_teams):
    _t_lbl = ", ".join(selected_teams[:4]) + (f" +{len(selected_teams)-4}" if len(selected_teams) > 4 else "")
    _ucl_chips.append("Team: " + _t_lbl)
elif not selected_teams:
    _ucl_chips.append("Team: none")
if selected_pl_pos and len(selected_pl_pos) < len(all_pl_pos):
    _p_lbl = ", ".join(selected_pl_pos[:4]) + (f" +{len(selected_pl_pos)-4}" if len(selected_pl_pos) > 4 else "")
    _ucl_chips.append("Pl Pos: " + _p_lbl)
for _lbl, _val, _lim, _is_int in [
    ("Price", f_cost, GB['f_cost'], False),
    ("Mins", f_mins, GB['f_mins'], True),
    ("Sel %", f_selected, GB['f_selected'], False),
    ("PPM", f_ppm, GB['f_ppm'], False),
]:
    _lo_c = _val[0] > _lim[0] + 1e-4
    _hi_c = _val[1] < _lim[1] - 1e-4
    if _lo_c or _hi_c:
        _fmt = (lambda x: f"{int(round(x))}") if _is_int else (lambda x: f"{x:.1f}")
        if _lo_c and _hi_c:
            _ucl_chips.append(f"{_lbl}: {_fmt(_val[0])}–{_fmt(_val[1])}")
        elif _lo_c:
            _ucl_chips.append(f"{_lbl} ≥{_fmt(_val[0])}")
        else:
            _ucl_chips.append(f"{_lbl} ≤{_fmt(_val[1])}")

if _ucl_chips:
    _uc1, _uc2 = st.columns([4.4, 0.9], vertical_alignment="center")
    with _uc1:
        st.caption("Active filters: " + " · ".join(_ucl_chips))
    with _uc2:
        if st.button("Reset filters", key="btn_reset_inline_ucl", type="secondary", width="stretch"):
            _reset_ucl_filters()
            st.rerun()
else:
    st.caption("Showing all UCL players (no active filters)")

existing_display_cols = [c for c in display_columns if c in filtered_df.columns]

format_map = {
    "Price": ("NumberColumn", "€%.1fm", "Price", "right", "UEFA Champions League Fantasy price (€m)"),
    "TM Value": ("NumberColumn", "€%.1fm", "TM Value", "right", "Transfermarkt market valuation (€m)"),
    "Selected": ("NumberColumn", "%.1f%%", "Sel %", "right", "Overall UCL Fantasy ownership (%)"),
    "Top 1K": ("NumberColumn", "%.1f%%", "Top 1K", "right", "Ownership (%) among Top 1,000 managers"),
    "Top 5K": ("NumberColumn", "%.1f%%", "Top 5K", "right", "Ownership (%) among Top 5,000 managers"),
    "Captain": ("NumberColumn", "%.1f%%", "Cap", "right", "Captaincy pick rate (%)"),
    "PPM": ("NumberColumn", "%.1f", "PPM", "right", "Points Per Match in UCL Fantasy"),
    "Value": ("NumberColumn", "%.1f", "Value", "right", "UCL Fantasy points per €1m price"),
    "Age": ("NumberColumn", "%d", "Age", "right", "Player age"),
    "Mins": ("NumberColumn", "localized", "Mins", "right", "UCL minutes played this season"),
    "G": ("NumberColumn", "%d", "G", "right", "Goals scored in UCL this season"),
    "A": ("NumberColumn", "%d", "A", "right", "Assists in UCL this season"),
    "POTM": ("NumberColumn", "%d", "POTM", "right", "Player of the Match awards this season"),
    "In": ("NumberColumn", "localized", "In", "right", "Current matchday transfers in"),
    "Out": ("NumberColumn", "localized", "Out", "right", "Current matchday transfers out"),
    "In 24": ("NumberColumn", "localized", "In 24h", "right", "Transfers in over the last 24 hours"),
    "Out 24": ("NumberColumn", "localized", "Out 24h", "right", "Transfers out over the last 24 hours"),
    "Net 24": ("NumberColumn", "localized", "Net 24h", "right", "Net transfers (In − Out) over the last 24 hours"),
    "Player": ("TextColumn", None, "Player", "left", "Player name"),
    "Pos": ("TextColumn", None, "Pos", "center", "UCL Fantasy position (GK / DEF / MID / FW)"),
    "Pl Pos": ("TextColumn", None, "Pl Pos", "left", "Primary tactical playing position"),
    "Team": ("TextColumn", None, "Team", "center", "Club code"),
    "Foot": ("TextColumn", None, "Foot", "left", "Preferred foot"),
    "injury_name": ("TextColumn", None, "Injury", "left", "Reported injury or suspension status"),
    "expected_return": ("TextColumn", None, "Expected Return", "left", "Expected return date or timeline"),
}

base_widths = {}
for col in existing_display_cols:
    col_label = format_map.get(col, ("", "", col, "left", ""))[2]
    if not filtered_df.empty and col in filtered_df.columns:
        val_series = filtered_df[col].dropna().astype(str)
        val_nonzero = val_series[val_series.str.strip() != '']
        max_val_len = int(val_nonzero.str.len().max()) if not val_nonzero.empty else len(col_label)
        max_val_len = max(max_val_len, len(col_label))
    else:
        max_val_len = len(col_label)

    bw = max_val_len * 7
    if col == "Player":
        bw = min(bw, 140)
    elif col == "injury_name":
        bw = min(bw, 130)
    elif col == "expected_return":
        bw = min(bw, 110)
    elif col in ["Top 1K", "Top 5K"]:
        bw = max(bw, 54)
    else:
        bw = min(bw, 50)
    base_widths[col] = max(bw, 12)

inv_weights = {col: 1.0 / (w ** 0.5) for col, w in base_widths.items()}
sum_inv_weights = sum(inv_weights.values())
TOTAL_PADDING_BUDGET = 600

smart_column_config = {}

for col in existing_display_cols:
    bw = base_widths[col]
    bonus = (inv_weights[col] / sum_inv_weights) * TOTAL_PADDING_BUDGET
    calc_w = int(round(bw + bonus))

    if col == "Player":
        calc_w = max(calc_w, 140)
    elif col == "injury_name":
        calc_w = max(calc_w, 135)
    elif col == "expected_return":
        calc_w = max(calc_w, 120)
    elif col in ["Top 1K", "Top 5K"]:
        calc_w = max(calc_w, 54)
    else:
        calc_w = max(calc_w, 52)

    col_type, col_fmt, col_label, col_align, col_help = format_map.get(col, ("Column", None, col, "left", ""))

    kwargs = {"label": col_label, "width": calc_w}
    if col == "Player":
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
    st.info("No UCL players match the current filters. Try widening your filter ranges or clicking Reset All Filters.")
else:
    st.dataframe(
        filtered_df[existing_display_cols],
        width="stretch",
        hide_index=True,
        height=min(640, max(180, 42 + len(filtered_df) * 35)),
        column_config=smart_column_config
    )

# Mirror current filter values into a non-widget key so they survive multipage navigation
_snap_ucl = {
    "pills_teams": list(selected_teams or []),
    "pills_pos": list(selected_positions or []),
    "pills_pl_pos": list(selected_pl_pos or []),
    "search_name": str(search_name or ""),
}
for _i in range(len(pl_lines)):
    _lk = f"pills_pl_line_{_i}"
    if _lk in st.session_state:
        _snap_ucl[_lk] = list(st.session_state[_lk] or [])
for _sk in GB.keys():
    if _sk in st.session_state:
        _snap_ucl[_sk] = tuple(st.session_state[_sk])
st.session_state["_persist_ucl_state"] = _snap_ucl
