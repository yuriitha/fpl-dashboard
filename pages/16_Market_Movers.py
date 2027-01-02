import importlib as _importlib
import os as _os
import sys as _sys

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="Market Movers & CLV",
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
        .mm-kpi-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 0.75rem;
            margin: 0.4rem 0 1.0rem 0;
        }
        @media (max-width: 900px) {
            .mm-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }
        .mm-kpi {
            border: 1px solid rgba(128, 128, 128, 0.25);
            border-radius: 10px;
            padding: 0.65rem 0.9rem;
            background: rgba(128, 128, 128, 0.05);
        }
        .mm-kpi-lbl {
            font-size: 0.72rem;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            opacity: 0.72;
            margin-bottom: 0.2rem;
        }
        .mm-kpi-val {
            font-size: 1.25rem;
            font-weight: 700;
            line-height: 1.2;
        }
        .mm-kpi-sub {
            font-size: 0.78rem;
            opacity: 0.72;
            margin-top: 0.12rem;
        }
    </style>
""", unsafe_allow_html=True)


@st.cache_data(ttl=120, max_entries=1, show_spinner=False)
def load_market_movers() -> dict:
    resp = api_get(f"{API_BASE}/market_movers", timeout=15)
    resp.raise_for_status()
    return resp.json()


try:
    data = load_market_movers()
except Exception as e:
    render_api_error("Market Movers & CLV", e)
    st.stop()

last_upd_raw = data.get("last_updated")
last_upd_fmt = format_ts_user(last_upd_raw, include_tz=True, strip_day_zero=True) if last_upd_raw else "Unknown"
render_data_health_banner(last_upd_fmt, sla_minutes=240, label="Odds snapshots", data_empty=not bool(data.get("n_snaps_total")))

clv = data.get("clv_summary") or {}
thr_rows = clv.get("thresholds") or []
thr_15 = next((r for r in thr_rows if abs(float(r.get("threshold", 0)) - 0.15) < 1e-6), None)
clv_tot_hit = f"{thr_15['tot_dir_pct']:.1f}%" if (thr_15 and thr_15.get("tot_dir_pct") is not None) else "—"
clv_tot_sub = (
    f"Avg {thr_15['tot_avg_clv']:+.3f} xG (n={thr_15['tot_n']})"
    if (thr_15 and thr_15.get("tot_avg_clv") is not None)
    else "Closing sample building"
)

st.markdown(
    f"""
    <div style="display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:0.5rem;margin-bottom:0.2rem;">
        <h2 style="margin:0;padding:0;font-size:1.55rem;">Market Movers &amp; CLV Tracker</h2>
        <span style="font-size:0.84rem;opacity:0.75;">Updated: <b>{last_upd_fmt}</b> · {int(data.get('n_snaps_total', 0)):,} snapshots</span>
    </div>
    <div class="mm-kpi-grid">
        <div class="mm-kpi">
            <div class="mm-kpi-lbl">Tracked Upcoming</div>
            <div class="mm-kpi-val">{int(data.get('n_upcoming_tracked', 0)):,}</div>
            <div class="mm-kpi-sub">Active multi-snapshot matches</div>
        </div>
        <div class="mm-kpi">
            <div class="mm-kpi-lbl">Big Line Movers</div>
            <div class="mm-kpi-val">{int(data.get('n_big_movers', 0)):,}</div>
            <div class="mm-kpi-sub">|Δ(H−A) xG| ≥ 0.10 since open</div>
        </div>
        <div class="mm-kpi">
            <div class="mm-kpi-lbl">Model vs Market Edges</div>
            <div class="mm-kpi-val">{int(data.get('n_big_edges', 0)):,}</div>
            <div class="mm-kpi-sub">|Base Model − Market| ≥ 0.15</div>
        </div>
        <div class="mm-kpi">
            <div class="mm-kpi-lbl">Total xG CLV (≥ 0.15)</div>
            <div class="mm-kpi-val" style="color:#10b981;">{clv_tot_hit}</div>
            <div class="mm-kpi-sub">{clv_tot_sub}</div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

movers_raw = data.get("movers") or []
edges_raw = data.get("edges") or []

all_countries = sorted({r["country"] for r in (movers_raw + edges_raw) if r.get("country")})
c_f1, c_f2, c_f3 = st.columns([2, 2, 2])
with c_f1:
    sel_countries = st.multiselect("Countries", options=all_countries, default=[], placeholder="All countries")
with c_f2:
    all_leagues = sorted({
        r["league"] for r in (movers_raw + edges_raw)
        if r.get("league") and (not sel_countries or r.get("country") in sel_countries)
    })
    sel_leagues = st.multiselect("Leagues", options=all_leagues, default=[], placeholder="All leagues")
with c_f3:
    search_q = st.text_input("Search club", value="", placeholder="e.g. Barcelona, Lazio").strip().lower()


