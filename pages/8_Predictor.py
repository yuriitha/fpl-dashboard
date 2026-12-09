import json
import math
import re
import numpy as np
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="Predictor", layout="wide", initial_sidebar_state="expanded")

st.markdown("""
<style>
    html, body, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
        overscroll-behavior: none !important;
    }
    [data-testid="stHeaderActionElements"], a.header-anchor {
        display: none !important;
    }
    .block-container {
        padding-top: 1.5rem !important;
        padding-bottom: 1rem !important;
        max-width: 100% !important;
    }
    iframe[title="st.iframe"] {
        width: 100% !important;
        border: none !important;
    }
</style>
""", unsafe_allow_html=True)

API_BASE = "http://198.244.151.163:8000"
POINT_TIERS = (0, 2, 3, 5, 6, 10, 15)


def _dixon_coles_adjustment(h, a, xg_home, xg_away, rho=-0.08):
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


def _build_dc_matrix(xg_h, xg_a, max_g_true=10, rho=-0.08):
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
    m.setdefault("actual_score", None)
    if "popular_details" not in m or not isinstance(m.get("popular_details"), dict):
        m["popular_details"] = {s: None for s in pops}

    need_dc = (
        not m.get("prob_matrix")
        or not m.get("market_probs")
        or not m.get("pts_dist")
    )
    if need_dc:
        dc = _build_dc_matrix(xg_h, xg_a, max_g_true=10, rho=-0.08)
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
                "over_2_5": round(float(sum(dc[h, a] for h in range(11) for a in range(11) if h + a > 2)) * 100, 1),
                "btts": round(float(sum(dc[h, a] for h in range(1, 11) for a in range(1, 11))) * 100, 1),
                "cs_home": round(float(sum(dc[h, 0] for h in range(11))) * 100, 1),
                "cs_away": round(float(sum(dc[0, a] for a in range(11))) * 100, 1),
            }
        if not m.get("pts_dist"):
            pts_dist = {}
            for hp in range(7):
                for ap in range(7):
                    key = f"{hp}-{ap}"
                    is_pop = key in pops
                    buckets = {str(k): 0.0 for k in POINT_TIERS}
                    for ht in range(11):
                        for at in range(11):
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

    return m


@st.cache_data(ttl=60)
def fetch_manifest():
    try:
        r = requests.get(f"{API_BASE}/predictor_manifest", timeout=5)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return None


@st.cache_data(ttl=60)
def fetch_predictor_data(tour, md):
    try:
        r = requests.get(f"{API_BASE}/predictor/{tour.lower()}/{md}", timeout=5)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    try:
        r = requests.get(f"{API_BASE}/predictor_{tour.lower()}", timeout=5)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return None


manifest = fetch_manifest()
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
            r = requests.get(f"{API_BASE}/predictor_{t.lower()}", timeout=3)
            if r.status_code == 200:
                available_tournaments.append(t)
                tournaments_meta[t] = {"matchdays": [1], "current_matchday": 1}
        except Exception:
            pass

if not available_tournaments:
    st.warning("Немає даних Predictor. Перевірте доступність API бекенду.")
    st.stop()

col_tour, col_md, col_spacer = st.columns([1.4, 1.8, 5.8])
with col_tour:
    selected_tournament = st.selectbox("Турнір", available_tournaments, label_visibility="collapsed")

tour_info = tournaments_meta.get(selected_tournament, {})
available_matchdays = tour_info.get("matchdays", [1])
current_md = tour_info.get("current_matchday", available_matchdays[-1] if available_matchdays else 1)
default_md_idx = available_matchdays.index(current_md) if current_md in available_matchdays else (len(available_matchdays) - 1)

with col_md:
    selected_md = st.selectbox(
        "Тур",
        available_matchdays,
        index=default_md_idx,
        format_func=lambda md: f"MD {md} (Поточний)" if md == current_md else f"MD {md}",
        key=f"md_selector_{selected_tournament}_{current_md}",
        label_visibility="collapsed",
    )

raw_data = fetch_predictor_data(selected_tournament, selected_md)
if not raw_data or not raw_data.get("matches"):
    st.warning(f"Немає даних для {selected_tournament} MD {selected_md}.")
    st.stop()

