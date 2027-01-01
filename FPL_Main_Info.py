import importlib
import json
import math
import os
import sys
from datetime import datetime, timezone

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(
    page_title="FPL Main Hub",
    layout="wide",
    initial_sidebar_state="expanded",
)

_ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import sidebar_icons

try:
    _si_mtime = os.path.getmtime(sidebar_icons.__file__)
except OSError:
    _si_mtime = None
if _si_mtime is not None and getattr(sidebar_icons, "_LOADED_MTIME", None) != _si_mtime:
    importlib.reload(sidebar_icons)
sidebar_icons.inject_sidebar_icons()

LOCAL_STREAMLIT_DIR = "/opt/streamlit"
PL_ICON_URI = f"data:image/png;base64,{sidebar_icons._PL_MASK_B64}"

from fpl_common import (
    API_BASE,
    COOKIE_FPL_TEAM_ID,
    api_get,
    api_read_parquet,
    format_ts_user,
    get_cookie_int_str,
    get_user_tz,
    get_user_tz_label,
    inject_cookie_sync,
    inject_tz_cookie_sync,
    load_shared_fpl_metadata,
    load_shared_fpl_players_df,
    render_api_error,
    render_data_health_banner,
    run_parallel,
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
        .st-key-ov_tid_bridge,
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


def load_players_df() -> pd.DataFrame:
    return load_shared_fpl_players_df()


@st.cache_data(ttl=180, max_entries=2)
def load_player_stats_meta() -> dict[int, dict]:
    data = {}
    try:
        r = api_get(f"{API_BASE}/fpl_player_stats", timeout=12)
        if r.ok:
            data = r.json() or {}
    except Exception:
        pass
    if not data:
        local_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_player_stats_windows.json")
        if os.path.exists(local_p):
            try:
                with open(local_p, "r", encoding="utf-8") as f:
                    data = json.load(f) or {}
            except Exception:
                pass
    out: dict[int, dict] = {}
    for p in data.get("players") or []:
        pid = _safe_int(p.get("id"))
        if pid > 0:
            out[pid] = p
    return out


@st.cache_data(ttl=180, max_entries=2)
def load_fixtures_model() -> pd.DataFrame:
    try:
        return api_read_parquet(f"{API_BASE}/fpl_fixtures_model")
    except Exception:
        for local_p in (
            os.path.join(LOCAL_STREAMLIT_DIR, "calendars", "fpl_fixtures_model.parquet"),
            os.path.join(LOCAL_STREAMLIT_DIR, "fpl_fixtures_model.parquet"),
        ):
            if os.path.exists(local_p):
                return pd.read_parquet(local_p)
        return pd.DataFrame()


@st.cache_data(ttl=300, max_entries=2)
def load_pl_bookmaker_odds() -> dict[tuple[str, str], tuple[tuple[float, float], tuple[float, float]]]:
    cols = [
        "country", "league", "match_result",
        "home_team", "away_team",
        "home_xg_odds", "away_xg_odds",
        "home_cs_odds", "away_cs_odds",
    ]
    df_m = pd.DataFrame()
    for src in (
        f"{API_BASE}/team_strength_model/england_premier_league",
        os.path.join(LOCAL_STREAMLIT_DIR, "team_strength_leagues", "england_premier_league.parquet"),
    ):
        if src.startswith("/") and not os.path.exists(src):
            continue
        try:
            df_m = api_read_parquet(src, columns=cols) if src.startswith(("http://", "https://")) else pd.read_parquet(src, columns=cols)
            break
        except Exception:
            try:
                df_m = api_read_parquet(src) if src.startswith(("http://", "https://")) else pd.read_parquet(src)
                break
            except Exception:
                continue
    if df_m.empty or "home_xg_odds" not in df_m.columns or "away_xg_odds" not in df_m.columns:
        return {}
    pl = df_m[(df_m.get("country") == "England") & (df_m.get("league") == "Premier League")]
    if pl.empty:
        return {}
    name_to_code: dict[str, str] = {}
    base_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
    for tc_p in (
        os.path.join(base_dir, "team_colors.csv"),
        os.path.join(LOCAL_STREAMLIT_DIR, "team_colors.csv"),
    ):
        if os.path.exists(tc_p):
            try:
                tc_df = pd.read_csv(tc_p)
                for tr in tc_df.to_dict("records"):
                    tn = _safe_str(tr.get("team_name"))
                    ab = _safe_str(tr.get("abbr")).upper()
                    if tn and ab:
                        name_to_code[tn] = ab
                if name_to_code:
                    break
            except Exception:
                pass
    _pl_fallbacks = {
        "Arsenal": "ARS", "Aston Villa": "AVL", "Bournemouth": "BOU", "Brentford": "BRE",
        "Brighton": "BHA", "Burnley": "BUR", "Chelsea": "CHE", "Coventry": "COV",
        "Crystal Palace": "CRY", "Everton": "EVE", "Fulham": "FUL", "Hull City": "HUL",
        "Ipswich": "IPS", "Leeds": "LEE", "Leicester": "LEI", "Liverpool": "LIV",
        "Luton": "LUT", "Manchester City": "MCI", "Manchester United": "MUN",
        "Newcastle Utd": "NEW", "Nottingham": "NFO", "Sheffield Utd": "SHU",
        "Southampton": "SOU", "Sunderland": "SUN", "Tottenham": "TOT",
        "West Ham": "WHU", "Wolves": "WOL",
    }
    res_s = pl["match_result"].astype(str).str.strip().str.lower()
    unplayed = pl[pl["match_result"].isna() | res_s.isin(("", "none", "nan"))]
    out: dict[tuple[str, str], tuple[tuple[float, float], tuple[float, float]]] = {}
    for r in unplayed.to_dict("records"):
        ch = _safe_str(r.get("home_team_code")).upper()
        ca = _safe_str(r.get("away_team_code")).upper()
        if not ch:
            hn = _safe_str(r.get("home_team"))
            ch = name_to_code.get(hn) or _pl_fallbacks.get(hn, "")
        if not ca:
            an = _safe_str(r.get("away_team"))
            ca = name_to_code.get(an) or _pl_fallbacks.get(an, "")
        if not ch or not ca:
            continue
        hx = _safe_float(r.get("home_xg_odds"), 0.0)
        ax = _safe_float(r.get("away_xg_odds"), 0.0)
        if hx <= 0 or ax <= 0:
            continue
        h_xg_v = round(hx, 2)
        a_xg_v = round(ax, 2)
        hc_raw = r.get("home_cs_odds")
        ac_raw = r.get("away_cs_odds")
        h_cs_v = round(_safe_float(hc_raw), 1) if pd.notna(hc_raw) and _safe_float(hc_raw) > 0 else round(math.exp(-a_xg_v) * 100.0, 1)
        a_cs_v = round(_safe_float(ac_raw), 1) if pd.notna(ac_raw) and _safe_float(ac_raw) > 0 else round(math.exp(-h_xg_v) * 100.0, 1)
        out[(ch, ca)] = ((h_xg_v, h_cs_v), (a_xg_v, a_cs_v))
    return out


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


def build_bundle(
    df: pd.DataFrame,
    pstats_by_id: dict[int, dict],
    fx_df: pd.DataFrame,
    teams_meta: dict[str, dict],
    meta: dict,
    my_team_data: dict | None,
    my_team_err: str | None,
    active_team_id: str,
    pair_to_odds: dict[tuple[str, str], tuple[tuple[float, float], tuple[float, float]]] | None = None,
) -> dict:
    cur_gw = _safe_int(meta.get("current_gameweek"), 15)
    next_gw = _safe_int(meta.get("next_gameweek"), cur_gw + 1)

    # 1) Next-GW fixtures & 6-GW fixture runs per club
    gw_fixtures: list[dict] = []
    next_team_map: dict[str, dict] = {}
    club_runs: dict[str, list[dict]] = {c: [] for c in PL_FOTMOB_IDS}

    if not fx_df.empty and "event" in fx_df.columns:
        if pair_to_odds is None:
            pair_to_odds = load_pl_bookmaker_odds()
        fx = fx_df.copy()
        fx["event_num"] = pd.to_numeric(fx["event"], errors="coerce")
        nxt_df = fx[fx["event_num"] == next_gw].sort_values("kickoff_time")
        for r in nxt_df.to_dict("records"):
            hs = _safe_str(r.get("team_h_short")).upper()
            as_ = _safe_str(r.get("team_a_short")).upper()
            odds_m = pair_to_odds.get((hs, as_))
            if odds_m is not None:
                h_xg, h_cs = odds_m[0]
                a_xg, a_cs = odds_m[1]
                has_odds = True
            else:
                h_xg = round(_safe_float(r.get("home_xg")), 2)
                a_xg = round(_safe_float(r.get("away_xg")), 2)
                h_cs = round(_safe_float(r.get("home_cs")), 1)
                a_cs = round(_safe_float(r.get("away_cs")), 1)
                has_odds = False
            ko_raw = _safe_str(r.get("kickoff_time"))
            ko_str = ""
            if ko_raw:
                try:
                    ko_str = pd.to_datetime(ko_raw, utc=True).tz_convert(get_user_tz()).strftime("%a %H:%M")
                except Exception:
                    ko_str = ko_raw[:16]
            gw_fixtures.append({
                "h": hs, "a": as_, "h_xg": h_xg, "a_xg": a_xg,
                "h_cs": h_cs, "a_cs": a_cs, "ko": ko_str, "has_odds": has_odds,
            })
            if hs in next_team_map:
                _ph = next_team_map[hs]
                next_team_map[hs] = {"opp": f"{_ph['opp']}, {as_} (H)", "xg": round(_ph["xg"] + h_xg, 2), "cs": round(_ph["cs"] + h_cs, 1)}
            else:
                next_team_map[hs] = {"opp": f"{as_} (H)", "xg": h_xg, "cs": h_cs}
            if as_ in next_team_map:
                _pa = next_team_map[as_]
                next_team_map[as_] = {"opp": f"{_pa['opp']}, {hs} (A)", "xg": round(_pa["xg"] + a_xg, 2), "cs": round(_pa["cs"] + a_cs, 1)}
            else:
                next_team_map[as_] = {"opp": f"{hs} (A)", "xg": a_xg, "cs": a_cs}

        run_df = fx[(fx["event_num"] >= next_gw) & (fx["event_num"] <= next_gw + 5)].sort_values(["event_num", "kickoff_time"])
        for r in run_df.to_dict("records"):
            ev = int(r["event_num"])
            hs = _safe_str(r.get("team_h_short")).upper()
            as_ = _safe_str(r.get("team_a_short")).upper()
            m_h_xg = _safe_float(r.get("home_xg"))
            m_a_xg = _safe_float(r.get("away_xg"))
            m_h_cs = _safe_float(r.get("home_cs"))
            m_a_cs = _safe_float(r.get("away_cs"))
            m_h_xg_f = _safe_float(r.get("home_xg_fdr"), 1.0)
            m_a_xg_f = _safe_float(r.get("away_xg_fdr"), 1.0)
            m_h_cs_f = _safe_float(r.get("home_cs_fdr"), 1.0)
            m_a_cs_f = _safe_float(r.get("away_cs_fdr"), 1.0)
            odds_m = pair_to_odds.get((hs, as_))
            if odds_m is not None:
                h_xg, h_cs = odds_m[0]
                a_xg, a_cs = odds_m[1]
                h_xg_f = round(m_h_xg_f * (h_xg / m_h_xg), 2) if m_h_xg > 0 else round(m_h_xg_f, 2)
                h_cs_f = round(m_h_cs_f * (h_cs / m_h_cs), 2) if m_h_cs > 0 else round(m_h_cs_f, 2)
                a_xg_f = round(m_a_xg_f * (a_xg / m_a_xg), 2) if m_a_xg > 0 else round(m_a_xg_f, 2)
                a_cs_f = round(m_a_cs_f * (a_cs / m_a_cs), 2) if m_a_cs > 0 else round(m_a_cs_f, 2)
            else:
                h_xg = round(m_h_xg, 2)
                a_xg = round(m_a_xg, 2)
                h_cs = round(m_h_cs, 1)
                a_cs = round(m_a_cs, 1)
                h_xg_f = round(m_h_xg_f, 2)
                a_xg_f = round(m_a_xg_f, 2)
                h_cs_f = round(m_h_cs_f, 2)
                a_cs_f = round(m_a_cs_f, 2)
            if hs in club_runs:
                club_runs[hs].append({
                    "gw": ev, "opp": as_, "home": 1,
                    "xg": h_xg, "cs": h_cs, "xg_fdr": h_xg_f, "cs_fdr": h_cs_f,
                })
            if as_ in club_runs:
                club_runs[as_].append({
                    "gw": ev, "opp": hs, "home": 0,
                    "xg": a_xg, "cs": a_cs, "xg_fdr": a_xg_f, "cs_fdr": a_cs_f,
                })

    swings_list = []
    club_avg_xg: dict[str, float] = {}
    for code, fx_list in club_runs.items():
        if not fx_list:
            continue
        fx_6 = fx_list[:6]
        avg_xg = sum(x["xg"] for x in fx_6) / len(fx_6)
        avg_cs = sum(x["cs"] for x in fx_6) / len(fx_6)
        avg_xg_fdr = sum(x["xg_fdr"] for x in fx_6) / len(fx_6)
        avg_cs_fdr = sum(x["cs_fdr"] for x in fx_6) / len(fx_6)
        tot_xg = sum(x["xg"] for x in fx_6)
        tot_cs = sum(x["cs"] for x in fx_6) / 100.0
        club_avg_xg[code] = avg_xg
        swings_list.append({
            "team": code,
            "avg_xg": round(avg_xg, 2),
            "avg_cs": round(avg_cs, 1),
            "avg_xg_fdr": round(avg_xg_fdr, 2),
            "avg_cs_fdr": round(avg_cs_fdr, 2),
            "tot_xg": round(tot_xg, 1),
            "tot_cs": round(tot_cs, 2),
            "fx": fx_6,
        })

    swings_att = sorted(swings_list, key=lambda x: x["avg_xg"], reverse=True)[:8]
    swings_def = sorted(swings_list, key=lambda x: x["avg_cs"], reverse=True)[:8]

    # 2) Players aggregation (Captaincy, Differentials, Price Watch, Transfers, Flagged, Set Pieces)
    cap_cands: list[dict] = []
    diff_cands: list[dict] = []
    price_rows: list[dict] = []
    tx_rows: list[dict] = []
    flagged_all: list[dict] = []
    players_lite: dict[str, dict] = {}

    set_pieces: dict[str, dict] = {
        c: {"team": c, "pk": [], "ck": [], "fk": []} for c in sorted(PL_FOTMOB_IDS)
    }

    rising_cnt = 0
    falling_cnt = 0

    for r in df.to_dict("records"):
        pid = _safe_int(r.get("id"))
        if pid <= 0:
            continue
        name = _safe_str(r.get("web_name"), _safe_str(r.get("full_name"), str(pid)))
        full = _safe_str(r.get("full_name"), name)
        team = _safe_str(r.get("team_short_name"))
        pos = _safe_str(r.get("element_type"), "MID")
        if team not in PL_FOTMOB_IDS:
            continue

        pm = pstats_by_id.get(pid, {})
        cost = round(_safe_float(r.get("now_cost")), 1)
        t100k = round(_safe_float(r.get("top_100k")), 1)
        sel = round(_safe_float(r.get("selected_by_percent")), 1)
        xgi90 = round(_safe_float(r.get("xGI_90")), 2)
        dc90 = round(_safe_float(r.get("DC_90")), 2)
        mins = _safe_int(r.get("min_played"))
        avg_m = _safe_float(r.get("avg_mins"))
        pts = _safe_int(pm.get("pts", r.get("total_points")))
        form = round(_safe_float(pm.get("form", 0.0)), 1)

        pct = round(_safe_float(r.get("price_change_percent")), 1)
        rate = round(_safe_float(r.get("price_change_hourly_rate")) / 1000.0, 2)
        pp1 = round(_safe_float(r.get("pp1"), pct), 1)
        pp2 = round(_safe_float(r.get("pp2"), pct), 1)
        pp3 = round(_safe_float(r.get("pp3"), pct), 1)
        l2 = _safe_int(r.get("likelihood2"), 0)
        l3 = _safe_int(r.get("likelihood3"), 0)

        t_in = _safe_int(r.get("transfers_in_24"))
        t_out = _safe_int(r.get("transfers_out_24"))
        t_net = t_in - t_out

        pk = _safe_int(pm.get("pk"), 0)
        ck = _safe_int(pm.get("ck"), 0)
        fk = _safe_int(pm.get("fk"), 0)
        status = _safe_str(pm.get("status"), "a")
        chance = _safe_int(pm.get("chance"), 100)
        fpl_yc = _safe_int(r.get("fpl_yellow_cards"), _safe_int(pm.get("fpl_yc"), 0))
        news = _safe_str(r.get("news"))
        inj = _safe_str(r.get("injury_name"))
        exp_ret = _safe_str(r.get("expected_return"))

        players_lite[str(pid)] = {
            "id": pid, "name": name, "team": team, "pos": pos, "cost": cost,
            "t100k": t100k, "sel": sel, "pct": pct, "rate": rate, "pp1": pp1,
            "status": status, "chance": chance, "yc": fpl_yc, "inj": inj, "exp_ret": exp_ret, "news": news,
        }

        if pp1 >= 100.0:
            rising_cnt += 1
        elif pp1 <= -100.0:
            falling_cnt += 1

        if abs(pct) >= 20.0 or t100k >= 5.0:
            price_rows.append({
                "id": pid, "name": name, "team": team, "pos": pos,
                "cost": cost, "pct": pct, "rate": rate, "yc": fpl_yc,
                "pp1": pp1, "pp2": pp2, "pp3": pp3, "l2": l2, "l3": l3,
                "t100k": t100k,
            })

        if t_in > 0 or t_out > 0:
            tx_rows.append({
                "id": pid, "name": name, "team": team, "pos": pos,
                "cost": cost, "in24": t_in, "out24": t_out, "net24": t_net, "t100k": t100k, "yc": fpl_yc,
            })

        # Set pieces per club
        if pk == 1:
            set_pieces[team]["pk"].insert(0, name)
        elif pk == 2:
            set_pieces[team]["pk"].append(name + "*")
        if ck == 1:
            set_pieces[team]["ck"].append(name)
        if fk == 1:
            set_pieces[team]["fk"].append(name)

        # Injury / Flag watchlist
        is_flagged = (status != "a") or (chance < 100) or bool(inj) or bool(news)
        if is_flagged:
            flagged_all.append({
                "id": pid, "name": name, "full": full, "team": team, "pos": pos, "cost": cost,
                "t100k": t100k, "sel": sel, "status": status, "chance": chance, "yc": fpl_yc,
                "inj": inj, "exp_ret": exp_ret, "news": news,
            })

        # Captaincy & Differential shortlists (available regular starters, outfield)
        if pos != "GK" and mins >= 360 and avg_m >= 55.0 and status == "a" and chance >= 75:
            nxt = next_team_map.get(team)
            if nxt and xgi90 > 0:
                pk_mult = 1.12 if pk == 1 else 1.0
                cap_score = xgi90 * nxt["xg"] * pk_mult
                cap_cands.append({
                    "id": pid, "name": name, "team": team, "pos": pos, "cost": cost,
                    "xgi": xgi90, "opp": nxt["opp"], "team_xg": nxt["xg"], "pk": pk, "yc": fpl_yc,
                    "t100k": t100k, "pts": pts, "form": form, "score": round(cap_score, 3),
                })
            avg6_xg = club_avg_xg.get(team, 0.0)
            if t100k < 10.0 and avg6_xg > 0 and xgi90 > 0:
                diff_score = xgi90 * avg6_xg
                diff_cands.append({
                    "id": pid, "name": name, "team": team, "pos": pos, "cost": cost,
                    "xgi": xgi90, "dc": dc90, "avg_xg": round(avg6_xg, 2), "pk": pk, "yc": fpl_yc,
                    "t100k": t100k, "form": form, "score": round(diff_score, 3),
                })

    cap_cands.sort(key=lambda x: x["score"], reverse=True)
    diff_cands.sort(key=lambda x: x["score"], reverse=True)
    price_risers = sorted([x for x in price_rows if x["pct"] > 0], key=lambda x: (x["pct"], x["rate"]), reverse=True)[:6]
    price_fallers = sorted([x for x in price_rows if x["pct"] < 0], key=lambda x: (x["pct"], x["rate"]))[:6]
    tx_in = sorted(tx_rows, key=lambda x: (x["net24"], x["in24"]), reverse=True)[:6]
    tx_out = sorted(tx_rows, key=lambda x: (x["net24"], -x["out24"]))[:6]
    flagged_all.sort(key=lambda x: (x["t100k"], x["sel"]), reverse=True)

    raw_upd = meta.get("last_updated_players") or meta.get("scraped_at") or meta.get("last_updated")
    raw_dl_utc = _safe_str(meta.get("next_deadline_utc"))
    dl_kyiv_short = _safe_str(meta.get("next_deadline_kyiv"))
    if raw_dl_utc:
        try:
            _utz = get_user_tz()
            dt_dl = pd.to_datetime(raw_dl_utc, utc=True).tz_convert(_utz)
            dl_kyiv_short = f"{dt_dl.strftime('%a')}, {dt_dl.day} {dt_dl.strftime('%b')} · {dt_dl.strftime('%H:%M')} {get_user_tz_label(_utz, dt_dl)}"
        except Exception:
            pass
    return {
        "updated_at": _format_updated_ts(raw_upd),
        "pl_icon": PL_ICON_URI,
        "cur_gw": cur_gw,
        "next_gw": next_gw,
        "next_deadline_utc": raw_dl_utc,
        "next_deadline_kyiv": dl_kyiv_short,
        "teams": teams_meta,
        "gw_fixtures": gw_fixtures,
        "swings_all": swings_list,
        "swings_att": swings_att,
        "swings_def": swings_def,
        "captaincy": cap_cands[:6],
        "differentials": diff_cands[:6],
        "price_risers": price_risers,
        "price_fallers": price_fallers,
        "rising_cnt": rising_cnt,
        "falling_cnt": falling_cnt,
        "tx_in": tx_in,
        "tx_out": tx_out,
        "flagged": flagged_all,
        "set_pieces": list(set_pieces.values()),
        "players_lite": players_lite,
        "my_team": my_team_data,
        "my_team_err": my_team_err,
        "active_team_id": active_team_id,
    }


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
  .ov-root {
    max-width: 1560px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding-bottom: 14px;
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
  .nav-pill {
    font-size: 11px;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--card-2);
    border: 1px solid var(--border);
    color: var(--muted);
    line-height: 1.3;
    white-space: nowrap;
  }
  .nav-right {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .upd-meta { font-size: 11.5px; color: var(--muted); font-weight: 600; white-space: nowrap; }
  .upd-meta b { color: var(--text); font-weight: 700; }

  .tid-inline {
    display: inline-flex;
    align-items: center;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 1.5px;
    gap: 2px;
    height: 24px;
  }
  .tid-inline:focus-within { border-color: var(--primary); }
  .tid-inline input {
    border: none;
    background: transparent;
    color: var(--text);
    font-family: inherit;
    font-size: 11px;
    font-weight: 700;
    width: 72px;
    padding: 0 6px;
    outline: none;
    line-height: 1;
    font-variant-numeric: tabular-nums;
  }
  .tid-inline input::placeholder { color: var(--muted); opacity: 0.8; font-weight: 600; }
  .tid-btn {
    border: 1px solid var(--border);
    background: var(--card);
    color: var(--text);
    font-family: inherit;
    font-size: 10.5px;
    font-weight: 700;
    padding: 0 7px;
    border-radius: 5px;
    cursor: pointer;
    height: 19px;
    line-height: 1;
    white-space: nowrap;
  }
  .tid-btn:hover { border-color: var(--primary); color: var(--primary); }

  /* Hero KPIs */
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
  }
  .kpi-lbl {
    font-size: 10.4px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
  }
  .kpi-val {
    font-size: 20px;
    font-weight: 800;
    letter-spacing: -0.02em;
    color: var(--text);
    line-height: 1.15;
  }
  .kpi-sub {
    font-size: 11.2px;
    font-weight: 600;
    color: var(--muted);
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
  }

  /* Alert Strip */
  .alert-strip {
    padding: 8px 13px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 8px;
    background: var(--amber-soft);
    border: 1px solid rgba(217, 119, 6, 0.35);
    border-radius: 11px;
    font-size: 12px;
    font-weight: 600;
  }
  .alert-chips {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px;
  }
  .alert-chip {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 7px;
    border-radius: 6px;
    background: var(--card);
    border: 1px solid var(--border);
    font-size: 11.2px;
    font-weight: 700;
  }

  .kpi-cta { cursor: pointer; transition: border-color 0.15s ease, transform 0.12s ease; }
  .kpi-cta:hover { border-color: var(--primary); }
  .tid-inline.tid-pulse { box-shadow: 0 0 0 3px var(--primary-soft); border-color: var(--primary) !important; }
  .jump-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-bottom: 2px;
  }
  .jump-pill {
    appearance: none;
    background: var(--card);
    border: 1px solid var(--border);
    color: var(--muted);
    font-size: 11px;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 999px;
    cursor: pointer;
    line-height: 1.3;
    transition: all 0.14s ease;
  }
  .jump-pill:hover {
    color: var(--primary);
    border-color: var(--primary);
    background: var(--primary-soft);
  }

  /* Two-col Grids & Section Headers */
  .grid-2 {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }
  .sec-card { overflow: hidden; display: flex; flex-direction: column; }
  .sec-hdr {
    padding: 8px 12px;
    font-size: 11.2px;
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
  .seg {
    display: inline-flex;
    align-items: stretch;
    height: 25px;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 7.5px;
    padding: 2px;
    gap: 2px;
    text-transform: none;
    letter-spacing: 0;
  }
  .seg button {
    border: none;
    background: transparent;
    color: var(--muted);
    font-family: inherit;
    font-size: 11px;
    font-weight: 700;
    padding: 0 9px;
    border-radius: 5.5px;
    cursor: pointer;
    white-space: nowrap;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }
  .seg button:hover { color: var(--text); }
  .seg button.active { background: var(--primary); color: var(--primary-fg); }

  /* Compact Lists / Mini Tables */
  table.mini-tbl { width: 100%; border-collapse: collapse; font-size: 12px; }
  table.mini-tbl th {
    padding: 6px 8px;
    text-align: right;
    font-size: 10px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    color: var(--muted);
    background: var(--card-2);
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
  }
  table.mini-tbl th.l { text-align: left; padding-left: 12px; }
  table.mini-tbl th.ctr, table.mini-tbl td.ctr { text-align: center; }
  table.mini-tbl td {
    padding: 6.5px 8px;
    text-align: right;
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
    vertical-align: middle;
  }
  table.mini-tbl tbody tr:last-child td { border-bottom: none; }
  table.mini-tbl td.l { text-align: left; padding-left: 12px; }
  table.mini-tbl td:last-child, table.mini-tbl th:last-child { padding-right: 12px; }
  table.mini-tbl tbody tr.is-you { background: var(--primary-soft); }

  .p-cell { display: flex; align-items: center; gap: 7px; }
  .crest-ico { position: relative; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; }
  .crest-img { width: 100%; height: 100%; object-fit: contain; display: block; filter: drop-shadow(0 0 1px rgba(128, 128, 128, 0.45)); }
  .team-dot { width: 8px; height: 8px; border-radius: 999px; display: inline-block; }
  .p-name { font-weight: 700; font-size: 12.2px; color: var(--text); }
  .p-sub { font-size: 10.2px; color: var(--muted); font-weight: 600; }

  .tag {
    font-size: 9.4px;
    font-weight: 800;
    padding: 1px 5px;
    border-radius: 4.5px;
    line-height: 1.3;
    display: inline-block;
  }
  .tag-pk { background: var(--green-soft); color: var(--green); }
  .tag-you { background: var(--primary); color: var(--primary-fg); }
  .tag-up { background: var(--green-soft); color: var(--green); }
  .tag-dn { background: var(--red-soft); color: var(--red); }
  .tag-warn { background: var(--amber-soft); color: var(--amber); }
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

  /* Progress Bar & Forecast Pill (matching Transfer Room) */
  .prog-wrap {
    display: flex;
    flex-direction: column;
    align-items: center;
    margin: 0 auto;
    gap: 3px;
    min-width: 92px;
  }
  .prog-val { font-weight: 800; font-size: 12px; line-height: 1.1; }
  .prog-track {
    width: 90px;
    height: 5.5px;
    border-radius: 999px;
    background: var(--card-2);
    border: 1px solid var(--border);
    overflow: hidden;
  }
  .prog-fill { height: 100%; border-radius: 999px; }
  .fill-pos { background: linear-gradient(90deg, #10b981, #059669); }
  .fill-neg { background: linear-gradient(90deg, #fb7185, #e11d48); }
  .fill-hot { box-shadow: 0 0 8px rgba(16, 185, 129, 0.5); }
  .fc-pill {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2.5px 7px;
    border-radius: 7px;
    font-size: 11px;
    font-weight: 700;
    border: 1px solid var(--border);
    background: var(--card-2);
    white-space: nowrap;
  }
  .fc-tonight-pos { background: var(--green-soft); color: var(--green); border-color: rgba(16, 185, 129, 0.35); }
  .fc-tonight-neg { background: var(--red-soft); color: var(--red); border-color: rgba(244, 63, 94, 0.35); }
  .fc-soon { background: var(--amber-soft); color: var(--amber); border-color: rgba(245, 158, 11, 0.35); }

  /* Next GW Fixtures Grid */
  .fx-grid {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 10px;
    padding: 12px 14px;
  }
  .fx-card {
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 11px 13px;
    display: flex;
    flex-direction: column;
    gap: 7px;
  }
  .fx-ko {
    font-size: 10.8px;
    font-weight: 700;
    color: var(--muted);
    display: flex;
    justify-content: space-between;
    padding-bottom: 5px;
    border-bottom: 1px solid var(--border);
  }
  .fx-tm {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 13px;
    font-weight: 700;
  }
  .fx-tm-l {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    min-width: 0;
    overflow: hidden;
  }
  .fx-full {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .fx-abbr { display: none; }
  .fx-tm-r {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-size: 12.6px;
    flex-shrink: 0;
  }
  .cs-chip {
    font-size: 10.6px;
    font-weight: 800;
    padding: 1.5px 6px;
    border-radius: 5px;
    min-width: 34px;
    text-align: center;
  }

  /* 6-GW Run Pills & Runs Table */
  table.runs-tbl th:first-child, table.runs-tbl td:first-child { width: 25%; }
  table.runs-tbl th:nth-child(2), table.runs-tbl td:nth-child(2) { width: 11%; text-align: center; }
  table.runs-tbl th:nth-child(3), table.runs-tbl td:nth-child(3) { width: 11%; text-align: center; }
  table.runs-tbl th:last-child, table.runs-tbl td:last-child { width: 53%; text-align: left; }
  .run-pills {
    display: grid;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    gap: 5px;
    width: 100%;
  }
  .run-pill {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 1px;
    padding: 3.5px 4px;
    border-radius: 6px;
    text-align: center;
    line-height: 1.15;
    min-width: 0;
  }
  .run-opp { font-size: 10.6px; font-weight: 800; letter-spacing: 0.01em; }
  .run-val { font-size: 9.6px; font-weight: 700; opacity: 0.85; }

  /* Bottom Card Grids (Injuries & Set Pieces) */
  .inj-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 9px;
    padding: 11px 12px;
  }
  .inj-card {
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 9px 11px;
    display: flex;
    flex-direction: column;
    gap: 5px;
  }
  .inj-card.is-you {
    background: var(--primary-soft);
    border-color: var(--primary);
  }
  .inj-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .inj-right {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    flex-shrink: 0;
  }
  .inj-own {
    font-size: 11px;
    font-weight: 800;
    color: var(--muted);
  }
  .inj-mid {
    font-size: 11.4px;
    font-weight: 700;
    color: var(--text);
    line-height: 1.3;
  }
  .inj-news {
    font-size: 10.6px;
    color: var(--muted);
    line-height: 1.3;
  }

  /* Set-Piece 2-Column Split Table */
  .sp-split {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .sp-half { min-width: 0; overflow-x: auto; }
  .sp-half:first-child { border-right: 1px solid var(--border); }
  table.sp-tbl { table-layout: fixed; width: 100%; }
  table.sp-tbl th, table.sp-tbl td {
    padding: 6px 10px;
    vertical-align: middle;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  table.sp-tbl tbody tr { height: 34px; }
  table.sp-tbl th:first-child, table.sp-tbl td:first-child { padding-left: 14px; }
  table.sp-tbl th:last-child, table.sp-tbl td:last-child { padding-right: 14px; }
  col.sp-col-club { width: 24%; }
  col.sp-col-pk { width: 40%; }
  col.sp-col-ck { width: 18%; }
  col.sp-col-fk { width: 18%; }
  .sp-wrap { display: inline-flex; flex-wrap: nowrap; align-items: center; gap: 3.5px; }
  .sp-chip {
    font-size: 10.6px;
    font-weight: 700;
    padding: 1.5px 6px;
    border-radius: 5px;
    background: var(--card-2);
    border: 1px solid var(--border);
    color: var(--text);
    white-space: nowrap;
  }
  .sp-chip-pk1 {
    background: var(--primary-soft);
    border-color: rgba(2, 132, 199, 0.35);
    color: var(--primary);
    font-weight: 800;
  }
  .sp-chip-more {
    color: var(--muted);
    font-weight: 700;
    cursor: help;
  }
  .sp-taker {
    font-size: 11.5px;
    font-weight: 700;
    color: var(--text);
  }

  .c-primary { color: var(--primary); }
  .c-green { color: var(--green); }
  .c-amber { color: var(--amber); }
  .c-red { color: var(--red); }
  .c-muted { color: var(--muted); }
  .empty-box { padding: 20px 12px; text-align: center; color: var(--muted); font-size: 12.2px; }
  .banner-warn {
    padding: 8px 12px;
    border-radius: 10px;
    background: var(--amber-soft);
    border: 1px solid rgba(217, 119, 6, 0.35);
    color: var(--text);
    font-size: 12px;
    font-weight: 600;
  }

  @media (max-width: 1200px) {
    .inj-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 960px) {
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .grid-2 { grid-template-columns: 1fr; }
    .fx-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .sp-split { grid-template-columns: 1fr; }
    .sp-half:first-child { border-right: none; border-bottom: none; }
    .sp-half:first-child table.sp-tbl tbody tr:last-child td { border-bottom: 1px solid var(--border); }
    .sp-half:nth-child(2) thead { display: none; }
  }
  @media (max-width: 640px) {
    .inj-grid { grid-template-columns: 1fr; gap: 6px; padding: 8px; }
    .inj-card { padding: 7.5px 9px; gap: 4px; }
    .sp-half { overflow-x: hidden; }
    table.sp-tbl { table-layout: fixed; width: 100%; }
    table.sp-tbl th, table.sp-tbl td { padding: 5px 5px; }
    table.sp-tbl th:first-child, table.sp-tbl td:first-child { padding-left: 8px; }
    table.sp-tbl th:last-child, table.sp-tbl td:last-child { padding-right: 8px; }
    table.sp-tbl tbody tr { height: 30px; }
    col.sp-col-club { width: 21%; }
    col.sp-col-pk { width: 29%; }
    col.sp-col-ck { width: 25%; }
    col.sp-col-fk { width: 25%; }
    .sp-wrap { max-width: 100%; }
    .sp-wrap .sp-chip:not(:first-child) { display: none; }
    .sp-chip { font-size: 10px; padding: 1.5px 5px; max-width: 100%; overflow: hidden; text-overflow: ellipsis; }
    .sp-taker { font-size: 10.8px; }
    .hide-sm { display: none !important; }
    .nav-bar { padding: 7px 10px; gap: 6px 8px; min-height: 36px; }
    .nav-title { font-size: 14.2px; }
    .pl-emblem { width: 20px; height: 20px; }
    .nav-pill { font-size: 10px; padding: 1.5px 7px; }
    .upd-meta { font-size: 10.5px; }
    .kpi-grid { gap: 6px; }
    .kpi-card { padding: 7.5px 9px; gap: 2px; border-radius: 10px; }
    .kpi-lbl { font-size: 9.8px; letter-spacing: 0.04em; }
    .kpi-val { font-size: 15.5px; line-height: 1.15; }
    .kpi-sub { font-size: 10px; line-height: 1.25; gap: 3.5px; }
    .kpi-sub .tag { font-size: 9.5px; padding: 1px 4.5px; }
    .fx-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; padding: 8px; }
    .fx-card { padding: 7px 9px; gap: 5px; }
    .fx-card .crest-ico { width: 15px !important; height: 15px !important; }
    .fx-ko { font-size: 9.8px; padding-bottom: 3px; }
    .fx-tm { font-size: 11.4px; gap: 5px; }
    .fx-full { display: none; }
    .fx-abbr { display: inline; }
    .fx-tm-r { font-size: 10.8px; gap: 4px; }
    .cs-chip { font-size: 9.4px; padding: 0.5px 4px; min-width: 28px; }
    table.mini-tbl th, table.mini-tbl td { padding: 5px 5px; font-size: 11px; }
    table.mini-tbl th.l, table.mini-tbl td.l { padding-left: 8px; }
    .sec-hdr { padding: 6px 8px; font-size: 10.2px; letter-spacing: 0.02em; gap: 6px; flex-wrap: nowrap; }
    .sec-hdr > span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .sec-hdr .seg { flex-shrink: 0; }
    .sec-hdr .seg button { padding: 2.5px 7px; font-size: 10.2px; }
    table.runs-tbl { table-layout: fixed; width: 100%; }
    table.runs-tbl th:first-child, table.runs-tbl td:first-child { width: 34%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    table.runs-tbl td:first-child .p-cell { min-width: 0; overflow: hidden; }
    table.runs-tbl td:first-child .p-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    table.runs-tbl th:nth-child(2), table.runs-tbl td:nth-child(2) { width: 14%; text-align: center; white-space: nowrap; }
    table.runs-tbl th:last-child, table.runs-tbl td:last-child { width: 52%; text-align: left; }
    table.runs-tbl .crest-ico { width: 15px !important; height: 15px !important; }
    .run-pills { gap: 3px; }
    .run-pill { padding: 2.5px 2px; border-radius: 4.5px; }
    .run-opp { font-size: 9.5px; }
    .run-val { display: none; }
  }
</style>
</head>
<body>
  <div id="app" class="ov-root"></div>
  <script>
    const DATA = __BUNDLE_JSON__;
    const TEAMS = DATA.teams || {};
    const PLAYERS_LITE = DATA.players_lite || {};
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
    const MY_TEAM_SET = buildMyTeamSet();

    const ui = {
      isLight: true,
      themeSig: "",
      priceTab: "up",    // up | dn
      txTab: "in",       // in | out
      attRunMode: "abs", // abs | fdr
      defRunMode: "abs", // abs | fdr
      bottomTab: "inj",  // inj | sp
      injScope: "rel",   // rel | you
    };

    const HUB_STORE_KEY = "fpl_hub_ui_v1";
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
        const raw = store.getItem(HUB_STORE_KEY);
        if (!raw) return;
        const s = JSON.parse(raw);
        if (!s || typeof s !== "object") return;
        if (s.priceTab === "up" || s.priceTab === "dn") ui.priceTab = s.priceTab;
        if (s.txTab === "in" || s.txTab === "out") ui.txTab = s.txTab;
        if (s.attRunMode === "abs" || s.attRunMode === "fdr") ui.attRunMode = s.attRunMode;
        if (s.defRunMode === "abs" || s.defRunMode === "fdr") ui.defRunMode = s.defRunMode;
        if (s.bottomTab === "inj" || s.bottomTab === "sp") ui.bottomTab = s.bottomTab;
        if (s.injScope === "rel" || s.injScope === "you") ui.injScope = s.injScope;
      } catch (_) {}
    })();
    function saveUi() {
      const store = getStore();
      if (!store) return;
      try {
        store.setItem(HUB_STORE_KEY, JSON.stringify({
          priceTab: ui.priceTab,
          txTab: ui.txTab,
          attRunMode: ui.attRunMode,
          defRunMode: ui.defRunMode,
          bottomTab: ui.bottomTab,
          injScope: ui.injScope,
        }));
      } catch (_) {}
    }

    function esc(s) {
      return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }
    function fmtK(n) {
      const v = Number(n || 0);
      const sign = v > 0 ? "+" : (v < 0 ? "−" : "");
      const abs = Math.abs(v);
      return abs >= 1000 ? (sign + (abs / 1000).toFixed(1) + "k") : (sign + Math.round(abs));
    }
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
      const h = Math.max(540, (app ? app.scrollHeight : document.body.scrollHeight) + 12);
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

    function ycRiskInfo(yc, nextGw = Number(DATA.next_gw || 16)) {
      const n = Number(yc || 0);
      if (n === 4 && nextGw <= 19) return "4 yellow cards · 1 away from 1-match ban (through GW19)";
      if (n === 9 && nextGw <= 32) return "9 yellow cards · 1 away from 2-match ban (through GW32)";
      if (n === 14) return "14 yellow cards · 1 away from 3-match ban";
      return "";
    }
    function ycBadgeHTML(yc, nextGw = Number(DATA.next_gw || 16)) {
      const tip = ycRiskInfo(yc, nextGw);
      return tip ? `<span class="yc-risk" title="${esc(tip)}"></span>` : "";
    }

    function crestHTML(code, size = 18) {
      const t = TEAMS[code];
      if (!t || !t.logo) return `<span class="team-dot" style="background:var(--primary);"></span>`;
      const col = ui.isLight ? t.color_light : t.color_dark;
      return `<span class="crest-ico" style="width:${size}px;height:${size}px;"><img class="crest-img" src="${t.logo}" alt="${esc(code)}" onerror="this.style.display='none';this.nextElementSibling.style.display='inline-block';" /><span class="team-dot" style="display:none;background:${col};"></span></span>`;
    }

    function fmtCountdown(ms) {
      if (!Number.isFinite(ms) || ms <= 0) return "Passed";
      const s = Math.floor(ms / 1000);
      const d = Math.floor(s / 86400);
      const h = Math.floor((s % 86400) / 3600);
      const m = Math.floor((s % 3600) / 60);
      const sec = s % 60;
      if (d > 0) return `${d}d ${String(h).padStart(2, "0")}h ${String(m).padStart(2, "0")}m`;
      return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
    }

    function getKyivTimeParts(nowDate = new Date()) {
      try {
        const parts = new Intl.DateTimeFormat("en-GB", {
          timeZone: "Europe/Kyiv", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
        }).formatToParts(nowDate);
        const m = {};
        parts.forEach(p => { m[p.type] = Number(p.value); });
        return { h: m.hour % 24, m: m.minute, s: m.second };
      } catch (_) {
        return { h: (nowDate.getUTCHours() + 2) % 24, m: nowDate.getUTCMinutes(), s: nowDate.getUTCSeconds() };
      }
    }

    function tickCountdowns() {
      const nowMs = Date.now();
      const nowDate = new Date(nowMs);
      const dlEl = document.getElementById("cd-deadline");
      if (dlEl && DATA.next_deadline_utc) {
        const ms = Date.parse(DATA.next_deadline_utc) - nowMs;
        dlEl.textContent = fmtCountdown(ms);
      }
      const pcEl = document.getElementById("cd-price");
      if (pcEl) {
        const { h, m, s } = getKyivTimeParts(nowDate);
        let secs = ((2 - h + 24) % 24) * 3600 - m * 60 - s;
        if (secs <= 0) secs += 86400;
        const pcSecs = Math.floor((secs * 1000 - (nowMs % 1000)) / 1000);
        const hh = Math.floor(pcSecs / 3600);
        const mm = Math.floor((pcSecs % 3600) / 60);
        const ss = pcSecs % 60;
        pcEl.textContent = `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}`;
      }
    }

    function runPillStyle(val, isAtt, isFdr = false) {
      if (isFdr) {
        if (val >= 1.08) return "background:var(--green-soft);color:var(--green);";
        if (val <= 0.92) return "background:var(--red-soft);color:var(--red);";
        return "background:var(--card-2);border:1px solid var(--border);color:var(--text);";
      }
      if (isAtt) {
        if (val >= 1.85) return "background:var(--green-soft);color:var(--green);";
        if (val <= 1.10) return "background:var(--red-soft);color:var(--red);";
      } else {
        if (val >= 35.0) return "background:var(--green-soft);color:var(--green);";
        if (val <= 18.0) return "background:var(--red-soft);color:var(--red);";
      }
      return "background:var(--card-2);border:1px solid var(--border);color:var(--text);";
    }

    function render() {
      const app = document.getElementById("app");
      if (!app) return;

      if (!Object.keys(DATA.players_lite || {}).length && !(DATA.gw_fixtures || []).length) {
        app.innerHTML = `
          <section class="card nav-bar">
            <div class="nav-left">
              <span class="pl-emblem" style="-webkit-mask-image:url('${DATA.pl_icon || ""}');mask-image:url('${DATA.pl_icon || ""}');"></span>
              <span class="nav-title">FPL Main Hub</span>
            </div>
            <div class="upd-meta">Updated: <b>${esc(DATA.updated_at || "—")}</b></div>
          </section>
          <section class="card"><div class="empty-box">FPL data is temporarily unavailable. Please refresh in a few moments.</div></section>
        `;
        updateFrameHeight();
        return;
      }

      // Evaluate Squad Alerts dynamically from PLAYERS_LITE + localStorage swaps
      const squadFlagged = [];
      const squadPriceRisk = [];
      const squadYcRisk = [];
      MY_TEAM_SET.forEach(pid => {
        const pl = PLAYERS_LITE[String(pid)];
        if (!pl) return;
        if (pl.status !== "a" || pl.chance < 100 || pl.inj) squadFlagged.push(pl);
        if (Math.abs(pl.pct) >= 85.0) squadPriceRisk.push(pl);
        if (ycRiskInfo(pl.yc)) squadYcRisk.push(pl);
      });
      squadPriceRisk.sort((a, b) => Math.abs(b.pct) - Math.abs(a.pct));
      squadYcRisk.sort((a, b) => Number(b.yc || 0) - Number(a.yc || 0));

      const bestAttFx = [...(DATA.gw_fixtures || [])].flatMap(f => [
        { team: f.h, opp: `${f.a} (H)`, xg: f.h_xg, cs: f.h_cs },
        { team: f.a, opp: `${f.h} (A)`, xg: f.a_xg, cs: f.a_cs },
      ]);
      const topAtt = [...bestAttFx].sort((a, b) => b.xg - a.xg)[0];
      const topCs = [...bestAttFx].sort((a, b) => b.cs - a.cs)[0];

      // Captaincy table rows
      const capHtml = (DATA.captaincy || []).map(p => {
        const isYou = MY_TEAM_SET.has(p.id);
        return `
          <tr class="${isYou ? "is-you" : ""}">
            <td class="l"><div class="p-cell">${crestHTML(p.team, 17)}<div><div class="p-name">${esc(p.name)} ${ycBadgeHTML(p.yc)} ${p.pk === 1 ? '<span class="tag tag-pk">PK</span>' : ""} ${isYou ? '<span class="tag tag-you">YOU</span>' : ""}</div><div class="p-sub">${esc(p.team)} · ${esc(p.pos)} · £${p.cost.toFixed(1)}m</div></div></div></td>
            <td class="tabular">${esc(p.opp)}</td>
            <td class="tabular c-muted">${p.team_xg.toFixed(2)}</td>
            <td class="tabular c-primary" style="font-weight:800;">${p.xgi.toFixed(2)}</td>
            <td class="tabular">${p.t100k.toFixed(1)}%</td>
          </tr>
        `;
      }).join("");

      // Differentials table rows
      const diffHtml = (DATA.differentials || []).map(p => {
        const isYou = MY_TEAM_SET.has(p.id);
        return `
          <tr class="${isYou ? "is-you" : ""}">
            <td class="l"><div class="p-cell">${crestHTML(p.team, 17)}<div><div class="p-name">${esc(p.name)} ${ycBadgeHTML(p.yc)} ${p.pk === 1 ? '<span class="tag tag-pk">PK</span>' : ""} ${isYou ? '<span class="tag tag-you">YOU</span>' : ""}</div><div class="p-sub">${esc(p.team)} · ${esc(p.pos)} · £${p.cost.toFixed(1)}m</div></div></div></td>
            <td class="tabular c-primary" style="font-weight:800;">${p.xgi.toFixed(2)}</td>
            <td class="tabular">${p.avg_xg.toFixed(2)}</td>
            <td class="tabular">${p.form.toFixed(1)}</td>
            <td class="tabular c-green" style="font-weight:700;">${p.t100k.toFixed(1)}%</td>
          </tr>
        `;
      }).join("");

      function fmtSignedPct(v, digits = 1) {
        const n = Number(v || 0);
        return (n > 0 ? "+" : "") + n.toFixed(digits) + "%";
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
      function forecastInfo(p) {
        const pp1 = Number(p.pp1 ?? p.pct ?? 0);
        const pp2 = Number(p.pp2 ?? pp1);
        const pp3 = Number(p.pp3 ?? pp1);
        const a1 = Math.abs(pp1), a2 = Math.abs(pp2), a3 = Math.abs(pp3);
        const al2 = Math.abs(Number(p.l2 || 0)), al3 = Math.abs(Number(p.l3 || 0));
        let label = ">2d", cls = "";
        if (a1 >= 100) {
          label = "Tonight";
          cls = pp1 >= 0 ? "fc-tonight-pos" : "fc-tonight-neg";
        } else if (a1 >= 95) {
          label = "Close";
          cls = "fc-soon";
        } else if (a2 >= 100 || al2 >= 5) {
          label = "Tomorrow";
          cls = "fc-soon";
        } else if (a3 >= 100 || al3 >= 5) {
          label = "2 days";
        }
        return { label, cls, valStr: fmtSignedPct(pp1, 1) };
      }

      // Price Watch rows
      const pRows = ui.priceTab === "up" ? (DATA.price_risers || []) : (DATA.price_fallers || []);
      const priceHtml = pRows.map(p => {
        const isYou = MY_TEAM_SET.has(p.id);
        const isPos = p.pct >= 0;
        const posPct = Math.min(100, Math.abs(p.pct));
        const fc = forecastInfo(p);
        return `
          <tr class="${isYou ? "is-you" : ""}">
            <td class="l"><div class="p-cell">${crestHTML(p.team, 17)}<div><div class="p-name">${esc(p.name)} ${ycBadgeHTML(p.yc)} ${isYou ? '<span class="tag tag-you">YOU</span>' : ""}</div><div class="p-sub">${esc(p.team)} · ${esc(p.pos)} · £${p.cost.toFixed(1)}m</div></div></div></td>
            <td class="ctr">
              <div class="prog-wrap">
                <span class="prog-val tabular ${isPos ? "c-green" : "c-red"}">${fmtSignedPct(p.pct, 1)}</span>
                <div class="prog-track">
                  <div class="prog-fill ${isPos ? "fill-pos" : "fill-neg"} ${posPct >= 99 ? "fill-hot" : ""}" style="width:${posPct.toFixed(1)}%"></div>
                </div>
              </div>
            </td>
            <td class="ctr hide-sm">${rateHTML(p.rate)}</td>
            <td class="ctr">
              <span class="fc-pill tabular ${fc.cls}">${fc.valStr} <span style="opacity:0.78;font-weight:600">· ${fc.label}</span></span>
            </td>
          </tr>
        `;
      }).join("");

      // 24h Transfer Movers rows
      const tRows = ui.txTab === "in" ? (DATA.tx_in || []) : (DATA.tx_out || []);
      const txHtml = tRows.map(p => {
        const isYou = MY_TEAM_SET.has(p.id);
        const posNet = p.net24 >= 0;
        return `
          <tr class="${isYou ? "is-you" : ""}">
            <td class="l"><div class="p-cell">${crestHTML(p.team, 17)}<div><div class="p-name">${esc(p.name)} ${ycBadgeHTML(p.yc)} ${isYou ? '<span class="tag tag-you">YOU</span>' : ""}</div><div class="p-sub">${esc(p.team)} · ${esc(p.pos)} · £${p.cost.toFixed(1)}m</div></div></div></td>
            <td class="tabular c-green hide-sm">${fmtK(p.in24).replace(/^[+−]/, "")}</td>
            <td class="tabular c-red hide-sm">${fmtK(p.out24).replace(/^[+−]/, "")}</td>
            <td class="tabular" style="font-weight:800;color:${posNet ? "var(--green)" : "var(--red)"};">${fmtK(p.net24)}</td>
            <td class="tabular">${p.t100k.toFixed(1)}%</td>
          </tr>
        `;
      }).join("");

      // GW Fixtures cards
      const anyOdds = (DATA.gw_fixtures || []).some(f => f.has_odds);
      const fxHtml = (DATA.gw_fixtures || []).map(f => {
        const hCol = f.h_cs >= 38 ? "background:var(--green-soft);color:var(--green);" : (f.h_cs <= 15 ? "background:var(--red-soft);color:var(--red);" : "color:var(--muted);");
        const aCol = f.a_cs >= 38 ? "background:var(--green-soft);color:var(--green);" : (f.a_cs <= 15 ? "background:var(--red-soft);color:var(--red);" : "color:var(--muted);");
        const hName = (TEAMS[f.h] && TEAMS[f.h].name) || f.h;
        const aName = (TEAMS[f.a] && TEAMS[f.a].name) || f.a;
        const oddsDot = f.has_odds ? '<span title="Bookmaker odds" style="display:inline-block;width:6px;height:6px;border-radius:999px;background:var(--primary);margin-right:4px;vertical-align:middle;"></span>' : "";
        return `
          <div class="fx-card">
            <div class="fx-ko"><span>GW${DATA.next_gw}</span><span>${oddsDot}${esc(f.ko)}</span></div>
            <div class="fx-tm">
              <span class="fx-tm-l">${crestHTML(f.h, 20)} <span class="fx-full">${esc(hName)}</span><span class="fx-abbr">${esc(f.h)}</span></span>
              <span class="fx-tm-r tabular"><b class="${f.h_xg >= 2.0 ? "c-green" : ""}">${f.h_xg.toFixed(2)}</b><span class="cs-chip" style="${hCol}">${f.h_cs.toFixed(0)}%</span></span>
            </div>
            <div class="fx-tm">
              <span class="fx-tm-l">${crestHTML(f.a, 20)} <span class="fx-full">${esc(aName)}</span><span class="fx-abbr">${esc(f.a)}</span></span>
              <span class="fx-tm-r tabular"><b class="${f.a_xg >= 2.0 ? "c-green" : ""}">${f.a_xg.toFixed(2)}</b><span class="cs-chip" style="${aCol}">${f.a_cs.toFixed(0)}%</span></span>
            </div>
          </div>
        `;
      }).join("");

      // 6-GW Swings (Abs vs Pure FDR relative calendar)
      const renderRuns = (isAtt) => {
        const isFdr = (isAtt ? ui.attRunMode : ui.defRunMode) === "fdr";
        const src = Array.isArray(DATA.swings_all) && DATA.swings_all.length
          ? DATA.swings_all
          : (isAtt ? (DATA.swings_att || []) : (DATA.swings_def || []));
        const sortKey = isAtt
          ? (isFdr ? "avg_xg_fdr" : "avg_xg")
          : (isFdr ? "avg_cs_fdr" : "avg_cs");
        const list = [...src].sort((a, b) => Number(b[sortKey] || 0) - Number(a[sortKey] || 0)).slice(0, 8);
        return list.map(row => {
          const priVal = isAtt
            ? (isFdr ? Number(row.avg_xg_fdr || 1).toFixed(2) : Number(row.avg_xg || 0).toFixed(2))
            : (isFdr ? Number(row.avg_cs_fdr || 1).toFixed(2) : Number(row.avg_cs || 0).toFixed(0) + "%");
          const secVal = isFdr
            ? (isAtt ? Number(row.avg_xg || 0).toFixed(2) : Number(row.avg_cs || 0).toFixed(0) + "%")
            : (isAtt
              ? Number(row.tot_xg ?? ((row.fx || []).reduce((s, x) => s + Number(x.xg || 0), 0))).toFixed(1)
              : Number(row.tot_cs ?? ((row.fx || []).reduce((s, x) => s + Number(x.cs || 0), 0) / 100)).toFixed(2));
          return `
            <tr>
              <td class="l"><div class="p-cell">${crestHTML(row.team, 20)}<span class="p-name">${esc(TEAMS[row.team]?.name || row.team)}</span></div></td>
              <td class="ctr tabular" style="font-weight:800;color:var(--primary);">${priVal}</td>
              <td class="ctr tabular hide-sm c-muted" style="font-weight:700;">${secVal}</td>
              <td>
                <div class="run-pills">
                  ${(row.fx || []).map(fx => {
                    const chipMetric = isFdr
                      ? Number(isAtt ? fx.xg_fdr : fx.cs_fdr || 1)
                      : Number(isAtt ? fx.xg : fx.cs || 0);
                    const chipText = isFdr
                      ? chipMetric.toFixed(2)
                      : (isAtt ? Number(fx.xg || 0).toFixed(2) : Number(fx.cs || 0).toFixed(0) + "%");
                    const fdrTip = isAtt
                      ? `Att FDR ${Number(fx.xg_fdr || 1).toFixed(2)}`
                      : `Def FDR ${Number(fx.cs_fdr || 1).toFixed(2)}`;
                    return `
                      <span class="run-pill" style="${runPillStyle(chipMetric, isAtt, isFdr)}" title="GW${fx.gw}: ${fx.opp} (${fx.home ? "H" : "A"}) · ${Number(fx.xg || 0).toFixed(2)} xG / ${Number(fx.cs || 0).toFixed(0)}% CS · ${fdrTip}">
                        <span class="run-opp">${fx.home ? fx.opp.toUpperCase() : fx.opp.toLowerCase()}</span>
                        <span class="run-val tabular">${chipText}</span>
                      </span>
                    `;
                  }).join("")}
                </div>
              </td>
            </tr>
          `;
        }).join("");
      };

      // Bottom Card: Injuries or Set Pieces
      let bottomBodyHtml = "";
      if (ui.bottomTab === "inj") {
        const allFlagged = DATA.flagged || [];
        let injList;
        if (ui.injScope === "you") {
          injList = allFlagged.filter(p => MY_TEAM_SET.has(p.id));
        } else {
          const baseCount = allFlagged.filter(p => MY_TEAM_SET.has(p.id) || p.t100k >= 1.0 || p.sel >= 3.0).length;
          const target = Math.min(24, Math.max(9, Math.ceil(baseCount / 3) * 3));
          if (allFlagged.length >= target) injList = allFlagged.slice(0, target);
          else if (allFlagged.length >= 3) injList = allFlagged.slice(0, Math.floor(allFlagged.length / 3) * 3);
          else injList = allFlagged;
        }
        bottomBodyHtml = injList.length ? `
          <div class="inj-grid">
            ${injList.map(p => {
              const isYou = MY_TEAM_SET.has(p.id);
              const chCls = p.chance === 0 ? "tag-dn" : (p.chance < 75 ? "tag-warn" : "tag-up");
              const injTxt = p.inj || "Flagged";
              const newsTxt = (p.news && p.news !== injTxt) ? p.news : "";
              return `
                <div class="inj-card ${isYou ? "is-you" : ""}">
                  <div class="inj-top">
                    <div class="p-cell" style="min-width:0;">
                      ${crestHTML(p.team, 20)}
                      <div style="min-width:0;">
                        <div class="p-name">${esc(p.name)} ${ycBadgeHTML(p.yc)} ${isYou ? '<span class="tag tag-you">YOU</span>' : ""}</div>
                        <div class="p-sub">${esc(p.team)} · ${esc(p.pos)} · £${p.cost.toFixed(1)}m</div>
                      </div>
                    </div>
                    <div class="inj-right">
                      <span class="tag ${chCls}">${p.chance}%</span>
                      <span class="inj-own tabular ${p.t100k >= 5.0 ? "c-primary" : ""}">${p.t100k.toFixed(1)}%</span>
                    </div>
                  </div>
                  <div class="inj-mid">${esc(injTxt)}${p.exp_ret ? ` <span class="c-muted" style="font-weight:600;">(${esc(p.exp_ret)})</span>` : ""}</div>
                  ${newsTxt ? `<div class="inj-news">${esc(newsTxt)}</div>` : ""}
                </div>
              `;
            }).join("")}
          </div>
        ` : `<div class="empty-box">${ui.injScope === "you" ? (MY_TEAM ? "No flagged players in your squad!" : "Enter your Team ID above to check squad injuries.") : "No relevant flagged players."}</div>`;
      } else {
        const renderPkHtml = (arr) => {
          if (!arr || !arr.length) return '<span class="c-muted">—</span>';
          const vis = arr.slice(0, 3);
          const extra = arr.slice(3);
          const chips = vis.map(n => {
            const isPrimaryPk = !String(n).endsWith("*");
            return `<span class="sp-chip ${isPrimaryPk ? "sp-chip-pk1" : ""}">${esc(n)}</span>`;
          }).join("");
          const moreChip = extra.length
            ? `<span class="sp-chip sp-chip-more" title="${esc(arr.join(", "))}">+${extra.length}</span>`
            : "";
          return `<div class="sp-wrap">${chips}${moreChip}</div>`;
        };
        const renderTakerText = (arr) => (arr && arr.length)
          ? `<span class="sp-taker">${esc(arr.join(", "))}</span>`
          : '<span class="c-muted">—</span>';
        const renderSpTable = (list) => `
          <div class="sp-half">
            <table class="mini-tbl sp-tbl">
              <colgroup>
                <col class="sp-col-club" />
                <col class="sp-col-pk" />
                <col class="sp-col-ck" />
                <col class="sp-col-fk" />
              </colgroup>
              <thead><tr>
                <th class="l">Club</th>
                <th class="l">Penalties</th>
                <th class="l">Corners</th>
                <th class="l">Free Kicks</th>
              </tr></thead>
              <tbody>
                ${list.map(sp => `
                  <tr>
                    <td class="l"><div class="p-cell">${crestHTML(sp.team, 17)}<span class="p-name fx-full">${esc(TEAMS[sp.team]?.name || sp.team)}</span><span class="p-name fx-abbr">${esc(sp.team)}</span></div></td>
                    <td class="l">${renderPkHtml(sp.pk || [])}</td>
                    <td class="l">${renderTakerText(sp.ck || [])}</td>
                    <td class="l">${renderTakerText(sp.fk || [])}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        `;
        const allSp = DATA.set_pieces || [];
        const mid = Math.ceil(allSp.length / 2);
        bottomBodyHtml = `
          <div class="sp-split">
            ${renderSpTable(allSp.slice(0, mid))}
            ${renderSpTable(allSp.slice(mid))}
          </div>
        `;
      }

      const showSquadStrip = MY_TEAM && (squadFlagged.length > 0 || squadPriceRisk.length > 0 || squadYcRisk.length > 0);

      app.innerHTML = `
        ${MY_TEAM_ERR ? `<div class="banner-warn">Team ID error: ${esc(MY_TEAM_ERR)}</div>` : ""}
        <section class="card nav-bar">
          <div class="nav-left">
            <span class="pl-emblem" style="-webkit-mask-image:url('${DATA.pl_icon}');mask-image:url('${DATA.pl_icon}');"></span>
            <span class="nav-title">FPL Main Hub</span>
            <span class="nav-pill tabular">GW${DATA.next_gw} Hub</span>
          </div>
          <div class="nav-right">
            <div class="tid-inline" title="Synced FPL Manager ID across all FPL pages">
              <input type="text" inputmode="numeric" id="inp-tid" placeholder="Team ID" value="${esc(DATA.active_team_id || "")}" />
              <button type="button" class="tid-btn" id="btn-tid-load">Load</button>
              ${DATA.active_team_id ? `<button type="button" class="tid-btn" id="btn-tid-clear" title="Clear Team ID">✕</button>` : ""}
            </div>
            <div class="upd-meta">Updated: <b>${esc(DATA.updated_at)}</b></div>
          </div>
        </section>

        <section class="kpi-grid">
          <div class="card kpi-card">
            <span class="kpi-lbl">GW${DATA.next_gw} Deadline</span>
            <span class="kpi-val tabular c-primary" id="cd-deadline">—</span>
            <span class="kpi-sub">${esc(DATA.next_deadline_kyiv || "Upcoming")}</span>
          </div>
          <div class="card kpi-card">
            <span class="kpi-lbl">Next Price Change</span>
            <span class="kpi-val tabular" id="cd-price">—</span>
            <span class="kpi-sub"><span class="tag tag-up">▲ ${DATA.rising_cnt} likely rise</span><span class="tag tag-dn">▼ ${DATA.falling_cnt} likely fall</span></span>
          </div>
          <div class="card kpi-card">
            <span class="kpi-lbl">GW${DATA.next_gw} Model Leaders</span>
            <span class="kpi-val tabular">${topAtt ? `${esc(topAtt.team)} ${topAtt.xg.toFixed(2)} xG` : "—"}</span>
            <span class="kpi-sub"><span>${topAtt ? `vs ${esc(topAtt.opp)}` : ""}${topCs ? ` · CS: <b>${esc(topCs.team)} ${topCs.cs.toFixed(0)}%</b>` : ""}</span></span>
          </div>
          <div class="card kpi-card${MY_TEAM ? "" : " kpi-cta"}"${MY_TEAM ? "" : ' id="kpi-connect-squad" title="Focus Manager ID input above"'}>
            <span class="kpi-lbl">${MY_TEAM ? esc(MY_TEAM.team_name || "Your Squad") : "Your Squad Pulse"}</span>
            ${MY_TEAM ? `
              <span class="kpi-val tabular">${MY_TEAM_SET.size} players</span>
              <span class="kpi-sub">
                <span class="tag ${squadFlagged.length ? "tag-warn" : "tag-up"}">${squadFlagged.length} flagged</span>
                <span class="tag ${squadPriceRisk.length ? "tag-dn" : "tag-up"}">${squadPriceRisk.length} price risk</span>
              </span>
            ` : `
              <span class="kpi-val c-primary" style="font-size:15px;">Connect squad</span>
              <span class="kpi-sub">Track flags, cards &amp; price moves →</span>
            `}
          </div>
        </section>

        <nav class="jump-bar" aria-label="Quick section jump">
          <button type="button" class="jump-pill" data-jump="sec-cap">Captaincy</button>
          <button type="button" class="jump-pill" data-jump="sec-price">Prices &amp; Movers</button>
          <button type="button" class="jump-pill" data-jump="sec-fx">Fixtures</button>
          <button type="button" class="jump-pill" data-jump="sec-runs">6-GW Swings</button>
          <button type="button" class="jump-pill" data-jump="sec-bottom">Injuries / Set Pieces</button>
        </nav>

        ${showSquadStrip ? `
          <div class="alert-strip">
            <span><b>Squad Alerts (${esc(MY_TEAM.team_name || "Your Team")}):</b></span>
            <div class="alert-chips">
              ${squadFlagged.map(p => `<span class="alert-chip">${crestHTML(p.team, 14)} ${esc(p.name)} ${ycBadgeHTML(p.yc)} <span class="c-amber">${p.chance}%</span></span>`).join("")}
              ${squadYcRisk.filter(p => !squadFlagged.some(f => f.id === p.id)).map(p => `<span class="alert-chip">${crestHTML(p.team, 14)} ${esc(p.name)} ${ycBadgeHTML(p.yc)} <span class="c-amber">${p.yc} YC</span></span>`).join("")}
              ${squadPriceRisk.map(p => `<span class="alert-chip">${crestHTML(p.team, 14)} ${esc(p.name)} <span style="color:${p.pct >= 0 ? "var(--green)" : "var(--red)"};">${p.pct > 0 ? "+" : ""}${p.pct.toFixed(0)}%</span></span>`).join("")}
            </div>
          </div>
        ` : ""}

        <div class="grid-2" id="sec-cap">
          <section class="card sec-card">
            <div class="sec-hdr">
              <span>GW${DATA.next_gw} Captaincy Shortlist</span>
              <span class="c-muted">xGI/90 × Team xG · PK+</span>
            </div>
            <table class="mini-tbl">
              <thead><tr><th class="l">Player</th><th title="Next gameweek fixture">Fixture</th><th title="Team projected expected goals">Tm xG</th><th title="Non-penalty expected goal involvements per 90 mins">xGI/90</th><th title="Raw ownership (%) among Top 100k managers">100K%</th></tr></thead>
              <tbody>${capHtml}</tbody>
            </table>
          </section>

          <section class="card sec-card">
            <div class="sec-hdr">
              <span>Top Differentials (&lt;10% Top 100K)</span>
              <span class="c-muted">xGI/90 × 6-GW xG/GW</span>
            </div>
            <table class="mini-tbl">
              <thead><tr><th class="l">Player</th><th title="Non-penalty expected goal involvements per 90 mins">xGI/90</th><th title="Projected average team xG per gameweek over the next 6 gameweeks">6GW xG/GW</th><th title="Recent FPL points form">Form</th><th title="Raw ownership (%) among Top 100k managers">100K%</th></tr></thead>
              <tbody>${diffHtml}</tbody>
            </table>
          </section>
        </div>

        <div class="grid-2" id="sec-price">
          <section class="card sec-card">
            <div class="sec-hdr">
              <span>Tonight's Price Watch</span>
              <div class="seg">
                <button type="button" class="${ui.priceTab === "up" ? "active" : ""}" data-ptab="up">Risers</button>
                <button type="button" class="${ui.priceTab === "dn" ? "active" : ""}" data-ptab="dn">Fallers</button>
              </div>
            </div>
            <table class="mini-tbl">
              <thead><tr><th class="l">Player</th><th class="ctr" title="Current progress toward next ±£0.1m price threshold (±100%)">Progress</th><th class="ctr hide-sm" title="Estimated hourly progress velocity">Per Hr</th><th class="ctr" title="Projected progress at tonight's price change run">Forecast</th></tr></thead>
              <tbody>${priceHtml}</tbody>
            </table>
          </section>

          <section class="card sec-card">
            <div class="sec-hdr">
              <span>24h Transfer Movers</span>
              <div class="seg">
                <button type="button" class="${ui.txTab === "in" ? "active" : ""}" data-ttab="in">Most Bought</button>
                <button type="button" class="${ui.txTab === "out" ? "active" : ""}" data-ttab="out">Most Sold</button>
              </div>
            </div>
            <table class="mini-tbl">
              <thead><tr><th class="l">Player</th><th class="hide-sm" title="Transfers in over the last 24 hours">In 24h</th><th class="hide-sm" title="Transfers out over the last 24 hours">Out 24h</th><th title="Net transfers (In − Out) over last 24h">Net 24h</th><th title="Ownership among Top 100k managers">100K%</th></tr></thead>
              <tbody>${txHtml}</tbody>
            </table>
          </section>
        </div>

        <section class="card sec-card" id="sec-fx">
          <div class="sec-hdr">
            <span>GW${DATA.next_gw} Fixtures Preview · xG &amp; Clean Sheet %</span>
            <span class="c-muted hide-sm" style="display:inline-flex;align-items:center;gap:8px;">${anyOdds ? '<span style="display:inline-flex;align-items:center;gap:4px;"><span style="width:6px;height:6px;border-radius:999px;background:var(--primary);display:inline-block;"></span>Odds</span><span>·</span>' : ""}${(DATA.gw_fixtures || []).length} matches</span>
          </div>
          <div class="fx-grid">${fxHtml}</div>
        </section>

        <div class="grid-2" id="sec-runs">
          <section class="card sec-card">
            <div class="sec-hdr">
              <span>Best Attacking Runs · GW${DATA.next_gw}–GW${DATA.next_gw + 5}</span>
              <div class="seg">
                <button type="button" class="${ui.attRunMode === "abs" ? "active" : ""}" data-arun="abs">Abs</button>
                <button type="button" class="${ui.attRunMode === "fdr" ? "active" : ""}" data-arun="fdr">Pure FDR</button>
              </div>
            </div>
            <table class="mini-tbl runs-tbl">
              <thead><tr><th class="l">Club</th><th class="ctr" title="${ui.attRunMode === "fdr" ? "Opponent-relative attacking fixture difficulty (>1.00 easier)" : "Average projected team xG per gameweek"}">${ui.attRunMode === "fdr" ? "Att FDR" : "xG/GW"}</th><th class="ctr hide-sm" title="${ui.attRunMode === "fdr" ? "Average projected team xG per gameweek" : "Total projected team xG over next 6 gameweeks"}">${ui.attRunMode === "fdr" ? "xG/GW" : "6-GW xG"}</th><th class="l">Next 6 Opponents</th></tr></thead>
              <tbody>${renderRuns(true)}</tbody>
            </table>
          </section>

          <section class="card sec-card">
            <div class="sec-hdr">
              <span>Best Defensive Runs · GW${DATA.next_gw}–GW${DATA.next_gw + 5}</span>
              <div class="seg">
                <button type="button" class="${ui.defRunMode === "abs" ? "active" : ""}" data-drun="abs">Abs</button>
                <button type="button" class="${ui.defRunMode === "fdr" ? "active" : ""}" data-drun="fdr">Pure FDR</button>
              </div>
            </div>
            <table class="mini-tbl runs-tbl">
              <thead><tr><th class="l">Club</th><th class="ctr" title="${ui.defRunMode === "fdr" ? "Opponent-relative defensive fixture difficulty (>1.00 easier)" : "Average clean sheet probability per gameweek"}">${ui.defRunMode === "fdr" ? "Def FDR" : "CS%"}</th><th class="ctr hide-sm" title="${ui.defRunMode === "fdr" ? "Average clean sheet probability per gameweek" : "Expected clean sheets summed over next 6 gameweeks"}">${ui.defRunMode === "fdr" ? "CS%" : "6-GW xCS"}</th><th class="l">Next 6 Opponents</th></tr></thead>
              <tbody>${renderRuns(false)}</tbody>
            </table>
          </section>
        </div>

        <section class="card sec-card" id="sec-bottom">
          <div class="sec-hdr">
            <div style="display:inline-flex;align-items:center;gap:8px;">
              <div class="seg">
                <button type="button" class="${ui.bottomTab === "inj" ? "active" : ""}" data-btab="inj">Injuries &amp; Flags</button>
                <button type="button" class="${ui.bottomTab === "sp" ? "active" : ""}" data-btab="sp">Set-Piece Takers (20 Clubs)</button>
              </div>
            </div>
            ${ui.bottomTab === "inj" ? `
              <div class="seg">
                <button type="button" class="${ui.injScope === "rel" ? "active" : ""}" data-isc="rel">Relevant</button>
                <button type="button" class="${ui.injScope === "you" ? "active" : ""}" data-isc="you">My Squad (${squadFlagged.length})</button>
              </div>
            ` : ""}
          </div>
          ${bottomBodyHtml}
        </section>
      `;

      saveUi();
      tickCountdowns();
      bindEvents();
      updateFrameHeight();
    }

    function bindEvents() {
      document.querySelectorAll("[data-ptab]").forEach(b => b.addEventListener("click", () => { ui.priceTab = b.dataset.ptab; render(); }));
      document.querySelectorAll("[data-ttab]").forEach(b => b.addEventListener("click", () => { ui.txTab = b.dataset.ttab; render(); }));
      document.querySelectorAll("[data-arun]").forEach(b => b.addEventListener("click", () => { ui.attRunMode = b.dataset.arun; render(); }));
      document.querySelectorAll("[data-drun]").forEach(b => b.addEventListener("click", () => { ui.defRunMode = b.dataset.drun; render(); }));
      document.querySelectorAll("[data-btab]").forEach(b => b.addEventListener("click", () => { ui.bottomTab = b.dataset.btab; render(); }));
      document.querySelectorAll("[data-isc]").forEach(b => b.addEventListener("click", () => { ui.injScope = b.dataset.isc; render(); }));
      document.querySelectorAll("[data-jump]").forEach(b => b.addEventListener("click", () => {
        const el = document.getElementById(b.dataset.jump);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
      }));
      const kpiCta = document.getElementById("kpi-connect-squad");
      if (kpiCta) kpiCta.addEventListener("click", () => {
        const inp = document.getElementById("inp-tid");
        const box = inp ? inp.closest(".tid-inline") : null;
        if (inp) { inp.focus(); inp.select(); }
        if (box) {
          box.classList.remove("tid-pulse");
          void box.offsetWidth;
          box.classList.add("tid-pulse");
          setTimeout(() => box.classList.remove("tid-pulse"), 1200);
        }
      });

      const tidInp = document.getElementById("inp-tid");
      const tidLoad = document.getElementById("btn-tid-load");
      const tidClr = document.getElementById("btn-tid-clear");
      let tidBusy = false;
      const applyTid = (clearFlag = false) => {
        if (tidBusy) return;
        const raw = clearFlag ? "" : (tidInp ? tidInp.value.trim() : "");
        if (!clearFlag && raw && !/^\d+$/.test(raw)) { if (tidInp) tidInp.focus(); return; }
        tidBusy = true;
        if (tidLoad) { tidLoad.disabled = true; tidLoad.textContent = "…"; }
        if (tidClr) tidClr.disabled = true;
        setTimeout(() => {
          tidBusy = false;
          if (tidLoad) { tidLoad.disabled = false; tidLoad.textContent = "Load"; }
          if (tidClr) tidClr.disabled = false;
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
      if (tidLoad) tidLoad.addEventListener("click", () => applyTid(false));
      if (tidClr) tidClr.addEventListener("click", () => applyTid(true));
      if (tidInp) tidInp.addEventListener("keydown", ev => { if (ev.key === "Enter") { ev.preventDefault(); applyTid(false); } });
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
    setInterval(tickCountdowns, 1000);
    render();
  </script>
</body>
</html>
"""


def _fetch_latest_scraped_at() -> str:
    try:
        r = api_get(f"{API_BASE}/fpl_metadata", timeout=5)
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
        and st.session_state.get("_hub_last_refresh_ts") != latest_ts
    ):
        st.session_state["_hub_last_refresh_ts"] = latest_ts
        load_shared_fpl_metadata.clear()
        load_shared_fpl_players_df.clear()
        load_player_stats_meta.clear()
        load_fixtures_model.clear()
        load_pl_bookmaker_odds.clear()
        st.rerun(scope="app")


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
        val = str(st.session_state.get("ov_tid_bridge", "") or "").strip()
        if val == "__CLEAR__":
            st.session_state["tr_team_id"] = ""
            st.session_state["oa_team_id_input"] = ""
            st.session_state["tr_team_id_input"] = ""
        elif val.isdigit() and int(val) > 0:
            clean = str(int(val))
            st.session_state["tr_team_id"] = clean
            st.session_state["oa_team_id_input"] = clean
            st.session_state["tr_team_id_input"] = clean

    st.session_state["ov_tid_bridge"] = _safe_str(st.session_state.get("tr_team_id", ""))
    st.text_input(
        "fpl_tid_bridge",
        key="ov_tid_bridge",
        on_change=_on_tid_bridge,
        label_visibility="collapsed",
    )

    active_tid = _safe_str(st.session_state.get("tr_team_id", ""))
    tasks = {
        "meta": load_fpl_metadata,
        "df": load_players_df,
        "pstats": load_player_stats_meta,
        "fx_df": load_fixtures_model,
        "teams_meta": load_team_meta,
        "odds": load_pl_bookmaker_odds,
    }
    if active_tid.isdigit() and int(active_tid) > 0:
        tasks["my_team"] = lambda tid=int(active_tid): load_my_team(tid)
    try:
        if "my_team" in tasks:
            with st.spinner("Loading FPL squad..."):
                res = run_parallel(tasks, max_workers=4)
        else:
            res = run_parallel(tasks, max_workers=4)
        my_team_data, my_team_err = res.get("my_team", (None, None))
        meta = res["meta"]
        df = res["df"]
        pstats = res["pstats"]
        fx_df = res["fx_df"]
        teams_meta = res["teams_meta"]
        pair_to_odds = res["odds"]
    except Exception as e:
        render_api_error("FPL Main Hub", e)
        st.stop()

    render_data_health_banner(meta.get("scraped_at"), sla_minutes=45, label="FPL data", data_empty=df.empty)
    bundle = build_bundle(
        df, pstats, fx_df, teams_meta, meta, my_team_data, my_team_err, active_tid,
        pair_to_odds=pair_to_odds,
    )
    bundle_json = json.dumps(bundle, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    html_str = HTML_TEMPLATE.replace("__BUNDLE_JSON__", bundle_json)
    if not active_tid or not my_team_err:
        html_str = inject_cookie_sync(html_str, {COOKIE_FPL_TEAM_ID: active_tid})
    else:
        html_str = inject_tz_cookie_sync(html_str)
    components.html(html_str, height=1200, scrolling=False)
    _watch_data_updates(str(meta.get("scraped_at") or ""))


if __name__ == "__main__":
    main()
