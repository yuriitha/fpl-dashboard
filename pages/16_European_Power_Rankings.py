import ctypes
import gc
import html
import importlib as _importlib
import math
import os as _os
import sys as _sys

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="European Power Rankings",
    layout="wide",
    initial_sidebar_state="expanded",
)

_ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _ROOT_DIR not in _sys.path:
    _sys.path.insert(0, _ROOT_DIR)

import sidebar_icons as _sidebar_icons
from fpl_common import (
    API_BASE,
    api_get,
    format_ts_user,
    render_api_error,
    render_data_health_banner,
)

try:
    _si_mtime = _os.path.getmtime(_sidebar_icons.__file__)
except OSError:
    _si_mtime = None
if _si_mtime is not None and getattr(_sidebar_icons, "_LOADED_MTIME", None) != _si_mtime:
    _importlib.reload(_sidebar_icons)
_sidebar_icons.inject_sidebar_icons()

st.markdown("""
    <style>
        [data-testid="stHeaderActionElements"], a.header-anchor { display: none !important; }
        .block-container, [data-testid="stMainBlockContainer"] {
            padding-top: 2.8rem !important;
            padding-bottom: 1.2rem !important;
            padding-left: 1.5rem !important;
            padding-right: 1.5rem !important;
            max-width: 100% !important;
        }
        @media (max-width: 640px) {
            .block-container, [data-testid="stMainBlockContainer"] {
                padding-top: 3.4rem !important;
                padding-left: 0.5rem !important;
                padding-right: 0.5rem !important;
            }
        }
        .epr-kpi-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 0.75rem;
            margin: 0.4rem 0 1.0rem 0;
        }
        @media (max-width: 900px) {
            .epr-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }
        .epr-kpi {
            border: 1px solid rgba(128, 128, 128, 0.25);
            border-radius: 10px;
            padding: 0.65rem 0.9rem;
            background: rgba(128, 128, 128, 0.05);
        }
        .epr-kpi-lbl {
            font-size: 0.72rem;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            opacity: 0.72;
            margin-bottom: 0.2rem;
        }
        .epr-kpi-val {
            font-size: 1.25rem;
            font-weight: 700;
            line-height: 1.2;
        }
        .epr-kpi-sub {
            font-size: 0.78rem;
            opacity: 0.72;
            margin-top: 0.12rem;
        }
    </style>
""", unsafe_allow_html=True)

_DEFAULT_HISTORY_COUNTRIES = [
    "England", "Spain", "Germany", "Italy", "France",
    "Netherlands", "Portugal", "Belgium", "Turkey", "Ukraine",
]
_HISTORY_PALETTE = [
    "#2563eb", "#dc2626", "#f59e0b", "#10b981", "#7c3aed",
    "#0ea5e9", "#ec4899", "#14b8a6", "#f97316", "#64748b",
    "#84cc16", "#a855f7", "#06b6d4", "#e11d48", "#eab308",
]


@st.cache_data(ttl=300, max_entries=1, show_spinner=False)
def load_power_rankings() -> dict:
    resp = api_get(f"{API_BASE}/european_power_rankings", timeout=15)
    resp.raise_for_status()
    return resp.json()


def _apply_xg_soft_ceiling(x: float, x0: float = 2.40, gamma: float = 0.78) -> float:
    x_f = float(x)
    if x0 > 0.0 and gamma < 1.0 and x_f > x0:
        return x0 * ((x_f / x0) ** gamma)
    return x_f