enriched_matches = [ensure_enriched_match(m) for m in raw_data.get("matches", [])]
payload = {
    "tournament": raw_data.get("tournament", selected_tournament),
    "matchday": raw_data.get("matchday", selected_md),
    "last_updated": raw_data.get("last_updated", "Unknown"),
    "matches": enriched_matches,
}
payload_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<style>
  :root {
    --bg: #0e1117;
    --card: #161b26;
    --card-2: #1c2333;
    --border: rgba(148, 163, 184, 0.22);
    --text: #f1f5f9;
    --muted: #94a3b8;
    --primary: #38bdf8;
    --primary-fg: #082f49;
    --gold: #f59e0b;
    --green: #10b981;
    --red: #f43f5e;
    --purple: #c084fc;
    --shadow: 0 4px 14px rgba(0, 0, 0, 0.22);
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    background: transparent;
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    font-size: 14px;
    line-height: 1.4;
    overflow-x: hidden;
  }
  .tabular { font-variant-numeric: tabular-nums; }
  .app-shell {
    width: 100%;
    max-width: 100%;
    padding: 2px 2px 12px 2px;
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
    padding: 10px 12px;
    border-radius: 10px;
    background: var(--card);
    border: 1px solid var(--border);
    min-width: 0;
  }
  .kpi-label { font-size: 12px; color: var(--muted); margin-bottom: 3px; }
  .kpi-val { font-size: 20px; font-weight: 800; line-height: 1.15; }
  .kpi-sub { font-size: 12px; color: var(--muted); margin-top: 2px; }

  /* Backtest Banner */
  .backtest-bar {
    padding: 10px 14px;
    border-radius: 10px;
    background: linear-gradient(90deg, rgba(16, 185, 129, 0.12), rgba(56, 189, 248, 0.10));
    border: 1px solid rgba(16, 185, 129, 0.35);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    font-size: 13px;
  }
  .bt-pills { display: flex; flex-wrap: wrap; gap: 8px; }
  .bt-pill {
    padding: 4px 10px;
    border-radius: 999px;
    background: var(--card);
    border: 1px solid var(--border);
    font-weight: 600;
    font-size: 12.5px;
  }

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
    padding: 12px 14px;
    border-radius: 12px;
    background: var(--card);
    border: 2px solid var(--border);
    cursor: pointer;
    transition: transform 0.12s ease, border-color 0.15s ease;
    min-width: 0;
    text-align: left;
  }
  .booster-card:hover { transform: translateY(-1px); }
  .booster-card.rank-0 { border-color: rgba(250, 204, 21, 0.85); }
  .booster-card.rank-1 { border-color: rgba(148, 163, 184, 0.65); }
  .booster-card.rank-2 { border-color: rgba(217, 119, 6, 0.70); }
  .booster-card.selected { box-shadow: 0 0 0 2px var(--primary); }
  .booster-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    font-size: 12.5px;
    font-weight: 700;
    margin-bottom: 6px;
  }
  .booster-mid {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 8px;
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
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    padding-top: 8px;
    border-top: 1px solid var(--border);
    font-size: 12px;
    color: var(--muted);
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
    background: rgba(16, 185, 129, 0.16);
    color: var(--green);
    border: 1px solid rgba(16, 185, 129, 0.35);
  }
  .badge-pop {
    background: var(--card-2);
    color: var(--gold);
    border: 1px solid var(--border);
  }
  .badge-sev {
    background: rgba(56, 189, 248, 0.16);
    color: var(--primary);
    border: 1px solid rgba(56, 189, 248, 0.35);
  }
  .badge-fact {
    background: rgba(16, 185, 129, 0.20);
    color: var(--green);
    border: 1px solid rgba(16, 185, 129, 0.45);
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
    text-align: left;
  }
  .cs-table th { color: var(--muted); font-weight: 700; }
  .cs-table tr:hover td { background: var(--card-2); cursor: pointer; }

  /* Master-Detail Workbench */
  .workbench {
    display: grid;
    grid-template-columns: minmax(290px, 34%) minmax(0, 1fr);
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
  .hero-title { font-size: 17px; font-weight: 800; line-height: 1.2; }
  .hero-sub { font-size: 12.5px; color: var(--muted); margin-top: 2px; }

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

  /* 4 Strategy Pick Cards */
  .picks-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 8px;
  }
  .pick-card {
    padding: 9px 10px;
    border-radius: 10px;
    background: var(--card-2);
    border: 1px solid var(--border);
    text-align: left;
    cursor: pointer;
    display: flex;
    flex-direction: column;
    gap: 3px;
    transition: border-color 0.14s ease;
    min-width: 0;
  }
  .pick-card:hover { border-color: var(--primary); }
  .pick-card.selected {
    border: 2px solid var(--primary);
    box-shadow: inset 0 0 0 1px rgba(56, 189, 248, 0.25);
  }
  .pick-card.opt-smart { border-top: 3px solid var(--primary); }
  .pick-card.opt-ev { border-top: 3px solid var(--gold); }
  .pick-card.opt-safe { border-top: 3px solid var(--green); }
  .pick-card.opt-diff { border-top: 3px solid var(--purple); }
  .pick-label { font-size: 12px; font-weight: 700; color: var(--muted); }
  .pick-score-row { display: flex; align-items: baseline; justify-content: space-between; gap: 4px; }
  .pick-score { font-size: 19px; font-weight: 900; }
  .pick-stats { font-size: 12px; color: var(--muted); }

  /* Matrix */
  .matrix-controls {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 12px;
    color: var(--muted);
  }
  .matrix-scroll {
    width: 100%;
    overflow-x: auto;
    border-radius: 10px;
    border: 1px solid var(--border);
  }
  table.heatmap {
    width: 100%;
    border-collapse: collapse;
    text-align: center;
    table-layout: fixed;
    min-width: 440px;
  }
  table.heatmap.compact-5x5 {
    min-width: 0;
  }
  table.heatmap th, table.heatmap td {
    border: 1px solid var(--border);
    padding: 5px 3px;
    vertical-align: middle;
  }
  table.heatmap th {
    background: var(--card-2);
    color: var(--text);
    font-weight: 800;
    font-size: 12.5px;
  }
  table.heatmap td {
    cursor: pointer;
    position: relative;
    transition: transform 0.1s ease;
  }
  table.heatmap td:hover {
    z-index: 2;
    outline: 2px solid rgba(255, 255, 255, 0.55);
  }
  table.heatmap td.cell-optimal {
    box-shadow: inset 0 0 0 2.5px #facc15;
  }
  table.heatmap td.cell-selected {
    box-shadow: inset 0 0 0 3px #38bdf8, 0 0 0 1px #38bdf8;
    z-index: 3;
  }
  table.heatmap td.cell-dim { opacity: 0.28; filter: grayscale(75%); }
  .cell-main { font-size: 13.5px; font-weight: 900; line-height: 1.1; }
  .cell-sev {
    display: inline-block;
    margin-top: 2px;
    padding: 1px 5px;
    border-radius: 4px;
    background: rgba(15, 23, 42, 0.72);
    color: #38bdf8;
    font-weight: 700;
    font-size: 12px;
    line-height: 1.1;
  }
  .cell-sub {
    margin-top: 2px;
    font-size: 12px;
    line-height: 1.15;
    opacity: 0.92;
  }
  .cell-tag-actual {
    display: inline-block;
    margin-top: 2px;
    padding: 0 4px;
    border-radius: 3px;
    background: var(--green);
    color: #052e16;
    font-size: 12px;
    font-weight: 900;
  }
  .pop-underline { text-decoration: underline; text-decoration-color: #fbbf24; }

  /* Points Distribution Inspector */
  .inspector-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }
  .inspector-title {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    font-size: 16px;
    font-weight: 800;
  }
  .inspector-kpis {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    font-size: 13px;
  }
  .pts-stack {
    height: 14px;
    border-radius: 999px;
    overflow: hidden;
    background: var(--card-2);
    display: flex;
  }
  .tiers-grid {
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 8px;
  }
  .tier-card {
    padding: 8px 8px;
    border-radius: 10px;
    background: var(--card-2);
    border: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 3px;
    min-width: 0;
  }
  .tier-card.tier-zero-prob { opacity: 0.42; }
  .tier-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 4px;
    font-size: 12.5px;
    font-weight: 800;
  }
  .tier-dot {
    width: 9px;
    height: 9px;
    border-radius: 999px;
    display: inline-block;
    flex-shrink: 0;
  }
  .tier-pct { font-size: 17px; font-weight: 900; line-height: 1.1; }
  .tier-desc { font-size: 12px; color: var(--muted); line-height: 1.25; }
  .tier-ev { font-size: 12px; font-weight: 700; color: var(--primary); margin-top: auto; padding-top: 2px; }

  /* Crowd Panel */
  .crowd-bars {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }
  .crowd-row {
    padding: 8px 10px;
    border-radius: 8px;
    background: var(--card-2);
    border: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: 12.5px;
  }
  .crowd-bar-bg {
    height: 6px;
    border-radius: 999px;
    background: rgba(148, 163, 184, 0.2);
    overflow: hidden;
  }

  /* Responsive Breakpoints */
  @media (max-width: 1120px) {
    .workbench { grid-template-columns: minmax(250px, 37%) minmax(0, 1fr); }
    .picks-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .tiers-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }

  @media (max-width: 760px) {
    .mobile-only { display: inline-flex; }
    .toolbar-filters.collapsed-mobile { display: none; }
    .booster-grid { grid-template-columns: 1fr; }
    .guide-body { grid-template-columns: 1fr; }
    .workbench { grid-template-columns: 1fr; }
    .master-list.swipe-mode {
      flex-direction: row;
      overflow-x: auto;
      scroll-snap-type: x mandatory;
      padding-bottom: 6px;
      gap: 8px;
    }
    .master-list.swipe-mode .match-item {
      flex: 0 0 238px;
      scroll-snap-align: start;
    }
    .tiers-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .crowd-bars { grid-template-columns: 1fr; }
    .crest-wrap-lg { width: 32px; height: 32px; }
    .hero-title { font-size: 15.5px; }
    table.heatmap td { padding: 4px 2px; }
    .cell-main { font-size: 12.5px; }
  }
