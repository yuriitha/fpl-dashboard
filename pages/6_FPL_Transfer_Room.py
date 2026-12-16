import json
import math
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(
    page_title="FPL Transfer Room",
    layout="wide",
    initial_sidebar_state="expanded",
)

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    _sys.path.insert(0, _ROOT_DIR)

from sidebar_icons import inject_sidebar_icons

inject_sidebar_icons()

API_BASE = os.getenv("FANTASY_API_BASE", "http://198.244.151.163:8000")
LOCAL_STREAMLIT_DIR = "/opt/streamlit"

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

TABS = [
    ("prices", "Price Changes"),
    ("myteam", "My Team"),
    ("history", "Price History"),
    ("activity", "Transfer Activity"),
]
TAB_KEYS = [t[0] for t in TABS]
TAB_LABELS = {k: lbl for k, lbl in TABS}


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
            padding-top: 3.1rem !important;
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
            .block-container,
            [data-testid="stMainBlockContainer"] {
                padding-top: 2.6rem !important;
            }
        }
        @media (max-width: 640px) {
            .block-container,
            [data-testid="stMainBlockContainer"] {
                padding-top: 3.2rem !important;
                padding-left: 0.35rem !important;
                padding-right: 0.35rem !important;
            }
        }
        iframe[title="st.iframe"] {
            width: 100% !important;
            border: none !important;
            background: transparent !important;
        }
        div[data-testid="stElementContainer"]:has(iframe[title="st.iframe"]) {
            margin-top: -0.35rem !important;
        }
        /* Top segmented control polish matching league_dashboard pill style */
        div[data-testid="stSegmentedControl"] {
            width: 100%;
        }
        div[data-testid="stSegmentedControl"] > div[role="radiogroup"] {
            gap: 6px !important;
            background: transparent !important;
            padding: 0 !important;
        }
        div[data-testid="stSegmentedControl"] button {
            border-radius: 8px !important;
            font-weight: 700 !important;
            font-size: 13px !important;
            padding: 6px 14px !important;
        }
        .tr-upd-pill {
            display: inline-flex;
            align-items: center;
            justify-content: flex-end;
            gap: 6px;
            font-size: 12px;
            font-weight: 600;
            opacity: 0.78;
            white-space: nowrap;
            width: 100%;
            padding-top: 6px;
        }
        .tr-upd-dot {
            width: 7px;
            height: 7px;
            border-radius: 999px;
            background: #10b981;
            display: inline-block;
            flex-shrink: 0;
        }
        @media (max-width: 640px) {
            div[data-testid="stSegmentedControl"] > div[role="radiogroup"] {
                display: grid !important;
                grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
                gap: 5px !important;
            }
            div[data-testid="stSegmentedControl"] button {
                font-size: 11.5px !important;
                padding: 6px 8px !important;
                width: 100% !important;
            }
            .tr-upd-pill {
                justify-content: flex-start;
                font-size: 11px;
                padding-top: 0;
                padding-left: 2px;
            }
        }
    </style>
    """,
        unsafe_allow_html=True,
    )


def _format_updated_ts(dt_raw) -> str:
    dt = pd.to_datetime(dt_raw, errors="coerce")
    if pd.isna(dt):
        return ""
    add_min = (5 - (dt.minute % 5)) % 5
    dt_rounded = dt.replace(second=0, microsecond=0) + pd.Timedelta(minutes=add_min)
    return f"{dt_rounded.strftime('%a')}, {dt_rounded.day} {dt_rounded.strftime('%b %H:%M')}"


def _safe_float(val, default: float = 0.0, ndigits: int | None = None) -> float:
    try:
        v = float(val)
        if math.isnan(v) or math.isinf(v):
            return default
        return round(v, ndigits) if ndigits is not None else v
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


@st.cache_data(ttl=86400)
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
                        if pd.notna(raw_fid) and int(float(raw_fid)) != fid:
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


@st.cache_data(ttl=180)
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


@st.cache_data(ttl=180)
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

    needs_ownership = (
        "top_10k" not in df.columns
        or "top_100k" not in df.columns
        or ((df["top_10k"].fillna(0) == 0).all() and (df["top_100k"].fillna(0) == 0).all())
    )
    if needs_ownership:
        for op in [
            os.path.join(_ROOT_DIR, "streamlit", "fpl_ownership.csv"),
            os.path.join(LOCAL_STREAMLIT_DIR, "fpl_ownership.csv"),
        ]:
            if os.path.exists(op):
                try:
                    df_own = pd.read_csv(op)
                    if "fpl_id" in df_own.columns and "id" in df.columns:
                        df["top_10k"] = df["id"].map(dict(zip(df_own["fpl_id"], df_own["top_10k"]))).fillna(0.0)
                        df["top_100k"] = df["id"].map(dict(zip(df_own["fpl_id"], df_own["top_100k"]))).fillna(0.0)
                    break
                except Exception:
                    pass
    return df


@st.cache_data(ttl=180)
def load_transfers_history_df() -> pd.DataFrame:
    try:
        df = pd.read_parquet(f"{API_BASE}/fpl_transfers_history")
        if df is not None:
            return df
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_transfers_history_14d.parquet")
    if os.path.exists(local_p):
        try:
            return pd.read_parquet(local_p)
        except Exception:
            pass
    return pd.DataFrame(columns=["ts", "id", "tin", "tout", "cost", "pcp"])


@st.cache_data(ttl=180)
def load_price_history() -> dict:
    try:
        r = requests.get(f"{API_BASE}/fpl_price_history", timeout=10)
        if r.ok:
            return r.json()
    except Exception:
        pass
    out = {"current_gw": None, "daily_events": [], "gw_movers": [], "season_movers": []}
    ph_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_price_changes_history.json")
    if os.path.exists(ph_p):
        try:
            with open(ph_p, "r", encoding="utf-8") as f:
                out["daily_events"] = json.load(f).get("events", []) or []
        except Exception:
            pass
    return out


@st.cache_data(ttl=120)
def load_my_team(entry_id: int) -> tuple[dict | None, str | None]:
    try:
        r = requests.get(f"{API_BASE}/fpl_my_team/{entry_id}", timeout=14)
        if r.ok:
            return r.json(), None
        try:
            detail = r.json().get("detail") or f"HTTP {r.status_code}"
        except Exception:
            detail = f"HTTP {r.status_code}"
        return None, detail
    except Exception as e:
        return None, str(e)


@st.cache_data(ttl=180)
def build_sparkline_map(th_df: pd.DataFrame) -> dict[int, list[float]]:
    if th_df.empty or "pcp" not in th_df.columns:
        return {}
    df = th_df[["id", "ts", "pcp"]].copy()
    df["ts"] = pd.to_datetime(df["ts"], errors="coerce")
    df = df.dropna(subset=["ts", "id", "pcp"]).sort_values(["id", "ts"])
    if df.empty:
        return {}
    cutoff = df["ts"].max() - pd.Timedelta(hours=24)
    df = df[df["ts"] >= cutoff]
    sparks: dict[int, list[float]] = {}
    for pid, grp in df.groupby("id"):
        vals = [round(float(v), 1) for v in grp["pcp"].tolist() if pd.notna(v) and not math.isinf(float(v))]
        if len(vals) >= 2:
            sparks[int(pid)] = vals[-24:]
    return sparks


def build_players_payload(df: pd.DataFrame, spark_map: dict[int, list[float]]) -> list[dict]:
    players = []
    for _, r in df.iterrows():
        pid = _safe_int(r.get("id"))
        if pid <= 0:
            continue
        pcp = _safe_float(r.get("price_change_percent"), 0.0, 1)
        hr_pct = _safe_float(_safe_float(r.get("price_change_hourly_rate"), 0.0) / 1000.0, 0.0, 2)
        in24 = _safe_int(r.get("transfers_in_24"), 0)
        out24 = _safe_int(r.get("transfers_out_24"), 0)
        players.append({
            "id": pid,
            "name": _safe_str(r.get("web_name") or r.get("full_name")),
            "full": _safe_str(r.get("full_name") or r.get("web_name")),
            "team": _safe_str(r.get("team_short_name")).upper(),
            "pos": _safe_str(r.get("element_type")).upper(),
            "ppos": _safe_str(r.get("Play Pos")),
            "cost": _safe_float(r.get("now_cost"), 0.0, 1),
            "sel": _safe_float(r.get("selected_by_percent"), 0.0, 1),
            "t10k": _safe_float(r.get("top_10k"), 0.0, 1),
            "t100k": _safe_float(r.get("top_100k"), 0.0, 1),
            "in24": in24,
            "out24": out24,
            "net24": in24 - out24,
            "inev": _safe_int(r.get("transfers_in_event"), 0),
            "outev": _safe_int(r.get("transfers_out_event"), 0),
            "pcp": pcp,
            "hr": hr_pct,
            "pp1": _safe_float(r.get("pp1"), pcp, 1),
            "l1": _safe_int(r.get("likelihood1"), 0),
            "pp2": _safe_float(r.get("pp2"), pcp, 1),
            "l2": _safe_int(r.get("likelihood2"), 0),
            "pp3": _safe_float(r.get("pp3"), pcp, 1),
            "l3": _safe_int(r.get("likelihood3"), 0),
            "lock": _safe_str(r.get("price_change_locked_until")),
            "cal": bool(r.get("price_change_calibrating", False)),
            "news": _safe_str(r.get("news")),
            "inj": _safe_str(r.get("injury_name")),
            "ret": _safe_str(r.get("expected_return")),
            "spark": spark_map.get(pid, []),
        })
    return players


@st.cache_data(ttl=180)
def build_activity_series(th_df: pd.DataFrame) -> dict:
    if th_df.empty:
        return {"ts": [], "series": {}}
    df = th_df[["ts", "id", "tin", "tout"]].copy()
    df["ts"] = pd.to_datetime(df["ts"], errors="coerce")
    df = df.dropna(subset=["ts", "id"]).sort_values(["id", "ts"])
    if df.empty:
        return {"ts": [], "series": {}}

    ts_unique = sorted(df["ts"].unique())
    ts_idx_map = {t: i for i, t in enumerate(ts_unique)}
    ts_labels = [pd.Timestamp(t).strftime("%Y-%m-%dT%H:%M") for t in ts_unique]

    df["in_hr"] = df.groupby("id")["tin"].diff().fillna(0).clip(lower=0).astype(int)
    df["out_hr"] = df.groupby("id")["tout"].diff().fillna(0).clip(lower=0).astype(int)
    df["ts_i"] = df["ts"].map(ts_idx_map).astype(int)

    series: dict[str, list[list[int]]] = {}
    for pid, grp in df.groupby("id"):
        active = grp[(grp["in_hr"] > 0) | (grp["out_hr"] > 0)]
        if not active.empty:
            series[str(int(pid))] = [
                [int(r.ts_i), int(r.in_hr), int(r.out_hr)]
                for r in active.itertuples(index=False)
            ]
    return {"ts": ts_labels, "series": series}


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<style>
  :root {
    --bg: #ffffff;
    --card: #ffffff;
    --card-2: #f1f4f9;
    --border: rgba(15, 23, 42, 0.13);
    --text: #1e293b;
    --muted: #64748b;
    --primary: #0284c7;
    --primary-fg: #ffffff;
    --green: #059669;
    --green-soft: rgba(5, 150, 105, 0.13);
    --amber: #b45309;
    --amber-soft: rgba(180, 83, 9, 0.13);
    --red: #be123c;
    --red-soft: rgba(190, 18, 60, 0.13);
    --shadow: 0 2px 10px rgba(15, 23, 42, 0.05);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    background: var(--bg);
    color: var(--text);
    font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 13.5px;
    line-height: 1.4;
    overflow-x: hidden;
  }
  .tabular { font-variant-numeric: tabular-nums; }
  .shell {
    width: 100%;
    max-width: 100%;
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 2px 1px 14px 1px;
  }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: var(--shadow);
  }

  /* KPI Grid */
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px;
  }
  .kpi-card {
    padding: 11px 13px;
    display: flex;
    flex-direction: column;
    gap: 4px;
    cursor: default;
    transition: border-color 0.15s ease, transform 0.12s ease;
  }
  .kpi-card.clickable { cursor: pointer; }
  .kpi-card.clickable:hover { border-color: var(--primary); transform: translateY(-1px); }
  .kpi-card.active-kpi { border-color: var(--primary); background: var(--card-2); }
  .kpi-lbl {
    font-size: 11.5px;
    font-weight: 600;
    color: var(--muted);
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .kpi-val {
    font-size: 21px;
    font-weight: 800;
    letter-spacing: -0.02em;
  }
  .kpi-sub {
    font-size: 11px;
    color: var(--muted);
  }
  .c-green { color: var(--green); }
  .c-red { color: var(--red); }
  .c-amber { color: var(--amber); }
  .c-primary { color: var(--primary); }

  /* Filter Toolbar */
  .toolbar {
    padding: 10px 12px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .ctrl-group {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
  .pill-btn {
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--muted);
    padding: 5px 11px;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
    transition: all 0.14s ease;
    white-space: nowrap;
  }
  .pill-btn:hover { color: var(--text); border-color: var(--primary); }
  .pill-btn.active {
    background: var(--primary);
    color: var(--primary-fg);
    border-color: var(--primary);
  }
  .pill-btn.green.active { background: var(--green); border-color: var(--green); color: #fff; }
  .pill-btn.red.active { background: var(--red); border-color: var(--red); color: #fff; }
  .inp, .sel {
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--text);
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12.5px;
    font-weight: 600;
    font-family: inherit;
    outline: none;
  }
  .inp:focus, .sel:focus { border-color: var(--primary); }
  .inp-search { min-width: 190px; }

  /* Table */
  .tbl-wrap { overflow-x: auto; }
  table.tr-tbl {
    width: 100%;
    border-collapse: collapse;
    font-size: 12.8px;
  }
  table.tr-tbl th {
    text-align: left;
    padding: 9px 10px;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    color: var(--muted);
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
    user-select: none;
  }
  table.tr-tbl th.sortable { cursor: pointer; }
  table.tr-tbl th.sortable:hover { color: var(--text); }
  table.tr-tbl th.num, table.tr-tbl td.num { text-align: right; }
  table.tr-tbl th.ctr, table.tr-tbl td.ctr { text-align: center; }
  table.tr-tbl tbody tr.p-row {
    border-bottom: 1px solid var(--border);
    cursor: pointer;
    transition: background 0.1s ease;
  }
  table.tr-tbl tbody tr.p-row:hover { background: var(--card-2); }
  table.tr-tbl td {
    padding: 8px 10px;
    vertical-align: middle;
    white-space: nowrap;
  }
  .p-cell {
    display: flex;
    align-items: center;
    gap: 9px;
    min-width: 165px;
  }
  .crest-ico {
    position: relative;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 22px;
    height: 22px;
    flex-shrink: 0;
  }
  .crest-img {
    width: 100%;
    height: 100%;
    object-fit: contain;
    display: block;
  }
  .team-dot {
    width: 10px;
    height: 10px;
    border-radius: 999px;
    display: inline-block;
    flex-shrink: 0;
  }
  .p-meta { display: flex; flex-direction: column; line-height: 1.25; }
  .p-name { font-weight: 700; color: var(--text); display: flex; align-items: center; gap: 5px; }
  .p-sub { font-size: 11px; color: var(--muted); font-weight: 600; }
  .badge {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    padding: 1px 6px;
    border-radius: 999px;
    font-size: 10px;
    font-weight: 700;
  }
  .b-lock { background: var(--amber-soft); color: var(--amber); }
  .b-cal { background: var(--card-2); color: var(--muted); border: 1px solid var(--border); }
  .b-inj { background: var(--red-soft); color: var(--red); }
  .b-cap { background: var(--primary); color: var(--primary-fg); }

  /* Progress Bar */
  .prog-wrap {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 3px;
    min-width: 115px;
  }
  .prog-val { font-weight: 800; font-size: 12.5px; }
  .prog-track {
    width: 112px;
    height: 6px;
    border-radius: 999px;
    background: var(--card-2);
    border: 1px solid var(--border);
    overflow: hidden;
    position: relative;
  }
  .prog-fill {
    height: 100%;
    border-radius: 999px;
    transition: width 0.2s ease;
  }
  .fill-pos { background: linear-gradient(90deg, #10b981, #059669); }
  .fill-neg { background: linear-gradient(90deg, #fb7185, #e11d48); }
  .fill-hot { box-shadow: 0 0 8px rgba(16, 185, 129, 0.5); }

  /* Forecast Pill */
  .fc-pill {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 3px 8px;
    border-radius: 7px;
    font-size: 11.5px;
    font-weight: 700;
    border: 1px solid var(--border);
    background: var(--card-2);
  }
  .fc-tonight-pos { background: var(--green-soft); color: var(--green); border-color: rgba(16,185,129,0.35); }
  .fc-tonight-neg { background: var(--red-soft); color: var(--red); border-color: rgba(244,63,94,0.35); }
  .fc-soon { background: var(--amber-soft); color: var(--amber); border-color: rgba(245,158,11,0.35); }

  /* Expandable detail row */
  tr.det-row td {
    background: var(--card-2);
    padding: 9px 14px;
    border-bottom: 1px solid var(--border);
    white-space: normal;
  }
  .det-grid {
    display: flex;
    flex-wrap: wrap;
    gap: 14px;
    align-items: center;
    font-size: 12px;
  }
  .det-item { display: flex; flex-direction: column; gap: 1px; }
  .det-k { font-size: 10.5px; color: var(--muted); font-weight: 700; text-transform: uppercase; }
  .det-v { font-weight: 700; }

  /* Banner & Empty states */
  .banner {
    padding: 10px 14px;
    border-radius: 10px;
    font-size: 12.5px;
    font-weight: 600;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .banner-warn { background: var(--amber-soft); color: var(--amber); border: 1px solid rgba(245,158,11,0.3); }
  .banner-info { background: var(--card-2); color: var(--text); border: 1px solid var(--border); }
  .empty-box {
    padding: 32px 18px;
    text-align: center;
    color: var(--muted);
    font-size: 13px;
  }
  .section-hdr {
    padding: 9px 12px;
    font-size: 12px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    background: var(--card-2);
    border-bottom: 1px solid var(--border);
  }

  /* Price History two-col feed */
  .hist-day-card { padding: 12px 14px; display: flex; flex-direction: column; gap: 10px; }
  .hist-day-hdr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-weight: 800;
    font-size: 13.5px;
    border-bottom: 1px solid var(--border);
    padding-bottom: 7px;
  }
  .hist-cols {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
  .hist-col-hdr {
    font-size: 11.5px;
    font-weight: 800;
    text-transform: uppercase;
    margin-bottom: 6px;
    display: flex;
    align-items: center;
    gap: 5px;
  }
  .hist-list { display: flex; flex-direction: column; gap: 5px; }
  .hist-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 6px 9px;
    border-radius: 8px;
    background: var(--card-2);
    font-size: 12.5px;
  }

  /* Transfer Activity chart */
  .chart-card { padding: 14px; display: flex; flex-direction: column; gap: 12px; }
  .chart-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }
  .chip-row { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .cmp-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 9px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 700;
    background: var(--card-2);
    border: 1px solid var(--border);
  }
  .cmp-dot { width: 8px; height: 8px; border-radius: 999px; display: inline-block; }
  .cmp-x {
    cursor: pointer;
    opacity: 0.7;
    font-weight: 900;
    border: none;
    background: none;
    color: inherit;
    font-size: 13px;
    line-height: 1;
  }
  .cmp-x:hover { opacity: 1; }
  .svg-wrap { position: relative; width: 100%; }
  .chart-tip {
    position: absolute;
    pointer-events: none;
    background: var(--card);
    border: 1px solid var(--border);
    box-shadow: var(--shadow);
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 11.5px;
    z-index: 20;
    display: none;
    min-width: 155px;
  }
  .show-more-bar {
    padding: 10px;
    text-align: center;
    border-top: 1px solid var(--border);
  }

  @media (max-width: 900px) {
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .hide-md { display: none !important; }
  }
  @media (max-width: 640px) {
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; }
    .kpi-card { padding: 8px 10px; }
    .kpi-val { font-size: 17.5px; }
    .hide-sm { display: none !important; }
    .inp-search { min-width: 135px; flex: 1; }
    .hist-cols { grid-template-columns: 1fr; }
    table.tr-tbl td, table.tr-tbl th { padding: 7px 6px; font-size: 12px; }
    .prog-wrap { min-width: 78px; }
    .prog-track { width: 74px; }
    .p-cell { min-width: 130px; gap: 7px; }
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
    const TAB = DATA.tab || "prices";

    const ui = {
      isLight: true,
      themeSig: "",
      // Price changes / My team shared table controls
      dir: "all",       // all | risers | fallers | tonight | locked
      pos: "ALL",
      team: "ALL",
      search: "",
      sortCol: "pcp",
      sortAsc: false,
      showAll: false,
      expandedId: null,
      // Price history
      histView: (DATA.price_history && DATA.price_history.daily_events && DATA.price_history.daily_events.length > 0) ? "daily" : "gw",
      histDir: "all",
      histSearch: "",
      // Transfer activity
      actPlayers: [],
      actMode: "hourly",   // hourly | cumulative
      actWindow: 168,      // 24 | 72 | 168 | 336
      leadTab: "in24",     // in24 | out24 | netIn | netOut
      actSearch: "",
      actTeam: "ALL",
    };

    // Default player for Transfer Activity chart: highest net / total 24h transfers
    if (PLAYERS.length > 0) {
      const topDefault = [...PLAYERS].sort((a, b) => (b.in24 + b.out24) - (a.in24 + a.out24))[0];
      if (topDefault) ui.actPlayers = [topDefault.id];
    }
    const actData = DATA.activity || { ts: [], series: {} };
    if ((actData.ts || []).length <= 30) ui.actWindow = 24;

    function esc(s) {
      return String(s ?? "").replace(/[&<>"']/g, m => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[m]));
    }
    function fmtNum(n) {
      return Number(n || 0).toLocaleString("en-US");
    }
    function fmtSignedPct(v, digits = 1) {
      const n = Number(v || 0);
      return (n > 0 ? "+" : "") + n.toFixed(digits) + "%";
    }
    function fmtSignedInt(n) {
      const v = Math.round(Number(n || 0));
      return (v > 0 ? "+" : "") + fmtNum(v);
    }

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
      r.setProperty("--bg", info.bgStr);
      r.setProperty("--text", info.textStr);
      r.setProperty("--card-2", info.secStr);
      if (info.isLight) {
        r.setProperty("--card", "#ffffff");
        r.setProperty("--border", "rgba(49, 51, 63, 0.15)");
        r.setProperty("--muted", "#555867");
        r.setProperty("--primary", "#0284c7");
        r.setProperty("--primary-fg", "#ffffff");
        r.setProperty("--green", "#059669");
        r.setProperty("--green-soft", "rgba(5, 150, 105, 0.13)");
        r.setProperty("--amber", "#b45309");
        r.setProperty("--amber-soft", "rgba(180, 83, 9, 0.13)");
        r.setProperty("--red", "#be123c");
        r.setProperty("--red-soft", "rgba(190, 18, 60, 0.13)");
      } else {
        r.setProperty("--card", "#161b26");
        r.setProperty("--border", "rgba(250, 250, 250, 0.15)");
        r.setProperty("--muted", "#94a3b8");
        r.setProperty("--primary", "#38bdf8");
        r.setProperty("--primary-fg", "#082f49");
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
      const h = Math.ceil(app.scrollHeight) + 18;
      try { if (window.frameElement) window.frameElement.style.height = h + "px"; } catch (_) {}
      try { window.parent.postMessage({ isStreamlitMessage: true, type: "streamlit:setFrameHeight", height: h }, "*"); } catch (_) {}
    }

    function teamColor(code) {
      const t = TEAMS[code];
      if (!t) return ui.isLight ? "#0284c7" : "#38bdf8";
      return ui.isLight ? t.color_light : t.color_dark;
    }
    function crestHTML(code, size = 22) {
      const t = TEAMS[code];
      const dot = `<span class="team-dot" style="background:${teamColor(code)};"></span>`;
      if (!t || !t.logo) return `<span class="crest-ico" style="width:${size}px;height:${size}px;">${dot}</span>`;
      return `<span class="crest-ico" style="width:${size}px;height:${size}px;"><img class="crest-img" src="${t.logo}" alt="${esc(code)}" onerror="this.style.display='none';this.nextElementSibling.style.display='inline-block';" /><span class="team-dot" style="display:none;background:${teamColor(code)};"></span></span>`;
    }

    function sparklineSVG(arr, pcp) {
      if (!arr || arr.length < 2) {
        return `<span style="color:var(--muted);font-size:11px;" title="24h sparkline collects hourly snapshots">—</span>`;
      }
      const w = 64, h = 22, pad = 2;
      const mn = Math.min(...arr), mx = Math.max(...arr);
      const span = mx - mn;
      const pts = arr.map((v, i) => {
        const x = pad + (i / (arr.length - 1)) * (w - 2 * pad);
        const y = span < 0.05 ? h / 2 : (h - pad) - ((v - mn) / span) * (h - 2 * pad);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      }).join(" ");
      const delta = arr[arr.length - 1] - arr[0];
      const isPos = delta > 0.05 || (Math.abs(delta) <= 0.05 && pcp >= 0);
      const col = isPos ? "var(--green)" : "var(--red)";
      return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="display:block;margin:0 auto;">
        <polyline fill="none" stroke="${col}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" points="${pts}" />
      </svg>`;
    }

    function forecastInfo(p) {
      const a1 = Math.abs(p.pp1), a2 = Math.abs(p.pp2), a3 = Math.abs(p.pp3);
      const al1 = Math.abs(p.l1), al2 = Math.abs(p.l2), al3 = Math.abs(p.l3);
      let label = ">3d", cls = "";
      if (a1 >= 100 || al1 >= 4) {
        label = "Tonight";
        cls = p.pp1 >= 0 ? "fc-tonight-pos" : "fc-tonight-neg";
      } else if (a2 >= 98 || al2 >= 4) {
        label = "2 days";
        cls = "fc-soon";
      } else if (a3 >= 98 || al3 >= 4) {
        label = "3 days";
      }
      const valStr = fmtSignedPct(p.pp1, 1);
      return { label, cls, valStr };
    }

    function rateHTML(hr) {
      const v = Number(hr || 0);
      const sign = v > 0 ? "+" : "";
      const col = v > 0.005 ? "c-green" : (v < -0.005 ? "c-red" : "");
      const av = Math.abs(v);
      let chev = "";
      if (av >= 0.45) chev = v > 0 ? " ▲▲▲" : " ▼▼▼";
      else if (av >= 0.15) chev = v > 0 ? " ▲▲" : " ▼▼";
      else if (av >= 0.01) chev = v > 0 ? " ▲" : " ▼";
      return `<span class="tabular ${col}" style="font-weight:700;">${sign}${v.toFixed(2)}%${chev}</span>`;
    }

    function nextPriceWindowText() {
      const now = new Date();
      const target = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), 1, 30, 0));
      if (now.getTime() >= target.getTime()) {
        target.setUTCDate(target.getUTCDate() + 1);
      }
      const diffMs = target.getTime() - now.getTime();
      const hrs = Math.floor(diffMs / 3600000);
      const mins = Math.floor((diffMs % 3600000) / 60000);
      return `${hrs}h ${String(mins).padStart(2, "0")}m`;
    }

    function isTonight(p) {
      return Math.abs(p.pp1) >= 100 || Math.abs(p.l1) >= 4 || Math.abs(p.pcp) >= 97;
    }

    function renderPlayerRows(list, opts = {}) {
      const showAllLimit = opts.limit ? list.slice(0, opts.limit) : list;
      const showCapMap = opts.capMap || null;
      const benchSplit = opts.benchSplit || false;
      let html = "";
      showAllLimit.forEach((p, idx) => {
        if (benchSplit && idx === 11) {
          html += `<tr><td colspan="9" class="section-hdr">Substitutes</td></tr>`;
        }
        const posPct = Math.min(100, Math.abs(p.pcp));
        const isPos = p.pcp >= 0;
        const fc = forecastInfo(p);
        const capInfo = showCapMap ? showCapMap[p.id] : null;
        const capBadge = capInfo && capInfo.is_captain
          ? `<span class="badge b-cap">C</span>`
          : (capInfo && capInfo.is_vice_captain ? `<span class="badge b-cap" style="opacity:0.78">VC</span>` : "");
        const lockBadge = p.lock ? `<span class="badge b-lock" title="Locked until ${esc(p.lock)}">🔒</span>` : "";
        const calBadge = p.cal ? `<span class="badge b-cal" title="Calibrating">⏳</span>` : "";
        const injBadge = (p.news || p.inj) ? `<span class="badge b-inj" title="${esc(p.inj || p.news)}">!</span>` : "";

        html += `
          <tr class="p-row" data-pid="${p.id}">
            <td>
              <div class="p-cell">
                ${crestHTML(p.team, 22)}
                <div class="p-meta">
                  <div class="p-name">${esc(p.name)} ${capBadge}${lockBadge}${calBadge}${injBadge}</div>
                  <div class="p-sub">${esc(p.team)} · ${esc(p.pos)} · <span class="tabular">£${p.cost.toFixed(1)}m</span></div>
                </div>
              </div>
            </td>
            <td class="ctr hide-sm">${sparklineSVG(p.spark, p.pcp)}</td>
            <td class="num">
              <div class="prog-wrap">
                <span class="prog-val tabular ${isPos ? "c-green" : "c-red"}">${fmtSignedPct(p.pcp, 1)}</span>
                <div class="prog-track">
                  <div class="prog-fill ${isPos ? "fill-pos" : "fill-neg"} ${posPct >= 99 ? "fill-hot" : ""}" style="width:${posPct.toFixed(1)}%"></div>
                </div>
              </div>
            </td>
            <td class="num hide-sm">${rateHTML(p.hr)}</td>
            <td class="ctr">
              <span class="fc-pill tabular ${fc.cls}">${fc.valStr} <span style="opacity:0.78;font-weight:600">· ${fc.label}</span></span>
            </td>
            <td class="num tabular hide-md ${p.in24 > 0 ? "c-green" : ""}">${fmtNum(p.in24)}</td>
            <td class="num tabular hide-md ${p.out24 > 0 ? "c-red" : ""}">${fmtNum(p.out24)}</td>
            <td class="num tabular hide-md">${p.sel.toFixed(1)}%</td>
            <td class="num tabular hide-md">${p.t10k.toFixed(1)}%</td>
          </tr>
        `;
        if (ui.expandedId === p.id) {
          html += `
            <tr class="det-row">
              <td colspan="9">
                <div class="det-grid">
                  <div class="det-item"><span class="det-k">Full Name</span><span class="det-v">${esc(p.full)} (${esc(p.ppos || p.pos)})</span></div>
                  <div class="det-item"><span class="det-k">Day 1 / 2 / 3 Forecast</span><span class="det-v tabular">${fmtSignedPct(p.pp1)} (${p.l1}) · ${fmtSignedPct(p.pp2)} (${p.l2}) · ${fmtSignedPct(p.pp3)} (${p.l3})</span></div>
                  <div class="det-item"><span class="det-k">24h Transfers (In / Out / Net)</span><span class="det-v tabular">+${fmtNum(p.in24)} / -${fmtNum(p.out24)} / ${fmtSignedInt(p.net24)}</span></div>
                  <div class="det-item"><span class="det-k">GW Transfers (In / Out)</span><span class="det-v tabular">+${fmtNum(p.inev)} / -${fmtNum(p.outev)}</span></div>
                  <div class="det-item"><span class="det-k">Ownership (All / T10k / T100k)</span><span class="det-v tabular">${p.sel.toFixed(1)}% / ${p.t10k.toFixed(1)}% / ${p.t100k.toFixed(1)}%</span></div>
                  ${p.lock ? `<div class="det-item"><span class="det-k">Locked Until</span><span class="det-v c-amber">${esc(p.lock)}</span></div>` : ""}
                  ${(p.inj || p.news) ? `<div class="det-item"><span class="det-k">Status / News</span><span class="det-v c-red">${esc(p.inj ? (p.inj + (p.ret ? " (" + p.ret + ")" : "")) : p.news)}</span></div>` : ""}
                </div>
              </td>
            </tr>
          `;
        }
      });
      return html;
    }

    function thSort(col, label, cls = "") {
      const arrow = ui.sortCol === col ? (ui.sortAsc ? " ↑" : " ↓") : "";
      return `<th class="sortable ${cls}" data-sort="${col}">${label}${arrow}</th>`;
    }

    function renderPriceChangesTab() {
      const risesTonight = PLAYERS.filter(p => (p.pp1 >= 100 || p.l1 >= 4) && p.pp1 > 0).length;
      const fallsTonight = PLAYERS.filter(p => (p.pp1 <= -100 || p.l1 <= -4) && p.pp1 < 0).length;
      const lockedCount = PLAYERS.filter(p => Boolean(p.lock)).length;

      const teamOpts = Object.keys(TEAMS).sort().map(c =>
        `<option value="${c}" ${ui.team === c ? "selected" : ""}>${c}</option>`
      ).join("");

      let list = PLAYERS.filter(p => {
        if (ui.dir === "risers" && p.pcp <= 0) return false;
        if (ui.dir === "fallers" && p.pcp >= 0) return false;
        if (ui.dir === "tonight" && !isTonight(p)) return false;
        if (ui.dir === "locked" && !p.lock) return false;
        if (ui.pos !== "ALL" && p.pos !== ui.pos) return false;
        if (ui.team !== "ALL" && p.team !== ui.team) return false;
        if (ui.search) {
          const q = ui.search.toLowerCase();
          if (!p.name.toLowerCase().includes(q) && !p.full.toLowerCase().includes(q) && !p.team.toLowerCase().includes(q)) return false;
        }
        return true;
      });

      list.sort((a, b) => {
        let va = a[ui.sortCol], vb = b[ui.sortCol];
        if (ui.sortCol === "name") {
          return ui.sortAsc ? String(va).localeCompare(String(vb)) : String(vb).localeCompare(String(va));
        }
        va = Number(va || 0); vb = Number(vb || 0);
        return ui.sortAsc ? va - vb : vb - va;
      });

      const limit = (ui.showAll || ui.search || ui.team !== "ALL" || ui.dir === "tonight" || ui.dir === "locked") ? 0 : 80;
      const rowsHtml = renderPlayerRows(list, { limit });

      return `
        <div class="kpi-grid">
          <div class="card kpi-card clickable ${ui.dir === "risers" ? "active-kpi" : ""}" data-kpi-dir="risers">
            <div class="kpi-lbl"><span>Likely Rises Tonight</span><span>▲</span></div>
            <div class="kpi-val c-green tabular">${risesTonight}</div>
            <div class="kpi-sub">Near or above +100% threshold</div>
          </div>
          <div class="card kpi-card clickable ${ui.dir === "fallers" ? "active-kpi" : ""}" data-kpi-dir="fallers">
            <div class="kpi-lbl"><span>Likely Falls Tonight</span><span>▼</span></div>
            <div class="kpi-val c-red tabular">${fallsTonight}</div>
            <div class="kpi-sub">Near or below -100% threshold</div>
          </div>
          <div class="card kpi-card clickable ${ui.dir === "locked" ? "active-kpi" : ""}" data-kpi-dir="locked">
            <div class="kpi-lbl"><span>Price Locked</span><span>🔒</span></div>
            <div class="kpi-val c-amber tabular">${lockedCount}</div>
            <div class="kpi-sub">Protected until flag clears</div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Next Price Change</span><span>⏱</span></div>
            <div class="kpi-val c-primary tabular" id="countdown-val">${nextPriceWindowText()}</div>
            <div class="kpi-sub">${PLAYERS.length} players tracked · GW${DATA.current_gw || "-"}</div>
          </div>
        </div>

        <div class="card toolbar">
          <div class="ctrl-group">
            <button type="button" class="pill-btn ${ui.dir === "all" ? "active" : ""}" data-dir="all">All</button>
            <button type="button" class="pill-btn green ${ui.dir === "risers" ? "active" : ""}" data-dir="risers">Risers ▲</button>
            <button type="button" class="pill-btn red ${ui.dir === "fallers" ? "active" : ""}" data-dir="fallers">Fallers ▼</button>
            <button type="button" class="pill-btn ${ui.dir === "tonight" ? "active" : ""}" data-dir="tonight">Tonight</button>
            <button type="button" class="pill-btn ${ui.dir === "locked" ? "active" : ""}" data-dir="locked">Locked</button>
          </div>
          <div class="ctrl-group">
            ${["ALL","GK","DEF","MID","FW"].map(pos => `<button type="button" class="pill-btn ${ui.pos === pos ? "active" : ""}" data-pos="${pos}">${pos === "ALL" ? "All Pos" : pos}</button>`).join("")}
            <select class="sel" id="team-sel">
              <option value="ALL">All Teams</option>
              ${teamOpts}
            </select>
            <input type="text" class="inp inp-search" id="pc-search" placeholder="Search player or club..." value="${esc(ui.search)}" />
          </div>
        </div>

        <div class="card">
          <div class="tbl-wrap">
            <table class="tr-tbl">
              <thead>
                <tr>
                  ${thSort("name", "Player")}
                  <th class="ctr hide-sm">24h Trend</th>
                  ${thSort("pcp", "Progress", "num")}
                  ${thSort("hr", "Per hr", "num hide-sm")}
                  ${thSort("pp1", "Forecast", "ctr")}
                  ${thSort("in24", "In 24", "num hide-md")}
                  ${thSort("out24", "Out 24", "num hide-md")}
                  ${thSort("sel", "Sel%", "num hide-md")}
                  ${thSort("t10k", "Top 10k", "num hide-md")}
                </tr>
              </thead>
              <tbody>
                ${rowsHtml || `<tr><td colspan="9" class="empty-box">No players match your filters.</td></tr>`}
              </tbody>
            </table>
          </div>
          ${(limit > 0 && list.length > limit) ? `
            <div class="show-more-bar">
              <button type="button" class="pill-btn" id="btn-show-all">Show all ${list.length} players</button>
            </div>
          ` : (ui.showAll && list.length > 80 ? `
            <div class="show-more-bar">
              <button type="button" class="pill-btn" id="btn-show-less">Show top 80</button>
            </div>
          ` : "")}
        </div>
      `;
    }

    function renderMyTeamTab() {
      const mt = DATA.my_team;
      const err = DATA.my_team_error;
      if (err) {
        return `<div class="card"><div class="banner banner-warn">⚠️ Could not load Manager ID: ${esc(err)}</div></div>`;
      }
      if (!mt) {
        return `
          <div class="card empty-box">
            Enter your official <b>FPL Manager ID</b> above and click <b>Load Team</b> to inspect price-change risk for your squad.<br/>
            <span style="font-size:11.5px;">Tip: if Free Hit is active in the current Gameweek, your permanent squad from the previous Gameweek is loaded automatically.</span>
          </div>
        `;
      }
      const picks = [...(mt.picks || [])].sort((a, b) => a.position - b.position);
      const capMap = Object.fromEntries(picks.map(pk => [pk.element, pk]));
      const squadPlayers = picks.map(pk => PMAP[pk.element]).filter(Boolean);

      const nearRise = squadPlayers.filter(p => p.pcp >= 75 || p.pp1 >= 90).length;
      const nearFall = squadPlayers.filter(p => p.pcp <= -75 || p.pp1 <= -90).length;

      const fhBanner = mt.free_hit_active
        ? `<div class="banner banner-warn">⚡ Free Hit active in GW${mt.current_gw} — showing your permanent <b>GW${mt.picks_gw}</b> squad (price changes apply to your permanent squad).</div>`
        : "";

      return `
        ${fhBanner}
        <div class="kpi-grid">
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>${esc(mt.team_name || "Manager Squad")}</span><span>GW${mt.picks_gw}</span></div>
            <div class="kpi-val" style="font-size:17px;">${esc(mt.manager_name)}</div>
            <div class="kpi-sub tabular">Pts: ${fmtNum(mt.overall_points)} · Rank: ${fmtNum(mt.overall_rank)}</div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Squad Value &amp; Bank</span><span>£</span></div>
            <div class="kpi-val tabular">£${Number(mt.team_value || 0).toFixed(1)}m</div>
            <div class="kpi-sub tabular">In the bank: £${Number(mt.bank || 0).toFixed(1)}m</div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Near Price Rise</span><span>▲</span></div>
            <div class="kpi-val c-green tabular">${nearRise}</div>
            <div class="kpi-sub">Progress ≥ +75% or Forecast ≥ +90%</div>
          </div>
          <div class="card kpi-card">
            <div class="kpi-lbl"><span>Near Price Fall</span><span>▼</span></div>
            <div class="kpi-val c-red tabular">${nearFall}</div>
            <div class="kpi-sub">Progress ≤ -75% or Forecast ≤ -90%</div>
          </div>
        </div>

        <div class="card">
          <div class="section-hdr">Starting XI · ${squadPlayers.length} Players Loaded (click row for forecast &amp; transfers)</div>
          <div class="tbl-wrap">
            <table class="tr-tbl">
              <thead>
                <tr>
                  <th>Player</th>
                  <th class="ctr hide-sm">24h Trend</th>
                  <th class="num">Progress</th>
                  <th class="num hide-sm">Per hr</th>
                  <th class="ctr">Forecast</th>
                  <th class="num hide-md">In 24</th>
                  <th class="num hide-md">Out 24</th>
                  <th class="num hide-md">Sel%</th>
                  <th class="num hide-md">Top 10k</th>
                </tr>
              </thead>
              <tbody>
                ${renderPlayerRows(squadPlayers, { capMap, benchSplit: true })}
              </tbody>
            </table>
          </div>
        </div>
      `;
    }

    function renderPriceHistoryTab() {
      const ph = DATA.price_history || {};
      const daily = ph.daily_events || [];
      const gwMovers = ph.gw_movers || [];
      const seasonMovers = ph.season_movers || [];
      const curGw = ph.current_gw || DATA.current_gw || "-";

      const q = ui.histSearch.toLowerCase();
      const filterItem = (item, deltaKey) => {
        const d = Number(item[deltaKey] || 0);
        if (ui.histDir === "rises" && d <= 0) return false;
        if (ui.histDir === "falls" && d >= 0) return false;
        if (q && !String(item.web_name || "").toLowerCase().includes(q) && !String(item.team || "").toLowerCase().includes(q)) return false;
        return true;
      };

      let contentHtml = "";
      if (ui.histView === "daily") {
        const filtered = daily.filter(e => filterItem(e, "delta"));
        if (filtered.length === 0) {
          contentHtml = `
            <div class="card empty-box">
              <b>Daily Price Change Log starts recording automatically from today.</b><br/>
              Every nightly FPL price rise &amp; fall will appear here grouped by date.<br/><br/>
              <button type="button" class="pill-btn active" id="btn-switch-gw-movers">View GW${curGw} &amp; Season Price Movers →</button>
            </div>
          `;
        } else {
          const byDate = {};
          for (const ev of filtered) {
            const d = ev.date || "Unknown";
            (byDate[d] = byDate[d] || []).push(ev);
          }
          const dates = Object.keys(byDate).sort().reverse();
          contentHtml = dates.map(d => {
            const evs = byDate[d];
            const rises = evs.filter(x => x.delta > 0);
            const falls = evs.filter(x => x.delta < 0);
            const rowHTML = (x, isRise) => `
              <div class="hist-item">
                <div style="display:flex;align-items:center;gap:8px;">
                  ${crestHTML(x.team, 18)}
                  <div>
                    <b>${esc(x.web_name)}</b>
                    <span style="font-size:11px;color:var(--muted);margin-left:4px;">${esc(x.team)} · ${esc(x.pos)}</span>
                  </div>
                </div>
                <div class="tabular" style="font-weight:700;">
                  <span style="color:var(--muted);">£${Number(x.old_cost).toFixed(1)}m → </span>
                  <span class="${isRise ? "c-green" : "c-red"}">£${Number(x.new_cost).toFixed(1)}m (${isRise ? "+" : ""}£${Number(x.delta).toFixed(1)}m)</span>
                </div>
              </div>
            `;
            return `
              <div class="card hist-day-card">
                <div class="hist-day-hdr">
                  <span>${esc(d)}</span>
                  <span style="font-size:12px;color:var(--muted);">+${rises.length} Rises · -${falls.length} Falls</span>
                </div>
                <div class="hist-cols">
                  <div>
                    <div class="hist-col-hdr c-green">▲ Price Rises (${rises.length})</div>
                    <div class="hist-list">${rises.length ? rises.map(x => rowHTML(x, true)).join("") : `<div style="font-size:12px;color:var(--muted);">No rises recorded</div>`}</div>
                  </div>
                  <div>
                    <div class="hist-col-hdr c-red">▼ Price Falls (${falls.length})</div>
                    <div class="hist-list">${falls.length ? falls.map(x => rowHTML(x, false)).join("") : `<div style="font-size:12px;color:var(--muted);">No falls recorded</div>`}</div>
                  </div>
                </div>
              </div>
            `;
          }).join("");
        }
      } else {
        const isGw = ui.histView === "gw";
        const deltaKey = isGw ? "gw_change" : "season_change";
        const rawList = isGw ? gwMovers : seasonMovers;
        const filtered = rawList.filter(item => filterItem(item, deltaKey));
        const rises = filtered.filter(x => x[deltaKey] > 0);
        const falls = filtered.filter(x => x[deltaKey] < 0).sort((a, b) => a[deltaKey] - b[deltaKey]);
        const rowHTML = (x, isRise) => `
          <div class="hist-item">
            <div style="display:flex;align-items:center;gap:8px;">
              ${crestHTML(x.team, 18)}
              <div>
                <b>${esc(x.web_name)}</b>
                <span style="font-size:11px;color:var(--muted);margin-left:4px;">${esc(x.team)} · ${esc(x.pos)}</span>
              </div>
            </div>
            <div class="tabular" style="font-weight:700;">
              <span>£${Number(x.now_cost).toFixed(1)}m</span>
              <span class="${isRise ? "c-green" : "c-red"}" style="margin-left:6px;">(${isRise ? "+" : ""}£${Number(x[deltaKey]).toFixed(1)}m)</span>
            </div>
          </div>
        `;
        contentHtml = `
          <div class="card hist-day-card">
            <div class="hist-day-hdr">
              <span>${isGw ? `GW${curGw} Price Movers` : "Season Total Price Movers"}</span>
              <span style="font-size:12px;color:var(--muted);">${rises.length} Risers · ${falls.length} Fallers</span>
            </div>
            <div class="hist-cols">
              <div>
                <div class="hist-col-hdr c-green">▲ Risers (${rises.length})</div>
                <div class="hist-list">${rises.length ? rises.map(x => rowHTML(x, true)).join("") : `<div style="font-size:12px;color:var(--muted);">None</div>`}</div>
              </div>
              <div>
                <div class="hist-col-hdr c-red">▼ Fallers (${falls.length})</div>
                <div class="hist-list">${falls.length ? falls.map(x => rowHTML(x, false)).join("") : `<div style="font-size:12px;color:var(--muted);">None</div>`}</div>
              </div>
            </div>
          </div>
        `;
      }

      return `
        <div class="card toolbar">
          <div class="ctrl-group">
            <button type="button" class="pill-btn ${ui.histView === "daily" ? "active" : ""}" data-hview="daily">Daily Log (${daily.length})</button>
            <button type="button" class="pill-btn ${ui.histView === "gw" ? "active" : ""}" data-hview="gw">GW${curGw} Movers (${gwMovers.length})</button>
            <button type="button" class="pill-btn ${ui.histView === "season" ? "active" : ""}" data-hview="season">Season Movers (${seasonMovers.length})</button>
          </div>
          <div class="ctrl-group">
            <button type="button" class="pill-btn ${ui.histDir === "all" ? "active" : ""}" data-hdir="all">All</button>
            <button type="button" class="pill-btn green ${ui.histDir === "rises" ? "active" : ""}" data-hdir="rises">Rises ▲</button>
            <button type="button" class="pill-btn red ${ui.histDir === "falls" ? "active" : ""}" data-hdir="falls">Falls ▼</button>
            <input type="text" class="inp inp-search" id="hist-search" placeholder="Search player or club..." value="${esc(ui.histSearch)}" />
          </div>
        </div>
        ${contentHtml}
      `;
    }

    function expandPlayerWindow(pid) {
      const ts = actData.ts || [];
      const n = ts.length;
      if (n === 0) return [];
      const startIdx = Math.max(0, n - ui.actWindow);
      const pts = [];
      for (let i = startIdx; i < n; i++) {
        pts.push({ idx: i, label: ts[i], inH: 0, outH: 0, netH: 0 });
      }
      const sparse = (actData.series || {})[String(pid)] || [];
      for (const [ti, inh, outh] of sparse) {
        if (ti >= startIdx && ti < n) {
          const p = pts[ti - startIdx];
          p.inH = inh;
          p.outH = outh;
          p.netH = inh - outh;
        }
      }
      let cIn = 0, cOut = 0;
      for (const p of pts) {
        cIn += p.inH;
        cOut += p.outH;
        p.cumIn = cIn;
        p.cumOut = cOut;
        p.cumNet = cIn - cOut;
      }
      return pts;
    }

    function fmtAxisLabel(iso) {
      if (!iso) return "";
      const [d, hm] = iso.split("T");
      return `${d.slice(5)} ${hm}`;
    }

    const CMP_COLORS = ["#0284c7", "#d97706", "#7c3aed"];

    function buildActivityChartSVG(selectedIds) {
      const tsAll = actData.ts || [];
      if (tsAll.length < 2 || selectedIds.length === 0) {
        return `<div class="empty-box">Collecting hourly transfer snapshots — check back after the next hourly update.</div>`;
      }

      const seriesList = selectedIds.map(pid => ({
        pid,
        player: PMAP[pid],
        pts: expandPlayerWindow(pid),
      }));
      const len = seriesList[0].pts.length;
      if (len === 0) return `<div class="empty-box">No transfer points in this window.</div>`;

      const W = 880, H = 270;
      const pad = { l: 58, r: 16, t: 18, b: 32 };
      const cw = W - pad.l - pad.r;
      const ch = H - pad.t - pad.b;
      const single = seriesList.length === 1;
      const isHourly = ui.actMode === "hourly";

      let minY = 0, maxY = 10;
      if (single) {
        for (const pt of seriesList[0].pts) {
          if (isHourly) {
            maxY = Math.max(maxY, pt.inH);
            minY = Math.min(minY, -pt.outH);
          } else {
            maxY = Math.max(maxY, pt.cumIn, pt.cumNet);
            minY = Math.min(minY, -pt.cumOut, pt.cumNet);
          }
        }
      } else {
        for (const s of seriesList) {
          for (const pt of s.pts) {
            const v = isHourly ? pt.netH : pt.cumNet;
            maxY = Math.max(maxY, v);
            minY = Math.min(minY, v);
          }
        }
      }
      if (maxY === minY) { maxY += 10; minY -= 10; }
      const rangeY = maxY - minY;
      maxY += rangeY * 0.08;
      if (minY < 0) minY -= rangeY * 0.08;
      const totalSpan = maxY - minY || 1;
      const yOf = val => pad.t + ((maxY - val) / totalSpan) * ch;
      const xOf = idx => pad.l + (len === 1 ? cw / 2 : (idx / (len - 1)) * cw);
      const yZero = yOf(0);

      // Grid lines
      const gridTicks = 4;
      let gridHtml = "";
      for (let g = 0; g <= gridTicks; g++) {
        const val = minY + (g / gridTicks) * (maxY - minY);
        const y = yOf(val);
        gridHtml += `<line x1="${pad.l}" y1="${y.toFixed(1)}" x2="${W - pad.r}" y2="${y.toFixed(1)}" stroke="var(--border)" stroke-dasharray="3,3" />`;
        const lbl = Math.abs(val) >= 1000 ? `${(val / 1000).toFixed(1)}k` : Math.round(val);
        gridHtml += `<text x="${pad.l - 7}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="var(--muted)" font-size="10.5" font-weight="600">${lbl}</text>`;
      }
      // Zero axis
      gridHtml += `<line x1="${pad.l}" y1="${yZero.toFixed(1)}" x2="${W - pad.r}" y2="${yZero.toFixed(1)}" stroke="var(--muted)" stroke-opacity="0.45" />`;

      // X ticks (up to 6)
      const xStep = Math.max(1, Math.floor(len / 5));
      for (let i = 0; i < len; i += xStep) {
        const x = xOf(i);
        gridHtml += `<text x="${x.toFixed(1)}" y="${H - 8}" text-anchor="middle" fill="var(--muted)" font-size="10.5" font-weight="600">${fmtAxisLabel(seriesList[0].pts[i].label)}</text>`;
      }

      let bodyHtml = "";
      if (single && isHourly) {
        const pts = seriesList[0].pts;
        const barW = Math.max(2.5, Math.min(18, (cw / len) * 0.66));
        for (let i = 0; i < len; i++) {
          const x = xOf(i) - barW / 2;
          const pt = pts[i];
          if (pt.inH > 0) {
            const yTop = yOf(pt.inH);
            bodyHtml += `<rect x="${x.toFixed(1)}" y="${yTop.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(1, yZero - yTop).toFixed(1)}" rx="1.5" fill="var(--green)" fill-opacity="0.78" />`;
          }
          if (pt.outH > 0) {
            const yBot = yOf(-pt.outH);
            bodyHtml += `<rect x="${x.toFixed(1)}" y="${yZero.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(1, yBot - yZero).toFixed(1)}" rx="1.5" fill="var(--red)" fill-opacity="0.78" />`;
          }
        }
        const netPath = pts.map((pt, i) => `${xOf(i).toFixed(1)},${yOf(pt.netH).toFixed(1)}`).join(" ");
        bodyHtml += `<polyline fill="none" stroke="var(--text)" stroke-width="1.8" stroke-opacity="0.85" points="${netPath}" />`;
      } else if (single && !isHourly) {
        const pts = seriesList[0].pts;
        const inPath = pts.map((pt, i) => `${xOf(i).toFixed(1)},${yOf(pt.cumIn).toFixed(1)}`).join(" ");
        const outPath = pts.map((pt, i) => `${xOf(i).toFixed(1)},${yOf(-pt.cumOut).toFixed(1)}`).join(" ");
        const netPath = pts.map((pt, i) => `${xOf(i).toFixed(1)},${yOf(pt.cumNet).toFixed(1)}`).join(" ");
        bodyHtml += `<polyline fill="none" stroke="var(--green)" stroke-width="2" points="${inPath}" />`;
        bodyHtml += `<polyline fill="none" stroke="var(--red)" stroke-width="2" points="${outPath}" />`;
        bodyHtml += `<polyline fill="none" stroke="var(--primary)" stroke-width="2.4" points="${netPath}" />`;
      } else {
        seriesList.forEach((s, si) => {
          const col = CMP_COLORS[si % CMP_COLORS.length];
          const poly = s.pts.map((pt, i) => `${xOf(i).toFixed(1)},${yOf(isHourly ? pt.netH : pt.cumNet).toFixed(1)}`).join(" ");
          bodyHtml += `<polyline fill="none" stroke="${col}" stroke-width="2.2" points="${poly}" />`;
        });
      }

      // Hover targets
      let hoverHtml = `<line id="act-xhair" x1="-10" y1="${pad.t}" x2="-10" y2="${H - pad.b}" stroke="var(--primary)" stroke-width="1" stroke-dasharray="3,3" style="display:none;" />`;
      const sliceW = cw / len;
      for (let i = 0; i < len; i++) {
        const rx = Math.max(pad.l, xOf(i) - sliceW / 2);
        hoverHtml += `<rect class="act-hit" data-i="${i}" x="${rx.toFixed(1)}" y="${pad.t}" width="${sliceW.toFixed(1)}" height="${ch}" fill="transparent" />`;
      }

      // Legend
      let legendHtml = "";
      if (single && isHourly) {
        legendHtml = `<span style="color:var(--green);font-weight:700;">■ In / hr</span> &nbsp; <span style="color:var(--red);font-weight:700;">■ Out / hr</span> &nbsp; <span style="color:var(--text);font-weight:700;">— Net / hr</span>`;
      } else if (single && !isHourly) {
        legendHtml = `<span style="color:var(--green);font-weight:700;">— Cum. In</span> &nbsp; <span style="color:var(--red);font-weight:700;">— Cum. Out</span> &nbsp; <span style="color:var(--primary);font-weight:700;">— Cum. Net</span>`;
      } else {
        legendHtml = seriesList.map((s, si) =>
          `<span style="color:${CMP_COLORS[si % CMP_COLORS.length]};font-weight:700;">— ${esc(s.player ? s.player.name : s.pid)} (${isHourly ? "Net/hr" : "Cum. Net"})</span>`
        ).join(" &nbsp; ");
      }

      return `
        <div style="font-size:11.5px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;">
          <div>${legendHtml}</div>
          <div style="color:var(--muted);">Hover chart for exact hourly numbers</div>
        </div>
        <div class="svg-wrap" id="act-svg-wrap">
          <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">
            ${gridHtml}
            ${bodyHtml}
            ${hoverHtml}
          </svg>
          <div class="chart-tip" id="act-tip"></div>
        </div>
      `;
    }

    function renderTransferActivityTab() {
      const selIds = ui.actPlayers.filter(id => PMAP[id]);
      const primary = selIds.length ? PMAP[selIds[0]] : null;
      const primaryPts = primary ? expandPlayerWindow(primary.id) : [];
      const peakIn = primaryPts.reduce((mx, pt) => Math.max(mx, pt.inH), 0);
      const peakOut = primaryPts.reduce((mx, pt) => Math.max(mx, pt.outH), 0);

      const playerSelectOpts = [...PLAYERS]
        .sort((a, b) => (b.in24 + b.out24) - (a.in24 + a.out24))
        .map(p => `<option value="${p.id}">${esc(p.name)} (${esc(p.team)}) · Net ${fmtSignedInt(p.net24)}</option>`)
        .join("");

      const chipsHtml = selIds.map((pid, idx) => {
        const p = PMAP[pid];
        return `
          <span class="cmp-chip">
            <span class="cmp-dot" style="background:${CMP_COLORS[idx % CMP_COLORS.length]};"></span>
            ${crestHTML(p.team, 16)}
            <span>${esc(p.name)}</span>
            ${selIds.length > 1 ? `<button type="button" class="cmp-x" data-rm-pid="${pid}" title="Remove">×</button>` : ""}
          </span>
        `;
      }).join("");

      const teamOpts = Object.keys(TEAMS).sort().map(c =>
        `<option value="${c}" ${ui.actTeam === c ? "selected" : ""}>${c}</option>`
      ).join("");

      let leaders = PLAYERS.filter(p => {
        if (ui.actTeam !== "ALL" && p.team !== ui.actTeam) return false;
        if (ui.actSearch) {
          const q = ui.actSearch.toLowerCase();
          if (!p.name.toLowerCase().includes(q) && !p.full.toLowerCase().includes(q) && !p.team.toLowerCase().includes(q)) return false;
        }
        return true;
      });
      if (ui.leadTab === "in24") leaders.sort((a, b) => b.in24 - a.in24);
      else if (ui.leadTab === "out24") leaders.sort((a, b) => b.out24 - a.out24);
      else if (ui.leadTab === "netIn") leaders.sort((a, b) => b.net24 - a.net24);
      else leaders.sort((a, b) => a.net24 - b.net24);

      const leaderRows = leaders.slice(0, 40).map((p, i) => `
        <tr class="p-row" data-act-pid="${p.id}" title="Click to view 14-day chart">
          <td class="ctr tabular" style="color:var(--muted);font-weight:700;">${i + 1}</td>
          <td>
            <div class="p-cell">
              ${crestHTML(p.team, 20)}
              <div class="p-meta">
                <div class="p-name">${esc(p.name)} ${selIds.includes(p.id) ? `<span class="badge b-cap">Chart</span>` : ""}</div>
                <div class="p-sub">${esc(p.team)} · ${esc(p.pos)} · £${p.cost.toFixed(1)}m</div>
              </div>
            </div>
          </td>
          <td class="num tabular c-green" style="font-weight:700;">+${fmtNum(p.in24)}</td>
          <td class="num tabular c-red" style="font-weight:700;">-${fmtNum(p.out24)}</td>
          <td class="num tabular ${p.net24 >= 0 ? "c-green" : "c-red"}" style="font-weight:800;">${fmtSignedInt(p.net24)}</td>
          <td class="num tabular hide-sm">+${fmtNum(p.inev)} / -${fmtNum(p.outev)}</td>
          <td class="num tabular hide-sm ${p.pcp >= 0 ? "c-green" : "c-red"}" style="font-weight:700;">${fmtSignedPct(p.pcp, 1)}</td>
        </tr>
      `).join("");

      return `
        <div class="card chart-card" id="act-chart-anchor">
          <div class="chart-head">
            <div class="chip-row">
              ${chipsHtml}
              <select class="sel" id="act-add-player" style="max-width:230px;">
                <option value="">${selIds.length < 3 ? "+ Select / Compare player (max 3)" : "Replace player..."}</option>
                ${playerSelectOpts}
              </select>
            </div>
            <div class="ctrl-group">
              <button type="button" class="pill-btn ${ui.actMode === "hourly" ? "active" : ""}" data-amode="hourly">Hourly Flow</button>
              <button type="button" class="pill-btn ${ui.actMode === "cumulative" ? "active" : ""}" data-amode="cumulative">Cumulative / Net</button>
              <span style="width:4px;"></span>
              ${[[24,"24h"],[72,"3d"],[168,"7d"],[336,"14d"]].map(([hrs, lbl]) =>
                `<button type="button" class="pill-btn ${ui.actWindow === hrs ? "active" : ""}" data-awin="${hrs}">${lbl}</button>`
              ).join("")}
            </div>
          </div>

          ${primary ? `
            <div class="kpi-grid">
              <div class="card kpi-card">
                <div class="kpi-lbl"><span>In 24h (${esc(primary.name)})</span><span>▲</span></div>
                <div class="kpi-val c-green tabular">+${fmtNum(primary.in24)}</div>
                <div class="kpi-sub tabular">GW Total: +${fmtNum(primary.inev)}</div>
              </div>
              <div class="card kpi-card">
                <div class="kpi-lbl"><span>Out 24h</span><span>▼</span></div>
                <div class="kpi-val c-red tabular">-${fmtNum(primary.out24)}</div>
                <div class="kpi-sub tabular">GW Total: -${fmtNum(primary.outev)}</div>
              </div>
              <div class="card kpi-card">
                <div class="kpi-lbl"><span>Net 24h</span><span>⇄</span></div>
                <div class="kpi-val tabular ${primary.net24 >= 0 ? "c-green" : "c-red"}">${fmtSignedInt(primary.net24)}</div>
                <div class="kpi-sub tabular">Progress: ${fmtSignedPct(primary.pcp, 1)}</div>
              </div>
              <div class="card kpi-card">
                <div class="kpi-lbl"><span>Window Peak / hr</span><span>⚡</span></div>
                <div class="kpi-val tabular" style="font-size:17px;">+${fmtNum(peakIn)} / -${fmtNum(peakOut)}</div>
                <div class="kpi-sub tabular">${(actData.ts || []).length} hourly snapshots stored</div>
              </div>
            </div>
          ` : ""}

          ${buildActivityChartSVG(selIds)}
        </div>

        <div class="card toolbar">
          <div class="ctrl-group">
            <button type="button" class="pill-btn green ${ui.leadTab === "in24" ? "active" : ""}" data-ltab="in24">Top In 24h</button>
            <button type="button" class="pill-btn red ${ui.leadTab === "out24" ? "active" : ""}" data-ltab="out24">Top Out 24h</button>
            <button type="button" class="pill-btn ${ui.leadTab === "netIn" ? "active" : ""}" data-ltab="netIn">Net Gainers</button>
            <button type="button" class="pill-btn ${ui.leadTab === "netOut" ? "active" : ""}" data-ltab="netOut">Net Losers</button>
          </div>
          <div class="ctrl-group">
            <select class="sel" id="act-team-sel">
              <option value="ALL">All Teams</option>
              ${teamOpts}
            </select>
            <input type="text" class="inp inp-search" id="act-search" placeholder="Filter leaders..." value="${esc(ui.actSearch)}" />
          </div>
        </div>

        <div class="card">
          <div class="section-hdr">24h Transfer Leaders · Click any player to open chart</div>
          <div class="tbl-wrap">
            <table class="tr-tbl">
              <thead>
                <tr>
                  <th class="ctr">#</th>
                  <th>Player</th>
                  <th class="num">In 24</th>
                  <th class="num">Out 24</th>
                  <th class="num">Net 24</th>
                  <th class="num hide-sm">GW In / Out</th>
                  <th class="num hide-sm">Progress</th>
                </tr>
              </thead>
              <tbody>${leaderRows || `<tr><td colspan="7" class="empty-box">No matching players.</td></tr>`}</tbody>
            </table>
          </div>
        </div>
      `;
    }

    function bindEvents() {
      document.querySelectorAll("[data-dir]").forEach(btn => {
        btn.addEventListener("click", () => {
          ui.dir = btn.dataset.dir;
          if (ui.dir === "fallers") { ui.sortCol = "pcp"; ui.sortAsc = true; }
          else if (ui.dir === "risers") { ui.sortCol = "pcp"; ui.sortAsc = false; }
          else if (ui.dir === "tonight") { ui.sortCol = "pp1"; ui.sortAsc = false; }
          render();
        });
      });
      document.querySelectorAll("[data-kpi-dir]").forEach(card => {
        card.addEventListener("click", () => {
          const d = card.dataset.kpiDir;
          ui.dir = ui.dir === d ? "all" : d;
          if (ui.dir === "fallers") { ui.sortCol = "pcp"; ui.sortAsc = true; }
          else if (ui.dir === "risers") { ui.sortCol = "pcp"; ui.sortAsc = false; }
          render();
        });
      });
      document.querySelectorAll("[data-pos]").forEach(btn => {
        btn.addEventListener("click", () => { ui.pos = btn.dataset.pos; render(); });
      });
      const teamSel = document.getElementById("team-sel");
      if (teamSel) teamSel.addEventListener("change", () => { ui.team = teamSel.value; render(); });
      const pcSearch = document.getElementById("pc-search");
      if (pcSearch) {
        pcSearch.addEventListener("input", () => {
          ui.search = pcSearch.value;
          const pos = pcSearch.selectionStart;
          render();
          const el = document.getElementById("pc-search");
          if (el) { el.focus(); el.setSelectionRange(pos, pos); }
        });
      }
      document.querySelectorAll("th[data-sort]").forEach(th => {
        th.addEventListener("click", () => {
          const col = th.dataset.sort;
          if (ui.sortCol === col) ui.sortAsc = !ui.sortAsc;
          else { ui.sortCol = col; ui.sortAsc = col === "name"; }
          render();
        });
      });
      document.querySelectorAll("tr.p-row[data-pid]").forEach(tr => {
        tr.addEventListener("click", () => {
          const pid = parseInt(tr.dataset.pid, 10);
          ui.expandedId = ui.expandedId === pid ? null : pid;
          render();
        });
      });
      const btnAll = document.getElementById("btn-show-all");
      if (btnAll) btnAll.addEventListener("click", () => { ui.showAll = true; render(); });
      const btnLess = document.getElementById("btn-show-less");
      if (btnLess) btnLess.addEventListener("click", () => { ui.showAll = false; render(); });

      // Price History
      document.querySelectorAll("[data-hview]").forEach(btn => {
        btn.addEventListener("click", () => { ui.histView = btn.dataset.hview; render(); });
      });
      document.querySelectorAll("[data-hdir]").forEach(btn => {
        btn.addEventListener("click", () => { ui.histDir = btn.dataset.hdir; render(); });
      });
      const btnSwitchGw = document.getElementById("btn-switch-gw-movers");
      if (btnSwitchGw) btnSwitchGw.addEventListener("click", () => { ui.histView = "gw"; render(); });
      const histSearch = document.getElementById("hist-search");
      if (histSearch) {
        histSearch.addEventListener("input", () => {
          ui.histSearch = histSearch.value;
          const pos = histSearch.selectionStart;
          render();
          const el = document.getElementById("hist-search");
          if (el) { el.focus(); el.setSelectionRange(pos, pos); }
        });
      }

      // Transfer Activity
      document.querySelectorAll("[data-amode]").forEach(btn => {
        btn.addEventListener("click", () => { ui.actMode = btn.dataset.amode; render(); });
      });
      document.querySelectorAll("[data-awin]").forEach(btn => {
        btn.addEventListener("click", () => { ui.actWindow = parseInt(btn.dataset.awin, 10); render(); });
      });
      document.querySelectorAll("[data-ltab]").forEach(btn => {
        btn.addEventListener("click", () => { ui.leadTab = btn.dataset.ltab; render(); });
      });
      const actAdd = document.getElementById("act-add-player");
      if (actAdd) {
        actAdd.addEventListener("change", () => {
          const pid = parseInt(actAdd.value, 10);
          if (!pid) return;
          if (!ui.actPlayers.includes(pid)) {
            if (ui.actPlayers.length >= 3) ui.actPlayers = [ui.actPlayers[0], ui.actPlayers[1], pid];
            else ui.actPlayers.push(pid);
          }
          render();
        });
      }
      document.querySelectorAll("[data-rm-pid]").forEach(btn => {
        btn.addEventListener("click", () => {
          const pid = parseInt(btn.dataset.rmPid, 10);
          ui.actPlayers = ui.actPlayers.filter(x => x !== pid);
          render();
        });
      });
      document.querySelectorAll("tr.p-row[data-act-pid]").forEach(tr => {
        tr.addEventListener("click", () => {
          const pid = parseInt(tr.dataset.actPid, 10);
          ui.actPlayers = [pid];
          render();
          const anc = document.getElementById("act-chart-anchor");
          if (anc) anc.scrollIntoView({ behavior: "smooth", block: "start" });
        });
      });
      const actTeamSel = document.getElementById("act-team-sel");
      if (actTeamSel) actTeamSel.addEventListener("change", () => { ui.actTeam = actTeamSel.value; render(); });
      const actSearch = document.getElementById("act-search");
      if (actSearch) {
        actSearch.addEventListener("input", () => {
          ui.actSearch = actSearch.value;
          const pos = actSearch.selectionStart;
          render();
          const el = document.getElementById("act-search");
          if (el) { el.focus(); el.setSelectionRange(pos, pos); }
        });
      }

      // Activity SVG hover tooltip
      const wrap = document.getElementById("act-svg-wrap");
      const tip = document.getElementById("act-tip");
      const xhair = document.getElementById("act-xhair");
      if (wrap && tip) {
        const selIds = ui.actPlayers.filter(id => PMAP[id]);
        const sList = selIds.map(pid => ({ pid, player: PMAP[pid], pts: expandPlayerWindow(pid) }));
        const len = sList[0] ? sList[0].pts.length : 0;
        const padL = 58, padR = 16, W = 880;
        const cw = W - padL - padR;

        wrap.querySelectorAll(".act-hit").forEach(rect => {
          rect.addEventListener("mouseenter", ev => {
            const i = parseInt(rect.dataset.i, 10);
            if (!len || !sList[0].pts[i]) return;
            const xSvg = padL + (len === 1 ? cw / 2 : (i / (len - 1)) * cw);
            if (xhair) { xhair.setAttribute("x1", xSvg); xhair.setAttribute("x2", xSvg); xhair.style.display = "block"; }
            const lbl = fmtAxisLabel(sList[0].pts[i].label);
            let rows = "";
            if (sList.length === 1) {
              const pt = sList[0].pts[i];
              rows = ui.actMode === "hourly"
                ? `<div class="c-green">In/hr: +${fmtNum(pt.inH)}</div><div class="c-red">Out/hr: -${fmtNum(pt.outH)}</div><div><b>Net/hr: ${fmtSignedInt(pt.netH)}</b></div>`
                : `<div class="c-green">Cum In: +${fmtNum(pt.cumIn)}</div><div class="c-red">Cum Out: -${fmtNum(pt.cumOut)}</div><div class="c-primary"><b>Cum Net: ${fmtSignedInt(pt.cumNet)}</b></div>`;
            } else {
              rows = sList.map((s, si) => {
                const pt = s.pts[i];
                const v = ui.actMode === "hourly" ? pt.netH : pt.cumNet;
                return `<div style="color:${CMP_COLORS[si % CMP_COLORS.length]};font-weight:700;">${esc(s.player.name)}: ${fmtSignedInt(v)}</div>`;
              }).join("");
            }
            tip.innerHTML = `<div style="font-weight:800;margin-bottom:4px;">${lbl}</div>${rows}`;
            tip.style.display = "block";
          });
          rect.addEventListener("mousemove", ev => {
            const box = wrap.getBoundingClientRect();
            const relX = ev.clientX - box.left;
            const relY = ev.clientY - box.top;
            const left = relX > box.width * 0.65 ? relX - 165 : relX + 12;
            tip.style.left = Math.max(4, left) + "px";
            tip.style.top = Math.max(4, relY - 35) + "px";
          });
        });
        wrap.addEventListener("mouseleave", () => {
          if (tip) tip.style.display = "none";
          if (xhair) xhair.style.display = "none";
        });
      }
    }

    function render() {
      const app = document.getElementById("app");
      if (!app) return;
      if (TAB === "myteam") app.innerHTML = renderMyTeamTab();
      else if (TAB === "history") app.innerHTML = renderPriceHistoryTab();
      else if (TAB === "activity") app.innerHTML = renderTransferActivityTab();
      else app.innerHTML = renderPriceChangesTab();
      bindEvents();
      updateFrameHeight();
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
    setInterval(() => {
      const cd = document.getElementById("countdown-val");
      if (cd) cd.textContent = nextPriceWindowText();
    }, 30000);

    render();
  </script>
</body>
</html>
"""


