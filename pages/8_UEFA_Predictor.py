from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import math
import re
import time
import numpy as np
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="UEFA Predictor", layout="wide", initial_sidebar_state="auto")
import os as _os, sys as _sys
_ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _ROOT_DIR not in _sys.path:
    _sys.path.insert(0, _ROOT_DIR)
from sidebar_icons import inject_sidebar_icons
inject_sidebar_icons()


st.markdown("""
<style>
    html, body, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
        overscroll-behavior: none !important;
    }
    [data-testid="stHeaderActionElements"], a.header-anchor {
        display: none !important;
    }
    .block-container {
        padding-top: 3.8rem !important;
        padding-bottom: 1rem !important;
        padding-left: 1.5rem !important;
        padding-right: 1.5rem !important;
        max-width: 100% !important;
    }
    @media (max-width: 640px) {
        .block-container {
            padding-left: 0.35rem !important;
            padding-right: 0.35rem !important;
        }
    }
    iframe[title="st.iframe"] {
        width: 100% !important;
        border: none !important;
        background: transparent !important;
    }
  @media (max-width: 420px) {
    .booster-card { padding: 9px 10px; }
    .booster-metrics { font-size: 10.6px; gap: 3px; }
    .booster-metrics .badge { font-size: 10.3px; padding: 1.5px 5px; gap: 2px; }
  }
</style>
""", unsafe_allow_html=True)

from fpl_common import API_BASE, api_get, format_ts_user, get_user_tz, inject_tz_cookie_sync, render_data_health_banner
POINT_TIERS = (0, 2, 3, 5, 6, 10, 15)


def _dixon_coles_adjustment(h, a, xg_home, xg_away, rho=-0.025):
    if h == 0 and a == 0:
        return max(0.0, 1.0 - rho * xg_home * xg_away)
    if h == 1 and a == 0:
        return max(0.0, 1.0 + rho * xg_away)
    if h == 0 and a == 1:
        return max(0.0, 1.0 + rho * xg_home)
    if h == 1 and a == 1:
        return max(0.0, 1.0 - rho)
    return 1.0


def _poisson_pmf(k, lam):
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return (lam ** k) * math.exp(-lam) / math.factorial(k)


def _build_dc_matrix(xg_h, xg_a, max_g_true=15, rho=-0.025):
    probs = np.zeros((max_g_true + 1, max_g_true + 1))
    for h in range(max_g_true + 1):
        ph = _poisson_pmf(h, xg_h)
        for a in range(max_g_true + 1):
            probs[h, a] = ph * _poisson_pmf(a, xg_a) * _dixon_coles_adjustment(h, a, xg_h, xg_a, rho=rho)
    total_p = probs.sum()
    if total_p > 0:
        probs /= total_p
    return probs


def ensure_enriched_match(match):
    """Backfills missing v2 fields (pts_dist, market_probs, shorts, popular_details) if older JSON is served."""
    m = dict(match)
    xg_h = float(m.get("xg_home", 0) or 0)
    xg_a = float(m.get("xg_away", 0) or 0)
    pops = set(m.get("popular_scores", []) or [])

    if not m.get("home_short"):
        m["home_short"] = re.sub(r"[^A-Za-z0-9]", "", str(m.get("home_team", "HOM")))[:3].upper() or "HOM"
    if not m.get("away_short"):
        m["away_short"] = re.sub(r"[^A-Za-z0-9]", "", str(m.get("away_team", "AWY")))[:3].upper() or "AWY"
    m.setdefault("home_logo", "")
    m.setdefault("away_logo", "")
    m.setdefault("start_at", m.get("match_date", ""))
    m.setdefault("match_date", "")
    m.setdefault("status", "")
    raw_actual = m.get("actual_score")
    valid_actual = None
    if raw_actual:
        not_kicked_off = False
        s_at = str(m.get("start_at") or "").strip()
        if "T" in s_at:
            try:
                if datetime.fromisoformat(s_at.replace("Z", "+00:00")).timestamp() > time.time():
                    not_kicked_off = True
            except Exception:
                pass
        if not not_kicked_off:
            m_ac = re.match(r"^\s*(\d{1,2})\s*[-:]\s*(\d{1,2})\s*$", str(raw_actual))
            if m_ac:
                g1, g2 = m_ac.group(1), m_ac.group(2)
                if not ((len(g1) > 1 and g1.startswith("0")) or (len(g2) > 1 and g2.startswith("0"))):
                    h_ac, a_ac = int(g1), int(g2)
                    if not (h_ac > 14 or a_ac > 14 or (h_ac >= 10 and a_ac >= 10)):
                        valid_actual = f"{h_ac}-{a_ac}"
    m["actual_score"] = valid_actual
    m.setdefault("dc_rho", -0.025)
    if "popular_details" not in m or not isinstance(m.get("popular_details"), dict):
        m["popular_details"] = {s: None for s in pops}

    need_dc = (
        not m.get("prob_matrix")
        or not m.get("market_probs")
        or not m.get("pts_dist")
        or not m.get("beat_crowd_matrix")
    )
    if need_dc:
        max_gt = 15
        rho_val = float(m["dc_rho"] if m["dc_rho"] is not None else -0.025)
        dc = _build_dc_matrix(xg_h, xg_a, max_g_true=max_gt, rho=rho_val)
        if not m.get("prob_matrix"):
            m["prob_matrix"] = {
                f"{h}-{a}": round(float(dc[h, a]) * 100, 1)
                for h in range(7) for a in range(7)
            }
        if not m.get("market_probs"):
            m["market_probs"] = {
                "home_win": round(float(np.sum(np.tril(dc, -1))) * 100, 1),
                "draw": round(float(np.sum(np.diag(dc))) * 100, 1),
                "away_win": round(float(np.sum(np.triu(dc, 1))) * 100, 1),
                "over_2_5": round(float(sum(dc[h, a] for h in range(max_gt + 1) for a in range(max_gt + 1) if h + a > 2)) * 100, 1),
                "btts": round(float(sum(dc[h, a] for h in range(1, max_gt + 1) for a in range(1, max_gt + 1))) * 100, 1),
                "cs_home": round(float(sum(dc[h, 0] for h in range(max_gt + 1))) * 100, 1),
                "cs_away": round(float(sum(dc[0, a] for a in range(max_gt + 1))) * 100, 1),
            }
        if not m.get("pts_dist"):
            pts_dist = {}
            for hp in range(7):
                for ap in range(7):
                    key = f"{hp}-{ap}"
                    is_pop = key in pops
                    buckets = {str(k): 0.0 for k in POINT_TIERS}
                    for ht in range(max_gt + 1):
                        for at in range(max_gt + 1):
                            p_true = float(dc[ht, at])
                            pts = 0
                            if (hp - ap > 0) - (hp - ap < 0) == (ht - at > 0) - (ht - at < 0):
                                pts += 3
                            if hp == ht:
                                pts += 2
                            if ap == at:
                                pts += 2
                            if (hp - ap) == (ht - at):
                                pts += 3
                            if hp == ht and ap == at and not is_pop:
                                pts += 5
                            buckets[str(pts)] = buckets.get(str(pts), 0.0) + p_true
                    pts_dist[key] = {k: round(v * 100, 1) for k, v in buckets.items()}
            m["pts_dist"] = pts_dist
        if not m.get("beat_crowd_matrix"):
            pts_sheets = {}
            for hp in range(7):
                for ap in range(7):
                    key = f"{hp}-{ap}"
                    is_pop = key in pops
                    sheet = np.zeros((max_gt + 1, max_gt + 1), dtype=float)
                    for ht in range(max_gt + 1):
                        for at in range(max_gt + 1):
                            pts = 0
                            if (hp - ap > 0) - (hp - ap < 0) == (ht - at > 0) - (ht - at < 0):
                                pts += 3
                            if hp == ht:
                                pts += 2
                            if ap == at:
                                pts += 2
                            if (hp - ap) == (ht - at):
                                pts += 3
                            if hp == ht and ap == at and not is_pop:
                                pts += 5
                            sheet[ht, at] = pts
                    pts_sheets[key] = sheet
            pop_det = m["popular_details"]
            zipf_w = [0.40, 0.27, 0.18, 0.10, 0.05]
            valid_pops = sorted(
                [k for k in pops if k in pts_sheets],
                key=lambda k: -(pop_det.get(k) or 0),
            )
            if valid_pops:
                raw_w = [float(pop_det.get(k) or 0) for k in valid_pops]
                ws = np.array(raw_w, dtype=float) if sum(raw_w) > 0 else np.array(zipf_w[:len(valid_pops)], dtype=float)
                ws /= ws.sum()
                crowd_sheet = sum(w * pts_sheets[k] for w, k in zip(ws, valid_pops))
            else:
                top_k = max(m["prob_matrix"], key=m["prob_matrix"].get)
                crowd_sheet = pts_sheets[top_k]
            beat_m = {}
            for key, sheet in pts_sheets.items():
                diff = sheet - crowd_sheet
                win_mask = (diff > 1e-6).astype(float) + 0.5 * (np.abs(diff) <= 1e-6).astype(float)
                beat_m[key] = round(float(np.sum(dc * win_mask)) * 100, 1)
            m["beat_crowd_matrix"] = beat_m

    return m


def _fetch_single_md(tour, md):
    try:
        r = api_get(f"{API_BASE}/predictor/{tour.lower()}/{md}", timeout=5)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    try:
        r = api_get(f"{API_BASE}/predictor_{tour.lower()}", timeout=5)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return None


def _format_updated_ts(dt_raw, user_tz=None) -> str:
    if not dt_raw or str(dt_raw).strip() in ("", "Unknown", "None"):
        return "Unknown"
    s = str(dt_raw).strip()
    dt = None
    for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.strptime(s, fmt)
            break
        except ValueError:
            continue
    if dt is None:
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return s
    res = format_ts_user(dt, include_tz=True, strip_day_zero=True, user_tz=user_tz)
    return res or s


def _fetch_predictor_version():
    try:
        r = api_get(f"{API_BASE}/predictor_manifest", timeout=4)
        if r.status_code == 200:
            m = r.json()
            return json.dumps(
                {
                    "last_updated": m.get("last_updated"),
                    "tournaments": m.get("tournaments"),
                },
                sort_keys=True,
                ensure_ascii=False,
            )
    except Exception:
        pass
    return None


@st.cache_data(ttl=120, max_entries=1)
def load_all_predictor_bundle():
    manifest = None
    try:
        r = api_get(f"{API_BASE}/predictor_manifest", timeout=5)
        if r.status_code == 200:
            manifest = r.json()
    except Exception:
        pass

    tournaments_meta = manifest.get("tournaments", {}) if manifest else {}
    if tournaments_meta:
        available_tournaments = [
            t for t in ["UCL", "UEL", "UECL", "UWCL"]
            if t in tournaments_meta and tournaments_meta[t].get("matchdays")
        ]
    else:
        available_tournaments = []
        for t in ["UCL", "UEL", "UECL", "UWCL"]:
            try:
                r = api_get(f"{API_BASE}/predictor_{t.lower()}", timeout=3)
                if r.status_code == 200:
                    available_tournaments.append(t)
                    tournaments_meta[t] = {"matchdays": [1], "current_matchday": 1}
            except Exception:
                pass

    if not available_tournaments:
        return None

    jobs = []
    for tour in available_tournaments:
        for md in tournaments_meta.get(tour, {}).get("matchdays", []):
            jobs.append((tour, int(md)))

    datasets = {tour: {} for tour in available_tournaments}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda jm: _fetch_single_md(jm[0], jm[1]), jobs))

    for (tour, md), raw_data in zip(jobs, results):
        if raw_data and raw_data.get("matches"):
            datasets[tour][str(md)] = {
                "tournament": raw_data.get("tournament", tour),
                "matchday": int(raw_data.get("matchday", md)),
                "last_updated_raw": raw_data.get("last_updated", "Unknown"),
                "last_updated": raw_data.get("last_updated", "Unknown"),
                "matches": [ensure_enriched_match(m) for m in raw_data.get("matches", [])],
            }

    # Prune tournaments/matchdays without valid loaded data
    valid_tours = []
    valid_meta = {}
    for tour in available_tournaments:
        loaded_mds = sorted(int(k) for k in datasets[tour].keys())
        if loaded_mds:
            valid_tours.append(tour)
            orig_curr = tournaments_meta.get(tour, {}).get("current_matchday", loaded_mds[-1])
            curr_md = orig_curr if orig_curr in loaded_mds else loaded_mds[-1]
            valid_meta[tour] = {"matchdays": loaded_mds, "current_matchday": curr_md}

    if not valid_tours:
        return None

    manifest_ver = None
    if manifest:
        manifest_ver = json.dumps(
            {
                "last_updated": manifest.get("last_updated"),
                "tournaments": manifest.get("tournaments"),
            },
            sort_keys=True,
            ensure_ascii=False,
        )

    return {
        "tournaments": valid_tours,
        "meta": valid_meta,
        "datasets": datasets,
        "manifest_ver": manifest_ver,
    }


bundle = load_all_predictor_bundle()
if not bundle:
    st.warning("No Predictor data available. Please verify that the backend API is running.")
    st.stop()

st.session_state["predictor_data_ver"] = bundle.get("manifest_ver") or _fetch_predictor_version()

_first_tour = (bundle.get("tournaments") or [None])[0]
_first_md = ((bundle.get("meta") or {}).get(_first_tour) or {}).get("current_matchday") if _first_tour else None
_first_ds = ((bundle.get("datasets") or {}).get(_first_tour) or {}).get(str(_first_md)) or ((bundle.get("datasets") or {}).get(_first_tour) or {}).get(_first_md) or {}
_first_upd_raw = _first_ds.get("last_updated_raw") or _first_ds.get("last_updated")
_first_upd_iso = _first_upd_raw
if _first_upd_raw:
    try:
        from zoneinfo import ZoneInfo as _ZI
        _dt_p = datetime.strptime(str(_first_upd_raw).strip(), "%d/%m/%Y %H:%M").replace(tzinfo=_ZI("Europe/Kyiv"))
        _first_upd_iso = _dt_p.isoformat()
    except Exception:
        pass
render_data_health_banner(_first_upd_iso, sla_minutes=180, label="UEFA Predictor", data_empty=False)