</style>
</head>
<body>
  <div id="app" class="app-shell"></div>

  <script>
    const DATA = __PAYLOAD_JSON__;
    const MATCHES = DATA.matches || [];

    const PALETTE = [
      [15, 23, 42],
      [30, 58, 138],
      [2, 132, 199],
      [13, 148, 136],
      [16, 185, 129],
      [245, 158, 11]
    ];

    const TIER_META = [
      { pts: 15, color: "#f59e0b", label: "Точний + Underdog +5", desc: "Точний рахунок поза топом натовпу" },
      { pts: 10, color: "#eab308", label: "Точний (Popular)", desc: "Точний рахунок з топу натовпу (без +5)" },
      { pts: 6,  color: "#10b981", label: "Результат + різниця", desc: "Вірний П1/Х/П2 і різниця голів" },
      { pts: 5,  color: "#06b6d4", label: "Результат + голи", desc: "Вірний результат і голи 1 команди" },
      { pts: 3,  color: "#3b82f6", label: "Лише результат", desc: "Вгадано переможця або нічию" },
      { pts: 2,  color: "#8b5cf6", label: "Тільки голи 1 ком.", desc: "Без результату, але точні голи однієї" },
      { pts: 0,  color: "#f43f5e", label: "Нуль очок", desc: "Ні результат, ні голи команд не зійшлися" }
    ];

    const state = {
      strategy: "smart",         // smart (default) | ev
      colorBy: "smart",          // smart (default) | ev | prob
      cellMode: "sev_ev_pr",     // sev_ev_pr | sev_pr | ev_pr | sev_only | prob_only
      maxRisk: 45,
      sortBy: "time",            // time | sev | booster
      activeMatchIdx: 0,
      selectedCell: null,
      matrix7x7: window.innerWidth >= 640,
      userToggledGrid: false,
      boosterPreview2x: false,
      filtersOpen: false,
      showCheatSheet: false,
      swipeAllOpen: false,
      copied: false
    };

    // ======================== THEME & AUTO-HEIGHT SYNC ========================
    function parseRgb(str) {
      const m = String(str || "").match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
      return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null;
    }

    function syncThemeFromParent() {
      try {
        const doc = window.parent.document;
        const appRoot = doc.querySelector('[data-testid="stAppViewContainer"]') || doc.body;
        const cs = window.parent.getComputedStyle(appRoot);
        const bgRgb = parseRgb(cs.backgroundColor);
        const textRgb = parseRgb(cs.color);
        if (bgRgb) {
          const lum = (0.299 * bgRgb[0] + 0.587 * bgRgb[1] + 0.114 * bgRgb[2]) / 255;
          const isLight = lum > 0.55;
          const r = document.documentElement.style;
          if (isLight) {
            r.setProperty("--bg", "#ffffff");
            r.setProperty("--card", "#f8fafc");
            r.setProperty("--card-2", "#f1f5f9");
            r.setProperty("--border", "rgba(15, 23, 42, 0.14)");
            r.setProperty("--text", textRgb ? `rgb(${textRgb.join(",")})` : "#0f172a");
            r.setProperty("--muted", "#475569");
            r.setProperty("--primary", "#0284c7");
            r.setProperty("--primary-fg", "#ffffff");
            r.setProperty("--gold", "#b45309");
            r.setProperty("--green", "#047857");
            r.setProperty("--red", "#be123c");
            r.setProperty("--purple", "#7e22ce");
            r.setProperty("--shadow", "0 2px 10px rgba(15, 23, 42, 0.06)");
          } else {
            r.setProperty("--bg", "#0e1117");
            r.setProperty("--card", "#161b26");
            r.setProperty("--card-2", "#1e2636");
            r.setProperty("--border", "rgba(148, 163, 184, 0.22)");
            r.setProperty("--text", textRgb ? `rgb(${textRgb.join(",")})` : "#f1f5f9");
            r.setProperty("--muted", "#94a3b8");
            r.setProperty("--primary", "#38bdf8");
            r.setProperty("--primary-fg", "#082f49");
            r.setProperty("--gold", "#fbbf24");
            r.setProperty("--green", "#10b981");
            r.setProperty("--red", "#fb7185");
            r.setProperty("--purple", "#c084fc");
            r.setProperty("--shadow", "0 4px 14px rgba(0, 0, 0, 0.25)");
          }
        }
      } catch (_) {}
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
    function calcSmartEV(ev, prob, risk) {
      const safety = Math.max(0, (100 - risk) / 100);
      return ev * Math.pow(safety, 1.0) * Math.pow(1 + prob / 100, 1.25);
    }

    function calcCapScore(ev, prob, risk) {
      const safety = Math.max(0, (100 - risk) / 100);
      return ev * Math.pow(safety, 1.0) * Math.pow(1 + prob / 100, 0.75);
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

    function formatKyivTime(match) {
      const raw = match.start_at || match.match_date || "";
      if (!raw) return "—";
      try {
        const d = new Date(raw.includes("T") ? raw : raw.replace(" ", "T") + "Z");
        if (isNaN(d.getTime())) return raw.slice(0, 16);
        const parts = new Intl.DateTimeFormat("uk-UA", {
          timeZone: "Europe/Kyiv",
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
      const pops = new Set(m.popular_scores || []);
      const popDetails = m.popular_details || {};
      const keys = Object.keys(evM);
      const smartM = {};
      keys.forEach(k => {
        smartM[k] = calcSmartEV(evM[k] || 0, prM[k] || 0, rkM[k] ?? 50);
      });

      const isSmart = state.strategy === "smart";
      const visible = keys.filter(k => (rkM[k] ?? 100) <= state.maxRisk);
      const pool = visible.length ? visible : keys;

      const optSmart = keys.reduce((a, b) => smartM[b] > smartM[a] ? b : a);
      const optEV = keys.reduce((a, b) => (evM[b] || 0) > (evM[a] || 0) ? b : a);
      const bestVisible = pool.reduce((a, b) => (isSmart ? smartM[b] > smartM[a] : (evM[b] || 0) > (evM[a] || 0)) ? b : a);

      const safePool = keys.filter(k => k !== bestVisible);
      const safe = (safePool.length ? safePool : keys).reduce((a, b) => (rkM[b] ?? 100) < (rkM[a] ?? 100) ? b : a);

      const diffPool = keys.filter(k => !pops.has(k) && k !== bestVisible && k !== safe);
      const diff = (diffPool.length ? diffPool : keys).reduce((a, b) => (isSmart ? smartM[b] > smartM[a] : (evM[b] || 0) > (evM[a] || 0)) ? b : a);

      const topCrowd = Object.entries(popDetails)
        .sort((a, b) => (b[1] || 0) - (a[1] || 0))[0]?.[0] || (m.popular_scores || [])[0] || optEV;

      // Booster candidate uses active strategy's bestVisible pick
      const bKey = bestVisible;
      const capScore = calcCapScore(evM[bKey] || 0, prM[bKey] || 0, rkM[bKey] ?? 50);

      return {
        smartM, pops, popDetails, optSmart, optEV, bestVisible, safe, diff, topCrowd, capScore
      };
    }

    const ANALYZED_CACHE = new Map();
    function getAnalyzed() {
      return MATCHES.map((m, idx) => ({ idx, m, a: analyzeMatch(m) }));
    }

    function crestHTML(url, shortCode, large = false) {
      const cls = large ? "crest-wrap-lg" : "crest-wrap";
      const fb = `<svg viewBox="0 0 32 34" style="width:100%;height:100%"><path d="M16 2 L29 6 V17 C29 24 23 30 16 32 C9 30 3 24 3 17 V6 Z" fill="#1e293b" stroke="#38bdf8" stroke-width="2"/><text x="16" y="21" text-anchor="middle" font-size="11" font-weight="800" fill="#f8fafc">${shortCode.slice(0, 3)}</text></svg>`;
      if (!url) return `<span class="${cls}">${fb}</span>`;
      return `<span class="${cls}"><img class="crest-img" src="${url}" alt="${shortCode}" onerror="this.style.display='none';this.nextElementSibling.style.display='block';" /><span style="display:none;width:100%;height:100%;">${fb}</span></span>`;
    }

    function heatColor(val, minV, maxV) {
      const t = maxV === minV ? 0.5 : Math.max(0, Math.min(1, (val - minV) / (maxV - minV)));
      const pos = t * (PALETTE.length - 1);
      const i = Math.min(PALETTE.length - 2, Math.floor(pos));
      const f = pos - i;
      const r = Math.round(PALETTE[i][0] + (PALETTE[i + 1][0] - PALETTE[i][0]) * f);
      const g = Math.round(PALETTE[i][1] + (PALETTE[i + 1][1] - PALETTE[i][1]) * f);
      const b = Math.round(PALETTE[i][2] + (PALETTE[i + 1][2] - PALETTE[i][2]) * f);
      return `rgba(${r}, ${g}, ${b}, 0.62)`;
    }

    function crowdBadgeHTML(m, a, scoreKey) {
      if (a.pops.has(scoreKey)) {
        const pct = a.popDetails[scoreKey];
        return `<span class="badge badge-pop">👥 Натовп ${pct != null ? pct + "%" : "(Popular)"}</span>`;
      }
      return `<span class="badge badge-underdog">✨ +5 Underdog</span>`;
    }

    // ======================== RENDER FUNCTIONS ========================
    function renderMatrix(m, a, selectedKey) {
      const maxG = state.matrix7x7 ? 6 : 4;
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
          const colorVal = state.colorBy === "ev" ? ev : state.colorBy === "prob" ? prob : sev;
          const bg = heatColor(colorVal, minV, maxV);

          const classes = [];
          if (risk != null && risk > state.maxRisk) classes.push("cell-dim");
          if (key === a.bestVisible) classes.push("cell-optimal");
          if (key === selectedKey) classes.push("cell-selected");

          let inner = "";
          if (state.cellMode === "sev_ev_pr") {
            inner = `
              <div class="cell-sev">S ${sev.toFixed(2)}</div>
              <div class="cell-main ${isPop ? "pop-underline" : ""}">${ev.toFixed(2)}</div>
              <div class="cell-sub"><b>${prob.toFixed(1)}%</b> · R${risk != null ? Math.round(risk) : "?"}</div>
            `;
          } else if (state.cellMode === "sev_pr") {
            inner = `
              <div class="cell-main ${isPop ? "pop-underline" : ""}" style="color:#7dd3fc;">${sev.toFixed(2)}</div>
              <div class="cell-sub">P ${prob.toFixed(1)}% · R${risk != null ? Math.round(risk) : "?"}</div>
            `;
          } else if (state.cellMode === "ev_pr") {
            inner = `
              <div class="cell-main ${isPop ? "pop-underline" : ""}">${ev.toFixed(2)}</div>
              <div class="cell-sub">P ${prob.toFixed(1)}% · R${risk != null ? Math.round(risk) : "?"}</div>
            `;
          } else if (state.cellMode === "sev_only") {
            inner = `
              <div class="cell-main ${isPop ? "pop-underline" : ""}" style="color:#7dd3fc;">${sev.toFixed(2)}</div>
              <div class="cell-sub">EV ${ev.toFixed(2)}</div>
            `;
          } else {
            inner = `
              <div class="cell-main ${isPop ? "pop-underline" : ""}">${prob.toFixed(1)}%</div>
              <div class="cell-sub">S ${sev.toFixed(2)}</div>
            `;
          }
          if (m.actual_score === key) {
            inner += `<div class="cell-tag-actual">ФАКТ</div>`;
          } else if (isPop && popPct != null && state.cellMode !== "prob_only") {
            inner += `<div style="font-size:12px;color:#fcd34d;font-weight:700;line-height:1.1;">👥${popPct}%</div>`;
          }

          rowsHtml += `<td class="${classes.join(" ")}" style="background:${bg};" data-cell="${key}" title="${m.home_short} ${key} ${m.away_short}: Smart EV ${sev.toFixed(2)}, EV ${ev.toFixed(2)}, P ${prob.toFixed(1)}%, R ${risk}%">${inner}</td>`;
        }
        rowsHtml += `</tr>`;
      }

      return `
        <div>
          <div class="matrix-controls" style="margin-bottom:6px;">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <span>Сітка: <b style="color:var(--text)">${maxG + 1}×${maxG + 1}</b> (0–${maxG} голів)</span>
              <button type="button" id="btn-grid-size" class="sort-btn">${state.matrix7x7 ? "Компакт 5×5" : "Повна 7×7"}</button>
            </div>
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
              <span><span style="display:inline-block;width:10px;height:10px;border:2px solid #facc15;vertical-align:middle;"></span> Топ вибір</span>
              <span><span style="display:inline-block;width:10px;height:10px;border:2px solid #38bdf8;vertical-align:middle;"></span> Обрано</span>
              <span><u>Підкреслено</u> = Натовп</span>
            </div>
          </div>
          <div class="matrix-scroll">
            <table class="heatmap ${state.matrix7x7 ? "" : "compact-5x5"}">
              <thead>
                <tr>
                  <th>${m.away_short} \\ ${m.home_short}</th>
                  ${Array.from({ length: maxG + 1 }, (_, h) => `<th>${h}</th>`).join("")}
                </tr>
              </thead>
              <tbody>${rowsHtml}</tbody>
            </table>
          </div>
        </div>
      `;
    }

    function render() {
      const items = getAnalyzed();
      if (!items.length) return;

      // Top 3 Boosters (ranked by calcCapScore on bestVisible pick)
      const boosterRanking = [...items]
        .sort((x, y) => y.a.capScore - x.a.capScore);
      const boosterRankMap = new Map();
      boosterRanking.slice(0, 3).forEach((it, rankIdx) => boosterRankMap.set(it.idx, rankIdx));

      // Sort Master List
      const sortedMaster = [...items];
      if (state.sortBy === "sev") {
        sortedMaster.sort((x, y) => (y.a.smartM[y.a.bestVisible] || 0) - (x.a.smartM[x.a.bestVisible] || 0));
      } else if (state.sortBy === "booster") {
        sortedMaster.sort((x, y) => y.a.capScore - x.a.capScore);
      } else {
        sortedMaster.sort((x, y) => String(x.m.start_at || "").localeCompare(String(y.m.start_at || "")) || x.idx - y.idx);
      }

      if (state.activeMatchIdx >= items.length) state.activeMatchIdx = 0;
      const activeItem = items[state.activeMatchIdx];
      const am = activeItem.m;
      const aa = activeItem.a;
      const cellKey = (state.selectedCell && am.ev_matrix[state.selectedCell] !== undefined)
        ? state.selectedCell
        : aa.bestVisible;

      // Tour KPI calculations (with Top-1 Booster 2x)
      const top1BoosterIdx = boosterRanking[0]?.idx ?? 0;
      let totalSev = 0, totalEv = 0, sumSafety = 0, underdogCnt = 0;
      let finCnt = 0, actSmart = 0, actEv = 0, actCrowd = 0;

      // Booster IDs per strategy for fair Backtest comparison
      const bestBoosterSmartIdx = [...items].sort((x, y) =>
        calcCapScore(y.m.ev_matrix[y.a.optSmart] || 0, y.m.prob_matrix[y.a.optSmart] || 0, y.m.risk_matrix[y.a.optSmart] ?? 50) -
        calcCapScore(x.m.ev_matrix[x.a.optSmart] || 0, x.m.prob_matrix[x.a.optSmart] || 0, x.m.risk_matrix[x.a.optSmart] ?? 50)
      )[0]?.idx ?? 0;
      const bestBoosterEvIdx = [...items].sort((x, y) =>
        calcCapScore(y.m.ev_matrix[y.a.optEV] || 0, y.m.prob_matrix[y.a.optEV] || 0, y.m.risk_matrix[y.a.optEV] ?? 50) -
        calcCapScore(x.m.ev_matrix[x.a.optEV] || 0, x.m.prob_matrix[x.a.optEV] || 0, x.m.risk_matrix[x.a.optEV] ?? 50)
      )[0]?.idx ?? 0;

      items.forEach(({ idx, m, a }) => {
        const k = a.bestVisible;
        const mult = idx === top1BoosterIdx ? 2 : 1;
        totalSev += (a.smartM[k] || 0) * mult;
        totalEv += (m.ev_matrix[k] || 0) * mult;
        sumSafety += 100 - (m.risk_matrix[k] ?? 50);
        if (!a.pops.has(k)) underdogCnt += 1;

        if (m.actual_score) {
          finCnt += 1;
          actSmart += (scoreActualPoints(a.optSmart, m.actual_score, a.pops) || 0) * (idx === bestBoosterSmartIdx ? 2 : 1);
          actEv += (scoreActualPoints(a.optEV, m.actual_score, a.pops) || 0) * (idx === bestBoosterEvIdx ? 2 : 1);
          actCrowd += (scoreActualPoints(a.topCrowd, m.actual_score, a.pops) || 0) * (idx === top1BoosterIdx ? 2 : 1);
        }
      });
      const avgSafety = (sumSafety / items.length).toFixed(1);

      // Selected Scoreline Breakdown ({0, 2, 3, 5, 6, 10, 15})
      const dist = (am.pts_dist && am.pts_dist[cellKey]) || {"0": 0, "2": 0, "3": 0, "5": 0, "6": 0, "10": 0, "15": 0};
      const multView = state.boosterPreview2x ? 2 : 1;
      const cEv = (am.ev_matrix[cellKey] || 0) * multView;
      const cSev = (aa.smartM[cellKey] || 0) * multView;
      const cProb = am.prob_matrix[cellKey] || 0;
      const cRisk = am.risk_matrix[cellKey] ?? 0;
      const cSafety = +(100 - cRisk).toFixed(1);
      const actualPtsForCell = am.actual_score ? scoreActualPoints(cellKey, am.actual_score, aa.pops) : null;

      // Market probs for selected match
      const mp = am.market_probs || { home_win: 0, draw: 0, away_win: 0, over_2_5: 0, btts: 0, cs_home: 0, cs_away: 0 };

      // Crowd list for selected match
      const crowdEntries = Object.entries(aa.popDetails).sort((x, y) => (y[1] || 0) - (x[1] || 0));

      const app = document.getElementById("app");
      app.innerHTML = `
        <!-- Toolbar -->
        <section class="card toolbar">
          <div class="toolbar-top">
            <div class="toolbar-left">
              <select id="sel-strategy" class="sel" title="Основна стратегія відбору">
                <option value="smart" ${state.strategy === "smart" ? "selected" : ""}>🧠 Збалансована (Smart EV)</option>
                <option value="ev" ${state.strategy === "ev" ? "selected" : ""}>🎯 Класична (Max EV)</option>
              </select>
              <button type="button" id="btn-cheatsheet" class="btn ${state.showCheatSheet ? "active" : ""}">📄 Шпаргалка туру</button>
              <button type="button" id="btn-copy" class="btn">${state.copied ? "✅ Скопійовано!" : "📋 Копіювати прогнози"}</button>
            </div>
            <div class="toolbar-right">
              <span style="font-size:12px;color:var(--muted);">Оновлено: <b style="color:var(--text)">${DATA.last_updated}</b></span>
              <button type="button" id="btn-filters" class="btn mobile-only ${state.filtersOpen ? "active" : ""}">⚙️ Фільтри</button>
            </div>
          </div>

          <div class="toolbar-filters ${state.filtersOpen ? "" : "collapsed-mobile"}">
            <div class="filter-group">
              <label class="filter-label">
                Колір матриці:
                <select id="sel-color" class="sel">
                  <option value="smart" ${state.colorBy === "smart" ? "selected" : ""}>Smart EV (S-EV)</option>
                  <option value="ev" ${state.colorBy === "ev" ? "selected" : ""}>Класичний EV</option>
                  <option value="prob" ${state.colorBy === "prob" ? "selected" : ""}>Ймовірність (P%)</option>
                </select>
              </label>

              <label class="filter-label">
                Клітинки:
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
              Макс. ризик 0 очок (R): <b style="color:var(--text)">${state.maxRisk}%</b>
              <input id="rng-risk" type="range" min="15" max="100" step="5" value="${state.maxRisk}" style="accent-color:var(--primary);width:120px;" />
            </label>
          </div>
        </section>

        <!-- Tour KPI Strip -->
        <section class="kpi-grid tabular">
          <div class="kpi-card">
            <div class="kpi-label">Сумарний Smart EV (з 2×)</div>
            <div class="kpi-val" style="color:var(--primary);">${totalSev.toFixed(2)}</div>
            <div class="kpi-sub">Пріоритетний індекс туру</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Очікувані очки EV (з 2×)</div>
            <div class="kpi-val" style="color:var(--green);">${totalEv.toFixed(2)} оч.</div>
            <div class="kpi-sub">Топ 2×: ${boosterRanking[0]?.m.home_short}–${boosterRanking[0]?.m.away_short} (${boosterRanking[0]?.a.bestVisible})</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Середня надійність (100−R)</div>
            <div class="kpi-val">${avgSafety}%</div>
            <div class="kpi-sub">Середній ризик нуля ${(100 - avgSafety).toFixed(1)}%</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Матчів із +5 Underdog</div>
            <div class="kpi-val" style="color:var(--gold);">${underdogCnt} / ${items.length}</div>
            <div class="kpi-sub">Поза топ-вибором натовпу</div>
          </div>
        </section>

        ${finCnt > 0 ? `
          <section class="backtest-bar tabular">
            <div><b>✅ Факт / Backtest (${finCnt}/${items.length} завершено, з урахуванням 2×):</b></div>
            <div class="bt-pills">
              <span class="bt-pill" style="border-color:var(--primary);">🧠 Smart EV: <b style="color:var(--green);">${actSmart} оч.</b></span>
              <span class="bt-pill">🎯 Max EV: <b>${actEv} оч.</b></span>
              <span class="bt-pill">👥 Натовп UEFA: <b>${actCrowd} оч.</b></span>
            </div>
          </section>
        ` : ""}

        ${state.showCheatSheet ? `
          <section class="card cheatsheet-wrap">
            <div class="section-head">
              <div class="section-title">📄 Шпаргалка туру — всі ${items.length} матчів (клік відкриває матч)</div>
              <button type="button" id="btn-close-cs" class="sort-btn">Згорнути ✕</button>
            </div>
            <table class="cs-table tabular">
              <thead>
                <tr>
                  <th>Час (Kyiv)</th>
                  <th>Матч</th>
                  <th>xG</th>
                  <th>П1 / Х / П2</th>
                  <th>Прогноз (${state.strategy === "smart" ? "Smart" : "Max EV"})</th>
                  <th>S-EV</th>
                  <th>EV</th>
                  <th>P% / R%</th>
                  <th>Натовп / Бонус</th>
                  ${finCnt > 0 ? "<th>Факт</th>" : ""}
                </tr>
              </thead>
              <tbody>
                ${sortedMaster.map(({ idx, m, a }) => {
                  const k = a.bestVisible;
                  const actP = m.actual_score ? scoreActualPoints(k, m.actual_score, a.pops) : null;
                  return `
                    <tr data-pick-match="${idx}">
                      <td>${formatKyivTime(m)}</td>
                      <td><b>${m.home_team}</b> – <b>${m.away_team}</b></td>
                      <td>${Number(m.xg_home).toFixed(2)} – ${Number(m.xg_away).toFixed(2)}</td>
                      <td>${(m.market_probs?.home_win ?? 0)}% / ${(m.market_probs?.draw ?? 0)}% / ${(m.market_probs?.away_win ?? 0)}%</td>
                      <td><b style="color:var(--gold);font-size:14px;">${k}</b> ${boosterRankMap.has(idx) ? (["🥇","🥈","🥉"][boosterRankMap.get(idx)]) : ""}</td>
                      <td style="color:var(--primary);font-weight:800;">${(a.smartM[k] || 0).toFixed(2)}</td>
                      <td style="font-weight:700;">${(m.ev_matrix[k] || 0).toFixed(2)}</td>
                      <td>${m.prob_matrix[k]}% / ${m.risk_matrix[k]}%</td>
                      <td>${crowdBadgeHTML(m, a, k)}</td>
                      ${finCnt > 0 ? `<td>${m.actual_score ? `<span class="badge badge-fact">${m.actual_score} (+${actP})</span>` : "—"}</td>` : ""}
                    </tr>
                  `;
                }).join("")}
              </tbody>
            </table>
          </section>
        ` : ""}

        <!-- Top 3 Booster 2x Podium -->
        <section>
          <div class="section-head">
            <div class="section-title">🔥 Топ-3 кандидати на Booster 2× (натисніть для розбору)</div>
          </div>
          <div class="booster-grid tabular">
            ${boosterRanking.slice(0, 3).map((b, rankIdx) => {
              const medals = ["🥇 Top-1 Booster 2×", "🥈 Top-2 Booster 2×", "🥉 Top-3 Booster 2×"];
              const k = b.a.bestVisible;
              const sev = b.a.smartM[k] || 0;
              const ev = b.m.ev_matrix[k] || 0;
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
                    <span>EV <b style="color:var(--text)">${ev.toFixed(2)}</b> · P <b>${prob}%</b> · Над. <b style="color:var(--green)">${(100 - risk).toFixed(1)}%</b></span>
                    ${crowdBadgeHTML(b.m, b.a, k)}
                  </div>
                </button>
              `;
            }).join("")}
          </div>
        </section>

        <!-- Formula & Scoring Guide -->
        <details class="guide-box">
          <summary>ℹ️ Як працює Smart EV, Booster 2× та шкала реальних очок (0, 2, 3, 5, 6, 10, 15)</summary>
          <div class="guide-body">
            <div>
              <b style="color:var(--text);">Smart EV &amp; Booster 2×:</b><br/>
              • <b>Smart EV</b> зважує очікувані очки (EV) на надійність <code>(100 − Risk)/100</code> та ймовірність точного рахунку <code>(1 + Prob/100)^1.25</code>, зменшуючи просадки через нульові матчі.<br/>
              • <b>Booster 2×</b> подвоює бали за один матч туру (від <code>0</code> до <code>30</code> очок), ранжується індексом <code>EV × Safety × (1 + Prob)^0.75</code>.
            </div>
            <div>
              <b style="color:var(--text);">Усі можливі бали за 1 матч (UEFA Predictor):</b><br/>
              • <b>+3</b> за вірний результат (П1 / Х / П2), <b>+2</b> за точні голи господарів, <b>+2</b> за точні голи гостей, <b>+3</b> за вірну різницю м'ячів, <b>+5</b> Underdog-бонус за точний непопулярний рахунок.<br/>
              • Єдині можливі суми: <b>0, 2, 3, 5, 6, 10, 15</b> (або подвоєні <b>0, 4, 6, 10, 12, 20, 30</b> із Booster 2×).
            </div>
          </div>
        </details>

        <!-- Variant C Master-Detail Workbench -->
        <section class="workbench">
          <!-- Left Master List -->
          <aside class="master-pane">
            <div class="master-head">
              <span class="section-title">Матчі туру (${items.length})</span>
              <div style="display:flex;gap:6px;align-items:center;">
                <div class="sort-pills">
                  <button type="button" class="sort-btn ${state.sortBy === "time" ? "active" : ""}" data-sort="time">🕒 Час</button>
                  <button type="button" class="sort-btn ${state.sortBy === "sev" ? "active" : ""}" data-sort="sev">🧠 S-EV</button>
                  <button type="button" class="sort-btn ${state.sortBy === "booster" ? "active" : ""}" data-sort="booster">⭐ 2×</button>
                </div>
                <button type="button" id="btn-swipe-toggle" class="sort-btn mobile-only">${state.swipeAllOpen ? "Стрічка ↔" : "Списком ▾"}</button>
              </div>
            </div>

            <div class="master-list ${state.swipeAllOpen ? "" : "swipe-mode"}">
              ${sortedMaster.map(({ idx, m, a }) => {
                const k = a.bestVisible;
                const sev = a.smartM[k] || 0;
                const ev = m.ev_matrix[k] || 0;
                const rk = m.risk_matrix[k] ?? 0;
                const isActive = idx === state.activeMatchIdx;
                const bRank = boosterRankMap.get(idx);
                const actPts = m.actual_score ? scoreActualPoints(k, m.actual_score, a.pops) : null;
                return `
                  <button type="button" class="match-item tabular ${isActive ? "active" : ""}" data-pick-match="${idx}">
                    <div class="mi-row1">
                      <div class="mi-teams">
                        ${crestHTML(m.home_logo, m.home_short)}
                        <span class="truncate">${m.home_team} – ${m.away_team}</span>
                        ${crestHTML(m.away_logo, m.away_short)}
                      </div>
                      <span class="mi-score">${k}</span>
                    </div>
                    <div class="mi-row2">
                      <span>${formatKyivTime(m)} · xG <b>${Number(m.xg_home).toFixed(2)}–${Number(m.xg_away).toFixed(2)}</b></span>
                      <span>${bRank != null ? (["🥇","🥈","🥉"][bRank] + " 2×") : ""} ${!a.pops.has(k) ? "<b style='color:var(--green)'>+5</b>" : ("👥" + (a.popDetails[k] ?? "") + "%")}</span>
                    </div>
                    <div class="mi-row2">
                      <span><b style="color:var(--primary)">S-EV ${sev.toFixed(2)}</b> · EV <b style="color:var(--text)">${ev.toFixed(2)}</b> · R${Math.round(rk)}%</span>
                      ${m.actual_score ? `<span class="badge badge-fact">${m.actual_score} (+${actPts})</span>` : ""}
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
                  <div>
                    <div class="hero-title">${am.home_team} (${Number(am.xg_home).toFixed(2)}) vs ${am.away_team} (${Number(am.xg_away).toFixed(2)})</div>
                    <div class="hero-sub">Старт: <b>${formatKyivTime(am)} Kyiv</b> · Сухий матч: ${am.home_short} <b>${mp.cs_home}%</b> / ${am.away_short} <b>${mp.cs_away}%</b></div>
                  </div>
                  ${crestHTML(am.away_logo, am.away_short, true)}
                </div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                  ${am.actual_score ? `<span class="badge badge-fact">✅ Факт матчу: ${am.actual_score}</span>` : ""}
                  ${crowdBadgeHTML(am, aa, cellKey)}
                </div>
              </div>

              <div>
                <div class="prob-bar">
                  <div style="width:${mp.home_win}%;background:#38bdf8;" title="П1 ${mp.home_win}%"></div>
                  <div style="width:${mp.draw}%;background:#94a3b8;" title="Нічия ${mp.draw}%"></div>
                  <div style="width:${mp.away_win}%;background:#f59e0b;" title="П2 ${mp.away_win}%"></div>
                </div>
                <div class="prob-meta">
                  <span>П1 (${am.home_short}) <b style="color:var(--text)">${mp.home_win}%</b> · Нічия <b style="color:var(--text)">${mp.draw}%</b> · П2 (${am.away_short}) <b style="color:var(--text)">${mp.away_win}%</b></span>
                  <span>ТБ 2.5 <b style="color:var(--text)">${mp.over_2_5}%</b> · Обидві заб'ють <b style="color:var(--text)">${mp.btts}%</b></span>
                </div>
              </div>

              <!-- 4 Clickable Strategy Pick Cards -->
              <div class="picks-grid">
                ${[
                  { cls: "opt-smart", label: "🧠 Smart EV (Топ)", key: aa.optSmart },
                  { cls: "opt-ev",    label: "🎯 Max EV", key: aa.optEV },
                  { cls: "opt-safe",  label: "🛡️ Safest Alt", key: aa.safe },
                  { cls: "opt-diff",  label: "⚡ Differential", key: aa.diff }
                ].map(card => {
                  const ck = card.key;
                  const sel = ck === cellKey ? "selected" : "";
                  return `
                    <button type="button" class="pick-card ${card.cls} ${sel}" data-cell="${ck}">
                      <div class="pick-label">${card.label}</div>
                      <div class="pick-score-row">
                        <span class="pick-score">${ck}</span>
                        <span style="font-size:12px;font-weight:800;color:var(--primary);">S-EV ${(aa.smartM[ck] || 0).toFixed(2)}</span>
                      </div>
                      <div class="pick-stats">EV ${(am.ev_matrix[ck] || 0).toFixed(2)} · P ${am.prob_matrix[ck]}% · R ${am.risk_matrix[ck]}%</div>
                    </button>
                  `;
                }).join("")}
              </div>

              <!-- Interactive Heatmap -->
              ${renderMatrix(am, aa, cellKey)}
            </div>

            <!-- Scoreline Points Breakdown Inspector ({0, 2, 3, 5, 6, 10, 15}) -->
            <div class="card detail-box">
              <div class="inspector-head">
                <div class="inspector-title">
                  <span>🔬 Розбір прогнозу</span>
                  <span style="padding:2px 10px;border-radius:8px;background:var(--card-2);border:1px solid var(--gold);color:var(--gold);font-size:20px;">${cellKey}</span>
                  ${actualPtsForCell !== null ? `<span class="badge badge-fact">За фактом ${am.actual_score}: +${actualPtsForCell * multView} оч.</span>` : ""}
                </div>
                <div style="display:flex;flex-wrap:wrap;align-items:center;gap:10px;">
                  <button type="button" id="btn-toggle-2x" class="btn ${state.boosterPreview2x ? "active" : ""}">⚡ Booster 2× (${state.boosterPreview2x ? "Увімкнено ×2" : "Вимкнено ×1"})</button>
                </div>
              </div>

              <div class="inspector-kpis">
                <span>Smart EV: <b style="color:var(--primary);">${cSev.toFixed(2)}</b></span>
                <span>Очікувані (EV): <b style="color:var(--green);">${cEv.toFixed(2)}</b></span>
                <span>Точний рахунок: <b>${cProb}%</b></span>
                <span>Надійність: <b style="color:var(--green);">${cSafety}%</b></span>
                <span>Ризик 0 очок: <b style="color:var(--red);">${cRisk}%</b></span>
              </div>

              <!-- Stacked 7-tier Bar -->
              <div>
                <div style="font-size:12px;color:var(--muted);margin-bottom:5px;">Ймовірність отримати кожну з реальних сум очок у цьому матчі (сума = 100%):</div>
                <div class="pts-stack">
                  ${TIER_META.map(t => {
                    const pct = dist[String(t.pts)] || 0;
                    if (pct <= 0) return "";
                    return `<div style="width:${pct}%;background:${t.color};" title="${t.pts * multView} очок: ${pct}%"></div>`;
                  }).join("")}
                </div>
              </div>

              <!-- 7 Tier Cards (15, 10, 6, 5, 3, 2, 0) -->
              <div class="tiers-grid">
                ${TIER_META.map(t => {
                  const pct = dist[String(t.pts)] || 0;
                  const shownPts = t.pts * multView;
                  const evContrib = (shownPts * (pct / 100));
                  return `
                    <div class="tier-card ${pct === 0 ? "tier-zero-prob" : ""}">
                      <div class="tier-top">
                        <span style="display:inline-flex;align-items:center;gap:5px;"><span class="tier-dot" style="background:${t.color};"></span>${shownPts} оч.</span>
                      </div>
                      <div class="tier-pct">${pct.toFixed(1)}%</div>
                      <div class="tier-desc">${t.label}</div>
                      <div class="tier-ev">${evContrib > 0 ? `+${evContrib.toFixed(2)} EV` : "0.00 EV"}</div>
                    </div>
                  `;
                }).join("")}
              </div>
            </div>

            <!-- UEFA Crowd vs Market -->
            <div class="card detail-box">
              <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;">
                <span style="font-size:13.5px;font-weight:800;">👥 Найпопулярніші прогнози натовпу UEFA vs Бонус +5</span>
                <span style="font-size:12px;color:var(--muted);">
                  ${aa.pops.has(cellKey)
                    ? `Обраний рахунок <b>${cellKey}</b> входить у топ натовпу — при влучанні буде <b>10 очок</b> (без +5)`
                    : `Обраний рахунок <b>${cellKey}</b> поза топом натовпу — при влучанні дає <b>15 очок</b> (+5 Underdog Bonus)`}
                </span>
              </div>
              <div class="crowd-bars">
                ${crowdEntries.length ? crowdEntries.map(([sc, pct]) => `
                  <div class="crowd-row">
                    <div style="display:flex;justify-content:space-between;align-items:center;">
                      <span>Рахунок <b>${sc}</b> ${sc === cellKey ? "(обрано)" : ""}</span>
                      <span style="color:var(--gold);font-weight:800;">${pct != null ? pct + "%" : "Top Pick"} · EV ${(am.ev_matrix[sc] || 0).toFixed(2)} · S-EV ${(aa.smartM[sc] || 0).toFixed(2)}</span>
                    </div>
                    <div class="crowd-bar-bg"><div style="width:${pct || 35}%;height:100%;background:var(--gold);border-radius:999px;"></div></div>
                  </div>
                `).join("") : `<div style="font-size:12.5px;color:var(--muted);">Дані популярності натовпу відсутні для цього матчу.</div>`}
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
      if (e.target.closest("#btn-grid-size")) {
        state.userToggledGrid = true;
        state.matrix7x7 = !state.matrix7x7;
        render();
        return;
      }
      if (e.target.closest("#btn-toggle-2x")) {
        state.boosterPreview2x = !state.boosterPreview2x;
        render();
        return;
      }
      if (e.target.closest("#btn-swipe-toggle")) {
        state.swipeAllOpen = !state.swipeAllOpen;
        render();
        return;
      }
      if (e.target.closest("#btn-copy")) {
        const items = getAnalyzed();
        const topB = [...items].sort((x, y) => y.a.capScore - x.a.capScore)[0];
        const lines = items.map(({ idx, m, a }) => {
          const k = a.bestVisible;
          const bTag = idx === topB.idx ? " [BOOSTER 2x]" : "";
          return `${m.home_team} vs ${m.away_team}: ${k} (S-EV ${(a.smartM[k] || 0).toFixed(2)}, EV ${(m.ev_matrix[k] || 0).toFixed(2)})${bTag}`;
        });
        const text = `${DATA.tournament} MD${DATA.matchday} (${state.strategy === "smart" ? "Smart EV" : "Max EV"}):\n` + lines.join("\n");
        if (navigator.clipboard) navigator.clipboard.writeText(text).catch(() => {});
        state.copied = true;
        render();
        setTimeout(() => { state.copied = false; render(); }, 1800);
      }
    });

    document.addEventListener("change", (e) => {
      if (e.target.id === "sel-strategy") {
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

    window.addEventListener("resize", () => {
      if (!state.userToggledGrid) {
        const should7x7 = window.innerWidth >= 640;
        if (should7x7 !== state.matrix7x7) {
          state.matrix7x7 = should7x7;
          render();
          return;
        }
      }
      updateFrameHeight();
    });

    syncThemeFromParent();
    try {
      const obs = new ResizeObserver(() => updateFrameHeight());
      obs.observe(document.getElementById("app"));
      const pObs = new MutationObserver(() => syncThemeFromParent());
      pObs.observe(window.parent.document.documentElement, { attributes: true, attributeFilter: ["class", "style"] });
      pObs.observe(window.parent.document.body, { attributes: true, attributeFilter: ["class", "style"] });
    } catch (_) {}

    render();
  </script>
</body>
</html>
"""

rendered_html = HTML_TEMPLATE.replace("__PAYLOAD_JSON__", payload_json)
components.html(rendered_html, height=1200, scrolling=False)
