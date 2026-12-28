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
    page_title="FPL Player Matrix",
    layout="wide",
    initial_sidebar_state="expanded",
)

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import sidebar_icons

if "FPL_Player_Matrix" not in getattr(sidebar_icons, "_SIDEBAR_ICONS_CSS", ""):
    importlib.reload(sidebar_icons)
sidebar_icons.inject_sidebar_icons()

API_BASE = os.getenv("FANTASY_API_BASE", "http://198.244.151.163:8000")
LOCAL_STREAMLIT_DIR = "/opt/streamlit"
PL_ICON_URI = f"data:image/png;base64,{sidebar_icons._PL_MASK_B64}"

PL_FOTMOB_IDS = {
    "ARS": 9825,
    "AVL": 10252,
    "BOU": 8678,
    "BRE": 9937,
    "BHA": 10204,
    "CHE": 8455,
    "COV": 8669,
    "CRY": 9826,
    "EVE": 8668,
    "FUL": 9879,
    "HUL": 8667,
    "IPS": 9902,
    "LEE": 8463,
    "LIV": 8650,
    "MCI": 8456,
    "MUN": 10260,
    "NEW": 10261,
    "NFO": 10203,
    "SUN": 8472,
    "TOT": 8586,
}

PL_COLOR_OVERRIDES = {
    "COV": ("#2b82c9", "#6bb5ea"),
    "HUL": ("#c76f00", "#fd9416"),
    "MCI": ("#2e7db8", "#76b4e5"),
    "LIV": ("#911712", "#e02424"),
    "CHE": ("#051495", "#2563eb"),
    "AVL": ("#7D1142", "#c43c76"),
    "CRY": ("#0055A5", "#1d7be0"),
    "IPS": ("#0333A0", "#2974e6"),
}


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
        .st-key-pm_tid_bridge,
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


def _safe_float(val, default: float = 0.0) -> float:
    try:
        v = float(val)
        return default if math.isnan(v) or math.isinf(v) else v
    except Exception:
        return default


def _safe_int(val, default: int = 0) -> int:
    try:
        v = float(val)
        if math.isnan(v) or math.isinf(v):
            return default
        return int(round(v))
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
    try:
        dt = pd.to_datetime(raw_ts)
        return dt.strftime("%a, %d %b %H:%M")
    except Exception:
        return str(raw_ts)


@st.cache_data(ttl=86400, max_entries=2)
def load_team_meta() -> dict[str, dict]:
    by_code: dict[str, dict] = {}
    candidates = [
        os.path.join(_ROOT_DIR, "team_colors.csv"),
        os.path.join(LOCAL_STREAMLIT_DIR, "team_colors.csv"),
        os.path.join(_ROOT_DIR, "..", "Team Strength Model", "team_colors.csv"),
    ]
    color_rows: dict[str, tuple[str, str, str]] = {}
    for p in candidates:
        if os.path.exists(p):
            try:
                df_c = pd.read_csv(p)
                for _, r in df_c.iterrows():
                    abbr = _safe_str(r.get("abbr")).upper()
                    if abbr in PL_FOTMOB_IDS:
                        fid = PL_FOTMOB_IDS[abbr]
                        raw_fid = r.get("fotmob_id")
                        if pd.isna(raw_fid) or str(raw_fid).strip() == "":
                            continue
                        try:
                            if int(float(raw_fid)) != fid:
                                continue
                        except (TypeError, ValueError):
                            continue
                        color_rows[abbr] = (
                            _safe_str(r.get("team_name"), abbr),
                            _safe_str(r.get("color_light"), "#0284c7"),
                            _safe_str(r.get("color_dark"), "#38bdf8"),
                        )
                if color_rows:
                    break
            except Exception:
                pass

    for code, fid in PL_FOTMOB_IDS.items():
        name, cl, cd = color_rows.get(code, (code, "#0284c7", "#38bdf8"))
        if code in PL_COLOR_OVERRIDES:
            cl, cd = PL_COLOR_OVERRIDES[code]
        by_code[code] = {
            "code": code,
            "name": name,
            "color_light": cl,
            "color_dark": cd,
            "logo": f"https://images.fotmob.com/image_resources/logo/teamlogo/{fid}.png",
        }
    return by_code