def _transform_uefa_dom_rating(
    att: float,
    def_r: float,
    dom_b: float = 0.84,
    tmp_b: float = 0.72,
    t_ref: float = 1.38,
    div_std: float | None = None,
    div_t_mean: float | None = None,
    tmp_lg_b: float = 0.35,
    std_ref: float = 0.23,
    std_exp: float = 0.25,
) -> tuple[float, float]:
    a_f = max(1e-6, float(att))
    d_f = max(1e-6, float(def_r))
    t_log = 0.5 * (math.log(a_f) + math.log(d_f))
    s_log = 0.5 * (math.log(a_f) - math.log(d_f))
    if div_std is not None and std_exp != 0.0:
        s_log = s_log / ((max(0.08, float(div_std)) / std_ref) ** std_exp)
    t_ref_l = math.log(max(0.5, t_ref))
    if div_t_mean is not None:
        ltmp = float(div_t_mean)
        t_new = t_ref_l + tmp_b * (t_log - ltmp) + tmp_lg_b * (ltmp - t_ref_l)
    else:
        t_new = t_ref_l + tmp_b * (t_log - t_ref_l)
    s_new = dom_b * s_log
    return math.exp(t_new + s_new), math.exp(t_new - s_new)


def _poisson_pmf_vec(lam: float, k_max: int) -> np.ndarray:
    if lam <= 0.0:
        arr = np.zeros(k_max, dtype=np.float64)
        arr[0] = 1.0
        return arr
    log_lam = math.log(lam)
    ks = np.arange(k_max, dtype=np.float64)
    log_p = -lam + ks * log_lam - np.array([math.lgamma(k + 1.0) for k in range(k_max)], dtype=np.float64)
    p = np.exp(log_p)
    s = p.sum()
    return (p / s) if s > 0 else p


def compute_poisson_matchup(
    att_a: float,
    def_a: float,
    att_b: float,
    def_b: float,
    home_sc: float = 0.75,
    away_sc: float = 0.75,
    max_goals: int | None = None,
) -> dict:
    lam_a = _apply_xg_soft_ceiling(max(0.05, float(att_a) * float(def_b) * float(home_sc)))
    lam_b = _apply_xg_soft_ceiling(max(0.05, float(att_b) * float(def_a) * float(away_sc)))
    hi_lam = max(lam_a, lam_b)
    k_max = max_goals if max_goals is not None else max(15, int(math.ceil(hi_lam + 6.0 * math.sqrt(hi_lam))) + 1)
    pa = _poisson_pmf_vec(lam_a, k_max)
    pb = _poisson_pmf_vec(lam_b, k_max)
    mat = np.outer(pa, pb)
    win_a = float(np.tril(mat, k=-1).sum()) * 100.0
    draw = float(np.trace(mat)) * 100.0
    win_b = float(np.triu(mat, k=1).sum()) * 100.0
    cs_a = float(math.exp(-lam_b)) * 100.0
    cs_b = float(math.exp(-lam_a)) * 100.0
    return {
        "xg_a": round(lam_a, 2),
        "xg_b": round(lam_b, 2),
        "win_a": round(win_a, 1),
        "draw": round(draw, 1),
        "win_b": round(win_b, 1),
        "cs_a": round(cs_a, 1),
        "cs_b": round(cs_b, 1),
    }