_utz = get_user_tz()
_out_datasets = {
    t: {
        md_k: {
            **ds_v,
            "last_updated": _format_updated_ts(ds_v.get("last_updated_raw") or ds_v.get("last_updated"), user_tz=_utz),
        }
        for md_k, ds_v in md_map.items()
    }
    for t, md_map in (bundle.get("datasets") or {}).items()
}
_out_bundle = {**bundle, "datasets": _out_datasets}
bundle_json = json.dumps(_out_bundle, ensure_ascii=False).replace("</", "<\\/")

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<style>
  :root {
    --bg: #ffffff;
    --card: #ffffff;
    --card-2: #f0f2f6;
    --border: rgba(49, 51, 63, 0.16);
    --text: #31333f;
    --muted: #555867;
    --primary: #0369a1;
    --primary-fg: #ffffff;
    --gold: #b45309;
    --green: #047857;
    --red: #be123c;
    --purple: #7e22ce;
    --shadow: 0 2px 10px rgba(15, 23, 42, 0.06);
    --cell-text: #0f172a;
    --cell-shadow: none;
    --cell-border: rgba(15, 23, 42, 0.18);
    --cell-sev-bg: rgba(255, 255, 255, 0.86);
    --cell-sev-fg: #0369a1;
    --cell-pop-bg: rgba(255, 255, 255, 0.86);
    --cell-pop-fg: #92400e;
    --cell-pill-border: rgba(15, 23, 42, 0.16);
    --cell-fact-bg: #10b981;
    --cell-fact-fg: #052e16;
    --sel-outer: #0f172a;
    --sel-inner: #ffffff;
    --opt-ring: #d97706;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--text);
    font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    -webkit-font-smoothing: antialiased;
    -moz-osx-font-smoothing: grayscale;
    font-size: 14px;
    line-height: 1.4;
    overflow-x: hidden;
  }
  .tabular { font-variant-numeric: tabular-nums; }
  .app-shell {
    width: 100%;
    max-width: 1560px;
    margin: 0 auto;
    padding: 2px 2px 14px 2px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  button, select, input {
    font-family: inherit;
    font-size: 13px;
    color: inherit;
  }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: var(--shadow);
  }
  .btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    padding: 7px 12px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--text);
    font-weight: 600;
    font-size: 12.5px;
    cursor: pointer;
    transition: border-color 0.15s ease, background 0.15s ease;
    white-space: nowrap;
  }
  .btn:hover { border-color: var(--primary); }
  .btn.active {
    background: var(--primary);
    color: var(--primary-fg);
    border-color: var(--primary);
  }
  .sel {
    padding: 7px 10px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--text);
    font-weight: 600;
    font-size: 12.5px;
    cursor: pointer;
    max-width: 100%;
  }

  /* Toolbar */
  .toolbar { padding: 12px 14px; display: flex; flex-direction: column; gap: 10px; }
  .toolbar-top {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .toolbar-left, .toolbar-right {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
  .toolbar-selects, .toolbar-actions {
    display: inline-flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
  .tb-sep {
    width: 1px;
    height: 22px;
    background: var(--border);
    flex-shrink: 0;
    align-self: center;
  }
  .toolbar-filters {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding-top: 10px;
    border-top: 1px solid var(--border);
    font-size: 12.5px;
  }
  .filter-group {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
  }
  .filter-label {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    color: var(--muted);
  }
  .mobile-only { display: none; }

  /* KPI Strip */
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px;
  }
  .kpi-card {
    padding: 8px 12px;
    border-radius: 10px;
    background: var(--card);
    border: 1px solid var(--border);
    min-width: 0;
  }
  .kpi-label {
    font-size: 12px;
    color: var(--muted);
    margin-bottom: 3px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .kpi-val { font-size: 20px; font-weight: 800; line-height: 1.15; }

  /* Booster Podium */
  .section-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 8px;
  }
  .section-title {
    font-size: 13px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    color: var(--muted);
  }
  .booster-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px;
  }
  .booster-card {
    padding: 10px 12px;
    border-radius: 12px;
    background: var(--card);
    border: 2px solid var(--border);
    cursor: pointer;
    transition: transform 0.12s ease, border-color 0.15s ease;
    min-width: 0;
    text-align: left;
  }
  .booster-card:hover { transform: translateY(-1px); }
  .booster-card.rank-0 { border-color: rgba(245, 158, 11, 0.85); }
  .booster-card.rank-1 { border-color: rgba(148, 163, 184, 0.70); }
  .booster-card.rank-2 { border-color: rgba(217, 119, 6, 0.70); }
  .booster-card.selected { box-shadow: 0 0 0 2px var(--primary); }
  .booster-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    font-size: 12.5px;
    font-weight: 700;
    margin-bottom: 5px;
  }
  .booster-mid {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 6px;
  }
  .booster-teams {
    display: flex;
    align-items: center;
    gap: 6px;
    font-weight: 700;
    font-size: 14px;
    min-width: 0;
  }
  .truncate { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .score-big { font-size: 22px; font-weight: 900; flex-shrink: 0; }
  .booster-metrics {
    display: flex;
    flex-wrap: nowrap;
    align-items: center;
    justify-content: space-between;
    gap: 4px;
    padding-top: 6px;
    border-top: 1px solid var(--border);
    font-size: 11.3px;
    color: var(--muted);
    white-space: nowrap;
  }
  .booster-stat-inline { white-space: nowrap; min-width: 0; }
  .booster-metrics .badge {
    padding: 1.5px 6px;
    font-size: 11px;
    gap: 3px;
  }

  /* Badges */
  .badge {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 600;
    white-space: nowrap;
  }
  .badge-underdog {
    background: rgba(16, 185, 129, 0.14);
    color: var(--green);
    border: 1px solid rgba(16, 185, 129, 0.35);
  }
  .badge-flip {
    border-style: dashed;
  }
  .badge-pop {
    background: var(--card-2);
    color: var(--gold);
    border: 1px solid var(--border);
  }
  .badge-sev {
    background: rgba(2, 132, 199, 0.14);
    color: var(--primary);
    border: 1px solid rgba(2, 132, 199, 0.35);
  }
  .badge-fact {
    background: rgba(16, 185, 129, 0.16);
    color: var(--green);
    border: 1px solid rgba(16, 185, 129, 0.40);
  }

  /* Info Details */
  details.guide-box {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 8px 12px;
    font-size: 12.5px;
  }
  details.guide-box summary {
    cursor: pointer;
    font-weight: 700;
    color: var(--text);
  }
  .guide-body {
    margin-top: 8px;
    padding-top: 8px;
    border-top: 1px solid var(--border);
    color: var(--muted);
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }

  /* Cheat sheet drawer */
  .cheatsheet-wrap {
    padding: 12px 14px;
    overflow-x: auto;
  }
  .cs-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 12.5px;
    min-width: 680px;
  }
  .cs-table th, .cs-table td {
    padding: 7px 8px;
    border-bottom: 1px solid var(--border);
    text-align: center;
    vertical-align: middle;
  }
  .cs-table th { color: var(--muted); font-weight: 700; }
  .cs-table th.cs-num, .cs-table td.cs-num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .cs-pts-high { color: var(--green); font-weight: 800; }
  .cs-pts-pos  { color: var(--green); font-weight: 700; }
  .cs-pts-zero { color: var(--muted); font-weight: 600; }
  .cs-act-score { color: var(--muted); font-size: 11px; font-weight: 600; }
  .cs-table tr:hover td { background: var(--card-2); cursor: pointer; }
  .cs-crests { display: inline-flex; align-items: center; justify-content: center; gap: 3px; }
  .cs-vs { color: var(--muted); font-size: 10px; }
  .cs-score { color: var(--gold); font-size: 14px; font-weight: 800; }

  /* Master-Detail Workbench */
  .workbench {
    display: grid;
    grid-template-columns: minmax(275px, 31%) minmax(0, 1fr);
    gap: 14px;
    align-items: start;
  }
  .master-pane {
    display: flex;
    flex-direction: column;
    gap: 8px;
    min-width: 0;
  }
  .master-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
  }
  .sort-pills { display: flex; gap: 4px; flex-wrap: wrap; }
  .sort-btn {
    padding: 4px 8px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--card);
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }
  .sort-btn.active {
    background: var(--primary);
    color: var(--primary-fg);
    border-color: var(--primary);
  }
  /* Mobile Match Switcher (<= 760px) */
  .mob-nav-bar { display: none; }
  .mob-switcher-row {
    display: flex;
    align-items: stretch;
    gap: 6px;
    width: 100%;
  }
  .mob-arrow-btn {
    flex: 0 0 38px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--card);
    color: var(--text);
    font-size: 13px;
    font-weight: 800;
    cursor: pointer;
    transition: border-color 0.15s ease;
  }
  .mob-arrow-btn:hover { border-color: var(--primary); }
  .mob-match-select {
    flex: 1 1 auto;
    min-width: 0;
    width: 100%;
    text-overflow: ellipsis;
    background: var(--card);
    border: 1.5px solid var(--primary);
  }
  .mob-list-btn {
    width: 100%;
    justify-content: center;
    background: var(--card);
  }

  .master-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .match-item {
    width: 100%;
    text-align: left;
    padding: 10px 12px;
    border-radius: 12px;
    background: var(--card);
    border: 1px solid var(--border);
    cursor: pointer;
    display: flex;
    flex-direction: column;
    gap: 6px;
    transition: border-color 0.14s ease, background 0.14s ease;
  }
  .match-item:hover { background: var(--card-2); }
  .match-item.active {
    border: 2px solid var(--primary);
    background: var(--card-2);
  }
  .mi-row1 {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .mi-teams {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    font-weight: 700;
    font-size: 13.5px;
  }
  .mi-score-wrap {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    flex-shrink: 0;
  }
  .mi-close-pill {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 11px;
    font-weight: 800;
    line-height: 1;
    padding: 2px 5px;
    border-radius: 5px;
    border: 1px solid transparent;
    cursor: help;
  }
  .mi-close-pill.is-close {
    background: rgba(245, 158, 11, 0.16);
    color: var(--gold);
    border-color: rgba(245, 158, 11, 0.42);
  }
  .mi-close-pill.is-mid {
    background: rgba(2, 132, 199, 0.12);
    color: var(--primary);
    border-color: rgba(2, 132, 199, 0.32);
  }
  .mi-score {
    font-size: 17px;
    font-weight: 900;
    color: var(--gold);
    flex-shrink: 0;
  }
  .mi-row2 {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    font-size: 12px;
    color: var(--muted);
  }
  .crest-wrap {
    width: 22px;
    height: 22px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }
  .crest-wrap-lg {
    width: 38px;
    height: 38px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }
  .crest-img {
    width: 100%;
    height: 100%;
    object-fit: contain;
    display: block;
    filter: drop-shadow(0 0 1px rgba(128, 128, 128, 0.45));
  }

  /* Detail Pane */
  .detail-pane {
    display: flex;
    flex-direction: column;
    gap: 12px;
    min-width: 0;
  }
  .detail-box { padding: 14px; display: flex; flex-direction: column; gap: 12px; }
  .hero-top {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }
  .hero-teams {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
  }
  .hero-center { min-width: 0; flex: 1 1 auto; }
  .hero-badges { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  .hero-title { font-size: 17px; font-weight: 800; line-height: 1.2; }
  .hero-sub { font-size: 12.5px; color: var(--muted); margin-top: 2px; }
  .mob-inline { display: none; }

  .prob-bar {
    height: 8px;
    border-radius: 999px;
    overflow: hidden;
    background: var(--card-2);
    display: flex;
  }
  .prob-meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 12.5px;
    color: var(--muted);
    margin-top: 5px;
  }

  /* Strictly 7x7 Uniform-Row Matrix */
  .matrix-controls {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
    font-size: 12px;
    color: var(--muted);
  }
  .matrix-legend-items {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .legend-sq {
    display: inline-block;
    width: 11px;
    height: 11px;
    border: 2.5px solid;
    vertical-align: middle;
    margin-right: 4px;
  }
  .legend-plateau-svg {
    display: inline-block;
    vertical-align: -1px;
    margin-right: 4px;
  }
  .matrix-scroll {
    width: 100%;
    overflow-x: auto;
    border-radius: 10px;
    border: 1px solid var(--cell-border);
  }
  table.heatmap {
    width: 100%;
    min-width: 620px;
    border-collapse: collapse;
    text-align: center;
    table-layout: fixed;
  }
  table.heatmap thead tr { height: 36px; }
  table.heatmap tbody tr { height: 72px; }
  table.heatmap th, table.heatmap td {
    border: 1px solid var(--cell-border);
    padding: 0;
    vertical-align: middle;
  }
  table.heatmap th {
    background: var(--card-2);
    color: var(--text);
    font-weight: 800;
    font-size: 14.5px;
    height: 36px;
  }
  table.heatmap thead th:first-child {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.01em;
    width: 44px;
  }
  table.heatmap tbody th {
    height: 72px;
    width: 44px;
  }
  table.heatmap td {
    height: 72px;
    cursor: pointer;
    position: relative;
    color: var(--cell-text);
    text-shadow: var(--cell-shadow);
  }
  @media (hover: hover) {
    table.heatmap td:hover {
      z-index: 2;
      outline: 2px solid var(--sel-outer);
    }
  }
  table.heatmap td.cell-optimal {
    box-shadow: inset 0 0 0 2.5px var(--opt-ring), inset 0 0 0 4.5px var(--sel-inner);
    z-index: 2;
  }
  table.heatmap td.cell-selected {
    box-shadow: inset 0 0 0 3px var(--sel-outer), inset 0 0 0 5.5px var(--sel-inner), 0 2px 8px rgba(0, 0, 0, 0.25);
    z-index: 4;
  }
  table.heatmap td.cell-optimal.cell-selected {
    box-shadow: inset 0 0 0 3px var(--sel-outer), inset 0 0 0 5.5px #facc15, 0 2px 8px rgba(0, 0, 0, 0.25);
    z-index: 4;
  }
  table.heatmap td.cell-plateau::after {
    content: "";
    position: absolute;
    inset: 2px;
    border: 1.5px dashed var(--opt-ring);
    border-radius: 3px;
    pointer-events: none;
    opacity: 0.85;
  }
  table.heatmap td.cell-plateau.cell-selected::after { display: none; }
  table.heatmap td.cell-dim { opacity: 0.36; filter: grayscale(70%); }

  .cell-inner {
    height: 72px;
    min-height: 72px;
    max-height: 72px;
    padding: 6px 4.5px 5px 4.5px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    align-items: stretch;
    overflow: hidden;
  }
  .cell-top-row {
    height: 16px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 2px;
    white-space: nowrap;
  }
  .cell-badges-top {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    margin-left: auto;
  }
  .cell-sev {
    display: inline-block;
    padding: 1px 4px;
    border-radius: 4px;
    background: var(--cell-sev-bg);
    color: var(--cell-sev-fg);
    border: 1px solid var(--cell-pill-border);
    font-weight: 700;
    font-size: 10px;
    letter-spacing: -0.01em;
    line-height: 1.1;
    text-shadow: none;
  }
  .cell-pop-mini {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    padding: 1px 3.5px;
    border-radius: 4px;
    background: var(--cell-pop-bg);
    color: var(--cell-pop-fg);
    border: 1px solid var(--cell-pill-border);
    font-weight: 700;
    font-size: 9.5px;
    line-height: 1.1;
    text-shadow: none;
  }
  .mid-fact-pill {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 3px;
    padding: 1px 6px;
    border-radius: 999px;
    background: var(--cell-fact-bg);
    color: var(--cell-fact-fg);
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.35);
    line-height: 1.05;
    text-shadow: none;
  }
  .fact-chk-desk { font-size: 12px; font-weight: 900; }
  .mid-fact-legend {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    padding: 1px 6px;
    border-radius: 999px;
    background: var(--cell-fact-bg);
    color: var(--cell-fact-fg);
    font-size: 10.5px;
    font-weight: 800;
    line-height: 1.25;
  }
  .cell-mid-row {
    font-size: 19.5px;
    font-weight: 800;
    line-height: 1.05;
    letter-spacing: -0.025em;
    text-align: center;
    white-space: nowrap;
  }
  .cell-bot-row {
    font-size: 10.2px;
    line-height: 1.1;
    letter-spacing: -0.01em;
    text-align: center;
    white-space: nowrap;
  }
  .pr-lbl { font-weight: 500; opacity: 0.72; }
  .pr-val { font-weight: 700; opacity: 0.94; }
  .pr-sep { font-weight: 400; opacity: 0.45; margin: 0 3px; }
  .pop-underline {
    text-decoration: underline;
    text-decoration-color: var(--opt-ring);
    text-decoration-thickness: 1.75px;
    text-underline-offset: 3px;
  }

  /* Points Distribution Inspector */
  .inspector-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .inspector-title {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    font-size: 15.5px;
    font-weight: 800;
  }
  .insp-score-pill {
    padding: 1px 9px;
    border-radius: 7px;
    background: var(--card-2);
    border: 1px solid var(--gold);
    color: var(--gold);
    font-size: 18px;
    font-weight: 900;
  }
  .inspector-kpis {
    display: flex;
    flex-wrap: wrap;
    gap: 10px 14px;
    font-size: 12.8px;
  }
  .pts-stack-caption { font-size: 11.5px; color: var(--muted); margin-bottom: 4px; }
  .pts-stack {
    height: 12px;
    border-radius: 999px;
    overflow: hidden;
    background: var(--card-2);
    display: flex;
  }
  .tiers-grid {
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 7px;
  }
  .tier-card {
    padding: 7px 8px;
    border-radius: 10px;
    background: var(--card-2);
    border: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }
  .tier-card.tier-zero-prob { opacity: 0.42; }
  .tier-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 4px;
    font-size: 12px;
    font-weight: 800;
  }
  .tier-dot {
    width: 8px;
    height: 8px;
    border-radius: 999px;
    display: inline-block;
    flex-shrink: 0;
  }
  .tier-pct { font-size: 16.5px; font-weight: 900; line-height: 1.1; }
  .tier-pct-inline { display: none; }
  .tier-bot { display: flex; flex-direction: column; gap: 2px; flex: 1 1 auto; }
  .tier-desc { font-size: 11.5px; color: var(--muted); line-height: 1.2; }
  .tier-ev { font-size: 11.5px; font-weight: 700; color: var(--primary); margin-top: auto; padding-top: 2px; }

  /* Plateau & Closeness Strip */
  .plateau-box {
    border-top: 1px solid var(--border);
    padding-top: 8px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .plateau-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 4px 8px;
  }
  .plateau-title { font-size: 12px; font-weight: 800; color: var(--muted); }
  .plateau-badge {
    font-size: 11px;
    font-weight: 700;
    padding: 1px 7px;
    border-radius: 999px;
    border: 1px solid transparent;
    white-space: nowrap;
  }
  .closeness-close { background: rgba(245, 158, 11, 0.14); color: var(--gold); border-color: rgba(245, 158, 11, 0.35); }
  .closeness-mid { background: rgba(2, 132, 199, 0.13); color: var(--primary); border-color: rgba(2, 132, 199, 0.32); }
  .closeness-clear { background: rgba(22, 163, 74, 0.13); color: var(--green); border-color: rgba(22, 163, 74, 0.32); }
  .plateau-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
    gap: 6px;
  }
  .plateau-item {
    all: unset;
    box-sizing: border-box;
    width: 100%;
    padding: 6px 9px;
    border-radius: 8px;
    background: var(--card-2);
    border: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 2px;
    cursor: pointer;
    transition: border-color 0.14s ease, background 0.14s ease;
  }
  .plateau-item:hover { border-color: var(--primary); }
  .plateau-item.active {
    border-color: var(--primary);
    box-shadow: inset 0 0 0 1px var(--primary);
  }
  .plateau-item.outside { border-style: dashed; opacity: 0.84; }
  .plateau-item-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    font-size: 12.5px;
    font-weight: 800;
  }
  .plateau-sc { color: var(--text); }
  .plateau-tag { font-size: 10.5px; font-weight: 700; color: var(--muted); }
  .plateau-meta { font-size: 11px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

  /* Popular Picks Panel */
  .pop-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 4px 10px;
  }
  .pop-title { font-size: 13.5px; font-weight: 800; }
  .pop-sub { font-size: 12px; color: var(--muted); }
  .crowd-bars {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 6px;
  }
  .crowd-row {
    padding: 6px 9px;
    border-radius: 8px;
    background: var(--card-2);
    border: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 3px;
    font-size: 12px;
    cursor: pointer;
    transition: border-color 0.14s ease;
  }
  .crowd-row:hover { border-color: var(--primary); }
  .crowd-row.active {
    border-color: var(--primary);
    box-shadow: inset 0 0 0 1px var(--primary);
  }
  .crowd-row-top {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 4px;
    white-space: nowrap;
  }
  .crowd-score { font-weight: 800; font-size: 13px; color: var(--text); }
  .crowd-meta { color: var(--gold); font-weight: 700; font-size: 11.5px; }
  .crowd-bar-bg {
    height: 5px;
    border-radius: 999px;
    background: rgba(148, 163, 184, 0.22);
    overflow: hidden;
  }

  /* Responsive Breakpoints */
  @media (max-width: 1360px) and (min-width: 761px) {
    .booster-card { padding: 9px 8px; }
    .booster-metrics { font-size: 10.1px; gap: 3px; }
    .booster-metrics .badge { font-size: 9.8px; padding: 1px 4.5px; gap: 2px; }
  }

  @media (max-width: 1120px) {
    .workbench { grid-template-columns: minmax(250px, 37%) minmax(0, 1fr); }
    table.heatmap { min-width: 520px; }
    .cs-table { min-width: 560px; }
    .tiers-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }

  @media (max-width: 980px) {
    .workbench { grid-template-columns: 1fr; }
  }

  @media (max-width: 760px) {
    .mobile-only { display: inline-flex; }
    .toolbar { padding: 10px; gap: 7px; }
    .toolbar-top { flex-direction: column; align-items: stretch; gap: 7px; }
    .toolbar-left { width: 100%; flex-direction: column; align-items: stretch; gap: 7px; }
    .toolbar-selects { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; width: 100%; }
    .toolbar-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; width: 100%; }
    .toolbar-selects .sel, .toolbar-actions .btn { width: 100%; justify-content: center; text-align: center; white-space: nowrap; }
    .tb-sep { display: none; }
    .toolbar-right { width: 100%; justify-content: space-between; }
    .toolbar-filters.collapsed-mobile { display: none; }
    .kpi-card { padding: 7px 10px; }
    .kpi-label { font-size: 11px; }
    .kpi-val { font-size: 18px; }
    .booster-grid { grid-template-columns: 1fr; }
    .guide-body { grid-template-columns: 1fr; }
    .workbench { grid-template-columns: 1fr; }
    .mob-nav-bar { display: flex; flex-direction: column; gap: 6px; }
    .master-list { display: none; }
    .master-list.mob-open { display: flex; flex-direction: column; gap: 8px; }
    .tiers-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .crest-wrap-lg { width: 32px; height: 32px; }
    .hero-title { font-size: 15.5px; }
  }

  /* Compact full 7x7 Matrix on Mobile (zero horizontal scroll) */
  @media (max-width: 640px) {
    .desk-inline { display: none !important; }
    .mob-inline { display: inline !important; }
    .detail-box { padding: 7px 6px; gap: 5px; }
    .hero-top { gap: 4px; }
    .hero-teams { width: 100%; gap: 6px; }
    .crest-wrap-lg { width: 24px; height: 24px; }
    .hero-title { font-size: 13.8px; line-height: 1.15; }
    .hero-sub { font-size: 11px; line-height: 1.2; margin-top: 1px; }
    .hero-badges { gap: 5px; }
    .hero-badges .badge { font-size: 10.5px; padding: 1.5px 7px; }
    .prob-bar { height: 5px; }
    .prob-meta { font-size: 10px; gap: 4px; margin-top: 3px; line-height: 1.2; }
    .matrix-controls { margin-bottom: 4px !important; justify-content: flex-start; }
    .matrix-legend-items {
      flex-wrap: nowrap;
      justify-content: space-between;
      width: 100%;
      gap: 2px;
      font-size: 9px;
      letter-spacing: -0.02em;
      white-space: nowrap;
    }
    .matrix-controls .cell-sev,
    .matrix-controls .cell-pop-mini,
    .matrix-controls .mid-fact-legend { font-size: 9.5px !important; padding: 0.5px 2.5px; }
    .matrix-controls .s-prefix,
    .matrix-controls .cell-pop-mini svg,
    .matrix-controls .fact-chk-desk { display: none; }
    .legend-sq { width: 8px; height: 8px; border-width: 1.8px; margin-right: 2px; }
    .legend-plateau-svg { width: 9px; height: 9px; margin-right: 2px; }
    .cheatsheet-wrap { padding: 8px 5px; overflow-x: hidden; }
    .cs-table { min-width: 0; width: 100%; font-size: 9.5px; table-layout: auto; }
    .cs-table th, .cs-table td { padding: 5px 2px; line-height: 1.15; }
    .cs-col-1x2 { display: none; }
    .cs-table .crest-wrap { width: 16px; height: 16px; }
    .cs-table .badge { font-size: 9.5px; padding: 1px 4px; gap: 2px; }
    .cs-stack { display: flex; flex-direction: column; align-items: center; line-height: 1.15; }
    .cs-stack .cs-sep { display: none; }
    .cs-score { font-size: 11px !important; }
    .cs-act-score { font-size: 8.5px; }
    .detail-pane { gap: 7px; }
    .inspector-head { gap: 4px; flex-wrap: nowrap; }
    .inspector-title { font-size: 13.5px; gap: 5px; flex-wrap: wrap; min-width: 0; }
    .insp-score-pill { font-size: 13.5px; padding: 1px 6px; border-radius: 6px; }
    .insp-fact-badge { font-size: 10px; padding: 1px 5px; }
    .insp-2x-btn { padding: 4px 7px; font-size: 11px; flex-shrink: 0; }
    .inspector-kpis { font-size: 10.8px; gap: 4px 8px; justify-content: space-between; }
    .pts-stack-caption { display: none; }
    .pts-stack { height: 8px; }
    .tiers-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 5px; }
    .tier-card { padding: 5px 7px; gap: 2px; border-radius: 8px; }
    .tier-pct { display: none; }
    .tier-pct-inline { display: inline; font-size: 13.5px; font-weight: 900; }
    .tier-top { font-size: 11.5px; }
    .tier-dot { width: 7px; height: 7px; }
    .tier-bot { flex-direction: row; align-items: baseline; justify-content: space-between; gap: 4px; }
    .tier-desc { font-size: 9.8px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .tier-ev { font-size: 10px; margin-top: 0; padding-top: 0; flex-shrink: 0; }
    .tier-card.tier-last { grid-column: 1 / -1; flex-direction: row; align-items: center; justify-content: space-between; padding: 4px 8px; }
    .tier-card.tier-last .tier-top { gap: 8px; }
    .tier-card.tier-last .tier-bot { flex: 0 1 auto; gap: 8px; }
    .plateau-box { padding-top: 6px; gap: 4px; }
    .plateau-title { font-size: 10.8px; }
    .plateau-badge { font-size: 9.8px; padding: 0.5px 5.5px; }
    .plateau-grid { grid-template-columns: 1fr; gap: 3.5px; }
    .plateau-item {
      padding: 4px 7px;
      flex-direction: row;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
    }
    .plateau-item-top { gap: 4px; font-size: 11.5px; flex-shrink: 0; }
    .plateau-tag { font-size: 9.5px; }
    .plateau-meta { font-size: 10px; text-align: right; }
    .pop-title { font-size: 13px; }
    .pop-sub { font-size: 10.8px; }
    .crowd-bars { gap: 5px; }
    .crowd-row { padding: 5px 7px; gap: 2.5px; }
    .crowd-score { font-size: 12px; }
    .crowd-meta { font-size: 10px; letter-spacing: -0.02em; }
    .crowd-bar-bg { height: 4px; }
    table.heatmap {
      width: 100%;
      min-width: 0;
    }
    table.heatmap thead tr { height: 28px; }
    table.heatmap th {
      height: 28px;
      font-size: 11.5px;
    }
    table.heatmap thead th:first-child,
    table.heatmap tbody th {
      width: 24px;
      font-size: 11px;
    }
    table.heatmap tbody tr,
    table.heatmap tbody th,
    table.heatmap td,
    .cell-inner {
      height: 58px;
      min-height: 58px;
      max-height: 58px;
    }
    .axis-corner {
      display: flex;
      flex-direction: column;
      align-items: center;
      line-height: 1.05;
      font-size: 7.8px;
      letter-spacing: -0.02em;
    }
    .axis-corner .ac-sep { display: none; }
    .heatmap .cell-inner { padding: 4.5px 4px 3.5px 4px; }
    .heatmap .cell-top-row { height: 12px; gap: 1px; }
    .heatmap .cell-badges-top { gap: 1px; }
    .heatmap .cell-sev {
      font-size: 6.6px;
      padding: 0.5px 1.2px;
      border: none;
      border-radius: 2.5px;
      letter-spacing: -0.02em;
    }
    .heatmap .cell-sev .s-prefix { display: none; }
    .heatmap .cell-pop-mini {
      font-size: 6.5px;
      padding: 0.5px 1.2px;
      border: none;
      border-radius: 2.5px;
    }
    .heatmap .cell-pop-mini svg { display: none; }
    .heatmap .mid-fact-pill {
      padding: 0.5px 3.5px;
      border-radius: 5px;
      font-size: 12px;
    }
    .heatmap .fact-chk-desk { display: none; }
    .cell-mid-row {
      font-size: 13.5px;
      line-height: 1.05;
      letter-spacing: -0.03em;
    }
    .pop-underline {
      text-underline-offset: 2px;
      text-decoration-thickness: 1.5px;
    }
    .cell-bot-row {
      display: flex;
      flex-direction: column;
      align-items: center;
      font-size: 8.2px;
      line-height: 1.08;
      letter-spacing: -0.02em;
    }
    .pr-sep { display: none; }
    .pr-pair { display: block; }
    table.heatmap td.cell-optimal {
      box-shadow: inset 0 0 0 1.8px var(--opt-ring), inset 0 0 0 3px var(--sel-inner);
    }
    table.heatmap td.cell-selected {
      box-shadow: inset 0 0 0 2px var(--sel-outer), inset 0 0 0 3.4px var(--sel-inner);
    }
    table.heatmap td.cell-optimal.cell-selected {
      box-shadow: inset 0 0 0 2px var(--sel-outer), inset 0 0 0 3.4px #facc15;
    }
  }
  @media (max-width: 420px) {
    .toolbar-selects { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .toolbar-selects > :last-child { grid-column: 1 / -1; }
    .booster-card { padding: 9px 10px; }
    .booster-metrics { font-size: 10.6px; gap: 3px; }
    .booster-metrics .badge { font-size: 10.3px; padding: 1.5px 5px; gap: 2px; }
  }
  @media (max-width: 375px) {
    .matrix-legend-items { font-size: 7.8px; gap: 1.5px; }
    .cs-table { font-size: 9.2px; }
    .cs-table .badge { font-size: 9px; padding: 1px 3px; }
  }

  /* Extra / Bonus Predictions */
  .extra-q-card { display: flex; flex-direction: column; gap: 10px; }
  .extra-q-item {
    border: 1px solid var(--border);
    background: var(--card-2);
    border-radius: 10px;
    padding: 9px 11px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .extra-q-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px;
  }
  .extra-q-title {
    font-size: 13px;
    font-weight: 800;
    color: var(--text);
  }
  .extra-q-pts {
    font-size: 11px;
    font-weight: 700;
    color: var(--muted);
    margin-left: 5px;
  }
  .extra-q-badges {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    flex-wrap: wrap;
  }
  .extra-q-rec {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11.2px;
    font-weight: 800;
    color: var(--green);
    background: rgba(16, 185, 129, 0.14);
    border: 1px solid rgba(16, 185, 129, 0.35);
  }
  .extra-opts-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
    gap: 7px;
  }
  .extra-opt {
    border: 1px solid var(--border);
    background: var(--card);
    border-radius: 8px;
    padding: 7px 9px;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .extra-opt.best {
    border-color: var(--green);
    box-shadow: inset 0 0 0 1px rgba(16, 185, 129, 0.45);
  }
  .extra-opt.incompat { opacity: 0.72; }
  .extra-opt-top {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 5px;
  }
  .extra-opt-lbl {
    font-size: 13px;
    font-weight: 800;
    color: var(--text);
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }
  .extra-opt-pts {
    font-size: 11px;
    font-weight: 700;
    color: var(--muted);
  }
  .extra-opt-bot {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 5px;
    font-size: 11.5px;
    font-variant-numeric: tabular-nums;
  }
  .extra-bar-bg {
    height: 4px;
    border-radius: 999px;
    background: rgba(148, 163, 184, 0.22);
    overflow: hidden;
  }
  .extra-bar-fill {
    height: 100%;
    border-radius: 999px;
    background: var(--primary);
  }
  .extra-opt.best .extra-bar-fill { background: var(--green); }
  .extra-tag-compat {
    font-size: 9.8px;
    font-weight: 800;
    padding: 1px 4.5px;
    border-radius: 4px;
    color: var(--primary);
    background: rgba(2, 132, 199, 0.13);
  }
  .extra-tag-incompat {
    font-size: 9.8px;
    font-weight: 700;
    padding: 1px 4.5px;
    border-radius: 4px;
    color: var(--muted);
    background: rgba(148, 163, 184, 0.15);
  }
  .extra-note {
    font-size: 11.4px;
    line-height: 1.38;
    color: var(--muted);
    padding: 5px 8px;
    border-radius: 7px;
    background: rgba(148, 163, 184, 0.08);
    border-left: 2.5px solid var(--primary);
  }
  .mi-extra-chip {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    font-size: 10.6px;
    color: var(--muted);
  }
  .mi-extra-chip b { color: var(--green); }
  @media (max-width: 640px) {
    .extra-q-item { padding: 7px 8px; gap: 6px; }
    .extra-q-title { font-size: 12px; }
    .extra-opts-grid { grid-template-columns: repeat(auto-fit, minmax(118px, 1fr)); gap: 5px; }
    .extra-opt { padding: 5.5px 7px; }
    .extra-opt-lbl { font-size: 12px; }
    .extra-note { font-size: 10.6px; padding: 4px 6px; }
  }
</style>
</head>
<body>
  <div id="app" class="app-shell"></div>

  <script>
    const BUNDLE = __BUNDLE_JSON__;
    const TOURNAMENTS = BUNDLE.tournaments || [];
    const META = BUNDLE.meta || {};
    const DATASETS = BUNDLE.datasets || {};

    const PALETTE_DARK = [
      [15, 23, 42],
      [30, 58, 138],
      [3, 105, 161],
      [13, 148, 136],
      [5, 150, 105],
      [217, 119, 6]
    ];

    const PALETTE_LIGHT = [
      [226, 232, 240],
      [147, 197, 253],
      [82, 203, 250],
      [52, 211, 153],
      [250, 204, 21],
      [247, 144, 29]
    ];

    const TIER_META = [
      { pts: 15, color: "#f59e0b", label: "Exact + Underdog", desc: "Exact score outside Popular" },
      { pts: 10, color: "#eab308", label: "Exact (Popular)", desc: "Exact score in Popular (no +5)" },
      { pts: 6,  color: "#10b981", label: "Result + GD", desc: "Correct 1X2 result and goal difference" },
      { pts: 5,  color: "#06b6d4", label: "Result + 1 Team Goals", desc: "Correct result and one team's goals" },
      { pts: 3,  color: "#3b82f6", label: "Result Only", desc: "Correct match winner or draw" },
      { pts: 2,  color: "#8b5cf6", label: "1 Team Goals Only", desc: "Wrong result, exact goals for one team" },
      { pts: 0,  color: "#f43f5e", label: "Zero Points", desc: "Neither result nor exact team goals matched" }
    ];

    const defaultTour = TOURNAMENTS[0] || "UCL";
    const defaultMd = (META[defaultTour] && META[defaultTour].current_matchday) || 1;

    const state = {
      tour: defaultTour,
      md: defaultMd,
      strategy: "smart",         // smart (default) | ev
      colorBy: "smart",          // smart (default) | ev | prob
      cellMode: "sev_ev_pr",     // sev_ev_pr | sev_pr | ev_pr | sev_only | prob_only
      maxRisk: 45,
      sortBy: "time",            // time | sev | booster
      activeMatchIdx: 0,
      selectedCell: null,
      boosterPreview2x: false,
      filtersOpen: false,
      showCheatSheet: false,
      mobListOpen: false,
      copied: false,
      isLight: true,
      themeSig: ""
    };

    const STORE_KEY = "predictor_ui_state_v1";
    function getStore() {
      try {
        if (window.parent && window.parent !== window && window.parent.sessionStorage) {
          return window.parent.sessionStorage;
        }
      } catch (_) {}
      try {
        return window.sessionStorage;
      } catch (_) {}
      return null;
    }

    function saveUiState() {
      const store = getStore();
      if (!store) return;
      try {
        store.setItem(STORE_KEY, JSON.stringify({
          tour: state.tour,
          md: state.md,
          strategy: state.strategy,
          colorBy: state.colorBy,
          cellMode: state.cellMode,
          maxRisk: state.maxRisk,
          sortBy: state.sortBy,
          activeMatchIdx: state.activeMatchIdx,
          selectedCell: state.selectedCell,
          boosterPreview2x: state.boosterPreview2x,
          showCheatSheet: state.showCheatSheet,
          filtersOpen: state.filtersOpen,
        }));
      } catch (_) {}
    }

    function restoreUiState() {
      const store = getStore();
      if (!store) return;
      try {
        const raw = store.getItem(STORE_KEY);
        if (!raw) return;
        const s = JSON.parse(raw);
        if (!s || typeof s !== "object") return;
        if (typeof s.tour === "string" && TOURNAMENTS.includes(s.tour)) {
          state.tour = s.tour;
        }
        const mds = (META[state.tour] && META[state.tour].matchdays) || [];
        if (mds.includes(Number(s.md))) {
          state.md = Number(s.md);
        } else if (META[state.tour]) {
          state.md = META[state.tour].current_matchday || mds[0] || state.md;
        }
        if (s.strategy === "smart" || s.strategy === "ev") state.strategy = s.strategy;
        if (["smart", "ev", "prob"].includes(s.colorBy)) state.colorBy = s.colorBy;
        if (["sev_ev_pr", "sev_pr", "ev_pr", "sev_only", "prob_only"].includes(s.cellMode)) state.cellMode = s.cellMode;
        if (Number.isFinite(Number(s.maxRisk))) {
          state.maxRisk = Math.max(15, Math.min(100, Number(s.maxRisk)));
        }
        if (["time", "sev", "booster"].includes(s.sortBy)) state.sortBy = s.sortBy;
        if (Number.isInteger(s.activeMatchIdx) && s.activeMatchIdx >= 0) {
          state.activeMatchIdx = s.activeMatchIdx;
        }
        if (s.selectedCell === null || typeof s.selectedCell === "string") {
          state.selectedCell = s.selectedCell;
        }
        if (typeof s.boosterPreview2x === "boolean") state.boosterPreview2x = s.boosterPreview2x;
        if (typeof s.showCheatSheet === "boolean") state.showCheatSheet = s.showCheatSheet;
        if (typeof s.filtersOpen === "boolean") state.filtersOpen = s.filtersOpen;
      } catch (_) {}
    }

    // ======================== THEME & AUTO-HEIGHT SYNC ========================
    function parseRgba(str) {
      const m = String(str || "").match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([0-9.]+))?\)/);
      if (!m) return null;
      const a = m[4] !== undefined ? Number(m[4]) : 1;
      return [Number(m[1]), Number(m[2]), Number(m[3]), a];
    }

    function detectParentTheme() {
      let bgRgb = null;
      let textRgb = null;
      let secRgb = null;
      try {
        const doc = window.parent.document;
        const candidates = [
          doc.querySelector('[data-testid="stApp"]'),
          doc.body,
          doc.querySelector('[data-testid="stHeader"]'),
          doc.querySelector('[data-testid="stAppViewContainer"]')
        ];
        for (const el of candidates) {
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
          const parsedSb = parseRgba(window.parent.getComputedStyle(sb).backgroundColor);
          if (parsedSb && parsedSb[3] >= 0.1) secRgb = parsedSb;
        }
      } catch (_) {}

      let isLight;
      if (bgRgb) {
        const lum = (0.299 * bgRgb[0] + 0.587 * bgRgb[1] + 0.114 * bgRgb[2]) / 255;
        isLight = lum > 0.55;
      } else {
        isLight = !(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
      }

      const bgStr = bgRgb ? `rgb(${bgRgb[0]}, ${bgRgb[1]}, ${bgRgb[2]})` : (isLight ? "#ffffff" : "#0e1117");
      const textStr = textRgb ? `rgb(${textRgb[0]}, ${textRgb[1]}, ${textRgb[2]})` : (isLight ? "#31333f" : "#fafafa");
      const secStr = secRgb ? `rgb(${secRgb[0]}, ${secRgb[1]}, ${secRgb[2]})` : (isLight ? "#f0f2f6" : "#262730");
      return { isLight, bgStr, textStr, secStr, sig: `${isLight}|${bgStr}|${secStr}` };
    }

    function applyTheme(shouldRerender = false) {
      const info = detectParentTheme();
      const changed = info.sig !== state.themeSig;
      state.themeSig = info.sig;
      state.isLight = info.isLight;

      const r = document.documentElement.style;
      r.setProperty("--bg", info.bgStr);
      r.setProperty("--text", info.textStr);
      r.setProperty("--card-2", info.secStr);

      if (info.isLight) {
        r.setProperty("--card", "#ffffff");
        r.setProperty("--border", "rgba(49, 51, 63, 0.16)");
        r.setProperty("--muted", "#555867");
        r.setProperty("--primary", "#0369a1");
        r.setProperty("--primary-fg", "#ffffff");
        r.setProperty("--gold", "#b45309");
        r.setProperty("--green", "#047857");
        r.setProperty("--red", "#be123c");
        r.setProperty("--purple", "#7e22ce");
        r.setProperty("--shadow", "0 2px 10px rgba(15, 23, 42, 0.06)");
        r.setProperty("--cell-text", "#0f172a");
        r.setProperty("--cell-shadow", "none");
        r.setProperty("--cell-border", "rgba(15, 23, 42, 0.18)");
        r.setProperty("--cell-sev-bg", "rgba(255, 255, 255, 0.86)");
        r.setProperty("--cell-sev-fg", "#0369a1");
        r.setProperty("--cell-pop-bg", "rgba(255, 255, 255, 0.86)");
        r.setProperty("--cell-pop-fg", "#92400e");
        r.setProperty("--cell-pill-border", "rgba(15, 23, 42, 0.16)");
        r.setProperty("--sel-outer", "#0f172a");
        r.setProperty("--sel-inner", "#ffffff");
        r.setProperty("--opt-ring", "#d97706");
      } else {
        r.setProperty("--card", "#161b26");
        r.setProperty("--border", "rgba(250, 250, 250, 0.16)");
        r.setProperty("--muted", "#94a3b8");
        r.setProperty("--primary", "#38bdf8");
        r.setProperty("--primary-fg", "#082f49");
        r.setProperty("--gold", "#fbbf24");
        r.setProperty("--green", "#10b981");
        r.setProperty("--red", "#fb7185");
        r.setProperty("--purple", "#c084fc");
        r.setProperty("--shadow", "0 4px 14px rgba(0, 0, 0, 0.25)");
        r.setProperty("--cell-text", "#f8fafc");
        r.setProperty("--cell-shadow", "0 1px 2px rgba(0, 0, 0, 0.45)");
        r.setProperty("--cell-border", "rgba(255, 255, 255, 0.14)");
        r.setProperty("--cell-sev-bg", "rgba(15, 23, 42, 0.78)");
        r.setProperty("--cell-sev-fg", "#38bdf8");
        r.setProperty("--cell-pop-bg", "rgba(15, 23, 42, 0.78)");
        r.setProperty("--cell-pop-fg", "#fde68a");
        r.setProperty("--cell-pill-border", "rgba(255, 255, 255, 0.14)");
        r.setProperty("--sel-outer", "#ffffff");
        r.setProperty("--sel-inner", "#0f172a");
        r.setProperty("--opt-ring", "#facc15");
      }

      if (shouldRerender && changed) {
        render();
      }
    }

    function updateFrameHeight() {
      const app = document.getElementById("app");
      if (!app) return;
      const h = Math.ceil(app.scrollHeight) + 12;
      try {
        if (window.frameElement) {
          window.frameElement.style.height = h + "px";
        }
      } catch (_) {}
      try {
        window.parent.postMessage({ isStreamlitMessage: true, type: "streamlit:setFrameHeight", height: h }, "*");
      } catch (_) {}
    }

    // ======================== MATH & DATA HELPERS ========================
    function getActiveDataset() {
      const tourMap = DATASETS[state.tour] || {};
      return tourMap[String(state.md)] || Object.values(tourMap)[0] || { tournament: state.tour, matchday: state.md, last_updated: "Unknown", matches: [] };
    }

    function calcCrraUtility(distObj, gamma = 0.92, mult = 1) {
      if (!distObj) return null;
      let sumProb = 0;
      let u = 0;
      for (const [k, v] of Object.entries(distObj)) {
        const pts = Number(k);
        const p = (Number(v) || 0) / 100;
        if (Number.isFinite(pts) && p > 0) {
          sumProb += p;
          u += p * Math.pow(1 + mult * pts, gamma);
        }
      }
      return sumProb > 0 ? u : null;
    }

    function convolveDistWithExtras(distObj, extras) {
      if (!distObj || !Array.isArray(extras) || !extras.length) return distObj;
      let cur = { ...distObj };
      extras.forEach(ex => {
        if (!ex || !ex.supported || !ex.best_option || !Array.isArray(ex.options)) return;
        const bestOpt = ex.options.find(o => o.label === ex.best_option);
        if (!bestOpt || bestOpt.prob == null || !bestOpt.points) return;
        const pWin = Math.max(0, Math.min(1, Number(bestOpt.prob) / 100));
        const pLose = 1 - pWin;
        const ptsWin = Number(bestOpt.points);
        const nxt = {};
        for (const [k, v] of Object.entries(cur)) {
          const basePts = Number(k);
          const basePct = Number(v) || 0;
          if (basePct <= 0) continue;
          if (pLose > 0) nxt[String(basePts)] = (nxt[String(basePts)] || 0) + basePct * pLose;
          if (pWin > 0) nxt[String(basePts + ptsWin)] = (nxt[String(basePts + ptsWin)] || 0) + basePct * pWin;
        }
        cur = nxt;
      });
      return cur;
    }

    function calcSmartEV(ev, prob, risk, distObj = null, beatCrowd = null) {
      const crra = calcCrraUtility(distObj, 0.92, 1);
      const base = crra !== null
        ? crra
        : (ev * Math.pow(Math.max(0, (100 - risk) / 100), 0.50));
      const crowdTilt = beatCrowd != null ? (1 + 0.20 * ((beatCrowd - 50) / 100)) : 1;
      return base * crowdTilt;
    }

    function calcCapScore(ev, prob, risk, distObj = null, beatCrowd = null) {
      const gamma = 0.75;
      const u1 = calcCrraUtility(distObj, gamma, 1);
      const u2 = calcCrraUtility(distObj, gamma, 2);
      const ceGain = (u1 !== null && u2 !== null)
        ? (Math.pow(u2, 1 / gamma) - Math.pow(u1, 1 / gamma))
        : (ev * Math.max(0, (100 - risk) / 100));
      const crowdTilt = beatCrowd != null ? (1 + 0.20 * ((beatCrowd - 50) / 100)) : 1;
      return ceGain * crowdTilt;
    }

    function getActualScore(m) {
      const raw = m && m.actual_score ? String(m.actual_score).trim() : "";
      if (!raw) return null;
      if (m.start_at && String(m.start_at).includes("T")) {
        const ts = Date.parse(m.start_at);
        if (!isNaN(ts) && ts > Date.now()) return null;
      }
      const mm = raw.match(/^(\d{1,2})-(\d{1,2})$/);
      if (!mm) return null;
      const g1 = mm[1], g2 = mm[2];
      if ((g1.length > 1 && g1.startsWith("0")) || (g2.length > 1 && g2.startsWith("0"))) return null;
      const h = Number(g1), a = Number(g2);
      if (h > 14 || a > 14 || (h >= 10 && a >= 10)) return null;
      return `${h}-${a}`;
    }

    function scoreActualPoints(predScore, actualScore, popsSet) {
      if (!predScore || !actualScore) return null;
      const [hp, ap] = predScore.split("-").map(Number);
      const [ht, at] = actualScore.split("-").map(Number);
      let pts = 0;
      if (Math.sign(hp - ap) === Math.sign(ht - at)) pts += 3;
      if (hp === ht) pts += 2;
      if (ap === at) pts += 2;
      if ((hp - ap) === (ht - at)) pts += 3;
      if (hp === ht && ap === at && !popsSet.has(predScore)) pts += 5;
      return pts;
    }

    function scoreExtraActualPoints(m) {
      const extras = (m && Array.isArray(m.extra_predictions)) ? m.extra_predictions : [];
      if (!extras.length) return { pts: 0, resolvedCount: 0 };
      const norm = (s) => String(s == null ? "" : s).trim().toLowerCase().replace(/\s*-\s*/g, "-");
      let pts = 0;
      let resolvedCount = 0;
      for (const ex of extras) {
        if (!ex || !ex.supported || !ex.best_option || ex.winner_fact == null) continue;
        const bestOpt = (Array.isArray(ex.options) ? ex.options : []).find(o => o.label === ex.best_option);
        if (!bestOpt) continue;
        const wTitle = typeof ex.winner_fact === "object" ? ex.winner_fact.title : ex.winner_fact;
        const wVal = typeof ex.winner_fact === "object" ? ex.winner_fact.value : ex.winner_fact;
        resolvedCount += 1;
        const hit = (bestOpt.val != null && String(bestOpt.val) === String(wVal)) || norm(bestOpt.label) === norm(wTitle);
        if (hit) pts += Number(bestOpt.points || 0);
      }
      return { pts, resolvedCount };
    }

    const USER_TZ_SHORT = (() => {
      try {
        const parts = new Intl.DateTimeFormat("en-GB", { timeZoneName: "short" }).formatToParts(new Date());
        const lbl = (parts.find(p => p.type === "timeZoneName") || {}).value || "Local";
        return lbl.startsWith("GMT+") || lbl.startsWith("GMT-") ? "UTC" + lbl.slice(3) : lbl;
      } catch (_) {
        return "Local";
      }
    })();

    function formatLocalTime(match) {
      const raw = match.start_at || match.match_date || "";
      if (!raw) return "—";
      try {
        const iso = raw.includes("T") ? raw : raw.replace(" ", "T") + "Z";
        const d = new Date(iso);
        if (isNaN(d.getTime())) return raw.slice(0, 16);
        const parts = new Intl.DateTimeFormat("en-GB", {
          day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"
        }).formatToParts(d);
        const g = (t) => (parts.find(p => p.type === t) || {}).value || "";
        return `${g("day")}.${g("month")} ${g("hour")}:${g("minute")}`;
      } catch (_) {
        return raw.slice(0, 16);
      }
    }

    function analyzeMatch(m) {
      const evM = m.ev_matrix || {};
      const rkM = m.risk_matrix || {};
      const prM = m.prob_matrix || {};
      const pdM = m.pts_dist || {};
      const bcM = m.beat_crowd_matrix || {};
      const pops = new Set(m.popular_scores || []);
      const popDetails = m.popular_details || {};
      const keys = Object.keys(evM);
      const hasCrowdEdge = Object.keys(bcM).length > 0;
      const smartM = {};
      keys.forEach(k => {
        smartM[k] = calcSmartEV(
          evM[k] || 0,
          prM[k] || 0,
          rkM[k] ?? 50,
          pdM[k] || null,
          hasCrowdEdge ? (bcM[k] ?? 50) : null
        );
      });

      const isSmart = state.strategy === "smart";
      const visible = keys.filter(k => (rkM[k] ?? 100) <= state.maxRisk);
      const pool = visible.length ? visible : keys;

      const optSmart = keys.reduce((a, b) => smartM[b] > smartM[a] ? b : a);
      const optEV = keys.reduce((a, b) => (evM[b] || 0) > (evM[a] || 0) ? b : a);

      const maxPoolEV = Math.max(...pool.map(k => evM[k] || 0));
      const plateauTol = maxPoolEV * 0.04;
      const rawPlateau = isSmart
        ? pool.filter(k => (evM[k] || 0) >= maxPoolEV - plateauTol)
        : [pool.reduce((a, b) => (evM[b] || 0) > (evM[a] || 0) ? b : a)];
      const plateauList = (rawPlateau.length ? rawPlateau : pool)
        .slice()
        .sort((a, b) => isSmart ? ((smartM[b] || 0) - (smartM[a] || 0)) : ((evM[b] || 0) - (evM[a] || 0)));

      // Stage 3: when top Smart EV candidates are within ΔS <= 0.06, tie-break by Beat Crowd (>= Popular)
      let stage3Used = false;
      if (isSmart && hasCrowdEdge && plateauList.length >= 2) {
        const topSmart = smartM[plateauList[0]] || 0;
        const tied = plateauList.filter(k => topSmart - (smartM[k] || 0) <= 0.06);
        if (tied.length >= 2) {
          tied.sort((a, b) => ((bcM[b] ?? 50) - (bcM[a] ?? 50)) || ((smartM[b] || 0) - (smartM[a] || 0)));
          if (tied[0] !== plateauList[0]) {
            const winner = tied[0];
            const idxW = plateauList.indexOf(winner);
            plateauList.splice(idxW, 1);
            plateauList.unshift(winner);
            stage3Used = true;
          }
        }
      }

      const plateauSet = new Set(plateauList);
      const bestVisible = plateauList[0];

      const altKeys = plateauList.slice(0, 3);
      if (isSmart && plateauList.length < 2 && pool.length > 1) {
        const outsidePool = pool.filter(k => !plateauSet.has(k));
        if (outsidePool.length) {
          const higherSev = outsidePool.filter(k => (smartM[k] || 0) > (smartM[bestVisible] || 0));
          const runnerPool = higherSev.length ? higherSev : outsidePool;
          const runnerUp = runnerPool.reduce((a, b) =>
            higherSev.length
              ? ((smartM[b] || 0) > (smartM[a] || 0) ? b : a)
              : ((evM[b] || 0) > (evM[a] || 0) ? b : a)
          );
          altKeys.push(runnerUp);
        }
      }
      const plateauAlts = altKeys.map(k => ({
        key: k,
        inPlateau: plateauSet.has(k),
        ev: evM[k] || 0,
        sev: smartM[k] || 0,
        risk: rkM[k] ?? 50,
        bc: hasCrowdEdge ? (bcM[k] ?? null) : null,
        dEv: (evM[k] || 0) - maxPoolEV,
        dSev: (smartM[k] || 0) - (smartM[bestVisible] || 0),
        isPop: pops.has(k),
      }));
      const plateauGap = plateauList.length >= 2
        ? Math.abs(isSmart ? ((smartM[plateauList[0]] || 0) - (smartM[plateauList[1]] || 0)) : ((evM[plateauList[0]] || 0) - (evM[plateauList[1]] || 0)))
        : null;
      const evSorted = pool.slice().sort((a, b) => (evM[b] || 0) - (evM[a] || 0));
      const evAlt = evSorted.length >= 2 ? evSorted[1] : null;
      const evGap = evAlt ? ((evM[evSorted[0]] || 0) - (evM[evAlt] || 0)) : null;

      const safePool = keys.filter(k => k !== bestVisible);
      const safe = (safePool.length ? safePool : keys).reduce((a, b) => (rkM[b] ?? 100) < (rkM[a] ?? 100) ? b : a);

      const diffPool = keys.filter(k => !pops.has(k) && k !== bestVisible && k !== safe);
      const diff = (diffPool.length ? diffPool : keys).reduce((a, b) => (isSmart ? smartM[b] > smartM[a] : (evM[b] || 0) > (evM[a] || 0)) ? b : a);

      const extraEv = (m.extra_predictions || []).reduce(
        (acc, ex) => acc + (ex && ex.supported && ex.best_ev ? Number(ex.best_ev) : 0),
        0
      );
      const combinedDist = convolveDistWithExtras(pdM[bestVisible] || null, m.extra_predictions);
      const capScore = calcCapScore(
        (evM[bestVisible] || 0) + extraEv,
        prM[bestVisible] || 0,
        rkM[bestVisible] ?? 50,
        combinedDist,
        hasCrowdEdge ? (bcM[bestVisible] ?? 50) : null
      );

      return { smartM, bcM, pops, popDetails, optSmart, optEV, bestVisible, safe, diff, capScore, extraEv, plateauSet, plateauAlts, plateauCount: plateauList.length, plateauGap, plateauTol, stage3Used, evAlt, evGap };
    }

    function esc(s) {
      return String(s == null ? "" : s)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
    }

    function crestHTML(url, shortCode, large = false) {
      const cls = large ? "crest-wrap-lg" : "crest-wrap";
      const sc = esc(String(shortCode || "").slice(0, 3));
      const fb = `<svg viewBox="0 0 32 34" style="width:100%;height:100%"><path d="M16 2 L29 6 V17 C29 24 23 30 16 32 C9 30 3 24 3 17 V6 Z" fill="#1e293b" stroke="#38bdf8" stroke-width="2"/><text x="16" y="21" text-anchor="middle" font-size="11" font-weight="800" fill="#f8fafc">${sc}</text></svg>`;
      if (!url) return `<span class="${cls}">${fb}</span>`;
      return `<span class="${cls}"><img class="crest-img" src="${esc(url)}" alt="${sc}" onerror="this.style.display='none';this.nextElementSibling.style.display='block';" /><span style="display:none;width:100%;height:100%;">${fb}</span></span>`;
    }

    function heatColor(val, minV, maxV) {
      const pal = state.isLight ? PALETTE_LIGHT : PALETTE_DARK;
      const alpha = state.isLight ? 0.92 : 0.78;
      const t = maxV === minV ? 0.5 : Math.max(0, Math.min(1, (val - minV) / (maxV - minV)));
      const pos = t * (pal.length - 1);
      const i = Math.min(pal.length - 2, Math.floor(pos));
      const f = pos - i;
      const r = Math.round(pal[i][0] + (pal[i + 1][0] - pal[i][0]) * f);
      const g = Math.round(pal[i][1] + (pal[i + 1][1] - pal[i][1]) * f);
      const b = Math.round(pal[i][2] + (pal[i + 1][2] - pal[i][2]) * f);
      return `rgba(${r}, ${g}, ${b}, ${alpha})`;
    }

    function isPopularFlipRisk(m, a, scoreKey) {
      if (getActualScore(m) !== null || a.pops.has(scoreKey)) return false;
      const prob = Number((m.prob_matrix || {})[scoreKey] || 0);
      const popVals = Object.values(a.popDetails || {}).map(Number).filter(v => Number.isFinite(v) && v > 0);
      const minPop = popVals.length ? Math.min(...popVals) : 99;
      return prob >= 10.0 && minPop <= 13;
    }

    function crowdBadgeHTML(m, a, scoreKey, compact = false) {
      if (a.pops.has(scoreKey)) {
        const pct = a.popDetails[scoreKey];
        return `<span class="badge badge-pop">👥 Popular${pct != null ? " " + pct + "%" : ""}</span>`;
      }
      if (isPopularFlipRisk(m, a, scoreKey)) {
        const prob = Number((m.prob_matrix || {})[scoreKey] || 0);
        const popVals = Object.values(a.popDetails || {}).map(Number).filter(v => Number.isFinite(v) && v > 0);
        const minPop = popVals.length ? Math.min(...popVals) : 99;
        return `<span class="badge badge-underdog badge-flip" title="Underdog (+5 bonus), but high probability (${prob.toFixed(1)}%) near the 10% UEFA Popular cutoff (lowest Popular: ${minPop}%) — may flip into Popular before kickoff">Underdog${compact ? " ⚠" : " ⚠ Flip?"}</span>`;
      }
      return `<span class="badge badge-underdog">Underdog</span>`;
    }

    function closeCallBadgeHTML(a, bestKey) {
      const isSmart = state.strategy === "smart";
      const gap = isSmart ? a.plateauGap : a.evGap;
      if (gap === null || gap === undefined) return "";
      const midThresh = isSmart ? 0.14 : 0.12;
      if (gap > midThresh) return "";
      const isClose = gap <= 0.06;
      const altKey = isSmart
        ? (a.plateauAlts && a.plateauAlts[1] ? a.plateauAlts[1].key : "")
        : (a.evAlt || "");
      const deltaLbl = isSmart ? "ΔS" : "ΔEV";
      const title = `${isClose ? "Close Call" : "Moderate Edge"}: ${bestKey}${altKey ? " vs " + altKey : ""} (${deltaLbl} ${gap.toFixed(2)})`;
      return `<span class="mi-close-pill ${isClose ? "is-close" : "is-mid"}" title="${title}">≈</span>`;
    }

    const POP_ICON_SVG = `<svg width="9" height="9" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M5.5 7.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Zm5 1a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM1 13.5c0-2 2-3.5 4.5-3.5s4.5 1.5 4.5 3.5V14H1v-.5Zm10.2.5H15v-.5c0-1.5-1.4-2.7-3.3-2.9.6.7 1 1.6 1 2.9v.5Z"/></svg>`;

    function getSortedItems(items) {
      const arr = [...items];
      if (state.sortBy === "sev") {
        arr.sort((x, y) => (y.a.smartM[y.a.bestVisible] || 0) - (x.a.smartM[x.a.bestVisible] || 0));
      } else if (state.sortBy === "booster") {
        arr.sort((x, y) => y.a.capScore - x.a.capScore);
      } else {
        arr.sort((x, y) => String(x.m.start_at || "").localeCompare(String(y.m.start_at || "")) || x.idx - y.idx);
      }
      return arr;
    }

    function stepActiveMatch(delta) {
      const ds = getActiveDataset();
      const items = (ds.matches || []).map((m, idx) => ({ idx, m, a: analyzeMatch(m) }));
      if (!items.length) return;
      const sorted = getSortedItems(items);
      const pos = sorted.findIndex(it => it.idx === state.activeMatchIdx);
      const cur = pos >= 0 ? pos : 0;
      const next = (cur + delta + sorted.length) % sorted.length;
      state.activeMatchIdx = sorted[next].idx;
      state.selectedCell = null;
      state.mobListOpen = false;
      render();
    }

    // ======================== 7x7 UNIFORM-HEIGHT MATRIX ========================
    function renderMatrix(m, a, selectedKey) {
      const maxG = 6; // Always 7x7 (0-6 goals)
      const evM = m.ev_matrix || {};
      const rkM = m.risk_matrix || {};
      const prM = m.prob_matrix || {};
      const smM = a.smartM;

      const evVals = Object.values(evM);
      const smVals = Object.values(smM);
      const prVals = Object.values(prM);
      const [minV, maxV] =
        state.colorBy === "ev" ? [Math.min(...evVals), Math.max(...evVals)] :
        state.colorBy === "prob" ? [Math.min(...prVals), Math.max(...prVals)] :
        [Math.min(...smVals), Math.max(...smVals)];

      const actScore = getActualScore(m);
      let rowsHtml = "";
      for (let ag = 0; ag <= maxG; ag++) {
        rowsHtml += `<tr><th>${ag}</th>`;
        for (let hg = 0; hg <= maxG; hg++) {
          const key = `${hg}-${ag}`;
          const ev = evM[key] || 0;
          const sev = smM[key] || 0;
          const prob = prM[key] || 0;
          const risk = rkM[key];
          const isPop = a.pops.has(key);
          const popPct = a.popDetails[key];
          const isFact = (actScore === key);
          const colorVal = state.colorBy === "ev" ? ev : state.colorBy === "prob" ? prob : sev;
          const bg = heatColor(colorVal, minV, maxV);

          const classes = [];
          if (risk != null && risk > state.maxRisk) classes.push("cell-dim");
          if (key === a.bestVisible) classes.push("cell-optimal");
          else if (state.strategy === "smart" && a.plateauSet && a.plateauSet.has(key)) classes.push("cell-plateau");
          if (key === selectedKey) classes.push("cell-selected");

          // Top row: left Smart EV pill (in sev_ev_pr mode), right side Popular badge
          const leftTop = state.cellMode === "sev_ev_pr"
            ? `<span class="cell-sev" title="Smart EV"><span class="s-prefix">S </span>${sev.toFixed(2)}</span>`
            : `<span></span>`;
          let rightBadges = "";
          if (isPop) {
            rightBadges += `<span class="cell-pop-mini" title="UEFA Popular pick">${POP_ICON_SVG}<span>${popPct != null ? popPct + "%" : "Pop"}</span></span>`;
          }

          let midVal = "";
          let botVal = "";
          const riskStr = risk != null ? Number(risk).toFixed(1) + "%" : "—";
          const prHtml = `<span class="pr-pair"><span class="pr-lbl">P</span> <span class="pr-val">${prob.toFixed(1)}%</span></span><span class="pr-sep">·</span><span class="pr-pair"><span class="pr-lbl">R</span> <span class="pr-val">${riskStr}</span></span>`;
          if (state.cellMode === "sev_ev_pr") {
            midVal = `${ev.toFixed(2)}`;
            botVal = prHtml;
          } else if (state.cellMode === "sev_pr") {
            midVal = `${sev.toFixed(2)}`;
            botVal = prHtml;
          } else if (state.cellMode === "ev_pr") {
            midVal = `${ev.toFixed(2)}`;
            botVal = prHtml;
          } else if (state.cellMode === "sev_only") {
            midVal = `${sev.toFixed(2)}`;
            botVal = `<span class="pr-lbl">EV</span> <span class="pr-val">${ev.toFixed(2)}</span>`;
          } else {
            midVal = `P ${prob.toFixed(1)}%`;
            botVal = `<span class="pr-lbl">Smart</span> <span class="pr-val">${sev.toFixed(2)}</span>`;
          }

          const midInner = isFact
            ? `<span class="mid-fact-pill" title="Result (${actScore})"><span class="fact-chk-desk">✓</span><span>${midVal}</span></span>`
            : midVal;

          const bcVal = a.bcM && a.bcM[key] != null ? `, ≥Pop ${Number(a.bcM[key]).toFixed(1)}%` : "";
          rowsHtml += `
            <td class="${classes.join(" ")}" style="background:${bg};" data-cell="${key}" title="${m.home_short} ${key} ${m.away_short}: Smart EV ${sev.toFixed(2)}, EV ${ev.toFixed(2)}, P ${prob.toFixed(1)}%, R ${risk}%${bcVal}">
              <div class="cell-inner">
                <div class="cell-top-row">${leftTop}<span class="cell-badges-top">${rightBadges}</span></div>
                <div class="cell-mid-row ${isPop ? "pop-underline" : ""}">${midInner}</div>
                <div class="cell-bot-row">${botVal}</div>
              </div>
            </td>`;
        }
        rowsHtml += `</tr>`;
      }

      return `
        <div>
          <div class="matrix-controls" style="margin-bottom:6px;">
            <div class="matrix-legend-items">
              <span><span class="cell-sev" style="pointer-events:none;font-size:10.5px;"><span class="s-prefix">S </span>2.55</span> <span class="desk-inline">Smart EV</span><span class="mob-inline">S-EV</span></span>
              <span><span class="cell-pop-mini" style="pointer-events:none;font-size:10.5px;">${POP_ICON_SVG}<span>19%</span></span> Popular<span class="desk-inline"> (<u>underlined</u>)</span></span>
              <span><span class="mid-fact-legend"><span class="fact-chk-desk">✓</span><span>3.17</span></span> Result</span>
              <span><span class="legend-sq" style="border-color:var(--opt-ring);"></span><span class="desk-inline">Optimal Pick</span><span class="mob-inline">Opt.</span></span>
              ${state.strategy === "smart" ? '<span><svg class="legend-plateau-svg" width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><rect x="1" y="1" width="8" height="8" rx="1" fill="none" stroke="var(--opt-ring)" stroke-width="1.7" stroke-dasharray="2.4 1.6"/></svg><span class="desk-inline">Plateau ΔEV≤4%</span><span class="mob-inline">Plateau</span></span>' : ""}
              <span><span class="legend-sq" style="border-color:var(--sel-outer);"></span><span class="desk-inline">Selected Pick</span><span class="mob-inline">Selected</span></span>
            </div>
          </div>
          <div class="matrix-scroll">
            <table class="heatmap">
              <thead>
                <tr>
                  <th><span class="axis-corner"><span class="ac-a">${m.away_short}</span><span class="ac-sep"> \\ </span><span class="ac-h">${m.home_short}</span></span></th>
                  ${Array.from({ length: maxG + 1 }, (_, h) => `<th>${h}</th>`).join("")}
                </tr>
              </thead>
              <tbody>${rowsHtml}</tbody>
            </table>
          </div>
        </div>
      `;
    }

    function getPrimaryExtraPick(m) {
      const list = (m && Array.isArray(m.extra_predictions)) ? m.extra_predictions : [];
      const ex = list.find(x => x && x.supported && x.best_option);
      if (!ex) return null;
      return {
        ex,
        label: ex.best_option,
        ev: Number(ex.best_ev || 0),
        edge: Number(ex.ev_edge || 0),
      };
    }

    function renderExtraPredictions(am, cellKey, multView) {
      const extras = (am && Array.isArray(am.extra_predictions)) ? am.extra_predictions : [];
      if (!extras.length) return "";
      const [ftH, ftA] = String(cellKey || "0-0").split("-").map(Number);

      const itemsHtml = extras.map(ex => {
        const opts = Array.isArray(ex.options) ? ex.options : [];
        const maxPts = Number(ex.max_points || 0) * multView;
        const factBadge = ex.winner_fact
          ? `<span class="badge badge-fact">Fact: ${esc(ex.winner_fact)}</span>`
          : "";

        if (!ex.supported) {
          return `
            <div class="extra-q-item">
              <div class="extra-q-head">
                <div><span class="extra-q-title">${esc(ex.name)}</span><span class="extra-q-pts">(up to ${maxPts} pts)</span></div>
                <div class="extra-q-badges">${factBadge}<span class="badge">Model pending</span></div>
              </div>
            </div>
          `;
        }

        const isHt = ex.type === "fixture_half_time_score";
        let compatBest = null;
        if (isHt && ex.ht_probs && Number.isFinite(ftH) && Number.isFinite(ftA)) {
          let bestP = -1;
          for (const [k, pPct] of Object.entries(ex.ht_probs)) {
            const [h1, a1] = k.split("-").map(Number);
            if (h1 <= ftH && a1 <= ftA && Number(pPct) > bestP) {
              bestP = Number(pPct);
              compatBest = {
                label: k,
                prob: bestP,
                ev: (Number(ex.max_points || 5) * (bestP / 100)),
              };
            }
          }
        }

        const bestUncondLabel = ex.best_option;
        const topOpt = opts[0];
        const uncondIncompat = isHt && topOpt && Number.isFinite(ftH) && Number.isFinite(ftA) && (topOpt.h > ftH || topOpt.a > ftA);

        const scenarioNotes = [];
        if (isHt && uncondIncompat && compatBest && compatBest.label !== bestUncondLabel) {
          scenarioNotes.push(
            `Selected FT <b>${cellKey}</b> rules out the unconditional HT leader <b>${bestUncondLabel}</b>. Best HT score compatible with <b>${cellKey}</b>: <b>${compatBest.label}</b> (${compatBest.prob.toFixed(1)}% · ${(compatBest.ev * multView).toFixed(2)} EV). If playing independent EV, keep <b>${bestUncondLabel}</b>.`
          );
        } else if (ex.type === "more_than_x_goals" && Number.isFinite(ftH) && Number.isFinite(ftA)) {
          const thresh = Number(ex.threshold || 4);
          const ftTot = ftH + ftA;
          if (bestUncondLabel === "Yes" && ftTot < thresh) {
            scenarioNotes.push(
              `Score <b>${cellKey}</b> has ${ftTot} goals (&lt;${thresh}), yet <b>Yes</b> remains EV-optimal in this bonus market: it pays <b>${(opts.find(o=>o.label==="Yes")?.points || 5) * multView} pts</b> vs <b>${(opts.find(o=>o.label==="No")?.points || 3) * multView}</b>, yielding higher overall EV independently of exact FT score.`
            );
          } else if (bestUncondLabel === "No" && ftTot >= thresh) {
            scenarioNotes.push(
              `Even with a high-scoring <b>${cellKey}</b>, across the full goal distribution <b>No</b> carries higher EV (${(Number(ex.best_ev || 0) * multView).toFixed(2)}).`
            );
          }
        } else if (ex.type === "first_team_score" && Number.isFinite(ftH) && Number.isFinite(ftA)) {
          const homeOpt = opts.find(o => o.side === "home");
          const awayOpt = opts.find(o => o.side === "away");
          if (ftH === 0 && ftA === 0 && bestUncondLabel !== "None") {
            scenarioNotes.push(`With a <b>0-0</b> FT pick the consistent option is <b>None</b>, but mathematically in this independent question EV favors <b>${bestUncondLabel}</b>.`);
          } else if (ftH > 0 && ftA === 0 && awayOpt && bestUncondLabel === awayOpt.label) {
            scenarioNotes.push(`For selected <b>${cellKey}</b> the consistent first goal is <b>${homeOpt ? homeOpt.label : "Home"}</b>, though unconditional EV is higher for <b>${bestUncondLabel}</b>.`);
          } else if (ftA > 0 && ftH === 0 && homeOpt && bestUncondLabel === homeOpt.label) {
            scenarioNotes.push(`For selected <b>${cellKey}</b> the consistent first goal is <b>${awayOpt ? awayOpt.label : "Away"}</b>, though unconditional EV is higher for <b>${bestUncondLabel}</b>.`);
          }
        } else if ((ex.type === "will_team_score_in_first_half" || ex.type === "will_team_score_in_second_half") && Number.isFinite(ftH) && Number.isFinite(ftA)) {
          const sideGoals = ex.target_side === "away" ? ftA : ftH;
          if (sideGoals === 0 && bestUncondLabel === "Yes") {
            scenarioNotes.push(`Your FT pick <b>${cellKey}</b> assumes 0 goals by this team, yet in this independent bonus question EV favors <b>Yes</b>.`);
          }
        }
        if (ex.is_empirical) {
          scenarioNotes.push(`Poisson estimate using total xG and empirical competition penalty frequency (VAR era FotMob; 5 vs 3 pts weighted).`);
        }

        const optsHtml = opts.map(o => {
          const isBest = o.label === bestUncondLabel;
          const ptsShown = Number(o.points || 0) * multView;
          const evShown = Number(o.ev || 0) * multView;
          const probVal = Number(o.prob || 0);
          let htBadge = "";
          let compatCls = "";
          if (isHt && Number.isFinite(ftH) && Number.isFinite(ftA)) {
            if (o.h <= ftH && o.a <= ftA) {
              compatCls = "compat";
              htBadge = `<span class="extra-tag-compat" title="Compatible with FT ${cellKey}">✓ ${cellKey}</span>`;
            } else {
              compatCls = "incompat";
              htBadge = `<span class="extra-tag-incompat" title="Exceeds FT goals ${cellKey}">&gt;${cellKey}</span>`;
            }
          }
          return `
            <div class="extra-opt ${isBest ? "best" : ""} ${compatCls}">
              <div class="extra-opt-top">
                <span class="extra-opt-lbl">${o.label}${htBadge}</span>
                <span class="extra-opt-pts">${ptsShown} pts</span>
              </div>
              <div class="extra-bar-bg"><div class="extra-bar-fill" style="width:${Math.min(100, probVal)}%;"></div></div>
              <div class="extra-opt-bot">
                <span style="color:var(--muted);">P <b>${probVal.toFixed(1)}%</b></span>
                <span style="color:${isBest ? "var(--green)" : "var(--text)"};font-weight:800;">EV ${evShown.toFixed(2)}</span>
              </div>
            </div>
          `;
        }).join("");

        return `
          <div class="extra-q-item">
            <div class="extra-q-head">
              <div><span class="extra-q-title">${ex.name}</span><span class="extra-q-pts">(up to ${maxPts} pts)</span></div>
              <div class="extra-q-badges">
                ${factBadge}
                <span class="extra-q-rec">Optimal: ${bestUncondLabel} · ${(Number(ex.best_ev || 0) * multView).toFixed(2)} EV</span>
              </div>
            </div>
            <div class="extra-opts-grid">${optsHtml}</div>
            ${scenarioNotes.length ? `<div class="extra-note">${scenarioNotes.join(" ")}</div>` : ""}
          </div>
        `;
      }).join("");

      return `
        <div class="card detail-box extra-q-card">
          <div class="pop-head">
            <span class="pop-title">Extra Match Prediction</span>
            <span class="pop-sub">Independent EV calculation (contextualized to <b>${cellKey}</b>)</span>
          </div>
          ${itemsHtml}
        </div>
      `;
    }

    // ======================== MAIN RENDER ========================
    function render() {
      saveUiState();
      const ds = getActiveDataset();
      const MATCHES = ds.matches || [];
      const items = MATCHES.map((m, idx) => ({ idx, m, a: analyzeMatch(m) }));
      if (!items.length) return;

      const tourMeta = META[state.tour] || { matchdays: [state.md], current_matchday: state.md };
      const availMds = tourMeta.matchdays || [state.md];
      const currMd = tourMeta.current_matchday;

      const boosterRanking = [...items].sort((x, y) => y.a.capScore - x.a.capScore);
      const boosterRankMap = new Map();
      boosterRanking.slice(0, 3).forEach((it, rankIdx) => boosterRankMap.set(it.idx, rankIdx));

      const sortedMaster = getSortedItems(items);
      const hasExtraCol = sortedMaster.some(({ m }) => getPrimaryExtraPick(m) !== null);
      const hasPlayedCol = sortedMaster.some(({ m }) => getActualScore(m) !== null);

      if (state.activeMatchIdx >= items.length) state.activeMatchIdx = 0;
      const activeItem = items[state.activeMatchIdx];
      const am = activeItem.m;
      const aa = activeItem.a;
      const cellKey = (state.selectedCell && am.ev_matrix[state.selectedCell] !== undefined)
        ? state.selectedCell
        : aa.bestVisible;

      // Tour KPI totals (no Backtest bar)
      const top1BoosterIdx = boosterRanking[0]?.idx ?? 0;
      let totalSev = 0, totalEv = 0, sumSafety = 0, sumBeatPop = 0, beatPopCnt = 0;
      let totalActPts = 0, totalActPts2x = 0, playedCnt = 0;
      let totalExtraActPts = 0, totalExtraActPts2x = 0, extraResolvedCnt = 0;
      items.forEach(({ idx, m, a }) => {
        const k = a.bestVisible;
        const mult = idx === top1BoosterIdx ? 2 : 1;
        totalSev += (a.smartM[k] || 0) * mult;
        totalEv += ((m.ev_matrix[k] || 0) + (a.extraEv || 0)) * mult;
        sumSafety += 100 - (m.risk_matrix[k] ?? 50);
        if (a.bcM && a.bcM[k] != null) {
          sumBeatPop += Number(a.bcM[k]);
          beatPopCnt += 1;
        }
        const actSc = getActualScore(m);
        if (actSc) {
          const ap = scoreActualPoints(k, actSc, a.pops) || 0;
          totalActPts += ap;
          totalActPts2x += ap * mult;
          playedCnt += 1;
        }
        const exRes = scoreExtraActualPoints(m);
        if (exRes.resolvedCount > 0) {
          totalExtraActPts += exRes.pts;
          totalExtraActPts2x += exRes.pts * mult;
          extraResolvedCnt += exRes.resolvedCount;
        }
      });
      const avgSafety = (sumSafety / items.length).toFixed(1);
      const avgBeatPop = beatPopCnt > 0 ? (sumBeatPop / beatPopCnt) : null;

      // Selected Scoreline Breakdown ({0, 2, 3, 5, 6, 10, 15})
      const dist = (am.pts_dist && am.pts_dist[cellKey]) || {"0": 0, "2": 0, "3": 0, "5": 0, "6": 0, "10": 0, "15": 0};
      const multView = state.boosterPreview2x ? 2 : 1;
      const cEv = (am.ev_matrix[cellKey] || 0) * multView;
      const cSev = (aa.smartM[cellKey] || 0) * multView;
      const cProb = am.prob_matrix[cellKey] || 0;
      const cRisk = am.risk_matrix[cellKey] ?? 0;
      const cSafety = +(100 - cRisk).toFixed(1);
      const cBeatPop = aa.bcM && aa.bcM[cellKey] != null ? Number(aa.bcM[cellKey]) : null;
      const amActual = getActualScore(am);
      const actualPtsForCell = amActual ? scoreActualPoints(cellKey, amActual, aa.pops) : null;

      const mp = am.market_probs || { home_win: 0, draw: 0, away_win: 0, over_2_5: 0, btts: 0, cs_home: 0, cs_away: 0 };
      const crowdEntries = Object.entries(aa.popDetails).sort((x, y) => (y[1] || 0) - (x[1] || 0));

      const app = document.getElementById("app");
      app.innerHTML = `
        <!-- Unified Toolbar (Tournament + Matchday + Strategy + Actions) -->
        <section class="card toolbar">
          <div class="toolbar-top">
            <div class="toolbar-left">
              <div class="toolbar-selects">
                <select id="sel-tour" class="sel" title="Tournament">
                  ${TOURNAMENTS.map(t => `<option value="${t}" ${t === state.tour ? "selected" : ""}>${t}</option>`).join("")}
                </select>
                <select id="sel-md" class="sel" title="Matchday">
                  ${availMds.map(md => `<option value="${md}" ${Number(md) === Number(state.md) ? "selected" : ""}>MD ${md}${Number(md) === Number(currMd) ? " 🟢" : ""}</option>`).join("")}
                </select>
                <span class="tb-sep" aria-hidden="true"></span>
                <select id="sel-strategy" class="sel" title="Selection strategy">
                  <option value="smart" ${state.strategy === "smart" ? "selected" : ""}>Smart EV</option>
                  <option value="ev" ${state.strategy === "ev" ? "selected" : ""}>Classic EV</option>
                </select>
              </div>
              <div class="toolbar-actions">
                <button type="button" id="btn-cheatsheet" class="btn ${state.showCheatSheet ? "active" : ""}">Quick Overview</button>
                <button type="button" id="btn-copy" class="btn">${state.copied ? "Copied!" : "Copy Picks"}</button>
              </div>
            </div>
            <div class="toolbar-right">
              <span style="font-size:12px;color:var(--muted);">Updated: <b style="color:var(--text)">${ds.last_updated}</b></span>
              <button type="button" id="btn-filters" class="btn mobile-only ${state.filtersOpen ? "active" : ""}">Filters</button>
            </div>
          </div>

          <div class="toolbar-filters ${state.filtersOpen ? "" : "collapsed-mobile"}">
            <div class="filter-group">
              <label class="filter-label">
                Matrix color:
                <select id="sel-color" class="sel">
                  <option value="smart" ${state.colorBy === "smart" ? "selected" : ""}>Smart EV (S-EV)</option>
                  <option value="ev" ${state.colorBy === "ev" ? "selected" : ""}>Classic EV</option>
                  <option value="prob" ${state.colorBy === "prob" ? "selected" : ""}>Probability (P%)</option>
                </select>
              </label>

              <label class="filter-label">
                Cells:
                <select id="sel-cellmode" class="sel">
                  <option value="sev_ev_pr" ${state.cellMode === "sev_ev_pr" ? "selected" : ""}>S-EV + EV + P + R</option>
                  <option value="sev_pr" ${state.cellMode === "sev_pr" ? "selected" : ""}>S-EV + P + R</option>
                  <option value="ev_pr" ${state.cellMode === "ev_pr" ? "selected" : ""}>EV + P + R</option>
                  <option value="sev_only" ${state.cellMode === "sev_only" ? "selected" : ""}>S-EV + EV</option>
                  <option value="prob_only" ${state.cellMode === "prob_only" ? "selected" : ""}>Prob + S-EV</option>
                </select>
              </label>
            </div>

            <label class="filter-label tabular">
              Max 0-pt Risk (R): <b style="color:var(--text)">${state.maxRisk}%</b>
              <input id="rng-risk" type="range" min="15" max="100" step="5" value="${state.maxRisk}" style="accent-color:var(--primary);width:120px;" />
            </label>
          </div>
        </section>

        <!-- Tour KPI Strip -->
        <section class="kpi-grid tabular">
          <div class="kpi-card">
            <div class="kpi-label">Total Smart EV (with 2×)</div>
            <div class="kpi-val" style="color:var(--primary);">${totalSev.toFixed(2)}</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Expected Points EV (with 2×)</div>
            <div class="kpi-val" style="color:var(--green);">${totalEv.toFixed(2)} pts</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Avg Safety (100−R)</div>
            <div class="kpi-val">${avgSafety}%</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Edge vs Popular</div>
            <div class="kpi-val" style="color:${avgBeatPop !== null && avgBeatPop >= 50 ? "var(--gold)" : "var(--muted)"};">${avgBeatPop !== null ? `${avgBeatPop.toFixed(1)}%` : "—"}</div>
          </div>
        </section>

        ${state.showCheatSheet ? `
          <section class="card cheatsheet-wrap">
            <div class="section-head">
              <div class="section-title">Matchday Overview — ${state.tour} MD${state.md}${playedCnt > 0 ? (extraResolvedCnt > 0 ? `<span class="badge badge-fact" style="margin-left:8px;" title="Scorelines: ${totalActPts} (${totalActPts2x} w/ 2×) + Extra: ${totalExtraActPts} (${totalExtraActPts2x} w/ 2×) across ${playedCnt} finished match(es)">Actual: ${totalActPts + totalExtraActPts} pts (${totalActPts2x + totalExtraActPts2x} w/ 2×)</span>` : `<span class="badge badge-fact" style="margin-left:8px;" title="Actual points scored by shown picks across ${playedCnt} finished match(es) (${totalActPts2x} pts with Top-1 2× Booster)">Actual: ${totalActPts} pts (${totalActPts2x} w/ 2×)</span>`) : ""}</div>
              <button type="button" id="btn-close-cs" class="sort-btn">Close ✕</button>
            </div>
            <table class="cs-table tabular">
              <thead>
                <tr>
                  <th title="Kickoff time in your local timezone">Time<span class="desk-inline"> (${USER_TZ_SHORT})</span></th>
                  <th title="Fixture pairing (Home vs Away)">Match</th>
                  <th title="Model projected expected goals (Home – Away)">xG</th>
                  <th class="cs-col-1x2" title="Match result probabilities: Home Win / Draw / Away Win">1 / X / 2</th>
                  <th title="Recommended scoreline prediction">Pick</th>
                  ${hasPlayedCol ? `<th title="Actual UEFA Predictor points earned by the shown pick (actual score in parentheses)">Points</th>` : ""}
                  <th class="cs-num" title="Smart EV: risk-adjusted expected Predictor points including differential &amp; underdog bonuses">S-EV</th>
                  <th class="cs-num" title="Classic EV: pure mathematical expected points from scoreline probabilities">EV</th>
                  <th title="Exact-score hit probability (P%) vs 0-point risk probability (R%)"><span class="desk-inline">P% / R%</span><span class="mob-inline">P/R</span></th>
                  <th title="Crowd pick popularity and +5 Underdog Bonus (for exact scores outside Popular)"><span class="desk-inline">Popular / Bonus</span><span class="mob-inline">Bonus</span></th>
                  ${hasExtraCol ? `<th title="Qualification / extra-time edge factor">Extra<span class="desk-inline"> Q</span></th>` : ""}
                </tr>
              </thead>
              <tbody>
                ${sortedMaster.map(({ idx, m, a }) => {
                  const k = a.bestVisible;
                  const exPick = getPrimaryExtraPick(m);
                  const exRes = scoreExtraActualPoints(m);
                  const actScore = getActualScore(m);
                  const actPts = actScore ? scoreActualPoints(k, actScore, a.pops) : null;
                  const isTop1B = idx === top1BoosterIdx;
                  const timeStr = formatLocalTime(m);
                  const tParts = timeStr.split(" ");
                  const hw = Number(m.market_probs?.home_win ?? 0).toFixed(1);
                  const dw = Number(m.market_probs?.draw ?? 0).toFixed(1);
                  const aw = Number(m.market_probs?.away_win ?? 0).toFixed(1);
                  const prV = Number(m.prob_matrix[k] || 0).toFixed(1);
                  const rkV = Number(m.risk_matrix[k] ?? 0).toFixed(1);
                  return `
                    <tr data-pick-match="${idx}">
                      <td>${tParts.length === 2 ? `<div class="cs-stack"><span>${tParts[0]}</span><span class="cs-sep"> </span><span>${tParts[1]}</span></div>` : timeStr}</td>
                      <td>
                        <span class="desk-inline"><b>${esc(m.home_team)}</b> – <b>${esc(m.away_team)}</b></span>
                        <span class="mob-inline"><span class="cs-crests" title="${esc(m.home_team)} – ${esc(m.away_team)}">${crestHTML(m.home_logo, m.home_short)}<span class="cs-vs">–</span>${crestHTML(m.away_logo, m.away_short)}</span></span>
                      </td>
                      <td><div class="cs-stack"><span>${Number(m.xg_home).toFixed(2)}</span><span class="cs-sep"> – </span><span>${Number(m.xg_away).toFixed(2)}</span></div></td>
                      <td class="cs-col-1x2">${hw}% / ${dw}% / ${aw}%</td>
                      <td><span class="mi-score-wrap"><b class="cs-score">${k}</b>${closeCallBadgeHTML(a, k)}${boosterRankMap.has(idx) ? " " + (["🥇","🥈","🥉"][boosterRankMap.get(idx)]) : ""}</span></td>
                      ${hasPlayedCol ? (actPts !== null ? `<td title="Actual score: ${actScore}${isTop1B ? ` · With 2× Booster: +${actPts * 2} pts` : ""}"><div class="cs-stack"><span class="${actPts >= 10 ? "cs-pts-high" : (actPts > 0 ? "cs-pts-pos" : "cs-pts-zero")}">${actPts > 0 ? `+${actPts}` : "0"}</span><span class="cs-sep"> </span><span class="cs-act-score">(${actScore})</span></div></td>` : `<td style="color:var(--muted);">—</td>`) : ""}
                      <td class="cs-num" style="color:var(--primary);font-weight:800;">${(a.smartM[k] || 0).toFixed(2)}</td>
                      <td class="cs-num" style="font-weight:700;">${(m.ev_matrix[k] || 0).toFixed(2)}</td>
                      <td><div class="cs-stack"><span>${prV}%</span><span class="cs-sep"> / </span><span>${rkV}%</span></div></td>
                      <td><span class="desk-inline">${crowdBadgeHTML(m, a, k, false)}</span><span class="mob-inline">${crowdBadgeHTML(m, a, k, true)}</span></td>
                      ${hasExtraCol ? `<td>${exPick ? (exRes.resolvedCount > 0 ? `<b style="color:var(--green);">${esc(exPick.label)}</b> <span class="${exRes.pts > 0 ? "cs-pts-pos" : "cs-pts-zero"}" title="Fact: ${esc(typeof exPick.ex.winner_fact === "object" ? exPick.ex.winner_fact.title : exPick.ex.winner_fact)}">(${exRes.pts > 0 ? `+${exRes.pts}` : "0"})</span>` : `<b style="color:var(--green);">${esc(exPick.label)}</b> <span style="color:var(--muted);font-size:10.5px;">(${exPick.ev.toFixed(2)})</span>`) : "—"}</td>` : ""}
                    </tr>
                  `;
                }).join("")}
              </tbody>
            </table>
          </section>
        ` : ""}

        <!-- Top 3 Booster 2x Podium -->
        <section>
          <div class="booster-grid tabular">
            ${boosterRanking.slice(0, 3).map((b, rankIdx) => {
              const medals = ["🥇 Top-1 Booster 2×", "🥈 Top-2 Booster 2×", "🥉 Top-3 Booster 2×"];
              const k = b.a.bestVisible;
              const sev = b.a.smartM[k] || 0;
              const ev = b.m.ev_matrix[k] || 0;
              const totEv = ev + (b.a.extraEv || 0);
              const prob = b.m.prob_matrix[k] || 0;
              const risk = b.m.risk_matrix[k] ?? 0;
              const isSel = b.idx === state.activeMatchIdx;
              return `
                <button type="button" class="booster-card rank-${rankIdx} ${isSel ? "selected" : ""}" data-pick-match="${b.idx}">
                  <div class="booster-top">
                    <span>${medals[rankIdx]}</span>
                    <span style="color:var(--primary);">★ ${b.a.capScore.toFixed(2)}</span>
                  </div>
                  <div class="booster-mid">
                    <div class="booster-teams">
                      ${crestHTML(b.m.home_logo, b.m.home_short)}
                      <span class="truncate">${b.m.home_team} – ${b.m.away_team}</span>
                      ${crestHTML(b.m.away_logo, b.m.away_short)}
                    </div>
                    <span class="score-big">${k}</span>
                  </div>
                  <div class="booster-metrics">
                    <span class="badge badge-sev">S-EV ${sev.toFixed(2)}</span>
                    <span class="booster-stat-inline" title="${b.a.extraEv > 0 ? `Score ${ev.toFixed(2)} + Extra ${b.a.extraEv.toFixed(2)}` : ""}">EV <b style="color:var(--text)">${totEv.toFixed(2)}</b> · P <b>${prob}%</b> · Safe <b style="color:var(--green)">${(100 - risk).toFixed(1)}%</b></span>
                    ${crowdBadgeHTML(b.m, b.a, k, true)}
                  </div>
                </button>
              `;
            }).join("")}
          </div>
        </section>

        <!-- Formula & Scoring Guide -->
        <details class="guide-box">
          <summary>ℹ️ How Smart EV, Booster 2× &amp; Points Tiers Work (0, 2, 3, 5, 6, 10, 15)</summary>
          <div class="guide-body">
            <div>
              <b style="color:var(--text);">CRRA(0.92) Smart EV &amp; Booster 2×:</b><br/>
              • <b>Smart EV</b> uses a 3-stage funnel: (1) keeps scores inside the relative <code>ΔEV ≤ 4%</code> plateau, (2) ranks them via CRRA utility <code>Σ P(pts)·(1+pts)^0.92 × (1 + 0.20·(P(≥ Popular) − 0.50))</code>, and (3) for <code>ΔS ≤ 0.06</code> Close Calls tie-breaks by highest <code>P(≥ Popular)</code>.<br/>
              • Score probabilities are computed over an extended <code>0..15</code> goal grid using Shin de-vigged markets across 1X2 and O/U 1.5–4.5 lines with match-specific <code>Dixon-Coles ρ</code>.<br/>
              • <b>Booster 2×</b> doubles points for one match per matchday (<code>0</code> to <code>30</code> pts) and ranks fixtures by certainty-equivalent gain <code>CRRA CE-Gain (γ = 0.75) × (1 + 0.20·(P(≥ Popular) − 0.50))</code>.
            </div>
            <div>
              <b style="color:var(--text);">All Possible Match Point Totals (UEFA Predictor):</b><br/>
              • <b>+3</b> for correct result (1 / X / 2), <b>+2</b> for exact home goals, <b>+2</b> for exact away goals, <b>+3</b> for exact goal difference, <b>+5</b> Underdog for exact score outside Popular.<br/>
              • Only possible totals: <b>0, 2, 3, 5, 6, 10, 15</b> (or doubled <b>0, 4, 6, 10, 12, 20, 30</b> with Booster 2×).
            </div>
          </div>
        </details>

        <!-- Variant C Master-Detail Workbench -->
        <section class="workbench">
          <!-- Left Master List + Mobile Match Switcher -->
          <aside class="master-pane">
            <div class="master-head">
              <span class="section-title">Matches (${items.length})</span>
              <div class="sort-pills">
                <button type="button" class="sort-btn ${state.sortBy === "time" ? "active" : ""}" data-sort="time">🕒 Time</button>
                <button type="button" class="sort-btn ${state.sortBy === "sev" ? "active" : ""}" data-sort="sev">🧠 S-EV</button>
                <button type="button" class="sort-btn ${state.sortBy === "booster" ? "active" : ""}" data-sort="booster">⭐ 2×</button>
              </div>
            </div>

            <div class="mob-nav-bar">
              <div class="mob-switcher-row">
                <button type="button" id="btn-prev-match" class="mob-arrow-btn" title="Previous match" aria-label="Previous match">◀</button>
                <select id="sel-mob-match" class="sel mob-match-select" aria-label="Select match">
                  ${sortedMaster.map(({ idx, m, a }, pos) => {
                    const k = a.bestVisible;
                    const sev = a.smartM[k] || 0;
                    const cGap = state.strategy === "smart" ? a.plateauGap : a.evGap;
                    const isCloseMob = cGap !== null && cGap !== undefined && cGap <= 0.06;
                    return `<option value="${idx}" ${idx === state.activeMatchIdx ? "selected" : ""}>Match ${pos + 1}/${sortedMaster.length}: ${m.home_team} – ${m.away_team} (${k}${isCloseMob ? " ≈" : ""} · S-EV ${sev.toFixed(2)})</option>`;
                  }).join("")}
                </select>
                <button type="button" id="btn-next-match" class="mob-arrow-btn" title="Next match" aria-label="Next match">▶</button>
              </div>
              <button type="button" id="btn-mob-list-toggle" class="btn mob-list-btn ${state.mobListOpen ? "active" : ""}">📋 All matches (${sortedMaster.length}) — ${state.mobListOpen ? "Hide ▲" : "Show list ▾"}</button>
            </div>

            <div class="master-list ${state.mobListOpen ? "mob-open" : ""}">
              ${sortedMaster.map(({ idx, m, a }) => {
                const k = a.bestVisible;
                const sev = a.smartM[k] || 0;
                const ev = m.ev_matrix[k] || 0;
                const rk = m.risk_matrix[k] ?? 0;
                const isActive = idx === state.activeMatchIdx;
                const bRank = boosterRankMap.get(idx);
                const actScore = getActualScore(m);
                const actPts = actScore ? scoreActualPoints(k, actScore, a.pops) : null;
                const exPick = getPrimaryExtraPick(m);
                return `
                  <button type="button" class="match-item tabular ${isActive ? "active" : ""}" data-pick-match="${idx}">
                    <div class="mi-row1">
                      <div class="mi-teams">
                        ${crestHTML(m.home_logo, m.home_short)}
                        <span class="truncate">${m.home_team} – ${m.away_team}</span>
                        ${crestHTML(m.away_logo, m.away_short)}
                      </div>
                      <span class="mi-score-wrap">${closeCallBadgeHTML(a, k)}<span class="mi-score">${k}</span></span>
                    </div>
                    <div class="mi-row2">
                      <span>${formatLocalTime(m)} · xG <b>${Number(m.xg_home).toFixed(2)}–${Number(m.xg_away).toFixed(2)}</b></span>
                      <span>${bRank != null ? (["🥇","🥈","🥉"][bRank] + " 2×") : ""} ${!a.pops.has(k) ? "<b style='color:var(--green)'>+5</b>" : ("👥" + (a.popDetails[k] ?? "") + "%")}</span>
                    </div>
                    <div class="mi-row2">
                      <span><b style="color:var(--primary)">S-EV ${sev.toFixed(2)}</b> · EV <b style="color:var(--text)">${ev.toFixed(2)}</b> · R${Math.round(rk)}%</span>
                      ${actScore ? `<span class="badge badge-fact">${actScore} (+${actPts})</span>` : (exPick ? `<span class="mi-extra-chip" title="${exPick.ex.name}">Extra: <b>${exPick.label}</b></span>` : "")}
                    </div>
                  </button>
                `;
              }).join("")}
            </div>
          </aside>

          <!-- Right Detail Workbench -->
          <div class="detail-pane tabular">
            <!-- Hero + Market Odds -->
            <div class="card detail-box">
              <div class="hero-top">
                <div class="hero-teams">
                  ${crestHTML(am.home_logo, am.home_short, true)}
                  <div class="hero-center">
                    <div class="hero-title">${am.home_team} (${Number(am.xg_home).toFixed(2)}) vs ${am.away_team} (${Number(am.xg_away).toFixed(2)})</div>
                    <div class="hero-sub"><span class="desk-inline">Clean Sheet: </span><span class="mob-inline">CS: </span>${am.home_short} <b>${mp.cs_home}%</b> / ${am.away_short} <b>${mp.cs_away}%</b></div>
                  </div>
                  ${crestHTML(am.away_logo, am.away_short, true)}
                </div>
                <div class="hero-badges">
                  ${amActual ? `<span class="badge badge-fact">Result: ${amActual}</span>` : ""}
                  ${crowdBadgeHTML(am, aa, cellKey)}
                </div>
              </div>

              <div>
                <div class="prob-bar">
                  <div style="width:${mp.home_win}%;background:#0284c7;" title="Home ${mp.home_win}%"></div>
                  <div style="width:${mp.draw}%;background:#94a3b8;" title="Draw ${mp.draw}%"></div>
                  <div style="width:${mp.away_win}%;background:#f59e0b;" title="Away ${mp.away_win}%"></div>
                </div>
                <div class="prob-meta">
                  <span>1<span class="desk-inline"> (${am.home_short})</span> <b style="color:var(--text)">${mp.home_win}%</b> · <span class="desk-inline">Draw</span><span class="mob-inline">X</span> <b style="color:var(--text)">${mp.draw}%</b> · 2<span class="desk-inline"> (${am.away_short})</span> <b style="color:var(--text)">${mp.away_win}%</b></span>
                  <span>O 2.5 <b style="color:var(--text)">${mp.over_2_5}%</b> · <span class="desk-inline">BTTS</span><span class="mob-inline">BTTS</span> <b style="color:var(--text)">${mp.btts}%</b></span>
                </div>
              </div>

              <!-- Interactive 7x7 Heatmap -->
              ${renderMatrix(am, aa, cellKey)}
            </div>

            <!-- Scoreline Points Breakdown Inspector ({0, 2, 3, 5, 6, 10, 15}) -->
            <div class="card detail-box inspector-box">
              <div class="inspector-head">
                <div class="inspector-title">
                  <span>Points Distribution</span>
                  <span class="insp-score-pill">${cellKey}</span>
                  ${actualPtsForCell !== null ? `<span class="badge badge-fact insp-fact-badge"><span class="desk-inline">Result </span>${amActual}: +${actualPtsForCell * multView}<span class="desk-inline"> pts</span></span>` : ""}
                </div>
                <button type="button" id="btn-toggle-2x" class="btn insp-2x-btn ${state.boosterPreview2x ? "active" : ""}">⚡ <span class="desk-inline">Booster </span>2× (${state.boosterPreview2x ? "×2" : "×1"})</button>
              </div>

              <div class="inspector-kpis">
                <span><span class="desk-inline">Smart EV:</span><span class="mob-inline">S-EV</span> <b style="color:var(--primary);">${cSev.toFixed(2)}</b></span>
                <span><span class="desk-inline">Expected (EV):</span><span class="mob-inline">EV</span> <b style="color:var(--green);">${cEv.toFixed(2)}</b></span>
                <span><span class="desk-inline">Exact Score:</span><span class="mob-inline">P</span> <b>${cProb}%</b></span>
                <span><span class="desk-inline">Safety:</span><span class="mob-inline">Safe</span> <b style="color:var(--green);">${cSafety}%</b></span>
                <span><span class="desk-inline">0-pt Risk:</span><span class="mob-inline">Risk</span> <b style="color:var(--red);">${cRisk}%</b></span>
                ${cBeatPop !== null ? `<span><span class="desk-inline">≥ Popular:</span><span class="mob-inline">≥Pop</span> <b style="color:${cBeatPop >= 50 ? "var(--green)" : "var(--muted)"};">${cBeatPop.toFixed(1)}%</b></span>` : ""}
              </div>

              <!-- Stacked 7-tier Bar -->
              <div>
                <div class="pts-stack-caption">Probability of each real match point outcome (sum = 100%):</div>
                <div class="pts-stack">
                  ${TIER_META.map(t => {
                    const pct = dist[String(t.pts)] || 0;
                    if (pct <= 0) return "";
                    return `<div style="width:${pct}%;background:${t.color};" title="${t.pts * multView} pts: ${pct}%"></div>`;
                  }).join("")}
                </div>
              </div>

              <!-- 7 Tier Cards (15, 10, 6, 5, 3, 2, 0) -->
              <div class="tiers-grid">
                ${TIER_META.map((t, tIdx) => {
                  const pct = dist[String(t.pts)] || 0;
                  const shownPts = t.pts * multView;
                  const evContrib = (shownPts * (pct / 100));
                  return `
                    <div class="tier-card ${pct === 0 ? "tier-zero-prob" : ""} ${tIdx === 6 ? "tier-last" : ""}">
                      <div class="tier-top">
                        <span style="display:inline-flex;align-items:center;gap:5px;"><span class="tier-dot" style="background:${t.color};"></span>${shownPts} pts</span>
                        <span class="tier-pct-inline">${pct.toFixed(1)}%</span>
                      </div>
                      <div class="tier-pct">${pct.toFixed(1)}%</div>
                      <div class="tier-bot">
                        <span class="tier-desc">${t.label}</span>
                        <span class="tier-ev">${evContrib > 0 ? `+${evContrib.toFixed(2)} EV` : "0.00 EV"}</span>
                      </div>
                    </div>
                  `;
                }).join("")}
              </div>

              ${state.strategy === "smart" && aa.plateauAlts && aa.plateauAlts.length ? (() => {
                const gap = aa.plateauGap;
                let closeCls = "closeness-clear";
                let closeTxt = "Clear Leader";
                if (aa.stage3Used && gap !== null) {
                  closeCls = "closeness-close";
                  closeTxt = `Close Call · ≥Pop Tie-break (ΔS ${gap.toFixed(2)})`;
                } else if (gap !== null) {
                  if (gap <= 0.06) { closeCls = "closeness-close"; closeTxt = `Close Call · ΔS ${gap.toFixed(2)}`; }
                  else if (gap <= 0.14) { closeCls = "closeness-mid"; closeTxt = `Moderate Edge · ΔS ${gap.toFixed(2)}`; }
                  else { closeCls = "closeness-clear"; closeTxt = `Strong Leader · ΔS ${gap.toFixed(2)}`; }
                }
                return `
                  <div class="plateau-box">
                    <div class="plateau-head">
                      <span class="plateau-title">Close Alternatives (Plateau ΔEV ≤ 4% · ${aa.plateauTol.toFixed(2)})</span>
                      <span class="plateau-badge ${closeCls}">${closeTxt}</span>
                    </div>
                    <div class="plateau-grid">
                      ${aa.plateauAlts.map((alt, aIdx) => {
                        const tag = aIdx === 0
                          ? "Top"
                          : (alt.inPlateau
                              ? `ΔS ${alt.dSev >= 0 ? "+" : ""}${alt.dSev.toFixed(2)}`
                              : `outside plateau ΔEV ${alt.dEv.toFixed(2)}`);
                        const popTag = alt.isPop ? "👥" : "<b style='color:var(--green)'>+5</b>";
                        const bcTag = alt.bc !== null ? ` · ≥Pop ${alt.bc.toFixed(0)}%` : "";
                        return `
                          <button type="button" class="plateau-item ${alt.key === cellKey ? "active" : ""} ${alt.inPlateau ? "" : "outside"}" data-cell="${alt.key}" title="Click to inspect ${alt.key}">
                            <span class="plateau-item-top">
                              <span class="plateau-sc">${alt.key}</span>
                              <span class="plateau-tag">${tag}</span>
                            </span>
                            <span class="plateau-meta">S <b>${alt.sev.toFixed(2)}</b> · EV ${alt.ev.toFixed(2)} · R${Number(alt.risk).toFixed(0)}%${bcTag} ${popTag}</span>
                          </button>
                        `;
                      }).join("")}
                    </div>
                  </div>
                `;
              })() : ""}
            </div>

            <!-- Extra Match Question / Bonus Prediction -->
            ${renderExtraPredictions(am, cellKey, multView)}

            <!-- UEFA Popular Picks vs Underdog -->
            <div class="card detail-box pop-box">
              <div class="pop-head">
                <span class="pop-title">Popular Picks vs Underdog</span>
                <span class="pop-sub">
                  ${aa.pops.has(cellKey)
                    ? `<span class="desk-inline">Selected score </span><b>${cellKey}</b> in Popular → <b>10 pts</b> (no +5)`
                    : `<span class="desk-inline">Selected score </span><b>${cellKey}</b> outside Popular → <b>15 pts</b> (+5 Underdog)`}
                </span>
              </div>
              <div class="crowd-bars">
                ${crowdEntries.length ? crowdEntries.map(([sc, pct]) => `
                  <div class="crowd-row ${sc === cellKey ? "active" : ""}" data-cell="${sc}" title="Click to select ${sc}">
                    <div class="crowd-row-top">
                      <span class="crowd-score">${sc}</span>
                      <span class="crowd-meta">${pct != null ? pct + "%" : "Top"} · EV ${(am.ev_matrix[sc] || 0).toFixed(2)} · <span class="desk-inline">S-EV</span><span class="mob-inline">S</span> ${(aa.smartM[sc] || 0).toFixed(2)}</span>
                    </div>
                    <div class="crowd-bar-bg"><div style="width:${pct || 35}%;height:100%;background:var(--gold);border-radius:999px;"></div></div>
                  </div>
                `).join("") : `<div style="font-size:12px;color:var(--muted);">No Popular data available for this match.</div>`}
              </div>
            </div>
          </div>
        </section>
      `;

      updateFrameHeight();
    }

    // ======================== EVENT DELEGATION ========================
    document.addEventListener("click", (e) => {
      const pickBtn = e.target.closest("[data-pick-match]");
      if (pickBtn) {
        state.activeMatchIdx = Number(pickBtn.dataset.pickMatch);
        state.selectedCell = null;
        state.mobListOpen = false;
        render();
        return;
      }
      const cellEl = e.target.closest("[data-cell]");
      if (cellEl) {
        state.selectedCell = cellEl.dataset.cell;
        render();
        return;
      }
      const sortBtn = e.target.closest("[data-sort]");
      if (sortBtn) {
        state.sortBy = sortBtn.dataset.sort;
        render();
        return;
      }
      if (e.target.closest("#btn-filters")) {
        state.filtersOpen = !state.filtersOpen;
        render();
        return;
      }
      if (e.target.closest("#btn-cheatsheet") || e.target.closest("#btn-close-cs")) {
        state.showCheatSheet = !state.showCheatSheet;
        render();
        return;
      }
      if (e.target.closest("#btn-toggle-2x")) {
        state.boosterPreview2x = !state.boosterPreview2x;
        render();
        return;
      }
      if (e.target.closest("#btn-mob-list-toggle")) {
        state.mobListOpen = !state.mobListOpen;
        render();
        return;
      }
      if (e.target.closest("#btn-prev-match")) {
        stepActiveMatch(-1);
        return;
      }
      if (e.target.closest("#btn-next-match")) {
        stepActiveMatch(1);
        return;
      }
      if (e.target.closest("#btn-copy")) {
        const ds = getActiveDataset();
        const items = (ds.matches || []).map((m, idx) => ({ idx, m, a: analyzeMatch(m) }));
        if (!items.length) return;
        const topB = [...items].sort((x, y) => y.a.capScore - x.a.capScore)[0];
        const lines = items.map(({ idx, m, a }) => {
          const k = a.bestVisible;
          const bTag = idx === topB.idx ? " [BOOSTER 2x]" : "";
          const exPick = getPrimaryExtraPick(m);
          const exTag = exPick ? ` | Extra: ${exPick.label} (${exPick.ev.toFixed(2)} EV)` : "";
          return `${m.home_team} vs ${m.away_team}: ${k} (S-EV ${(a.smartM[k] || 0).toFixed(2)}, EV ${(m.ev_matrix[k] || 0).toFixed(2)})${bTag}${exTag}`;
        });
        const text = `${ds.tournament} MD${ds.matchday} (${state.strategy === "smart" ? "Smart EV" : "Classic EV"}):\n` + lines.join("\n");
        if (navigator.clipboard) navigator.clipboard.writeText(text).catch(() => {});
        state.copied = true;
        render();
        setTimeout(() => { state.copied = false; render(); }, 1800);
      }
    });

    document.addEventListener("change", (e) => {
      if (e.target.id === "sel-mob-match") {
        state.activeMatchIdx = Number(e.target.value);
        state.selectedCell = null;
        state.mobListOpen = false;
        render();
      } else if (e.target.id === "sel-tour") {
        state.tour = e.target.value;
        state.md = (META[state.tour] && META[state.tour].current_matchday) || 1;
        state.activeMatchIdx = 0;
        state.selectedCell = null;
        render();
      } else if (e.target.id === "sel-md") {
        state.md = Number(e.target.value);
        state.activeMatchIdx = 0;
        state.selectedCell = null;
        render();
      } else if (e.target.id === "sel-strategy") {
        state.strategy = e.target.value;
        state.selectedCell = null;
        render();
      } else if (e.target.id === "sel-color") {
        state.colorBy = e.target.value;
        render();
      } else if (e.target.id === "sel-cellmode") {
        state.cellMode = e.target.value;
        render();
      } else if (e.target.id === "rng-risk") {
        state.maxRisk = Number(e.target.value);
        state.selectedCell = null;
        render();
      }
    });

    document.addEventListener("input", (e) => {
      if (e.target.id === "rng-risk") {
        state.maxRisk = Number(e.target.value);
        state.selectedCell = null;
        render();
      }
    });

    window.addEventListener("resize", () => updateFrameHeight());

    applyTheme(false);
    try {
      const obs = new ResizeObserver(() => updateFrameHeight());
      obs.observe(document.getElementById("app"));
      const pObs = new MutationObserver(() => applyTheme(true));
      pObs.observe(window.parent.document.documentElement, { attributes: true, attributeFilter: ["class", "style"] });
      pObs.observe(window.parent.document.body, { attributes: true, attributeFilter: ["class", "style"] });
      const stApp = window.parent.document.querySelector('[data-testid="stApp"]');
      if (stApp) pObs.observe(stApp, { attributes: true, attributeFilter: ["class", "style"] });
    } catch (_) {}

    if (window.matchMedia) {
      try {
        window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => applyTheme(true));
      } catch (_) {}
    }
    setInterval(() => applyTheme(true), 3000);

    restoreUiState();
    render();
  </script>
</body>
</html>
"""

rendered_html = inject_tz_cookie_sync(HTML_TEMPLATE.replace("__BUNDLE_JSON__", bundle_json))
components.html(rendered_html, height=1200, scrolling=False)


@st.fragment(run_every=60)
def _predictor_auto_refresh():
    latest_ver = _fetch_predictor_version()
    cur_ver = st.session_state.get("predictor_data_ver")
    if latest_ver and cur_ver and latest_ver != cur_ver:
        st.session_state["predictor_data_ver"] = latest_ver
        load_all_predictor_bundle.clear()
        st.rerun(scope="app")


_predictor_auto_refresh()