def _filter_rows(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        if sel_countries and r.get("country") not in sel_countries:
            continue
        if sel_leagues and r.get("league") not in sel_leagues:
            continue
        if search_q and search_q not in f"{r.get('home_team', '')} {r.get('away_team', '')}".lower():
            continue
        out.append(r)
    return out


tab_mv, tab_ed, tab_clv = st.tabs(["Line Movers", "Model vs Market Edges", "Zero-Lookahead CLV Tracker"])

with tab_mv:
    tf = st.radio("Move window", ["Since Open", "Last 24h"], horizontal=True, label_visibility="collapsed")
    rows = _filter_rows(movers_raw)
    if not rows:
        st.info("No upcoming line movers match the current filters.")
    else:
        df_m = pd.DataFrame(rows)
        if tf == "Last 24h":
            df_m = df_m.dropna(subset=["d24_diff", "d24_tot"]).copy()
            d_col, t_col = "d24_diff", "d24_tot"
        else:
            d_col, t_col = "d_diff", "d_tot"
        df_m["_sort"] = df_m[[d_col, t_col]].abs().max(axis=1)
        df_m = df_m.sort_values("_sort", ascending=False)
        disp = pd.DataFrame({
            "League": df_m["league"].astype(str),
            "Match": df_m["home_team"].astype(str) + " vs " + df_m["away_team"].astype(str),
            "Kickoff": [format_ts_user(x, strip_day_zero=True) or x for x in df_m["match_date"]],
            "Open xG": df_m["open_h"].map(lambda v: f"{v:.2f}") + "–" + df_m["open_a"].map(lambda v: f"{v:.2f}"),
            "Now xG": df_m["now_h"].map(lambda v: f"{v:.2f}") + "–" + df_m["now_a"].map(lambda v: f"{v:.2f}"),
            "Δ Diff (H−A)": df_m[d_col].astype(float),
            "Δ Total": df_m[t_col].astype(float),
            "Model Gap Diff": pd.to_numeric(df_m["gap_diff"], errors="coerce"),
            "Model Gap Tot": pd.to_numeric(df_m["gap_tot"], errors="coerce"),
            "Margin %": pd.to_numeric(df_m["margin_1x2"], errors="coerce"),
            "Snaps": df_m["n_snaps"].astype(int),
        })
        st.dataframe(
            disp,
            use_container_width=True,
            hide_index=True,
            height=540,
            column_config={
                "Δ Diff (H−A)": st.column_config.NumberColumn(format="%+.3f", help="Positive = line moved toward Home"),
                "Δ Total": st.column_config.NumberColumn(format="%+.3f", help="Positive = total goals expectation rose"),
                "Model Gap Diff": st.column_config.NumberColumn(format="%+.2f", help="Base Model (H−A) minus current market (H−A)"),
                "Model Gap Tot": st.column_config.NumberColumn(format="%+.2f", help="Base Model Total minus current market Total"),
                "Margin %": st.column_config.NumberColumn(format="%.2f%%"),
            },
        )

with tab_ed:
    c_e1, c_e2 = st.columns([2, 3])
    with c_e1:
        edge_mode = st.radio("Rank by", ["Total xG Edges", "Diff (H−A) Edges"], horizontal=True, label_visibility="collapsed")
    with c_e2:
        min_gap = st.slider("Min |Base Model − Market| (xG)", min_value=0.10, max_value=0.35, value=0.15, step=0.01)
    rows_e = _filter_rows(edges_raw)
    if not rows_e:
        st.info("No upcoming model edges match the current filters.")
    else:
        df_e = pd.DataFrame(rows_e)
        g_col = "gap_tot" if edge_mode == "Total xG Edges" else "gap_diff"
        df_e = df_e[df_e[g_col].abs() >= min_gap].copy()
        df_e = df_e.reindex(df_e[g_col].abs().sort_values(ascending=False).index)
        if df_e.empty:
            st.info(f"No liquid matches with |{g_col}| ≥ {min_gap:.2f} xG.")
        else:
            disp_e = pd.DataFrame({
                "League": df_e["league"].astype(str),
                "Match": df_e["home_team"].astype(str) + " vs " + df_e["away_team"].astype(str),
                "Kickoff": [format_ts_user(x, strip_day_zero=True) or x for x in df_e["match_date"]],
                "Market xG": df_e["now_h"].map(lambda v: f"{v:.2f}") + "–" + df_e["now_a"].map(lambda v: f"{v:.2f}"),
                "Base Model xG": df_e["mod_h"].map(lambda v: f"{v:.2f}") + "–" + df_e["mod_a"].map(lambda v: f"{v:.2f}"),
                "Gap Tot": pd.to_numeric(df_e["gap_tot"], errors="coerce"),
                "Gap Diff": pd.to_numeric(df_e["gap_diff"], errors="coerce"),
                "Move Since Open": pd.to_numeric(df_e["d_tot"] if edge_mode == "Total xG Edges" else df_e["d_diff"], errors="coerce"),
                "Margin %": pd.to_numeric(df_e["margin_1x2"], errors="coerce"),
                "Source": df_e["source_1x2"].astype(str),
            })
            st.dataframe(
                disp_e,
                use_container_width=True,
                hide_index=True,
                height=540,
                column_config={
                    "Gap Tot": st.column_config.NumberColumn(format="%+.2f", help="Base Model Total − Market Total"),
                    "Gap Diff": st.column_config.NumberColumn(format="%+.2f", help="Base Model (H−A) − Market (H−A)"),
                    "Move Since Open": st.column_config.NumberColumn(format="%+.3f"),
                    "Margin %": st.column_config.NumberColumn(format="%.2f%%"),
                },
            )

with tab_clv:
    n_cl = int(clv.get("n_closed", 0))
    st.caption(
        f"Zero-lookahead audit: compares **Base Model xG recorded at opening snapshot** against the actual **Open → Close market movement** "
        f"across **{n_cl:,}** finished matches ({clv.get('window_start') or '—'} → {clv.get('window_end') or '—'})."
    )
    if not thr_rows:
        st.info("Not enough closed matches yet to evaluate CLV.")
    else:
        df_t = pd.DataFrame(thr_rows)
        c1, c2 = st.columns([1.2, 1.0])
        with c1:
            fig = go.Figure()
            lbls = [f"≥ {t:.2f} xG" for t in df_t["threshold"]]
            fig.add_trace(go.Bar(
                name="Total xG Direction %",
                x=lbls,
                y=df_t["tot_dir_pct"],
                text=[f"{v:.1f}%" if pd.notna(v) else "—" for v in df_t["tot_dir_pct"]],
                textposition="outside",
                marker_color="#10b981",
            ))
            fig.add_trace(go.Bar(
                name="Diff (H−A) Direction %",
                x=lbls,
                y=df_t["diff_dir_pct"],
                text=[f"{v:.1f}%" if pd.notna(v) else "—" for v in df_t["diff_dir_pct"]],
                textposition="outside",
                marker_color="#2563eb",
            ))
            fig.add_hline(y=50, line_dash="dash", line_color="rgba(128,128,128,0.6)")
            fig.update_layout(
                barmode="group",
                height=310,
                margin=dict(l=20, r=20, t=30, b=20),
                yaxis=dict(range=[0, 100], title="Moved Toward Model (%)"),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5),
            )
            st.plotly_chart(fig, use_container_width=True)
        with c2:
            disp_t = pd.DataFrame({
                "Signal |Mod−Open|": [f"≥ {t:.2f} xG" for t in df_t["threshold"]],
                "Tot n": df_t["tot_n"].astype(int),
                "Tot Dir %": pd.to_numeric(df_t["tot_dir_pct"], errors="coerce"),
                "Tot CLV": pd.to_numeric(df_t["tot_avg_clv"], errors="coerce"),
                "Diff n": df_t["diff_n"].astype(int),
                "Diff Dir %": pd.to_numeric(df_t["diff_dir_pct"], errors="coerce"),
                "Diff CLV": pd.to_numeric(df_t["diff_avg_clv"], errors="coerce"),
            })
            st.dataframe(
                disp_t,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Tot Dir %": st.column_config.NumberColumn(format="%.1f%%"),
                    "Tot CLV": st.column_config.NumberColumn(format="%+.4f"),
                    "Diff Dir %": st.column_config.NumberColumn(format="%.1f%%"),
                    "Diff CLV": st.column_config.NumberColumn(format="%+.4f"),
                },
            )

        rec_closed = clv.get("recent_closed") or []
        if rec_closed:
            st.markdown("#### Recent Closed Matches")
            df_rc = pd.DataFrame(rec_closed)
            disp_rc = pd.DataFrame({
                "League": df_rc["league"].astype(str),
                "Match": df_rc["home_team"].astype(str) + " vs " + df_rc["away_team"].astype(str),
                "Kickoff": [format_ts_user(x, strip_day_zero=True) or x for x in df_rc["match_date"]],
                "Open→Close Tot": df_rc["open_tot"].map(lambda v: f"{v:.2f}") + " → " + df_rc["close_tot"].map(lambda v: f"{v:.2f}"),
                "Sig Tot": df_rc["sig_tot"].astype(float),
                "CLV Tot": df_rc["clv_tot"].astype(float),
                "Sig Diff": df_rc["sig_diff"].astype(float),
                "CLV Diff": df_rc["clv_diff"].astype(float),
            })
            st.dataframe(
                disp_rc,
                use_container_width=True,
                hide_index=True,
                height=380,
                column_config={
                    "Sig Tot": st.column_config.NumberColumn(format="%+.3f"),
                    "CLV Tot": st.column_config.NumberColumn(format="%+.3f"),
                    "Sig Diff": st.column_config.NumberColumn(format="%+.3f"),
                    "CLV Diff": st.column_config.NumberColumn(format="%+.3f"),
                },
            )