@st.cache_data(ttl=180, max_entries=2)
def load_fpl_metadata() -> dict:
    try:
        r = requests.get(f"{API_BASE}/fpl_metadata", timeout=8)
        if r.ok:
            return r.json()
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_metadata.json")
    if os.path.exists(local_p):
        try:
            with open(local_p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


@st.cache_data(ttl=180, max_entries=2)
def load_players_df() -> pd.DataFrame:
    try:
        df = pd.read_parquet(f"{API_BASE}/fpl_players")
    except Exception:
        local_paths = [
            os.path.join(_ROOT_DIR, "streamlit", "fpl_players.parquet"),
            os.path.join(LOCAL_STREAMLIT_DIR, "fpl_players.parquet"),
        ]
        df = None
        for lp in local_paths:
            if os.path.exists(lp):
                df = pd.read_parquet(lp)
                break
        if df is None:
            raise FileNotFoundError("Could not load fpl_players.parquet from API or local disk")

    for c in ["id", "now_cost", "total_points", "selected_by_percent", "top_10k", "top_100k", "av_rating", "xGI_norm", "min_played", "matches_played", "avg_mins"]:
        if c not in df.columns:
            df[c] = 0.0
    return df


@st.cache_data(ttl=180, max_entries=2)
def load_xgi_windows() -> dict:
    try:
        r = requests.get(f"{API_BASE}/fpl_xgi_rating_windows", timeout=15)
        if r.ok:
            return r.json()
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_xgi_rating_windows.json")
    if os.path.exists(local_p):
        try:
            with open(local_p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


@st.cache_data(ttl=120, max_entries=4)
def load_my_team(entry_id: int) -> tuple[dict | None, str | None]:
    try:
        r = requests.get(f"{API_BASE}/fpl_my_team/{entry_id}", timeout=12)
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


def _synthesize_fallback_windows(df: pd.DataFrame) -> dict:
    """Fallback if API windows json is temporarily unavailable: builds 1Y & 6M from fpl_players."""
    wins = {"1y": {"all": {}, "pl": {}}, "6m": {"all": {}, "pl": {}}}
    for _, r in df.iterrows():
        pid = _safe_int(r.get("id"))
        if pid <= 0:
            continue
        is_other = bool(r.get("is_other_league", False))
        pl_pct = 0 if is_other else 100
        rv = round(_safe_float(r.get("av_rating")), 2)
        xgi = round(_safe_float(r.get("xGI_norm")), 2)
        mins = _safe_int(r.get("min_played"))
        mp = _safe_int(r.get("matches_played"))
        if rv > 0 and mins > 0:
            rec = [
                rv, xgi, round(_safe_float(r.get("xG_90")), 2), round(_safe_float(r.get("xA_90")), 2),
                _safe_int(r.get("goals")), _safe_int(r.get("assists")),
                mins, max(1, mp), round(_safe_float(r.get("avg_mins")), 1), pl_pct,
            ]
            wins["1y"]["all"][str(pid)] = rec
            if not is_other:
                wins["1y"]["pl"][str(pid)] = rec
        rv2 = round(_safe_float(r.get("av_rating_h2")), 2)
        xgi2 = round(_safe_float(r.get("xGI_norm_h2")), 2)
        mins2 = _safe_int(r.get("min_played_h2"))
        mp2 = _safe_int(r.get("matches_played_h2"))
        if rv2 > 0 and mins2 > 0:
            rec2 = [
                rv2, xgi2, round(_safe_float(r.get("xG_90_h2")), 2), round(_safe_float(r.get("xA_90_h2")), 2),
                0, 0, mins2, max(1, mp2), round(_safe_float(r.get("avg_mins_h2")), 1), pl_pct,
            ]
            wins["6m"]["all"][str(pid)] = rec2
            if not is_other:
                wins["6m"]["pl"][str(pid)] = rec2
    return wins


def build_bundle(
    df: pd.DataFrame,
    teams_meta: dict[str, dict],
    win_data: dict,
    meta: dict,
    my_team_data: dict | None,
    my_team_err: str | None,
    active_team_id: str,
    clear_swaps_nonce: int,
) -> dict:
    players_list: list[dict] = []
    for _, r in df.iterrows():
        pid = _safe_int(r.get("id"))
        if pid <= 0:
            continue
        pos = _safe_str(r.get("element_type"), "MID")
        ppos = _safe_str(r.get("Play Pos"), pos)
        team = _safe_str(r.get("team_short_name"), "")
        if not team:
            continue
        players_list.append({
            "id": pid,
            "name": _safe_str(r.get("web_name"), _safe_str(r.get("full_name"), str(pid))),
            "full": _safe_str(r.get("full_name"), _safe_str(r.get("web_name"), str(pid))),
            "team": team,
            "pos": pos,
            "ppos": ppos,
            "cost": round(_safe_float(r.get("now_cost")), 1),
            "pts": _safe_int(r.get("total_points")),
            "all": round(_safe_float(r.get("selected_by_percent")), 1),
            "t10k": round(_safe_float(r.get("top_10k")), 1),
            "t100k": round(_safe_float(r.get("top_100k")), 1),
            "in24": _safe_int(r.get("transfers_in_24")),
            "out24": _safe_int(r.get("transfers_out_24")),
            "yc": _safe_int(r.get("fpl_yellow_cards"), 0),
            "other": bool(r.get("is_other_league", False)),
        })

    windows = (win_data or {}).get("windows") or _synthesize_fallback_windows(df)
    cur_gw = _safe_int(meta.get("current_gameweek"), 15)
    next_gw = _safe_int(meta.get("next_gameweek"), cur_gw + 1)
    return {
        "players": players_list,
        "teams": teams_meta,
        "windows": windows,
        "season_start": (win_data or {}).get("season_start") or "",
        "next_gw": next_gw,
        "my_team": my_team_data,
        "my_team_error": my_team_err,
        "active_team_id": active_team_id,
        "clear_swaps_nonce": clear_swaps_nonce,
        "updated_at": _format_updated_ts(meta.get("scraped_at")) or "—",
        "pl_icon": PL_ICON_URI,
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<style>
  :root {
    --bg: #ffffff;
    --card: #ffffff;
    --card-2: #f8fafc;
    --border: rgba(15, 23, 42, 0.11);
    --text: #0f172a;
    --muted: #64748b;
    --primary: #0284c7;
    --primary-fg: #ffffff;
    --primary-soft: rgba(2, 132, 199, 0.12);
    --green: #059669;
    --green-soft: rgba(5, 150, 105, 0.13);
    --amber: #b45309;
    --amber-soft: rgba(180, 83, 9, 0.13);
    --red: #be123c;
    --red-soft: rgba(190, 18, 60, 0.13);
    --shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    background: transparent;
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    font-size: 13px;
    line-height: 1.4;
    -webkit-font-smoothing: antialiased;
  }
  .tabular { font-variant-numeric: tabular-nums; }
  .shell {
    max-width: 1560px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding-bottom: 14px;
  }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: var(--shadow);
  }

  /* Top Header Nav Bar */
  .nav-bar {
    padding: 8px 14px;
    min-height: 42px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px 14px;
    flex-wrap: wrap;
  }
  .nav-left {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
    min-width: 0;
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
    font-size: 12px;
    font-weight: 700;
    padding: 4px 10px;
    border-radius: 7px;
    cursor: pointer;
    white-space: nowrap;
    transition: all 0.14s ease;
    line-height: 1.3;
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
    font-size: 12px;
    font-weight: 700;
    padding: 4px 10px;
    border-radius: 8px;
    cursor: pointer;
    white-space: nowrap;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    transition: all 0.14s ease;
    line-height: 1.3;
  }
  .pill-btn:hover { color: var(--text); border-color: var(--primary); }
  .pill-btn.active {
    background: var(--primary);
    color: var(--primary-fg);
    border-color: var(--primary);
  }
  .pill-btn.clean-on {
    background: var(--green-soft);
    color: var(--green);
    border-color: rgba(5, 150, 105, 0.35);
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
    font-size: 12.2px;
    font-weight: 600;
    padding: 5px 9px;
    border-radius: 8px;
    outline: none;
  }
  .inp:focus, .sel:focus { border-color: var(--primary); }
  .inp-search { width: 170px; }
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
    font-size: 11.6px;
    font-weight: 700;
    width: 72px;
    padding: 0 6px;
    outline: none;
    font-variant-numeric: tabular-nums;
  }
  .tid-inline input::placeholder { color: var(--muted); opacity: 0.8; font-weight: 600; }
  .tid-btn {
    border: none;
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
    border: 1px solid var(--border);
    white-space: nowrap;
  }
  .tid-btn:hover { border-color: var(--primary); color: var(--primary); }

  /* Collapsible More Filters */
  .more-box {
    border-top: 1px dashed var(--border);
    padding-top: 8px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .ppos-row {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 4px;
  }
  .ppos-pill {
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--muted);
    font-family: inherit;
    font-size: 10.8px;
    font-weight: 700;
    padding: 2.5px 7px;
    border-radius: 6px;
    cursor: pointer;
    line-height: 1.3;
  }
  .ppos-pill.active {
    background: var(--primary);
    border-color: var(--primary);
    color: var(--primary-fg);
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
  .price-dual-wrap {
    position: relative;
    height: 16px;
    width: 100%;
    display: flex;
    align-items: center;
  }
  .price-rail {
    position: relative;
    width: 100%;
    height: 4px;
    background: #d1d5db;
    border-radius: 999px;
  }
  .price-fill {
    position: absolute;
    top: 0;
    bottom: 0;
    background: var(--primary);
    border-radius: 999px;
  }
  .price-dual-input {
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
  .price-dual-input:focus { outline: none; }
  .price-dual-input::-webkit-slider-runnable-track {
    height: 4px;
    background: transparent;
    border: none;
  }
  .price-dual-input::-webkit-slider-thumb {
    -webkit-appearance: none;
    appearance: none;
    pointer-events: auto;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--primary);
    border: 2px solid #ffffff;
    box-shadow: 0 1px 3px rgba(0,0,0,0.32);
    margin-top: -5px;
    cursor: pointer;
  }
  .price-dual-input::-moz-range-track {
    height: 4px;
    background: transparent;
    border: none;
  }
  .price-dual-input::-moz-range-thumb {
    pointer-events: auto;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--primary);
    border: 2px solid #ffffff;
    box-shadow: 0 1px 3px rgba(0,0,0,0.32);
    cursor: pointer;
  }

  /* Chart Card */
  .chart-card { overflow: hidden; }
  .section-hdr {
    padding: 9px 12px;
    font-size: 11.5px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    background: var(--card-2);
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    flex-wrap: wrap;
  }
  .chart-legend {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px 14px;
    flex-wrap: wrap;
    padding: 7px 12px 0;
    font-size: 11.2px;
    font-weight: 700;
    color: var(--muted);
  }
  .leg-items {
    display: inline-flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px 12px;
  }
  .leg-item {
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }
  .leg-dot {
    width: 9px;
    height: 9px;
    border-radius: 999px;
    display: inline-block;
    flex-shrink: 0;
  }
  .leg-diam {
    width: 8px;
    height: 8px;
    transform: rotate(45deg);
    display: inline-block;
    border: 1.5px solid var(--muted);
    flex-shrink: 0;
  }
  .leg-toggle {
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--text);
    font-family: inherit;
    font-size: inherit;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 999px;
    cursor: pointer;
    transition: all 0.14s ease;
    line-height: 1.25;
  }
  .leg-toggle:hover { border-color: var(--primary); }
  .leg-toggle.off {
    opacity: 0.5;
    text-decoration: line-through;
  }
  .leg-toggle.off .leg-dot { border-color: var(--muted) !important; }
  .leg-toggle .leg-dot { width: 10px; height: 10px; border-width: 1.5px !important; }
  .focus-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 6px;
    padding: 6px 12px 4px;
  }
  .zoom-ctrl-grp {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }
  .z-btn {
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--text);
    font-family: inherit;
    font-size: 13px;
    font-weight: 800;
    width: 24px;
    height: 24px;
    padding: 0;
    border-radius: 7px;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    line-height: 1;
    transition: all 0.14s ease;
  }
  .z-btn:hover:not(:disabled) { border-color: var(--primary); color: var(--primary); }
  .z-btn:disabled { opacity: 0.4; cursor: default; }
  .chart-body {
    padding: 4px 10px 10px;
    position: relative;
  }
  .xg-svg {
    width: 100%;
    height: auto;
    display: block;
    overflow: visible;
    cursor: crosshair;
    user-select: none;
    -webkit-user-select: none;
    touch-action: none;
  }
  .xg-zoom-rect {
    fill: rgba(2, 132, 199, 0.14);
    stroke: var(--primary);
    stroke-width: 1.5;
    stroke-dasharray: 4 3;
    pointer-events: none;
  }
  .zoom-reset-btn {
    padding: 2px 8px;
    font-size: 10.8px;
    line-height: 1.25;
  }
  .xg-pt { cursor: pointer; transition: opacity 0.12s ease; }
  .xg-tip {
    display: none;
    position: absolute;
    z-index: 40;
    pointer-events: none;
    min-width: 248px;
    max-width: 300px;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 9px 11px;
    box-shadow: 0 10px 28px rgba(15, 23, 42, 0.24);
    font-size: 11.5px;
    line-height: 1.38;
    color: var(--text);
  }
  .xg-tip-hdr {
    display: flex;
    align-items: center;
    gap: 7px;
    padding-bottom: 6px;
    margin-bottom: 6px;
    border-bottom: 1px solid var(--border);
  }
  .xg-tip-name { font-weight: 800; font-size: 12.8px; line-height: 1.2; }
  .xg-tip-sub { font-size: 10.5px; color: var(--muted); font-weight: 600; margin-top: 1px; }
  .xg-tip-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 4px 14px;
  }
  .xg-tip-kv {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 6px;
  }
  .xg-tip-k { color: var(--muted); font-weight: 600; font-size: 10.8px; white-space: nowrap; }
  .xg-tip-v { font-weight: 800; font-size: 11.5px; white-space: nowrap; }
  .xg-tip-foot {
    margin-top: 6px;
    padding-top: 5px;
    border-top: 1px dashed var(--border);
    display: flex;
    justify-content: space-between;
    font-size: 10.8px;
    color: var(--muted);
    font-weight: 600;
  }

  .banner-warn {
    padding: 8px 12px;
    border-radius: 10px;
    background: var(--amber-soft);
    border: 1px solid rgba(217, 119, 6, 0.35);
    color: var(--amber);
    font-size: 12px;
    font-weight: 700;
  }
  /* Pinned banner */
  .pin-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 6px 10px;
    margin: 4px 12px 0;
    border-radius: 8px;
    background: var(--primary-soft);
    border: 1px solid rgba(2, 132, 199, 0.30);
    font-size: 11.5px;
    font-weight: 700;
  }

  /* Compact Position Table */
  .tbl-card { overflow: hidden; }
  .tbl-wrap { width: 100%; overflow-x: auto; }
  table.xg-tbl {
    width: 100%;
    border-collapse: collapse;
    font-size: 12.5px;
  }
  table.xg-tbl th, table.xg-tbl td {
    padding: 7px 10px;
    border-bottom: 1px solid var(--border);
    text-align: left;
    white-space: nowrap;
  }
  table.xg-tbl thead th {
    background: var(--card-2);
    font-size: 10.8px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.035em;
    color: var(--muted);
    user-select: none;
  }
  table.xg-tbl thead th.sortable { cursor: pointer; }
  table.xg-tbl thead th.sortable:hover { color: var(--primary); }
  table.xg-tbl th.ctr, table.xg-tbl td.ctr { text-align: center; }
  table.xg-tbl th.num, table.xg-tbl td.num { text-align: right; }
  table.xg-tbl tbody tr { cursor: pointer; transition: background 0.12s ease; }
  table.xg-tbl tbody tr:hover { background: var(--card-2); }
  table.xg-tbl tbody tr.is-pinned { background: var(--primary-soft); }
  table.xg-tbl tbody tr.is-myteam { background: rgba(2, 132, 199, 0.055); }
  .p-cell { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .crest-ico { position: relative; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; }
  .crest-img { width: 100%; height: 100%; object-fit: contain; display: block; }
  .team-dot { width: 9px; height: 9px; border-radius: 999px; display: inline-block; }
  .p-meta { display: flex; flex-direction: column; min-width: 0; }
  .p-name { font-weight: 700; display: inline-flex; align-items: center; gap: 5px; }
  .p-sub { font-size: 10.6px; color: var(--muted); font-weight: 600; }

  .pos-badge {
    font-size: 9.5px;
    font-weight: 800;
    padding: 1px 6px;
    border-radius: 5px;
    color: #fff;
    line-height: 1.3;
  }
  .badge-pl {
    font-size: 9.2px;
    font-weight: 800;
    padding: 0.5px 5px;
    border-radius: 999px;
    background: var(--amber-soft);
    color: var(--amber);
    border: 1px solid rgba(217, 119, 6, 0.30);
  }
  .badge-you {
    font-size: 9.2px;
    font-weight: 800;
    padding: 0.5px 5px;
    border-radius: 999px;
    background: var(--primary);
    color: var(--primary-fg);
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
  .empty-box { padding: 30px 16px; text-align: center; color: var(--muted); font-size: 13px; }
  .tbl-more {
    padding: 8px 12px;
    text-align: center;
    background: var(--card-2);
    border-top: 1px solid var(--border);
  }

  .c-primary { color: var(--primary); }
  .c-green { color: var(--green); }
  .c-amber { color: var(--amber); }
  .c-red { color: var(--red); }
  .c-muted { color: var(--muted); }

  @media (max-width: 640px) {
    .hide-sm { display: none !important; }
    .nav-bar { padding: 7px 10px; gap: 6px 8px; min-height: 36px; }
    .nav-title { font-size: 14.2px; }
    .pl-emblem { width: 20px; height: 20px; }
    .nav-count-pill { font-size: 10px; padding: 1.5px 7px; }
    .upd-meta { font-size: 10.5px; }
    .toolbar { padding: 7px 9px; gap: 5px; }
    .seg button { padding: 3.5px 6.5px; font-size: 10.6px; }
    .pill-btn { padding: 3.5px 7px; font-size: 10.8px; }
    .inp-search { width: 100%; flex: 1 1 130px; min-width: 0; font-size: 11.2px; padding: 4px 7px; }
    .sel { font-size: 11.2px; padding: 4px 6px; }
    .tid-inline { height: 26px; }
    .tid-inline input { width: 64px; font-size: 11px; padding: 0 5px; }
    .tid-btn { height: 20px; padding: 1px 6px; font-size: 10.4px; }
    .chart-legend { padding: 5px 8px 0; font-size: 10px; gap: 4px 8px; }
    .focus-bar { padding: 5px 8px 3px; gap: 4px; }
    .focus-bar .seg button { padding: 3px 6px; font-size: 10.4px; }
    .mob-row { display: flex; align-items: center; gap: 5px; width: 100%; flex-wrap: nowrap; }
    .mob-row .seg { height: 28px; align-items: stretch; flex-shrink: 0; }
    .mob-row .seg button { display: inline-flex; align-items: center; justify-content: center; padding: 0 6px; font-size: 10.6px; line-height: 1; }
    .mob-row .seg.mob-grow { flex: 1 1 auto; min-width: 0; }
    .mob-row .seg.mob-grow button { flex: 1 1 0; padding: 0 3px; }
    .mob-row .pill-btn { height: 28px; padding: 0 8px; font-size: 10.6px; justify-content: center; flex-shrink: 0; }
    .mob-row .sel { height: 28px; padding: 0 6px; font-size: 11px; flex: 0 0 auto; max-width: 112px; }
    .mob-row .inp-search { height: 28px; padding: 0 8px; font-size: 11.2px; flex: 1 1 auto; min-width: 0; width: auto; }
    .mob-row .tid-inline { height: 28px; flex: 1 1 auto; min-width: 0; }
    .mob-row .tid-inline input { flex: 1 1 0; min-width: 46px; width: 0; font-size: 11px; padding: 0 5px; }
    .mob-row .tid-btn { height: 22px; padding: 0 7px; font-size: 10.5px; display: inline-flex; align-items: center; justify-content: center; }
    .chart-legend { padding: 6px 8px 0; font-size: 10px; }
    .chart-body { padding: 2px 4px 6px; }
    .xg-tip { min-width: 215px; max-width: 265px; padding: 7px 9px; font-size: 10.5px; }
    table.xg-tbl th, table.xg-tbl td { padding: 5px 4px; font-size: 11px; }
    table.xg-tbl th:first-child, table.xg-tbl td:first-child { padding-left: 7px; }
    table.xg-tbl th:last-child, table.xg-tbl td:last-child { padding-right: 7px; }
    .p-cell { gap: 5px; }
    .crest-ico { width: 16px !important; height: 16px !important; }
    .p-name { font-size: 11.2px; }
    .p-sub { font-size: 9.5px; }
  }
</style>
</head>
<body>
  <div id="app" class="shell"></div>
  <script>
    const DATA = __BUNDLE_JSON__;
    const PLAYERS = DATA.players || [];
    const PMAP = Object.fromEntries(PLAYERS.map(p => [p.id, p]));
    const TEAMS = DATA.teams || {};
    const WINDOWS = DATA.windows || {};
    const MY_TEAM = DATA.my_team || null;
    const MY_TEAM_ERR = DATA.my_team_error || null;

    let swappedCount = 0;
    function buildMyTeamSet() {
      const s = new Set();
      swappedCount = 0;
      if (!MY_TEAM || !Array.isArray(MY_TEAM.picks)) return s;
      const suffix = `${MY_TEAM.entry_id}_gw${MY_TEAM.picks_gw}`;
      const storeKey = `tr_swaps_v1_${suffix}`;
      const nonceKey = `tr_swaps_nonce_${suffix}`;
      let swaps = {};
      try {
        const srvNonce = Number(DATA.clear_swaps_nonce || 0);
        const seenNonce = Number(localStorage.getItem(nonceKey) || "0");
        if (srvNonce > seenNonce) {
          localStorage.removeItem(storeKey);
          localStorage.removeItem(`oa_cap_v1_${suffix}`);
          localStorage.setItem(nonceKey, String(srvNonce));
        } else {
          const raw = localStorage.getItem(storeKey);
          if (raw) swaps = JSON.parse(raw) || {};
        }
      } catch (_) {}
      MY_TEAM.picks.forEach(pk => {
        const origId = Number(pk.element);
        if (!origId) return;
        const repId = swaps[String(origId)];
        const curId = (repId && PMAP[repId]) ? Number(repId) : origId;
        if (curId !== origId) swappedCount++;
        s.add(curId);
      });
      return s;
    }
    let MY_TEAM_SET = buildMyTeamSet();

    const POS_COLORS = {
      GK: "#d97706",
      DEF: "#0284c7",
      MID: "#059669",
      FW: "#e11d48",
    };

    const TIMEFRAMES = [
      { key: "season", label: "This Season", short: "Season" },
      { key: "3m",     label: "3M",          short: "3M" },
      { key: "6m",     label: "6M",          short: "6M" },
      { key: "1y",     label: "1Y",          short: "1Y" },
      { key: "2y",     label: "2Y",          short: "2Y" },
      { key: "3y",     label: "3Y",          short: "3Y" },
    ];

    const AUTO_MIN_MINS = {
      "3m": 270,
      "season": 360,
      "6m": 360,
      "1y": 450,
      "2y": 720,
      "3y": 900,
    };
    const AUTO_MIN_AVG = 30;

    const ALL_PPOS = [...new Set(PLAYERS.filter(p => p.pos !== "GK").map(p => p.ppos).filter(Boolean))];
    const PPOS_ORDER = ["CB", "RB", "LB", "DM", "CM", "RM", "LM", "AM", "RW", "LW", "SS", "CF"];
    const SORTED_PPOS = PPOS_ORDER.filter(x => ALL_PPOS.includes(x)).concat(
      ALL_PPOS.filter(x => !PPOS_ORDER.includes(x)).sort()
    );

    const COST_MIN = PLAYERS.length ? Math.floor(Math.min(...PLAYERS.map(p => p.cost)) * 10) / 10 : 3.5;
    const COST_MAX = PLAYERS.length ? Math.ceil(Math.max(...PLAYERS.map(p => p.cost)) * 10) / 10 : 16.0;

    const STORE_KEY = "fpl_xgi_rating_ui_v2";
    const ui = {
      isLight: true,
      themeSig: "",
      tf: "1y",           // season | 3m | 6m | 1y | 2y | 3y
      scope: "all",       // all | pl
      origin: "all",      // all | pl50 | other50
      autoClean: true,
      minMins: AUTO_MIN_MINS["1y"],
      minAvg: AUTO_MIN_AVG,
      scale: "sqrt",      // linear | sqrt
      posGrp: "ALL",      // ALL | DEF | MID | FW (no GK)
      club: "ALL",
      search: "",
      onlyMyTeam: false,
      hlMyTeam: true,
      focus: (window.innerWidth || 1200) <= 640 ? "top50" : "all",
      showMore: false,
      selPpos: [...SORTED_PPOS],
      costMin: COST_MIN,
      costMax: COST_MAX,
      minOwn100k: 0,
      labelMode: "smart", // smart | all | top
      pinnedId: null,
      zoom: null,
      tblPos: "ALL",      // ALL | FW | MID | DEF
      tblSort: "xgi",
      tblAsc: false,
      tblLimit: 60,
    };

    (function loadUi() {
      try {
        const raw = window.sessionStorage.getItem(STORE_KEY);
        if (!raw) return;
        const s = JSON.parse(raw);
        if (!s || typeof s !== "object") return;
        if (TIMEFRAMES.some(t => t.key === s.tf)) ui.tf = s.tf;
        if (s.scope === "all" || s.scope === "pl") ui.scope = s.scope;
        if (["all", "pl50", "other50"].includes(s.origin)) ui.origin = s.origin;
        if (typeof s.autoClean === "boolean") ui.autoClean = s.autoClean;
        if (Number.isFinite(Number(s.minMins))) ui.minMins = Math.max(0, Number(s.minMins));
        if (Number.isFinite(Number(s.minAvg))) ui.minAvg = Math.max(0, Number(s.minAvg));
        if (s.scale === "linear" || s.scale === "sqrt") ui.scale = s.scale;
        if (["ALL", "DEF", "MID", "FW"].includes(s.posGrp)) ui.posGrp = s.posGrp;
        if (typeof s.club === "string") ui.club = s.club;
        if (typeof s.search === "string") ui.search = s.search;
        if (typeof s.onlyMyTeam === "boolean") ui.onlyMyTeam = s.onlyMyTeam;
        if (typeof s.hlMyTeam === "boolean") ui.hlMyTeam = s.hlMyTeam;
        if (["all", "top50", "elite", "template"].includes(s.focus)) ui.focus = s.focus;
        if (typeof s.showMore === "boolean") ui.showMore = s.showMore;
        if (Array.isArray(s.selPpos)) ui.selPpos = s.selPpos.filter(x => SORTED_PPOS.includes(x));
        if (Number.isFinite(Number(s.costMin))) ui.costMin = Number(s.costMin);
        if (Number.isFinite(Number(s.costMax))) ui.costMax = Number(s.costMax);
        if (Number.isFinite(Number(s.minOwn100k))) ui.minOwn100k = Number(s.minOwn100k);
        if (["smart", "all", "top"].includes(s.labelMode)) ui.labelMode = s.labelMode;
        if (["ALL", "FW", "MID", "DEF"].includes(s.tblPos)) ui.tblPos = s.tblPos;
        if (typeof s.tblSort === "string") ui.tblSort = s.tblSort;
        if (typeof s.tblAsc === "boolean") ui.tblAsc = s.tblAsc;
      } catch (_) {}
    })();

    function saveUi() {
      try {
        window.sessionStorage.setItem(STORE_KEY, JSON.stringify({
          tf: ui.tf, scope: ui.scope, origin: ui.origin, autoClean: ui.autoClean,
          minMins: ui.minMins, minAvg: ui.minAvg, scale: ui.scale, posGrp: ui.posGrp,
          club: ui.club, search: ui.search, onlyMyTeam: ui.onlyMyTeam, hlMyTeam: ui.hlMyTeam, focus: ui.focus, showMore: ui.showMore,
          selPpos: ui.selPpos, costMin: ui.costMin, costMax: ui.costMax, minOwn100k: ui.minOwn100k,
          labelMode: ui.labelMode, tblPos: ui.tblPos, tblSort: ui.tblSort, tblAsc: ui.tblAsc,
        }));
      } catch (_) {}
    }

    function esc(s) {
      return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }
    const NEXT_GW = Number(DATA.next_gw || 16);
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
    function detectParentTheme() {
      let bgRgb = null, textRgb = null, secRgb = null;
      try {
        const doc = window.parent && window.parent.document;
        if (doc) {
          for (const el of [
            doc.querySelector('[data-testid="stMain"]'),
            doc.querySelector('[data-testid="stApp"]'),
            doc.querySelector('[data-testid="stAppViewContainer"]'),
            doc.body,
          ]) {
            if (!el) continue;
            const cs = window.parent.getComputedStyle(el);
            const parsed = parseRgba(cs.backgroundColor);
            if (parsed && parsed[3] >= 0.1) {
              bgRgb = parsed;
              textRgb = parseRgba(cs.color);
              break;
            }
          }
          const sb = doc.querySelector('[data-testid="stSidebar"] > div') || doc.querySelector('[data-testid="stSidebar"]');
          if (sb) {
            const pSb = parseRgba(window.parent.getComputedStyle(sb).backgroundColor);
            if (pSb && pSb[3] >= 0.1) secRgb = pSb;
          }
        }
      } catch (_) {}
      let isLight;
      if (bgRgb) {
        const lum = (0.299 * bgRgb[0] + 0.587 * bgRgb[1] + 0.114 * bgRgb[2]) / 255;
        isLight = lum > 0.55;
      } else {
        isLight = !(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
      }
      const bgStr = bgRgb ? `rgb(${bgRgb[0]},${bgRgb[1]},${bgRgb[2]})` : (isLight ? "#ffffff" : "#0e1117");
      const textStr = textRgb ? `rgb(${textRgb[0]},${textRgb[1]},${textRgb[2]})` : (isLight ? "#1e293b" : "#fafafa");
      const secStr = secRgb ? `rgb(${secRgb[0]},${secRgb[1]},${secRgb[2]})` : (isLight ? "#f1f4f9" : "#262730");
      return { isLight, bgStr, textStr, secStr, sig: `${isLight}|${bgStr}|${secStr}` };
    }
    function applyTheme(shouldRerender = true) {
      const info = detectParentTheme();
      const changed = info.sig !== ui.themeSig;
      ui.themeSig = info.sig;
      ui.isLight = info.isLight;

      const r = document.documentElement.style;
      const cardCol = info.isLight ? "#ffffff" : "#161b26";
      const card2Col = info.isLight ? "#f8fafc" : "#1e2536";
      const borderCol = info.isLight ? "rgba(15, 23, 42, 0.11)" : "rgba(255, 255, 255, 0.11)";
      const textCol = info.isLight ? "#0f172a" : "#f1f5f9";
      const mutedCol = info.isLight ? "#64748b" : "#94a3b8";
      const shadowVal = info.isLight ? "0 1px 3px rgba(15, 23, 42, 0.05)" : "0 1px 3px rgba(0, 0, 0, 0.25)";
      const priCol = info.isLight ? "#0284c7" : "#38bdf8";
      const priFg = info.isLight ? "#ffffff" : "#082f49";
      r.setProperty("--bg", info.bgStr);
      r.setProperty("--text", textCol);
      r.setProperty("--card-2", card2Col);
      r.setProperty("--card", cardCol);
      r.setProperty("--border", borderCol);
      r.setProperty("--muted", mutedCol);
      r.setProperty("--shadow", shadowVal);
      r.setProperty("--primary", priCol);
      r.setProperty("--primary-fg", priFg);
      try {
        const pr = window.parent.document.documentElement.style;
        pr.setProperty("--tr-card", cardCol);
        pr.setProperty("--tr-card-2", card2Col);
        pr.setProperty("--tr-border", borderCol);
        pr.setProperty("--tr-text", textCol);
        pr.setProperty("--tr-muted", mutedCol);
        pr.setProperty("--tr-shadow", shadowVal);
        pr.setProperty("--tr-primary", priCol);
        pr.setProperty("--tr-primary-fg", priFg);
      } catch (_) {}
      if (info.isLight) {
        r.setProperty("--green", "#059669");
        r.setProperty("--green-soft", "rgba(5, 150, 105, 0.13)");
        r.setProperty("--amber", "#b45309");
        r.setProperty("--amber-soft", "rgba(180, 83, 9, 0.13)");
        r.setProperty("--red", "#be123c");
        r.setProperty("--red-soft", "rgba(190, 18, 60, 0.13)");
      } else {
        r.setProperty("--green", "#10b981");
        r.setProperty("--green-soft", "rgba(16, 185, 129, 0.16)");
        r.setProperty("--amber", "#fbbf24");
        r.setProperty("--amber-soft", "rgba(251, 191, 36, 0.16)");
        r.setProperty("--red", "#fb7185");
        r.setProperty("--red-soft", "rgba(251, 113, 133, 0.16)");
      }
      if (shouldRerender && changed) render();
    }

    function updateFrameHeight() {
      const app = document.getElementById("app");
      if (!app) return;
      const h = Math.ceil(app.scrollHeight) + 16;
      try { if (window.frameElement) window.frameElement.style.height = h + "px"; } catch (_) {}
      try { window.parent.postMessage({ isStreamlitMessage: true, type: "streamlit:setFrameHeight", height: h }, "*"); } catch (_) {}
    }

    function teamColor(code) {
      const t = TEAMS[code];
      if (!t) return ui.isLight ? "#0284c7" : "#38bdf8";
      return ui.isLight ? t.color_light : t.color_dark;
    }
    function crestHTML(code, size = 20) {
      const t = TEAMS[code];
      const dot = `<span class="team-dot" style="background:${teamColor(code)};"></span>`;
      if (!t || !t.logo) return `<span class="crest-ico" style="width:${size}px;height:${size}px;">${dot}</span>`;
      return `<span class="crest-ico" style="width:${size}px;height:${size}px;"><img class="crest-img" src="${t.logo}" alt="${esc(code)}" onerror="this.style.display='none';this.nextElementSibling.style.display='inline-block';" /><span class="team-dot" style="display:none;background:${teamColor(code)};"></span></span>`;
    }

    function activeWindowMap() {
      const tfObj = WINDOWS[ui.tf] || WINDOWS["1y"] || {};
      return tfObj[ui.scope] || tfObj["all"] || {};
    }

    function effectiveThresholds() {
      const autoMins = AUTO_MIN_MINS[ui.tf] || 360;
      const minMins = ui.autoClean ? autoMins : ui.minMins;
      const minAvg = ui.autoClean ? AUTO_MIN_AVG : ui.minAvg;
      return { autoMins, minMins, minAvg };
    }

    function getMaxWindowMins(wMap) {
      let mx = 900;
      Object.values(wMap).forEach(arr => {
        if (arr && arr[6] > mx) mx = Number(arr[6]);
      });
      return Math.ceil(mx / 90) * 90;
    }

    function buildActiveRows() {
      const wMap = activeWindowMap();
      const { minMins, minAvg } = effectiveThresholds();
      const pposSet = new Set(ui.selPpos);
      const allPposActive = (ui.selPpos.length === SORTED_PPOS.length);
      const q = ui.search.trim().toLowerCase();

      const rows = [];
      PLAYERS.forEach(p => {
        const rec = wMap[String(p.id)];
        if (!rec) return;
        const r = Number(rec[0] || 0);
        const xgi = Number(rec[1] || 0);
        const xg = Number(rec[2] || 0);
        const xa = Number(rec[3] || 0);
        const g = Number(rec[4] || 0);
        const a = Number(rec[5] || 0);
        const mins = Number(rec[6] || 0);
        const mp = Number(rec[7] || 0);
        const am = Number(rec[8] || 0);
        const plPct = Number(rec[9] ?? 100);
        if (r <= 0 || mins <= 0 || p.pos === "GK") return;

        // Position group filter (outfield positions only)
        if (["DEF", "MID", "FW"].includes(ui.posGrp) && p.pos !== ui.posGrp) return;

        // Playing Pos filter
        if (!allPposActive && ui.selPpos.length > 0 && !pposSet.has(p.ppos)) return;
        if (ui.selPpos.length === 0) return;

        // Club filter
        if (ui.club !== "ALL" && p.team !== ui.club) return;

        // Origin filter (when All Leagues active)
        if (ui.scope === "all") {
          if (ui.origin === "pl50" && plPct < 50) return;
          if (ui.origin === "other50" && plPct >= 50) return;
        }

        // My Team filter
        const isYou = MY_TEAM_SET.has(p.id);
        if (ui.onlyMyTeam && !isYou) return;

        // Anomaly / Sample size & threshold filters
        const isForceShown = (ui.pinnedId === p.id) || (q && (p.name.toLowerCase().includes(q) || p.full.toLowerCase().includes(q)));
        if (!isForceShown) {
          if (mins < minMins || am < minAvg) return;
        } else {
          // Even for searched player, require threshold unless search explicitly matches them
          if (!q && mins < minMins) return;
        }

        if (p.cost < ui.costMin - 0.01 || p.cost > ui.costMax + 0.01) return;
        if (p.t100k < ui.minOwn100k) return;

        const ga = g + a;
        const minsPerGa = ga > 0 ? (mins / ga) : null;

        rows.push({
          ...p,
          r, xgi, xg, xa, g, a, ga, mins, mp, am, plPct, minsPerGa,
          isOtherSample: (ui.scope === "all" && plPct < 50),
          isYou,
          isSearchMatch: Boolean(q && (p.name.toLowerCase().includes(q) || p.full.toLowerCase().includes(q) || p.team.toLowerCase().includes(q))),
        });
      });

      // Compute importance score (combination of ownership + minutes) for marker radius & smart labels
      const maxMins = Math.max(1, ...rows.map(x => x.mins));
      const maxOwn = Math.max(1, ...rows.map(x => x.t100k));
      rows.forEach(x => {
        const mNorm = Math.sqrt(x.mins / maxMins);
        const oNorm = Math.sqrt(Math.max(0, x.t100k) / maxOwn);
        const imp = 0.55 * oNorm + 0.45 * mNorm;
        x.imp = imp;
        x.rad = 4.6 + Math.pow(imp, 1.15) * 8.6;
      });
      const totalUnfocused = rows.length;
      let outRows = rows;
      if (!ui.onlyMyTeam && ui.focus !== "all" && rows.length > 0) {
        if (ui.focus === "elite") {
          const meanRAll = rows.reduce((s, x) => s + x.r, 0) / rows.length;
          const meanYAll = rows.reduce((s, x) => s + x.xgi, 0) / rows.length;
          outRows = rows.filter(x => (x.r >= meanRAll && x.xgi >= meanYAll) || x.id === ui.pinnedId || x.isSearchMatch);
        } else if (ui.focus === "template") {
          outRows = rows.filter(x => x.t100k >= 5.0 || x.id === ui.pinnedId || x.isSearchMatch || (ui.hlMyTeam && x.isYou));
        } else if (ui.focus === "top50") {
          const minR = Math.min(...rows.map(x => x.r));
          const spanR = Math.max(0.01, Math.max(...rows.map(x => x.r)) - minR);
          const minY = Math.min(...rows.map(x => x.xgi));
          const spanY = Math.max(0.01, Math.max(...rows.map(x => x.xgi)) - minY);
          const ranked = [...rows].sort((a, b) => {
            const sa = 0.40 * ((a.r - minR) / spanR) + 0.40 * ((a.xgi - minY) / spanY) + 0.20 * a.imp;
            const sb = 0.40 * ((b.r - minR) / spanR) + 0.40 * ((b.xgi - minY) / spanY) + 0.20 * b.imp;
            return sb - sa;
          });
          const topIds = new Set(ranked.slice(0, 50).map(x => x.id));
          outRows = rows.filter(x => topIds.has(x.id) || x.id === ui.pinnedId || x.isSearchMatch);
        }
      }
      outRows.totalUnfocused = totalUnfocused;
      return outRows;
    }

    function niceStep(span, targetTicks = 6) {
      if (span <= 0) return 0.1;
      const raw = span / Math.max(2, targetTicks);
      const candidates = [0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5, 1.0];
      for (const c of candidates) {
        if (raw <= c * 1.15) return c;
      }
      return Math.ceil(raw * 2) / 2;
    }

    let HOVER_ROWS = [];
    let CHART_META = null;

    function renderScatterSVG(rows) {
      if (!rows.length) {
        CHART_META = null;
        return `<div class="empty-box">No players match the current filters. Try lowering Min Mins or disabling Auto-Clean.</div>`;
      }
      HOVER_ROWS = rows;

      const winW = window.innerWidth || 1200;
      const isMob = winW <= 640;
      const W = isMob ? Math.max(330, Math.round(winW - 22)) : Math.max(760, Math.min(1520, Math.round(winW - 56)));
      const H = isMob ? Math.max(440, Math.min(540, Math.round(W * 1.25))) : Math.max(580, Math.min(735, Math.round(W * 0.51)));
      const PL = isMob ? 34 : 54;
      const PR = isMob ? 10 : 24;
      const PT = isMob ? 14 : 24;
      const PB = isMob ? 32 : 42;
      const PW = W - PL - PR;
      const PH = H - PT - PB;

      const isSqrt = (ui.scale === "sqrt");
      const tx = v => isSqrt ? Math.sqrt(Math.max(0, v)) : v;
      const ty = v => isSqrt ? Math.sqrt(Math.max(0, v)) : v;

      // Dynamic data-driven bounds (no hard-coded floor/cap) or active drag-zoom bounds
      const rVals = rows.map(d => d.r);
      const yVals = rows.map(d => d.xgi);
      const rawXMin = Math.min(...rVals);
      const rawXMax = Math.max(...rVals);
      const rawYMin = Math.min(...yVals);
      const rawYMax = Math.max(...yVals);

      const xSpanRaw = Math.max(0.25, rawXMax - rawXMin);
      const ySpanRaw = Math.max(0.15, rawYMax - rawYMin);

      const autoXMin = Math.max(0, Math.floor((rawXMin - xSpanRaw * 0.07) * 20) / 20);
      const autoXMax = Math.ceil((rawXMax + xSpanRaw * 0.07) * 20) / 20;
      const autoYMin = Math.max(0, Math.floor((rawYMin - ySpanRaw * 0.06) * 20) / 20);
      const autoYMax = Math.ceil((rawYMax + ySpanRaw * 0.08) * 20) / 20;

      const xMin = ui.zoom ? ui.zoom.xMin : autoXMin;
      const xMax = ui.zoom ? ui.zoom.xMax : autoXMax;
      const yMin = ui.zoom ? ui.zoom.yMin : autoYMin;
      const yMax = ui.zoom ? ui.zoom.yMax : autoYMax;

      const sxMin = tx(xMin), sxMax = Math.max(sxMin + 1e-4, tx(xMax));
      const syMin = ty(yMin), syMax = Math.max(syMin + 1e-4, ty(yMax));
      CHART_META = {
        W, H, PL, PR, PT, PB, PW, PH, sxMin, sxMax, syMin, syMax, isSqrt,
        xMin, xMax, yMin, yMax,
        autoBounds: { xMin: autoXMin, xMax: autoXMax, yMin: autoYMin, yMax: autoYMax },
      };
      const px = v => PL + ((tx(v) - sxMin) / (sxMax - sxMin)) * PW;
      const py = v => PT + PH - ((ty(v) - syMin) / (syMax - syMin)) * PH;

      const xStep = niceStep(xMax - xMin, isMob ? 5 : 8);
      const yStep = niceStep(yMax - yMin, isMob ? 5 : 7);

      let gridHtml = "";
      const startTickX = Math.ceil(xMin / xStep) * xStep;
      for (let v = startTickX; v <= xMax + 1e-6; v += xStep) {
        const vv = Number(v.toFixed(2));
        const xPos = px(vv);
        if (xPos < PL - 2 || xPos > PL + PW + 2) continue;
        gridHtml += `<line x1="${xPos.toFixed(1)}" y1="${PT}" x2="${xPos.toFixed(1)}" y2="${PT + PH}" stroke="currentColor" stroke-opacity="0.08" shape-rendering="crispEdges" />`;
        gridHtml += `<text x="${xPos.toFixed(1)}" y="${PT + PH + 16}" text-anchor="middle" font-size="${isMob ? 9.5 : 10.5}" font-weight="600" fill="var(--muted)">${vv.toFixed(xStep < 0.1 ? 2 : 1)}</text>`;
      }

      const startTickY = Math.ceil(yMin / yStep) * yStep;
      for (let v = startTickY; v <= yMax + 1e-6; v += yStep) {
        const vv = Number(v.toFixed(2));
        const yPos = py(vv);
        if (yPos < PT - 2 || yPos > PT + PH + 2) continue;
        gridHtml += `<line x1="${PL}" y1="${yPos.toFixed(1)}" x2="${PL + PW}" y2="${yPos.toFixed(1)}" stroke="currentColor" stroke-opacity="0.08" shape-rendering="crispEdges" />`;
        gridHtml += `<text x="${PL - 6}" y="${(yPos + 3.5).toFixed(1)}" text-anchor="end" font-size="${isMob ? 9.5 : 10.5}" font-weight="600" fill="var(--muted)">${vv.toFixed(2)}</text>`;
      }

      // Mean crosshair guides + quadrant hints
      const meanR = rVals.reduce((s, v) => s + v, 0) / rows.length;
      const meanY = yVals.reduce((s, v) => s + v, 0) / rows.length;
      const mxPx = px(meanR);
      const myPx = py(meanY);
      const guidesHtml = `
        <line x1="${mxPx.toFixed(1)}" y1="${PT}" x2="${mxPx.toFixed(1)}" y2="${PT + PH}" stroke="var(--muted)" stroke-width="1.1" stroke-dasharray="4 3" stroke-opacity="0.45" shape-rendering="crispEdges" />
        <line x1="${PL}" y1="${myPx.toFixed(1)}" x2="${PL + PW}" y2="${myPx.toFixed(1)}" stroke="var(--muted)" stroke-width="1.1" stroke-dasharray="4 3" stroke-opacity="0.45" shape-rendering="crispEdges" />
        <text x="${(PL + PW - 6).toFixed(1)}" y="${(PT + 13).toFixed(1)}" text-anchor="end" font-size="${isMob ? 9 : 10}" font-weight="800" fill="var(--green)" fill-opacity="0.80">HIGH RATING · HIGH xGI</text>
        <text x="${(PL + 6).toFixed(1)}" y="${(PT + 13).toFixed(1)}" text-anchor="start" font-size="${isMob ? 9 : 10}" font-weight="700" fill="var(--muted)" fill-opacity="0.65">HIGH xGI</text>
        <text x="${(PL + PW - 6).toFixed(1)}" y="${(PT + PH - 6).toFixed(1)}" text-anchor="end" font-size="${isMob ? 9 : 10}" font-weight="700" fill="var(--muted)" fill-opacity="0.65">HIGH RATING</text>
      `;

      // Axis labels
      const axisTitleHtml = `
        <text x="${(PL + PW / 2).toFixed(1)}" y="${(H - 6).toFixed(1)}" text-anchor="middle" font-size="${isMob ? 10 : 11}" font-weight="800" fill="var(--muted)">Average Rating${isSqrt ? " (Sqrt Scale)" : ""}</text>
        <text x="12" y="${(PT + PH / 2).toFixed(1)}" text-anchor="middle" font-size="${isMob ? 10 : 11}" font-weight="800" fill="var(--muted)" transform="rotate(-90 12 ${(PT + PH / 2).toFixed(1)})">Expected Goal Involvement / 90</text>
      `;

      // Sort points so big/important/pinned ones render cleanly on top
      const drawOrder = rows.map((d, idx) => ({ d, idx })).filter(({ d }) =>
        !ui.zoom || (d.r >= xMin - 1e-6 && d.r <= xMax + 1e-6 && d.xgi >= yMin - 1e-6 && d.xgi <= yMax + 1e-6)
      ).sort((a, b) => {
        const pa = (a.d.id === ui.pinnedId ? 2 : (ui.hlMyTeam && a.d.isYou ? 1 : 0));
        const pb = (b.d.id === ui.pinnedId ? 2 : (ui.hlMyTeam && b.d.isYou ? 1 : 0));
        return (pa - pb) || (a.d.imp - b.d.imp);
      });
      const visibleRows = drawOrder.map(x => x.d);

      const strokeBase = ui.isLight ? "#ffffff" : "#0f172a";
      const baseOpacity = (isMob && visibleRows.length > 75) ? 0.66 : 0.78;
      const strokeW = isMob ? 0.85 : 1.2;
      let ptsHtml = "";
      const ptsScreen = new Map();
      drawOrder.forEach(({ d, idx }) => {
        const cx = px(d.r);
        const cy = py(d.xgi);
        const dotRad = isMob ? (2.8 + Math.pow(d.imp, 1.15) * 4.8) : d.rad;
        ptsScreen.set(d.id, { cx, cy, dotRad });
        const col = POS_COLORS[d.pos] || "#0284c7";
        const isYouHl = ui.hlMyTeam && d.isYou;
        const isHl = (d.id === ui.pinnedId) || d.isSearchMatch || isYouHl;
        const opacity = (ui.search && !d.isSearchMatch && d.id !== ui.pinnedId) ? 0.25 : (isHl ? 0.96 : baseOpacity);
        const ringHtml = (d.id === ui.pinnedId || d.isSearchMatch)
          ? `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(dotRad + 4).toFixed(1)}" fill="none" stroke="var(--text)" stroke-width="2" />`
          : (isYouHl ? `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(dotRad + 2.8).toFixed(1)}" fill="none" stroke="var(--primary)" stroke-width="1.6" stroke-dasharray="3 2" />` : "");

        const hitHtml = isMob ? `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${Math.max(dotRad + 5, 11).toFixed(1)}" fill="transparent" />` : "";
        let shapeHtml = "";
        if (d.isOtherSample) {
          const rD = dotRad * 1.12;
          const polyPts = `${cx.toFixed(1)},${(cy - rD).toFixed(1)} ${(cx + rD).toFixed(1)},${cy.toFixed(1)} ${cx.toFixed(1)},${(cy + rD).toFixed(1)} ${(cx - rD).toFixed(1)},${cy.toFixed(1)}`;
          shapeHtml = `<polygon points="${polyPts}" fill="${col}" fill-opacity="${opacity}" stroke="${strokeBase}" stroke-width="${strokeW}" />`;
        } else {
          shapeHtml = `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${dotRad.toFixed(1)}" fill="${col}" fill-opacity="${opacity}" stroke="${strokeBase}" stroke-width="${strokeW}" />`;
        }

        ptsHtml += `<g class="xg-pt" data-xgi="${idx}" data-pid="${d.id}">${hitHtml}${ringHtml}${shapeHtml}</g>`;
      });

      // Smart collision-free labels
      const labelPriority = [...visibleRows].sort((a, b) => {
        const pa = (a.id === ui.pinnedId ? 3 : (a.isSearchMatch ? 2 : (ui.hlMyTeam && a.isYou ? 1 : 0)));
        const pb = (b.id === ui.pinnedId ? 3 : (b.isSearchMatch ? 2 : (ui.hlMyTeam && b.isYou ? 1 : 0)));
        if (pa !== pb) return pb - pa;
        return (b.imp + b.xgi * 0.35 + (b.r - meanR) * 0.25) - (a.imp + a.xgi * 0.35 + (a.r - meanR) * 0.25);
      });

      // Reserve quadrant corner caption boxes so player labels never overlap them
      const placedBoxes = [
        { x0: PL + PW - 142, x1: PL + PW - 2, y0: PT + 2, y1: PT + 18 },
        { x0: PL + 2, x1: PL + 64, y0: PT + 2, y1: PT + 18 },
        { x0: PL + PW - 84, x1: PL + PW - 2, y0: PT + PH - 18, y1: PT + PH - 2 },
      ];
      let labelsHtml = "";
      let labelCount = 0;
      const lblFs = isMob ? 8.8 : 9.8;
      const padX = isMob ? 6 : 3;
      const padY = isMob ? 4 : 2;
      const maxLabels = isMob ? (ui.zoom ? 32 : 20) : (ui.labelMode === "all" ? 999 : 140);
      labelPriority.forEach(d => {
        const coords = ptsScreen.get(d.id);
        if (!coords) return;
        const { cx, cy, dotRad } = coords;
        const isYouHl = ui.hlMyTeam && d.isYou;
        const hardForce = (d.id === ui.pinnedId) || d.isSearchMatch;
        if (!hardForce && labelCount >= maxLabels) return;
        if (ui.labelMode === "top" && !hardForce && !isYouHl && d.imp < 0.72) return;

        const wEst = Math.max(28, d.name.length * (lblFs * 0.62) + 6);
        const hEst = lblFs + 3;
        const candOffsets = [
          [0, dotRad + lblFs + 1, "middle"],
          [0, -(dotRad + 4), "middle"],
          [dotRad + 4, 3, "start"],
          [-(dotRad + 4), 3, "end"],
        ];

        let chosen = null;
        for (const [ox, oy, anchor] of candOffsets) {
          const lx = cx + ox;
          const ly = cy + oy;
          const x0 = anchor === "middle" ? (lx - wEst / 2) : (anchor === "start" ? lx : lx - wEst);
          const x1 = x0 + wEst;
          const y0 = ly - hEst;
          const y1 = ly + 2;
          if (x0 < PL + 2 || x1 > PL + PW - 2 || y0 < PT + 2 || y1 > PT + PH - 2) continue;

          if (ui.labelMode !== "all" || !hardForce) {
            const overlaps = placedBoxes.some(b => !(x1 + padX < b.x0 || x0 - padX > b.x1 || y1 + padY < b.y0 || y0 - padY > b.y1));
            if (overlaps && !hardForce) continue;
          }
          chosen = { lx, ly, anchor, x0, x1, y0, y1 };
          break;
        }
        if (!chosen && hardForce) {
          const lx = Math.max(PL + 24, Math.min(PL + PW - 24, cx));
          const ly = Math.max(PT + 14, Math.min(PT + PH - 4, cy + dotRad + lblFs + 1));
          chosen = { lx, ly, anchor: "middle", x0: lx - wEst / 2, x1: lx + wEst / 2, y0: ly - hEst, y1: ly + 2 };
        }
        if (!chosen) return;
        placedBoxes.push(chosen);
        labelCount++;
        const col = hardForce ? "var(--primary)" : "var(--text)";
        const fw = (hardForce || isYouHl) ? "800" : "700";
        labelsHtml += `<text x="${chosen.lx.toFixed(1)}" y="${chosen.ly.toFixed(1)}" text-anchor="${chosen.anchor}" font-size="${lblFs}" font-weight="${fw}" fill="${col}" paint-order="stroke" stroke="var(--card)" stroke-width="2.6" stroke-linejoin="round" style="pointer-events:none;">${esc(d.name)}</text>`;
      });

      const emptyZoomHtml = (ui.zoom && visibleRows.length === 0)
        ? `<text x="${(PL + PW / 2).toFixed(1)}" y="${(PT + PH / 2).toFixed(1)}" text-anchor="middle" font-size="${isMob ? 11.5 : 13}" font-weight="700" fill="var(--muted)">No players in selected area — click Reset Zoom</text>`
        : "";

      return `
        <svg class="xg-svg" id="xg-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Expected Goal Involvement vs Average Rating Scatter Chart">
          <defs><clipPath id="xg-plot-clip"><rect x="${PL}" y="${PT}" width="${PW}" height="${PH}" /></clipPath></defs>
          ${gridHtml}
          <rect x="${PL}" y="${PT}" width="${PW}" height="${PH}" fill="none" stroke="var(--border)" stroke-width="1" shape-rendering="crispEdges" />
          <g clip-path="url(#xg-plot-clip)">
            ${guidesHtml}
            ${ptsHtml}
            ${labelsHtml}
          </g>
          ${emptyZoomHtml}
          <rect id="xg-zoom-rect" class="xg-zoom-rect" x="0" y="0" width="0" height="0" style="display:none;" />
          ${axisTitleHtml}
        </svg>
        <div class="xg-tip" id="xg-tip"></div>
      `;
    }

    function render() {
      saveUi();
      const app = document.getElementById("app");
      if (!app) return;

      const activeRows = buildActiveRows();
      const wMap = activeWindowMap();
      const maxWinMins = getMaxWindowMins(wMap);
      const { autoMins, minMins, minAvg } = effectiveThresholds();
      const tfMeta = TIMEFRAMES.find(t => t.key === ui.tf) || TIMEFRAMES[3];

      const clubs = Object.keys(TEAMS).sort();
      const pinnedRow = ui.pinnedId ? (activeRows.find(r => r.id === ui.pinnedId) || null) : null;
      if (ui.pinnedId && !pinnedRow) ui.pinnedId = null;

      // Table rows filtered by table position tab
      const posCounts = {
        ALL: activeRows.length,
        FW: activeRows.filter(r => r.pos === "FW").length,
        MID: activeRows.filter(r => r.pos === "MID").length,
        DEF: activeRows.filter(r => r.pos === "DEF").length,
      };
      let tblRows = activeRows.filter(r => ui.tblPos === "ALL" || r.pos === ui.tblPos);
      tblRows.sort((a, b) => {
        if (ui.tblSort === "m_ga") {
          const av = a.minsPerGa, bv = b.minsPerGa;
          if (av === null && bv === null) return b.mins - a.mins;
          if (av === null) return 1;
          if (bv === null) return -1;
          return ui.tblAsc ? (av - bv) : (bv - av);
        }
        let va, vb;
        switch (ui.tblSort) {
          case "name": va = a.name; vb = b.name; break;
          case "cost": va = a.cost; vb = b.cost; break;
          case "r": va = a.r; vb = b.r; break;
          case "ga": va = a.g + a.a; vb = b.g + b.a; break;
          case "mins": va = a.mins; vb = b.mins; break;
          case "t100k": va = a.t100k; vb = b.t100k; break;
          case "xgi":
          default: va = a.xgi; vb = b.xgi; break;
        }
        if (typeof va === "string") return ui.tblAsc ? va.localeCompare(vb) : vb.localeCompare(va);
        const diff = ui.tblAsc ? (va - vb) : (vb - va);
        return diff !== 0 ? diff : (b.r - a.r);
      });
      const totalTblCount = tblRows.length;
      const shownTblRows = tblRows.slice(0, ui.tblLimit);

      const th = (col, lbl, cls = "") => {
        const act = ui.tblSort === col;
        const arr = act ? (ui.tblAsc ? " ▲" : " ▼") : "";
        return `<th class="sortable ${cls}" data-sort="${col}">${lbl}${arr}</th>`;
      };

      const tblBodyHtml = shownTblRows.length ? shownTblRows.map(d => {
        const isPin = (ui.pinnedId === d.id);
        const posCol = POS_COLORS[d.pos] || "#0284c7";
        const plTag = d.isOtherSample ? `<span class="badge-pl" title="${d.plPct}% minutes in Premier League">${d.plPct}% PL</span>` : "";
        const youTag = d.isYou ? `<span class="badge-you">YOU</span>` : "";
        const mGiHtml = d.minsPerGa !== null ? `${Math.round(d.minsPerGa)}m` : `<span class="c-muted">—</span>`;
        return `
          <tr class="${isPin ? "is-pinned" : (d.isYou ? "is-myteam" : "")}" data-pick-row="${d.id}">
            <td>
              <div class="p-cell">
                ${crestHTML(d.team, 18)}
                <div class="p-meta">
                  <div class="p-name">
                    <span>${esc(d.name)}</span>
                    <span class="pos-badge" style="background:${posCol};">${esc(d.pos)}</span>
                    ${ycBadgeHTML(d.yc)}${youTag}${plTag}
                  </div>
                  <div class="p-sub">${esc(d.team)} · ${esc(d.ppos)} · £${d.cost.toFixed(1)}m</div>
                </div>
              </div>
            </td>
            <td class="ctr tabular" style="font-weight:800;">${d.r.toFixed(2)}</td>
            <td class="ctr tabular c-primary" style="font-weight:800;">${d.xgi.toFixed(2)}</td>
            <td class="ctr tabular hide-sm">${d.xg.toFixed(2)} / ${d.xa.toFixed(2)}</td>
            <td class="ctr tabular">${d.g + d.a}<span class="hide-sm c-muted" style="font-size:10.5px;"> (${d.g}G ${d.a}A)</span></td>
            <td class="ctr tabular" style="font-weight:700;">${mGiHtml}</td>
            <td class="ctr tabular">${fmtNum(d.mins)}m<span class="hide-sm c-muted" style="font-size:10.5px;"> · ${d.am.toFixed(0)}/g</span></td>
            <td class="ctr tabular">${d.t100k.toFixed(1)}%</td>
          </tr>
        `;
      }).join("") : `<tr><td colspan="8"><div class="empty-box">No players match current filters.</div></td></tr>`;

      const pinBarHtml = pinnedRow ? `
        <div class="pin-bar">
          <span style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;">
            ${crestHTML(pinnedRow.team, 16)}
            <span><b>${esc(pinnedRow.full)}</b> (${esc(pinnedRow.team)} · ${esc(pinnedRow.pos)}/${esc(pinnedRow.ppos)} · £${pinnedRow.cost.toFixed(1)}m)</span>
            <span class="tabular">· Rating <b>${pinnedRow.r.toFixed(2)}</b> · xGI/90 <b class="c-primary">${pinnedRow.xgi.toFixed(2)}</b> (${pinnedRow.xg.toFixed(2)} xG / ${pinnedRow.xa.toFixed(2)} xA)</span>
            <span class="tabular">· ${pinnedRow.g}G+${pinnedRow.a}A · ${fmtNum(pinnedRow.mins)}m (${pinnedRow.mp} apps, ${pinnedRow.am.toFixed(0)}/g) · Top 100K <b>${pinnedRow.t100k.toFixed(1)}%</b>${ui.scope === "all" && pinnedRow.plPct < 99 ? ` · ${pinnedRow.plPct}% PL` : ""}</span>
          </span>
          <button type="button" class="pill-btn" id="btn-unpin" style="padding:2px 8px;font-size:11px;flex-shrink:0;">Unpin</button>
        </div>
      ` : "";

      const winW = window.innerWidth || 1200;
      const isMob = winW <= 640;

      app.innerHTML = `
        ${MY_TEAM_ERR ? `<div class="banner-warn">Team ID error: ${esc(MY_TEAM_ERR)}</div>` : ""}
        <section class="card nav-bar">
          <div class="nav-left">
            <span class="pl-emblem" style="-webkit-mask-image:url('${DATA.pl_icon}');mask-image:url('${DATA.pl_icon}');"></span>
            <span class="nav-title">FPL Player Matrix</span>
            <span class="nav-count-pill tabular">${activeRows.length} players</span>
          </div>
          <div class="upd-meta">Updated: <b>${esc(DATA.updated_at)}</b></div>
        </section>

        <section class="card toolbar">
          ${isMob ? `
            <div class="mob-row">
              <div class="seg mob-grow">
                ${TIMEFRAMES.map(t =>
                  `<button type="button" class="${ui.tf === t.key ? "active" : ""}" data-tf="${t.key}">${t.short}</button>`
                ).join("")}
              </div>
              <div class="seg" title="Switch between all domestic league appearances or Premier League appearances only">
                <button type="button" class="${ui.scope === "all" ? "active" : ""}" data-scope="all">All Leagues</button>
                <button type="button" class="${ui.scope === "pl" ? "active" : ""}" data-scope="pl">PL Only</button>
              </div>
            </div>
            <div class="mob-row">
              <div class="seg mob-grow">
                <button type="button" class="${ui.posGrp === "ALL" ? "active" : ""}" data-pgrp="ALL">All</button>
                <button type="button" class="${ui.posGrp === "DEF" ? "active" : ""}" data-pgrp="DEF">DEF</button>
                <button type="button" class="${ui.posGrp === "MID" ? "active" : ""}" data-pgrp="MID">MID</button>
                <button type="button" class="${ui.posGrp === "FW" ? "active" : ""}" data-pgrp="FW">FW</button>
              </div>
              <button type="button" class="pill-btn ${ui.autoClean ? "clean-on" : ""}" id="btn-autoclean" title="Automatically filters out low-minute cameo anomalies for the selected timeframe">
                Clean ${ui.autoClean ? `≥${autoMins}m` : "Off"}
              </button>
              <div class="seg" title="Linear vs Square-Root axis spacing">
                <button type="button" class="${ui.scale === "linear" ? "active" : ""}" data-scale="linear">Linear</button>
                <button type="button" class="${ui.scale === "sqrt" ? "active" : ""}" data-scale="sqrt">Sqrt</button>
              </div>
            </div>
            <div class="mob-row">
              <select class="sel" id="sel-club" aria-label="Club filter">
                <option value="ALL">All Clubs</option>
                ${clubs.map(c => `<option value="${esc(c)}" ${ui.club === c ? "selected" : ""}>${esc(c)}</option>`).join("")}
              </select>
              <input type="text" class="inp inp-search" id="inp-search" placeholder="Highlight / search..." value="${esc(ui.search)}" />
            </div>
            <div class="mob-row">
              <div class="tid-inline" title="Enter FPL Manager ID (synced with Transfer Room &amp; Ownership Analysis)">
                <input type="text" inputmode="numeric" id="inp-tid" placeholder="Team ID" value="${esc(DATA.active_team_id || "")}" />
                <button type="button" class="tid-btn" id="btn-tid-load">Load</button>
                ${swappedCount > 0 ? `<button type="button" class="tid-btn" id="btn-tid-reset" title="Clear ${swappedCount} simulated transfer(s)">↺</button>` : ""}
              </div>
              ${MY_TEAM_SET.size > 0 ? `<button type="button" class="pill-btn ${ui.onlyMyTeam ? "myteam-on" : ""}" id="btn-myteam">My Team</button>` : ""}
              <button type="button" class="pill-btn ${ui.showMore ? "active" : ""}" id="btn-more">More Filters</button>
            </div>
          ` : `
            <div class="ctrl-row">
              <div class="ctrl-grp">
                <span class="lbl hide-sm">Period</span>
                <div class="seg">
                  ${TIMEFRAMES.map(t =>
                    `<button type="button" class="${ui.tf === t.key ? "active" : ""}" data-tf="${t.key}">${t.label}</button>`
                  ).join("")}
                </div>
                <div class="seg" title="Switch between all domestic league appearances or Premier League appearances only">
                  <button type="button" class="${ui.scope === "all" ? "active" : ""}" data-scope="all">All Leagues</button>
                  <button type="button" class="${ui.scope === "pl" ? "active" : ""}" data-scope="pl">PL Only</button>
                </div>
              </div>
              <div class="ctrl-grp">
                <button type="button" class="pill-btn ${ui.autoClean ? "clean-on" : ""}" id="btn-autoclean" title="Automatically filters out low-minute cameo anomalies for the selected timeframe">
                  Auto-Clean ${ui.autoClean ? `(≥${autoMins}m)` : "(Off)"}
                </button>
                <div class="seg" title="Linear vs Square-Root axis spacing">
                  <button type="button" class="${ui.scale === "linear" ? "active" : ""}" data-scale="linear">Linear</button>
                  <button type="button" class="${ui.scale === "sqrt" ? "active" : ""}" data-scale="sqrt">Sqrt</button>
                </div>
              </div>
            </div>

            <div class="ctrl-row">
              <div class="ctrl-grp">
                <div class="seg">
                  <button type="button" class="${ui.posGrp === "ALL" ? "active" : ""}" data-pgrp="ALL">All</button>
                  <button type="button" class="${ui.posGrp === "DEF" ? "active" : ""}" data-pgrp="DEF">DEF</button>
                  <button type="button" class="${ui.posGrp === "MID" ? "active" : ""}" data-pgrp="MID">MID</button>
                  <button type="button" class="${ui.posGrp === "FW" ? "active" : ""}" data-pgrp="FW">FW</button>
                </div>
                ${ui.scope === "all" ? `
                  <div class="seg hide-sm" title="Filter by share of minutes played in Premier League">
                    <button type="button" class="${ui.origin === "all" ? "active" : ""}" data-origin="all">All Origin</button>
                    <button type="button" class="${ui.origin === "pl50" ? "active" : ""}" data-origin="pl50">PL ≥50%</button>
                    <button type="button" class="${ui.origin === "other50" ? "active" : ""}" data-origin="other50">Other &lt;50%</button>
                  </div>
                ` : ""}
              </div>
              <div class="ctrl-grp" style="flex:1 1 auto;justify-content:flex-end;">
                <select class="sel" id="sel-club" aria-label="Club filter">
                  <option value="ALL">All Clubs</option>
                  ${clubs.map(c => `<option value="${esc(c)}" ${ui.club === c ? "selected" : ""}>${esc(c)}</option>`).join("")}
                </select>
                <input type="text" class="inp inp-search" id="inp-search" placeholder="Highlight / search..." value="${esc(ui.search)}" />
                <div class="tid-inline" title="Enter FPL Manager ID (synced with Transfer Room &amp; Ownership Analysis)">
                  <input type="text" inputmode="numeric" id="inp-tid" placeholder="Team ID" value="${esc(DATA.active_team_id || "")}" />
                  <button type="button" class="tid-btn" id="btn-tid-load">Load</button>
                  ${swappedCount > 0 ? `<button type="button" class="tid-btn" id="btn-tid-reset" title="Clear ${swappedCount} simulated transfer(s)">↺</button>` : ""}
                </div>
                ${MY_TEAM_SET.size > 0 ? `<button type="button" class="pill-btn ${ui.onlyMyTeam ? "myteam-on" : ""}" id="btn-myteam">My Team</button>` : ""}
                <button type="button" class="pill-btn ${ui.showMore ? "active" : ""}" id="btn-more">More Filters</button>
              </div>
            </div>
          `}

          ${ui.showMore ? (() => {
            const cSpan = Math.max(0.5, COST_MAX - COST_MIN);
            const pLeft = Math.max(0, Math.min(100, ((ui.costMin - COST_MIN) / cSpan) * 100));
            const pRight = Math.max(pLeft, Math.min(100, ((ui.costMax - COST_MIN) / cSpan) * 100));
            const minOnTop = ui.costMin >= COST_MAX - 0.5;
            return `
            <div class="more-box">
              <div class="ppos-row">
                <span class="lbl" style="margin-right:4px;">Role:</span>
                <button type="button" class="ppos-pill" id="btn-ppos-all">All</button>
                <button type="button" class="ppos-pill" id="btn-ppos-none">None</button>
                ${SORTED_PPOS.map(pp =>
                  `<button type="button" class="ppos-pill ${ui.selPpos.includes(pp) ? "active" : ""}" data-ppos="${esc(pp)}">${esc(pp)}</button>`
                ).join("")}
                <div style="margin-left:auto;display:inline-flex;align-items:center;flex-wrap:wrap;gap:6px;">
                  ${ui.scope === "all" ? `
                    <div class="seg" title="Filter by share of PL minutes">
                      <button type="button" class="${ui.origin === "all" ? "active" : ""}" data-origin="all">All</button>
                      <button type="button" class="${ui.origin === "pl50" ? "active" : ""}" data-origin="pl50">PL ≥50%</button>
                      <button type="button" class="${ui.origin === "other50" ? "active" : ""}" data-origin="other50">Other</button>
                    </div>
                  ` : ""}
                  <div class="seg" title="Chart player labels">
                    <button type="button" class="${ui.labelMode === "smart" ? "active" : ""}" data-lblmode="smart">Smart</button>
                    <button type="button" class="${ui.labelMode === "top" ? "active" : ""}" data-lblmode="top">Top</button>
                    <button type="button" class="${ui.labelMode === "all" ? "active" : ""}" data-lblmode="all">All</button>
                  </div>
                  <button type="button" class="ppos-pill" id="btn-reset-flt">Reset All</button>
                </div>
              </div>
              <div class="sliders-grid">
                <div class="flt-box">
                  <div class="flt-top"><span>Min Minutes (${esc(tfMeta.short)})</span><b class="tabular" id="lbl-min-mins">≥ ${minMins}m</b></div>
                  <input type="range" class="flt-range" id="rng-min-mins" min="0" max="${maxWinMins}" step="30" value="${Math.min(maxWinMins, minMins)}" />
                </div>
                <div class="flt-box">
                  <div class="flt-top"><span>Min Avg Mins / App</span><b class="tabular" id="lbl-min-avg">≥ ${minAvg}m</b></div>
                  <input type="range" class="flt-range" id="rng-min-avg" min="0" max="90" step="5" value="${minAvg}" />
                </div>
                <div class="flt-box">
                  <div class="flt-top"><span>Min Top 100K Own%</span><b class="tabular" id="lbl-min-own">≥ ${ui.minOwn100k}%</b></div>
                  <input type="range" class="flt-range" id="rng-min-own" min="0" max="50" step="1" value="${ui.minOwn100k}" />
                </div>
                <div class="flt-box">
                  <div class="flt-top"><span>Price Range</span><b class="tabular" id="lbl-price">£${ui.costMin.toFixed(1)}m – £${ui.costMax.toFixed(1)}m</b></div>
                  <div class="price-dual-wrap">
                    <div class="price-rail">
                      <div class="price-fill" id="price-fill" style="left:${pLeft.toFixed(2)}%;width:${Math.max(0, pRight - pLeft).toFixed(2)}%;"></div>
                    </div>
                    <input type="range" class="price-dual-input" id="rng-cmin" min="${COST_MIN}" max="${COST_MAX}" step="0.5" value="${ui.costMin.toFixed(1)}" style="z-index:${minOnTop ? 4 : 3};" />
                    <input type="range" class="price-dual-input" id="rng-cmax" min="${COST_MIN}" max="${COST_MAX}" step="0.5" value="${ui.costMax.toFixed(1)}" style="z-index:${minOnTop ? 3 : 4};" />
                  </div>
                </div>
              </div>
            </div>
          `;
          })() : ""}
        </section>

        <section class="card chart-card" id="chart-card-sec">
          <div class="section-hdr">
            ${isMob
              ? `<span>xGI vs Rating · ${esc(tfMeta.short)} · ${ui.scope === "pl" ? "PL Only" : "All"}</span><span class="tabular">≥${minMins}m</span>`
              : `<span>Expected Goal Involvement vs Average Rating · ${esc(tfMeta.label)} · ${ui.scope === "pl" ? "Premier League Only" : "All Leagues"}</span><span class="tabular">${ui.autoClean ? `Min ≥${minMins}m · Avg ≥${minAvg}m` : `Custom ≥${minMins}m`} · Hover / Tap dot</span>`
            }
          </div>
          <div class="chart-legend">
            <div class="leg-items">
              <span class="leg-item"><span class="leg-dot" style="background:${POS_COLORS.FW};"></span>FW</span>
              <span class="leg-item"><span class="leg-dot" style="background:${POS_COLORS.MID};"></span>MID</span>
              <span class="leg-item"><span class="leg-dot" style="background:${POS_COLORS.DEF};"></span>DEF</span>
              ${ui.scope === "all" ? `<span class="leg-item" style="margin-left:4px;"><span class="leg-diam"></span>&lt;50% PL mins</span>` : ""}
              ${MY_TEAM_SET.size > 0 ? `<button type="button" class="leg-item leg-toggle ${ui.hlMyTeam ? "" : "off"}" id="btn-hl-myteam" title="Click to toggle Your Squad highlight on chart"><span class="leg-dot" style="background:transparent;border:2px dashed var(--primary);"></span>Your Squad</button>` : ""}
            </div>
            <span class="c-muted hide-sm">Drag to zoom · Click player to pin</span>
          </div>
          <div class="focus-bar">
            <div class="seg" title="Quick focus subset to reduce chart clutter">
              <button type="button" class="${ui.focus === "all" ? "active" : ""}" data-focus="all">All (${activeRows.totalUnfocused ?? activeRows.length})</button>
              <button type="button" class="${ui.focus === "top50" ? "active" : ""}" data-focus="top50">Top 50</button>
              <button type="button" class="${ui.focus === "elite" ? "active" : ""}" data-focus="elite">Elite</button>
              <button type="button" class="${ui.focus === "template" ? "active" : ""}" data-focus="template">Template ≥5%</button>
            </div>
            <div class="zoom-ctrl-grp">
              <button type="button" class="z-btn" id="btn-zoom-out" title="Zoom out" ${ui.zoom ? "" : "disabled"}>−</button>
              <button type="button" class="z-btn" id="btn-zoom-in" title="Zoom in (upper-right / center)">+</button>
              ${ui.zoom ? `<button type="button" class="pill-btn active zoom-reset-btn" id="btn-reset-zoom">Reset ↺</button>` : ""}
            </div>
          </div>
          ${pinBarHtml}
          <div class="chart-body" id="xg-chart-wrap">
            ${renderScatterSVG(activeRows)}
          </div>
        </section>

        <section class="card tbl-card">
          <div class="section-hdr">
            <span>Players Breakdown by Position (${totalTblCount})</span>
            <div class="seg" style="text-transform:none;letter-spacing:0;">
              <button type="button" class="${ui.tblPos === "ALL" ? "active" : ""}" data-tpos="ALL">All (${posCounts.ALL})</button>
              <button type="button" class="${ui.tblPos === "FW" ? "active" : ""}" data-tpos="FW">FW (${posCounts.FW})</button>
              <button type="button" class="${ui.tblPos === "MID" ? "active" : ""}" data-tpos="MID">MID (${posCounts.MID})</button>
              <button type="button" class="${ui.tblPos === "DEF" ? "active" : ""}" data-tpos="DEF">DEF (${posCounts.DEF})</button>
            </div>
          </div>
          <div class="tbl-wrap">
            <table class="xg-tbl">
              <thead>
                <tr>
                  ${th("name", "Player")}
                  ${th("r", "Rating", "ctr")}
                  ${th("xgi", "xGI/90", "ctr")}
                  <th class="ctr hide-sm">xG / xA</th>
                  ${th("ga", "G+A", "ctr")}
                  ${th("m_ga", "Mins/GI", "ctr")}
                  ${th("mins", "Mins", "ctr")}
                  ${th("t100k", "100K %", "ctr")}
                </tr>
              </thead>
              <tbody>${tblBodyHtml}</tbody>
            </table>
          </div>
          ${totalTblCount > shownTblRows.length ? `
            <div class="tbl-more">
              <button type="button" class="pill-btn" id="btn-show-more-rows">Show more (${shownTblRows.length} of ${totalTblCount})</button>
            </div>
          ` : ""}
        </section>
      `;

      bindEvents();
      updateFrameHeight();
    }

    function bindEvents() {
      document.querySelectorAll("[data-tf]").forEach(b => b.addEventListener("click", () => {
        ui.tf = b.dataset.tf;
        if (ui.autoClean) {
          ui.minMins = AUTO_MIN_MINS[ui.tf] || 360;
          ui.minAvg = AUTO_MIN_AVG;
        }
        ui.zoom = null;
        render();
      }));
      document.querySelectorAll("[data-scope]").forEach(b => b.addEventListener("click", () => {
        ui.scope = b.dataset.scope;
        ui.zoom = null;
        render();
      }));
      document.querySelectorAll("[data-origin]").forEach(b => b.addEventListener("click", () => {
        ui.origin = b.dataset.origin;
        ui.zoom = null;
        render();
      }));
      const acBtn = document.getElementById("btn-autoclean");
      if (acBtn) acBtn.addEventListener("click", () => {
        ui.autoClean = !ui.autoClean;
        if (ui.autoClean) {
          ui.minMins = AUTO_MIN_MINS[ui.tf] || 360;
          ui.minAvg = AUTO_MIN_AVG;
        } else {
          ui.minMins = 90;
          ui.minAvg = 0;
        }
        ui.zoom = null;
        render();
      });
      document.querySelectorAll("[data-scale]").forEach(b => b.addEventListener("click", () => {
        ui.scale = b.dataset.scale;
        render();
      }));
      document.querySelectorAll("[data-pgrp]").forEach(b => b.addEventListener("click", () => {
        ui.posGrp = b.dataset.pgrp;
        if (["DEF", "MID", "FW"].includes(ui.posGrp)) ui.tblPos = ui.posGrp;
        else ui.tblPos = "ALL";
        ui.zoom = null;
        render();
      }));
      const clubSel = document.getElementById("sel-club");
      if (clubSel) clubSel.addEventListener("change", () => { ui.club = clubSel.value; ui.zoom = null; render(); });
      const searchInp = document.getElementById("inp-search");
      if (searchInp) searchInp.addEventListener("input", () => {
        const pos = searchInp.selectionStart || 0;
        ui.search = searchInp.value;
        render();
        const el = document.getElementById("inp-search");
        if (el) { el.focus(); try { el.setSelectionRange(pos, pos); } catch (_) {} }
      });
      const myBtn = document.getElementById("btn-myteam");
      if (myBtn) myBtn.addEventListener("click", () => { ui.onlyMyTeam = !ui.onlyMyTeam; ui.zoom = null; render(); });
      const tidInp = document.getElementById("inp-tid");
      const tidLoadBtn = document.getElementById("btn-tid-load");
      const applyTeamId = () => {
        if (!tidInp) return;
        const raw = tidInp.value.trim();
        if (raw && !/^\d+$/.test(raw)) { tidInp.focus(); return; }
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
      if (tidLoadBtn) tidLoadBtn.addEventListener("click", applyTeamId);
      if (tidInp) tidInp.addEventListener("keydown", ev => { if (ev.key === "Enter") { ev.preventDefault(); applyTeamId(); } });
      const tidRstBtn = document.getElementById("btn-tid-reset");
      if (tidRstBtn && MY_TEAM) {
        tidRstBtn.addEventListener("click", () => {
          const suffix = `${MY_TEAM.entry_id}_gw${MY_TEAM.picks_gw}`;
          try {
            localStorage.removeItem(`tr_swaps_v1_${suffix}`);
            localStorage.removeItem(`oa_cap_v1_${suffix}`);
          } catch (_) {}
          MY_TEAM_SET = buildMyTeamSet();
          render();
        });
      }
      const moreBtn = document.getElementById("btn-more");
      if (moreBtn) moreBtn.addEventListener("click", () => { ui.showMore = !ui.showMore; render(); });

      // More filters events
      document.querySelectorAll("[data-ppos]").forEach(b => b.addEventListener("click", () => {
        const pp = b.dataset.ppos;
        if (ui.selPpos.includes(pp)) ui.selPpos = ui.selPpos.filter(x => x !== pp);
        else ui.selPpos = [...ui.selPpos, pp];
        render();
      }));
      const pAll = document.getElementById("btn-ppos-all");
      if (pAll) pAll.addEventListener("click", () => { ui.selPpos = [...SORTED_PPOS]; render(); });
      const pNone = document.getElementById("btn-ppos-none");
      if (pNone) pNone.addEventListener("click", () => { ui.selPpos = []; render(); });

      const rMins = document.getElementById("rng-min-mins");
      if (rMins) {
        rMins.addEventListener("input", () => {
          const l = document.getElementById("lbl-min-mins");
          if (l) l.textContent = `≥ ${rMins.value}m`;
        });
        rMins.addEventListener("change", () => {
          ui.autoClean = false;
          ui.minMins = Number(rMins.value);
          render();
        });
      }
      const rAvg = document.getElementById("rng-min-avg");
      if (rAvg) {
        rAvg.addEventListener("input", () => {
          const l = document.getElementById("lbl-min-avg");
          if (l) l.textContent = `≥ ${rAvg.value}m`;
        });
        rAvg.addEventListener("change", () => {
          ui.autoClean = false;
          ui.minAvg = Number(rAvg.value);
          render();
        });
      }
      const rOwn = document.getElementById("rng-min-own");
      if (rOwn) {
        rOwn.addEventListener("input", () => {
          const l = document.getElementById("lbl-min-own");
          if (l) l.textContent = `≥ ${rOwn.value}%`;
        });
        rOwn.addEventListener("change", () => { ui.minOwn100k = Number(rOwn.value); render(); });
      }
      const rCmin = document.getElementById("rng-cmin");
      const rCmax = document.getElementById("rng-cmax");
      const syncPriceUI = (movedMin) => {
        if (!rCmin || !rCmax) return;
        let sv = Number(rCmin.value);
        let ev = Number(rCmax.value);
        if (sv > ev) {
          if (movedMin) { sv = ev; rCmin.value = sv.toFixed(1); }
          else { ev = sv; rCmax.value = ev.toFixed(1); }
        }
        const lbl = document.getElementById("lbl-price");
        if (lbl) lbl.textContent = `£${sv.toFixed(1)}m – £${ev.toFixed(1)}m`;
        const fill = document.getElementById("price-fill");
        const cSpan = Math.max(0.5, COST_MAX - COST_MIN);
        if (fill) {
          const pL = Math.max(0, Math.min(100, ((sv - COST_MIN) / cSpan) * 100));
          const pR = Math.max(pL, Math.min(100, ((ev - COST_MIN) / cSpan) * 100));
          fill.style.left = pL.toFixed(2) + "%";
          fill.style.width = Math.max(0, pR - pL).toFixed(2) + "%";
        }
        const minTop = sv >= COST_MAX - 0.5;
        rCmin.style.zIndex = minTop ? "4" : "3";
        rCmax.style.zIndex = minTop ? "3" : "4";
      };
      if (rCmin) {
        rCmin.addEventListener("input", () => syncPriceUI(true));
        rCmin.addEventListener("change", () => {
          syncPriceUI(true);
          ui.costMin = Number(rCmin.value);
          ui.costMax = Number(rCmax.value);
          render();
        });
      }
      if (rCmax) {
        rCmax.addEventListener("input", () => syncPriceUI(false));
        rCmax.addEventListener("change", () => {
          syncPriceUI(false);
          ui.costMin = Number(rCmin.value);
          ui.costMax = Number(rCmax.value);
          render();
        });
      }
      document.querySelectorAll("[data-lblmode]").forEach(b => b.addEventListener("click", () => {
        ui.labelMode = b.dataset.lblmode;
        render();
      }));
      const rstBtn = document.getElementById("btn-reset-flt");
      if (rstBtn) rstBtn.addEventListener("click", () => {
        ui.tf = "1y"; ui.scope = "all"; ui.origin = "all"; ui.autoClean = true;
        ui.minMins = AUTO_MIN_MINS["1y"]; ui.minAvg = AUTO_MIN_AVG; ui.scale = "sqrt";
        ui.posGrp = "ALL"; ui.club = "ALL"; ui.search = ""; ui.onlyMyTeam = false; ui.hlMyTeam = true;
        ui.focus = (window.innerWidth || 1200) <= 640 ? "top50" : "all";
        ui.selPpos = [...SORTED_PPOS]; ui.costMin = COST_MIN; ui.costMax = COST_MAX;
        ui.minOwn100k = 0; ui.labelMode = "smart"; ui.pinnedId = null; ui.zoom = null; ui.tblPos = "ALL";
        render();
      });
      const hlMyBtn = document.getElementById("btn-hl-myteam");
      if (hlMyBtn) hlMyBtn.addEventListener("click", () => { ui.hlMyTeam = !ui.hlMyTeam; render(); });
      document.querySelectorAll("[data-focus]").forEach(b => b.addEventListener("click", () => {
        ui.focus = b.dataset.focus;
        ui.zoom = null;
        render();
      }));
      const zinBtn = document.getElementById("btn-zoom-in");
      if (zinBtn) zinBtn.addEventListener("click", () => {
        if (!CHART_META) return;
        const { sxMin, sxMax, syMin, syMax, isSqrt } = CHART_META;
        const sxSpan = sxMax - sxMin;
        const sySpan = syMax - syMin;
        const cx = ui.zoom ? (sxMin + sxMax) / 2 : (sxMin + sxSpan * 0.58);
        const cy = ui.zoom ? (syMin + syMax) / 2 : (syMin + sySpan * 0.58);
        const nSpanX = sxSpan * 0.62;
        const nSpanY = sySpan * 0.62;
        let nx0 = cx - nSpanX / 2, nx1 = cx + nSpanX / 2;
        if (nx0 < sxMin) { nx0 = sxMin; nx1 = sxMin + nSpanX; }
        if (nx1 > sxMax) { nx1 = sxMax; nx0 = Math.max(sxMin, sxMax - nSpanX); }
        let ny0 = cy - nSpanY / 2, ny1 = cy + nSpanY / 2;
        if (ny0 < syMin) { ny0 = syMin; ny1 = syMin + nSpanY; }
        if (ny1 > syMax) { ny1 = syMax; ny0 = Math.max(syMin, syMax - nSpanY); }
        const inv = s => isSqrt ? s * s : s;
        ui.zoom = { xMin: inv(nx0), xMax: inv(nx1), yMin: inv(ny0), yMax: inv(ny1) };
        render();
      });
      const zoutBtn = document.getElementById("btn-zoom-out");
      if (zoutBtn) zoutBtn.addEventListener("click", () => {
        if (!ui.zoom || !CHART_META) return;
        const { autoBounds, sxMin, sxMax, syMin, syMax, isSqrt } = CHART_META;
        const tx = v => isSqrt ? Math.sqrt(Math.max(0, v)) : v;
        const aSxMin = tx(autoBounds.xMin), aSxMax = tx(autoBounds.xMax);
        const aSyMin = tx(autoBounds.yMin), aSyMax = tx(autoBounds.yMax);
        const cx = (sxMin + sxMax) / 2, cy = (syMin + syMax) / 2;
        const nSpanX = Math.min(aSxMax - aSxMin, (sxMax - sxMin) * 1.6);
        const nSpanY = Math.min(aSyMax - aSyMin, (syMax - syMin) * 1.6);
        let nx0 = cx - nSpanX / 2, nx1 = cx + nSpanX / 2;
        if (nx0 < aSxMin) { nx0 = aSxMin; nx1 = Math.min(aSxMax, aSxMin + nSpanX); }
        if (nx1 > aSxMax) { nx1 = aSxMax; nx0 = Math.max(aSxMin, aSxMax - nSpanX); }
        let ny0 = cy - nSpanY / 2, ny1 = cy + nSpanY / 2;
        if (ny0 < aSyMin) { ny0 = aSyMin; ny1 = Math.min(aSyMax, aSyMin + nSpanY); }
        if (ny1 > aSyMax) { ny1 = aSyMax; ny0 = Math.max(aSyMin, aSyMax - nSpanY); }
        if ((nx1 - nx0) >= (aSxMax - aSxMin) * 0.96 && (ny1 - ny0) >= (aSyMax - aSyMin) * 0.96) {
          ui.zoom = null;
        } else {
          const inv = s => isSqrt ? s * s : s;
          ui.zoom = { xMin: inv(nx0), xMax: inv(nx1), yMin: inv(ny0), yMax: inv(ny1) };
        }
        render();
      });
      const rstZoomBtn = document.getElementById("btn-reset-zoom");
      if (rstZoomBtn) rstZoomBtn.addEventListener("click", () => { ui.zoom = null; render(); });

      const unpin = document.getElementById("btn-unpin");
      if (unpin) unpin.addEventListener("click", () => { ui.pinnedId = null; render(); });

      // Table interactions
      document.querySelectorAll("[data-tpos]").forEach(b => b.addEventListener("click", () => {
        ui.tblPos = b.dataset.tpos;
        ui.tblLimit = 60;
        render();
      }));
      document.querySelectorAll("th[data-sort]").forEach(th => th.addEventListener("click", () => {
        const col = th.dataset.sort;
        if (ui.tblSort === col) ui.tblAsc = !ui.tblAsc;
        else { ui.tblSort = col; ui.tblAsc = (col === "name" || col === "m_ga"); }
        render();
      }));
      document.querySelectorAll("tr[data-pick-row]").forEach(tr => tr.addEventListener("click", () => {
        const pid = Number(tr.dataset.pickRow);
        ui.pinnedId = (ui.pinnedId === pid) ? null : pid;
        render();
        const chartSec = document.getElementById("chart-card-sec");
        if (chartSec && ui.pinnedId) chartSec.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }));
      const moreRowsBtn = document.getElementById("btn-show-more-rows");
      if (moreRowsBtn) moreRowsBtn.addEventListener("click", () => { ui.tblLimit += 80; render(); });

      // Chart Hover / Tap tooltip
      const wrap = document.getElementById("xg-chart-wrap");
      const tip = document.getElementById("xg-tip");
      if (wrap && tip) {
        const showTip = (idx, clientX, clientY) => {
          const d = HOVER_ROWS[idx];
          if (!d) return;
          const posCol = POS_COLORS[d.pos] || "#0284c7";
          const originTxt = ui.scope === "pl" ? "Premier League" : (d.plPct >= 99 ? "Premier League" : `All Leagues · ${d.plPct}% PL`);
          tip.innerHTML = `
            <div class="xg-tip-hdr">
              ${crestHTML(d.team, 22)}
              <div style="min-width:0;flex:1;">
                <div class="xg-tip-name">${esc(d.full)} ${ycBadgeHTML(d.yc)}</div>
                <div class="xg-tip-sub">${esc(d.team)} · <span style="color:${posCol};font-weight:800;">${esc(d.pos)}</span> (${esc(d.ppos)}) · £${d.cost.toFixed(1)}m</div>
                ${ycRiskInfo(d.yc) ? `<div style="font-size:10.3px;font-weight:700;color:var(--amber);margin-top:2px;">⚠ ${esc(ycRiskInfo(d.yc))}</div>` : ""}
              </div>
            </div>
            <div class="xg-tip-grid">
              <div class="xg-tip-kv"><span class="xg-tip-k">Avg Rating</span><span class="xg-tip-v tabular">${d.r.toFixed(2)}</span></div>
              <div class="xg-tip-kv"><span class="xg-tip-k">xGI / 90</span><span class="xg-tip-v tabular c-primary">${d.xgi.toFixed(2)}</span></div>
              <div class="xg-tip-kv"><span class="xg-tip-k">xG / 90</span><span class="xg-tip-v tabular">${d.xg.toFixed(2)}</span></div>
              <div class="xg-tip-kv"><span class="xg-tip-k">xA / 90</span><span class="xg-tip-v tabular">${d.xa.toFixed(2)}</span></div>
              <div class="xg-tip-kv"><span class="xg-tip-k">G + A</span><span class="xg-tip-v tabular">${d.g}G + ${d.a}A</span></div>
              <div class="xg-tip-kv"><span class="xg-tip-k">Mins / GI</span><span class="xg-tip-v tabular">${d.minsPerGa !== null ? Math.round(d.minsPerGa) + "m" : "—"}</span></div>
              <div class="xg-tip-kv"><span class="xg-tip-k">Minutes</span><span class="xg-tip-v tabular">${fmtNum(d.mins)}m</span></div>
              <div class="xg-tip-kv"><span class="xg-tip-k">Apps</span><span class="xg-tip-v tabular">${d.mp} (${d.am.toFixed(0)}m)</span></div>
            </div>
            <div class="xg-tip-foot">
              <span>Top 100K: <b style="color:var(--text);">${d.t100k.toFixed(1)}%</b> · 10K: ${d.t10k.toFixed(1)}%</span>
              <span>${esc(originTxt)}</span>
            </div>
          `;
          tip.style.display = "block";
          const box = wrap.getBoundingClientRect();
          const tipW = tip.offsetWidth || 240;
          const tipH = tip.offsetHeight || 135;
          let leftPx = (clientX - box.left) + 14;
          if (leftPx + tipW > box.width - 8) leftPx = (clientX - box.left) - tipW - 14;
          leftPx = Math.max(6, Math.min(box.width - tipW - 6, leftPx));
          let topPx = (clientY - box.top) - tipH / 2;
          topPx = Math.max(6, Math.min(box.height - tipH - 6, topPx));
          tip.style.left = Math.round(leftPx) + "px";
          tip.style.top = Math.round(topPx) + "px";
        };
        const hideTip = () => { tip.style.display = "none"; };
        let justDragged = false;
        wrap.querySelectorAll(".xg-pt").forEach(g => {
          g.addEventListener("mouseenter", ev => showTip(Number(g.dataset.xgi), ev.clientX, ev.clientY));
          g.addEventListener("mousemove", ev => showTip(Number(g.dataset.xgi), ev.clientX, ev.clientY));
          g.addEventListener("mouseleave", hideTip);
          g.addEventListener("click", ev => {
            if (justDragged) return;
            ev.stopPropagation();
            const pid = Number(g.dataset.pid);
            showTip(Number(g.dataset.xgi), ev.clientX, ev.clientY);
            ui.pinnedId = (ui.pinnedId === pid) ? null : pid;
            render();
          });
        });
        wrap.addEventListener("mouseleave", hideTip);
        wrap.addEventListener("click", () => { if (!justDragged) hideTip(); });

        const svg = document.getElementById("xg-svg");
        const zRect = document.getElementById("xg-zoom-rect");
        if (svg && zRect && CHART_META) {
          let dragStart = null;
          let isDragging = false;
          const toSvgPt = (clientX, clientY) => {
            const b = svg.getBoundingClientRect();
            if (!b.width || !b.height) return null;
            const rawX = ((clientX - b.left) / b.width) * CHART_META.W;
            const rawY = ((clientY - b.top) / b.height) * CHART_META.H;
            return {
              x: Math.max(CHART_META.PL, Math.min(CHART_META.PL + CHART_META.PW, rawX)),
              y: Math.max(CHART_META.PT, Math.min(CHART_META.PT + CHART_META.PH, rawY)),
              inPlot: rawX >= CHART_META.PL - 6 && rawX <= CHART_META.PL + CHART_META.PW + 6 &&
                      rawY >= CHART_META.PT - 6 && rawY <= CHART_META.PT + CHART_META.PH + 6,
            };
          };
          svg.addEventListener("pointerdown", ev => {
            if (ev.pointerType === "mouse" && ev.button !== 0) return;
            const pt = toSvgPt(ev.clientX, ev.clientY);
            if (!pt || !pt.inPlot) return;
            dragStart = { x: pt.x, y: pt.y, id: ev.pointerId };
            isDragging = false;
          });
          svg.addEventListener("pointermove", ev => {
            if (!dragStart || ev.pointerId !== dragStart.id) return;
            const pt = toSvgPt(ev.clientX, ev.clientY);
            if (!pt) return;
            const dx = Math.abs(pt.x - dragStart.x);
            const dy = Math.abs(pt.y - dragStart.y);
            if (!isDragging && (dx > 8 || dy > 8)) {
              isDragging = true;
              hideTip();
              try { svg.setPointerCapture(ev.pointerId); } catch (_) {}
            }
            if (isDragging) {
              const bx = Math.min(dragStart.x, pt.x);
              const by = Math.min(dragStart.y, pt.y);
              zRect.setAttribute("x", bx.toFixed(1));
              zRect.setAttribute("y", by.toFixed(1));
              zRect.setAttribute("width", dx.toFixed(1));
              zRect.setAttribute("height", dy.toFixed(1));
              zRect.style.display = "block";
            }
          });
          const endDrag = (ev, cancelled) => {
            if (!dragStart || ev.pointerId !== dragStart.id) return;
            const start = dragStart;
            const wasDragging = isDragging;
            dragStart = null;
            isDragging = false;
            zRect.style.display = "none";
            try { if (svg.hasPointerCapture(ev.pointerId)) svg.releasePointerCapture(ev.pointerId); } catch (_) {}
            if (cancelled || !wasDragging) return;
            const pt = toSvgPt(ev.clientX, ev.clientY);
            if (!pt) return;
            const bx0 = Math.min(start.x, pt.x);
            const by0 = Math.min(start.y, pt.y);
            const bw = Math.abs(pt.x - start.x);
            const bh = Math.abs(pt.y - start.y);
            justDragged = true;
            setTimeout(() => { justDragged = false; }, 0);
            if (bw < 12 || bh < 12) return;
            const { PL, PT, PW, PH, sxMin, sxMax, syMin, syMax, isSqrt } = CHART_META;
            const sx0 = sxMin + ((bx0 - PL) / PW) * (sxMax - sxMin);
            const sx1 = sxMin + ((bx0 + bw - PL) / PW) * (sxMax - sxMin);
            const sy0 = syMin + ((PT + PH - (by0 + bh)) / PH) * (syMax - syMin);
            const sy1 = syMin + ((PT + PH - by0) / PH) * (syMax - syMin);
            const zxMin = isSqrt ? sx0 * sx0 : sx0;
            const zxMax = isSqrt ? sx1 * sx1 : sx1;
            const zyMin = isSqrt ? sy0 * sy0 : sy0;
            const zyMax = isSqrt ? sy1 * sy1 : sy1;
            if (zxMax > zxMin + 1e-4 && zyMax > zyMin + 1e-4) {
              ui.zoom = { xMin: zxMin, xMax: zxMax, yMin: zyMin, yMax: zyMax };
              render();
            }
          };
          svg.addEventListener("pointerup", ev => endDrag(ev, false));
          svg.addEventListener("pointercancel", ev => endDrag(ev, true));
          svg.addEventListener("dblclick", () => {
            if (ui.zoom) { ui.zoom = null; render(); }
          });
        }
      }
    }

    applyTheme(false);
    try {
      new ResizeObserver(() => updateFrameHeight()).observe(document.getElementById("app"));
      const pObs = new MutationObserver(() => applyTheme(true));
      pObs.observe(window.parent.document.documentElement, { attributes: true, attributeFilter: ["class", "style"] });
      pObs.observe(window.parent.document.body, { attributes: true, attributeFilter: ["class", "style"] });
      const stApp = window.parent.document.querySelector('[data-testid="stApp"]');
      if (stApp) pObs.observe(stApp, { attributes: true, attributeFilter: ["class", "style"] });
    } catch (_) {}
    setInterval(() => applyTheme(true), 1200);
    let resizeT = null;
    window.addEventListener("resize", () => { clearTimeout(resizeT); resizeT = setTimeout(() => render(), 130); });
    render();
  </script>
</body>
</html>
"""


def _fetch_latest_scraped_at() -> str:
    try:
        r = requests.get(f"{API_BASE}/fpl_metadata", timeout=5)
        if r.ok:
            return str((r.json() or {}).get("scraped_at") or "")
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_metadata.json")
    if os.path.exists(local_p):
        try:
            with open(local_p, "r", encoding="utf-8") as f:
                return str((json.load(f) or {}).get("scraped_at") or "")
        except Exception:
            pass
    return ""


@st.fragment(run_every=60)
def _watch_data_updates(rendered_ts: str) -> None:
    latest_ts = _fetch_latest_scraped_at()
    if (
        latest_ts
        and rendered_ts
        and latest_ts != rendered_ts
        and st.session_state.get("_xgi_last_refresh_ts") != latest_ts
    ):
        st.session_state["_xgi_last_refresh_ts"] = latest_ts
        load_fpl_metadata.clear()
        load_players_df.clear()
        load_xgi_windows.clear()
        st.rerun(scope="app")


def main() -> None:
    _inject_page_chrome_css()
    try:
        meta = load_fpl_metadata()
        df_players = load_players_df()
        teams_meta = load_team_meta()
        win_data = load_xgi_windows()
    except Exception as e:
        st.error(f"Помилка завантаження даних: {e}")
        st.stop()

    qp_tid = str(st.query_params.get("team_id", "") or "").strip()
    if qp_tid == "clear":
        st.session_state["tr_team_id"] = ""
        st.session_state["oa_team_id_input"] = ""
        st.session_state["tr_team_id_input"] = ""
        st.session_state["xgi_team_err"] = None
        if "team_id" in st.query_params:
            del st.query_params["team_id"]
    elif qp_tid.isdigit() and int(qp_tid) > 0:
        st.session_state["tr_team_id"] = qp_tid
        st.session_state["oa_team_id_input"] = qp_tid
        st.session_state["tr_team_id_input"] = qp_tid
        st.session_state["xgi_team_err"] = None
    elif "tr_team_id" not in st.session_state:
        st.session_state["tr_team_id"] = ""

    def _on_tid_bridge() -> None:
        val = str(st.session_state.get("pm_tid_bridge", "") or "").strip()
        if val == "__CLEAR__":
            st.session_state["tr_team_id"] = ""
            st.session_state["oa_team_id_input"] = ""
            st.session_state["tr_team_id_input"] = ""
            st.session_state["xgi_team_err"] = None
        elif val.isdigit() and int(val) > 0:
            clean = str(int(val))
            st.session_state["tr_team_id"] = clean
            st.session_state["oa_team_id_input"] = clean
            st.session_state["tr_team_id_input"] = clean
            st.session_state["xgi_team_err"] = None

    st.session_state["pm_tid_bridge"] = str(st.session_state.get("tr_team_id", "") or "").strip()
    st.text_input(
        "fpl_tid_bridge",
        key="pm_tid_bridge",
        on_change=_on_tid_bridge,
        label_visibility="collapsed",
    )

    active_tid = str(st.session_state.get("tr_team_id", "") or "").strip()
    my_team_data = None
    my_team_err = st.session_state.get("xgi_team_err")
    if not my_team_err and active_tid.isdigit() and int(active_tid) > 0:
        my_team_data, my_team_err = load_my_team(int(active_tid))

    bundle = build_bundle(
        df_players,
        teams_meta,
        win_data,
        meta,
        my_team_data,
        my_team_err,
        active_tid,
        int(st.session_state.get("tr_clear_swaps_nonce", 0)),
    )
    html = HTML_TEMPLATE.replace("__BUNDLE_JSON__", json.dumps(bundle, ensure_ascii=False))
    components.html(html, height=1420, scrolling=False)
    _watch_data_updates(str(meta.get("scraped_at") or ""))


if __name__ == "__main__":
    main()