def main() -> None:
    _inject_page_chrome_css()

    meta = load_fpl_metadata()
    updated_str = _format_updated_ts(meta.get("scraped_at"))

    # Persist tab & team_id in URL query params
    qp_tab = st.query_params.get("tab", "prices")
    if qp_tab not in TAB_KEYS:
        qp_tab = "prices"

    if st.session_state.get("tr_nav_tab") not in TAB_LABELS.values():
        st.session_state["tr_nav_tab"] = TAB_LABELS[qp_tab]

    c_nav, c_upd = st.columns([4.2, 1.3], vertical_alignment="center")
    with c_nav:
        selected_label = st.segmented_control(
            "Transfer Room Navigation",
            options=[lbl for _, lbl in TABS],
            label_visibility="collapsed",
            key="tr_nav_tab",
        )
    if selected_label is None:
        st.session_state["tr_nav_tab"] = TAB_LABELS[qp_tab]
        st.rerun()

    active_tab = next((k for k, lbl in TABS if lbl == selected_label), qp_tab)
    if st.query_params.get("tab") != active_tab:
        st.query_params["tab"] = active_tab

    with c_upd:
        if updated_str:
            st.markdown(
                f'<div class="tr-upd-pill"><span class="tr-upd-dot"></span>Updated: {updated_str}</div>',
                unsafe_allow_html=True,
            )

    try:
        df_players = load_players_df()
        teams_meta = load_team_meta()
        th_df = load_transfers_history_df()
        spark_map = build_sparkline_map(th_df)
        players_payload = build_players_payload(df_players, spark_map)
    except Exception as e:
        st.error(f"Помилка завантаження даних FPL Transfer Room: {e}")
        st.stop()

    my_team_data = None
    my_team_err = None
    if active_tab == "myteam":
        saved_tid = st.query_params.get("team_id", "")
        with st.form("my_team_form", clear_on_submit=False):
            f_col1, f_col2, f_col3 = st.columns([2.2, 0.9, 0.7], vertical_alignment="bottom")
            with f_col1:
                tid_input = st.text_input(
                    "FPL Manager ID",
                    value=str(saved_tid),
                    placeholder="e.g. 123456",
                    label_visibility="collapsed",
                )
            with f_col2:
                load_clicked = st.form_submit_button("Load Team", type="primary", width="stretch")
            with f_col3:
                clear_clicked = st.form_submit_button("Clear", width="stretch")

        if clear_clicked:
            if "team_id" in st.query_params:
                del st.query_params["team_id"]
            st.rerun()
        elif load_clicked:
            cleaned = tid_input.strip()
            if cleaned.isdigit() and int(cleaned) > 0:
                st.query_params["team_id"] = cleaned
                saved_tid = cleaned
            elif cleaned:
                my_team_err = "Please enter a valid numeric FPL Manager ID."

        if not my_team_err and str(saved_tid).strip().isdigit() and int(str(saved_tid).strip()) > 0:
            my_team_data, my_team_err = load_my_team(int(str(saved_tid).strip()))

    price_history_data = load_price_history() if active_tab == "history" else None
    activity_data = build_activity_series(th_df) if active_tab == "activity" else None

    bundle = {
        "tab": active_tab,
        "current_gw": meta.get("current_gameweek"),
        "players": players_payload,
        "teams": teams_meta,
        "my_team": my_team_data,
        "my_team_error": my_team_err,
        "price_history": price_history_data,
        "activity": activity_data,
    }
    bundle_json = json.dumps(bundle, ensure_ascii=False, allow_nan=False).replace("</", "<\\/")
    html = HTML_TEMPLATE.replace("__BUNDLE_JSON__", bundle_json)
    components.html(html, height=820, scrolling=False)


main()