def main() -> None:
    try:
        data = load_power_rankings()
    except Exception as exc:
        render_api_error("European Power Rankings", exc)
        st.stop()

    leagues_raw = data.get("leagues") or []
    clubs_raw = data.get("clubs") or []
    history_raw = data.get("history") or {}
    model_updated_at = str(data.get("model_updated_at") or "")
    upd_disp = format_ts_user(model_updated_at, round_5min=True, include_tz=True, strip_day_zero=True) or "Recent"

    st.markdown(
        f"<div style='display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:0.5rem;'>"
        f"<h2 style='margin:0;padding:0;'>European Power Rankings</h2>"
        f"<span style='font-size:0.82rem;opacity:0.7;'>Updated {html.escape(upd_disp)} · Baseline: England Premier League = 1.000</span>"
        f"</div>",
        unsafe_allow_html=True,
    )
    render_data_health_banner(model_updated_at, sla_minutes=240, label="European Power Rankings", data_empty=(not clubs_raw))
    if not leagues_raw and not clubs_raw:
        st.stop()

    top_league = leagues_raw[0] if leagues_raw else {}
    clubs_sorted_pure = sorted(clubs_raw, key=lambda c: float(c.get("xgd_vs_pl_pure", c.get("xgd_vs_pl", 0.0))), reverse=True)
    top_club_pure = clubs_sorted_pure[0] if clubs_sorted_pure else {}
    top_club_eu = clubs_raw[0] if clubs_raw else {}
    n_dash = int(data.get("n_dashboard_leagues") or 0)
    n_all_lg = int(data.get("n_leagues") or len(leagues_raw))
    n_clubs = int(data.get("n_clubs") or len(clubs_raw))

    st.markdown(
        f"""
        <div class="epr-kpi-grid">
          <div class="epr-kpi">
            <div class="epr-kpi-lbl">Active Leagues</div>
            <div class="epr-kpi-val">{n_dash}</div>
            <div class="epr-kpi-sub">{n_all_lg} total divisions in model</div>
          </div>
          <div class="epr-kpi">
            <div class="epr-kpi-lbl">Ranked Clubs</div>
            <div class="epr-kpi-val">{n_clubs:,}</div>
            <div class="epr-kpi-sub">Across 54 European countries</div>
          </div>
          <div class="epr-kpi">
            <div class="epr-kpi-lbl">#1 League Anchor</div>
            <div class="epr-kpi-val">{html.escape(str(top_league.get('league', 'Premier League')))}</div>
            <div class="epr-kpi-sub">{html.escape(str(top_league.get('country', 'England')))} · {float(top_league.get('global_anchor', 1.0)):.3f}</div>
          </div>
          <div class="epr-kpi">
            <div class="epr-kpi-lbl">#1 Club (Pure Global)</div>
            <div class="epr-kpi-val">{html.escape(str(top_club_pure.get('team', '-')))}</div>
            <div class="epr-kpi-sub">xGD {float(top_club_pure.get('xgd_vs_pl_pure', top_club_pure.get('xgd_vs_pl', 0.0))):+.2f} · +euΔ: {html.escape(str(top_club_eu.get('team', '-')))} ({float(top_club_eu.get('xgd_vs_pl', 0.0)):+.2f})</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    df_leagues = pd.DataFrame(leagues_raw)
    df_clubs = pd.DataFrame(clubs_raw)

    tab_lg, tab_cl, tab_hist = st.tabs(["League Anchors", "Club Power Rankings", "Anchor History (2009–2027)"])

    # ── TAB 1: LEAGUE ANCHORS ────────────────────────────────────────────────
    with tab_lg:
        if df_leagues.empty:
            st.info("No league anchor data available.")
            fl = pd.DataFrame()
        else:
            c1, c2, c3 = st.columns([1.4, 1.0, 1.6])
            with c1:
                lg_scope = st.radio(
                    "Scope",
                    [f"Dashboard Active ({n_dash})", f"All Model Divisions ({n_all_lg})"],
                    horizontal=True,
                    key="epr_lg_scope",
                )
            with c2:
                avail_tiers = sorted(df_leagues["div_tier"].dropna().astype(int).unique().tolist())
                lg_tiers = st.multiselect("Tier", avail_tiers, default=avail_tiers, key="epr_lg_tiers", format_func=lambda x: f"T{x}")
            with c3:
                lg_search = st.text_input("Search country / league", "", key="epr_lg_search", placeholder="e.g. England, LaLiga2, Ukraine…")

            fl = df_leagues.copy()
            if lg_scope.startswith("Dashboard"):
                fl = fl[fl["dashboard_active"].astype(bool)]
            if lg_tiers:
                fl = fl[fl["div_tier"].astype(int).isin(lg_tiers)]
            if lg_search.strip():
                q = lg_search.strip().lower()
                fl = fl[
                    fl["country"].astype(str).str.lower().str.contains(q, regex=False)
                    | fl["league"].astype(str).str.lower().str.contains(q, regex=False)
                ]
            fl = fl.sort_values(["global_anchor", "xgd_vs_pl"], ascending=[False, False]).reset_index(drop=True)
            fl["rank"] = np.arange(1, len(fl) + 1)

        if fl.empty:
            st.info("No divisions match the current filters.")
        else:
            top_chart = fl.head(30).iloc[::-1].copy()
            top_chart["label"] = top_chart["country"].astype(str) + " · " + top_chart["league"].astype(str)
            colors = ["#2563eb" if int(t) == 1 else "#f59e0b" for t in top_chart["div_tier"]]
            fig_lg = go.Figure(
                go.Bar(
                    x=top_chart["global_anchor"],
                    y=top_chart["label"],
                    orientation="h",
                    marker=dict(color=colors, line=dict(width=0)),
                    text=[f"{v:.3f}" for v in top_chart["global_anchor"]],
                    textposition="outside",
                    customdata=np.stack(
                        [
                            top_chart["xgd_vs_pl"],
                            top_chart["avg_goals_neutral"],
                            top_chart["top_club"],
                            top_chart["div_tier"].astype(int),
                        ],
                        axis=-1,
                    ),
                    hovertemplate=(
                        "<b>%{y}</b> (T%{customdata[3]})<br>"
                        "Global Anchor: <b>%{x:.4f}</b><br>"
                        "Avg xGD vs PL: %{customdata[0]:+.2f}<br>"
                        "Avg Goals (Neutral): %{customdata[1]:.2f}<br>"
                        "Strongest Club: %{customdata[2]}<extra></extra>"
                    ),
                )
            )
            chart_h = max(360, 22 * len(top_chart) + 70)
            fig_lg.update_layout(
                height=chart_h,
                margin=dict(l=10, r=55, t=28, b=28),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                xaxis=dict(title="Global Anchor (England Premier League = 1.000)", range=[0, 1.12], gridcolor="rgba(128,128,128,0.18)"),
                yaxis=dict(automargin=True),
                title=dict(text=f"Top {len(top_chart)} Divisions by Global Anchor  (Blue = Tier 1, Amber = Lower Tiers)", font=dict(size=13)),
                showlegend=False,
            )
            st.plotly_chart(fig_lg, use_container_width=True)

            disp_lg = pd.DataFrame({
                "Rank": fl["rank"].astype(int),
                "Country": fl["country"],
                "League": fl["league"],
                "Tier": fl["div_tier"].astype(int).map(lambda x: f"T{x}"),
                "Global Anchor": fl["global_anchor"].astype(float),
                "Country Anchor": fl["country_anchor"].astype(float),
                "Div Anchor": fl["div_anchor"].astype(float),
                "Tempo Disc": pd.to_numeric(fl["league_tempo_disc"], errors="coerce") if "league_tempo_disc" in fl.columns else np.nan,
                "Spread (σ)": pd.to_numeric(fl["league_spread_std"], errors="coerce") if "league_spread_std" in fl.columns else np.nan,
                "Slope": pd.to_numeric(fl["league_slope"], errors="coerce") if "league_slope" in fl.columns else np.nan,
                "1Y Δ": pd.to_numeric(fl["anchor_delta_1y"], errors="coerce"),
                "Avg xGD vs PL": fl["xgd_vs_pl"].astype(float),
                "xG For": fl["xg_for_vs_pl"].astype(float),
                "xG Ag": fl["xg_ag_vs_pl"].astype(float),
                "Avg Goals": fl["avg_goals_neutral"].astype(float),
                "Clubs": fl["n_teams"].astype(int),
                "Strongest Club": [
                    f"{tc} ({xgd:+.2f})" for tc, xgd in zip(fl["top_club"].astype(str), fl["top_club_xgd"].astype(float))
                ],
            })
            st.dataframe(
                disp_lg,
                use_container_width=True,
                hide_index=True,
                height=min(620, 42 + 35 * len(disp_lg)),
                column_config={
                    "Rank": st.column_config.NumberColumn("#", format="%d", width="small"),
                    "Tier": st.column_config.TextColumn("Tier", width="small"),
                    "Global Anchor": st.column_config.ProgressColumn("Global Anchor", min_value=0.0, max_value=1.0, format="%.3f"),
                    "Country Anchor": st.column_config.NumberColumn("Country Anc", format="%.3f"),
                    "Div Anchor": st.column_config.NumberColumn("Div Anc", format="%.3f"),
                    "Tempo Disc": st.column_config.NumberColumn("Tempo Disc", format="%.3f", help="League goal-tempo multiplier relative to England (1.000)."),
                    "Spread (σ)": st.column_config.NumberColumn("Spread (σ)", format="%.3f", help="Domestic log-strength dispersion used to normalize top-heavy leagues."),
                    "Slope": st.column_config.NumberColumn("Slope", format="%.3f", help="Learned transfer slope from domestic strength to UEFA."),
                    "1Y Δ": st.column_config.NumberColumn("1Y Δ", format="%+.3f"),
                    "Avg xGD vs PL": st.column_config.NumberColumn("xGD vs PL", format="%+.2f"),
                    "xG For": st.column_config.NumberColumn("xG For", format="%.2f"),
                    "xG Ag": st.column_config.NumberColumn("xG Ag", format="%.2f"),
                    "Avg Goals": st.column_config.NumberColumn("Avg Goals", format="%.2f"),
                    "Clubs": st.column_config.NumberColumn("Clubs", format="%d", width="small"),
                },
            )

    # ── TAB 2: CLUB POWER RANKINGS ───────────────────────────────────────────
    with tab_cl:
        basis_choice = st.radio(
            "Rating basis",
            ["Pure Global (Domestic × Anchor)", "UEFA-Adjusted (+ euΔ)"],
            horizontal=True,
            key="epr_cl_basis",
            help="Pure Global matches domestic league order scaled by country/division anchor. UEFA-Adjusted includes each club's learned European residual (euΔ).",
        )
        use_pure = basis_choice.startswith("Pure Global")

        c_rank = "rank_pure" if (use_pure and "rank_pure" in df_clubs.columns) else "rank"
        c_xgd = "xgd_vs_pl_pure" if (use_pure and "xgd_vs_pl_pure" in df_clubs.columns) else "xgd_vs_pl"
        c_xgf = "xg_for_vs_pl_pure" if (use_pure and "xg_for_vs_pl_pure" in df_clubs.columns) else "xg_for_vs_pl"
        c_xga = "xg_ag_vs_pl_pure" if (use_pure and "xg_ag_vs_pl_pure" in df_clubs.columns) else "xg_ag_vs_pl"
        c_gatt = "global_att_pure" if (use_pure and "global_att_pure" in df_clubs.columns) else "global_att"
        c_gdef = "global_def_pure" if (use_pure and "global_def_pure" in df_clubs.columns) else "global_def"
        c_ld = "live_delta_xgd_pure" if (use_pure and "live_delta_xgd_pure" in df_clubs.columns) else "live_delta_xgd"

        r1c1, r1c2, r1c3 = st.columns([1.4, 1.3, 1.3])
        with r1c1:
            cl_search = st.text_input("Search club", "", key="epr_cl_search", placeholder="e.g. Arsenal, Dynamo, Club Brugge…")
        with r1c2:
            all_countries = sorted(df_clubs["country"].dropna().astype(str).unique().tolist()) if not df_clubs.empty else []
            cl_countries = st.multiselect("Country", all_countries, default=[], key="epr_cl_countries")
        with r1c3:
            sub_lg_src = df_clubs[df_clubs["country"].isin(cl_countries)] if cl_countries else df_clubs
            avail_lgs = sorted(sub_lg_src["league"].dropna().astype(str).unique().tolist()) if not sub_lg_src.empty else []
            cl_lgs = st.multiselect("League", avail_lgs, default=[], key="epr_cl_leagues")

        r2c1, r2c2, r2c3, r2c4, r2c5 = st.columns([1.5, 0.9, 0.8, 0.9, 0.9])
        with r2c1:
            cl_scope = st.radio(
                "Scope",
                [f"All {n_all_lg} Divisions", f"Dashboard Active ({n_dash})"],
                horizontal=True,
                key="epr_cl_scope",
            )
        with r2c2:
            cl_tiers = st.multiselect("Tier", [1, 2, 3, 4], default=[1, 2, 3, 4], key="epr_cl_tiers", format_func=lambda x: f"T{x}")
        with r2c3:
            top_n_choice = st.selectbox("Show", ["100", "250", "500", "All"], index=0, key="epr_cl_topn")
        with r2c4:
            only_uefa_d = st.checkbox("UEFA Δ ≠ 0", value=False, key="epr_cl_uefa")
        with r2c5:
            only_live = st.checkbox("Live only", value=False, key="epr_cl_live")

        if df_clubs.empty:
            st.info("No club rankings data available.")
            df_clubs_sorted = pd.DataFrame()
            fc = pd.DataFrame()
            total_matched = 0
        else:
            df_clubs_sorted = df_clubs.sort_values([c_xgd, c_xgf], ascending=[False, False]).reset_index(drop=True)
            fc = df_clubs_sorted.copy()
        if cl_scope.startswith("Dashboard"):
            fc = fc[fc["dashboard_active"].astype(bool)]
        if cl_countries:
            fc = fc[fc["country"].isin(cl_countries)]
        if cl_lgs:
            fc = fc[fc["league"].isin(cl_lgs)]
        if cl_tiers:
            fc = fc[fc["div_tier"].astype(int).isin(cl_tiers)]
        if only_uefa_d:
            fc = fc[fc["eu_overall_delta"].abs() > 1e-4]
        if only_live:
            fc = fc[fc["has_live"].astype(bool)]
        if cl_search.strip():
            q = cl_search.strip().lower()
            fc = fc[
                fc["team"].astype(str).str.lower().str.contains(q, regex=False)
                | fc["abbr"].astype(str).str.lower().str.contains(q, regex=False)
            ]
        total_matched = len(fc)
        if top_n_choice != "All":
            fc = fc.head(int(top_n_choice))

        st.caption(f"Showing {len(fc)} of {total_matched} matching clubs ({'Pure Global' if use_pure else 'UEFA-Adjusted + euΔ'}, sorted by Neutral xGD vs average Premier League team).")
        if fc.empty:
            st.info("No clubs match the current filters.")
        else:
            crests = [
                f"https://images.fotmob.com/image_resources/logo/teamlogo/{int(fid)}.png"
                if pd.notna(fid) and fid not in (None, "", 0)
                else None
                for fid in fc["fotmob_id"]
            ]
            disp_cl = pd.DataFrame({
                "#": fc[c_rank].astype(int),
                "Crest": crests,
                "Club": fc["team"],
                "Country": fc["country"],
                "League": fc["league"],
                "Tier": fc["div_tier"].astype(int).map(lambda x: f"T{x}"),
                "xGD vs PL": fc[c_xgd].astype(float),
                "xG For": fc[c_xgf].astype(float),
                "xG Ag": fc[c_xga].astype(float),
                "Global Att": fc[c_gatt].astype(float),
                "Global Def": fc[c_gdef].astype(float),
                "League Anchor": fc["global_anchor"].astype(float),
                "UEFA Δ": fc["eu_overall_delta"].astype(float),
                "Live Δ": fc[c_ld].astype(float),
            })
            st.dataframe(
                disp_cl,
                use_container_width=True,
                hide_index=True,
                height=620,
                column_config={
                    "#": st.column_config.NumberColumn("#", format="%d", width="small"),
                    "Crest": st.column_config.ImageColumn("", width="small"),
                    "Tier": st.column_config.TextColumn("Tier", width="small"),
                    "xGD vs PL": st.column_config.NumberColumn("xGD vs PL", format="%+.2f"),
                    "xG For": st.column_config.NumberColumn("xG For", format="%.2f"),
                    "xG Ag": st.column_config.NumberColumn("xG Ag", format="%.2f"),
                    "Global Att": st.column_config.NumberColumn("G. Att", format="%.2f"),
                    "Global Def": st.column_config.NumberColumn("G. Def", format="%.2f"),
                    "League Anchor": st.column_config.NumberColumn("Anchor", format="%.3f"),
                    "UEFA Δ": st.column_config.NumberColumn("UEFA Δ", format="%+.3f"),
                    "Live Δ": st.column_config.NumberColumn("Live Δ", format="%+.3f"),
                },
            )

        with st.expander("Quick Matchup Simulator (Any 2 European Clubs)", expanded=False):
            if len(df_clubs_sorted) >= 2:
                def _club_key(r) -> str:
                    dk = getattr(r, "div_key", None) or f"{r.country}::{r.league}"
                    tid = getattr(r, "team_id", None) or r.team
                    return f"{dk}::{tid}"

                sim_keys = [_club_key(r) for r in df_clubs_sorted.itertuples()]
                sim_label_map = {
                    _club_key(r): f"#{int(getattr(r, c_rank))} {r.team} ({r.country}, {r.league})"
                    for r in df_clubs_sorted.itertuples()
                }
                sim_row_map = {k: df_clubs_sorted.iloc[i] for i, k in enumerate(sim_keys)}
                mc1, mc2, mc3 = st.columns([1.4, 1.4, 1.1])
                with mc1:
                    key_a = st.selectbox("Club A", sim_keys, index=0, format_func=lambda k: sim_label_map.get(k, k), key="epr_sim_a_id")
                with mc2:
                    key_b = st.selectbox("Club B", sim_keys, index=min(2, len(sim_keys) - 1), format_func=lambda k: sim_label_map.get(k, k), key="epr_sim_b_id")
                with mc3:
                    venue = st.radio("Venue", ["Neutral (0.75/0.75)", "Club A Home (0.862/0.638)"], key="epr_sim_venue")
                ca = sim_row_map[key_a]
                cb = sim_row_map[key_b]

                pl_base = data.get("pl_baseline") or {}
                b_t_rel = float(pl_base.get("beta_t_rel", 0.72))
                b_t_lg = float(pl_base.get("beta_t_lg", 0.35))
                s_ref = float(pl_base.get("std_ref", 0.23))
                s_exp = float(pl_base.get("std_exp", 0.25))

                def _uefa_proj_rating(row) -> tuple[float, float]:
                    d_att = row.get("dom_att")
                    d_def = row.get("dom_def")
                    ga = float(row.get("global_anchor", 1.0) or 1.0)
                    t_disc = float(row.get("league_tempo_disc", 1.0) or 1.0)
                    d_std = row.get("div_spread_std")
                    d_tm = row.get("div_t_mean")
                    slp = float(row.get("league_slope", pl_base.get("beta_s", 0.84)) or 0.84)
                    if pd.notna(d_att) and pd.notna(d_def) and float(d_att) > 0 and float(d_def) > 0:
                        ta, td = _transform_uefa_dom_rating(
                            float(d_att),
                            float(d_def),
                            dom_b=slp,
                            tmp_b=b_t_rel,
                            div_std=(float(d_std) if pd.notna(d_std) else None),
                            div_t_mean=(float(d_tm) if pd.notna(d_tm) else None),
                            tmp_lg_b=b_t_lg,
                            std_ref=s_ref,
                            std_exp=s_exp,
                        )
                        ea = 0.0 if use_pure else float(row.get("eu_att_delta", 0.0) or 0.0)
                        ed = 0.0 if use_pure else float(row.get("eu_def_delta", 0.0) or 0.0)
                        return ta * math.exp(ea) * ga * t_disc, (td / max(1e-6, ga)) * math.exp(ed) * t_disc
                    return float(row[c_gatt]), float(row[c_gdef])

                pa_att, pa_def = _uefa_proj_rating(ca)
                pb_att, pb_def = _uefa_proj_rating(cb)
                hsc, asc = (0.75, 0.75) if venue.startswith("Neutral") else (0.862, 0.638)
                sim = compute_poisson_matchup(pa_att, pa_def, pb_att, pb_def, hsc, asc)
                sk1, sk2, sk3, sk4, sk5 = st.columns(5)
                sk1.metric(f"{ca['team']} Win", f"{sim['win_a']:.1f}%", f"xG {sim['xg_a']:.2f}")
                sk2.metric("Draw", f"{sim['draw']:.1f}%")
                sk3.metric(f"{cb['team']} Win", f"{sim['win_b']:.1f}%", f"xG {sim['xg_b']:.2f}")
                sk4.metric(f"{ca['team']} CS", f"{sim['cs_a']:.1f}%")
                sk5.metric(f"{cb['team']} CS", f"{sim['cs_b']:.1f}%")

    # ── TAB 3: ANCHOR HISTORY (2009–2027) ────────────────────────────────────
    with tab_hist:
        if not history_raw:
            st.info("Historical anchor series not available yet.")
        else:
            seasons_h = sorted(history_raw.keys())
            all_h_countries = sorted({c for s_dict in history_raw.values() for c in s_dict.keys()})
            def_c = [c for c in _DEFAULT_HISTORY_COUNTRIES if c in all_h_countries]
            sel_countries = st.multiselect(
                "Select countries to compare",
                all_h_countries,
                default=def_c,
                key="epr_hist_countries",
            )
            if sel_countries:
                fig_h = go.Figure()
                for i, c_name in enumerate(sel_countries):
                    ys = [history_raw[s].get(c_name) for s in seasons_h]
                    fig_h.add_trace(
                        go.Scatter(
                            x=seasons_h,
                            y=ys,
                            mode="lines+markers",
                            name=c_name,
                            line=dict(color=_HISTORY_PALETTE[i % len(_HISTORY_PALETTE)], width=2.2),
                            marker=dict(size=5),
                            hovertemplate=f"<b>{c_name}</b> (%{{x}}): %{{y:.4f}}<extra></extra>",
                        )
                    )
                fig_h.update_layout(
                    height=440,
                    margin=dict(l=10, r=20, t=28, b=30),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    hovermode="x unified",
                    xaxis=dict(title="Season", gridcolor="rgba(128,128,128,0.16)"),
                    yaxis=dict(title="Country Anchor (England = 1.000)", gridcolor="rgba(128,128,128,0.18)"),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                )
                st.plotly_chart(fig_h, use_container_width=True)

            latest_s = seasons_h[-1]
            prev_s = seasons_h[-2] if len(seasons_h) >= 2 else latest_s
            first_s = seasons_h[0]
            h_rows = []
            for c_name in all_h_countries:
                series = [(s, float(history_raw[s][c_name])) for s in seasons_h if c_name in history_raw[s] and history_raw[s][c_name] is not None]
                if not series:
                    continue
                cur_v = history_raw.get(latest_s, {}).get(c_name)
                prv_v = history_raw.get(prev_s, {}).get(c_name)
                fst_v = history_raw.get(first_s, {}).get(c_name)
                peak_s, peak_v = max(series, key=lambda x: x[1])
                min_s, min_v = min(series, key=lambda x: x[1])
                h_rows.append({
                    "Country": c_name,
                    latest_s: float(cur_v) if cur_v is not None else np.nan,
                    prev_s: float(prv_v) if prv_v is not None else np.nan,
                    "1Y Δ": (float(cur_v) - float(prv_v)) if (cur_v is not None and prv_v is not None) else np.nan,
                    first_s: float(fst_v) if fst_v is not None else np.nan,
                    "All-Time Δ": (float(cur_v) - float(fst_v)) if (cur_v is not None and fst_v is not None) else np.nan,
                    "Peak": f"{peak_v:.3f} ({peak_s})",
                    "Min": f"{min_v:.3f} ({min_s})",
                })
            df_h = pd.DataFrame(h_rows).sort_values(latest_s, ascending=False).reset_index(drop=True)
            st.dataframe(
                df_h,
                use_container_width=True,
                hide_index=True,
                height=520,
                column_config={
                    latest_s: st.column_config.NumberColumn(latest_s, format="%.4f"),
                    prev_s: st.column_config.NumberColumn(prev_s, format="%.4f"),
                    "1Y Δ": st.column_config.NumberColumn("1Y Δ", format="%+.4f"),
                    first_s: st.column_config.NumberColumn(first_s, format="%.4f"),
                    "All-Time Δ": st.column_config.NumberColumn("All-Time Δ", format="%+.4f"),
                },
            )


main()
gc.collect()
try:
    ctypes.CDLL("libc.so.6").malloc_trim(0)
except Exception:
    pass
