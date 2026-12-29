import importlib
import json
import os
import sys

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(
    page_title="FPL Team Stats",
    layout="wide",
    initial_sidebar_state="expanded",
)

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import sidebar_icons

if "FPL_Team_Stats" not in getattr(sidebar_icons, "_SIDEBAR_ICONS_CSS", ""):
    importlib.reload(sidebar_icons)
sidebar_icons.inject_sidebar_icons()

from fpl_common import (
    API_BASE,
    api_get,
    format_ts_user,
    inject_tz_cookie_sync,
    load_shared_fpl_metadata,
    render_api_error,
    render_data_health_banner,
)
LOCAL_STREAMLIT_DIR = "/opt/streamlit"
PL_ICON_URI = f"data:image/png;base64,{sidebar_icons._PL_MASK_B64}"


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
    </style>
    """,
        unsafe_allow_html=True,
    )


def _format_updated_ts(raw_ts: str | None) -> str:
    if not raw_ts:
        return ""
    res = format_ts_user(raw_ts, fmt="%a, %d %b %H:%M", include_tz=True)
    return res or str(raw_ts)


def load_fpl_metadata() -> dict:
    return load_shared_fpl_metadata()


@st.cache_data(ttl=180, max_entries=2)
def load_team_stats_bundle() -> dict:
    try:
        r = api_get(f"{API_BASE}/fpl_team_stats", timeout=15)
        if r.ok:
            return r.json()
    except Exception:
        pass
    local_p = os.path.join(LOCAL_STREAMLIT_DIR, "fpl_team_stats_windows.json")
    if os.path.exists(local_p):
        with open(local_p, "r", encoding="utf-8") as f:
            return json.load(f)
    raise FileNotFoundError("Could not load fpl_team_stats_windows.json from API or local disk")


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
    --red: #dc2626;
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
  .ts-root {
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
  .upd-meta { font-size: 11.5px; color: var(--muted); font-weight: 600; white-space: nowrap; }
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

  /* Controls */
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
    font-size: 11.8px;
    font-weight: 700;
    padding: 4px 9px;
    border-radius: 7px;
    cursor: pointer;
    white-space: nowrap;
    transition: all 0.14s ease;
    line-height: 1.3;
  }
  .seg button:hover { color: var(--text); }
  .seg button.active { background: var(--primary); color: var(--primary-fg); }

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
    width: 155px;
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

  /* Chart & Table */
  .chart-card, .tbl-card { overflow: hidden; }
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
  .chart-body { padding: 6px 10px 8px; position: relative; }
  .tm-svg { width: 100%; height: auto; display: block; overflow: visible; user-select: none; touch-action: pan-y; }
  .tm-node { cursor: pointer; }
  .tm-tip {
    display: none;
    position: absolute;
    z-index: 40;
    pointer-events: none;
    min-width: 220px;
    max-width: 280px;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 8px 10px;
    box-shadow: 0 10px 26px rgba(15, 23, 42, 0.22);
    font-size: 11.4px;
    line-height: 1.38;
    color: var(--text);
  }
  .tip-hdr {
    display: flex;
    align-items: center;
    gap: 7px;
    padding-bottom: 5px;
    margin-bottom: 5px;
    border-bottom: 1px solid var(--border);
    font-weight: 800;
    font-size: 12.6px;
  }
  .tip-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 3px 12px;
  }
  .tip-kv { display: flex; justify-content: space-between; align-items: center; gap: 6px; }
  .tip-k { color: var(--muted); font-weight: 600; font-size: 10.6px; white-space: nowrap; }
  .tip-v { font-weight: 800; font-size: 11.4px; white-space: nowrap; }

  .tbl-wrap { overflow-x: auto; -webkit-overflow-scrolling: touch; }
  table.ts-tbl { width: 100%; border-collapse: collapse; font-size: 12.2px; }
  table.ts-tbl thead th {
    padding: 9.5px 7px;
    text-align: right;
    font-size: 10.8px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    color: var(--muted);
    background: var(--card-2);
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
    user-select: none;
  }
  table.ts-tbl thead th.l { text-align: left; padding-left: 12px; }
  table.ts-tbl thead th.sortable { cursor: pointer; }
  table.ts-tbl thead th.sortable:hover { color: var(--primary); }
  table.ts-tbl thead th.sorted { color: var(--primary); }
  table.ts-tbl tbody tr {
    border-bottom: 1px solid var(--border);
    cursor: pointer;
    transition: background 0.1s ease;
  }
  table.ts-tbl tbody tr:hover { background: var(--card-2); }
  table.ts-tbl tbody tr.is-sel { background: var(--primary-soft); }
  table.ts-tbl tbody td {
    padding: 10px 7px;
    font-size: 12.6px;
    text-align: right;
    white-space: nowrap;
    vertical-align: middle;
  }
  table.ts-tbl tbody td.l { text-align: left; padding-left: 12px; }
  table.ts-tbl tbody td:last-child,
  table.ts-tbl thead th:last-child { padding-right: 12px; }

  .t-cell {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 138px;
  }
  .rk {
    width: 18px;
    font-size: 11px;
    font-weight: 700;
    color: var(--muted);
    text-align: right;
    flex-shrink: 0;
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
  .t-name { font-weight: 700; font-size: 12.5px; color: var(--text); }
  .prev-tag {
    font-size: 9px;
    font-weight: 700;
    padding: 1px 4px;
    border-radius: 4px;
    background: var(--card-2);
    border: 1px solid var(--border);
    color: var(--muted);
  }
  .h-pill {
    display: inline-block;
    padding: 1.5px 6px;
    border-radius: 6px;
    font-weight: 700;
  }
  .c-primary { color: var(--primary); }
  .c-green { color: var(--green); }
  .c-red { color: var(--red); }
  .c-muted { color: var(--muted); }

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
    .mob-row .seg button { display: inline-flex; align-items: center; justify-content: center; padding: 0 7px; font-size: 10.6px; line-height: 1; }
    .mob-row .seg.mob-grow { flex: 1 1 auto; min-width: 0; }
    .mob-row .seg.mob-grow button { flex: 1 1 0; padding: 0 4px; }
    .mob-row .gw-ctrl { flex: 1 1 auto; height: 28px; padding: 2px 7px; gap: 6px; min-width: 0; }
    .mob-row .dual-wrap { flex: 1 1 auto; width: auto; min-width: 60px; }
    .mob-row .gw-lbl { min-width: 64px; font-size: 10.6px; }
    .chart-body { padding: 3px 4px 5px; }
    table.ts-tbl th { padding: 8px 5px; font-size: 10.6px; }
    table.ts-tbl td { padding: 8px 5px; font-size: 11.4px; }
    table.ts-tbl thead th.l, table.ts-tbl tbody td.l {
      position: sticky;
      left: 0;
      z-index: 2;
      background: var(--card);
      padding-left: 8px;
      border-right: 1px solid var(--border);
    }
    table.ts-tbl thead th.l { background: var(--card-2); z-index: 3; }
    table.ts-tbl tbody tr.is-sel td.l { background: var(--card-2); }
    .t-cell { min-width: 116px; gap: 5px; }
    .t-name { font-size: 11.4px; }
    .crest-ico { width: 18px !important; height: 18px !important; }
  }
</style>
</head>
<body>
  <div id="app" class="ts-root"></div>
  <script>
    const DATA = __BUNDLE_JSON__;
    const TEAMS = DATA.teams || {};
    const MATCHES = DATA.matches || [];
    const MAX_GW = Number(DATA.max_gw || 15);

    const STORE_KEY = "fpl_team_stats_ui_v1";
    const ui = {
      isLight: true,
      themeSig: "",
      tab: "ovw",        // ovw | att | def
      tf: "season",      // season | 2s
      gwMin: 1,
      gwMax: MAX_GW,
      venue: "all",      // all | home | away
      mode: "pm",        // pm | tot
      sortCol: "xpts",
      sortAsc: false,
      selTeam: null,
    };

    const TAB_DEFAULT_SORT = { ovw: "xpts", att: "npxg", def: "npxga" };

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
        if (["ovw", "att", "def"].includes(s.tab)) ui.tab = s.tab;
        if (s.tf === "season" || s.tf === "2s") ui.tf = s.tf;
        if (Number.isFinite(Number(s.gwMin))) ui.gwMin = Math.max(1, Math.min(MAX_GW, Number(s.gwMin)));
        if (Number.isFinite(Number(s.gwMax))) ui.gwMax = Math.max(ui.gwMin, Math.min(MAX_GW, Number(s.gwMax)));
        if (["all", "home", "away"].includes(s.venue)) ui.venue = s.venue;
        if (s.mode === "pm" || s.mode === "tot") ui.mode = s.mode;
        if (typeof s.sortCol === "string") ui.sortCol = s.sortCol;
        if (typeof s.sortAsc === "boolean") ui.sortAsc = s.sortAsc;
      } catch (_) {}
    })();

    function saveUi() {
      const store = getStore();
      if (!store) return;
      try {
        store.setItem(STORE_KEY, JSON.stringify({
          tab: ui.tab, tf: ui.tf, gwMin: ui.gwMin, gwMax: ui.gwMax,
          venue: ui.venue, mode: ui.mode, sortCol: ui.sortCol, sortAsc: ui.sortAsc,
        }));
      } catch (_) {}
    }

    function esc(s) {
      return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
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
          root.style.setProperty("--red", "#dc2626");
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
          root.style.setProperty("--red", "#f87171");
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

    function crestHTML(short, size = 18) {
      const t = TEAMS[short];
      if (!t || !t.logo) return `<span class="team-dot" style="background:var(--primary);"></span>`;
      return `<span class="crest-ico" style="width:${size}px;height:${size}px;"><img class="crest-img" src="${t.logo}" alt="${esc(short)}" onerror="this.style.display='none';this.nextElementSibling.style.display='inline-block';" /><span class="team-dot" style="display:none;background:${esc(t.color || "#0284c7")};"></span></span>`;
    }

    function aggregateTeams() {
      const acc = {};
      for (let i = 0; i < MATCHES.length; i++) {
        const m = MATCHES[i];
        const t = m[0], s = m[1], gw = m[2], home = m[3];
        if (ui.tf === "season") {
          if (s !== 0) continue;
          if (gw < ui.gwMin || gw > ui.gwMax) continue;
          if (ui.venue === "home" && home !== 1) continue;
          if (ui.venue === "away" && home !== 0) continue;
        }
        if (!acc[t]) {
          acc[t] = {
            short: t, mp: 0, gf: 0, ga: 0, pts: 0, xpts: 0,
            xg: 0, npxg: 0, xgot: 0, xga: 0, npxga: 0, xgota: 0,
            sh: 0, sot: 0, bc: 0, sh_a: 0, sot_a: 0, bc_a: 0,
            pass_sum: 0, pass_n: 0, opp_dc: 0, cs_n: 0, fts_n: 0, xcs_sum: 0,
          };
        }
        const a = acc[t];
        a.mp++;
        a.gf += m[4]; a.ga += m[5]; a.pts += m[6]; a.xpts += m[7];
        a.xg += m[8]; a.npxg += m[9]; a.xgot += m[10];
        a.xga += m[11]; a.npxga += m[12]; a.xgota += m[13];
        a.xcs_sum += Math.exp(-Math.max(0, m[11]));
        a.sh += m[14]; a.sot += m[15]; a.bc += m[16];
        a.sh_a += m[17]; a.sot_a += m[18]; a.bc_a += m[19];
        if (m[20] > 0) { a.pass_sum += m[20]; a.pass_n++; }
        a.opp_dc += m[21];
        if (m[5] === 0) a.cs_n++;
        if (m[4] === 0) a.fts_n++;
      }

      const pm = ui.mode === "pm";
      const rows = [];
      Object.values(acc).forEach(a => {
        const meta = TEAMS[a.short];
        if (!meta || a.mp <= 0) return;
        const d = pm ? a.mp : 1;
        rows.push({
          ...meta,
          mp: a.mp,
          pts: a.pts / d,
          xpts: a.xpts / d,
          xpts_d: (a.pts - a.xpts) / d,
          gf: a.gf / d,
          ga: a.ga / d,
          xg: a.xg / d,
          npxg: a.npxg / d,
          xgot: a.xgot / d,
          xga: a.xga / d,
          npxga: a.npxga / d,
          xgota: a.xgota / d,
          xgd: (a.xg - a.xga) / d,
          g_d: (a.gf - a.xg) / d,
          ga_d: (a.ga - a.xga) / d,
          sh: a.sh / d,
          sot: a.sot / d,
          bc: a.bc / d,
          xg_sh: a.sh > 0 ? (a.npxg / a.sh) : 0,
          sh_a: a.sh_a / d,
          sot_a: a.sot_a / d,
          bc_a: a.bc_a / d,
          opp_dc: a.opp_dc / d,
          pass_pct: a.pass_n > 0 ? (a.pass_sum / a.pass_n) : 0,
          cs: a.cs_n,
          cs_pct: (a.cs_n / a.mp) * 100.0,
          xcs_pct: (a.xcs_sum / a.mp) * 100.0,
          fts_pct: (a.fts_n / a.mp) * 100.0,
          // Always store per-match npxg & npxga for the scatter chart
          att_pm: a.npxg / a.mp,
          def_pm: a.npxga / a.mp,
        });
      });

      const col = ui.sortCol;
      const asc = ui.sortAsc;
      rows.sort((a, b) => {
        if (col === "name") return asc ? a.name.localeCompare(b.name) : b.name.localeCompare(a.name);
        const av = a[col], bv = b[col];
        const na = (av === null || av === undefined || av === "") ? NaN : Number(av);
        const nb = (bv === null || bv === undefined || bv === "") ? NaN : Number(bv);
        const fa = Number.isFinite(na), fb = Number.isFinite(nb);
        if (!fa && !fb) return b.xpts - a.xpts;
        if (!fa) return 1;
        if (!fb) return -1;
        const diff = na - nb;
        if (Math.abs(diff) > 1e-9) return asc ? diff : -diff;
        return b.xpts - a.xpts;
      });
      return rows;
    }

    let CHART_ROWS = [];

    function renderScatter(rows) {
      if (!rows.length) return "";
      CHART_ROWS = rows;
      const winW = window.innerWidth || 1200;
      const isMob = winW <= 640;
      const W = isMob ? Math.max(330, Math.round(winW - 22)) : Math.max(760, Math.min(1480, Math.round(winW - 56)));
      const H = isMob ? Math.max(460, Math.min(550, Math.round(W * 1.34))) : Math.max(600, Math.min(760, Math.round(W * 0.54)));
      const PL = isMob ? 36 : 52;
      const PR = isMob ? 14 : 24;
      const PT = isMob ? 18 : 22;
      const PB = isMob ? 34 : 38;
      const PW = W - PL - PR;
      const PH = H - PT - PB;

      const xVals = rows.map(r => r.att_pm);
      const yVals = rows.map(r => r.def_pm);
      const xRawMin = Math.min(...xVals), xRawMax = Math.max(...xVals);
      const yRawMin = Math.min(...yVals), yRawMax = Math.max(...yVals);
      const xPad = Math.max(0.12, (xRawMax - xRawMin) * 0.12);
      const yPad = Math.max(0.12, (yRawMax - yRawMin) * 0.14);
      const xMin = Math.max(0, Math.floor((xRawMin - xPad) * 10) / 10);
      const xMax = Math.ceil((xRawMax + xPad) * 10) / 10;
      const yMin = Math.max(0, Math.floor((yRawMin - yPad) * 10) / 10);
      const yMax = Math.ceil((yRawMax + yPad) * 10) / 10;

      // Note: Y axis INVERTED so fewer npxGA conceded (better defense) is at the TOP
      const px = v => PL + ((v - xMin) / Math.max(0.1, xMax - xMin)) * PW;
      const py = v => PT + ((v - yMin) / Math.max(0.1, yMax - yMin)) * PH;

      const meanX = xVals.reduce((s, v) => s + v, 0) / rows.length;
      const meanY = yVals.reduce((s, v) => s + v, 0) / rows.length;
      const mxPx = px(meanX);
      const myPx = py(meanY);

      let gridHtml = "";
      const xStep = (xMax - xMin) > 1.5 ? 0.3 : 0.2;
      for (let v = Math.ceil(xMin / xStep) * xStep; v <= xMax + 1e-6; v += xStep) {
        const xp = px(v);
        if (xp < PL - 2 || xp > PL + PW + 2) continue;
        gridHtml += `<line x1="${xp.toFixed(1)}" y1="${PT}" x2="${xp.toFixed(1)}" y2="${PT + PH}" stroke="currentColor" stroke-opacity="0.08" shape-rendering="crispEdges" />`;
        gridHtml += `<text x="${xp.toFixed(1)}" y="${PT + PH + 15}" text-anchor="middle" font-size="${isMob ? 9.5 : 10.5}" font-weight="600" fill="var(--muted)">${v.toFixed(1)}</text>`;
      }
      const yStep = (yMax - yMin) > 1.5 ? 0.3 : 0.2;
      for (let v = Math.ceil(yMin / yStep) * yStep; v <= yMax + 1e-6; v += yStep) {
        const yp = py(v);
        if (yp < PT - 2 || yp > PT + PH + 2) continue;
        gridHtml += `<line x1="${PL}" y1="${yp.toFixed(1)}" x2="${PL + PW}" y2="${yp.toFixed(1)}" stroke="currentColor" stroke-opacity="0.08" shape-rendering="crispEdges" />`;
        gridHtml += `<text x="${PL - 6}" y="${(yp + 3.5).toFixed(1)}" text-anchor="end" font-size="${isMob ? 9.5 : 10.5}" font-weight="600" fill="var(--muted)">${v.toFixed(1)}</text>`;
      }

      const bgQuads = `
        <rect x="${mxPx.toFixed(1)}" y="${PT}" width="${Math.max(0, PL + PW - mxPx).toFixed(1)}" height="${Math.max(0, myPx - PT).toFixed(1)}" fill="var(--green)" fill-opacity="0.05" />
        <rect x="${PL}" y="${myPx.toFixed(1)}" width="${Math.max(0, mxPx - PL).toFixed(1)}" height="${Math.max(0, PT + PH - myPx).toFixed(1)}" fill="var(--red)" fill-opacity="0.04" />
        <line x1="${mxPx.toFixed(1)}" y1="${PT}" x2="${mxPx.toFixed(1)}" y2="${PT + PH}" stroke="var(--muted)" stroke-width="1.1" stroke-dasharray="4 3" stroke-opacity="0.45" shape-rendering="crispEdges" />
        <line x1="${PL}" y1="${myPx.toFixed(1)}" x2="${PL + PW}" y2="${myPx.toFixed(1)}" stroke="var(--muted)" stroke-width="1.1" stroke-dasharray="4 3" stroke-opacity="0.45" shape-rendering="crispEdges" />
        <text x="${(PL + PW - 6).toFixed(1)}" y="${(PT + 13).toFixed(1)}" text-anchor="end" font-size="${isMob ? 8.8 : 10}" font-weight="800" fill="var(--green)" fill-opacity="0.82">ELITE ATT + DEF</text>
        <text x="${(PL + 6).toFixed(1)}" y="${(PT + 13).toFixed(1)}" text-anchor="start" font-size="${isMob ? 8.8 : 10}" font-weight="700" fill="var(--muted)" fill-opacity="0.7">SOLID DEF · LOW xG</text>
        <text x="${(PL + PW - 6).toFixed(1)}" y="${(PT + PH - 6).toFixed(1)}" text-anchor="end" font-size="${isMob ? 8.8 : 10}" font-weight="700" fill="var(--muted)" fill-opacity="0.7">STRONG ATT · OPEN</text>
        <text x="${(PL + 6).toFixed(1)}" y="${(PT + PH - 6).toFixed(1)}" text-anchor="start" font-size="${isMob ? 8.8 : 10}" font-weight="700" fill="var(--red)" fill-opacity="0.65">WEAK ATT + DEF</text>
      `;

      const icoSz = isMob ? 26 : 34;
      const half = icoSz / 2;
      const nodesHtml = rows.map((d, idx) => {
        const cx = px(d.att_pm);
        const cy = py(d.def_pm);
        const isSel = ui.selTeam === d.short;
        const dim = ui.selTeam && !isSel ? 0.35 : 1.0;
        const ring = isSel ? `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(half + 4).toFixed(1)}" fill="none" stroke="var(--primary)" stroke-width="2" />` : "";
        return `
          <g class="tm-node" data-ti="${idx}" data-ts="${esc(d.short)}" opacity="${dim}">
            ${ring}
            <image href="${d.logo}" x="${(cx - half).toFixed(1)}" y="${(cy - half).toFixed(1)}" width="${icoSz}" height="${icoSz}" />
          </g>
        `;
      }).join("");

      return `
        <svg class="tm-svg" id="tm-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet">
          ${gridHtml}
          ${bgQuads}
          <rect x="${PL}" y="${PT}" width="${PW}" height="${PH}" fill="none" stroke="var(--border)" stroke-width="1" shape-rendering="crispEdges" />
          ${nodesHtml}
          <text x="${(PL + PW / 2).toFixed(1)}" y="${(H - 5).toFixed(1)}" text-anchor="middle" font-size="${isMob ? 10 : 11}" font-weight="800" fill="var(--muted)">Attack Strength · npxG / Match (Higher →)</text>
          <text x="12" y="${(PT + PH / 2).toFixed(1)}" text-anchor="middle" font-size="${isMob ? 10 : 11}" font-weight="800" fill="var(--muted)" transform="rotate(-90 12 ${(PT + PH / 2).toFixed(1)})">Defense · npxGA / Match (Stronger ↑)</text>
        </svg>
        <div class="tm-tip" id="tm-tip"></div>
      `;
    }

    function computeBounds(rows, cols) {
      const b = {};
      cols.forEach(c => {
        const vals = rows.map(r => r[c.key]).filter(v => typeof v === "number" && Number.isFinite(v)).sort((x, y) => x - y);
        if (vals.length < 4) return;
        b[c.key] = { q20: vals[Math.floor(vals.length * 0.22)], q95: vals[Math.min(vals.length - 1, Math.floor(vals.length * 0.95))] };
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
      if (t < 0.20) return "";
      const alpha = ui.isLight ? (0.06 + t * 0.21) : (0.08 + t * 0.24);
      const col = inv && t > 0.68 ? "color:var(--green);" : "";
      return `background:rgba(16, 185, 129, ${alpha.toFixed(3)});${col}`;
    }

    const pm = () => ui.mode === "pm";
    const f2 = v => Number.isFinite(v) ? v.toFixed(2) : "—";
    const f1 = v => Number.isFinite(v) ? v.toFixed(1) : "—";
    const f0 = v => Number.isFinite(v) ? String(Math.round(v)) : "—";
    const fPct = v => Number.isFinite(v) ? v.toFixed(0) + "%" : "—";
    const fSgn = (v, dec = 2) => {
      if (!Number.isFinite(v)) return "—";
      const s = v >= 0 ? "+" : "";
      const c = v > 0.05 ? "c-green" : (v < -0.05 ? "c-red" : "c-muted");
      return `<span class="${c}">${s}${v.toFixed(dec)}</span>`;
    };
    const fSgnInv = (v, dec = 2) => {
      if (!Number.isFinite(v)) return "—";
      const s = v >= 0 ? "+" : "";
      const c = v < -0.05 ? "c-green" : (v > 0.05 ? "c-red" : "c-muted");
      return `<span class="${c}">${s}${v.toFixed(dec)}</span>`;
    };

    function getColumns() {
      const p = pm();
      const uTxt = p ? " (per match)" : " (total)";
      if (ui.tab === "ovw") {
        return [
          { key: "mp", lbl: "MP", fmt: f0, cls: "c-muted", title: "Matches played in selected range" },
          { key: "pts", lbl: "Pts", fmt: p ? f2 : f0, heat: 1, title: "Actual league points" + uTxt },
          { key: "xpts", lbl: "xPts", fmt: f2, heat: 1, bold: 1, title: "Expected Points (Poisson from xG vs xGA)" + uTxt },
          { key: "xpts_d", lbl: "Pts−xPts", fmt: v => fSgn(v, 2), title: "Actual Pts minus Expected Pts" + uTxt },
          { key: "gf", lbl: "GF", fmt: p ? f2 : f0, title: "Goals scored" + uTxt },
          { key: "xg", lbl: "xG", fmt: f2, title: "Expected goals for" + uTxt },
          { key: "npxg", lbl: "npxG", fmt: f2, heat: 1, title: "Non-penalty expected goals for" + uTxt },
          { key: "ga", lbl: "GA", fmt: p ? f2 : f0, title: "Goals conceded" + uTxt },
          { key: "xga", lbl: "xGA", fmt: f2, title: "Expected goals conceded" + uTxt },
          { key: "npxga", lbl: "npxGA", fmt: f2, heat: 1, inv: 1, title: "Non-penalty expected goals conceded (lower is better)" + uTxt },
          { key: "xgd", lbl: "xGD", fmt: v => fSgn(v, 2), title: "Expected Goal Difference (xG − xGA)" + uTxt },
          { key: "cs_pct", lbl: "CS%", fmt: fPct, heat: 1, title: "Clean sheet percentage" },
          { key: "xcs_pct", lbl: "xCS%", fmt: fPct, heat: 1, title: "Average Poisson Clean Sheet probability exp(-xGA)" },
          { key: "fts_pct", lbl: "FTS%", fmt: fPct, inv: 1, title: "Failed to Score %" },
        ];
      }
      if (ui.tab === "att") {
        return [
          { key: "mp", lbl: "MP", fmt: f0, cls: "c-muted", title: "Matches played in selected range" },
          { key: "gf", lbl: "GF", fmt: p ? f2 : f0, heat: 1, title: "Goals scored" + uTxt },
          { key: "xg", lbl: "xG", fmt: f2, heat: 1, title: "Expected goals for" + uTxt },
          { key: "npxg", lbl: "npxG", fmt: f2, heat: 1, bold: 1, title: "Non-penalty expected goals for" + uTxt },
          { key: "xgot", lbl: "xGOT", fmt: f2, heat: 1, title: "Expected goals on target" + uTxt },
          { key: "g_d", lbl: "G−xG", fmt: v => fSgn(v, 2), title: "Goals minus xG" + uTxt },
          { key: "sh", lbl: "Shots", fmt: p ? f1 : f0, title: "Shots attempted" + uTxt },
          { key: "sot", lbl: "SoT", fmt: p ? f1 : f0, title: "Shots on target" + uTxt },
          { key: "bc", lbl: "Big Ch", fmt: p ? f2 : f0, heat: 1, title: "Big chances created" + uTxt },
          { key: "xg_sh", lbl: "npxG/Sh", fmt: f2, title: "Shot Quality (npxG / Shot)" },
          { key: "pass_pct", lbl: "Pass%", fmt: v => v.toFixed(1) + "%", hideSm: 1, title: "Pass completion %" },
          { key: "fts_pct", lbl: "FTS%", fmt: fPct, inv: 1, title: "Failed to Score %" },
        ];
      }
      return [
        { key: "mp", lbl: "MP", fmt: f0, cls: "c-muted", title: "Matches played in selected range" },
        { key: "ga", lbl: "GA", fmt: p ? f2 : f0, heat: 1, inv: 1, title: "Goals conceded" + uTxt },
        { key: "xga", lbl: "xGA", fmt: f2, heat: 1, inv: 1, title: "Expected goals conceded" + uTxt },
        { key: "npxga", lbl: "npxGA", fmt: f2, heat: 1, inv: 1, bold: 1, title: "Non-penalty expected goals conceded" + uTxt },
        { key: "xgota", lbl: "xGOTA", fmt: f2, heat: 1, inv: 1, title: "Expected goals on target conceded" + uTxt },
        { key: "ga_d", lbl: "GA−xGA", fmt: v => fSgnInv(v, 2), title: "Negative = conceded fewer than expected" + uTxt },
        { key: "cs", lbl: "CS", fmt: f0, heat: 1, title: "Clean sheets" },
        { key: "cs_pct", lbl: "CS%", fmt: fPct, heat: 1, title: "Clean sheet percentage" },
        { key: "xcs_pct", lbl: "xCS%", fmt: fPct, heat: 1, title: "Average Poisson Clean Sheet probability exp(-xGA)" },
        { key: "sh_a", lbl: "Sh Ag", fmt: p ? f1 : f0, inv: 1, title: "Shots conceded" + uTxt },
        { key: "sot_a", lbl: "SoT Ag", fmt: p ? f1 : f0, inv: 1, title: "Shots on target conceded" + uTxt },
        { key: "bc_a", lbl: "BC Ag", fmt: p ? f2 : f0, inv: 1, title: "Big Chances Conceded" + uTxt },
        { key: "opp_dc", lbl: "Opp DC", fmt: p ? f1 : f0, title: "Defensive actions allowed to opponents (Clr+Blk+Int+Tck)" + uTxt },
      ];
    }

    function render() {
      saveUi();
      const app = document.getElementById("app");
      if (!app) return;

      const winW = window.innerWidth || 1200;
      const isMob = winW <= 640;
      const rows = aggregateTeams();
      if (!MATCHES.length || !Object.keys(TEAMS).length || !rows.length) {
        app.innerHTML = `
          <section class="card nav-bar">
            <div class="nav-left">
              <span class="pl-emblem" style="-webkit-mask-image:url('${DATA.pl_icon}');mask-image:url('${DATA.pl_icon}');"></span>
              <span class="nav-title">FPL Team Stats</span>
            </div>
            <div class="upd-meta">Updated: <b>${esc(DATA.updated_at || "—")}</b></div>
          </section>
          <section class="card" style="padding:28px 16px;text-align:center;color:var(--muted);font-weight:600;">
            No team stats available for the selected range.
          </section>
        `;
        updateFrameHeight();
        return;
      }
      const cols = getColumns();
      const bounds = computeBounds(rows, cols);

      const gwSpan = Math.max(1, MAX_GW - 1);
      const gwL = Math.max(0, Math.min(100, ((ui.gwMin - 1) / gwSpan) * 100));
      const gwR = Math.max(gwL, Math.min(100, ((ui.gwMax - 1) / gwSpan) * 100));
      const gwMinOnTop = ui.gwMin >= MAX_GW;
      const gwTxt = ui.gwMin === ui.gwMax ? `GW${ui.gwMin}` : `GW${ui.gwMin}–GW${ui.gwMax}`;
      const isL4 = ui.gwMax === MAX_GW && ui.gwMin === Math.max(1, MAX_GW - 3);
      const isL6 = ui.gwMax === MAX_GW && ui.gwMin === Math.max(1, MAX_GW - 5);
      const isL8 = ui.gwMax === MAX_GW && ui.gwMin === Math.max(1, MAX_GW - 7);
      const isAllGw = ui.gwMin === 1 && ui.gwMax === MAX_GW;

      const thHtml = `
        <th class="l sortable ${ui.sortCol === "name" ? "sorted" : ""}" data-sort="name">Club ${ui.sortCol === "name" ? (ui.sortAsc ? "▲" : "▼") : ""}</th>
        ${cols.map(c => {
          const act = ui.sortCol === c.key;
          const arr = act ? (ui.sortAsc ? "▲" : "▼") : "";
          return `<th class="sortable ${act ? "sorted" : ""} ${c.hideSm ? "hide-sm" : ""}" data-sort="${c.key}" title="${esc(c.title || c.lbl)}">${esc(c.lbl)}${arr ? " " + arr : ""}</th>`;
        }).join("")}
      `;

      const bodyHtml = rows.map((d, i) => {
        const isSel = ui.selTeam === d.short;
        const cells = cols.map(c => {
          const rawVal = d[c.key];
          const txt = c.fmt(rawVal);
          const hs = c.heat ? pillStyle(rawVal, bounds[c.key], Boolean(c.inv)) : "";
          const cls = [c.cls || "", c.bold ? "c-primary" : "", c.hideSm ? "hide-sm" : ""].filter(Boolean).join(" ");
          const inner = hs ? `<span class="h-pill" style="${hs}">${txt}</span>` : txt;
          return `<td class="tabular ${cls}" ${c.bold ? 'style="font-weight:800;"' : ""}>${inner}</td>`;
        }).join("");
        return `
          <tr class="${isSel ? "is-sel" : ""}" data-trow="${esc(d.short)}">
            <td class="l">
              <div class="t-cell">
                <span class="rk tabular">${i + 1}</span>
                ${crestHTML(d.short, 20)}
                <span class="t-name">${esc(d.name)}</span>
                ${!d.cur ? `<span class="prev-tag">25/26</span>` : ""}
              </div>
            </td>
            ${cells}
          </tr>
        `;
      }).join("");

      const tfBadge = ui.tf === "season" ? `${gwTxt}${ui.venue !== "all" ? " · " + ui.venue.toUpperCase() : ""}` : "2 Seasons (25/26 + 26/27)";

      app.innerHTML = `
        <section class="card nav-bar">
          <div class="nav-left">
            <span class="pl-emblem" style="-webkit-mask-image:url('${DATA.pl_icon}');mask-image:url('${DATA.pl_icon}');"></span>
            <span class="nav-title">FPL Team Stats</span>
            <span class="nav-count-pill tabular">${rows.length} clubs</span>
          </div>
          <div class="upd-meta">Updated: <b>${esc(DATA.updated_at)}</b></div>
        </section>

        <section class="card tabs-bar">
          <div class="main-tabs">
            <button type="button" class="${ui.tab === "ovw" ? "active" : ""}" data-tab="ovw">Overview</button>
            <button type="button" class="${ui.tab === "att" ? "active" : ""}" data-tab="att">Attacking</button>
            <button type="button" class="${ui.tab === "def" ? "active" : ""}" data-tab="def">Defensive</button>
          </div>
          <div class="seg">
            <button type="button" class="${ui.mode === "pm" ? "active" : ""}" data-mode="pm">Per Match</button>
            <button type="button" class="${ui.mode === "tot" ? "active" : ""}" data-mode="tot">Totals</button>
          </div>
        </section>

        <section class="card toolbar">
          ${isMob ? `
            <div class="mob-row">
              <div class="seg mob-grow">
                <button type="button" class="${ui.tf === "season" ? "active" : ""}" data-tf="season">This Season</button>
                <button type="button" class="${ui.tf === "2s" ? "active" : ""}" data-tf="2s">2 Seasons</button>
              </div>
              ${ui.tf === "season" ? `
                <div class="seg">
                  <button type="button" class="${ui.venue === "all" ? "active" : ""}" data-venue="all">All</button>
                  <button type="button" class="${ui.venue === "home" ? "active" : ""}" data-venue="home">H</button>
                  <button type="button" class="${ui.venue === "away" ? "active" : ""}" data-venue="away">A</button>
                </div>
              ` : ""}
            </div>
            ${ui.tf === "season" ? `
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
          ` : `
            <div class="ctrl-row">
              <div class="ctrl-grp">
                <span class="lbl">Period</span>
                <div class="seg">
                  <button type="button" class="${ui.tf === "season" ? "active" : ""}" data-tf="season">This Season</button>
                  <button type="button" class="${ui.tf === "2s" ? "active" : ""}" data-tf="2s">This + Prev Season</button>
                </div>
                ${ui.tf === "season" ? `
                  <div class="seg">
                    <button type="button" class="${ui.venue === "all" ? "active" : ""}" data-venue="all">All</button>
                    <button type="button" class="${ui.venue === "home" ? "active" : ""}" data-venue="home">Home</button>
                    <button type="button" class="${ui.venue === "away" ? "active" : ""}" data-venue="away">Away</button>
                  </div>
                ` : ""}
              </div>
              ${ui.tf === "season" ? `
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
          `}
        </section>

        <section class="card chart-card">
          <div class="section-hdr">
            <span>Attack (npxG) vs Defense (npxGA) · ${esc(tfBadge)}</span>
            <span class="c-muted hide-sm">Hover / Tap crest for stats · Click to highlight club</span>
          </div>
          <div class="chart-body" id="tm-chart-wrap">
            ${renderScatter(rows)}
          </div>
        </section>

        <section class="card tbl-card">
          <div class="section-hdr">
            <span>${esc(tfBadge)} · ${ui.mode === "pm" ? "Per Match" : "Totals"}</span>
            <span class="c-muted hide-sm">Click column header to sort · Click club row to highlight</span>
          </div>
          <div class="tbl-wrap">
            <table class="ts-tbl">
              <thead><tr>${thHtml}</tr></thead>
              <tbody>${bodyHtml}</tbody>
            </table>
          </div>
        </section>
      `;

      bindEvents();
      updateFrameHeight();
    }

    function bindEvents() {
      document.querySelectorAll("[data-tab]").forEach(b => b.addEventListener("click", () => {
        ui.tab = b.dataset.tab;
        ui.sortCol = TAB_DEFAULT_SORT[ui.tab] || "xpts";
        ui.sortAsc = (ui.sortCol === "npxga");
        render();
      }));
      document.querySelectorAll("[data-mode]").forEach(b => b.addEventListener("click", () => {
        ui.mode = b.dataset.mode;
        render();
      }));
      document.querySelectorAll("[data-tf]").forEach(b => b.addEventListener("click", () => {
        ui.tf = b.dataset.tf;
        if (ui.tf !== "season") ui.venue = "all";
        render();
      }));
      document.querySelectorAll("[data-venue]").forEach(b => b.addEventListener("click", () => {
        ui.venue = b.dataset.venue;
        render();
      }));
      document.querySelectorAll("[data-gwp]").forEach(b => b.addEventListener("click", () => {
        const v = b.dataset.gwp;
        if (v === "all") { ui.gwMin = 1; ui.gwMax = MAX_GW; }
        else { const n = Number(v); ui.gwMax = MAX_GW; ui.gwMin = Math.max(1, MAX_GW - n + 1); }
        render();
      }));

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
        gMin.addEventListener("change", () => { syncGwUI(true); ui.gwMin = Number(gMin.value); ui.gwMax = Number(gMax.value); render(); });
      }
      if (gMax) {
        gMax.addEventListener("input", () => syncGwUI(false));
        gMax.addEventListener("change", () => { syncGwUI(false); ui.gwMin = Number(gMin.value); ui.gwMax = Number(gMax.value); render(); });
      }

      document.querySelectorAll("th[data-sort]").forEach(th => th.addEventListener("click", () => {
        const col = th.dataset.sort;
        if (ui.sortCol === col) ui.sortAsc = !ui.sortAsc;
        else {
          ui.sortCol = col;
          ui.sortAsc = ["name", "ga", "xga", "npxga", "xgota", "sh_a", "sot_a", "bc_a", "fts_pct"].includes(col);
        }
        render();
      }));
      document.querySelectorAll("tr[data-trow]").forEach(tr => tr.addEventListener("click", () => {
        const ts = tr.dataset.trow;
        ui.selTeam = (ui.selTeam === ts) ? null : ts;
        render();
      }));

      // Scatter hover tooltip + click crest highlight
      const wrap = document.getElementById("tm-chart-wrap");
      const tip = document.getElementById("tm-tip");
      if (wrap && tip) {
        const showTip = (idx, clientX, clientY) => {
          const d = CHART_ROWS[idx];
          if (!d) return;
          tip.innerHTML = `
            <div class="tip-hdr">${crestHTML(d.short, 20)}<span>${esc(d.full || d.name)} (${d.mp} MP)</span></div>
            <div class="tip-grid">
              <div class="tip-kv"><span class="tip-k">npxG / M</span><span class="tip-v tabular c-primary">${d.att_pm.toFixed(2)}</span></div>
              <div class="tip-kv"><span class="tip-k">npxGA / M</span><span class="tip-v tabular">${d.def_pm.toFixed(2)}</span></div>
              <div class="tip-kv"><span class="tip-k">GF / xG</span><span class="tip-v tabular">${(d.gf * (pm() ? 1 : 1/d.mp)).toFixed(2)} / ${(d.xg * (pm() ? 1 : 1/d.mp)).toFixed(2)}</span></div>
              <div class="tip-kv"><span class="tip-k">GA / xGA</span><span class="tip-v tabular">${(d.ga * (pm() ? 1 : 1/d.mp)).toFixed(2)} / ${(d.xga * (pm() ? 1 : 1/d.mp)).toFixed(2)}</span></div>
              <div class="tip-kv"><span class="tip-k">CS% / xCS%</span><span class="tip-v tabular">${d.cs_pct.toFixed(0)}% / ${d.xcs_pct.toFixed(0)}%</span></div>
              <div class="tip-kv"><span class="tip-k">FTS%</span><span class="tip-v tabular">${d.fts_pct.toFixed(0)}%</span></div>
            </div>
          `;
          tip.style.display = "block";
          const box = wrap.getBoundingClientRect();
          const tipW = tip.offsetWidth || 225;
          const tipH = tip.offsetHeight || 110;
          let leftPx = (clientX - box.left) + 14;
          if (leftPx + tipW > box.width - 8) leftPx = (clientX - box.left) - tipW - 14;
          leftPx = Math.max(6, Math.min(box.width - tipW - 6, leftPx));
          let topPx = (clientY - box.top) - tipH / 2;
          topPx = Math.max(6, Math.min(box.height - tipH - 6, topPx));
          tip.style.left = Math.round(leftPx) + "px";
          tip.style.top = Math.round(topPx) + "px";
        };
        const hideTip = () => { tip.style.display = "none"; };
        wrap.querySelectorAll(".tm-node").forEach(g => {
          g.addEventListener("mouseenter", ev => showTip(Number(g.dataset.ti), ev.clientX, ev.clientY));
          g.addEventListener("mousemove", ev => showTip(Number(g.dataset.ti), ev.clientX, ev.clientY));
          g.addEventListener("mouseleave", hideTip);
          g.addEventListener("pointerdown", ev => {
            if (ev.pointerType !== "mouse") showTip(Number(g.dataset.ti), ev.clientX, ev.clientY);
          }, { passive: true });
          g.addEventListener("click", ev => {
            ev.stopPropagation();
            const ts = g.dataset.ts;
            ui.selTeam = (ui.selTeam === ts) ? null : ts;
            render();
          });
        });
        wrap.addEventListener("mouseleave", hideTip);
        wrap.addEventListener("click", hideTip);
      }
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
    try:
        stats_data = load_team_stats_bundle()
        meta = load_fpl_metadata()
    except Exception as e:
        render_api_error("FPL Team Stats", e)
        st.stop()
    raw_upd = stats_data.get("generated_at") or meta.get("scraped_at") or meta.get("last_updated_players") or meta.get("last_updated")
    upd_str = _format_updated_ts(raw_upd)
    render_data_health_banner(raw_upd, sla_minutes=90, label="FPL Team Stats", data_empty=not bool(stats_data.get("teams")))

    bundle = {
        "updated_at": upd_str,
        "pl_icon": PL_ICON_URI,
        "max_gw": int(stats_data.get("max_gw") or 15),
        "teams": stats_data.get("teams") or {},
        "matches": stats_data.get("matches") or [],
    }
    bundle_json = json.dumps(bundle, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    html_str = inject_tz_cookie_sync(HTML_TEMPLATE.replace("__BUNDLE_JSON__", bundle_json))
    components.html(html_str, height=1720, scrolling=False)


if __name__ == "__main__":
    main()
