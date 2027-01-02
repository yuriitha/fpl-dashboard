import ctypes
import gc
import gzip
import json
import math
import os
import re
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

def _inject_page_chrome_css():
    st.markdown("""
    <style>
        html, body, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
            overscroll-behavior: none !important;
        }
        [data-testid="stHeaderActionElements"], a.header-anchor {
            display: none !important;
        }
        .block-container,
        [data-testid="stMainBlockContainer"] {
            padding-top: 3.4rem !important;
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
                padding-top: 2.8rem !important;
            }
        }
        @media (max-width: 640px) {
            .block-container,
            [data-testid="stMainBlockContainer"] {
                padding-top: 3.4rem !important;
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
""", unsafe_allow_html=True)


from fpl_common import (
    API_BASE,
    api_get,
    api_head,
    api_read_parquet,
    format_ts_user,
    get_user_tz,
    get_user_tz_name,
    inject_tz_cookie_sync,
    render_api_error,
    render_data_health_banner,
    run_parallel,
    to_user_tz,
)


def resolve_team_colors(
    code: str,
    cl: str,
    cd: str,
    color_overrides: dict[str, tuple[str, str]] | None = None,
) -> tuple[str, str]:
    c_str = str(code)
    if color_overrides and c_str in color_overrides:
        return color_overrides[c_str]
    return cl, cd


def _team_colors_file_sig() -> tuple[str, int, int]:
    """Return (path, mtime_int, size) for active team_colors.csv to auto-invalidate cache."""
    base_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
    for p in [
        os.path.join(base_dir, "team_colors.csv"),
        os.path.join(base_dir, "..", "team_colors.csv"),
        os.path.join(base_dir, "..", "..", "streamlit", "team_colors.csv"),
        os.path.join(base_dir, "..", "..", "Team Strength Model", "team_colors.csv"),
    ]:
        if os.path.exists(p):
            st_info = os.stat(p)
            return (p, int(st_info.st_mtime), int(st_info.st_size))
    return ("", 0, 0)


def team_logo_url(team_name: str, code: str, by_name: dict, by_code: dict) -> str:
    t_str = str(team_name).strip()
    fid = by_name.get(t_str) or by_name.get(t_str.lower()) or by_code.get(str(code).strip().upper())
    if fid:
        return f"https://images.fotmob.com/image_resources/logo/teamlogo/{int(fid)}.png"
    return ""


@st.cache_data(ttl=86400, max_entries=4)
def load_fotmob_team_ids(
    ver: int = 3,
    fallback_ids: tuple[tuple[str, int], ...] = (),
    file_sig: tuple[str, int, int] = ("", 0, 0),
):
    by_name: dict[str, int] = {}
    abbr_fids: dict[str, set[int]] = {}
    base_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
    for p in [
        os.path.join(base_dir, "team_colors.csv"),
        os.path.join(base_dir, "..", "team_colors.csv"),
        os.path.join(base_dir, "..", "..", "streamlit", "team_colors.csv"),
        os.path.join(base_dir, "..", "..", "Team Strength Model", "team_colors.csv"),
    ]:
        if os.path.exists(p):
            try:
                df_c = pd.read_csv(p)
                if "fotmob_id" in df_c.columns:
                    for r in df_c.to_dict("records"):
                        raw_fid = r.get("fotmob_id")
                        if pd.isna(raw_fid) or str(raw_fid).strip() == "":
                            continue
                        try:
                            fid = int(float(raw_fid))
                        except (TypeError, ValueError):
                            continue
                        t_name = str(r.get("team_name", "")).strip()
                        abbr = str(r.get("abbr", "")).strip().upper()
                        if t_name:
                            by_name[t_name] = fid
                            by_name[t_name.lower()] = fid
                        if abbr:
                            abbr_fids.setdefault(abbr, set()).add(fid)
                    if by_name:
                        break
            except Exception:
                pass
    # Only populate global by_code for unambiguous abbreviations (single distinct fotmob_id)
    by_code: dict[str, int] = {
        ab: next(iter(fids))
        for ab, fids in abbr_fids.items()
        if len(fids) == 1
    }
    for k, v in fallback_ids:
        by_code[str(k).strip().upper()] = int(v)
    return by_name, by_code


@st.cache_data(ttl=86400, max_entries=2)
def _load_team_colors_maps(
    colors_sig: tuple[str, int, int] = ("", 0, 0),
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    code_map: dict[str, str] = {}
    light_map: dict[str, str] = {}
    dark_map: dict[str, str] = {}
    base_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
    for p in [
        os.path.join(base_dir, "team_colors.csv"),
        os.path.join(base_dir, "..", "team_colors.csv"),
        os.path.join(base_dir, "..", "..", "streamlit", "team_colors.csv"),
        os.path.join(base_dir, "..", "..", "Team Strength Model", "team_colors.csv"),
    ]:
        if os.path.exists(p):
            try:
                df_c = pd.read_csv(p)
                for r in df_c.to_dict("records"):
                    t_name = str(r["team_name"]).strip()
                    _abbr_raw = r.get("abbr")
                    _cl_raw = r.get("color_light", r.get("color"))
                    _cd_raw = r.get("color_dark", r.get("color"))
                    code_map[t_name] = (str(_abbr_raw).strip().upper() if pd.notna(_abbr_raw) and str(_abbr_raw).strip() else t_name[:3].upper())
                    light_map[t_name] = (str(_cl_raw).strip() if pd.notna(_cl_raw) and str(_cl_raw).strip() else "#64748b")
                    dark_map[t_name] = (str(_cd_raw).strip() if pd.notna(_cd_raw) and str(_cd_raw).strip() else "#94a3b8")
                if code_map:
                    break
            except Exception:
                pass
    return code_map, light_map, dark_map


UEFA_CODE_OVERRIDES: dict[str, str] = {
    "Auxerre": "AUX",
    "Dynamo Brest": "DBR",
    "Inter Escaldes": "IES",
    "Levadia": "LVD",
    "Levante": "LVT",
    "Levski Sofia": "LSF",
    "Valletta": "VLT",
    "Valur": "VLR",
    "Bala": "BLA",
    "Balzan FC": "BLZ",
    "Basaksehir": "IBK",
    "Brann": "BRN",
    "Celta Vigo": "CLV",
    "Celje": "CLJ",
    "Din. Minsk": "DMN",
    "Dinamo Batumi": "DBA",
    "Dundalk": "DDK",
    "Floriana": "FLR",
    "Folgore": "FLG",
    "Linfield": "LNF",
    "Maritimo": "MRT",
    "Metalurgi Rustavi": "MRU",
    "Partizani": "PRZ",
    "Renova": "RNV",
    "Shakhtyor Soligorsk": "SHS",
    "Shamakhi": "SHM",
    "Shamrock Rovers": "SHR",
    "Sloboda Tuzla": "SLT",
    "Slovacko": "SLV",
    "Spartak Moscow": "SPM",
    "Spartak Trnava": "SPT",
    "Spartaks Jurmala": "SPJ",
    "Sporting Vaslui": "SPV",
    "St Josephs": "SJO",
    "Stjarnan": "STR",
    "Vitoria Guimaraes": "VTG",
    "Wolfsberger AC": "WAC",
}


def _series_to_epoch_sec(s: pd.Series) -> np.ndarray:
    if s.empty:
        return np.zeros(0, dtype="int64")
    epoch = pd.Timestamp("1970-01-01", tz="UTC") if getattr(s.dt, "tz", None) is not None else pd.Timestamp("1970-01-01")
    return (s - epoch).dt.total_seconds().fillna(0).astype("int64").to_numpy()


def apply_team_code_and_color_fallbacks(df: pd.DataFrame, is_uefa: bool = False) -> pd.DataFrame:
    code_map, light_map, dark_map = _load_team_colors_maps(_team_colors_file_sig())
    eff_is_uefa = bool(is_uefa)
    if not eff_is_uefa and "country" in df.columns and not df.empty:
        c_non_na = df["country"].dropna()
        if not c_non_na.empty and (c_non_na == "Europe").all():
            eff_is_uefa = True
    eff_code_map = {**code_map, **UEFA_CODE_OVERRIDES} if eff_is_uefa else code_map

    h_code_new = df["home_team"].map(eff_code_map)
    a_code_new = df["away_team"].map(eff_code_map)

    if "home_team_code" not in df.columns:
        df["home_team_code"] = h_code_new.fillna(df["home_team"].str[:3].str.upper())
    else:
        existing_h = df["home_team_code"].fillna("").replace("", pd.NA)
        df["home_team_code"] = h_code_new.combine_first(existing_h).fillna(df["home_team"].str[:3].str.upper())

    if "away_team_code" not in df.columns:
        df["away_team_code"] = a_code_new.fillna(df["away_team"].str[:3].str.upper())
    else:
        existing_a = df["away_team_code"].fillna("").replace("", pd.NA)
        df["away_team_code"] = a_code_new.combine_first(existing_a).fillna(df["away_team"].str[:3].str.upper())

    for col, fallback_map, src_col in [
        ("home_color_light", light_map, "home_team"),
        ("home_color_dark", dark_map, "home_team"),
        ("away_color_light", light_map, "away_team"),
        ("away_color_dark", dark_map, "away_team"),
    ]:
        mapped = df[src_col].map(fallback_map)
        if col not in df.columns:
            df[col] = mapped.fillna("#64748b" if "light" in col else "#94a3b8")
        else:
            existing_c = df[col].replace("#CCCCCC", pd.NA)
            df[col] = mapped.combine_first(existing_c).fillna("#64748b" if "light" in col else "#94a3b8")

    return df


def _league_slug_from_div_key(div_key: str, league_name: str = "") -> str:
    parts = str(div_key or "").split("__")
    country = parts[0] if len(parts) >= 1 else ""
    league = league_name or (parts[1] if len(parts) >= 2 else "")
    return re.sub(r"[^a-z0-9]+", "_", f"{country}_{league}".lower()).strip("_")


def _fetch_league_strength_version(div_key: str, fixtures_endpoint: str):
    slug = _league_slug_from_div_key(div_key)
    try:
        qs = urlencode({"div_key": div_key, "fixtures_endpoint": fixtures_endpoint, "slug": slug})
        v_resp = api_get(f"{API_BASE}/team_strength_version?{qs}", timeout=4)
        if v_resp.status_code == 200:
            v_json = v_resp.json() or {}
            ver = {
                k: v_json.get(k)
                for k in (
                    "div_scraped",
                    "ts_etag",
                    "ts_lm",
                    "ts_len",
                    "fix_etag",
                    "fix_lm",
                    "fix_len",
                )
                if v_json.get(k) is not None
            }
            if ver:
                return json.dumps(ver, sort_keys=True, ensure_ascii=False)
    except Exception:
        pass
    ver = {}
    try:
        meta_resp = api_get(f"{API_BASE}/team_strength_metadata", timeout=4)
        if meta_resp.status_code == 200:
            meta_json = meta_resp.json()
            div_data = meta_json.get("divisions", {}).get(div_key, {})
            if div_data.get("last_scraped") is not None:
                ver["div_scraped"] = div_data.get("last_scraped")
    except Exception:
        pass
    if slug:
        try:
            ts_resp = api_head(f"{API_BASE}/team_strength_model/{slug}", timeout=3)
            if ts_resp.status_code == 200:
                ver["ts_etag"] = ts_resp.headers.get("ETag")
                ver["ts_lm"] = ts_resp.headers.get("Last-Modified")
                ver["ts_len"] = ts_resp.headers.get("Content-Length")
        except Exception:
            pass
    try:
        fix_resp = api_head(f"{API_BASE}{fixtures_endpoint}", timeout=3)
        if fix_resp.status_code == 200:
            ver["fix_etag"] = fix_resp.headers.get("ETag")
            ver["fix_lm"] = fix_resp.headers.get("Last-Modified")
            ver["fix_len"] = fix_resp.headers.get("Content-Length")
    except Exception:
        pass
    return json.dumps(ver, sort_keys=True, ensure_ascii=False) if ver else None


def _format_updated_ts(dt_raw) -> str:
    dt = pd.to_datetime(dt_raw, errors="coerce")
    if pd.isna(dt):
        return ""
    add_min = (5 - (dt.minute % 5)) % 5
    dt_rounded = dt.replace(second=0, microsecond=0) + pd.Timedelta(minutes=add_min)
    return f"{dt_rounded.strftime('%a')}, {dt_rounded.day} {dt_rounded.strftime('%b %H:%M')}"


_LEAGUE_PARQUET_COLS = [
    "match_date", "country", "league", "season",
    "home_team", "home_team_id", "away_team", "away_team_id",
    "match_result", "venue", "city", "is_cross_tier", "anchor",
    "home_cs_odds", "away_cs_odds",
    "home_rating_att", "home_rating_def", "away_rating_att", "away_rating_def",
    "home_scaling", "away_scaling",
    "home_rating_att_post", "home_rating_def_post", "away_rating_att_post", "away_rating_def_post",
    "home_xg", "away_xg", "home_xg_odds", "away_xg_odds",
    "home_delta", "away_delta", "home_cs", "away_cs",
]

_SNAPSHOT_PARQUET_COLS = [
    "timestamp", "country", "league", "team_id", "team_name",
    "att_live", "def_live", "overall_live",
]


def _release_pyarrow_memory() -> None:
    try:
        import pyarrow as pa
        pa.default_memory_pool().release_unused()
    except Exception:
        pass


_BUNDLE_BUILD_SEMAPHORE = threading.Semaphore(1)


def _trim_memory() -> None:
    gc.collect()
    _release_pyarrow_memory()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


def _downcast_floats(df: pd.DataFrame) -> pd.DataFrame:
    if df is not None and not df.empty:
        f64_cols = df.select_dtypes(include=["float64"]).columns
        if len(f64_cols) > 0:
            df[f64_cols] = df[f64_cols].astype("float32")
    return df


def _read_parquet_pruned(source, columns: list[str]) -> pd.DataFrame:
    if isinstance(source, str) and source.startswith(("http://", "https://")):
        df = api_read_parquet(source, columns=columns)
    else:
        try:
            df = pd.read_parquet(source, columns=columns)
        except Exception:
            df = pd.read_parquet(source)
            keep = [c for c in columns if c in df.columns]
            if keep:
                df = df[keep].copy()
    _downcast_floats(df)
    _release_pyarrow_memory()
    return df


def load_data(league_name: str, div_key: str, cache_ver: int = 3, version_key: str | None = None):
    slug = _league_slug_from_div_key(div_key, league_name)
    df = None
    if slug:
        for attempt in range(2):
            try:
                df = _read_parquet_pruned(f"{API_BASE}/team_strength_model/{slug}", _LEAGUE_PARQUET_COLS)
                break
            except Exception:
                df = None
                if attempt == 0:
                    time.sleep(0.5)
    if df is None:
        base_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
        for local_lp in (
            os.path.join(base_dir, "..", "streamlit", "team_strength_leagues", f"{slug}.parquet"),
            os.path.join(base_dir, "..", "..", "streamlit", "team_strength_leagues", f"{slug}.parquet"),
            f"/opt/streamlit/team_strength_leagues/{slug}.parquet",
        ):
            if slug and os.path.exists(local_lp):
                df = _read_parquet_pruned(local_lp, _LEAGUE_PARQUET_COLS)
                break
    if df is None:
        raise RuntimeError(f"Could not load league parquet for {slug or league_name}")

    df = df[df["league"] == league_name].copy()
    _dk_country = str(div_key).split("__")[0] if div_key else ""
    if _dk_country and "country" in df.columns:
        df = df[df["country"] == _dk_country].copy()
    df = apply_team_code_and_color_fallbacks(df, is_uefa=(_dk_country == "Europe"))

    last_update_str = ""
    try:
        v_resp = api_get(f"{API_BASE}/team_strength_version?{urlencode({'div_key': div_key})}", timeout=3)
        if v_resp.status_code == 200:
            v_json = v_resp.json() or {}
            dt_raw = v_json.get("div_scraped") or v_json.get("last_scraped_at") or v_json.get("last_processed_date")
            if dt_raw:
                last_update_str = str(dt_raw)
    except Exception:
        pass
    if not last_update_str:
        try:
            meta_resp = api_get(f"{API_BASE}/team_strength_metadata", timeout=3)
            if meta_resp.status_code == 200:
                meta_json = meta_resp.json()
                div_data = meta_json.get("divisions", {}).get(div_key, {})
                dt_raw = div_data.get("last_scraped") or meta_json.get("last_scraped_at") or meta_json.get("last_processed_date")
                if dt_raw:
                    last_update_str = str(dt_raw)
        except Exception:
            pass

    if not last_update_str and "match_date" in df.columns:
        played = df.dropna(subset=["match_result"])
        if not played.empty:
            last_update_str = str(played["match_date"].max())

    return df, last_update_str or "Recent"


def load_fixtures_model(fixtures_endpoint: str, fixtures_local_filename: str, version_key: str | None = None):
    try:
        df = api_read_parquet(f"{API_BASE}{fixtures_endpoint}")
        _release_pyarrow_memory()
        return df
    except Exception:
        base_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
        for rel in (
            f"/opt/streamlit/calendars/{fixtures_local_filename}",
            os.path.join(base_dir, "..", "streamlit", "calendars", fixtures_local_filename),
            os.path.join(base_dir, "..", "..", "streamlit", "calendars", fixtures_local_filename),
            os.path.join(base_dir, "..", "streamlit", fixtures_local_filename),
            os.path.join(base_dir, "..", "..", "streamlit", fixtures_local_filename),
        ):
            if os.path.exists(rel):
                df = pd.read_parquet(rel)
                _release_pyarrow_memory()
                return df
        return pd.DataFrame()


def load_historical_calendar(historical_slug: str, cache_ver: int = 6) -> pd.DataFrame:
    if not historical_slug:
        return pd.DataFrame()
    try:
        df = api_read_parquet(f"{API_BASE}/historical_calendar/{historical_slug}")
        _release_pyarrow_memory()
        return df
    except Exception:
        base_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
        for rel in (
            f"/opt/streamlit/calendars/historical_calendars/{historical_slug}_history.parquet",
            os.path.join(base_dir, "..", "streamlit", "calendars", "historical_calendars", f"{historical_slug}_history.parquet"),
            os.path.join(base_dir, "..", "..", "streamlit", "calendars", "historical_calendars", f"{historical_slug}_history.parquet"),
            os.path.join(base_dir, "..", "streamlit", "historical_calendars", f"{historical_slug}_history.parquet"),
            os.path.join(base_dir, "..", "..", "streamlit", "historical_calendars", f"{historical_slug}_history.parquet"),
            f"/opt/streamlit/historical_calendars/{historical_slug}_history.parquet",
        ):
            if os.path.exists(rel):
                df = pd.read_parquet(rel)
                _release_pyarrow_memory()
                return df
        return pd.DataFrame()


def load_ratings_snapshots(country: str, league_name: str, version_key: str | None = None) -> pd.DataFrame:
    qs = urlencode({"country": country, "league": league_name})
    df = None
    try:
        df = api_read_parquet(f"{API_BASE}/ratings_snapshots?{qs}")
    except Exception:
        for rel in (
            "/opt/streamlit/ratings_snapshots.parquet",
            "/opt/streamlit/Team Strength Model/ratings_snapshots.parquet",
        ):
            if os.path.exists(rel):
                try:
                    df = pd.read_parquet(
                        rel,
                        columns=_SNAPSHOT_PARQUET_COLS,
                        filters=[("country", "=", country), ("league", "=", league_name)],
                    )
                    break
                except Exception:
                    pass
    if df is None or df.empty:
        _release_pyarrow_memory()
        return pd.DataFrame()
    for col in ("att_live", "def_live", "overall_live"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("float32")
    _release_pyarrow_memory()
    return df


def _extract_neutral_sc(df_src: pd.DataFrame | None, fallback: float = 0.75) -> float:
    if df_src is None or df_src.empty:
        return fallback
    if "home_scaling" not in df_src.columns or "away_scaling" not in df_src.columns:
        return fallback
    hs = pd.to_numeric(df_src["home_scaling"], errors="coerce")
    as_ = pd.to_numeric(df_src["away_scaling"], errors="coerce")
    valid = (hs > 0) & (as_ > 0)
    if not valid.any():
        return fallback
    last_idx = valid[valid].index[-1]
    return round(math.sqrt(float(hs.loc[last_idx]) * float(as_.loc[last_idx])), 4)


_WD_SHORT = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MON_SHORT = ("", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _fast_iso_dates(dt_s: pd.Series) -> list[str]:
    return [
        f"{y:04d}-{m:02d}-{d:02d}"
        for y, m, d in zip(dt_s.dt.year.tolist(), dt_s.dt.month.tolist(), dt_s.dt.day.tolist())
    ]


def _fast_iso_mins(dt_s: pd.Series) -> list[str]:
    return [
        f"{y:04d}-{m:02d}-{d:02d} {hh:02d}:{mm:02d}"
        for y, m, d, hh, mm in zip(
            dt_s.dt.year.tolist(),
            dt_s.dt.month.tolist(),
            dt_s.dt.day.tolist(),
            dt_s.dt.hour.tolist(),
            dt_s.dt.minute.tolist(),
        )
    ]


def _fast_disp_pair(dt_s: pd.Series, pad_day: bool = True) -> tuple[list[str], list[str]]:
    wds = dt_s.dt.dayofweek.tolist()
    ds = dt_s.dt.day.tolist()
    ms = dt_s.dt.month.tolist()
    hhs = dt_s.dt.hour.tolist()
    mms = dt_s.dt.minute.tolist()
    wd_t, mon_t = _WD_SHORT, _MON_SHORT
    if pad_day:
        d_str = [f"{wd_t[w]}, {d:02d} {mon_t[m]} · {hh:02d}:{mm:02d}" for w, d, m, hh, mm in zip(wds, ds, ms, hhs, mms)]
        d_short = [f"{d:02d} {mon_t[m]} · {hh:02d}:{mm:02d}" for d, m, hh, mm in zip(ds, ms, hhs, mms)]
    else:
        d_str = [f"{wd_t[w]}, {d} {mon_t[m]} · {hh:02d}:{mm:02d}" for w, d, m, hh, mm in zip(wds, ds, ms, hhs, mms)]
        d_short = [f"{d} {mon_t[m]} · {hh:02d}:{mm:02d}" for d, m, hh, mm in zip(ds, ms, hhs, mms)]
    return d_str, d_short


def _build_season_archive(df_all: pd.DataFrame, current_season: str, df_hist_cal: pd.DataFrame | None, user_tz=None) -> dict:
    """Build compact per-season archives for historical seasons present in FotMob calendars."""
    if df_hist_cal is None or df_hist_cal.empty or df_all is None or df_all.empty:
        return {}
    if "season" not in df_all.columns or "season" not in df_hist_cal.columns:
        return {}

    def _round_list(df_src: pd.DataFrame, col: str, nd: int, default_val: float = 0.0) -> list[float]:
        n = len(df_src)
        if col not in df_src.columns:
            return [default_val] * n
        arr = np.round(pd.to_numeric(df_src[col], errors="coerce").to_numpy(dtype=float), nd)
        if np.isnan(arr).any():
            arr = np.where(np.isnan(arr), default_val, arr)
        return arr.tolist()

    def _round_nullable_list(df_src: pd.DataFrame, col: str, nd: int) -> list[float | None]:
        n = len(df_src)
        if col not in df_src.columns:
            return [None] * n
        arr = np.round(pd.to_numeric(df_src[col], errors="coerce").to_numpy(dtype=float), nd)
        if np.isnan(arr).any():
            return [None if v != v else float(v) for v in arr.tolist()]
        return arr.tolist()

    def _round_opt_list(df_src: pd.DataFrame, col: str, nd: int, fallbacks: list[float]) -> list[float]:
        n = len(df_src)
        if col not in df_src.columns:
            return fallbacks
        arr = np.round(pd.to_numeric(df_src[col], errors="coerce").to_numpy(dtype=float), nd)
        if np.isnan(arr).any():
            out = arr.tolist()
            for i, v in enumerate(out):
                if v != v:
                    out[i] = fallbacks[i]
            return out
        return arr.tolist()

    # Single-pass preparation across all seasons (avoids 16× PyArrow slicing and 71× dt.strftime)
    _work_cols = [
        c for c in (
            "season", "match_date", "home_team", "away_team",
            "home_team_code", "away_team_code", "is_cross_tier", "match_result",
            "home_scaling", "away_scaling",
            "home_xg", "away_xg", "home_xg_odds", "away_xg_odds",
            "home_delta", "away_delta", "home_cs", "away_cs",
            "home_rating_att", "home_rating_def", "away_rating_att", "away_rating_def",
            "home_rating_att_post", "home_rating_def_post", "away_rating_att_post", "away_rating_def_post",
        )
        if c in df_all.columns
    ]
    df_work = df_all[_work_cols].copy()
    df_work["_season_str"] = df_work["season"].astype(str)
    df_work["match_dt"] = pd.to_datetime(df_work["match_date"], errors="coerce")
    df_work = df_work.dropna(subset=["match_dt"]).reset_index(drop=True)
    if df_work.empty:
        return {}

    is_uefa_arch = False
    if "country" in df_all.columns and not df_all.empty:
        c_vals = df_all["country"].dropna()
        is_uefa_arch = (not c_vals.empty) and (str(c_vals.iloc[0]) == "Europe")

    try:
        if df_work["match_dt"].dt.tz is None:
            m_kyiv = df_work["match_dt"].dt.tz_localize("Europe/Kyiv", nonexistent="shift_forward", ambiguous="NaT")
            m_utc = m_kyiv.dt.tz_convert("UTC")
        else:
            m_kyiv = df_work["match_dt"]
            m_utc = m_kyiv.dt.tz_convert("UTC")
        df_work["ts_utc"] = _series_to_epoch_sec(m_utc)
    except Exception:
        m_kyiv = df_work["match_dt"]
        df_work["ts_utc"] = _series_to_epoch_sec(df_work["match_dt"])

    if user_tz is not None:
        try:
            disp_dt = m_kyiv.dt.tz_convert(user_tz).fillna(df_work["match_dt"])
        except Exception:
            disp_dt = df_work["match_dt"]
    else:
        disp_dt = df_work["match_dt"]
    df_work["_iso_min"] = _fast_iso_mins(disp_dt)

    has_ct = "is_cross_tier" in df_work.columns
    if has_ct:
        df_work["_is_ct"] = df_work["is_cross_tier"].fillna(False).astype(bool)
    else:
        df_work["_is_ct"] = False

    df_by_season: dict[str, pd.DataFrame] = {
        str(k): grp for k, grp in df_work.groupby("_season_str", sort=False)
    }
    all_seasons_asc = sorted(df_by_season.keys())
    season_teams_map: dict[str, set[str]] = {}
    for s_val, grp in df_by_season.items():
        reg = grp[~grp["_is_ct"]] if has_ct else grp
        codes = {str(x).strip() for x in reg["home_team_code"].dropna().tolist()} | {
            str(x).strip() for x in reg["away_team_code"].dropna().tolist()
        }
        codes.discard("")
        season_teams_map[s_val] = codes

    cal_work = df_hist_cal.copy()
    cal_work["_season_str"] = cal_work["season"].astype(str)
    ko_utc = pd.to_datetime(cal_work["kickoff_time"], errors="coerce", utc=True)
    cal_work["_ko_ts"] = _series_to_epoch_sec(ko_utc)
    cal_by_season: dict[str, pd.DataFrame] = {
        str(k): grp for k, grp in cal_work.groupby("_season_str", sort=False)
    }

    if is_uefa_arch:
        for s_val, cal_grp in cal_by_season.items():
            if s_val not in df_by_season:
                continue
            pos_ts = cal_grp["_ko_ts"][cal_grp["_ko_ts"] > 0]
            if not pos_ts.empty:
                min_cal_ts = int(pos_ts.min())
                grp_f = df_by_season[s_val]
                grp_f = grp_f[grp_f["ts_utc"] >= min_cal_ts - 5 * 86400]
                if not grp_f.empty:
                    df_by_season[s_val] = grp_f
                    reg_f = grp_f[~grp_f["_is_ct"]] if has_ct else grp_f
                    codes_f = {str(x).strip() for x in reg_f["home_team_code"].dropna().tolist()} | {
                        str(x).strip() for x in reg_f["away_team_code"].dropna().tolist()
                    }
                    codes_f.discard("")
                    season_teams_map[s_val] = codes_f

    cur_s = str(current_season or "")
    cal_seasons = sorted(cal_by_season.keys(), reverse=True)
    archive: dict[str, dict] = {}

    for s in cal_seasons:
        if s == cur_s or s not in season_teams_map:
            continue
        df_s = df_by_season.get(s)
        cal_s = cal_by_season.get(s)
        if df_s is None or df_s.empty or cal_s is None or cal_s.empty:
            continue
        df_s = df_s.sort_values(["match_dt", "home_team", "away_team"])
        n_df = len(df_s)

        hc_arr = [str(x).strip() if x is not None else "" for x in df_s["home_team_code"].tolist()]
        ac_arr = [str(x).strip() if x is not None else "" for x in df_s["away_team_code"].tolist()]
        ts_arr = df_s["ts_utc"].tolist()
        dt_arr = df_s["match_dt"].tolist()
        is_ct_arr = df_s["_is_ct"].tolist()
        iso_min_arr = df_s["_iso_min"].tolist()

        pair_to_df: dict[tuple[str, str], list[int]] = {}
        for idx, (hc, ac) in enumerate(zip(hc_arr, ac_arr)):
            pair_to_df.setdefault((hc, ac), []).append(idx)

        c_hc_arr = [str(x).strip() if x is not None else "" for x in cal_s["team_h_code"].tolist()]
        c_ac_arr = [str(x).strip() if x is not None else "" for x in cal_s["team_a_code"].tolist()]
        c_ko_arr = cal_s["_ko_ts"].tolist()
        c_ev_arr = [str(x).strip() if x is not None else "" for x in cal_s["event"].tolist()]
        c_rl_arr = (
            [str(x).strip() if (x is not None and pd.notna(x)) else "" for x in cal_s["round_label"].tolist()]
            if "round_label" in cal_s.columns
            else [""] * len(cal_s)
        )

        candidates = []
        for c_idx, (hc, ac, kts_raw) in enumerate(zip(c_hc_arr, c_ac_arr, c_ko_arr)):
            kts = int(kts_raw or 0)
            for d_idx in pair_to_df.get((hc, ac), ()):
                candidates.append((abs(kts - ts_arr[d_idx]), c_idx, d_idx))
        candidates.sort(key=lambda x: x[0])

        used_cal: set[int] = set()
        used_df: set[int] = set()
        df_to_cal: dict[int, int] = {}
        for _, c_idx, d_idx in candidates:
            if c_idx in used_cal or d_idx in used_df:
                continue
            used_cal.add(c_idx)
            used_df.add(d_idx)
            df_to_cal[d_idx] = c_idx

        # Pass 2: fallback for neutral-venue finals / swapped home-away within 3 days
        swap_candidates = []
        for c_idx, (hc, ac, kts_raw) in enumerate(zip(c_hc_arr, c_ac_arr, c_ko_arr)):
            if c_idx in used_cal:
                continue
            kts = int(kts_raw or 0)
            for d_idx in pair_to_df.get((ac, hc), ()):
                if d_idx in used_df:
                    continue
                diff = abs(kts - ts_arr[d_idx])
                if diff <= 3 * 86400:
                    swap_candidates.append((diff, c_idx, d_idx))
        swap_candidates.sort(key=lambda x: x[0])
        for _, c_idx, d_idx in swap_candidates:
            if c_idx in used_cal or d_idx in used_df:
                continue
            used_cal.add(c_idx)
            used_df.add(d_idx)
            df_to_cal[d_idx] = c_idx

        if len(df_to_cal) / max(n_df, 1) < 0.80:
            continue

        # Season-opening post-preseason pre-match ratings per regular-season team (before GW 1)
        s_team_set = season_teams_map[s]
        h_att_pre = pd.to_numeric(df_s["home_rating_att"], errors="coerce").to_numpy(dtype=float) if "home_rating_att" in df_s.columns else np.full(n_df, np.nan)
        h_def_pre = pd.to_numeric(df_s["home_rating_def"], errors="coerce").to_numpy(dtype=float) if "home_rating_def" in df_s.columns else np.full(n_df, np.nan)
        a_att_pre = pd.to_numeric(df_s["away_rating_att"], errors="coerce").to_numpy(dtype=float) if "away_rating_att" in df_s.columns else np.full(n_df, np.nan)
        a_def_pre = pd.to_numeric(df_s["away_rating_def"], errors="coerce").to_numpy(dtype=float) if "away_rating_def" in df_s.columns else np.full(n_df, np.nan)

        start_ratings: dict[str, list[float]] = {}
        for d_idx in range(n_df):
            if is_ct_arr[d_idx]:
                continue
            hc = hc_arr[d_idx]
            ac = ac_arr[d_idx]
            if hc and hc in s_team_set and hc not in start_ratings:
                ha, hd = h_att_pre[d_idx], h_def_pre[d_idx]
                if ha == ha and hd == hd:
                    start_ratings[hc] = [round(float(ha), 3), round(float(hd), 3), round(float(ha - hd), 3)]
            if ac and ac in s_team_set and ac not in start_ratings:
                aa, ad = a_att_pre[d_idx], a_def_pre[d_idx]
                if aa == aa and ad == ad:
                    start_ratings[ac] = [round(float(aa), 3), round(float(ad), 3), round(float(aa - ad), 3)]

        # Latest regular-season match date (used to route unmatched post-season play-offs into "PO")
        max_reg_dt = None
        for d_idx, c_idx in df_to_cal.items():
            if c_ev_arr[c_idx].isdigit():
                dt_v = dt_arr[d_idx]
                if max_reg_dt is None or dt_v > max_reg_dt:
                    max_reg_dt = dt_v

        # Promoted / new-to-division clubs vs immediately preceding season in df_all
        s_pos = all_seasons_asc.index(s) if s in all_seasons_asc else -1
        prev_s_codes = season_teams_map.get(all_seasons_asc[s_pos - 1], set()) if s_pos > 0 else set()
        s_codes = sorted(s_team_set)
        promoted = sorted([c for c in s_codes if prev_s_codes and c not in prev_s_codes]) if prev_s_codes else s_codes

        # Vectorized numeric column extraction (eliminates 72,960 _rf() calls)
        h_xg_arr = _round_list(df_s, "home_xg", 2)
        a_xg_arr = _round_list(df_s, "away_xg", 2)
        h_xgo_arr = _round_nullable_list(df_s, "home_xg_odds", 2)
        a_xgo_arr = _round_nullable_list(df_s, "away_xg_odds", 2)
        h_d_arr = _round_nullable_list(df_s, "home_delta", 2)
        a_d_arr = _round_nullable_list(df_s, "away_delta", 2)
        h_cs_arr = _round_list(df_s, "home_cs", 1)
        a_cs_arr = _round_list(df_s, "away_cs", 1)
        h_att_fb = [start_ratings.get(c, [1.3, 1.3, 0.0])[0] for c in hc_arr]
        h_def_fb = [start_ratings.get(c, [1.3, 1.3, 0.0])[1] for c in hc_arr]
        a_att_fb = [start_ratings.get(c, [1.3, 1.3, 0.0])[0] for c in ac_arr]
        a_def_fb = [start_ratings.get(c, [1.3, 1.3, 0.0])[1] for c in ac_arr]
        h_ap_arr = _round_opt_list(df_s, "home_rating_att_post", 3, h_att_fb)
        h_dp_arr = _round_opt_list(df_s, "home_rating_def_post", 3, h_def_fb)
        a_ap_arr = _round_opt_list(df_s, "away_rating_att_post", 3, a_att_fb)
        a_dp_arr = _round_opt_list(df_s, "away_rating_def_post", 3, a_def_fb)
        res_arr = df_s["match_result"].tolist() if "match_result" in df_s.columns else [""] * n_df

        gws_seen: set[str] = set()
        compact_matches = []
        for d_idx in range(n_df):
            c_idx = df_to_cal.get(d_idx)
            if c_idx is not None:
                ev = c_ev_arr[c_idx]
                if not ev:
                    continue
                r_lbl = c_rl_arr[c_idx]
                if ev != "PO" and r_lbl == f"GW {ev}":
                    r_lbl = ""
            elif is_ct_arr[d_idx] or (max_reg_dt is not None and dt_arr[d_idx] > max_reg_dt):
                ev = "PO"
                r_lbl = "Play-off"
            else:
                continue
            gws_seen.add(ev)

            raw_res = res_arr[d_idx]
            score = str(raw_res).strip() if (raw_res is not None and raw_res == raw_res) else ""
            if score and (" After " in score or " Awarded" in score):
                score = (
                    score.replace(" After Extra Time", " AET")
                    .replace(" After Penalties", " PEN")
                    .replace(" Awarded", " AWD")
                )

            row_arr = [
                ev,
                iso_min_arr[d_idx],
                hc_arr[d_idx],
                ac_arr[d_idx],
                score,
                h_xg_arr[d_idx],
                a_xg_arr[d_idx],
                h_xgo_arr[d_idx],
                a_xgo_arr[d_idx],
                h_d_arr[d_idx],
                a_d_arr[d_idx],
                h_cs_arr[d_idx],
                a_cs_arr[d_idx],
                h_ap_arr[d_idx],
                h_dp_arr[d_idx],
                a_ap_arr[d_idx],
                a_dp_arr[d_idx],
            ]
            if r_lbl:
                row_arr.append(r_lbl)
            compact_matches.append(row_arr)

        if not compact_matches:
            continue

        num_gws = sorted([g for g in gws_seen if g.isdigit()], key=int)
        gws_ordered = num_gws + (["PO"] if "PO" in gws_seen else [])

        df_s_reg = df_s[~df_s["_is_ct"]] if has_ct else df_s
        neutral_sc = _extract_neutral_sc(df_s_reg, fallback=0.75)

        archive[s] = {
            "teams": s_codes,
            "gws": gws_ordered,
            "start": start_ratings,
            "start_date": dt_arr[0].strftime("%Y-%m-%d"),
            "promoted": promoted,
            "neutral_sc": neutral_sc,
            "m": compact_matches,
        }

    return archive


def _build_season_forecast(
    df_fix: pd.DataFrame | None,
    code_to_name: dict[str, str],
    is_uefa: bool,
    league_name: str,
    n_sims: int = 5000,
) -> dict | None:
    """Vectorized Monte Carlo final-table forecast from current-season df_fix."""
    if df_fix is None or df_fix.empty or "team_h_score" not in df_fix.columns:
        return None
    df = df_fix.copy()
    if "cancelled" in df.columns:
        df = df[~df["cancelled"].fillna(False).astype(bool)].copy()
    if is_uefa and "event" in df.columns:
        ev_num = pd.to_numeric(df["event"], errors="coerce")
        if "round_label" in df.columns:
            ms_mask = df["round_label"].astype(str).str.startswith("MD") | (ev_num <= 8)
        else:
            ms_mask = ev_num <= 8
        if ms_mask.any():
            df = df[ms_mask].copy()
    if df.empty:
        return None

    name_to_code = {str(v).strip().lower(): str(k).strip() for k, v in (code_to_name or {}).items() if v}
    valid_codes = set((code_to_name or {}).keys())

    def _resolve(rd, model_k, name_k, short_k, code_k):
        for k in (code_k, short_k):
            v = rd.get(k)
            if v is not None and pd.notna(v):
                s = str(v).strip()
                if s in valid_codes:
                    return s
        for k in (model_k, name_k):
            v = rd.get(k)
            if v is not None and pd.notna(v):
                s = str(v).strip().lower()
                if s in name_to_code:
                    return name_to_code[s]
        for k in (code_k, short_k, model_k, name_k):
            v = rd.get(k)
            if v is not None and pd.notna(v):
                s = str(v).strip()
                if s:
                    return s
        return ""

    h_codes, a_codes = [], []
    label_by_code = dict(code_to_name or {})
    for rd in df.to_dict("records"):
        hc = _resolve(rd, "team_h_model", "team_h_name", "team_h_short", "team_h_code")
        ac = _resolve(rd, "team_a_model", "team_a_name", "team_a_short", "team_a_code")
        h_codes.append(hc)
        a_codes.append(ac)
        if hc and hc not in label_by_code:
            label_by_code[hc] = str(rd.get("team_h_model") or rd.get("team_h_name") or hc).strip()
        if ac and ac not in label_by_code:
            label_by_code[ac] = str(rd.get("team_a_model") or rd.get("team_a_name") or ac).strip()

    df["_hc"] = h_codes
    df["_ac"] = a_codes
    df = df[(df["_hc"] != "") & (df["_ac"] != "")].copy()
    if df.empty:
        return None

    team_list = sorted(set(df["_hc"].tolist()) | set(df["_ac"].tolist()))
    t_idx = {c: i for i, c in enumerate(team_list)}
    n_teams = len(team_list)
    if n_teams < 2:
        return None

    played = np.zeros(n_teams, dtype=np.int32)
    gf = np.zeros(n_teams, dtype=np.int32)
    ga = np.zeros(n_teams, dtype=np.int32)
    pts = np.zeros(n_teams, dtype=np.int32)

    fin_col = df["finished"].fillna(False).astype(bool) if "finished" in df.columns else pd.Series(False, index=df.index)
    hs_num = pd.to_numeric(df["team_h_score"], errors="coerce")
    as_num = pd.to_numeric(df["team_a_score"], errors="coerce")
    hx_num = pd.to_numeric(df["home_xg"], errors="coerce") if "home_xg" in df.columns else pd.Series(np.nan, index=df.index)
    ax_num = pd.to_numeric(df["away_xg"], errors="coerce") if "away_xg" in df.columns else pd.Series(np.nan, index=df.index)
    is_played = fin_col & hs_num.notna() & as_num.notna()

    rem_hi, rem_ai, rem_hxg, rem_axg = [], [], [], []
    for hc, ac, ip, hs, as_, hx, ax in zip(
        df["_hc"].tolist(), df["_ac"].tolist(), is_played.tolist(),
        hs_num.tolist(), as_num.tolist(), hx_num.tolist(), ax_num.tolist(),
    ):
        hi, ai = t_idx[hc], t_idx[ac]
        if ip:
            hg, ag = int(hs), int(as_)
            played[hi] += 1
            played[ai] += 1
            gf[hi] += hg
            ga[hi] += ag
            gf[ai] += ag
            ga[ai] += hg
            if hg > ag:
                pts[hi] += 3
            elif hg < ag:
                pts[ai] += 3
            else:
                pts[hi] += 1
                pts[ai] += 1
        elif hx is not None and ax is not None and math.isfinite(float(hx)) and math.isfinite(float(ax)) and float(hx) > 0 and float(ax) > 0:
            rem_hi.append(hi)
            rem_ai.append(ai)
            rem_hxg.append(float(hx))
            rem_axg.append(float(ax))

    gd = gf - ga
    n_played = int(is_played.sum())
    n_rem = len(rem_hi)
    if n_played == 0 and n_rem == 0:
        return None

    N = int(max(1000, n_sims))
    rng = np.random.default_rng(abs(hash((str(league_name), n_played, n_rem))) % (2**32))
    sim_pts = np.broadcast_to(pts[:, None], (n_teams, N)).astype(np.float64).copy()
    sim_gd = np.broadcast_to(gd[:, None], (n_teams, N)).astype(np.float64).copy()
    sim_gf = np.broadcast_to(gf[:, None], (n_teams, N)).astype(np.float64).copy()

    if n_rem > 0:
        hi_arr = np.asarray(rem_hi, dtype=np.int32)
        ai_arr = np.asarray(rem_ai, dtype=np.int32)
        hg_s = rng.poisson(np.asarray(rem_hxg, dtype=np.float64)[:, None], size=(n_rem, N))
        ag_s = rng.poisson(np.asarray(rem_axg, dtype=np.float64)[:, None], size=(n_rem, N))
        d_s = hg_s - ag_s
        np.add.at(sim_pts, hi_arr, np.where(d_s > 0, 3.0, np.where(d_s == 0, 1.0, 0.0)))
        np.add.at(sim_pts, ai_arr, np.where(d_s < 0, 3.0, np.where(d_s == 0, 1.0, 0.0)))
        np.add.at(sim_gd, hi_arr, d_s)
        np.add.at(sim_gd, ai_arr, -d_s)
        np.add.at(sim_gf, hi_arr, hg_s)
        np.add.at(sim_gf, ai_arr, ag_s)

    score_key = sim_pts + sim_gd * 1e-4 + sim_gf * 1e-7 + rng.uniform(0.0, 1e-9, size=(n_teams, N))
    order = np.argsort(-score_key, axis=0)
    ranks = np.empty_like(order)
    ranks[order, np.arange(N)[None, :]] = np.arange(1, n_teams + 1)[:, None]

    ln_low = str(league_name or "").lower()
    second_tier_keys = ("championship", "laliga2", "serie b", "2. bundesliga", "ligue 2", "league one", "league two", "3. liga")
    if is_uefa:
        mode = "uefa"
        zones = {"top8": 8, "top24": 24}
    else:
        mode = "league"
        top_cut = 2 if any(k in ln_low for k in second_tier_keys) else (4 if n_teams >= 18 else 3)
        second_cut = 6 if n_teams >= 18 else 4
        rel_cut = 3 if n_teams >= 18 else 2
        zones = {"top_cut": top_cut, "second_cut": second_cut, "rel_cut": rel_cut}

    out_teams = []
    for i, c in enumerate(team_list):
        t_pts, t_gd, t_r = sim_pts[i], sim_gd[i], ranks[i]
        rec = {
            "code": c,
            "name": label_by_code.get(c, c),
            "played": int(played[i]),
            "pts": int(pts[i]),
            "gd": int(gd[i]),
            "xpts": round(float(np.mean(t_pts)), 1),
            "p10": round(float(np.percentile(t_pts, 10)), 0),
            "p90": round(float(np.percentile(t_pts, 90)), 0),
            "xgd": round(float(np.mean(t_gd)), 1),
            "avg_pos": round(float(np.mean(t_r)), 1),
            "p_title": round(float(np.mean(t_r == 1)) * 100.0, 1),
        }
        if is_uefa:
            rec["p_top8"] = round(float(np.mean(t_r <= 8)) * 100.0, 1)
            rec["p_po"] = round(float(np.mean((t_r >= 9) & (t_r <= 24))) * 100.0, 1)
            rec["p_top24"] = round(float(np.mean(t_r <= 24)) * 100.0, 1)
            rec["p_elim"] = round(float(np.mean(t_r >= 25)) * 100.0, 1)
        else:
            rec["p_top"] = round(float(np.mean(t_r <= zones["top_cut"])) * 100.0, 1)
            rec["p_euro"] = round(float(np.mean(t_r <= zones["second_cut"])) * 100.0, 1)
            rec["p_rel"] = round(float(np.mean(t_r > (n_teams - zones["rel_cut"]))) * 100.0, 1)
        out_teams.append(rec)

    out_teams.sort(key=lambda r: (-r["xpts"], -r["xgd"], -r["pts"], r["name"]))
    return {
        "mode": mode,
        "n_sims": N,
        "n_played": n_played,
        "n_remaining": n_rem,
        "zones": zones,
        "teams": out_teams,
    }


def build_bundle(
    df_all: pd.DataFrame,
    df_fix: pd.DataFrame,
    last_update_str: str,
    league_name: str,
    store_key: str = "league_strength_ui_state_v1",
    fallback_fotmob_ids: dict[str, int] | None = None,
    color_overrides: dict[str, tuple[str, str]] | None = None,
    df_hist_cal: pd.DataFrame | None = None,
    df_snapshots: pd.DataFrame | None = None,
    user_tz=None,
) -> dict:
    _utz = user_tz or get_user_tz()
    if last_update_str and last_update_str != "Recent":
        _fmt_upd = format_ts_user(last_update_str, round_5min=True, include_tz=True, strip_day_zero=True, user_tz=_utz)
        if _fmt_upd:
            last_update_str = _fmt_upd
    df_league_all = df_all[df_all["league"] == league_name].copy()
    df_pl = df_league_all.copy()
    if "is_cross_tier" in df_pl.columns:
        df_pl = df_pl[~df_pl["is_cross_tier"].fillna(False).astype(bool)].copy()
    df_pl["match_date"] = pd.to_datetime(df_pl["match_date"])
    seasons = sorted([s for s in df_pl["season"].dropna().unique() if str(s) != "2009/10"])
    current_season = seasons[-1] if seasons else None
    prev_season = seasons[-2] if len(seasons) >= 2 else None

    is_uefa = False
    if "country" in df_pl.columns and not df_pl.empty:
        _c_non_na = df_pl["country"].dropna()
        is_uefa = (not _c_non_na.empty) and (str(_c_non_na.iloc[0]) == "Europe")

    curr_season_df = df_pl[df_pl["season"] == current_season] if current_season else df_pl

    # For UEFA competitions, restrict current-season view to main-stage (League Phase + Knockouts)
    # clubs/dates from df_fix so July-August qualifying rounds do not pollute ratings/matches tables.
    if is_uefa and current_season is not None and df_fix is not None and not df_fix.empty:
        if {"team_h_short", "team_a_short"}.issubset(df_fix.columns):
            main_stage_codes = (
                set(df_fix["team_h_short"].dropna().astype(str).str.strip())
                | set(df_fix["team_a_short"].dropna().astype(str).str.strip())
            )
            if main_stage_codes:
                ms_mask = (
                    curr_season_df["home_team_code"].astype(str).str.strip().isin(main_stage_codes)
                    & curr_season_df["away_team_code"].astype(str).str.strip().isin(main_stage_codes)
                )
                if "kickoff_time" in df_fix.columns:
                    _fx_ko_ms = pd.to_datetime(df_fix["kickoff_time"], errors="coerce", utc=True).dropna()
                    if not _fx_ko_ms.empty:
                        _min_fx_dt = _fx_ko_ms.min().tz_localize(None) - pd.Timedelta(days=5)
                        _md_cmp = curr_season_df["match_date"]
                        if getattr(_md_cmp.dt, "tz", None) is not None:
                            _md_cmp = _md_cmp.dt.tz_convert("UTC").dt.tz_localize(None)
                        ms_mask = ms_mask & (_md_cmp >= _min_fx_dt)
                curr_filtered = curr_season_df[ms_mask]
                if not curr_filtered.empty:
                    curr_season_df = curr_filtered.copy()
                    df_pl = pd.concat(
                        [df_pl[df_pl["season"] != current_season], curr_season_df],
                        ignore_index=True,
                    )

    # Automatic season-end detection: stop rating lines and switch calendar to full-season view
    # when all current-season matches are played AND FotMob has either rolled over to next season
    # or marked every fixture finished.
    curr_played_df = curr_season_df.dropna(subset=["match_result"]) if not curr_season_df.empty else pd.DataFrame()
    curr_unplayed_df = curr_season_df[curr_season_df["match_result"].isna()] if not curr_season_df.empty else pd.DataFrame()
    curr_played_max_dt = curr_played_df["match_date"].max() if not curr_played_df.empty else pd.NaT

    fx_is_next_season = False
    fx_all_finished = False
    if df_fix is not None and not df_fix.empty:
        if "kickoff_time" in df_fix.columns and pd.notna(curr_played_max_dt):
            _fx_ko = pd.to_datetime(df_fix["kickoff_time"], errors="coerce", utc=True, format="mixed").dropna()
            if not _fx_ko.empty:
                _fx_min_naive = _fx_ko.min().tz_localize(None)
                _pl_max_naive = (
                    curr_played_max_dt.tz_localize(None)
                    if getattr(curr_played_max_dt, "tzinfo", None) is not None
                    else curr_played_max_dt
                )
                if _fx_min_naive > _pl_max_naive + pd.Timedelta(days=14):
                    fx_is_next_season = True
        if not fx_is_next_season and "finished" in df_fix.columns:
            fx_all_finished = bool(df_fix["finished"].fillna(False).all())

    season_finished = bool(
        not curr_played_df.empty
        and curr_unplayed_df.empty
        and pd.notna(curr_played_max_dt)
        and (fx_is_next_season or fx_all_finished)
    )
    # Guard against winter-break false positives in split-year seasons (e.g. "2026/27")
    # when a BetExplorer-only fixtures feed contains played autumn rounds without spring fixtures.
    if season_finished and current_season and "/" in str(current_season):
        try:
            _start_yr = int(str(current_season).split("/")[0].strip())
            _pl_max_cmp = (
                curr_played_max_dt.tz_localize(None)
                if getattr(curr_played_max_dt, "tzinfo", None) is not None
                else curr_played_max_dt
            )
            if _pl_max_cmp < pd.Timestamp(year=_start_yr + 1, month=4, day=1):
                season_finished = False
        except (TypeError, ValueError):
            pass
    season_end_dt = (
        curr_played_max_dt.normalize() + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
        if season_finished
        else pd.NaT
    )

    current_codes = sorted(
        set(curr_season_df["home_team_code"].dropna()).union(set(curr_season_df["away_team_code"].dropna()))
    )
    if prev_season:
        prev_season_df = df_pl[df_pl["season"] == prev_season]
        prev_season_codes = set(prev_season_df["home_team_code"].dropna().astype(str)).union(
            set(prev_season_df["away_team_code"].dropna().astype(str))
        )
        promoted_codes = {str(c) for c in current_codes if str(c) not in prev_season_codes}
    else:
        promoted_codes = set()

    code_to_name = {}
    code_color_light = {}
    code_color_dark = {}
    tid_to_code_map: dict[str, str] = {}
    _has_h_id = "home_team_id" in curr_season_df.columns
    _has_a_id = "away_team_id" in curr_season_df.columns
    _h_ids = curr_season_df["home_team_id"].tolist() if _has_h_id else [None] * len(curr_season_df)
    _a_ids = curr_season_df["away_team_id"].tolist() if _has_a_id else [None] * len(curr_season_df)
    for hc, ac, hname, aname, hcl, hcd, acl, acd, hid, aid in zip(
        curr_season_df["home_team_code"].tolist() if "home_team_code" in curr_season_df.columns else [None] * len(curr_season_df),
        curr_season_df["away_team_code"].tolist() if "away_team_code" in curr_season_df.columns else [None] * len(curr_season_df),
        curr_season_df["home_team"].tolist() if "home_team" in curr_season_df.columns else [None] * len(curr_season_df),
        curr_season_df["away_team"].tolist() if "away_team" in curr_season_df.columns else [None] * len(curr_season_df),
        curr_season_df["home_color_light"].tolist() if "home_color_light" in curr_season_df.columns else [None] * len(curr_season_df),
        curr_season_df["home_color_dark"].tolist() if "home_color_dark" in curr_season_df.columns else [None] * len(curr_season_df),
        curr_season_df["away_color_light"].tolist() if "away_color_light" in curr_season_df.columns else [None] * len(curr_season_df),
        curr_season_df["away_color_dark"].tolist() if "away_color_dark" in curr_season_df.columns else [None] * len(curr_season_df),
        _h_ids,
        _a_ids,
    ):
        if pd.notna(hc):
            hc_s = str(hc)
            code_to_name[hc_s] = str(hname) if pd.notna(hname) else hc_s
            if pd.notna(hcl):
                code_color_light[hc_s] = str(hcl)
            if pd.notna(hcd):
                code_color_dark[hc_s] = str(hcd)
            if pd.notna(hid):
                tid_to_code_map[str(hid).strip()] = hc_s.strip()
        if pd.notna(ac):
            ac_s = str(ac)
            code_to_name[ac_s] = str(aname) if pd.notna(aname) else ac_s
            if pd.notna(acl):
                code_color_light[ac_s] = str(acl)
            if pd.notna(acd):
                code_color_dark[ac_s] = str(acd)
            if pd.notna(aid):
                tid_to_code_map[str(aid).strip()] = ac_s.strip()

    df_played = df_pl.dropna(subset=["match_result"]).sort_values("match_date")
    df_unplayed = df_pl[df_pl["match_result"].isna()].sort_values("match_date")

    latest_home = df_played.groupby("home_team_code").last()[
        ["match_date", "home_rating_att_post", "home_rating_def_post", "home_rating_att", "home_rating_def"]
    ]
    latest_away = df_played.groupby("away_team_code").last()[
        ["match_date", "away_rating_att_post", "away_rating_def_post", "away_rating_att", "away_rating_def"]
    ]
    first_unplayed_home = df_unplayed.groupby("home_team_code").first()[["match_date", "home_rating_att", "home_rating_def"]]
    first_unplayed_away = df_unplayed.groupby("away_team_code").first()[["match_date", "away_rating_att", "away_rating_def"]]

    fb_tuple = tuple(sorted(fallback_fotmob_ids.items())) if fallback_fotmob_ids else ()
    fotmob_by_name, fotmob_by_code = load_fotmob_team_ids(3, fb_tuple, _team_colors_file_sig())
    teams = []
    for t_code in current_codes:
        uh = first_unplayed_home.loc[t_code] if t_code in first_unplayed_home.index else None
        ua = first_unplayed_away.loc[t_code] if t_code in first_unplayed_away.index else None
        att, def_r = None, None
        if uh is not None and ua is not None:
            if uh["match_date"] < ua["match_date"]:
                att, def_r = uh["home_rating_att"], uh["home_rating_def"]
            else:
                att, def_r = ua["away_rating_att"], ua["away_rating_def"]
        elif uh is not None:
            att, def_r = uh["home_rating_att"], uh["home_rating_def"]
        elif ua is not None:
            att, def_r = ua["away_rating_att"], ua["away_rating_def"]

        if pd.isna(att) or pd.isna(def_r):
            lh = latest_home.loc[t_code] if t_code in latest_home.index else None
            la = latest_away.loc[t_code] if t_code in latest_away.index else None
            if lh is not None and la is not None:
                if lh["match_date"] > la["match_date"]:
                    att = lh["home_rating_att_post"] if pd.notna(lh["home_rating_att_post"]) else lh["home_rating_att"]
                    def_r = lh["home_rating_def_post"] if pd.notna(lh["home_rating_def_post"]) else lh["home_rating_def"]
                else:
                    att = la["away_rating_att_post"] if pd.notna(la["away_rating_att_post"]) else la["away_rating_att"]
                    def_r = la["away_rating_def_post"] if pd.notna(la["away_rating_def_post"]) else la["away_rating_def"]
            elif lh is not None:
                att = lh["home_rating_att_post"] if pd.notna(lh["home_rating_att_post"]) else lh["home_rating_att"]
                def_r = lh["home_rating_def_post"] if pd.notna(lh["home_rating_def_post"]) else lh["home_rating_def"]
            elif la is not None:
                att = la["away_rating_att_post"] if pd.notna(la["away_rating_att_post"]) else la["away_rating_att"]
                def_r = la["away_rating_def_post"] if pd.notna(la["away_rating_def_post"]) else la["away_rating_def"]

        if pd.notna(att) and pd.notna(def_r):
            att_f, def_f = float(att), float(def_r)
            cl_v, cd_v = resolve_team_colors(
                str(t_code),
                code_color_light.get(str(t_code), "#2563eb"),
                code_color_dark.get(str(t_code), "#38bdf8"),
                color_overrides=color_overrides,
            )
            teams.append({
                "code": str(t_code),
                "name": code_to_name.get(str(t_code), str(t_code)),
                "att": round(att_f, 3),
                "def": round(def_f, 3),
                "overall": round(att_f - def_f, 3),
                "color_light": cl_v,
                "color_dark": cd_v,
                "logo": team_logo_url(code_to_name.get(str(t_code), str(t_code)), str(t_code), fotmob_by_name, fotmob_by_code),
            })

    teams.sort(key=lambda x: -x["overall"])
    att_order = {t["code"]: i + 1 for i, t in enumerate(sorted(teams, key=lambda x: -x["att"]))}
    def_order = {t["code"]: i + 1 for i, t in enumerate(sorted(teams, key=lambda x: x["def"]))}
    for idx, t in enumerate(teams, 1):
        t["ovr_rank"] = idx
        t["att_rank"] = att_order[t["code"]]
        t["def_rank"] = def_order[t["code"]]

    # Build full historical post-match lookup per PL team for delta calculations (7d / 14d / 30d)
    # Exclude pre-current-season matches for newly promoted teams so their early deltas stay empty.
    h_hist_all = df_played[df_played["home_team_code"].isin(current_codes)][
        ["match_date", "season", "home_team_code", "home_rating_att_post", "home_rating_def_post", "home_rating_att", "home_rating_def"]
    ].copy()
    h_hist_all["code"] = h_hist_all["home_team_code"].astype(str)
    h_hist_all["att"] = h_hist_all["home_rating_att_post"].fillna(h_hist_all["home_rating_att"])
    h_hist_all["def"] = h_hist_all["home_rating_def_post"].fillna(h_hist_all["home_rating_def"])

    a_hist_all = df_played[df_played["away_team_code"].isin(current_codes)][
        ["match_date", "season", "away_team_code", "away_rating_att_post", "away_rating_def_post", "away_rating_att", "away_rating_def"]
    ].copy()
    a_hist_all["code"] = a_hist_all["away_team_code"].astype(str)
    a_hist_all["att"] = a_hist_all["away_rating_att_post"].fillna(a_hist_all["away_rating_att"])
    a_hist_all["def"] = a_hist_all["away_rating_def_post"].fillna(a_hist_all["away_rating_def"])

    all_played_team_rows = pd.concat(
        [
            h_hist_all[["match_date", "season", "code", "att", "def"]],
            a_hist_all[["match_date", "season", "code", "att", "def"]],
        ],
        ignore_index=True,
    ).dropna(subset=["att", "def"])
    if promoted_codes and current_season is not None:
        all_played_team_rows = all_played_team_rows[
            (~all_played_team_rows["code"].isin(promoted_codes)) | (all_played_team_rows["season"] == current_season)
        ]
    all_played_team_rows = all_played_team_rows.sort_values("match_date")

    # Merge daily end-of-day live snapshots into team_lookup so 7d/14d/30d deltas stay aligned with live intervals
    latest_snap_dt = pd.NaT
    if df_snapshots is not None and not df_snapshots.empty and "league" in df_snapshots.columns:
        snap_lg = df_snapshots[df_snapshots["league"] == league_name].copy()
        if "country" in snap_lg.columns and not curr_season_df.empty and "country" in curr_season_df.columns:
            _cur_c_vals = curr_season_df["country"].dropna()
            if not _cur_c_vals.empty:
                snap_lg = snap_lg[snap_lg["country"].astype(str) == str(_cur_c_vals.iloc[0])].copy()
        if not snap_lg.empty and {"timestamp", "att_live", "def_live"}.issubset(snap_lg.columns):
            snap_lg["ts"] = pd.to_datetime(snap_lg["timestamp"], errors="coerce")
            snap_lg = snap_lg.dropna(subset=["ts", "att_live", "def_live"]).sort_values("ts")
            if season_finished and pd.notna(season_end_dt):
                snap_lg = snap_lg[snap_lg["ts"] <= season_end_dt]
            if not snap_lg.empty:
                latest_snap_dt = snap_lg["ts"].max()
                # Map team_id / team_name -> team_code for current league teams
                tname_to_code_d: dict[str, str] = {v: k for k, v in code_to_name.items()}
                snap_lg["code"] = [
                    tid_to_code_map.get(str(tid).strip()) or tname_to_code_d.get(str(tn).strip())
                    for tid, tn in zip(
                        snap_lg.get("team_id", pd.Series("", index=snap_lg.index)),
                        snap_lg.get("team_name", pd.Series("", index=snap_lg.index)),
                    )
                ]
                snap_lg = snap_lg[snap_lg["code"].isin(current_codes)].copy()
                if not snap_lg.empty:
                    snap_lg["d_str"] = _fast_iso_dates(snap_lg["ts"])
                    snap_daily = snap_lg.drop_duplicates(subset=["code", "d_str"], keep="last")
                    # Exclude dates where a team actually played a match (closing post-match rating takes priority)
                    played_pairs = set(
                        zip(
                            all_played_team_rows["code"].astype(str).tolist(),
                            _fast_iso_dates(all_played_team_rows["match_date"]),
                        )
                    )
                    keep_mask = [
                        (str(c), str(ds)) not in played_pairs
                        for c, ds in zip(snap_daily["code"], snap_daily["d_str"])
                    ]
                    snap_daily = snap_daily[keep_mask]
                    if not snap_daily.empty:
                        snap_add = pd.DataFrame({
                            "match_date": snap_daily["ts"],
                            "season": current_season,
                            "code": snap_daily["code"].astype(str),
                            "att": pd.to_numeric(snap_daily["att_live"], errors="coerce"),
                            "def": pd.to_numeric(snap_daily["def_live"], errors="coerce"),
                        }).dropna(subset=["att", "def"])
                        if promoted_codes and current_season is not None:
                            cur_s_min_dt = curr_season_df["match_date"].min() if not curr_season_df.empty else pd.NaT
                            if pd.notna(cur_s_min_dt):
                                snap_add = snap_add[
                                    (~snap_add["code"].isin(promoted_codes)) | (snap_add["match_date"] >= cur_s_min_dt)
                                ]
                        if not snap_add.empty:
                            all_played_team_rows = pd.concat(
                                [all_played_team_rows, snap_add], ignore_index=True
                            ).sort_values("match_date")

    team_lookup = {}
    for code, grp in all_played_team_rows.groupby("code"):
        dates_arr = list(grp["match_date"])
        atts_arr = [float(x) for x in grp["att"]]
        defs_arr = [float(x) for x in grp["def"]]
        team_lookup[str(code)] = (dates_arr, atts_arr, defs_arr)

    def compute_window_deltas(code: str, att_f: float, def_f: float, as_of_dt: pd.Timestamp) -> dict:
        out = {}
        rec = team_lookup.get(str(code))
        for days in (7, 14, 30):
            key = f"d{days}"
            if not rec or pd.isna(as_of_dt):
                out[key] = None
                continue
            cutoff = as_of_dt - pd.Timedelta(days=days)
            dates_arr, atts_arr, defs_arr = rec
            idx = None
            for i in range(len(dates_arr) - 1, -1, -1):
                if dates_arr[i] <= cutoff:
                    idx = i
                    break
            if idx is None:
                out[key] = None
            else:
                p_att, p_def = atts_arr[idx], defs_arr[idx]
                p_ovr = p_att - p_def
                out[key] = {
                    "att": round(att_f - p_att, 2),
                    "def": round(def_f - p_def, 2),
                    "ovr": round((att_f - def_f) - p_ovr, 2),
                }
        return out

    def format_match_row(r) -> dict:
        raw_res = r.get("match_result")
        score = ""
        if pd.notna(raw_res) and str(raw_res).strip() and str(raw_res).strip().lower() not in ("none", "nan"):
            score = str(raw_res).strip().split()[0]
        raw_hx = r.get("home_xg_odds")
        raw_ax = r.get("away_xg_odds")
        has_odds_xg = pd.notna(raw_hx) and pd.notna(raw_ax)
        h_xg_odds = round(float(raw_hx), 2) if has_odds_xg else None
        a_xg_odds = round(float(raw_ax), 2) if has_odds_xg else None
        h_delta = round(float(r["home_delta"]), 2) if has_odds_xg and pd.notna(r.get("home_delta")) else None
        a_delta = round(float(r["away_delta"]), 2) if has_odds_xg and pd.notna(r.get("away_delta")) else None
        if has_odds_xg:
            h_cs = float(r["home_cs_odds"]) if pd.notna(r.get("home_cs_odds")) else float(np.exp(-float(raw_ax)) * 100.0)
            a_cs = float(r["away_cs_odds"]) if pd.notna(r.get("away_cs_odds")) else float(np.exp(-float(raw_hx)) * 100.0)
            h_cs_val, a_cs_val = round(h_cs, 1), round(a_cs, 1)
        elif pd.notna(r.get("home_cs")) and pd.notna(r.get("away_cs")):
            h_cs_val, a_cs_val = round(float(r["home_cs"]), 1), round(float(r["away_cs"]), 1)
        else:
            h_cs_val, a_cs_val = None, None
        gw_val = r.get("gw")
        orig_gw_val = r.get("orig_gw")
        round_label = ""
        if pd.notna(gw_val) and pd.notna(orig_gw_val) and int(orig_gw_val) != int(gw_val):
            round_label = f"GW {int(orig_gw_val)}"
        if "_date_str" in r and "_date_short" in r:
            date_str_v = r["_date_str"]
            date_short_v = r["_date_short"]
        else:
            _md_disp = to_user_tz(r["match_date"], user_tz=_utz)
            if _md_disp is None or pd.isna(_md_disp):
                _md_disp = r["match_date"]
            date_str_v = _md_disp.strftime("%a, %d %b · %H:%M")
            date_short_v = _md_disp.strftime("%d %b · %H:%M")
        return {
            "date_str": date_str_v,
            "date_short": date_short_v,
            "home": str(r["home_team"]),
            "away": str(r["away_team"]),
            "home_code": str(r["home_team_code"]),
            "away_code": str(r["away_team_code"]),
            "score": score,
            "home_xg": round(float(r["home_xg"]), 2),
            "away_xg": round(float(r["away_xg"]), 2),
            "home_xg_odds": h_xg_odds,
            "away_xg_odds": a_xg_odds,
            "home_delta": h_delta,
            "away_delta": a_delta,
            "home_cs": h_cs_val,
            "away_cs": a_cs_val,
            "round_label": round_label,
        }

    latest_played_dt = df_played["match_date"].max() if not df_played.empty else pd.Timestamp.now()
    latest_live_as_of_dt = (
        max(latest_played_dt, latest_snap_dt)
        if pd.notna(latest_snap_dt)
        else latest_played_dt
    )
    current_neutral_sc = _extract_neutral_sc(
        curr_season_df.sort_values("match_date") if not curr_season_df.empty else curr_season_df,
        fallback=_extract_neutral_sc(df_played, fallback=0.75),
    )
    for t in teams:
        t.update(compute_window_deltas(t["code"], t["att"], t["def"], latest_live_as_of_dt))

    # Map current season rows to Gameweek using greedy minimum-time-difference matching
    # (so 3x round-robin / split-phase leagues where the same (H, A) pair plays twice never overwrite earlier rounds).
    # Prefer historical calendar when current_season is already archived (e.g. off-season rollover), otherwise use df_fix.
    hist_cur = pd.DataFrame()
    if (
        current_season is not None
        and df_hist_cal is not None
        and not df_hist_cal.empty
        and "season" in df_hist_cal.columns
    ):
        hist_cur = df_hist_cal[df_hist_cal["season"].astype(str) == str(current_season)]

    cal_entries: list[tuple[str, str, int, int, int | None]] = []
    if not hist_cur.empty:
        has_orig_col = "orig_event" in hist_cur.columns
        hc_ko = pd.to_datetime(hist_cur["kickoff_time"], errors="coerce", utc=True) if "kickoff_time" in hist_cur.columns else pd.Series(pd.NaT, index=hist_cur.index)
        hc_ts = _series_to_epoch_sec(hc_ko)
        _hc_ev = hist_cur["event"].tolist() if "event" in hist_cur.columns else [""] * len(hist_cur)
        _hc_h = hist_cur["team_h_code"].tolist() if "team_h_code" in hist_cur.columns else [""] * len(hist_cur)
        _hc_a = hist_cur["team_a_code"].tolist() if "team_a_code" in hist_cur.columns else [""] * len(hist_cur)
        _hc_orig = hist_cur["orig_event"].tolist() if has_orig_col else [None] * len(hist_cur)
        for ev_raw, hc_raw, ac_raw, orig_raw, kts in zip(_hc_ev, _hc_h, _hc_a, _hc_orig, hc_ts):
            ev_s = str(ev_raw).strip()
            hc = str(hc_raw).strip()
            ac = str(ac_raw).strip()
            if ev_s.isdigit() and hc and ac:
                orig_v: int | None = None
                if has_orig_col:
                    orig_s = str(orig_raw).strip()
                    if orig_s.isdigit():
                        orig_v = int(orig_s)
                cal_entries.append((hc, ac, int(kts), int(ev_s), orig_v))
    elif df_fix is not None and not df_fix.empty and "event" in df_fix.columns:
        has_orig_col = "orig_event" in df_fix.columns
        fx_ko = pd.to_datetime(df_fix["kickoff_time"], errors="coerce", utc=True) if "kickoff_time" in df_fix.columns else pd.Series(pd.NaT, index=df_fix.index)
        fx_ts = _series_to_epoch_sec(fx_ko)
        _fx_ev = df_fix["event"].tolist()
        _fx_h = df_fix["team_h_short"].tolist() if "team_h_short" in df_fix.columns else [None] * len(df_fix)
        _fx_a = df_fix["team_a_short"].tolist() if "team_a_short" in df_fix.columns else [None] * len(df_fix)
        _fx_orig = df_fix["orig_event"].tolist() if has_orig_col else [None] * len(df_fix)
        for ev_raw, hc_raw, ac_raw, orig_raw, kts in zip(_fx_ev, _fx_h, _fx_a, _fx_orig, fx_ts):
            if pd.notna(ev_raw) and pd.notna(hc_raw) and pd.notna(ac_raw):
                orig_v = None
                if has_orig_col and pd.notna(orig_raw):
                    try:
                        orig_v = int(float(orig_raw))
                    except (TypeError, ValueError):
                        orig_v = None
                cal_entries.append((
                    str(hc_raw).strip(),
                    str(ac_raw).strip(),
                    int(kts),
                    int(ev_raw),
                    orig_v,
                ))

    curr_rows = curr_season_df.copy().sort_values("match_date").reset_index(drop=True)
    try:
        cr_dt = pd.to_datetime(curr_rows["match_date"], errors="coerce")
        if cr_dt.dt.tz is None:
            cr_utc = cr_dt.dt.tz_localize("Europe/Kyiv", nonexistent="shift_forward", ambiguous="NaT").dt.tz_convert("UTC")
        else:
            cr_utc = cr_dt.dt.tz_convert("UTC")
        cr_ts = _series_to_epoch_sec(cr_utc)
    except Exception:
        cr_ts = np.zeros(len(curr_rows), dtype="int64")

    pair_to_df_idx: dict[tuple[str, str], list[int]] = {}
    for d_idx, (h, a) in enumerate(zip(curr_rows["home_team_code"], curr_rows["away_team_code"])):
        pair_to_df_idx.setdefault((str(h).strip(), str(a).strip()), []).append(d_idx)

    pair_to_cal_idx: dict[tuple[str, str], list[int]] = {}
    candidates = []
    for c_idx, (hc, ac, kts, _, _) in enumerate(cal_entries):
        pair = (hc, ac)
        pair_to_cal_idx.setdefault(pair, []).append(c_idx)
        for d_idx in pair_to_df_idx.get(pair, []):
            dts = int(cr_ts[d_idx])
            diff = abs(kts - dts) if (kts and dts) else (10**12)
            candidates.append((diff, c_idx, d_idx))
    candidates.sort(key=lambda x: x[0])

    used_cal: set[int] = set()
    used_df: set[int] = set()
    df_to_cal: dict[int, int] = {}
    for _, c_idx, d_idx in candidates:
        if c_idx in used_cal or d_idx in used_df:
            continue
        used_cal.add(c_idx)
        used_df.add(d_idx)
        df_to_cal[d_idx] = c_idx

    gw_assigned: list[int | None] = []
    orig_gw_assigned: list[int | None] = []
    for d_idx, (h, a) in enumerate(zip(curr_rows["home_team_code"], curr_rows["away_team_code"])):
        c_idx = df_to_cal.get(d_idx)
        if c_idx is None:
            cands = pair_to_cal_idx.get((str(h).strip(), str(a).strip()), [])
            unused = [ci for ci in cands if ci not in used_cal]
            if unused:
                c_idx = unused[0]
            elif cands:
                c_idx = cands[0]
        if c_idx is not None:
            gw_assigned.append(cal_entries[c_idx][3])
            orig_gw_assigned.append(cal_entries[c_idx][4])
        else:
            gw_assigned.append(None)
            orig_gw_assigned.append(None)

    curr_rows["gw"] = gw_assigned
    curr_rows["orig_gw"] = orig_gw_assigned
    curr_rows_gw = curr_rows.dropna(subset=["gw"]).copy()
    curr_rows_gw["gw"] = curr_rows_gw["gw"].astype(int)

    # Stacked played matches in current season for per-GW rating snapshots
    cs_played = curr_rows_gw.dropna(subset=["match_result"]).copy()
    cs_h = cs_played[["gw", "match_date", "home_team_code", "home_rating_att_post", "home_rating_def_post", "home_rating_att", "home_rating_def"]].copy()
    cs_h["code"] = cs_h["home_team_code"].astype(str)
    cs_h["att"] = cs_h["home_rating_att_post"].fillna(cs_h["home_rating_att"])
    cs_h["def"] = cs_h["home_rating_def_post"].fillna(cs_h["home_rating_def"])
    cs_a = cs_played[["gw", "match_date", "away_team_code", "away_rating_att_post", "away_rating_def_post", "away_rating_att", "away_rating_def"]].copy()
    cs_a["code"] = cs_a["away_team_code"].astype(str)
    cs_a["att"] = cs_a["away_rating_att_post"].fillna(cs_a["away_rating_att"])
    cs_a["def"] = cs_a["away_rating_def_post"].fillna(cs_a["away_rating_def"])
    cs_team_played = pd.concat(
        [cs_h[["gw", "match_date", "code", "att", "def"]], cs_a[["gw", "match_date", "code", "att", "def"]]],
        ignore_index=True,
    ).dropna(subset=["att", "def"]).sort_values(["gw", "match_date"])

    # Post-preseason starting ratings per team (pre-match rating from earliest match of the current season)
    start_h = curr_rows[["match_date", "home_team_code", "home_rating_att", "home_rating_def"]].rename(
        columns={"home_team_code": "code", "home_rating_att": "att", "home_rating_def": "def"}
    )
    start_a = curr_rows[["match_date", "away_team_code", "away_rating_att", "away_rating_def"]].rename(
        columns={"away_team_code": "code", "away_rating_att": "att", "away_rating_def": "def"}
    )
    start_df = (
        pd.concat([start_h, start_a], ignore_index=True)
        .dropna(subset=["code", "att", "def"])
        .sort_values("match_date")
    )
    def _add_disp_date_cols(df_in: pd.DataFrame) -> pd.DataFrame:
        if df_in.empty:
            return df_in
        md = pd.to_datetime(df_in["match_date"], errors="coerce")
        try:
            if md.dt.tz is None:
                disp = md.dt.tz_localize("Europe/Kyiv", nonexistent="shift_forward", ambiguous="NaT").dt.tz_convert(_utz)
            else:
                disp = md.dt.tz_convert(_utz)
            disp = disp.fillna(md)
        except Exception:
            disp = md
        out_df = df_in.copy()
        out_df["_date_str"], out_df["_date_short"] = _fast_disp_pair(disp, pad_day=True)
        return out_df

    curr_rows_gw = _add_disp_date_cols(curr_rows_gw)
    season_start_ratings = {
        str(r.Index): (float(r.att), float(r.def_))
        for r in start_df.groupby("code").first()[["att", "def"]].rename(columns={"def": "def_"}).itertuples()
    }

    gw_list = sorted(curr_rows_gw["gw"].unique().tolist())
    gw_groups = {int(g): grp for g, grp in curr_rows_gw.groupby("gw", sort=False)}
    cs_by_gw: dict[int, list[tuple[str, float, float]]] = {}
    if not cs_team_played.empty:
        for g, grp_cs in cs_team_played.groupby("gw", sort=False):
            cs_by_gw[int(g)] = list(
                zip(
                    grp_cs["code"].astype(str).tolist(),
                    grp_cs["att"].to_numpy(dtype=float).tolist(),
                    grp_cs["def"].to_numpy(dtype=float).tolist(),
                )
            )
    running_r: dict[str, tuple[float, float]] = dict(season_start_ratings)
    gw_matches = {}
    gw_ratings = {}
    unplayed_gws = []
    team_base_map = {t["code"]: t for t in teams}

    for gw in gw_list:
        gw_int = int(gw)
        g_df = gw_groups[gw_int].sort_values(["match_date", "home_team", "away_team"])
        gw_matches[str(gw)] = [format_match_row(r) for r in g_df.to_dict("records")]
        played_g = g_df.dropna(subset=["match_result"])
        unplayed_g = g_df[g_df["match_result"].isna()]
        if not unplayed_g.empty:
            unplayed_gws.append(gw_int)

        if not played_g.empty:
            as_of_dt = played_g["match_date"].max()
            for c_s, a_v, d_v in cs_by_gw.get(gw_int, ()):
                running_r[c_s] = (a_v, d_v)
            snap_teams = []
            for t_code in current_codes:
                base_t = team_base_map.get(str(t_code))
                if not base_t:
                    continue
                att_f, def_f = running_r.get(str(t_code), (base_t["att"], base_t["def"]))
                entry = {
                    "code": base_t["code"],
                    "name": base_t["name"],
                    "att": round(att_f, 3),
                    "def": round(def_f, 3),
                    "overall": round(att_f - def_f, 3),
                }
                entry.update(compute_window_deltas(base_t["code"], att_f, def_f, as_of_dt))
                snap_teams.append(entry)

            snap_teams.sort(key=lambda x: -x["overall"])
            a_ord = {t["code"]: i + 1 for i, t in enumerate(sorted(snap_teams, key=lambda x: -x["att"]))}
            d_ord = {t["code"]: i + 1 for i, t in enumerate(sorted(snap_teams, key=lambda x: x["def"]))}
            for idx_r, t in enumerate(snap_teams, 1):
                t["ovr_rank"] = idx_r
                t["att_rank"] = a_ord[t["code"]]
                t["def_rank"] = d_ord[t["code"]]

            gw_ratings[str(gw)] = {
                "as_of": as_of_dt.strftime("%d/%m/%Y"),
                "played": int(len(played_g)),
                "total": int(len(g_df)),
                "neutral_sc": _extract_neutral_sc(played_g, fallback=current_neutral_sc),
                "teams": snap_teams,
            }
        else:
            gw_ratings[str(gw)] = {
                "as_of": latest_played_dt.strftime("%d/%m/%Y"),
                "played": 0,
                "total": int(len(g_df)),
                "neutral_sc": current_neutral_sc,
                "teams": [
                    {
                        "code": t["code"],
                        "name": t["name"],
                        "att": t["att"],
                        "def": t["def"],
                        "overall": t["overall"],
                        "ovr_rank": t["ovr_rank"],
                        "att_rank": t["att_rank"],
                        "def_rank": t["def_rank"],
                        "d7": t["d7"],
                        "d14": t["d14"],
                        "d30": t["d30"],
                    }
                    for t in teams
                ],
            }

    default_gw = min(unplayed_gws) if unplayed_gws else (max(gw_list) if gw_list else 1)

    # Expose current-season cross-tier play-offs under "PO" tab without polluting teams table
    if current_season and "is_cross_tier" in df_league_all.columns:
        df_ct_curr = df_league_all[
            (df_league_all["season"] == current_season)
            & df_league_all["is_cross_tier"].fillna(False).astype(bool)
        ].copy()
        if not df_ct_curr.empty:
            df_ct_curr["match_date"] = pd.to_datetime(df_ct_curr["match_date"])
            df_ct_curr = _add_disp_date_cols(df_ct_curr.sort_values(["match_date", "home_team", "away_team"]))
            po_rows = [dict(format_match_row(r), round_label="Play-off") for r in df_ct_curr.to_dict("records")]
            gw_matches["PO"] = po_rows
            last_reg_key = str(max(gw_list)) if gw_list else None
            last_teams_snap = (
                list(gw_ratings[last_reg_key]["teams"])
                if last_reg_key and last_reg_key in gw_ratings
                else [
                    {
                        "code": t["code"],
                        "name": t["name"],
                        "att": t["att"],
                        "def": t["def"],
                        "overall": t["overall"],
                        "ovr_rank": t["ovr_rank"],
                        "att_rank": t["att_rank"],
                        "def_rank": t["def_rank"],
                        "d7": t["d7"],
                        "d14": t["d14"],
                        "d30": t["d30"],
                    }
                    for t in teams
                ]
            )
            gw_ratings["PO"] = {
                "as_of": df_ct_curr["match_date"].max().strftime("%d/%m/%Y"),
                "played": int(df_ct_curr["match_result"].notna().sum()),
                "total": int(len(df_ct_curr)),
                "neutral_sc": current_neutral_sc,
                "teams": last_teams_snap,
            }
            if "PO" not in gw_list:
                gw_list.append("PO")

    matches = gw_matches.get(str(default_gw), [])

    # Calendar fixtures: when the season is finished (or FotMob already rolled over to next season),
    # build the full-season calendar directly from curr_rows_gw so finished leagues show their actual
    # season teams, dates, and GW 1..max_gw instead of next year's fixtures.
    calendar = {"active_gw": 1, "max_gw": 38, "fixtures": {}, "gw_dates": {}}
    if season_finished and not curr_rows_gw.empty:
        num_gws = sorted(curr_rows_gw["gw"].dropna().astype(int).unique().tolist())
        if num_gws:
            calendar["active_gw"] = int(num_gws[0])
            calendar["max_gw"] = int(num_gws[-1])
            gw_dates = {}
            for gw_val, grp in curr_rows_gw.groupby("gw"):
                dts = grp["match_date"].dropna()
                if not dts.empty:
                    d0 = dts.min()
                    d1 = dts.max()
                    s0 = f"{d0.day} {d0.strftime('%b')}"
                    s1 = f"{d1.day} {d1.strftime('%b')}"
                    gw_dates[str(int(gw_val))] = s0 if d0.date() == d1.date() else f"{s0} - {s1}"
            calendar["gw_dates"] = gw_dates

            cal_map = {t["code"]: {} for t in teams}
            sum_xg = {t["code"]: 0.0 for t in teams}
            sum_cs = {t["code"]: 0.0 for t in teams}
            cnt_fx = {t["code"]: 0 for t in teams}

            for r in curr_rows_gw.sort_values(["gw", "match_date", "home_team", "away_team"]).to_dict("records"):
                gw_key = str(int(r["gw"]))
                hc = str(r.get("home_team_code", "")).strip()
                ac = str(r.get("away_team_code", "")).strip()
                kd = r.get("match_date")
                dt_str = f"{kd.day} {kd.strftime('%b')}" if pd.notna(kd) else ""

                hx_m = float(r["home_xg"]) if pd.notna(r.get("home_xg")) else 0.0
                ax_m = float(r["away_xg"]) if pd.notna(r.get("away_xg")) else 0.0
                hc_m = float(r["home_cs"]) if pd.notna(r.get("home_cs")) else float(np.exp(-ax_m) * 100.0)
                ac_m = float(r["away_cs"]) if pd.notna(r.get("away_cs")) else float(np.exp(-hx_m) * 100.0)

                hx_o = r.get("home_xg_odds")
                ax_o = r.get("away_xg_odds")
                has_o = pd.notna(hx_o) and pd.notna(ax_o) and float(hx_o) > 0 and float(ax_o) > 0
                if has_o:
                    h_xg_v = round(float(hx_o), 2)
                    a_xg_v = round(float(ax_o), 2)
                    hc_o = r.get("home_cs_odds")
                    ac_o = r.get("away_cs_odds")
                    h_cs_v = round(float(hc_o), 1) if pd.notna(hc_o) else round(float(np.exp(-a_xg_v) * 100.0), 1)
                    a_cs_v = round(float(ac_o), 1) if pd.notna(ac_o) else round(float(np.exp(-h_xg_v) * 100.0), 1)
                else:
                    h_xg_v = round(hx_m, 2)
                    a_xg_v = round(ax_m, 2)
                    h_cs_v = round(hc_m, 1)
                    a_cs_v = round(ac_m, 1)

                if hc in cal_map:
                    entry_h = {"opp": ac, "home": True, "dt": dt_str, "xg": h_xg_v, "cs": h_cs_v, "has_odds": bool(has_o)}
                    if has_o:
                        entry_h["model_xg"] = round(hx_m, 2)
                        entry_h["model_cs"] = round(hc_m, 1)
                    cal_map[hc].setdefault(gw_key, []).append(entry_h)
                    sum_xg[hc] += h_xg_v
                    sum_cs[hc] += h_cs_v
                    cnt_fx[hc] += 1

                if ac in cal_map:
                    entry_a = {"opp": hc, "home": False, "dt": dt_str, "xg": a_xg_v, "cs": a_cs_v, "has_odds": bool(has_o)}
                    if has_o:
                        entry_a["model_xg"] = round(ax_m, 2)
                        entry_a["model_cs"] = round(ac_m, 1)
                    cal_map[ac].setdefault(gw_key, []).append(entry_a)
                    sum_xg[ac] += a_xg_v
                    sum_cs[ac] += a_cs_v
                    cnt_fx[ac] += 1

            for tc, gw_dict in cal_map.items():
                n = cnt_fx.get(tc, 0)
                base_xg = (sum_xg[tc] / n) if n > 0 else 0.0
                base_cs = (sum_cs[tc] / n) if n > 0 else 0.0
                for entries in gw_dict.values():
                    for e in entries:
                        e["xg_rel"] = round(e["xg"] - base_xg, 2)
                        e["cs_rel"] = round(e["cs"] - base_cs, 1)
                        e["xg_fdr"] = round(e["xg"] / base_xg, 2) if base_xg > 0 else 1.0
                        e["cs_fdr"] = round(e["cs"] / base_cs, 2) if base_cs > 0 else 1.0
            calendar["fixtures"] = cal_map
    elif df_fix is not None and not df_fix.empty and "event" in df_fix.columns:
        fix = df_fix.copy()
        fix["event"] = pd.to_numeric(fix["event"], errors="coerce")
        fix = fix.dropna(subset=["event"]).copy()
        if "kickoff_time" in fix.columns:
            fix["kickoff_dt"] = pd.to_datetime(fix["kickoff_time"], errors="coerce", utc=True, format="mixed").dt.tz_convert(_utz)
        if not fix.empty:
            fix["event"] = fix["event"].astype(int)
            fix_events = set(fix["event"].tolist())
            if int(default_gw) in fix_events:
                active_gw = int(default_gw)
            elif "kickoff_dt" in fix.columns:
                now_utc = datetime.now(timezone.utc)
                fut = fix[fix["kickoff_dt"] > now_utc]
                active_gw = int(fut["event"].min()) if not fut.empty else int(fix["event"].max())
            else:
                active_gw = int(fix["event"].min())
            fix = fix[fix["event"] >= active_gw].copy()
        if not fix.empty:
            calendar["active_gw"] = int(fix["event"].min())
            calendar["max_gw"] = int(fix["event"].max())
            gw_dates = {}
            if "kickoff_dt" in fix.columns:
                for gw_val, grp in fix.groupby("event"):
                    dts = grp["kickoff_dt"].dropna()
                    if not dts.empty:
                        d0 = dts.min()
                        d1 = dts.max()
                        s0 = f"{d0.day} {d0.strftime('%b')}"
                        s1 = f"{d1.day} {d1.strftime('%b')}"
                        gw_dates[str(int(gw_val))] = s0 if d0.date() == d1.date() else f"{s0} - {s1}"
            calendar["gw_dates"] = gw_dates
            pair_to_odds = {}
            for cr in curr_rows.to_dict("records"):
                cr_res = cr.get("match_result")
                if pd.notna(cr_res) and str(cr_res).strip() and str(cr_res).strip().lower() not in ("none", "nan"):
                    continue
                cr_gw = cr.get("gw")
                if pd.isna(cr_gw):
                    continue
                try:
                    gw_int = int(cr_gw)
                except (TypeError, ValueError):
                    continue
                ch = str(cr.get("home_team_code", "")).strip()
                ca = str(cr.get("away_team_code", "")).strip()
                if not ch or not ca:
                    continue
                hx_o = cr.get("home_xg_odds")
                ax_o = cr.get("away_xg_odds")
                if pd.notna(hx_o) and pd.notna(ax_o) and float(hx_o) > 0 and float(ax_o) > 0:
                    h_xg_v = round(float(hx_o), 2)
                    a_xg_v = round(float(ax_o), 2)
                    hc_o = cr.get("home_cs_odds")
                    ac_o = cr.get("away_cs_odds")
                    h_cs_v = round(float(hc_o), 1) if pd.notna(hc_o) else round(float(np.exp(-a_xg_v) * 100.0), 1)
                    a_cs_v = round(float(ac_o), 1) if pd.notna(ac_o) else round(float(np.exp(-h_xg_v) * 100.0), 1)
                    pair_to_odds[(gw_int, ch, ca)] = ((h_xg_v, h_cs_v), (a_xg_v, a_cs_v))

            def _make_cal_entry(opp_code: str, is_home: bool, dt_s: str, m_xg: float, m_cs: float, m_xg_r: float, m_cs_r: float, m_xg_f: float, m_cs_f: float, odds_pair):
                if odds_pair is not None:
                    o_xg, o_cs = odds_pair
                    base_xg = m_xg - m_xg_r
                    base_cs = m_cs - m_cs_r
                    return {
                        "opp": opp_code,
                        "home": is_home,
                        "dt": dt_s,
                        "xg": o_xg,
                        "cs": o_cs,
                        "xg_rel": round(o_xg - base_xg, 2),
                        "cs_rel": round(o_cs - base_cs, 1),
                        "xg_fdr": round(m_xg_f * (o_xg / m_xg), 2) if m_xg > 0 else round(m_xg_f, 2),
                        "cs_fdr": round(m_cs_f * (o_cs / m_cs), 2) if m_cs > 0 else round(m_cs_f, 2),
                        "has_odds": True,
                        "model_xg": round(m_xg, 2),
                        "model_cs": round(m_cs, 1),
                    }
                return {
                    "opp": opp_code,
                    "home": is_home,
                    "dt": dt_s,
                    "xg": round(m_xg, 2),
                    "cs": round(m_cs, 1),
                    "xg_rel": round(m_xg_r, 2),
                    "cs_rel": round(m_cs_r, 1),
                    "xg_fdr": round(m_xg_f, 2),
                    "cs_fdr": round(m_cs_f, 2),
                    "has_odds": False,
                }

            cal_map = {t["code"]: {} for t in teams}
            has_rel = all(c in fix.columns for c in ("home_xg_rel", "away_xg_rel", "home_cs_rel", "away_cs_rel"))
            has_fdr = all(c in fix.columns for c in ("home_xg_fdr", "away_xg_fdr", "home_cs_fdr", "away_cs_fdr"))
            for r in fix.to_dict("records"):
                gw_key = str(int(r["event"]))
                hc = str(r.get("team_h_short", "")).strip()
                ac = str(r.get("team_a_short", "")).strip()
                kd = r.get("kickoff_dt")
                dt_str = f"{kd.day} {kd.strftime('%b')}" if pd.notna(kd) else ""
                odds_match = pair_to_odds.get((int(r["event"]), hc, ac))
                if hc in cal_map:
                    cal_map[hc].setdefault(gw_key, []).append(
                        _make_cal_entry(
                            ac, True, dt_str,
                            float(r["home_xg"]), float(r["home_cs"]),
                            float(r["home_xg_rel"]) if has_rel and pd.notna(r["home_xg_rel"]) else 0.0,
                            float(r["home_cs_rel"]) if has_rel and pd.notna(r["home_cs_rel"]) else 0.0,
                            float(r["home_xg_fdr"]) if has_fdr and pd.notna(r["home_xg_fdr"]) else 1.0,
                            float(r["home_cs_fdr"]) if has_fdr and pd.notna(r["home_cs_fdr"]) else 1.0,
                            odds_match[0] if odds_match else None,
                        )
                    )
                if ac in cal_map:
                    cal_map[ac].setdefault(gw_key, []).append(
                        _make_cal_entry(
                            hc, False, dt_str,
                            float(r["away_xg"]), float(r["away_cs"]),
                            float(r["away_xg_rel"]) if has_rel and pd.notna(r["away_xg_rel"]) else 0.0,
                            float(r["away_cs_rel"]) if has_rel and pd.notna(r["away_cs_rel"]) else 0.0,
                            float(r["away_xg_fdr"]) if has_fdr and pd.notna(r["away_xg_fdr"]) else 1.0,
                            float(r["away_cs_fdr"]) if has_fdr and pd.notna(r["away_cs_fdr"]) else 1.0,
                            odds_match[1] if odds_match else None,
                        )
                    )
            calendar["fixtures"] = cal_map

    # Historical ratings for ALL PL teams (current 20 + historical 22) across seasons
    _df_played_hist = df_played
    if is_uefa and df_hist_cal is not None and not df_hist_cal.empty and "season" in df_hist_cal.columns:
        _hist_min_dt: dict[str, pd.Timestamp] = {}
        _hist_clubs: dict[str, set[str]] = {}
        for _hs, _hgrp in df_hist_cal.groupby(df_hist_cal["season"].astype(str)):
            if "kickoff_time" in _hgrp.columns:
                _hko = pd.to_datetime(_hgrp["kickoff_time"], errors="coerce", utc=True).dropna()
                if not _hko.empty:
                    _hist_min_dt[_hs] = _hko.min().tz_localize(None) - pd.Timedelta(days=5)
            if {"team_h_code", "team_a_code"}.issubset(_hgrp.columns):
                _hist_clubs[_hs] = (
                    set(_hgrp["team_h_code"].dropna().astype(str).str.strip())
                    | set(_hgrp["team_a_code"].dropna().astype(str).str.strip())
                )
        if _hist_min_dt or _hist_clubs:
            _p_s = _df_played_hist["season"].astype(str)
            _p_dt = pd.to_datetime(_df_played_hist["match_date"], errors="coerce")
            if getattr(_p_dt.dt, "tz", None) is not None:
                _p_dt = _p_dt.dt.tz_convert("UTC").dt.tz_localize(None)
            _p_hc = _df_played_hist["home_team_code"].astype(str).str.strip()
            _p_ac = _df_played_hist["away_team_code"].astype(str).str.strip()
            _keep = pd.Series(True, index=_df_played_hist.index)
            for _hs in _hist_min_dt.keys() | _hist_clubs.keys():
                _sm = _p_s == _hs
                if not _sm.any():
                    continue
                _ok = pd.Series(True, index=_df_played_hist.index)
                if _hs in _hist_min_dt:
                    _ok &= (_p_dt >= _hist_min_dt[_hs])
                if _hs in _hist_clubs and _hist_clubs[_hs]:
                    _ok &= _p_hc.isin(_hist_clubs[_hs]) & _p_ac.isin(_hist_clubs[_hs])
                _keep &= (~_sm) | _ok
            _df_played_hist = _df_played_hist[_keep]

    hist_home = _df_played_hist[
        ["match_date", "season", "home_team_code", "home_team", "home_color_light", "home_color_dark", "home_rating_att_post", "home_rating_def_post"]
    ].rename(columns={
        "match_date": "date",
        "home_team_code": "code",
        "home_team": "name",
        "home_color_light": "cl",
        "home_color_dark": "cd",
        "home_rating_att_post": "att",
        "home_rating_def_post": "def",
    })
    hist_away = _df_played_hist[
        ["match_date", "season", "away_team_code", "away_team", "away_color_light", "away_color_dark", "away_rating_att_post", "away_rating_def_post"]
    ].rename(columns={
        "match_date": "date",
        "away_team_code": "code",
        "away_team": "name",
        "away_color_light": "cl",
        "away_color_dark": "cd",
        "away_rating_att_post": "att",
        "away_rating_def_post": "def",
    })
    df_hist = pd.concat([hist_home, hist_away], ignore_index=True).dropna(subset=["code", "att", "def"])
    df_hist = df_hist[df_hist["season"].astype(str) != "2009/10"].sort_values("date")
    df_hist["code"] = df_hist["code"].astype(str)
    df_hist["ovr"] = df_hist["att"] - df_hist["def"]
    df_hist["d_str"] = _fast_iso_dates(df_hist["date"])

    curr_code_set = {str(c) for c in current_codes}
    hist_only_meta = {}
    _hist_only_df = df_hist[~df_hist["code"].isin(curr_code_set)].drop_duplicates(subset=["code"], keep="last")
    for r in _hist_only_df.to_dict("records"):
        c = str(r["code"])
        cl_v, cd_v = resolve_team_colors(
            c,
            str(r["cl"]) if pd.notna(r["cl"]) else code_color_light.get(c, "#2563eb"),
            str(r["cd"]) if pd.notna(r["cd"]) else code_color_dark.get(c, "#38bdf8"),
            color_overrides=color_overrides,
        )
        hist_only_meta[c] = {
            "code": c,
            "name": str(r["name"]) if pd.notna(r["name"]) else c,
            "color_light": cl_v,
            "color_dark": cd_v,
            "logo": team_logo_url(str(r["name"]) if pd.notna(r["name"]) else c, c, fotmob_by_name, fotmob_by_code),
        }

    history: dict[str, list[list]] = {}
    seasons_hist = sorted({str(s) for s in df_hist["season"].dropna().unique()}, reverse=True)
    cur_s_str = str(current_season or "")
    history_seasons = ([cur_s_str] if cur_s_str and cur_s_str not in seasons_hist else []) + list(seasons_hist)
    season_to_idx = {s: i for i, s in enumerate(history_seasons)}
    for code, grp in df_hist.groupby("code"):
        grp_u = grp.drop_duplicates(subset=["d_str"], keep="last")
        c_str = str(code)
        _ds = grp_u["d_str"].tolist()
        _ss = grp_u["season"].astype(str).tolist()
        _atts = np.round(grp_u["att"].to_numpy(dtype=float), 3).tolist()
        _defs = np.round(grp_u["def"].to_numpy(dtype=float), 3).tolist()
        _ovrs = np.round(grp_u["ovr"].to_numpy(dtype=float), 3).tolist()
        history[c_str] = [
            [d_v, season_to_idx[s_v], a_v, df_v, o_v]
            for d_v, s_v, a_v, df_v, o_v in zip(_ds, _ss, _atts, _defs, _ovrs)
        ]
        if c_str in hist_only_meta:
            hist_only_meta[c_str]["seasons"] = sorted(set(_ss), reverse=True)

    history_teams = sorted(hist_only_meta.values(), key=lambda x: x["name"])

    # External cross-tier play-off opponents (for name/color/logo lookup in PO matches ONLY)
    ext_teams: dict[str, dict] = {}
    if "is_cross_tier" in df_league_all.columns:
        df_ct_all = df_league_all[df_league_all["is_cross_tier"].fillna(False).astype(bool)]
        known_codes = curr_code_set | set(hist_only_meta.keys())
        for r in df_ct_all.to_dict("records"):
            for side in ("home", "away"):
                c_raw = r.get(f"{side}_team_code")
                if pd.isna(c_raw):
                    continue
                c = str(c_raw).strip()
                if not c or c in known_codes or c in ext_teams:
                    continue
                tname = str(r.get(f"{side}_team", c)) if pd.notna(r.get(f"{side}_team")) else c
                cl_v, cd_v = resolve_team_colors(
                    c,
                    str(r.get(f"{side}_color_light")) if pd.notna(r.get(f"{side}_color_light")) else "#2563eb",
                    str(r.get(f"{side}_color_dark")) if pd.notna(r.get(f"{side}_color_dark")) else "#38bdf8",
                    color_overrides=color_overrides,
                )
                ext_teams[c] = {
                    "code": c,
                    "name": tname,
                    "color_light": cl_v,
                    "color_dark": cd_v,
                    "logo": team_logo_url(tname, c, fotmob_by_name, fotmob_by_code),
                }

    season_archive = _build_season_archive(df_league_all, str(current_season or ""), df_hist_cal, user_tz=_utz)
    cur_s_str = str(current_season or "")

    # Append daily end-of-day live snapshots between matchdays + per-run 7d live history
    # Matchday priority: keep post-match closing-odds rating on days when a team played a match.
    played_dates_by_code: dict[str, set[str]] = {}
    if cur_s_str and not df_hist.empty:
        cur_hist = df_hist[df_hist["season"].astype(str) == cur_s_str]
        try:
            _hd = pd.to_datetime(cur_hist["date"], errors="coerce")
            if _hd.dt.tz is None:
                _hd_disp = _hd.dt.tz_localize("Europe/Kyiv", nonexistent="shift_forward", ambiguous="NaT").dt.tz_convert(_utz)
            else:
                _hd_disp = _hd.dt.tz_convert(_utz)
            _hd_str = _fast_iso_dates(_hd_disp.fillna(_hd))
        except Exception:
            _hd_str = cur_hist["d_str"].astype(str).tolist()
        for c_val, d_val in zip(cur_hist["code"].astype(str).tolist(), _hd_str):
            played_dates_by_code.setdefault(c_val, set()).add(d_val)

    live_history: dict[str, list[list]] = {}
    cur_s_idx = season_to_idx.get(cur_s_str, 0)
    if cur_s_str and df_snapshots is not None and not df_snapshots.empty:
        _snap_mask = pd.Series(True, index=df_snapshots.index)
        if "league" in df_snapshots.columns:
            _snap_mask &= df_snapshots["league"].astype(str) == str(league_name)
        if "country" in df_snapshots.columns and not curr_season_df.empty and "country" in curr_season_df.columns:
            cur_country = str(curr_season_df["country"].dropna().iloc[0]) if curr_season_df["country"].notna().any() else ""
            if cur_country:
                _snap_mask &= df_snapshots["country"].astype(str) == cur_country
        snap = df_snapshots.loc[_snap_mask].copy()
        if not snap.empty and "timestamp" in snap.columns:
            name_to_code = {str(v).strip(): str(k).strip() for k, v in code_to_name.items()}

            snap["code"] = [
                tid_to_code_map.get(str(tid).strip()) or name_to_code.get(str(tname).strip())
                for tid, tname in zip(snap.get("team_id", pd.Series("", index=snap.index)), snap.get("team_name", pd.Series("", index=snap.index)))
            ]
            snap["ts_dt"] = pd.to_datetime(snap["timestamp"], errors="coerce")
            snap = snap.dropna(subset=["code", "ts_dt", "att_live", "def_live"]).sort_values("ts_dt")
            if season_finished and pd.notna(season_end_dt):
                snap = snap[snap["ts_dt"] <= season_end_dt]
            if not snap.empty:
                try:
                    if snap["ts_dt"].dt.tz is None:
                        _ts_disp = snap["ts_dt"].dt.tz_localize("Europe/Kyiv", nonexistent="shift_forward", ambiguous="NaT").dt.tz_convert(_utz)
                    else:
                        _ts_disp = snap["ts_dt"].dt.tz_convert(_utz)
                    _ts_disp = _ts_disp.fillna(snap["ts_dt"])
                except Exception:
                    _ts_disp = snap["ts_dt"]
                snap["code"] = snap["code"].astype(str)
                snap["d_str"] = _fast_iso_dates(_ts_disp)
                snap["ts_min"] = _fast_iso_mins(_ts_disp)

                # 1) Daily end-of-day points on main Ratings History (skip matchdays)
                snap_daily = snap.drop_duplicates(subset=["code", "d_str"], keep="last")
                for c_str, grp_d in snap_daily.groupby("code"):
                    c_str = str(c_str)
                    played_days = played_dates_by_code.get(c_str, set())
                    pts = history.setdefault(c_str, [])
                    idx_by_key = {(p[1], p[0]): i for i, p in enumerate(pts)}
                    _att_arr = grp_d["att_live"].to_numpy(dtype=float)
                    _def_arr = grp_d["def_live"].to_numpy(dtype=float)
                    _ovr_arr = (
                        pd.to_numeric(grp_d["overall_live"], errors="coerce").fillna(grp_d["att_live"] - grp_d["def_live"]).to_numpy(dtype=float)
                        if "overall_live" in grp_d.columns
                        else (_att_arr - _def_arr)
                    )
                    for d_s, a_v, df_v, o_v in zip(
                        grp_d["d_str"].tolist(),
                        np.round(_att_arr, 3).tolist(),
                        np.round(_def_arr, 3).tolist(),
                        np.round(_ovr_arr, 3).tolist(),
                    ):
                        if d_s in played_days:
                            continue
                        pt = [d_s, cur_s_idx, a_v, df_v, o_v, 1]
                        k = (cur_s_idx, d_s)
                        if k in idx_by_key:
                            pts[idx_by_key[k]] = pt
                        else:
                            idx_by_key[k] = len(pts)
                            pts.append(pt)

                # 2) Per-run live history for the last 7 days:
                #    full 10-min resolution for last 48h, hourly buckets for days 2-7
                if not season_finished:
                    max_ts = snap["ts_dt"].max()
                    snap_7d = snap[snap["ts_dt"] >= (max_ts - pd.Timedelta(days=7))]
                    cutoff_48h = max_ts - pd.Timedelta(hours=48)
                    snap_recent = snap_7d[snap_7d["ts_dt"] >= cutoff_48h].drop_duplicates(subset=["code", "ts_min"], keep="last")
                    snap_older = snap_7d[snap_7d["ts_dt"] < cutoff_48h]
                    if not snap_older.empty:
                        snap_older = snap_older.assign(_ts_hr=snap_older["ts_dt"].dt.floor("h")).drop_duplicates(subset=["code", "_ts_hr"], keep="last").drop(columns=["_ts_hr"])
                        snap_7d = pd.concat([snap_older, snap_recent], ignore_index=True).sort_values("ts_dt")
                    else:
                        snap_7d = snap_recent.sort_values("ts_dt")
                    max_ts_min = str(snap_7d["ts_min"].iloc[-1]) if not snap_7d.empty else ""
                    for c_str, grp_l in snap_7d.groupby("code"):
                        c_str = str(c_str)
                        _att_l = grp_l["att_live"].to_numpy(dtype=float)
                        _def_l = grp_l["def_live"].to_numpy(dtype=float)
                        _ovr_l = (
                            pd.to_numeric(grp_l["overall_live"], errors="coerce").fillna(grp_l["att_live"] - grp_l["def_live"]).to_numpy(dtype=float)
                            if "overall_live" in grp_l.columns
                            else (_att_l - _def_l)
                        )
                        pts_live = [
                            [ts_v, a_v, df_v, o_v]
                            for ts_v, a_v, df_v, o_v in zip(
                                grp_l["ts_min"].tolist(),
                                np.round(_att_l, 3).tolist(),
                                np.round(_def_l, 3).tolist(),
                                np.round(_ovr_l, 3).tolist(),
                            )
                        ]
                        if pts_live and max_ts_min and pts_live[-1][0] < max_ts_min:
                            last_dt_c = grp_l["ts_dt"].iloc[-1]
                            if pd.notna(last_dt_c) and (max_ts - last_dt_c) <= pd.Timedelta(hours=24):
                                pts_live.append([max_ts_min, pts_live[-1][1], pts_live[-1][2], pts_live[-1][3]])
                        live_history[c_str] = pts_live

    # Fallback: ensure today's live calibrated rating point (R_live) is present unless team played today
    try:
        live_d_str = pd.Timestamp.now(tz=_utz).strftime("%Y-%m-%d")
    except Exception:
        live_d_str = pd.Timestamp.now().strftime("%Y-%m-%d")
    if cur_s_str and not season_finished:
        for t in teams:
            c_str = str(t["code"])
            played_days = played_dates_by_code.get(c_str, set())
            pts = history.setdefault(c_str, [])
            if live_d_str not in played_days:
                has_today = any(p[0] == live_d_str and p[1] == cur_s_idx for p in pts)
                if not has_today:
                    pts.append([
                        live_d_str,
                        cur_s_idx,
                        round(float(t["att"]), 3),
                        round(float(t["def"]), 3),
                        round(float(t["overall"]), 3),
                        1,
                    ])
    for _pts_sort in history.values():
        _pts_sort.sort(key=lambda p: p[0])
    available_seasons = ([cur_s_str] if cur_s_str else []) + [
        s for s in seasons_hist if str(s) != cur_s_str and str(s) in season_archive
    ]

    forecast = None
    try:
        forecast = _build_season_forecast(df_fix, code_to_name, is_uefa=bool(is_uefa), league_name=league_name, n_sims=5000)
    except Exception:
        forecast = None

    return {
        "store_key": store_key,
        "last_updated": last_update_str,
        "current_season": cur_s_str,
        "season_finished": season_finished,
        "season_end_date": (
            curr_played_max_dt.strftime("%Y-%m-%d")
            if season_finished and pd.notna(curr_played_max_dt)
            else None
        ),
        "seasons": seasons_hist,
        "history_fmt": "compact_v1",
        "arch_fmt": "compact_v1",
        "history_seasons": history_seasons,
        "available_seasons": available_seasons,
        "season_archive": season_archive,
        "teams": teams,
        "history_teams": history_teams,
        "ext_teams": ext_teams,
        "is_uefa": bool(is_uefa),
        "neutral_sc": current_neutral_sc,
        "live_history": live_history,
        "matches": matches,
        "gw_list": gw_list,
        "default_gw": default_gw,
        "gw_matches": gw_matches,
        "gw_ratings": gw_ratings,
        "calendar": calendar,
        "history": history,
        "forecast": forecast,
    }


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
    --primary: #0369a1;
    --primary-fg: #ffffff;
    --green: #047857;
    --amber: #b45309;
    --red: #be123c;
    --shadow: 0 2px 10px rgba(15, 23, 42, 0.05);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 13px;
    line-height: 1.4;
    font-variant-numeric: tabular-nums;
    -webkit-font-smoothing: antialiased;
  }
  .shell {
    width: 100%;
    max-width: 1560px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 4px 2px 14px 2px;
  }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: var(--shadow);
  }
  .nav-bar {
    padding: 7px 12px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .tabs-wrap {
    display: inline-flex;
    flex-wrap: nowrap;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 3px;
    gap: 3px;
  }
  .tab-btn {
    border: none;
    background: transparent;
    color: var(--muted);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    height: 28px;
    padding: 0 14px;
    border-radius: 7.5px;
    font-family: inherit;
    font-size: 12.6px;
    font-weight: 800;
    line-height: 1.25;
    cursor: pointer;
    transition: all 0.14s ease;
    white-space: nowrap;
  }
  .tab-btn:hover { color: var(--text); }
  .tab-btn.active {
    background: var(--primary);
    color: var(--primary-fg);
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.14);
  }
  .nav-right {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .gw-pill-grp {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    height: 30px;
    box-sizing: border-box;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 2px 3px;
  }
  .gw-step {
    border: none;
    background: transparent;
    color: var(--text);
    padding: 4px 8px;
    border-radius: 6px;
    font-size: 11.5px;
    font-weight: 800;
    cursor: pointer;
    line-height: 1;
  }
  .gw-step:hover { background: var(--card); color: var(--primary); }
  .gw-step:disabled { opacity: 0.35; cursor: default; }
  select.sel-gw-inline {
    border: none;
    background: transparent;
    color: var(--text);
    font-size: 12.5px;
    font-weight: 800;
    padding: 3px 4px;
    cursor: pointer;
    outline: none;
  }
  select.sel-gw-inline option {
    background: var(--card);
    color: var(--text);
  }
  .season-pill-grp {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    height: 30px;
    box-sizing: border-box;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 2px 3px;
  }
  select.sel-season-inline {
    border: none;
    background: transparent;
    color: var(--text);
    font-size: 12.5px;
    font-weight: 800;
    padding: 3px 2px;
    cursor: pointer;
    outline: none;
  }
  select.sel-season-inline option {
    background: var(--card);
    color: var(--text);
  }
  .po-round-badge {
    display: inline-block;
    margin-left: 5px;
    padding: 1px 5px;
    border-radius: 5px;
    font-size: 9.8px;
    font-weight: 800;
    color: var(--primary);
    background: rgba(56, 189, 248, 0.14);
    border: 1px solid rgba(56, 189, 248, 0.28);
    vertical-align: middle;
  }
  .upd-meta {
    font-size: 12px;
    color: var(--muted);
    white-space: nowrap;
  }
  .upd-meta b { color: var(--text); }

  /* Tab 1: Team Strength & Matches */
  .overview-grid {
    display: grid;
    grid-template-columns: minmax(340px, 37%) minmax(0, 1fr);
    gap: 12px;
    align-items: start;
  }
  .panel { padding: 12px 14px; }
  .panel-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 10px;
  }
  .panel-title { font-size: 15px; font-weight: 800; }
  .pill {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
    background: var(--card-2);
    border: 1px solid var(--border);
    color: var(--muted);
    white-space: nowrap;
  }
  .pill-btn { cursor: pointer; }
  .pill-btn:hover { border-color: var(--primary); color: var(--text); }

  .table-wrap { width: 100%; overflow-x: auto; }
  table.data-tbl {
    width: 100%;
    border-collapse: collapse;
    font-size: 12.5px;
    text-align: center;
  }
  table.data-tbl th {
    padding: 7px 6px;
    font-size: 11.5px;
    font-weight: 700;
    color: var(--muted);
    border-bottom: 1.5px solid var(--border);
    white-space: nowrap;
    cursor: pointer;
    user-select: none;
  }
  table.data-tbl th:hover { color: var(--text); }
  table.data-tbl td {
    padding: 6.5px 6px;
    border-bottom: 1px solid var(--border);
    vertical-align: middle;
    white-space: nowrap;
  }
  table.data-tbl tbody tr { transition: background 0.12s ease; cursor: pointer; }
  table.data-tbl tbody tr:hover td { background: var(--card-2); }
  table.data-tbl tbody tr.hl-row td {
    background: rgba(2, 132, 199, 0.11);
  }
  @media (min-width: 641px) {
    .ratings-panel table.data-tbl th { padding: 7.5px 6px; }
    .ratings-panel table.data-tbl td { padding: 7.1px 6px; }
  }
  .td-left { text-align: left !important; }
  .td-right { text-align: right !important; }
  .r-val-wrap {
    display: inline-flex;
    align-items: baseline;
    justify-content: center;
    gap: 5px;
  }
  .r-delta {
    font-size: 10.5px;
    font-weight: 800;
    padding: 0.5px 4px;
    border-radius: 4px;
  }
  .ratings-tbl th[data-rsort="att"],
  .ratings-tbl th[data-rsort="def"],
  .ratings-tbl th[data-rsort="overall"],
  .ratings-tbl td:nth-child(n+3) {
    text-align: center;
    font-variant-numeric: tabular-nums;
  }
  .ratings-tbl .r-val-wrap { justify-content: center; }
  .r-delta.pos { color: var(--green); background: rgba(16, 185, 129, 0.14); }
  .r-delta.neg { color: var(--red); background: rgba(225, 29, 72, 0.13); }
  .r-delta.flat { color: var(--muted); background: rgba(100, 116, 139, 0.10); }
  .r-team-full { display: inline; }
  .r-team-abbr { display: none; }
  @media (min-width: 981px) and (max-width: 1380px) {
    .ratings-panel { padding: 10px 10px; }
    .ratings-panel table.data-tbl { font-size: 12px; }
    .ratings-panel table.data-tbl th { padding: 7px 4px; }
    .ratings-panel table.data-tbl td { padding: 6.5px 4px; }
    .ratings-panel .r-val-wrap { gap: 3.5px; }
    .ratings-panel .r-delta { font-size: 10px; padding: 0.5px 3.5px; }
  }
  @media (min-width: 981px) and (max-width: 1280px) {
    .r-team-full { display: none; }
    .r-team-abbr { display: inline; }
    .ratings-panel table.data-tbl th,
    .ratings-panel table.data-tbl td { padding-left: 3px; padding-right: 3px; }
    .ratings-panel .r-val-wrap { gap: 3px; }
  }

  .crest-ico {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    vertical-align: middle;
  }
  .crest-img {
    width: 100%;
    height: 100%;
    object-fit: contain;
    display: block;
    filter: drop-shadow(0 0 1px rgba(128, 128, 128, 0.45));
  }
  .team-dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 999px;
    margin-right: 6px;
    vertical-align: middle;
  }
  .hm-pill {
    display: inline-block;
    padding: 2px 6px;
    border-radius: 6px;
    font-weight: 700;
    min-width: 44px;
  }
  .match-pair { display: inline-flex; align-items: center; gap: 4px; }
  .pair-sep { color: var(--muted); font-weight: 400; }

  /* Mobile match cards (hidden on desktop) */
  .desk-matches-tbl table.data-tbl { table-layout: auto; width: 100%; }
  .desk-matches-tbl th, .desk-matches-tbl td { padding: 6px 4px; }
  .desk-matches-tbl .hm-pill { min-width: 38px; padding: 2px 4px; font-size: 11.2px; }
  .desk-matches-tbl .match-pair { gap: 3px; }
  .desk-matches-tbl .m-team-cell { padding-left: 6px; padding-right: 6px; }
  .desk-matches-tbl .m-score-cell { min-width: 36px; }
  .m-team-abbr, .m-date-short { display: none; }
  .m-team-full, .m-date-full { display: inline; }
  @media (min-width: 981px) and (max-width: 1380px), (min-width: 641px) and (max-width: 980px) {
    .m-team-abbr, .m-date-short { display: inline; }
    .m-team-full, .m-date-full { display: none; }
    .desk-matches-tbl th, .desk-matches-tbl td { padding: 5.5px 3px; font-size: 11.5px; }
    .desk-matches-tbl .hm-pill { min-width: 33px; padding: 1.5px 3px; font-size: 10.5px; }
    .desk-matches-tbl .match-pair { gap: 2px; }
    .desk-matches-tbl .po-round-badge { margin-left: 3px; padding: 0.5px 4px; font-size: 9px; }
  }
  .mob-matches { display: none; flex-direction: column; gap: 7px; }
  .mob-mc {
    padding: 9px 10px;
    border-radius: 10px;
    background: var(--card-2);
    border: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 5px;
  }
  .mob-mc.hl { border-color: var(--primary); box-shadow: inset 0 0 0 1px var(--primary); }
  .mob-mc-top { display: flex; justify-content: space-between; align-items: center; font-size: 11px; color: var(--muted); }
  .mob-mc-mid {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
    align-items: center;
    font-size: 12.5px;
    font-weight: 800;
    gap: 6px;
  }
  .mob-team-h {
    display: inline-flex;
    align-items: center;
    justify-content: flex-end;
    gap: 5px;
    min-width: 0;
    text-align: right;
  }
  .mob-team-a {
    display: inline-flex;
    align-items: center;
    justify-content: flex-start;
    gap: 5px;
    min-width: 0;
    text-align: left;
  }
  .mob-team-name {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .mob-mc-bot {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    align-items: center;
    text-align: center;
    gap: 4px;
    font-size: 10.8px;
    color: var(--muted);
  }

  /* Tab 2: Calendar */
  .ctrl-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 10px;
  }
  .ctrl-group { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .seg {
    display: inline-flex;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 2px;
    gap: 2px;
  }
  .seg button {
    border: none;
    background: transparent;
    color: var(--muted);
    padding: 4px 9px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
  }
  .seg button.active { background: var(--primary); color: var(--primary-fg); }
  .seg-sm { padding: 2px; border-radius: 7px; }
  .seg-sm button { padding: 2.5px 8px; font-size: 11px; border-radius: 5px; }
  select.sel {
    background: var(--card-2);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 5px 8px;
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
  }

  .cal-scroll {
    width: 100%;
    overflow-x: auto;
    border: 1px solid var(--border);
    border-radius: 10px;
  }
  table.cal-tbl {
    width: 100%;
    border-collapse: separate;
    border-spacing: 0;
    font-size: 12px;
    text-align: center;
  }
  table.cal-tbl th {
    position: relative;
    padding: 5px 4px;
    font-size: 11.5px;
    font-weight: 700;
    color: var(--muted);
    background: var(--card-2);
    border-bottom: 1.5px solid var(--border);
    border-right: 1px solid var(--border);
    cursor: pointer;
    user-select: none;
    touch-action: manipulation;
    min-width: 72px;
  }
  table.cal-tbl th.sticky-col,
  table.cal-tbl td.sticky-col {
    position: sticky;
    left: 0;
    z-index: 2;
    background: var(--card);
    border-right: 1.5px solid var(--border);
    text-align: center;
    padding: 3.8px 9px;
    width: 168px;
    min-width: 158px;
    max-width: 176px;
    font-weight: 700;
    white-space: nowrap;
  }
  table.cal-tbl th.sticky-col { background: var(--card-2); z-index: 3; text-align: center; }
  table.cal-tbl td {
    padding: 3.8px 4px;
    border-bottom: 1px solid var(--border);
    border-right: 1px solid var(--border);
    vertical-align: middle;
  }
  table.cal-tbl th.sticky-right,
  table.cal-tbl td.sticky-right {
    position: sticky;
    right: 0;
    z-index: 2;
    border-left: 1.5px solid var(--border);
  }
  table.cal-tbl th.sticky-right {
    background: var(--card-2);
    z-index: 3;
    min-width: 56px;
  }
  table.cal-tbl td.avg-cell {
    font-weight: 800;
    background-color: var(--card);
    background-image: linear-gradient(var(--avg-tint, transparent), var(--avg-tint, transparent));
    min-width: 56px;
  }
  .cal-val { font-weight: 800; font-size: 11.8px; line-height: 1.12; }
  .cal-opp { font-size: 9.8px; opacity: 0.78; font-weight: 600; line-height: 1.1; }
  .cal-gw-top {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 4px;
  }
  .cal-gw-hide {
    position: absolute;
    top: 2px;
    right: 2px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 14px;
    height: 14px;
    padding: 0;
    border: none;
    border-radius: 4px;
    background: rgba(148, 163, 184, 0.22);
    color: var(--muted);
    font-size: 11px;
    font-weight: 800;
    line-height: 1;
    cursor: pointer;
    opacity: 0;
    pointer-events: none;
    transition: opacity 0.14s, background 0.12s, color 0.12s;
  }
  table.cal-tbl th:hover .cal-gw-hide,
  table.cal-tbl th:focus-within .cal-gw-hide {
    opacity: 1;
    pointer-events: auto;
  }
  .cal-gw-hide:hover { background: var(--red); color: #ffffff; }
  table.cal-tbl td.cal-has-odds { position: relative; }
  table.cal-tbl td.cal-has-odds::after {
    content: "";
    position: absolute;
    top: 3px;
    right: 3px;
    width: 4px;
    height: 4px;
    border-radius: 50%;
    background: var(--primary);
    opacity: 0.78;
    pointer-events: none;
  }
  .cal-odds-hint {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    font-size: 11px;
    font-weight: 700;
    color: var(--muted);
    margin-left: 8px;
  }
  .cal-odds-dot {
    display: inline-block;
    width: 5px;
    height: 5px;
    border-radius: 50%;
    background: var(--primary);
    opacity: 0.85;
  }
  .cal-gw-dt {
    font-size: 9.5px;
    font-weight: 600;
    color: var(--muted);
    line-height: 1.1;
    margin-top: 2px;
    white-space: nowrap;
  }
  .cal-dgw { box-shadow: inset 0 0 0 1.5px var(--primary); }
  .cal-bgw {
    color: var(--muted);
    font-weight: 700;
    font-size: 10.5px;
    background: repeating-linear-gradient(-45deg, transparent, transparent 4px, rgba(148, 163, 184, 0.09) 4px, rgba(148, 163, 184, 0.09) 8px);
  }
  .cal-rel-hint {
    font-size: 11px;
    font-weight: 600;
    color: var(--muted);
    margin-left: 8px;
  }
  .cal-restore-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 5px;
    margin-bottom: 6px;
  }
  .cal-restore-lbl { font-size: 11px; font-weight: 700; color: var(--muted); }
  .cal-restore-chip {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    padding: 2px 7px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--text);
    font-size: 11px;
    font-weight: 700;
    cursor: pointer;
  }
  .cal-restore-chip:hover { border-color: var(--primary); color: var(--primary); }
  .cal-restore-all {
    padding: 2px 8px;
    border-radius: 999px;
    border: 1px solid rgba(2, 132, 199, 0.35);
    background: rgba(2, 132, 199, 0.12);
    color: var(--primary);
    font-size: 11px;
    font-weight: 700;
    cursor: pointer;
  }
  .cal-range-wrap {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    background: var(--card-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 3px 10px;
  }
  .cal-step {
    padding: 3px 6px;
    font-size: 11px;
    flex-shrink: 0;
  }
  .cal-range-lbl {
    font-size: 11.5px;
    font-weight: 700;
    color: var(--muted);
    white-space: nowrap;
  }
  .cal-range-box {
    position: relative;
    width: 170px;
    height: 20px;
    display: flex;
    align-items: center;
    touch-action: none;
  }
  .cal-range-rail {
    position: absolute;
    left: 0;
    right: 0;
    height: 4px;
    border-radius: 999px;
    background: var(--border);
  }
  .cal-range-fill {
    position: absolute;
    height: 4px;
    border-radius: 999px;
    background: var(--primary);
    pointer-events: none;
  }
  .cal-range-input {
    position: absolute;
    left: 0;
    top: 0;
    width: 100%;
    height: 100%;
    margin: 0;
    background: none;
    pointer-events: none;
    -webkit-appearance: none;
    appearance: none;
  }
  .cal-range-input::-webkit-slider-runnable-track {
    background: transparent;
    border: none;
  }
  .cal-range-input::-moz-range-track {
    background: transparent;
    border: none;
  }
  .cal-range-input::-webkit-slider-thumb {
    -webkit-appearance: none;
    pointer-events: auto;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--primary);
    border: 2px solid var(--card);
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.22);
    cursor: grab;
  }
  .cal-range-input::-webkit-slider-thumb:hover,
  .cal-range-input::-webkit-slider-thumb:active {
    box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.22);
  }
  .cal-range-input::-webkit-slider-thumb:active {
    cursor: grabbing;
    transform: scale(1.06);
  }
  .cal-range-input::-moz-range-thumb {
    pointer-events: auto;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: var(--primary);
    border: 2px solid var(--card);
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.22);
    cursor: grab;
  }
  .cal-range-input::-moz-range-thumb:hover,
  .cal-range-input::-moz-range-thumb:active {
    box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.22);
  }
  .cal-range-input::-moz-range-thumb:active {
    cursor: grabbing;
    transform: scale(1.06);
  }
  .cal-range-val {
    font-size: 11.5px;
    font-weight: 800;
    color: var(--primary);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    min-width: 78px;
    text-align: right;
  }
  .cal-split { margin-top: 12px; }

  /* Tab 3 & 4: Charts */
  .chips-wrap {
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
    margin-bottom: 10px;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 4px 8px;
    border-radius: 999px;
    font-size: 11.5px;
    font-weight: 700;
    background: var(--card-2);
    border: 1px solid var(--border);
    color: var(--muted);
    cursor: pointer;
    user-select: none;
  }
  .chip.on {
    color: var(--text);
    background: var(--card);
    border-color: var(--primary);
    box-shadow: inset 0 0 0 1px var(--primary);
  }
  .pill-btn.active {
    background: var(--primary);
    color: var(--primary-fg);
    border-color: var(--primary);
  }
  .season-chips-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 5px;
    margin-bottom: 10px;
    padding: 6px 8px;
    border-radius: 9px;
    background: var(--card-2);
    border: 1px solid var(--border);
  }
  .svg-stage {
    position: relative;
    width: 100%;
    border: 1px solid var(--border);
    border-radius: 10px;
    background: var(--card-2);
    padding: 8px;
    overflow: hidden;
  }
  .svg-stage.hist-stage {
    padding: 4px 6px;
  }
  .hist-zoom-bar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px;
    margin-bottom: 6px;
  }
  .hist-zoom-hint {
    font-size: 11px;
    color: var(--muted);
    font-weight: 600;
  }
  .hist-zoom-btns {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }
  .hist-z-btn {
    border: 1px solid var(--border);
    background: var(--card-2);
    color: var(--text);
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11.5px;
    font-weight: 800;
    cursor: pointer;
    line-height: 1.3;
  }
  .hist-z-btn:hover { border-color: var(--primary); color: var(--primary); }
  .hist-z-btn:disabled { opacity: 0.4; cursor: default; }
  .chart-tooltip {
    margin-top: 8px;
    padding: 8px 10px;
    border-radius: 9px;
    background: var(--card-2);
    border: 1px solid var(--border);
    font-size: 12px;
    display: flex;
    flex-wrap: wrap;
    gap: 8px 14px;
    align-items: center;
  }

  .quad-layout {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(300px, 31%);
    gap: 12px;
    align-items: stretch;
  }
  .quad-stage {
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 6px;
  }
  .quad-tip {
    position: absolute;
    z-index: 20;
    display: none;
    pointer-events: none;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 8px 10px;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.16);
    min-width: 175px;
    font-size: 11.5px;
    color: var(--text);
  }
  .quad-tip-head {
    display: flex;
    align-items: center;
    gap: 6px;
    font-weight: 800;
    font-size: 12.5px;
    margin-bottom: 4px;
  }
  .quad-tip-grid {
    display: grid;
    grid-template-columns: auto 1fr;
    gap: 2px 10px;
    font-size: 11px;
  }
  .team-detail-card {
    padding: 11px 12px;
    border-radius: 10px;
    background: var(--card-2);
    border: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 8px;
    overflow: hidden;
  }
  .stat-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }
  .stat-box {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 6px 6px;
    text-align: center;
  }
  .stat-box .l { font-size: 10.5px; color: var(--muted); font-weight: 600; }
  .stat-box .v-row {
    display: inline-flex;
    align-items: baseline;
    justify-content: center;
    gap: 4px;
    margin-top: 2px;
  }
  .stat-box .v { font-size: 14px; font-weight: 900; }
  .stat-box .r { font-size: 10.5px; color: var(--primary); font-weight: 800; }
  .q-fix-list {
    position: relative;
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
    gap: 4px;
    justify-content: flex-start;
    overflow-y: auto;
    scrollbar-width: thin;
    -webkit-overflow-scrolling: touch;
  }
  .q-fix-item {
    width: 100%;
    flex-shrink: 0;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    padding: 5px 9px;
    border-radius: 8px;
    background: var(--card);
    border: 1px solid var(--border);
    color: var(--text);
    font-size: 12px;
    cursor: pointer;
    text-align: left;
    transition: border-color 0.14s, background 0.14s;
  }
  .q-fix-item:hover {
    border-color: var(--primary);
    background: rgba(2, 132, 199, 0.06);
  }
  .q-fix-item:not([data-qgw]) { cursor: default; }
  .q-fix-item:not([data-qgw]):hover {
    border-color: var(--border);
    background: var(--card);
  }
  .q-fix-item.active-gw {
    border-color: var(--primary);
    background: rgba(2, 132, 199, 0.08);
  }
  .q-fix-l { display: inline-flex; align-items: center; gap: 6px; min-width: 0; }
  .q-fix-gw {
    font-size: 10.5px;
    font-weight: 800;
    color: var(--muted);
    background: var(--card-2);
    border: 1px solid var(--border);
    padding: 1.5px 6px;
    border-radius: 5px;
    flex-shrink: 0;
  }
  .q-fix-dt {
    font-size: 11px;
    font-weight: 600;
    color: var(--muted);
    white-space: nowrap;
    flex-shrink: 0;
  }
  .q-fix-opp { font-weight: 800; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .q-fix-ha {
    font-size: 10px;
    font-weight: 800;
    padding: 1.5px 5px;
    border-radius: 4px;
    flex-shrink: 0;
  }
  .q-fix-ha.h { color: var(--green); background: rgba(16, 185, 129, 0.14); }
  .q-fix-ha.a { color: var(--amber); background: rgba(217, 119, 6, 0.14); }
  .q-fix-dgw {
    font-size: 9px;
    font-weight: 800;
    padding: 1px 4px;
    border-radius: 4px;
    color: var(--primary);
    background: rgba(2, 132, 199, 0.14);
    flex-shrink: 0;
  }
  .q-fix-bgw {
    width: 100%;
    flex-shrink: 0;
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 5px 9px;
    border-radius: 8px;
    border: 1px dashed var(--border);
    background: var(--card);
    color: var(--muted);
    font-size: 11.5px;
    font-weight: 700;
    opacity: 0.85;
  }
  .q-sec-title {
    font-size: 12px;
    font-weight: 800;
    line-height: 1.25;
    margin-top: 2px;
    color: var(--text);
  }
  .q-fix-list .q-sec-title {
    flex-shrink: 0;
    margin-top: 0;
    padding: 3px 2px 1px;
  }
  .q-res-pill {
    display: inline-block;
    min-width: 34px;
    text-align: center;
    padding: 2px 6px;
    border-radius: 6px;
    font-size: 11px;
    font-weight: 800;
    font-variant-numeric: tabular-nums;
  }
  .q-res-pill.w { color: var(--green); background: rgba(16, 185, 129, 0.14); }
  .q-res-pill.d { color: var(--amber); background: rgba(217, 119, 6, 0.14); }
  .q-res-pill.l { color: var(--red); background: rgba(225, 29, 72, 0.13); }
  .q-xg-mini {
    font-size: 10.5px;
    font-weight: 700;
    color: var(--muted);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .q-fix-r { display: inline-flex; align-items: center; gap: 5px; flex-shrink: 0; font-size: 11px; }
  .q-fix-r .hm-pill { min-width: 44px; padding: 2px 6px; font-size: 11px; text-align: center; }

  .desk-inline { display: inline; }
  .mob-inline { display: none; }

  .overview-grid > *, .quad-layout > * { min-width: 0; }
  .hist-svg, .quad-svg, #hist-svg, #quad-svg { touch-action: pan-y; }
  @media (max-width: 980px) {
    .overview-grid { grid-template-columns: 1fr; }
    .quad-layout { grid-template-columns: 1fr; }
  }

  @media (max-width: 640px) {
    .desk-inline { display: none !important; }
    .mob-inline { display: inline !important; }
    .r-team-full { display: none !important; }
    .r-team-abbr { display: inline !important; }
    .pill { white-space: normal; }
    .shell { gap: 8px; padding: 2px 0 10px 0; }
    .nav-bar { padding: 5px 8px; gap: 6px; }
    .tabs-wrap { width: 100%; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 3px; padding: 3px; }
    .tab-btn { height: 26px; padding: 0 6px; font-size: 11px; text-align: center; }
    .nav-right { width: 100%; justify-content: space-between; flex-wrap: nowrap; gap: 4px; }
    .season-pill-grp, .gw-pill-grp { height: 24px; box-sizing: border-box; padding: 1px 2px; gap: 0; flex-shrink: 0; }
    select.sel-season-inline, select.sel-gw-inline { font-size: 10.5px; padding: 1px 0; }
    .gw-step { padding: 2px 4px; font-size: 9.5px; }
    .upd-meta { font-size: 9.6px; letter-spacing: -0.01em; min-width: 0; overflow: hidden; text-overflow: ellipsis; text-align: right; }
    .panel { padding: 9px 8px; }
    .panel-title { font-size: 14px; }
    .ratings-panel { padding: 8px 8px; }
    .ratings-panel .panel-head { margin-bottom: 6px; }
    .ratings-tbl { font-size: 12px !important; }
    .ratings-tbl th { padding: 5px 3px !important; font-size: 11px !important; }
    .ratings-tbl td { padding: 4.8px 3px !important; line-height: 1.15; }
    .ratings-tbl .crest-ico { width: 16px !important; height: 16px !important; margin-right: 5px !important; }
    .r-val-wrap { flex-direction: row; align-items: baseline; justify-content: center; gap: 4px; line-height: 1.1; }
    .r-delta { font-size: 9.8px; padding: 0.5px 3.5px; }
    table.data-tbl { font-size: 11px; }
    table.data-tbl th, table.data-tbl td { padding: 5px 3px; }
    .desk-matches-tbl { display: none; }
    .mob-matches { display: flex; }

    .cal-panel { padding: 6px 5px; }
    .cal-panel .ctrl-row { gap: 5px; margin-bottom: 5px; }
    .cal-head-row { margin-bottom: 4px !important; }
    .cal-head-row b { font-size: 12.5px !important; }
    .cal-rel-hint { font-size: 9.5px; opacity: 0.9; }
    .seg-sm button { padding: 2px 6px; font-size: 9.8px; }
    table.cal-tbl th, table.cal-tbl td { min-width: 42px; padding: 2px 1px; font-size: 9.8px; }
    table.cal-tbl th { padding: 3.5px 1px; font-size: 9.8px; }
    table.cal-tbl th.sticky-col, table.cal-tbl td.sticky-col {
      width: 34px;
      min-width: 34px;
      max-width: 36px;
      padding: 2px 2px;
      text-align: center;
      font-size: 9.8px;
    }
    table.cal-tbl th.sticky-right, table.cal-tbl td.avg-cell { min-width: 38px; font-size: 9.8px; }
    .cal-val { font-size: 9.8px; line-height: 1.05; }
    .cal-opp { font-size: 9px; line-height: 1.04; }
    .cal-dgw .cal-opp { font-size: 8.2px; line-height: 1.02; white-space: normal; }
    .cal-bgw { font-size: 9px; }
    table.cal-tbl td.cal-has-odds::after { top: 1.5px; right: 1.5px; width: 2.5px; height: 2.5px; }
    .cal-gw-top { gap: 2px; }
    .cal-gw-hide { display: none; }
    .cal-restore-bar { gap: 4px; margin-bottom: 4px; }
    .cal-restore-lbl { font-size: 10px; }
    .cal-restore-chip, .cal-restore-all { font-size: 10px; padding: 1.5px 6px; }
    .cal-seg-row { width: 100%; flex-wrap: nowrap; justify-content: space-between; gap: 6px; }
    .cal-range-wrap { width: 100%; padding: 3px 8px; gap: 5px; border-radius: 7px; }
    .cal-step { padding: 2px 5px; font-size: 10px; }
    .cal-range-box { flex: 1; width: auto; min-width: 85px; height: 22px; }
    .cal-range-input::-webkit-slider-thumb { width: 16px; height: 16px; }
    .cal-range-input::-moz-range-thumb { width: 16px; height: 16px; }
    .cal-range-lbl { font-size: 10.5px; }
    .cal-range-val { font-size: 10.8px; min-width: 70px; }
    .seg button, select.sel { font-size: 11px; padding: 4px 7px; }
    .hist-seg-row { width: 100%; flex-wrap: nowrap; justify-content: space-between; gap: 4px; }
    .hist-seg-row .seg { padding: 1.5px; gap: 1px; border-radius: 7px; min-width: 0; }
    .hist-seg-row .seg button { font-size: 9.8px; padding: 3.5px 5px; white-space: nowrap; border-radius: 5px; }
    .chip { font-size: 10.5px; padding: 3px 6px; }
    .quad-panel { padding: 6px 3px; }
    .quad-panel .panel-head { margin-bottom: 4px; padding: 0 5px; }
    .quad-panel .quad-stage { padding: 0; border-radius: 8px; }
    .team-detail-card { padding: 9px 10px; gap: 6px; }
    .q-fix-list { gap: 2.5px; justify-content: flex-start; }
    .q-fix-item { padding: 3px 6px; font-size: 10.8px; border-radius: 7px; gap: 5px; }
    .q-fix-l { gap: 4px; }
    .q-fix-gw, .q-fix-dt { font-size: 9.8px; }
    .q-fix-gw { padding: 1px 4.5px; }
    .q-fix-ha { font-size: 9.2px; padding: 1px 4px; }
    .q-fix-bgw { padding: 3px 6px; font-size: 10.5px; border-radius: 7px; }
    .q-sec-title { font-size: 11px; margin-top: 0; }
    .q-fix-list .q-sec-title { padding: 2px 2px 0; }
    .q-res-pill { min-width: 28px; padding: 1px 4px; font-size: 10px; }
    .q-xg-mini { font-size: 9.5px; }
    .q-fix-r .hm-pill { min-width: 38px; padding: 1.5px 5px; font-size: 10.5px; }
    .svg-stage.hist-stage { padding: 3px 2px; }
    .season-chips-bar { padding: 5px 6px; gap: 4px; }
    .hist-zoom-hint { font-size: 10px; }
    .hist-z-btn { padding: 2px 7px; font-size: 11px; }
  }
  @media (max-width: 375px) {
    .ratings-tbl { font-size: 11.2px !important; }
    .r-delta { font-size: 9px; padding: 0 2.5px; }
    .mob-mc-mid { font-size: 11.8px; }
    .mob-mc-bot { font-size: 10px; }
  }
</style>
</head>
<body>
  <div id="app" class="shell"></div>

  <script>
    const BUNDLE = __BUNDLE_JSON__;
    const TEAMS = BUNDLE.teams || [];
    const CURRENT_SEASON = String(BUNDLE.current_season || "");
    const GW_LIST = BUNDLE.gw_list || [1];
    const GW_LIST_STR = GW_LIST.map(String);
    const DEFAULT_GW = BUNDLE.default_gw || GW_LIST[GW_LIST.length - 1] || 1;
    const DEFAULT_GW_STR = String(DEFAULT_GW);
    const GW_MATCHES = BUNDLE.gw_matches || {};
    const GW_RATINGS = BUNDLE.gw_ratings || {};
    const CALENDAR = BUNDLE.calendar || { active_gw: 1, max_gw: 38, fixtures: {} };
    const FORECAST = BUNDLE.forecast || null;
    const _HIST_SEASONS = BUNDLE.history_seasons || BUNDLE.seasons || [];
    const _RAW_HISTORY = BUNDLE.history || {};
    const HISTORY = BUNDLE.history_fmt === "compact_v1"
      ? Object.fromEntries(Object.entries(_RAW_HISTORY).map(([c, pts]) => [
          c,
          pts.map(p => p.length > 5
            ? { d: p[0], s: _HIST_SEASONS[p[1]] || CURRENT_SEASON, att: p[2], def: p[3], ovr: p[4], live: true }
            : { d: p[0], s: _HIST_SEASONS[p[1]] || CURRENT_SEASON, att: p[2], def: p[3], ovr: p[4] }
          )
        ]))
      : _RAW_HISTORY;
    const _RAW_LIVE = BUNDLE.live_history || {};
    const LIVE_HISTORY = BUNDLE.history_fmt === "compact_v1"
      ? Object.fromEntries(Object.entries(_RAW_LIVE).map(([c, pts]) => [
          c,
          pts.map(p => ({ d: p[0], s: CURRENT_SEASON, att: p[1], def: p[2], ovr: p[3], live: true }))
        ]))
      : _RAW_LIVE;
    const HIST_ONLY_TEAMS = BUNDLE.history_teams || [];
    const ALL_HIST_TEAMS = [...TEAMS, ...HIST_ONLY_TEAMS];
    const HIST_SEASONS = BUNDLE.seasons || (CURRENT_SEASON ? [CURRENT_SEASON] : []);
    const SEASON_ARCHIVE = BUNDLE.season_archive || {};
    const AVAILABLE_SEASONS = (BUNDLE.available_seasons && BUNDLE.available_seasons.length)
      ? BUNDLE.available_seasons.map(String)
      : (CURRENT_SEASON ? [CURRENT_SEASON] : []);
    const TEAM_MAP = Object.fromEntries(TEAMS.map(t => [t.code, t]));
    const ALL_TEAM_MAP = {
      ...(BUNDLE.ext_teams || {}),
      ...Object.fromEntries(ALL_HIST_TEAMS.map(t => [t.code, t])),
    };

    function esc(s) {
      return String(s == null ? "" : s)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
    }
    function gwLabel(g) {
      return String(g) === "PO" ? "Play-offs" : ("GW " + g);
    }
    function gwShortLabel(g) {
      return String(g) === "PO" ? "PO" : ("GW" + g);
    }
    function _r2(v) { return Math.round(v * 100) / 100; }
    function _r3(v) { return Math.round(v * 1000) / 1000; }
    function _shiftIsoDate(isoStr, days) {
      const p = String(isoStr || "").split("-").map(Number);
      if (p.length !== 3 || !p[0]) return "";
      const dt = new Date(Date.UTC(p[0], p[1] - 1, p[2] - days));
      return dt.toISOString().slice(0, 10);
    }
    function _isoToDmy(isoStr) {
      const p = String(isoStr || "").split("-");
      return p.length === 3 ? `${p[2]}/${p[1]}/${p[0]}` : String(isoStr || "");
    }
    const _MONTH_SHORT = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
    const _WD_SHORT = ["Sun","Mon","Tue","Wed","Thu","Fri","Sat"];
    function _fmtIsoMin(isoMin) {
      const sp = String(isoMin || "").split(" ");
      const dp = (sp[0] || "").split("-").map(Number);
      const hm = sp[1] || "00:00";
      if (dp.length !== 3 || !dp[0] || !dp[1] || !dp[2]) return ["", "", sp[0] || ""];
      const wd = _WD_SHORT[new Date(Date.UTC(dp[0], dp[1] - 1, dp[2])).getUTCDay()] || "";
      const mon = _MONTH_SHORT[dp[1] - 1] || "";
      const shortStr = `${dp[2]} ${mon} · ${hm}`;
      return [`${wd}, ${shortStr}`, shortStr, sp[0]];
    }
    function _isoToDayMon(isoStr) {
      const p = String(isoStr || "").split("-").map(Number);
      if (p.length !== 3 || !p[1] || !p[2]) return "";
      return `${p[2]} ${_MONTH_SHORT[p[1] - 1] || ""}`;
    }
    function _histDeltaAt(code, curAtt, curDef, curOvr, asOfIso, days, seasonKey, isPromoted) {
      const pts = HISTORY[code] || [];
      const cutoff = _shiftIsoDate(asOfIso, days);
      if (!cutoff) return null;
      let base = null;
      for (let i = pts.length - 1; i >= 0; i--) {
        const pt = pts[i];
        if (!pt || !pt.d) continue;
        if (isPromoted && pt.s !== seasonKey) continue;
        if (pt.d <= cutoff) { base = pt; break; }
      }
      if (!base) return null;
      return {
        att: _r2(curAtt - base.att),
        def: _r2(curDef - base.def),
        ovr: _r2(curOvr - base.ovr),
      };
    }

    const SEASON_CACHE = {};
    function getSeasonData(seasonKey) {
      const sKey = String(seasonKey || CURRENT_SEASON);
      if (!sKey || sKey === CURRENT_SEASON || !SEASON_ARCHIVE[sKey]) {
        if (!SEASON_CACHE.__cur) {
          SEASON_CACHE.__cur = {
            season: CURRENT_SEASON,
            isCurrent: true,
            teams: TEAMS,
            teamMap: TEAM_MAP,
            gwList: GW_LIST_STR,
            defaultGw: DEFAULT_GW_STR,
            gwMatches: GW_MATCHES,
            gwRatings: GW_RATINGS,
            calendar: CALENDAR,
            neutralSc: Number(BUNDLE.neutral_sc || 0.75),
            lastUpdated: BUNDLE.last_updated,
          };
        }
        return SEASON_CACHE.__cur;
      }
      if (SEASON_CACHE[sKey]) return SEASON_CACHE[sKey];

      const arch = SEASON_ARCHIVE[sKey];
      const teamCodes = arch.teams || [];
      const gws = (arch.gws || []).map(String);
      const startMap = arch.start || {};
      const promotedSet = new Set(arch.promoted || []);

      const gwMatches = {};
      gws.forEach(g => { gwMatches[g] = []; });

      const curR = {};
      teamCodes.forEach(c => {
        const st = startMap[c] || [1.3, 1.3, 0.0];
        curR[c] = { att: st[0], def: st[1], overall: st[2] };
      });

      const gwRaw = {};
      (arch.m || []).forEach(t => {
        const ev = String(t[0]);
        if (!gwRaw[ev]) gwRaw[ev] = [];
        gwRaw[ev].push(t);
      });

      const gwRatings = {};
      let lastIso = arch.start_date || "";

      const isCompactArch = BUNDLE.arch_fmt === "compact_v1";
      gws.forEach(g => {
        const rows = gwRaw[g] || [];
        let maxIso = lastIso;
        const mList = [];
        rows.forEach(t => {
          if (isCompactArch) {
            const [dStr, dShort, isoD] = _fmtIsoMin(t[1]);
            const hc = t[2];
            const ac = t[3];
            const hm = ALL_TEAM_MAP[hc];
            const am = ALL_TEAM_MAP[ac];
            if (isoD && (!maxIso || isoD > maxIso)) maxIso = isoD;
            mList.push({
              date_str: dStr,
              date_short: dShort,
              home: hm ? hm.name : hc,
              away: am ? am.name : ac,
              home_code: hc,
              away_code: ac,
              score: t[4],
              home_xg: t[5],
              away_xg: t[6],
              home_xg_odds: t[7],
              away_xg_odds: t[8],
              home_delta: t[9],
              away_delta: t[10],
              home_cs: t[11],
              away_cs: t[12],
              round_label: t[17] || "",
            });
            curR[hc] = { att: t[13], def: t[14], overall: _r3(t[13] - t[14]) };
            curR[ac] = { att: t[15], def: t[16], overall: _r3(t[15] - t[16]) };
          } else {
            const hc = t[4];
            const ac = t[5];
            const hm = ALL_TEAM_MAP[hc];
            const am = ALL_TEAM_MAP[ac];
            if (t[3] && (!maxIso || t[3] > maxIso)) maxIso = t[3];
            mList.push({
              date_str: t[1],
              date_short: t[2],
              home: hm ? hm.name : hc,
              away: am ? am.name : ac,
              home_code: hc,
              away_code: ac,
              score: t[6],
              home_xg: t[7],
              away_xg: t[8],
              home_xg_odds: t[9],
              away_xg_odds: t[10],
              home_delta: t[11],
              away_delta: t[12],
              home_cs: t[13],
              away_cs: t[14],
              round_label: t[19] || "",
            });
            curR[hc] = { att: t[15], def: t[16], overall: _r3(t[15] - t[16]) };
            curR[ac] = { att: t[17], def: t[18], overall: _r3(t[17] - t[18]) };
          }
        });
        if (maxIso) lastIso = maxIso;
        gwMatches[g] = mList;

        const snapTeams = teamCodes.map(c => {
          const meta = ALL_TEAM_MAP[c] || {};
          const r = curR[c] || { att: 1.3, def: 1.3, overall: 0.0 };
          const isProm = promotedSet.has(c);
          return {
            code: c,
            name: meta.name || c,
            att: r.att,
            def: r.def,
            overall: r.overall,
            color_light: meta.color_light || "#2563EB",
            color_dark: meta.color_dark || "#60A5FA",
            logo: meta.logo || "",
            d7: _histDeltaAt(c, r.att, r.def, r.overall, maxIso, 7, sKey, isProm),
            d14: _histDeltaAt(c, r.att, r.def, r.overall, maxIso, 14, sKey, isProm),
            d30: _histDeltaAt(c, r.att, r.def, r.overall, maxIso, 30, sKey, isProm),
          };
        });

        const byOvr = [...snapTeams].sort((a, b) => b.overall - a.overall);
        byOvr.forEach((t, idx) => { t.ovr_rank = idx + 1; });
        const byAtt = [...snapTeams].sort((a, b) => b.att - a.att);
        byAtt.forEach((t, idx) => { t.att_rank = idx + 1; });
        const byDef = [...snapTeams].sort((a, b) => a.def - b.def);
        byDef.forEach((t, idx) => { t.def_rank = idx + 1; });
        snapTeams.sort((a, b) => a.ovr_rank - b.ovr_rank);

        gwRatings[g] = {
          as_of: _isoToDmy(maxIso),
          played: mList.length,
          total: mList.length,
          teams: snapTeams,
        };
      });

      const defaultGw = gws[gws.length - 1] || "1";
      const seasonTeams = (gwRatings[defaultGw] && gwRatings[defaultGw].teams) ? gwRatings[defaultGw].teams : [];
      const seasonTeamMap = Object.fromEntries(seasonTeams.map(t => [t.code, t]));

      // Build historical Calendar data from SEASON_ARCHIVE matches for numeric GWs
      const numGws = gws.filter(g => /^\d+$/.test(g)).map(Number).sort((a, b) => a - b);
      const calActiveGw = numGws.length ? numGws[0] : 1;
      const calMaxGw = numGws.length ? numGws[numGws.length - 1] : 38;
      const histFix = {};
      const sumXg = {};
      const sumCs = {};
      const cnt = {};
      teamCodes.forEach(c => {
        histFix[c] = {};
        sumXg[c] = 0;
        sumCs[c] = 0;
        cnt[c] = 0;
      });
      const histGwDates = {};
      numGws.forEach(gNum => {
        const gKey = String(gNum);
        const rowsG = gwRaw[gKey] || [];
        let minIsoG = "";
        let maxIsoG = "";
        rowsG.forEach(t => {
          const iso = isCompactArch ? String(t[1] || "").slice(0, 10) : String(t[3] || "");
          if (iso) {
            if (!minIsoG || iso < minIsoG) minIsoG = iso;
            if (!maxIsoG || iso > maxIsoG) maxIsoG = iso;
          }
          const hc = isCompactArch ? t[2] : t[4];
          const ac = isCompactArch ? t[3] : t[5];
          const scoreStr = isCompactArch ? String(t[4] || "") : String(t[6] || "");
          const mHxg = Number(isCompactArch ? t[5] : t[7]) || 0;
          const mAxg = Number(isCompactArch ? t[6] : t[8]) || 0;
          const oHxg = isCompactArch ? t[7] : t[9];
          const oAxg = isCompactArch ? t[8] : t[10];
          const mHcs = Number(isCompactArch ? t[11] : t[13]) || 0;
          const mAcs = Number(isCompactArch ? t[12] : t[14]) || 0;
          const hasOdds = (oHxg != null && oAxg != null && Number(oHxg) > 0 && Number(oAxg) > 0);
          const hXg = hasOdds ? _r2(Number(oHxg)) : _r2(mHxg);
          const aXg = hasOdds ? _r2(Number(oAxg)) : _r2(mAxg);
          const hCs = hasOdds ? Math.round(Math.exp(-aXg) * 1000) / 10 : Math.round(mHcs * 10) / 10;
          const aCs = hasOdds ? Math.round(Math.exp(-hXg) * 1000) / 10 : Math.round(mAcs * 10) / 10;
          const dtMon = _isoToDayMon(iso);
          if (histFix[hc]) {
            if (!histFix[hc][gKey]) histFix[hc][gKey] = [];
            histFix[hc][gKey].push({
              opp: ac,
              home: true,
              dt: dtMon,
              xg: hXg,
              cs: hCs,
              has_odds: hasOdds,
              model_xg: _r2(mHxg),
              model_cs: Math.round(mHcs * 10) / 10,
              score: scoreStr,
            });
            sumXg[hc] += hXg;
            sumCs[hc] += hCs;
            cnt[hc] += 1;
          }
          if (histFix[ac]) {
            if (!histFix[ac][gKey]) histFix[ac][gKey] = [];
            histFix[ac][gKey].push({
              opp: hc,
              home: false,
              dt: dtMon,
              xg: aXg,
              cs: aCs,
              has_odds: hasOdds,
              model_xg: _r2(mAxg),
              model_cs: Math.round(mAcs * 10) / 10,
              score: scoreStr,
            });
            sumXg[ac] += aXg;
            sumCs[ac] += aCs;
            cnt[ac] += 1;
          }
        });
        if (minIsoG) {
          const d0 = _isoToDayMon(minIsoG);
          const d1 = _isoToDayMon(maxIsoG || minIsoG);
          histGwDates[gKey] = minIsoG === maxIsoG ? d0 : `${d0} - ${d1}`;
        }
      });
      teamCodes.forEach(c => {
        const avgXg = cnt[c] ? sumXg[c] / cnt[c] : 1.4;
        const avgCs = cnt[c] ? sumCs[c] / cnt[c] : 25.0;
        Object.values(histFix[c] || {}).forEach(arr => {
          arr.forEach(e => {
            e.xg_rel = _r2(e.xg - avgXg);
            e.cs_rel = Math.round((e.cs - avgCs) * 10) / 10;
            e.xg_fdr = avgXg > 0 ? _r2(e.xg / avgXg) : 1.0;
            e.cs_fdr = avgCs > 0 ? _r2(e.cs / avgCs) : 1.0;
          });
        });
      });
      const histCalendar = {
        active_gw: calActiveGw,
        max_gw: calMaxGw,
        fixtures: histFix,
        gw_dates: histGwDates,
      };

      const built = {
        season: sKey,
        isCurrent: false,
        teams: seasonTeams,
        teamMap: seasonTeamMap,
        gwList: gws,
        defaultGw,
        gwMatches,
        gwRatings,
        calendar: histCalendar,
        neutralSc: Number(arch.neutral_sc || 0.75),
        lastUpdated: (gwRatings[defaultGw] && gwRatings[defaultGw].as_of) || sKey,
      };
      SEASON_CACHE[sKey] = built;
      return built;
    }

    const state = {
      isLight: true,
      activeTab: "overview", // overview | calendar | history | quadrant | forecast
      selectedSeason: CURRENT_SEASON,
      selectedGw: DEFAULT_GW_STR,
      deltaWindow: "14d", // 7d | 14d | 30d
      ratingMode: "raw", // raw | xg
      sortRatingCol: "overall",
      sortRatingAsc: false,
      sortForecastCol: "xpts",
      sortForecastAsc: false,
      hlTeam: null,
      calMetric: "xg", // xg | cs
      calMode: "abs",  // abs | rel
      calRelMethod: "delta", // delta | fdr
      calStartGw: CALENDAR.active_gw || 1,
      calEndGw: Math.min(
        CALENDAR.max_gw || 38,
        (CALENDAR.active_gw || 1) + ((typeof window !== "undefined" && window.innerWidth <= 640) ? 5 : 11)
      ),
      calExcludedGws: [],
      calSortKey: "avg", // avg | gw:<n> | team
      calSortAsc: false,
      histMetric: "ovr", // ovr | att | def
      histRange: "season", // season | 6m | 12m | seasons
      histTeams: TEAMS.slice(0, 8).map(t => t.code),
      histSeasons: BUNDLE.current_season ? [BUNDLE.current_season] : HIST_SEASONS.slice(0, 1),
      histShowHistorical: false,
      histSeasonsCollapsed: false,
      histTopPreset: 8,
      histHoverIdx: null,
      histZoomMinTs: null,
      histZoomMaxTs: null,
      quadSelected: TEAMS[0]?.code || null,
      themeSig: "",
    };

    const STORE_KEY = BUNDLE.store_key || "league_strength_ui_state_v1";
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
          activeTab: state.activeTab,
          selectedSeason: state.selectedSeason,
          selectedGw: state.selectedGw,
          deltaWindow: state.deltaWindow,
          ratingMode: state.ratingMode,
          sortRatingCol: state.sortRatingCol,
          sortRatingAsc: state.sortRatingAsc,
          hlTeam: state.hlTeam,
          calMetric: state.calMetric,
          calMode: state.calMode,
          calRelMethod: state.calRelMethod,
          calStartGw: state.calStartGw,
          calEndGw: state.calEndGw,
          calExcludedGws: state.calExcludedGws,
          calSortKey: state.calSortKey,
          calSortAsc: state.calSortAsc,
          histMetric: state.histMetric,
          histRange: state.histRange,
          histTeams: state.histTeams,
          histSeasons: state.histSeasons,
          histShowHistorical: state.histShowHistorical,
          histSeasonsCollapsed: state.histSeasonsCollapsed,
          histTopPreset: state.histTopPreset,
          histZoomMinTs: state.histZoomMinTs,
          histZoomMaxTs: state.histZoomMaxTs,
          quadSelected: state.quadSelected,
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
        if (["overview", "calendar", "history", "quadrant", "forecast"].includes(s.activeTab)) state.activeTab = s.activeTab;
        if (typeof s.selectedSeason === "string" && AVAILABLE_SEASONS.includes(s.selectedSeason)) {
          state.selectedSeason = s.selectedSeason;
        }
        const sdRestore = getSeasonData(state.selectedSeason);
        if (s.selectedGw !== undefined && sdRestore.gwList.includes(String(s.selectedGw))) {
          state.selectedGw = String(s.selectedGw);
        } else {
          state.selectedGw = sdRestore.defaultGw;
        }
        if (["7d", "14d", "30d"].includes(s.deltaWindow)) state.deltaWindow = s.deltaWindow;
        if (["raw", "xg"].includes(s.ratingMode)) state.ratingMode = s.ratingMode;
        if (typeof s.sortRatingCol === "string") state.sortRatingCol = s.sortRatingCol;
        if (typeof s.sortRatingAsc === "boolean") state.sortRatingAsc = s.sortRatingAsc;
        if (s.hlTeam === null || sdRestore.teamMap[s.hlTeam]) state.hlTeam = s.hlTeam;
        if (["xg", "cs"].includes(s.calMetric)) state.calMetric = s.calMetric;
        if (["abs", "rel"].includes(s.calMode)) state.calMode = s.calMode;
        if (["delta", "fdr"].includes(s.calRelMethod)) state.calRelMethod = s.calRelMethod;
        const restoreCal = sdRestore.calendar || CALENDAR;
        const minCalGw = restoreCal.active_gw || 1;
        const maxCalGw = restoreCal.max_gw || 38;
        if (Number.isFinite(Number(s.calStartGw))) {
          state.calStartGw = Math.max(minCalGw, Math.min(maxCalGw, Number(s.calStartGw)));
        }
        if (Number.isFinite(Number(s.calEndGw))) {
          state.calEndGw = Math.max(state.calStartGw, Math.min(maxCalGw, Number(s.calEndGw)));
        }
        if (Array.isArray(s.calExcludedGws)) {
          state.calExcludedGws = s.calExcludedGws.map(Number).filter(g => Number.isInteger(g) && g >= minCalGw && g <= maxCalGw);
        }
        if (typeof s.calSortKey === "string") state.calSortKey = s.calSortKey;
        if (typeof s.calSortAsc === "boolean") state.calSortAsc = s.calSortAsc;
        if (["ovr", "att", "def"].includes(s.histMetric)) state.histMetric = s.histMetric;
        if (["season", "6m", "12m", "seasons", "live"].includes(s.histRange)) state.histRange = s.histRange;
        if (Array.isArray(s.histTeams)) {
          state.histTeams = s.histTeams.filter(c => ALL_TEAM_MAP[c]);
        }
        if (Array.isArray(s.histSeasons)) {
          const validS = s.histSeasons.filter(x => HIST_SEASONS.includes(x));
          if (validS.length) state.histSeasons = validS;
        }
        if (typeof s.histShowHistorical === "boolean") state.histShowHistorical = s.histShowHistorical;
        if (typeof s.histSeasonsCollapsed === "boolean") state.histSeasonsCollapsed = s.histSeasonsCollapsed;
        if (s.histTopPreset === null || [4, 8, 12, 16].includes(Number(s.histTopPreset))) {
          state.histTopPreset = s.histTopPreset === null ? null : Number(s.histTopPreset);
        }
        if (
          s.histZoomMinTs != null && s.histZoomMaxTs != null &&
          Number.isFinite(Number(s.histZoomMinTs)) && Number.isFinite(Number(s.histZoomMaxTs)) &&
          Number(s.histZoomMinTs) < Number(s.histZoomMaxTs)
        ) {
          state.histZoomMinTs = Number(s.histZoomMinTs);
          state.histZoomMaxTs = Number(s.histZoomMaxTs);
        }
        if (typeof s.quadSelected === "string" && sdRestore.teamMap[s.quadSelected]) state.quadSelected = s.quadSelected;
        else state.quadSelected = sdRestore.teams[0]?.code || null;
      } catch (_) {}
    }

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
        if (window.parent && window.parent !== window) {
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
      const textStr = textRgb ? `rgb(${textRgb[0]}, ${textRgb[1]}, ${textRgb[2]})` : (isLight ? "#1e293b" : "#fafafa");
      const secStr = secRgb ? `rgb(${secRgb[0]}, ${secRgb[1]}, ${secRgb[2]})` : (isLight ? "#f0f2f6" : "#262730");
      return { isLight, bgStr, textStr, secStr, sig: `${isLight}|${bgStr}|${secStr}` };
    }

    function applyTheme(shouldRerender = true) {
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
        r.setProperty("--green", "#047857");
        r.setProperty("--amber", "#b45309");
        r.setProperty("--red", "#be123c");
      } else {
        r.setProperty("--card", "#161b26");
        r.setProperty("--border", "rgba(250, 250, 250, 0.16)");
        r.setProperty("--muted", "#94a3b8");
        r.setProperty("--primary", "#38bdf8");
        r.setProperty("--primary-fg", "#082f49");
        r.setProperty("--green", "#10b981");
        r.setProperty("--amber", "#fbbf24");
        r.setProperty("--red", "#fb7185");
      }
      if (shouldRerender && changed) render();
    }

    function updateFrameHeight() {
      const app = document.getElementById("app");
      if (!app) return;
      const h = Math.ceil(app.scrollHeight) + 14;
      try {
        if (window.frameElement) window.frameElement.style.height = h + "px";
      } catch (_) {}
      try {
        window.parent.postMessage({ isStreamlitMessage: true, type: "streamlit:setFrameHeight", height: h }, "*");
      } catch (_) {}
    }

    function teamColor(code) {
      const t = ALL_TEAM_MAP[code] || TEAM_MAP[code];
      if (!t) return state.isLight ? "#2563eb" : "#38bdf8";
      return state.isLight ? t.color_light : t.color_dark;
    }

    function crestHTML(code, size = 18, marginRight = 6, marginLeft = 0) {
      const t = ALL_TEAM_MAP[code] || TEAM_MAP[code];
      const dot = `<span class="team-dot" style="background:${teamColor(code)};margin-right:${marginRight}px;margin-left:${marginLeft}px;"></span>`;
      if (!t || !t.logo) return dot;
      return `<span class="crest-ico" style="width:${size}px;height:${size}px;margin-right:${marginRight}px;margin-left:${marginLeft}px;"><img class="crest-img" src="${t.logo}" alt="${code}" onerror="this.style.display='none';this.nextElementSibling.style.display='inline-block';" /><span class="team-dot" style="display:none;background:${teamColor(code)};margin-right:0;margin-left:0;"></span></span>`;
    }

    const MOB_NAME_MAP = {
      "Manchester City": "Man City",
      "Manchester United": "Man Utd",
      "Nottingham Forest": "Nott'm Forest",
    };
    function mobTeamName(name) {
      return MOB_NAME_MAP[name] || name;
    }

    function quantile(sortedArr, q) {
      if (!sortedArr.length) return 0;
      if (sortedArr.length === 1) return sortedArr[0];
      const pos = (sortedArr.length - 1) * q;
      const base = Math.floor(pos);
      const rest = pos - base;
      const next = Math.min(sortedArr.length - 1, base + 1);
      return sortedArr[base] + rest * (sortedArr[next] - sortedArr[base]);
    }

    function buildHeatScale(values, { reverse = false, center = null, loQ = 0.10, hiQ = 0.88 } = {}) {
      const sorted = (values || []).filter(v => v != null && Number.isFinite(Number(v))).map(Number).sort((a, b) => a - b);
      if (!sorted.length) return { mid: 0, lo: -1, hi: 1, reverse };
      const mid = center !== null ? Number(center) : quantile(sorted, 0.50);
      const span = Math.max(sorted[sorted.length - 1] - sorted[0], 0.05);
      const lo = Math.min(quantile(sorted, loQ), mid - Math.max(span * 0.02, 1e-4));
      const hi = Math.max(quantile(sorted, hiQ), mid + Math.max(span * 0.02, 1e-4));
      return { mid, lo, hi, reverse };
    }

    function heatBgScaled(val, scale) {
      if (!scale || val == null || isNaN(val)) return "transparent";
      const { mid, lo, hi, reverse } = scale;
      let s = 0;
      if (val >= mid) {
        const half = Math.max(hi - mid, 1e-4);
        if (val <= hi) {
          s = 0.78 * ((val - mid) / half);
        } else {
          s = 0.78 + 0.22 * (1 - Math.exp(-(val - hi) / Math.max(half, 0.15)));
        }
      } else {
        const half = Math.max(mid - lo, 1e-4);
        if (val >= lo) {
          s = -0.78 * ((mid - val) / half);
        } else {
          s = -(0.78 + 0.22 * (1 - Math.exp(-(lo - val) / Math.max(half, 0.15))));
        }
      }
      if (reverse) s = -s;
      s = Math.max(-1, Math.min(1, s));
      if (s >= 0) {
        const a = (0.02 + Math.pow(s, 0.90) * (state.isLight ? 0.36 : 0.40)).toFixed(3);
        return `rgba(2, 132, 199, ${a})`;
      } else {
        const a = (0.02 + Math.pow(-s, 0.90) * (state.isLight ? 0.28 : 0.32)).toFixed(3);
        return `rgba(217, 119, 6, ${a})`;
      }
    }

    // Smooth blue-amber diverging / intensity backgrounds
    function heatBg(val, minV, maxV, reverse = false) {
      if (maxV === minV || val == null || isNaN(val)) return "transparent";
      let t = (val - minV) / (maxV - minV);
      t = Math.max(0, Math.min(1, t));
      if (reverse) t = 1 - t;
      // 0 -> soft warm coral/amber, 0.5 -> subtle neutral, 1 -> rich sky/emerald
      if (t >= 0.5) {
        const k = (t - 0.5) * 2;
        const a = (0.04 + k * (state.isLight ? 0.34 : 0.38)).toFixed(3);
        return `rgba(2, 132, 199, ${a})`;
      } else {
        const k = (0.5 - t) * 2;
        const a = (0.04 + k * (state.isLight ? 0.26 : 0.30)).toFixed(3);
        return `rgba(217, 119, 6, ${a})`;
      }
    }

    function deltaBg(val) {
      const clamped = Math.max(-0.45, Math.min(0.45, val));
      const k = Math.abs(clamped) / 0.45;
      const a = (k * (state.isLight ? 0.30 : 0.34)).toFixed(3);
      return clamped >= 0 ? `rgba(16, 185, 129, ${a})` : `rgba(225, 29, 72, ${a})`;
    }

    function calDeltaBg(val, maxAbs) {
      if (val == null || isNaN(val) || !maxAbs) return "transparent";
      if (Math.abs(val) < 0.005) return "transparent";
      const k = Math.min(1, Math.abs(val) / maxAbs);
      if (val > 0) {
        const a = (0.06 + k * (state.isLight ? 0.32 : 0.36)).toFixed(3);
        return `rgba(16, 185, 129, ${a})`;
      } else {
        const a = (0.06 + k * (state.isLight ? 0.26 : 0.30)).toFixed(3);
        return `rgba(225, 29, 72, ${a})`;
      }
    }

    function fmtCalDelta(val, isCs) {
      if (val == null || isNaN(val)) return "—";
      const eps = isCs ? 0.05 : 0.005;
      if (Math.abs(val) < eps) return isCs ? "0.0%" : "0.00";
      const sign = val > 0 ? "+" : "-";
      const absStr = isCs ? `${Math.abs(val).toFixed(1)}%` : Math.abs(val).toFixed(2);
      return `${sign}${absStr}`;
    }

    function calFdrBg(val, maxLogAbs) {
      if (val == null || isNaN(val) || val <= 0 || !maxLogAbs) return "transparent";
      const lv = Math.log(val);
      if (Math.abs(lv) < 0.005) return "transparent";
      const k = Math.min(1, Math.abs(lv) / maxLogAbs);
      if (lv > 0) {
        const a = (0.06 + k * (state.isLight ? 0.32 : 0.36)).toFixed(3);
        return `rgba(16, 185, 129, ${a})`;
      } else {
        const a = (0.06 + k * (state.isLight ? 0.26 : 0.30)).toFixed(3);
        return `rgba(225, 29, 72, ${a})`;
      }
    }

    function formatRatingDelta(val, isDef = false) {
      if (val == null || isNaN(val)) return `<span class="r-delta flat">—</span>`;
      const absV = Math.abs(val);
      if (absV < 0.005) return `<span class="r-delta flat">0.00</span>`;
      const sign = val > 0 ? "+" : "";
      const good = isDef ? (val < 0) : (val > 0);
      return `<span class="r-delta ${good ? "pos" : "neg"}">${sign}${val.toFixed(2)}</span>`;
    }

    function renderOverviewTab() {
      const sd = getSeasonData(state.selectedSeason);
      const gwKey = String(state.selectedGw);
      const snap = sd.gwRatings[gwKey] || { as_of: sd.lastUpdated, played: 0, total: 0, teams: sd.teams };
      const activeTeams = snap.teams || sd.teams;
      const activeMatches = sd.gwMatches[gwKey] || [];
      const dwKey = state.deltaWindow === "14d" ? "d14" : (state.deltaWindow === "30d" ? "d30" : "d7");

      const isXgMode = state.ratingMode === "xg";
      const isUefaBundle = Boolean(BUNDLE.is_uefa);
      const sNeut = Number((snap && snap.neutral_sc) || sd.neutralSc || 0.75);
      const refAtt = activeTeams.length
        ? (isUefaBundle
            ? Math.exp(activeTeams.reduce((acc, t) => acc + Math.log(Math.max(1e-4, Number(t.att) || 1.0)), 0) / activeTeams.length)
            : activeTeams.reduce((acc, t) => acc + (Number(t.att) || 1.0), 0) / activeTeams.length)
        : 1.35;
      const refDef = activeTeams.length
        ? (isUefaBundle
            ? Math.exp(activeTeams.reduce((acc, t) => acc + Math.log(Math.max(1e-4, Number(t.def) || 1.0)), 0) / activeTeams.length)
            : activeTeams.reduce((acc, t) => acc + (Number(t.def) || 1.0), 0) / activeTeams.length)
        : 1.35;
      const kAtt = isXgMode ? (refDef * sNeut) : 1.0;
      const kDef = isXgMode ? (refAtt * sNeut) : 1.0;
      const leagueAvgXg = refAtt * refDef * sNeut;

      const displayTeams = isXgMode
        ? (() => {
            const mapped = activeTeams.map(t => {
              const att = t.att * kAtt;
              const def = t.def * kDef;
              const dwRaw = t[dwKey] || null;
              const dwScaled = dwRaw
                ? {
                    att: dwRaw.att != null ? dwRaw.att * kAtt : null,
                    def: dwRaw.def != null ? dwRaw.def * kDef : null,
                    ovr: (dwRaw.att != null && dwRaw.def != null)
                      ? (dwRaw.att * kAtt - dwRaw.def * kDef)
                      : (dwRaw.ovr != null ? dwRaw.ovr * (0.5 * (kAtt + kDef)) : null),
                  }
                : null;
              return { ...t, att, def, overall: att - def, [dwKey]: dwScaled };
            });
            const ovrOrder = [...mapped].sort((a, b) => b.overall - a.overall);
            const rankMap = new Map(ovrOrder.map((t, i) => [t.code, i + 1]));
            return mapped.map(t => ({ ...t, ovr_rank: rankMap.get(t.code) || t.ovr_rank }));
          })()
        : activeTeams;

      const attScale = buildHeatScale(displayTeams.map(t => t.att), { reverse: false });
      const defScale = buildHeatScale(displayTeams.map(t => t.def), { reverse: true });
      const ovrScale = buildHeatScale(displayTeams.map(t => t.overall), { reverse: false, center: 0 });

      const sortedTeams = [...displayTeams].sort((a, b) => {
        const col = state.sortRatingCol;
        let cmp = 0;
        if (col === "name") cmp = a.name.localeCompare(b.name);
        else cmp = (a[col] || 0) - (b[col] || 0);
        return state.sortRatingAsc ? cmp : -cmp;
      });

      const arrow = (c) => state.sortRatingCol === c ? (state.sortRatingAsc ? " ▲" : " ▼") : "";

      const allXgs = activeMatches.flatMap(m => [m.home_xg, m.away_xg, m.home_xg_odds, m.away_xg_odds]).filter(v => v != null && Number.isFinite(v));
      const xgScale = buildHeatScale(allXgs, { reverse: false });
      const allCs = activeMatches.flatMap(m => [m.home_cs, m.away_cs]).filter(v => v != null && Number.isFinite(v));
      const csScale = buildHeatScale(allCs, { reverse: false });

      return `
        <div class="overview-grid">
          <div class="card panel ratings-panel">
            <div class="panel-head">
              <div class="panel-title">Team Ratings${isXgMode ? `<span style="font-size:11.5px;font-weight:600;color:var(--muted);margin-left:6px;">(avg ${leagueAvgXg.toFixed(2)})</span>` : ""}</div>
              <div class="ctrl-group">
                <div class="seg" title="${isUefaBundle ? "Scale: Global (PL = 1.0) or Expected Goals vs average opponent in this tournament" : "Scale: Base model ratings or Expected Goals vs league-average opponent"}">
                  <button type="button" class="${state.ratingMode === "raw" ? "active" : ""}" data-rmode="raw">${isUefaBundle ? "Global" : "Base"}</button>
                  <button type="button" class="${state.ratingMode === "xg" ? "active" : ""}" data-rmode="xg">${isUefaBundle ? "Tourn. xG" : "xG Avg"}</button>
                </div>
                <div class="seg" title="Delta vs prior rating">
                  <button type="button" class="${state.deltaWindow === "7d" ? "active" : ""}" data-dw="7d">7d</button>
                  <button type="button" class="${state.deltaWindow === "14d" ? "active" : ""}" data-dw="14d">14d</button>
                  <button type="button" class="${state.deltaWindow === "30d" ? "active" : ""}" data-dw="30d">30d</button>
                </div>
                ${state.hlTeam
                  ? `<button type="button" class="pill pill-btn" id="btn-clear-hl" style="color:var(--primary);border-color:var(--primary);">${state.hlTeam} ✕</button>`
                  : ""}
              </div>
            </div>
            <div class="table-wrap">
              <table class="data-tbl ratings-tbl">
                <thead>
                  <tr>
                    <th data-rsort="overall" title="Overall strength rank">#</th>
                    <th class="td-left" data-rsort="name" title="Club name (click row to highlight across tabs)">Team${arrow("name")}</th>
                    <th data-rsort="att" title="Attacking rating (higher = stronger attack)">Attack${arrow("att")}</th>
                    <th data-rsort="def" title="Defensive rating (lower = stronger defence, fewer xG conceded)">Defence ↓${arrow("def")}</th>
                    <th data-rsort="overall" title="Net strength: Attack − Defence (higher = stronger)">Overall${arrow("overall")}</th>
                  </tr>
                </thead>
                <tbody>
                  ${sortedTeams.map(t => {
                    const isHl = state.hlTeam === t.code;
                    const dw = t[dwKey] || null;
                    return `
                      <tr class="${isHl ? "hl-row" : ""}" data-hl-team="${t.code}">
                        <td style="color:var(--muted);font-weight:700;">${t.ovr_rank}</td>
                        <td class="td-left" title="${esc(t.name)}">
                          ${crestHTML(t.code, 18, 6)}<span class="r-team-full"><b>${esc(t.name)}</b></span><span class="r-team-abbr"><b>${esc(t.code)}</b></span>
                        </td>
                        <td style="background:${heatBgScaled(t.att, attScale)};">
                          <span class="r-val-wrap"><b>${t.att.toFixed(2)}</b>${formatRatingDelta(dw ? dw.att : null, false)}</span>
                        </td>
                        <td style="background:${heatBgScaled(t.def, defScale)};">
                          <span class="r-val-wrap"><b>${t.def.toFixed(2)}</b>${formatRatingDelta(dw ? dw.def : null, true)}</span>
                        </td>
                        <td style="background:${heatBgScaled(t.overall, ovrScale)};font-weight:800;">
                          <span class="r-val-wrap"><b>${t.overall >= 0 ? "+" : ""}${t.overall.toFixed(2)}</b>${formatRatingDelta(dw ? dw.ovr : null, false)}</span>
                        </td>
                      </tr>
                    `;
                  }).join("")}
                </tbody>
              </table>
            </div>
          </div>

          <div class="card panel">
            <div class="panel-head">
              <div class="panel-title">${gwLabel(state.selectedGw)} Matches</div>
              <span class="panel-hint" style="font-size:11px;color:var(--muted);font-weight:600;">Delta = Odds − Model</span>
            </div>

            ${activeMatches.length ? `
              <div class="table-wrap desk-matches-tbl">
                <table class="data-tbl">
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th class="td-right">Home</th>
                      <th>Score</th>
                      <th class="td-left">Away</th>
                      <th title="Model expected goals (Home – Away)">Model xG</th>
                      <th title="Bookmaker market-implied expected goals (Home – Away)">Odds xG</th>
                      <th title="Odds xG − Model xG (+ bookmaker expects more goals than model)">Delta</th>
                      <th title="Clean sheet probability (%) for Home / Away">CS %</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${activeMatches.map(m => {
                      const isHl = state.hlTeam && (m.home_code === state.hlTeam || m.away_code === state.hlTeam);
                      return `
                        <tr class="${isHl ? "hl-row" : ""}">
                          <td style="color:var(--muted);font-size:11.5px;"><span class="m-date-full">${esc(m.date_str)}</span><span class="m-date-short">${esc(m.date_short)}</span>${m.round_label ? `<span class="po-round-badge">${esc(m.round_label)}</span>` : ""}</td>
                          <td class="td-right m-team-cell" title="${esc(m.home)}">${crestHTML(m.home_code, 18, 6)}<b class="m-team-full">${esc(m.home)}</b><b class="m-team-abbr">${esc(m.home_code)}</b></td>
                          <td class="m-score-cell"><b>${esc(m.score || "—")}</b></td>
                          <td class="td-left m-team-cell" title="${esc(m.away)}"><b class="m-team-full">${esc(m.away)}</b><b class="m-team-abbr">${esc(m.away_code)}</b>${crestHTML(m.away_code, 18, 0, 6)}</td>
                          <td>
                            <span class="match-pair">
                              <span class="hm-pill" style="background:${heatBgScaled(m.home_xg, xgScale)};">${m.home_xg.toFixed(2)}</span>
                              <span class="pair-sep">–</span>
                              <span class="hm-pill" style="background:${heatBgScaled(m.away_xg, xgScale)};">${m.away_xg.toFixed(2)}</span>
                            </span>
                          </td>
                          <td>
                            ${m.home_xg_odds != null && m.away_xg_odds != null ? `
                            <span class="match-pair">
                              <span class="hm-pill" style="background:${heatBgScaled(m.home_xg_odds, xgScale)};">${m.home_xg_odds.toFixed(2)}</span>
                              <span class="pair-sep">–</span>
                              <span class="hm-pill" style="background:${heatBgScaled(m.away_xg_odds, xgScale)};">${m.away_xg_odds.toFixed(2)}</span>
                            </span>` : `<span style="color:var(--muted);">—</span>`}
                          </td>
                          <td>
                            ${m.home_delta != null && m.away_delta != null ? `
                            <span class="match-pair">
                              <span class="hm-pill" style="background:${deltaBg(m.home_delta)};">${m.home_delta >= 0 ? "+" : ""}${m.home_delta.toFixed(2)}</span>
                              <span class="pair-sep">/</span>
                              <span class="hm-pill" style="background:${deltaBg(m.away_delta)};">${m.away_delta >= 0 ? "+" : ""}${m.away_delta.toFixed(2)}</span>
                            </span>` : `<span style="color:var(--muted);">—</span>`}
                          </td>
                          <td>
                            ${m.home_cs != null && m.away_cs != null ? `
                            <span class="match-pair">
                              <span class="hm-pill" style="background:${heatBgScaled(m.home_cs, csScale)};">${m.home_cs.toFixed(1)}%</span>
                              <span class="pair-sep">/</span>
                              <span class="hm-pill" style="background:${heatBgScaled(m.away_cs, csScale)};">${m.away_cs.toFixed(1)}%</span>
                            </span>` : `<span style="color:var(--muted);">—</span>`}
                          </td>
                        </tr>
                      `;
                    }).join("")}
                  </tbody>
                </table>
              </div>

              <div class="mob-matches">
                ${activeMatches.map(m => {
                  const isHl = state.hlTeam && (m.home_code === state.hlTeam || m.away_code === state.hlTeam);
                  return `
                    <div class="mob-mc ${isHl ? "hl" : ""}">
                      <div class="mob-mc-top">
                        <span>${m.date_short}${m.round_label ? `<span class="po-round-badge">${m.round_label}</span>` : ""}</span>
                        <span>${m.score ? `<b style="color:var(--green)">FT ${m.score}</b>` : "Upcoming"}</span>
                      </div>
                      <div class="mob-mc-mid">
                        <span class="mob-team-h"><span class="mob-team-name">${mobTeamName(m.home)}</span>${crestHTML(m.home_code, 16, 0)}</span>
                        <span class="pill" style="color:var(--text);">${m.home_xg.toFixed(2)} – ${m.away_xg.toFixed(2)}</span>
                        <span class="mob-team-a">${crestHTML(m.away_code, 16, 0)}<span class="mob-team-name">${mobTeamName(m.away)}</span></span>
                      </div>
                      <div class="mob-mc-bot">
                        <span>Odds: <b>${m.home_xg_odds != null && m.away_xg_odds != null ? `${m.home_xg_odds.toFixed(2)}–${m.away_xg_odds.toFixed(2)}` : "—"}</b></span>
                        <span>Δ: <b>${m.home_delta != null && m.away_delta != null ? `${m.home_delta >= 0 ? "+" : ""}${m.home_delta.toFixed(2)} / ${m.away_delta >= 0 ? "+" : ""}${m.away_delta.toFixed(2)}` : "—"}</b></span>
                        <span>CS: <b>${m.home_cs != null && m.away_cs != null ? `${m.home_cs.toFixed(0)}% / ${m.away_cs.toFixed(0)}%` : "—"}</b></span>
                      </div>
                    </div>
                  `;
                }).join("")}
              </div>
            ` : `<div style="color:var(--muted);padding:14px 0;">No fixtures scheduled for ${gwLabel(state.selectedGw)} yet — switch Gameweek or check Calendar.</div>`}
          </div>
        </div>
      `;
    }

    function buildCalTableHTML(metricType) {
      const sd = getSeasonData(state.selectedSeason);
      const cal = sd.calendar || CALENDAR;
      const calTeams = sd.teams || TEAMS;
      const start = Math.max(cal.active_gw || 1, state.calStartGw);
      const maxGw = cal.max_gw || 38;
      const end = Math.max(start, Math.min(maxGw, state.calEndGw));
      const rangeGws = [];
      for (let gw = start; gw <= end; gw++) {
        rangeGws.push(gw);
      }
      if (!rangeGws.length) return `<div style="color:var(--muted);">No Gameweeks in range.</div>`;

      const exclSet = new Set(state.calExcludedGws);
      const gws = rangeGws.filter(gw => !exclSet.has(gw));
      const excludedInRange = rangeGws.filter(gw => exclSet.has(gw));

      if (state.calSortKey.startsWith("gw:")) {
        const sGw = Number(state.calSortKey.split(":")[1]);
        if (!gws.includes(sGw)) {
          state.calSortKey = "avg";
          state.calSortAsc = false;
        }
      }

      const restoreBarHTML = excludedInRange.length ? `
        <div class="cal-restore-bar">
          <span class="cal-restore-lbl">Hidden GWs:</span>
          ${excludedInRange.map(gw => `<button type="button" class="cal-restore-chip" data-cal-restore-gw="${gw}" title="Restore GW${gw}">+ GW${gw}</button>`).join("")}
          <button type="button" class="cal-restore-all" id="btn-cal-restore-all">Restore all</button>
        </div>
      ` : "";

      if (!gws.length) {
        return `
          ${restoreBarHTML}
          <div style="color:var(--muted);padding:10px 0;">All Gameweeks in this range are hidden. Click a GW chip above to restore.</div>
        `;
      }

      const isRel = state.calMode === "rel";
      const isFdr = isRel && state.calRelMethod === "fdr";
      const isDelta = isRel && !isFdr;
      const isCs = metricType === "cs";

      const rows = calTeams.map(t => {
        const tFix = cal.fixtures[t.code] || {};
        const cells = {};
        let baseVal = isCs ? 25 : 1.4;
        const firstNonEmpty = Object.values(tFix).find(arr => arr && arr.length > 0);
        if (firstNonEmpty) {
          const f0 = firstNonEmpty[0];
          baseVal = isCs ? (f0.cs - f0.cs_rel) : (f0.xg - f0.xg_rel);
        }
        let sum = 0;
        let logSum = 0;
        let cnt = 0;
        gws.forEach(gw => {
          const arr = tFix[String(gw)] || [];
          if (!arr.length) {
            cells[gw] = { val: null, text: "BGW", opp: "", isBgw: true, isDgw: false, hasOdds: false, tip: "" };
            if (isDelta) sum += -baseVal;
          } else {
            const isDgw = arr.length > 1;
            const hasOdds = arr.some(f => f.has_odds);
            let val = 0;
            if (isFdr) {
              val = arr.reduce((acc, f) => acc + (isCs ? (f.cs_fdr ?? 1) : (f.xg_fdr ?? 1)), 0);
            } else if (isDelta) {
              const absSum = arr.reduce((acc, f) => acc + (isCs ? f.cs : f.xg), 0);
              val = arr.length === 1 ? (isCs ? arr[0].cs_rel : arr[0].xg_rel) : (absSum - baseVal);
            } else if (isCs) {
              val = arr.reduce((acc, f) => acc + f.cs, 0);
            } else {
              val = arr.reduce((acc, f) => acc + f.xg, 0);
            }
            const oppStr = arr.map(f => f.home ? f.opp.toUpperCase() : f.opp.toLowerCase()).join(", ");
            const text = isFdr ? val.toFixed(2) : (isDelta ? fmtCalDelta(val, isCs) : (isCs ? `${val.toFixed(1)}%` : val.toFixed(2)));
            const tipParts = [];
            const scoresTxt = arr.map(f => f.score).filter(Boolean).join(", ");
            if (scoresTxt) tipParts.push(`Score: ${scoresTxt}`);
            if (hasOdds) {
              const modSum = arr.reduce((acc, f) => acc + (isCs ? (f.model_cs ?? f.cs) : (f.model_xg ?? f.xg)), 0);
              const modTxt = isCs ? `${modSum.toFixed(1)}%` : modSum.toFixed(2);
              tipParts.push(`Bookmaker odds (Model: ${modTxt})`);
            }
            const tip = tipParts.join(" · ");
            cells[gw] = { val, text, opp: oppStr, isBgw: false, isDgw, hasOdds, tip };
            sum += val;
            if (isFdr) logSum += Math.log(Math.max(0.05, val));
            cnt += 1;
          }
        });
        const avg = isFdr
          ? (cnt ? (cnt / gws.length) * Math.exp(logSum / cnt) : 0)
          : (sum / gws.length);
        return { code: t.code, name: t.name, cells, avg };
      });

      const allVals = rows.flatMap(r => gws.map(gw => r.cells[gw].val).filter(v => v !== null));
      const allAvgs = rows.map(r => r.avg);
      const vMin = allVals.length ? Math.min(...allVals) : 0;
      const vMax = allVals.length ? Math.max(...allVals) : 1;
      const avgMin = Math.min(...allAvgs);
      const avgMax = Math.max(...allAvgs);
      const calValScale = buildHeatScale(allVals, { reverse: false });
      const calAvgScale = buildHeatScale(allAvgs, { reverse: false });
      const relMaxAbs = Math.max(Math.abs(vMin), Math.abs(vMax), isCs ? 1 : 0.1);
      const avgRelMaxAbs = Math.max(Math.abs(avgMin), Math.abs(avgMax), isCs ? 1 : 0.1);
      const fdrMaxLog = allVals.length ? Math.max(...allVals.map(v => Math.abs(Math.log(Math.max(0.05, v)))), 0.15) : 0.15;
      const avgFdrMaxLog = Math.max(...rows.map(r => Math.abs(Math.log(Math.max(0.05, r.avg)))), 0.05);

      rows.sort((a, b) => {
        if (state.calSortKey === "team") {
          return state.calSortAsc ? a.name.localeCompare(b.name) : b.name.localeCompare(a.name);
        }
        let va, vb;
        if (state.calSortKey.startsWith("gw:")) {
          const g = Number(state.calSortKey.split(":")[1]);
          va = a.cells[g]?.val;
          vb = b.cells[g]?.val;
        } else {
          va = a.avg;
          vb = b.avg;
        }
        const na = (va === null || va === undefined || va === "") ? NaN : Number(va);
        const nb = (vb === null || vb === undefined || vb === "") ? NaN : Number(vb);
        const fa = Number.isFinite(na), fb = Number.isFinite(nb);
        if (!fa && !fb) return a.name.localeCompare(b.name);
        if (!fa) return 1;
        if (!fb) return -1;
        return state.calSortAsc ? na - nb : nb - na;
      });

      const sArr = (k) => state.calSortKey === k ? (state.calSortAsc ? " ▲" : " ▼") : "";
      const titleDesk = isFdr
        ? (isCs ? "Defensive Fixture Difficulty (Pure FDR)" : "Attacking Fixture Difficulty (Pure FDR)")
        : (isDelta
            ? (isCs ? "Clean Sheets vs Team Avg (Δ CS%)" : "Projected Goals vs Team Avg (Δ xG)")
            : (isCs ? "Clean Sheets %" : "Projected Goals (xG)"));
      const titleMob = isFdr
        ? (isCs ? "Defense Pure FDR" : "Attack Pure FDR")
        : (isDelta ? (isCs ? "CS% Δ vs Avg" : "Goals Δ vs Avg") : titleDesk);
      const anyHasOdds = rows.some(r => gws.some(gw => r.cells[gw]?.hasOdds));
      const oddsHint = anyHasOdds
        ? `<span class="cal-odds-hint" title="Matches with available bookmaker odds use odds-implied xG and CS%"><span class="cal-odds-dot"></span>Odds</span>`
        : "";
      const relHint = isFdr
        ? `<span class="cal-rel-hint">&gt;1.00 easier · &lt;1.00 harder</span>`
        : (isDelta ? `<span class="cal-rel-hint">+ easier · − harder</span>` : "");
      const relMethodSwitch = isRel ? `
        <div class="seg seg-sm">
          <button type="button" class="${isDelta ? "active" : ""}" data-cal-rel-method="delta">Δ Team</button>
          <button type="button" class="${isFdr ? "active" : ""}" data-cal-rel-method="fdr">Pure FDR</button>
        </div>
      ` : "";
      const gwDatesMap = cal.gw_dates || {};
      const canHideGw = gws.length > 1;

      return `
        <div class="cal-head-row" style="margin-bottom:5px;display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
          <div style="display:flex;align-items:baseline;flex-wrap:wrap;">
            <b style="font-size:13.5px;"><span class="desk-inline">${titleDesk}</span><span class="mob-inline">${titleMob}</span></b>${relHint}${oddsHint}
          </div>
          ${relMethodSwitch}
        </div>
        ${restoreBarHTML}
        <div class="cal-scroll">
          <table class="cal-tbl">
            <thead>
              <tr>
                <th class="sticky-col" data-csort="team">Team${sArr("team")}</th>
                ${gws.map(gw => {
                  const dt = gwDatesMap[String(gw)] || "";
                  return `<th data-csort="gw:${gw}" data-can-hide="${canHideGw ? 1 : 0}">
                    <div class="cal-gw-top">
                      <span>GW${gw}${sArr("gw:" + gw)}</span>
                      ${canHideGw ? `<button type="button" class="cal-gw-hide" data-cal-hide-gw="${gw}" title="Remove GW${gw}" aria-label="Remove GW${gw}">×</button>` : ""}
                    </div>
                    ${dt ? `<div class="desk-inline"><div class="cal-gw-dt">${dt}</div></div>` : ""}
                  </th>`;
                }).join("")}
                <th class="sticky-right" data-csort="avg">Avg${sArr("avg")}</th>
              </tr>
            </thead>
            <tbody>
              ${rows.map(r => `
                <tr>
                  <td class="sticky-col">
                    <span class="desk-inline">${crestHTML(r.code, 15, 6)}${r.name}</span>
                    <span class="mob-inline">${r.code}</span>
                  </td>
                  ${gws.map(gw => {
                    const c = r.cells[gw];
                    if (c.val === null) return `<td class="cal-bgw">BGW</td>`;
                    const bg = isFdr ? calFdrBg(c.val, fdrMaxLog) : (isDelta ? calDeltaBg(c.val, relMaxAbs) : heatBgScaled(c.val, calValScale));
                    const clsList = [c.isDgw ? "cal-dgw" : "", c.hasOdds ? "cal-has-odds" : ""].filter(Boolean).join(" ");
                    const titleAttr = c.tip ? ` title="${c.tip}"` : "";
                    return `<td${clsList ? ` class="${clsList}"` : ""}${titleAttr} style="background:${bg};"><div class="cal-val">${c.text}</div><div class="cal-opp">${c.opp}</div></td>`;
                  }).join("")}
                  <td class="avg-cell sticky-right" style="--avg-tint:${isFdr ? calFdrBg(r.avg, avgFdrMaxLog) : (isDelta ? calDeltaBg(r.avg, avgRelMaxAbs) : heatBgScaled(r.avg, calAvgScale))};">
                    ${isFdr ? r.avg.toFixed(2) : (isDelta ? fmtCalDelta(r.avg, isCs) : (isCs ? r.avg.toFixed(1) + "%" : r.avg.toFixed(2)))}
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      `;
    }

    function renderCalendarTab() {
      const cal = (getSeasonData(state.selectedSeason).calendar) || CALENDAR;
      const startMin = cal.active_gw || 1;
      const maxGw = cal.max_gw || 38;
      const curStart = Math.max(startMin, Math.min(maxGw, state.calStartGw));
      const curEnd = Math.max(curStart, Math.min(maxGw, state.calEndGw));
      state.calStartGw = curStart;
      state.calEndGw = curEnd;
      const span = Math.max(1, maxGw - startMin);
      const leftPct = ((curStart - startMin) / span) * 100;
      const rightPct = ((curEnd - startMin) / span) * 100;
      const rangeTxt = curStart === curEnd ? `GW${curStart}` : `GW${curStart} – GW${curEnd}`;

      return `
        <div class="card panel cal-panel">
          <div class="ctrl-row">
            <div class="ctrl-group cal-seg-row">
              <div class="seg">
                <button type="button" class="${state.calMetric === "xg" ? "active" : ""}" data-cal-metric="xg">Goals (xG)</button>
                <button type="button" class="${state.calMetric === "cs" ? "active" : ""}" data-cal-metric="cs">Clean Sheets %</button>
              </div>
              <div class="seg">
                <button type="button" class="${state.calMode === "abs" ? "active" : ""}" data-cal-mode="abs">Absolute</button>
                <button type="button" class="${state.calMode === "rel" ? "active" : ""}" data-cal-mode="rel">Relative</button>
              </div>
            </div>
            <div class="ctrl-group cal-range-wrap">
              <span class="cal-range-lbl">Gameweeks</span>
              <button type="button" class="gw-step cal-step" data-cal-shift="-1" ${curStart <= startMin ? "disabled" : ""} title="Shift window 1 GW earlier">◀</button>
              <div class="cal-range-box" data-min="${startMin}" data-max="${maxGw}">
                <div class="cal-range-rail"></div>
                <div class="cal-range-fill" id="cal-range-fill" style="left:${leftPct.toFixed(2)}%;width:${Math.max(0, rightPct - leftPct).toFixed(2)}%;"></div>
                <input type="range" id="rng-cal-start" class="cal-range-input" min="${startMin}" max="${maxGw}" step="1" value="${curStart}" aria-label="Start Gameweek" style="z-index:${curStart >= maxGw ? 4 : 3};" />
                <input type="range" id="rng-cal-end" class="cal-range-input" min="${startMin}" max="${maxGw}" step="1" value="${curEnd}" aria-label="End Gameweek" style="z-index:${curStart >= maxGw ? 3 : 4};" />
              </div>
              <button type="button" class="gw-step cal-step" data-cal-shift="1" ${curEnd >= maxGw ? "disabled" : ""} title="Shift window 1 GW later">▶</button>
              <span class="cal-range-val" id="cal-range-val">${rangeTxt}</span>
            </div>
          </div>

          ${buildCalTableHTML(state.calMetric)}
        </div>
      `;
    }

    function getSortedTeamsForHistory(metricKey) {
      return [...TEAMS].sort((a, b) => metricKey === "def" ? (a.def - b.def) : (b[metricKey] - a[metricKey]));
    }

    function niceHistYTicks(minRaw, maxRaw, targetIntervals = 7) {
      const span = Math.max(0.05, maxRaw - minRaw);
      const candidates = [0.05, 0.1, 0.2, 0.25, 0.5, 1.0];
      let bestStep = 0.2, bestDiff = Infinity;
      for (const s of candidates) {
        const cnt = span / s;
        if (cnt > 11) continue;
        const d = Math.abs(cnt - targetIntervals);
        if (d < bestDiff) { bestDiff = d; bestStep = s; }
      }
      const pad = Math.max(0.02, span * 0.04);
      const yMin = minRaw - pad;
      const yMax = maxRaw + pad;
      const startTick = Math.ceil(yMin / bestStep - 1e-6) * bestStep;
      const endTick = Math.floor(yMax / bestStep + 1e-6) * bestStep;
      const ticks = [];
      for (let v = startTick; v <= endTick + 1e-6; v += bestStep) {
        ticks.push(Number(v.toFixed(2)));
      }
      return { ticks, yMin, yMax };
    }

    function parseHistTs(d) {
      if (!d) return 0;
      const s = String(d);
      if (s.length > 10) return Date.parse(s.replace(" ", "T") + ":00Z");
      return Date.parse(s + "T00:00:00Z");
    }

    function niceDateTicks(minTs, maxTs, isMob) {
      if (!minTs || !maxTs || maxTs <= minTs) return minTs ? [{ ts: minTs, label: new Date(minTs).toISOString().slice(0, 16).replace("T", " ") }] : [];
      const spanDays = (maxTs - minTs) / 86400000;
      const ticks = [];
      const monName = (m) => ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m];
      const pad2 = (n) => String(n).padStart(2, "0");

      if (spanDays <= 1.5) {
        const n = isMob ? 4 : 6;
        for (let i = 0; i < n; i++) {
          const ts = minTs + (i / (n - 1)) * (maxTs - minTs);
          const dt = new Date(ts);
          ticks.push({ ts, label: `${pad2(dt.getUTCHours())}:${pad2(dt.getUTCMinutes())}` });
        }
        return ticks;
      } else if (spanDays <= 7.5) {
        const n = isMob ? 4 : 6;
        for (let i = 0; i < n; i++) {
          const ts = minTs + (i / (n - 1)) * (maxTs - minTs);
          const dt = new Date(ts);
          ticks.push({ ts, label: `${dt.getUTCDate()} ${monName(dt.getUTCMonth())} ${pad2(dt.getUTCHours())}:${pad2(dt.getUTCMinutes())}` });
        }
        return ticks;
      } else if (spanDays <= 35) {
        const stepD = isMob ? 7 : 5;
        for (let ts = minTs; ts <= maxTs + 1000; ts += stepD * 86400000) {
          const dt = new Date(ts);
          ticks.push({ ts, label: `${dt.getUTCDate()} ${monName(dt.getUTCMonth())}` });
        }
      } else if (spanDays <= 155) {
        const sDt = new Date(minTs);
        let y = sDt.getUTCFullYear(), m = sDt.getUTCMonth();
        while (Date.UTC(y, m, 1) <= maxTs) {
          const ts1 = Date.UTC(y, m, 1);
          if (ts1 >= minTs && ts1 <= maxTs) ticks.push({ ts: ts1, label: `1 ${monName(m)}` });
          if (!isMob || spanDays <= 95) {
            const ts15 = Date.UTC(y, m, 15);
            if (ts15 >= minTs && ts15 <= maxTs) ticks.push({ ts: ts15, label: `15 ${monName(m)}` });
          }
          m += 1;
          if (m > 11) { m = 0; y += 1; }
        }
      } else if (spanDays <= 450) {
        const stepM = spanDays <= 230 ? (isMob ? 2 : 1) : (isMob ? 3 : 2);
        const sDt = new Date(minTs);
        let y = sDt.getUTCFullYear(), m = sDt.getUTCMonth();
        while (Date.UTC(y, m, 1) <= maxTs) {
          const ts1 = Date.UTC(y, m, 1);
          if (ts1 >= minTs && ts1 <= maxTs) {
            ticks.push({ ts: ts1, label: `${monName(m)} '${String(y).slice(2)}` });
          }
          m += stepM;
          while (m > 11) { m -= 12; y += 1; }
        }
      } else if (spanDays <= 1350) {
        const stepM = isMob ? 6 : 3;
        const sDt = new Date(minTs);
        let y = sDt.getUTCFullYear(), m = Math.floor(sDt.getUTCMonth() / stepM) * stepM;
        while (Date.UTC(y, m, 1) <= maxTs) {
          const ts1 = Date.UTC(y, m, 1);
          if (ts1 >= minTs && ts1 <= maxTs) {
            ticks.push({ ts: ts1, label: `${monName(m)} '${String(y).slice(2)}` });
          }
          m += stepM;
          while (m > 11) { m -= 12; y += 1; }
        }
      } else {
        const yrSpan = spanDays / 365.25;
        const stepY = (yrSpan > 9 || (isMob && yrSpan > 5)) ? 2 : 1;
        const sDt = new Date(minTs);
        let y = sDt.getUTCFullYear();
        while (Date.UTC(y, 0, 1) <= maxTs) {
          const ts1 = Date.UTC(y, 0, 1);
          if (ts1 >= minTs && ts1 <= maxTs) ticks.push({ ts: ts1, label: String(y) });
          y += stepY;
        }
      }
      if (ticks.length < 2) {
        const n = isMob ? 4 : 6;
        const out = [];
        for (let i = 0; i < n; i++) {
          const ts = minTs + (i / (n - 1)) * (maxTs - minTs);
          const dt = new Date(ts);
          out.push({ ts, label: spanDays > 250 ? `${monName(dt.getUTCMonth())} '${String(dt.getUTCFullYear()).slice(2)}` : `${dt.getUTCDate()} ${monName(dt.getUTCMonth())}` });
        }
        return out;
      }
      return ticks;
    }

    function renderHistoryTab() {
      const isMob = window.innerWidth <= 640;
      const vpH = (() => {
        try { return (window.parent && window.parent.innerHeight) || window.innerHeight || 820; }
        catch (_) { return window.innerHeight || 820; }
      })();
      const winW = window.innerWidth || 1200;
      const metricKey = state.histMetric; // ovr | att | def
      const selected = new Set(state.histTeams);
      const selectedSeasons = new Set(state.histSeasons);
      const isLiveMode = state.histRange === "live";
      const srcHistory = isLiveMode ? LIVE_HISTORY : HISTORY;

      let latestHistDate = "";
      Object.values(srcHistory).forEach(arr => {
        if (arr.length && arr[arr.length - 1].d > latestHistDate) latestHistDate = arr[arr.length - 1].d;
      });
      if (!latestHistDate) latestHistDate = new Date().toISOString().slice(0, 10);
      const cutoffDaysAgo = (days) => {
        const dt = new Date(parseHistTs(latestHistDate) - days * 86400000);
        return dt.toISOString().slice(0, 10);
      };
      const minDate = state.histRange === "6m"
        ? cutoffDaysAgo(183)
        : (state.histRange === "12m" ? cutoffDaysAgo(365) : null);

      const fullSeriesByTeam = {};
      const fullDatesSet = new Set();
      ALL_HIST_TEAMS.forEach(t => {
        if (!selected.has(t.code)) return;
        const pts = (srcHistory[t.code] || []).filter(p => {
          if (isLiveMode) return true;
          if (state.histRange === "season") return p.s === BUNDLE.current_season;
          if (state.histRange === "seasons") return selectedSeasons.has(p.s);
          return minDate ? p.d >= minDate : true;
        }).map(p => ({ ...p, ts: parseHistTs(p.d) }));
        if (pts.length) {
          fullSeriesByTeam[t.code] = pts;
          pts.forEach(p => fullDatesSet.add(p.d));
        }
      });

      const availHistTeams = (!isLiveMode && (state.histRange === "12m" || state.histRange === "seasons"))
        ? HIST_ONLY_TEAMS.filter(t => (HISTORY[t.code] || []).some(p => (
            state.histRange === "seasons" ? selectedSeasons.has(p.s) : (minDate ? p.d >= minDate : true)
          )))
        : [];

      const fullDates = Array.from(fullDatesSet).sort();
      const fullMinTs = fullDates.length ? parseHistTs(fullDates[0]) : 0;
      const fullMaxTs = fullDates.length ? parseHistTs(fullDates[fullDates.length - 1]) : 1;

      const minZoomSpan = isLiveMode ? 3600000 : 6 * 86400000;
      const zoomPad = isLiveMode ? 60000 : 86400000;
      let minTs = fullMinTs, maxTs = fullMaxTs;
      if (state.histZoomMinTs != null && state.histZoomMaxTs != null && fullMaxTs > fullMinTs) {
        const z0 = Math.max(fullMinTs, state.histZoomMinTs);
        const z1 = Math.min(fullMaxTs, state.histZoomMaxTs);
        if (z1 - z0 >= minZoomSpan) {
          minTs = z0;
          maxTs = z1;
        }
      }
      const isZoomed = (fullMaxTs > fullMinTs) && ((minTs > fullMinTs + zoomPad) || (maxTs < fullMaxTs - zoomPad));

      const seriesByTeam = {};
      const drawSeriesByTeam = {};
      const visDatesSet = new Set();
      Object.entries(fullSeriesByTeam).forEach(([code, pts]) => {
        const inside = pts.filter(p => p.ts >= minTs && p.ts <= maxTs);
        if (inside.length) {
          seriesByTeam[code] = inside;
          inside.forEach(p => visDatesSet.add(p.d));
        }
        // Include 1 boundary point inside same season for smooth clipped edges
        const drawPts = [];
        for (let i = 0; i < pts.length; i++) {
          const p = pts[i];
          const inWin = p.ts >= minTs && p.ts <= maxTs;
          const prevOk = (i + 1 < pts.length) && pts[i + 1].ts >= minTs && pts[i + 1].s === p.s && p.ts < minTs;
          const nextOk = (i - 1 >= 0) && pts[i - 1].ts <= maxTs && pts[i - 1].s === p.s && p.ts > maxTs;
          if (inWin || prevOk || nextOk) drawPts.push(p);
        }
        if (drawPts.length) drawSeriesByTeam[code] = drawPts;
      });

      const dates = Array.from(visDatesSet).sort();
      const datesTs = dates.map(d => parseHistTs(d));

      const histStageH = isMob
        ? Math.max(365, Math.min(460, vpH - 185))
        : Math.max(475, Math.min(675, vpH - 235));
      const W = isMob ? Math.max(340, winW - 24) : Math.max(920, winW - 56);
      const H = histStageH;
      const PL = isMob ? 36 : 50;
      const PR = isMob ? 44 : 92;
      const PT = isMob ? 12 : 14;
      const PB = isMob ? 24 : 26;
      const pw = W - PL - PR, ph = H - PT - PB;

      const allY = Object.values(seriesByTeam).flat().map(p => p[metricKey]);
      const yMinRaw = allY.length ? Math.min(...allY) : 0;
      const yMaxRaw = allY.length ? Math.max(...allY) : 2;
      const { ticks: yTicks, yMin, yMax } = niceHistYTicks(yMinRaw, yMaxRaw, isMob ? 6 : 8);

      const xPosTs = (ts) => {
        if (maxTs <= minTs) return PL + pw / 2;
        return PL + ((ts - minTs) / (maxTs - minTs)) * pw;
      };
      const xPos = (d) => xPosTs(parseHistTs(d));
      const yPos = (v) => metricKey === "def"
        ? PT + ((v - yMin) / (yMax - yMin || 1)) * ph
        : PT + (1 - (v - yMin) / (yMax - yMin || 1)) * ph;

      window.__HIST_META = { W, PL, PR, PT, ph, minTs, maxTs, fullMinTs, fullMaxTs, dates, datesTs };

      const xTicks = niceDateTicks(minTs, maxTs, isMob);

      // Map each visible date to its season so right-margin labels and tooltip filter strictly to the active season
      const dateToSeason = {};
      Object.values(seriesByTeam).forEach(pts => {
        pts.forEach(p => { dateToSeason[p.d] = p.s; });
      });
      const isHovering = state.histHoverIdx != null && state.histHoverIdx < dates.length;
      const activeIdx = isHovering ? state.histHoverIdx : (dates.length - 1);
      const hoverDate = dates[activeIdx] || "";
      const activeSeason = dateToSeason[hoverDate] || "";

      const activeTeamEntries = [];
      Object.entries(seriesByTeam).forEach(([code, pts]) => {
        const seasonPts = activeSeason ? pts.filter(p => p.s === activeSeason) : pts;
        if (!seasonPts.length) return;
        const exact = seasonPts.findLast(p => p.d <= hoverDate) || seasonPts[0];
        activeTeamEntries.push({
          code,
          val: exact[metricKey],
          ptDate: exact.d,
          ptTs: exact.ts,
          y: yPos(exact[metricKey]),
          color: teamColor(code),
        });
      });

      // Right-margin labels: show only teams active at the inspected date/season (default = rightmost season)
      const labelGap = isMob ? 12.5 : 15;
      const endLabels = activeTeamEntries.map(item => ({ ...item })).sort((a, b) => a.y - b.y);
      for (let i = 1; i < endLabels.length; i++) {
        if (endLabels[i].y - endLabels[i - 1].y < labelGap) endLabels[i].y = endLabels[i - 1].y + labelGap;
      }
      const maxLabelY = PT + ph - 3;
      const minLabelY = PT + 8;
      if (endLabels.length && endLabels[endLabels.length - 1].y > maxLabelY) {
        endLabels[endLabels.length - 1].y = maxLabelY;
        for (let i = endLabels.length - 2; i >= 0; i--) {
          if (endLabels[i + 1].y - endLabels[i].y < labelGap) endLabels[i].y = endLabels[i + 1].y - labelGap;
        }
      }
      for (const el of endLabels) {
        el.y = Math.max(minLabelY, Math.min(maxLabelY, el.y));
      }

      const hoverRows = [...activeTeamEntries].sort((a, b) => metricKey === "def" ? a.val - b.val : b.val - a.val);

      // Density-adaptive subtle match markers
      const visTeamCount = Object.keys(seriesByTeam).length || 1;
      const totalPtsCount = Object.values(seriesByTeam).reduce((acc, arr) => acc + arr.length, 0);
      const avgPtsPerTeam = totalPtsCount / visTeamCount;
      const dotR = avgPtsPerTeam <= 25 ? (isMob ? 2.7 : 3.3) : (avgPtsPerTeam <= 65 ? (isMob ? 2.0 : 2.5) : 1.7);
      const dotOp = avgPtsPerTeam <= 25 ? 0.85 : (avgPtsPerTeam <= 65 ? 0.68 : 0.48);
      const dotSw = avgPtsPerTeam <= 65 ? 0.7 : 0;

      // Monotone cubic Bezier (Fritsch-Carlson) for smooth, overshoot-free rating curves
      const smoothPathD = (coords) => {
        const n = coords.length;
        if (n < 2) return "";
        if (n === 2) {
          return `M ${coords[0][0].toFixed(1)},${coords[0][1].toFixed(1)} L ${coords[1][0].toFixed(1)},${coords[1][1].toFixed(1)}`;
        }
        const dx = new Array(n - 1);
        const m = new Array(n - 1);
        for (let i = 0; i < n - 1; i++) {
          dx[i] = coords[i + 1][0] - coords[i][0];
          m[i] = dx[i] > 1e-6 ? (coords[i + 1][1] - coords[i][1]) / dx[i] : 0;
        }
        const tang = new Array(n);
        tang[0] = m[0];
        tang[n - 1] = m[n - 2];
        for (let i = 1; i < n - 1; i++) {
          tang[i] = (m[i - 1] * m[i] <= 0) ? 0 : (m[i - 1] + m[i]) * 0.5;
        }
        for (let i = 0; i < n - 1; i++) {
          if (Math.abs(m[i]) < 1e-9) {
            tang[i] = 0;
            tang[i + 1] = 0;
          } else {
            const a = tang[i] / m[i];
            const b = tang[i + 1] / m[i];
            const s = a * a + b * b;
            if (s > 9) {
              const t = 3 / Math.sqrt(s);
              tang[i] = t * a * m[i];
              tang[i + 1] = t * b * m[i];
            }
          }
        }
        let d = `M ${coords[0][0].toFixed(1)},${coords[0][1].toFixed(1)}`;
        for (let i = 0; i < n - 1; i++) {
          const h = dx[i];
          const c1x = coords[i][0] + h / 3;
          const c1y = coords[i][1] + (tang[i] * h) / 3;
          const c2x = coords[i + 1][0] - h / 3;
          const c2y = coords[i + 1][1] - (tang[i + 1] * h) / 3;
          d += ` C ${c1x.toFixed(1)},${c1y.toFixed(1)} ${c2x.toFixed(1)},${c2y.toFixed(1)} ${coords[i + 1][0].toFixed(1)},${coords[i + 1][1].toFixed(1)}`;
        }
        return d;
      };

      // Group each team's points into separate season segments so lines break cleanly between seasons
      const splitBySeason = (pts) => {
        const segs = [];
        let curS = null, curArr = [];
        for (const p of pts) {
          if (p.s !== curS) {
            if (curArr.length) segs.push(curArr);
            curS = p.s;
            curArr = [p];
          } else {
            curArr.push(p);
          }
        }
        if (curArr.length) segs.push(curArr);
        return segs;
      };

      const isAllSelected = selected.size === TEAMS.length;
      const rangeSpanDays = Math.round((maxTs - minTs) / 86400000);

      return `
        <div class="card panel">
          <div class="ctrl-row">
            <div class="ctrl-group hist-seg-row">
              <div class="seg">
                <button type="button" class="${state.histMetric === "ovr" ? "active" : ""}" data-hm="ovr">Overall</button>
                <button type="button" class="${state.histMetric === "att" ? "active" : ""}" data-hm="att">Attack</button>
                <button type="button" class="${state.histMetric === "def" ? "active" : ""}" data-hm="def">Defence</button>
              </div>
              <div class="seg">
                <button type="button" class="${state.histRange === "live" ? "active" : ""}" data-hr="live">Live</button>
                <button type="button" class="${state.histRange === "season" ? "active" : ""}" data-hr="season">This Season</button>
                <button type="button" class="${state.histRange === "6m" ? "active" : ""}" data-hr="6m">6M</button>
                <button type="button" class="${state.histRange === "12m" ? "active" : ""}" data-hr="12m">12M</button>
                <button type="button" class="${state.histRange === "seasons" ? "active" : ""}" data-hr="seasons">${isMob && state.histRange === "seasons" ? (state.histSeasonsCollapsed ? "Seasons ▸" : "Seasons ▾") : "Seasons"}</button>
              </div>
              ${state.ratingMode === "xg" ? `<span class="pill" title="History chart always shows Base model ratings (league-neutral scale)">Scale: Base</span>` : ""}
            </div>
            <div class="ctrl-group">
              ${[4, 8, 12, 16].map(n => `
                <button type="button" class="pill pill-btn ${state.histTopPreset === n ? "active" : ""}" data-htop="${n}">Top ${n}</button>
              `).join("")}
              <button type="button" class="pill pill-btn ${isAllSelected ? "active" : ""}" id="btn-h-all">All</button>
              <button type="button" class="pill pill-btn" id="btn-h-clr">Clear</button>
              ${availHistTeams.length ? `<button type="button" class="pill pill-btn ${state.histShowHistorical ? "active" : ""}" id="btn-h-hist-toggle">Historical (${availHistTeams.length})</button>` : ""}
            </div>
          </div>

          <div class="chips-wrap">
            ${TEAMS.map(t => `
              <button type="button" class="chip ${selected.has(t.code) ? "on" : ""}" data-htoggle="${esc(t.code)}" title="${esc(t.name)}">
                ${crestHTML(t.code, 14, 0)}
                <span>${esc(t.code)}</span>
              </button>
            `).join("")}
          </div>

          ${state.histRange === "seasons" && !(isMob && state.histSeasonsCollapsed) ? `
            <div class="season-chips-bar">
              ${isMob
                ? `<button type="button" id="btn-h-toggle-seasons" title="Hide seasons" style="background:transparent;border:none;padding:0 2px 0 0;font-size:11px;font-weight:700;color:var(--muted);cursor:pointer;">Seasons ▾</button>`
                : `<span style="font-size:11px;font-weight:700;color:var(--muted);margin-right:2px;">Seasons:</span>`}
              <button type="button" class="pill pill-btn ${selectedSeasons.size === HIST_SEASONS.length ? "active" : ""}" id="btn-h-all-seasons" style="padding:2px 8px;font-size:11px;">All Seasons</button>
              <button type="button" class="pill pill-btn" id="btn-h-clr-seasons" style="padding:2px 8px;font-size:11px;">Clear</button>
              ${HIST_SEASONS.map(s => `
                <button type="button" class="chip ${selectedSeasons.has(s) ? "on" : ""}" data-hseason="${s}" style="padding:2.5px 7px;font-size:11px;">${s}</button>
              `).join("")}
            </div>
          ` : ""}

          ${availHistTeams.length && state.histShowHistorical ? `
            <div class="season-chips-bar">
              <span style="font-size:11px;font-weight:700;color:var(--muted);margin-right:2px;">Historical:</span>
              <button type="button" class="pill pill-btn" id="btn-h-clr-hist" style="padding:2px 8px;font-size:11px;">Clear</button>
              ${availHistTeams.map(t => `
                <button type="button" class="chip ${selected.has(t.code) ? "on" : ""}" data-htoggle="${esc(t.code)}" title="${esc(t.name)}" style="padding:2.5px 7px;font-size:11px;">
                  ${crestHTML(t.code, 13, 0)}
                  <span>${esc(t.code)}</span>
                </button>
              `).join("")}
            </div>
          ` : ""}

          ${fullDates.length ? `
            <div class="hist-zoom-bar">
              <span class="hist-zoom-hint">${isZoomed ? `Zoomed (${rangeSpanDays}d · dblclick to reset)` : (isMob ? "Use +/− to zoom" : "Drag chart to zoom · dblclick to reset")}</span>
              <div class="hist-zoom-btns">
                ${isZoomed ? `<button type="button" class="hist-z-btn" id="btn-h-panl" title="Pan earlier">◀</button><button type="button" class="hist-z-btn" id="btn-h-panr" title="Pan later">▶</button>` : ""}
                <button type="button" class="hist-z-btn" id="btn-h-zout" title="Zoom out" ${!isZoomed ? "disabled" : ""}>−</button>
                <button type="button" class="hist-z-btn" id="btn-h-zin" title="Zoom in">+</button>
                ${isZoomed ? `<button type="button" class="hist-z-btn" id="btn-h-zreset" title="Reset zoom">Reset</button>` : ""}
              </div>
            </div>
            <div class="svg-stage hist-stage" style="height:${histStageH}px;">
              <svg id="hist-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" data-n="${dates.length}" style="width:100%;height:100%;display:block;cursor:crosshair;user-select:none;">
                <defs>
                  <clipPath id="hist-clip"><rect x="${PL}" y="${PT}" width="${pw}" height="${ph}"/></clipPath>
                </defs>
                ${yTicks.map(v => `
                  <line x1="${PL}" y1="${yPos(v).toFixed(1)}" x2="${W - PR}" y2="${yPos(v).toFixed(1)}" stroke="currentColor" stroke-opacity="0.09"/>
                  <text x="${PL - 6}" y="${(yPos(v) + 4).toFixed(1)}" text-anchor="end" fill="var(--muted)" font-size="${isMob ? 9.8 : 11.5}">${v.toFixed(2)}</text>
                `).join("")}
                ${metricKey === "ovr" && yMin < 0 && yMax > 0 ? `<line x1="${PL}" y1="${yPos(0).toFixed(1)}" x2="${W - PR}" y2="${yPos(0).toFixed(1)}" stroke="var(--muted)" stroke-opacity="0.42" stroke-dasharray="4 4"/>` : ""}
                ${xTicks.map(tk => `
                  <line x1="${xPosTs(tk.ts).toFixed(1)}" y1="${PT}" x2="${xPosTs(tk.ts).toFixed(1)}" y2="${PT + ph}" stroke="currentColor" stroke-opacity="0.06"/>
                  <text x="${xPosTs(tk.ts).toFixed(1)}" y="${H - 5}" text-anchor="middle" fill="var(--muted)" font-size="${isMob ? 9.5 : 11.2}">${tk.label}</text>
                `).join("")}
                ${isHovering && hoverDate ? `<line x1="${xPos(hoverDate).toFixed(1)}" y1="${PT}" x2="${xPos(hoverDate).toFixed(1)}" y2="${PT + ph}" stroke="var(--primary)" stroke-opacity="0.55" stroke-dasharray="3 3"/>` : ""}
                <g clip-path="url(#hist-clip)">
                  ${Object.entries(drawSeriesByTeam).map(([code, pts]) => {
                    const col = teamColor(code);
                    const sw = isMob ? 1.6 : 1.85;
                    const linesHtml = splitBySeason(pts).map(seg => {
                      if (seg.length === 1) return "";
                      const coords = seg.map(p => [xPosTs(p.ts), yPos(p[metricKey])]);
                      return `<path fill="none" stroke="${col}" stroke-width="${sw}" stroke-opacity="0.90" stroke-linejoin="round" stroke-linecap="round" d="${smoothPathD(coords)}"/>`;
                    }).join("");
                    const lastPt = (fullSeriesByTeam[code] && fullSeriesByTeam[code].length) ? fullSeriesByTeam[code][fullSeriesByTeam[code].length - 1] : null;
                    const dotsHtml = pts.map((p, idx) => {
                      const isLatest = lastPt ? (p.d === lastPt.d && p.s === lastPt.s) : (idx === pts.length - 1);
                      if (p.live && !isLatest) return "";
                      return `<circle cx="${xPosTs(p.ts).toFixed(1)}" cy="${yPos(p[metricKey]).toFixed(1)}" r="${dotR}" fill="${col}" fill-opacity="${dotOp}"${dotSw ? ` stroke="var(--card)" stroke-width="${dotSw}"` : ""}/>`;
                    }).join("");
                    return linesHtml + dotsHtml;
                  }).join("")}
                  ${isHovering ? activeTeamEntries.map(el => `
                    <circle cx="${xPosTs(el.ptTs).toFixed(1)}" cy="${yPos(el.val).toFixed(1)}" r="${isMob ? 3.8 : 4.4}" fill="${el.color}" stroke="var(--card)" stroke-width="1.5"/>
                  `).join("") : ""}
                </g>
                <rect id="hist-brush" x="0" y="${PT}" width="0" height="${ph}" fill="rgba(2, 132, 199, 0.16)" stroke="var(--primary)" stroke-width="1" stroke-dasharray="3 2" style="display:none;pointer-events:none;"/>
                ${endLabels.map(el => `
                  <g data-hlabel="${el.code}">
                    <circle cx="${W - PR + 7}" cy="${el.y.toFixed(1)}" r="3.6" fill="${el.color}"/>
                    <text x="${W - PR + 14}" y="${(el.y + 3.6).toFixed(1)}" fill="var(--text)" font-size="${isMob ? 9.8 : 11.5}" font-weight="800">${el.code}${isMob ? "" : ` <tspan fill="var(--muted)" font-weight="700">${el.val.toFixed(2)}</tspan>`}</text>
                  </g>
                `).join("")}
              </svg>
            </div>
            <div class="chart-tooltip">
              <span style="color:var(--muted);font-weight:700;">Date: <b style="color:var(--text)">${hoverDate || "—"}</b>${activeSeason ? ` <span style="opacity:0.8">(${activeSeason})</span>` : ""}</span>
              ${hoverRows.map(r => `<span><span class="team-dot" style="background:${r.color};margin-right:3px;"></span><b>${r.code}</b> ${r.val.toFixed(2)}</span>`).join("")}
            </div>
          ` : `<div style="color:var(--muted);padding:16px 0;">${isLiveMode ? "No live rating snapshots collected yet for this league." : "Select at least one team and season above to view rating history."}</div>`}
        </div>
      `;
    }

    function niceTicks(minV, maxV, maxCount = 5) {
      const span = maxV - minV;
      if (span <= 0) return [minV];
      const candidates = [0.05, 0.1, 0.2, 0.25, 0.5, 1.0];
      let step = 0.2;
      for (const s of candidates) {
        if (span / s <= maxCount + 1) { step = s; break; }
      }
      const lo = Math.ceil((minV + step * 0.18) / step) * step;
      const hi = Math.floor((maxV - step * 0.18) / step) * step;
      const ticks = [];
      for (let v = lo; v <= hi + 1e-6; v += step) {
        ticks.push(Number(v.toFixed(2)));
      }
      return ticks;
    }

    function renderQuadrantTab() {
      const isMob = window.innerWidth <= 640;
      const winW = window.innerWidth || 390;
      const vpH = (() => {
        try { return (window.parent && window.parent.innerHeight) || window.innerHeight || 820; }
        catch (_) { return window.innerHeight || 820; }
      })();
      const quadH = isMob
        ? Math.max(460, Math.min(640, vpH - 125))
        : Math.max(520, Math.min(760, vpH - 145));

      const W = isMob ? Math.max(330, Math.round(winW - 14)) : 880;
      const H = isMob ? quadH : 620;
      const PL = isMob ? 23 : 54;
      const PR = isMob ? 4 : 22;
      const PT = isMob ? 6 : 22;
      const PB = isMob ? 16 : 46;
      const pw = W - PL - PR, ph = H - PT - PB;

      const sd = getSeasonData(state.selectedSeason);
      const gwSnap = sd.gwRatings[String(state.selectedGw)];
      const qTeams = (gwSnap && gwSnap.teams && gwSnap.teams.length)
        ? gwSnap.teams.map(st => ({ ...(ALL_TEAM_MAP[st.code] || sd.teamMap[st.code] || {}), ...st }))
        : sd.teams;
      const qTeamMap = Object.fromEntries(qTeams.map(t => [t.code, t]));
      window.__QUAD_MAP = qTeamMap;

      const atts = qTeams.map(t => t.att);
      const defs = qTeams.map(t => t.def);
      const avgAtt = atts.reduce((a, b) => a + b, 0) / (atts.length || 1);
      const avgDef = defs.reduce((a, b) => a + b, 0) / (defs.length || 1);

      const allSnapTeams = Object.values(sd.gwRatings).flatMap(s => s?.teams || []);
      const refTeams = allSnapTeams.length ? allSnapTeams : qTeams;
      const refAtts = refTeams.map(t => t.att);
      const refDefs = refTeams.map(t => t.def);
      const attMin = Math.min(...refAtts) - 0.14, attMax = Math.max(...refAtts) + 0.14;
      const defMin = Math.min(...refDefs) - 0.12, defMax = Math.max(...refDefs) + 0.12;

      // X-axis inverted: smaller Defence Rating (stronger defence) goes to the RIGHT!
      const xPos = (defV) => PL + ((defMax - defV) / (defMax - defMin || 1)) * pw;
      const yPos = (attV) => PT + (1 - (attV - attMin) / (attMax - attMin || 1)) * ph;

      const avgX = xPos(avgDef);
      const avgY = yPos(avgAtt);

      const xTicks = niceTicks(defMin, defMax, isMob ? 4 : 5);
      const yTicks = niceTicks(attMin, attMax, 5);

      // Build club crest nodes with collision avoidance so crests never heavily overlap
      const crestSize = isMob ? 25 : 27;
      const minDist = isMob ? 26 : 29;
      const pad = isMob ? 15 : 19;
      const nodes = qTeams.map(t => ({
        t,
        tx: xPos(t.def),
        ty: yPos(t.att),
        cx: xPos(t.def),
        cy: yPos(t.att),
      }));
      for (let iter = 0; iter < 48; iter++) {
        for (let i = 0; i < nodes.length; i++) {
          for (let j = i + 1; j < nodes.length; j++) {
            const dx = nodes[j].cx - nodes[i].cx;
            const dy = nodes[j].cy - nodes[i].cy;
            const d = Math.hypot(dx, dy) || 0.01;
            if (d < minDist) {
              const push = (minDist - d) * 0.45;
              const ux = dx / d, uy = dy / d;
              nodes[i].cx -= ux * push;
              nodes[i].cy -= uy * push;
              nodes[j].cx += ux * push;
              nodes[j].cy += uy * push;
            }
          }
        }
        for (const n of nodes) {
          n.cx += (n.tx - n.cx) * 0.08;
          n.cy += (n.ty - n.cy) * 0.08;
          n.cx = Math.max(PL + pad, Math.min(W - PR - pad, n.cx));
          n.cy = Math.max(PT + pad, Math.min(PT + ph - pad, n.cy));
        }
      }

      const sel = qTeamMap[state.quadSelected] || qTeams[0];
      const gwKeyStr = String(state.selectedGw);
      const selGwNum = Number(state.selectedGw) || (CALENDAR.active_gw || 1);
      const gwOrderVal = (g) => (String(g) === "PO" ? 999 : Number(g));
      const selOrderVal = gwOrderVal(gwKeyStr);
      const totalSlots = isMob ? 18 : Math.max(12, Math.min(18, Math.floor((quadH - 145) / 29)));
      const finishedFixes = [];
      const gwsOrder = sd.gwList || [];
      if (sel) {
        const numGws = gwsOrder.filter(g => /^\d+$/.test(String(g))).map(Number);
        let maxFinNumGw = 0;
        if (!sd.isCurrent) {
          maxFinNumGw = numGws.length ? Math.max(...numGws) : 0;
        } else {
          for (const g of numGws) {
            const ms = (sd.gwMatches && sd.gwMatches[String(g)]) || [];
            if (ms.some(m => m && m.score) && g > maxFinNumGw) maxFinNumGw = g;
          }
        }
        const pushPlayedList = (gwStr, gwOrd, msList) => {
          msList.forEach(m => {
            const isHome = m.home_code === sel.code;
            const parts = String(m.score).split(/[-–:]/).map(s => parseInt(s.trim(), 10));
            const hg = parts[0];
            const ag = parts[1];
            let resCls = "d";
            if (!Number.isNaN(hg) && !Number.isNaN(ag)) {
              const gf = isHome ? hg : ag;
              const ga = isHome ? ag : hg;
              resCls = gf > ga ? "w" : (gf < ga ? "l" : "d");
            }
            const homeXg = Number(m.home_xg);
            const awayXg = Number(m.away_xg);
            const dt = (m.date_short || "").split(" · ")[0];
            finishedFixes.push({
              gw: gwStr,
              gwOrder: gwOrd,
              opp: isHome ? m.away_code : m.home_code,
              home: isHome,
              dt,
              score: String(m.score).trim(),
              resCls,
              homeXg: Number.isFinite(homeXg) ? homeXg.toFixed(1) : "—",
              awayXg: Number.isFinite(awayXg) ? awayXg.toFixed(1) : "—",
              dgw: msList.length > 1,
              gwCount: msList.length,
            });
          });
        };
        for (let g = 1; g <= maxFinNumGw; g++) {
          const gw = String(g);
          const gwMatches = (sd.gwMatches && sd.gwMatches[gw]) || [];
          const teamPlayed = gwMatches.filter(m =>
            m && m.score && (m.home_code === sel.code || m.away_code === sel.code)
          );
          if (teamPlayed.length) {
            pushPlayedList(gw, g, teamPlayed);
          } else {
            const teamUnplayed = gwMatches.some(m =>
              m && !m.score && (m.home_code === sel.code || m.away_code === sel.code)
            );
            if (!teamUnplayed) {
              finishedFixes.push({ gw, gwOrder: g, bgw: true });
            }
          }
        }
        if (gwsOrder.includes("PO")) {
          const poMatches = (sd.gwMatches && sd.gwMatches["PO"]) || [];
          const poPlayed = poMatches.filter(m =>
            m && m.score && (m.home_code === sel.code || m.away_code === sel.code)
          );
          if (poPlayed.length) pushPlayedList("PO", 999, poPlayed);
        }
      }
      const nextFixes = [];
      if (sel && sd.isCurrent) {
        const tf = CALENDAR.fixtures[sel.code] || {};
        const startUpcomingGw = CALENDAR.active_gw || 1;
        const playedKeys = new Set(finishedFixes.filter(f => !f.bgw).map(f => `${f.gw}|${f.opp}|${f.home ? 1 : 0}`));
        const finGws = new Set(finishedFixes.map(f => String(f.gw)));
        for (let gw = startUpcomingGw; gw <= (CALENDAR.max_gw || 38); gw++) {
          const rawArr = tf[String(gw)] || [];
          const remArr = rawArr.filter(f => !playedKeys.has(`${gw}|${f.opp}|${f.home ? 1 : 0}`));
          if (remArr.length) {
            remArr.forEach(f => {
              nextFixes.push({ gw, ...f, dgw: rawArr.length > 1, gwCount: rawArr.length });
            });
          } else if (!finGws.has(String(gw))) {
            nextFixes.push({ gw, bgw: true });
          }
        }
      }

      let anchorType = "none";
      let anchorIdx = -1;
      const finMatchIdx = finishedFixes.findIndex(f => f.gwOrder >= selOrderVal);
      if (finMatchIdx >= 0) {
        if (finMatchIdx === 0) { anchorType = "fin_head"; }
        else { anchorType = "fin_item"; anchorIdx = finMatchIdx; }
      } else if (sd.isCurrent && nextFixes.length) {
        const nextMatchIdx = nextFixes.findIndex(f => f.gw >= selGwNum);
        if (nextMatchIdx <= 0) { anchorType = "up_head"; }
        else { anchorType = "up_item"; anchorIdx = nextMatchIdx; }
      } else if (finishedFixes.length) {
        const tailIdx = Math.max(0, finishedFixes.length - totalSlots);
        if (tailIdx === 0) { anchorType = "fin_head"; }
        else { anchorType = "fin_item"; anchorIdx = tailIdx; }
      }

      const mobFixH = Math.max(605, Math.min(780, vpH - 85));
      const mobFixCardStyle = isMob ? `height:${mobFixH}px;` : `height:${quadH}px;`;

      return `
        <div class="card panel quad-panel">
          <div class="panel-head">
            <div class="panel-title">League Chart — ${gwLabel(state.selectedGw)}</div>
            ${state.ratingMode === "xg" ? `<span class="pill" title="Quadrant chart always shows Base model ratings (league-neutral scale)">Scale: Base</span>` : ""}
          </div>
          <div class="quad-layout">
            <div class="svg-stage quad-stage" style="height:${quadH}px;">
              <div id="quad-tip" class="quad-tip"></div>
              <svg id="quad-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" style="width:100%;height:100%;display:block;">
                <rect x="${avgX.toFixed(1)}" y="${PT}" width="${(W - PR - avgX).toFixed(1)}" height="${(avgY - PT).toFixed(1)}" fill="rgba(16, 185, 129, 0.08)"/>
                <rect x="${PL}" y="${PT}" width="${(avgX - PL).toFixed(1)}" height="${(avgY - PT).toFixed(1)}" fill="rgba(217, 119, 6, 0.07)"/>
                <rect x="${avgX.toFixed(1)}" y="${avgY.toFixed(1)}" width="${(W - PR - avgX).toFixed(1)}" height="${(PT + ph - avgY).toFixed(1)}" fill="rgba(2, 132, 199, 0.07)"/>
                <rect x="${PL}" y="${avgY.toFixed(1)}" width="${(avgX - PL).toFixed(1)}" height="${(PT + ph - avgY).toFixed(1)}" fill="rgba(225, 29, 72, 0.065)"/>

                ${yTicks.map(v => `
                  <line x1="${PL}" y1="${yPos(v).toFixed(1)}" x2="${W - PR}" y2="${yPos(v).toFixed(1)}" stroke="currentColor" stroke-opacity="0.07"/>
                  <text x="${PL - (isMob ? 4 : 7)}" y="${(yPos(v) + 3.5).toFixed(1)}" text-anchor="end" fill="var(--muted)" font-size="${isMob ? 9.2 : 10.5}">${v.toFixed(1)}</text>
                `).join("")}
                ${xTicks.map(v => `
                  <line x1="${xPos(v).toFixed(1)}" y1="${PT}" x2="${xPos(v).toFixed(1)}" y2="${PT + ph}" stroke="currentColor" stroke-opacity="0.07"/>
                  <text x="${xPos(v).toFixed(1)}" y="${PT + ph + (isMob ? 12 : 15)}" text-anchor="middle" fill="var(--muted)" font-size="${isMob ? 9.2 : 10.5}">${v.toFixed(1)}</text>
                `).join("")}

                <line x1="${avgX.toFixed(1)}" y1="${PT}" x2="${avgX.toFixed(1)}" y2="${PT + ph}" stroke="var(--muted)" stroke-opacity="0.45" stroke-dasharray="4 4"/>
                <line x1="${PL}" y1="${avgY.toFixed(1)}" x2="${W - PR}" y2="${avgY.toFixed(1)}" stroke="var(--muted)" stroke-opacity="0.45" stroke-dasharray="4 4"/>

                <rect x="${PL}" y="${PT}" width="${pw}" height="${ph}" fill="none" stroke="var(--border)" stroke-width="1"/>
                <text x="${W - PR - 8}" y="${PT + 16}" text-anchor="end" fill="var(--green)" font-size="${isMob ? 10.5 : 12}" font-weight="800">Elite</text>
                <text x="${PL + 8}" y="${PT + 16}" text-anchor="start" fill="var(--amber)" font-size="${isMob ? 10.5 : 12}" font-weight="800">Open</text>
                <text x="${W - PR - 8}" y="${PT + ph - 8}" text-anchor="end" fill="var(--primary)" font-size="${isMob ? 10.5 : 12}" font-weight="800">Solid</text>
                <text x="${PL + 8}" y="${PT + ph - 8}" text-anchor="start" fill="var(--red)" font-size="${isMob ? 10.5 : 12}" font-weight="800">Weak</text>

                ${isMob
                  ? `<text x="${PL + 10}" y="${(PT + ph / 2).toFixed(1)}" text-anchor="middle" fill="var(--muted)" fill-opacity="0.85" font-size="9.5" font-weight="700" transform="rotate(-90 ${PL + 10} ${(PT + ph / 2).toFixed(1)})">Attack →</text>
                     <text x="${(PL + pw / 2).toFixed(1)}" y="${PT + ph - 5}" text-anchor="middle" fill="var(--muted)" fill-opacity="0.85" font-size="9.5" font-weight="700">Defence →</text>`
                  : `<text x="${PL + pw / 2}" y="${H - 7}" text-anchor="middle" fill="var(--muted)" font-size="11.5" font-weight="700">Defence Rating (Lower / Stronger →)</text>
                     <text x="13" y="${PT + ph / 2}" text-anchor="middle" fill="var(--muted)" font-size="11.5" font-weight="700" transform="rotate(-90 13 ${PT + ph / 2})">Attack Rating (Higher / Stronger →)</text>`}

                ${nodes.map(({ t, tx, ty, cx, cy }) => {
                  const isSel = sel && t.code === sel.code;
                  const c = teamColor(t.code);
                  const moved = Math.hypot(cx - tx, cy - ty) > 4;
                  const half = crestSize / 2;
                  return `
                    <g data-qteam="${t.code}" style="cursor:pointer;">
                      ${moved ? `<line x1="${tx.toFixed(1)}" y1="${ty.toFixed(1)}" x2="${cx.toFixed(1)}" y2="${cy.toFixed(1)}" stroke="var(--muted)" stroke-opacity="0.30" stroke-width="1"/><circle cx="${tx.toFixed(1)}" cy="${ty.toFixed(1)}" r="2" fill="${c}" opacity="0.7"/>` : ""}
                      ${isSel ? `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${half + 4}" fill="rgba(2, 132, 199, 0.14)" stroke="var(--primary)" stroke-width="2.2"/>` : ""}
                      <circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${half + 3}" fill="transparent"/>
                      ${t.logo
                        ? `<image href="${t.logo}" x="${(cx - half).toFixed(1)}" y="${(cy - half).toFixed(1)}" width="${crestSize}" height="${crestSize}" preserveAspectRatio="xMidYMid meet"/>`
                        : `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${half - 2}" fill="${c}" stroke="var(--card)" stroke-width="1.5"/><text x="${cx.toFixed(1)}" y="${(cy + 3.5).toFixed(1)}" text-anchor="middle" fill="var(--text)" font-size="9.5" font-weight="800">${t.code}</text>`}
                    </g>
                  `;
                }).join("")}
              </svg>
            </div>

            ${sel ? `
              <div class="team-detail-card" style="${mobFixCardStyle}">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                  <div style="font-size:16px;font-weight:900;">
                    ${crestHTML(sel.code, 22, 7)}${esc(sel.name)}
                  </div>
                  <span class="pill" style="color:var(--primary);border-color:var(--primary);">#${sel.ovr_rank} Overall</span>
                </div>
                <div class="stat-3">
                  <div class="stat-box"><div class="l">Attack</div><div class="v-row"><span class="v">${sel.att.toFixed(2)}</span><span class="r">#${sel.att_rank}</span></div></div>
                  <div class="stat-box"><div class="l">Defence</div><div class="v-row"><span class="v">${sel.def.toFixed(2)}</span><span class="r">#${sel.def_rank}</span></div></div>
                  <div class="stat-box"><div class="l">Overall</div><div class="v-row"><span class="v">${sel.overall >= 0 ? "+" : ""}${sel.overall.toFixed(2)}</span><span class="r">#${sel.ovr_rank}</span></div></div>
                </div>
                <div id="q-fix-list" class="q-fix-list">
                  ${(() => {
                    const gwSet = new Set(sd.gwList || []);
                    const finHtml = finishedFixes.map((f, idx) => {
                      const isAnchor = (anchorType === "fin_item" && idx === anchorIdx);
                      if (f.bgw) {
                        return `
                          <div class="q-fix-bgw"${isAnchor ? ' data-qanchor="1"' : ""}>
                            <span class="q-fix-l">
                              <span class="q-fix-gw">GW${f.gw}</span>
                              <span>Blank Gameweek</span>
                            </span>
                            <span>BGW</span>
                          </div>
                        `;
                      }
                      const oppObj = ALL_TEAM_MAP[f.opp] || sd.teamMap[f.opp] || TEAM_MAP[f.opp];
                      const oppLabel = isMob ? f.opp : (oppObj ? oppObj.name : f.opp);
                      const multiTag = f.gwCount >= 3 ? "TGW" : (f.dgw ? "DGW" : "");
                      const gwStr = String(f.gw);
                      const hasSnap = gwSet.has(gwStr);
                      const isCurGw = gwStr === gwKeyStr;
                      return `
                        <button type="button" class="q-fix-item${isCurGw ? " active-gw" : ""}"${hasSnap ? ` data-qgw="${gwStr}" title="View League Chart for ${gwLabel(gwStr)}"` : ""}${isAnchor ? ' data-qanchor="1"' : ""}>
                          <span class="q-fix-l">
                            <span class="q-fix-gw">${gwShortLabel(f.gw)}</span>
                            ${multiTag ? `<span class="q-fix-dgw">${multiTag}</span>` : ""}
                            ${f.dt ? `<span class="q-fix-dt">${f.dt}</span>` : ""}
                            ${crestHTML(f.opp, 16, 2)}
                            <span class="q-fix-opp">${oppLabel}</span>
                            <span class="q-fix-ha ${f.home ? "h" : "a"}">${f.home ? "H" : "A"}</span>
                          </span>
                          <span class="q-fix-r">
                            <span class="q-xg-mini">${f.homeXg}–${f.awayXg}</span>
                            <span class="q-res-pill ${f.resCls}">${f.score}</span>
                          </span>
                        </button>
                      `;
                    }).join("");
                    const nextHtml = nextFixes.length ? nextFixes.map((f, idx) => {
                      const isAnchor = (anchorType === "up_item" && idx === anchorIdx);
                      if (f.bgw) {
                        return `
                          <div class="q-fix-bgw"${isAnchor ? ' data-qanchor="1"' : ""}>
                            <span class="q-fix-l">
                              <span class="q-fix-gw">GW${f.gw}</span>
                              <span>Blank Gameweek</span>
                            </span>
                            <span>BGW</span>
                          </div>
                        `;
                      }
                      const oppObj = ALL_TEAM_MAP[f.opp] || sd.teamMap[f.opp] || TEAM_MAP[f.opp];
                      const oppLabel = isMob ? f.opp : (oppObj ? oppObj.name : f.opp);
                      const multiTag = f.gwCount >= 3 ? "TGW" : (f.dgw ? "DGW" : "");
                      const gwStr = String(f.gw);
                      const hasSnap = gwSet.has(gwStr);
                      const isCurGw = gwStr === gwKeyStr;
                      return `
                        <button type="button" class="q-fix-item${isCurGw ? " active-gw" : ""}"${hasSnap ? ` data-qgw="${gwStr}" title="View League Chart for ${gwLabel(gwStr)}"` : ""}${isAnchor ? ' data-qanchor="1"' : ""}>
                          <span class="q-fix-l">
                            <span class="q-fix-gw">GW${f.gw}</span>
                            ${multiTag ? `<span class="q-fix-dgw">${multiTag}</span>` : ""}
                            ${f.dt ? `<span class="q-fix-dt">${f.dt}</span>` : ""}
                            ${crestHTML(f.opp, 16, 2)}
                            <span class="q-fix-opp">${oppLabel}</span>
                            <span class="q-fix-ha ${f.home ? "h" : "a"}">${f.home ? "H" : "A"}</span>
                          </span>
                          <span class="q-fix-r">
                            <span class="hm-pill" style="background:${heatBg(f.xg, 0.7, 2.5)};">${f.xg.toFixed(2)}</span>
                            <span class="hm-pill" style="background:${heatBg(f.cs, 10, 55)};">${f.cs.toFixed(1)}%</span>
                          </span>
                        </button>
                      `;
                    }).join("") : (!finishedFixes.length ? `<div style="color:var(--muted);font-size:12px;">${sd.isCurrent ? "No upcoming fixtures found." : `No matches found from ${gwShortLabel(state.selectedGw)}.`}</div>` : "");
                    return `
                      ${finishedFixes.length ? `<div class="q-sec-title"${anchorType === "fin_head" ? ' data-qanchor="1"' : ""}>Finished Matches</div>` : ""}
                      ${finHtml}
                      ${(sd.isCurrent && nextFixes.length) ? `<div class="q-sec-title"${anchorType === "up_head" ? ' data-qanchor="1"' : ""}>Upcoming Fixtures</div>` : ""}
                      ${nextHtml}
                    `;
                  })()}
                </div>
              </div>
            ` : ""}
          </div>
        </div>
      `;
    }

    function _fmtPctFc(val) {
      const v = Number(val || 0);
      if (v <= 0) return "—";
      if (v < 0.1) return "&lt;0.1%";
      if (v >= 99.95) return "100%";
      return `${v.toFixed(1)}%`;
    }

    function _fcTint(val, rgb) {
      const v = Math.max(0, Math.min(100, Number(val || 0)));
      if (v <= 0) return "";
      const a = state.isLight ? (0.04 + 0.34 * (v / 100)) : (0.06 + 0.42 * (v / 100));
      return `background:rgba(${rgb},${a.toFixed(3)});`;
    }

    function renderForecastTab() {
      if (!FORECAST || !Array.isArray(FORECAST.teams) || !FORECAST.teams.length) {
        return `<div class="card panel" style="padding:20px;color:var(--muted);">Season Forecast is unavailable for this league.</div>`;
      }
      const isUefaFc = FORECAST.mode === "uefa";
      const z = FORECAST.zones || {};
      const col = state.sortForecastCol || "xpts";
      const asc = Boolean(state.sortForecastAsc);
      const rows = [...FORECAST.teams].sort((a, b) => {
        if (col === "name") return asc ? String(a.name).localeCompare(String(b.name)) : String(b.name).localeCompare(String(a.name));
        const av = Number(a[col] ?? 0), bv = Number(b[col] ?? 0);
        return asc ? (av - bv) : (bv - av);
      });
      const fa = (c) => col === c ? (asc ? " ▲" : " ▼") : "";
      const hdrs = isUefaFc
        ? `<th data-fsort="p_top8" title="Direct Round of 16 (Top 8)">Top 8%${fa("p_top8")}</th>
           <th data-fsort="p_po" title="Knockout Phase Play-offs (9th–24th)">Play-off%${fa("p_po")}</th>
           <th data-fsort="p_top24" title="Progress to Knockouts (Top 24)">Top 24%${fa("p_top24")}</th>
           <th data-fsort="p_elim" title="Eliminated (25th+)">Elim%${fa("p_elim")}</th>`
        : `<th data-fsort="p_title" title="Champion probability">Title%${fa("p_title")}</th>
           <th data-fsort="p_top" title="Top ${z.top_cut || 4} probability">Top ${z.top_cut || 4}%${fa("p_top")}</th>
           <th data-fsort="p_euro" title="Top ${z.second_cut || 6} probability">Top ${z.second_cut || 6}%${fa("p_euro")}</th>
           <th data-fsort="p_rel" title="Bottom ${z.rel_cut || 3} relegation probability">Rel%${fa("p_rel")}</th>`;

      return `
        <div class="card panel ratings-panel">
          <div class="panel-head">
            <div class="panel-title">Season Forecast <span style="font-size:11.5px;font-weight:600;color:var(--muted);margin-left:6px;">Monte Carlo · ${FORECAST.n_sims.toLocaleString()} sims · ${FORECAST.n_played} played / ${FORECAST.n_remaining} remaining</span></div>
            <div class="ctrl-group">
              ${state.hlTeam ? `<button type="button" class="pill pill-btn" id="btn-clear-hl" style="color:var(--primary);border-color:var(--primary);">${state.hlTeam} ✕</button>` : ""}
            </div>
          </div>
          <div class="table-wrap">
            <table class="data-tbl ratings-tbl">
              <thead>
                <tr>
                  <th>#</th>
                  <th class="td-left" data-fsort="name">Team${fa("name")}</th>
                  <th data-fsort="played">P${fa("played")}</th>
                  <th data-fsort="pts">Pts${fa("pts")}</th>
                  <th data-fsort="gd">GD${fa("gd")}</th>
                  <th data-fsort="xpts" title="Projected final points (10th–90th percentile)">xPts (10–90%)${fa("xpts")}</th>
                  <th data-fsort="xgd" title="Projected final goal difference">xGD${fa("xgd")}</th>
                  <th data-fsort="avg_pos" title="Average final league position">Avg #${fa("avg_pos")}</th>
                  ${hdrs}
                </tr>
              </thead>
              <tbody>
                ${rows.map((t, idx) => {
                  const hl = state.hlTeam === t.code ? " hl-row" : "";
                  const zCells = isUefaFc
                    ? `<td style="${_fcTint(t.p_top8, "16,185,129")}font-weight:700;">${_fmtPctFc(t.p_top8)}</td>
                       <td style="${_fcTint(t.p_po, "59,130,246")}font-weight:600;">${_fmtPctFc(t.p_po)}</td>
                       <td style="${_fcTint(t.p_top24, "16,185,129")}font-weight:600;">${_fmtPctFc(t.p_top24)}</td>
                       <td style="${_fcTint(t.p_elim, "225,29,72")}font-weight:600;">${_fmtPctFc(t.p_elim)}</td>`
                    : `<td style="${_fcTint(t.p_title, "245,158,11")}font-weight:700;">${_fmtPctFc(t.p_title)}</td>
                       <td style="${_fcTint(t.p_top, "16,185,129")}font-weight:700;">${_fmtPctFc(t.p_top)}</td>
                       <td style="${_fcTint(t.p_euro, "59,130,246")}font-weight:600;">${_fmtPctFc(t.p_euro)}</td>
                       <td style="${_fcTint(t.p_rel, "225,29,72")}font-weight:600;">${_fmtPctFc(t.p_rel)}</td>`;
                  return `
                    <tr class="${hl}" data-hl-team="${t.code}" style="cursor:pointer;">
                      <td style="color:var(--muted);font-weight:600;">${idx + 1}</td>
                      <td class="td-left"><div class="team-cell">${crestHTML(t.code, 18, 2)}<span>${t.name}</span></div></td>
                      <td>${t.played}</td>
                      <td style="font-weight:700;">${t.pts}</td>
                      <td>${t.gd > 0 ? `+${t.gd}` : t.gd}</td>
                      <td style="font-weight:800;color:var(--primary);">${Number(t.xpts).toFixed(1)} <span style="font-size:10.5px;font-weight:500;color:var(--muted);">(${t.p10}–${t.p90})</span></td>
                      <td>${t.xgd > 0 ? `+${Number(t.xgd).toFixed(1)}` : Number(t.xgd).toFixed(1)}</td>
                      <td style="color:var(--muted);">${Number(t.avg_pos).toFixed(1)}</td>
                      ${zCells}
                    </tr>
                  `;
                }).join("")}
              </tbody>
            </table>
          </div>
        </div>
      `;
    }

    function render() {
      if (!AVAILABLE_SEASONS.includes(state.selectedSeason)) state.selectedSeason = CURRENT_SEASON;
      const sd = getSeasonData(state.selectedSeason);
      if (!sd.gwList.includes(String(state.selectedGw))) state.selectedGw = sd.defaultGw;
      if (state.hlTeam && !sd.teamMap[state.hlTeam]) state.hlTeam = null;
      if (state.quadSelected && !sd.teamMap[state.quadSelected]) state.quadSelected = sd.teams[0]?.code || null;

      saveUiState();
      const app = document.getElementById("app");
      let bodyHtml = "";
      if (state.activeTab === "overview") bodyHtml = renderOverviewTab();
      else if (state.activeTab === "calendar") bodyHtml = renderCalendarTab();
      else if (state.activeTab === "history") bodyHtml = renderHistoryTab();
      else if (state.activeTab === "forecast") bodyHtml = renderForecastTab();
      else bodyHtml = renderQuadrantTab();

      const showSeasonPicker = (state.activeTab === "overview" || state.activeTab === "quadrant" || state.activeTab === "calendar");
      const showGwPicker = (state.activeTab === "overview" || state.activeTab === "quadrant");
      const sIdx = AVAILABLE_SEASONS.indexOf(state.selectedSeason);
      const seasonCtrlHtml = (showSeasonPicker && AVAILABLE_SEASONS.length > 1) ? `
        <div class="season-pill-grp" title="Select Season">
          <button type="button" class="gw-step" data-seasonstep="1" ${sIdx < 0 || sIdx >= AVAILABLE_SEASONS.length - 1 ? "disabled" : ""} title="Previous Season">◀</button>
          <select id="sel-tab1-season" class="sel-season-inline">
            ${AVAILABLE_SEASONS.map(s => `<option value="${s}" ${s === state.selectedSeason ? "selected" : ""}>${s}</option>`).join("")}
          </select>
          <button type="button" class="gw-step" data-seasonstep="-1" ${sIdx <= 0 ? "disabled" : ""} title="Next Season">▶</button>
        </div>
      ` : "";
      const gwIdx = sd.gwList.indexOf(String(state.selectedGw));
      const gwCtrlHtml = showGwPicker ? `
        <div class="gw-pill-grp" title="Select Gameweek">
          <button type="button" class="gw-step" data-gwstep="-1" ${gwIdx <= 0 ? "disabled" : ""} title="Previous Gameweek">◀</button>
          <select id="sel-tab1-gw" class="sel-gw-inline">
            ${sd.gwList.map(g => `<option value="${g}" ${g === String(state.selectedGw) ? "selected" : ""}>${gwLabel(g)}</option>`).join("")}
          </select>
          <button type="button" class="gw-step" data-gwstep="1" ${gwIdx >= sd.gwList.length - 1 ? "disabled" : ""} title="Next Gameweek">▶</button>
        </div>
      ` : "";

      app.innerHTML = `
        <section class="card nav-bar">
          <div class="tabs-wrap">
            <button type="button" class="tab-btn ${state.activeTab === "overview" ? "active" : ""}" data-tab="overview">Team Strength &amp; Matches</button>
            <button type="button" class="tab-btn ${state.activeTab === "calendar" ? "active" : ""}" data-tab="calendar">Calendar</button>
            <button type="button" class="tab-btn ${state.activeTab === "history" ? "active" : ""}" data-tab="history">Ratings History</button>
            <button type="button" class="tab-btn ${state.activeTab === "quadrant" ? "active" : ""}" data-tab="quadrant">League Chart</button>
            ${FORECAST && FORECAST.teams && FORECAST.teams.length ? `<button type="button" class="tab-btn ${state.activeTab === "forecast" ? "active" : ""}" data-tab="forecast">Season Forecast</button>` : ""}
          </div>
          <div class="nav-right">
            ${seasonCtrlHtml}
            ${gwCtrlHtml}
            <div class="upd-meta">Updated: <b>${BUNDLE.last_updated}</b></div>
          </div>
        </section>
        ${bodyHtml}
      `;
      const qList = document.getElementById("q-fix-list");
      if (qList) {
        const anchor = qList.querySelector("[data-qanchor='1']");
        if (anchor) qList.scrollTop = Math.max(0, anchor.offsetTop);
      }
      updateFrameHeight();
    }

    function switchSeason(seasonKey) {
      state.selectedSeason = String(seasonKey);
      const nextSd = getSeasonData(state.selectedSeason);
      state.selectedGw = nextSd.defaultGw;
      if (state.hlTeam && !nextSd.teamMap[state.hlTeam]) state.hlTeam = null;
      if (state.quadSelected && !nextSd.teamMap[state.quadSelected]) state.quadSelected = nextSd.teams[0]?.code || null;
      const nextCal = nextSd.calendar || CALENDAR;
      const calMin = nextCal.active_gw || 1;
      const calMax = nextCal.max_gw || 38;
      const calDefSpan = (typeof window !== "undefined" && window.innerWidth <= 640) ? 5 : 11;
      state.calStartGw = calMin;
      state.calEndGw = Math.min(calMax, calMin + calDefSpan);
      state.calExcludedGws = [];
      render();
    }

    let calGwTapTimer = null, calGwTapKey = null;
    document.addEventListener("click", (e) => {
      const rmBtn = e.target.closest("[data-rmode]");
      if (rmBtn) { state.ratingMode = rmBtn.dataset.rmode; render(); return; }

      const dwBtn = e.target.closest("[data-dw]");
      if (dwBtn) { state.deltaWindow = dwBtn.dataset.dw; render(); return; }

      const seasonStep = e.target.closest("[data-seasonstep]");
      if (seasonStep) {
        const curIdx = AVAILABLE_SEASONS.indexOf(state.selectedSeason);
        const nxtIdx = Math.max(0, Math.min(AVAILABLE_SEASONS.length - 1, curIdx + Number(seasonStep.dataset.seasonstep)));
        if (AVAILABLE_SEASONS[nxtIdx]) switchSeason(AVAILABLE_SEASONS[nxtIdx]);
        return;
      }

      const gwStep = e.target.closest("[data-gwstep]");
      if (gwStep) {
        const sd = getSeasonData(state.selectedSeason);
        const curIdx = sd.gwList.indexOf(String(state.selectedGw));
        const nxtIdx = Math.max(0, Math.min(sd.gwList.length - 1, curIdx + Number(gwStep.dataset.gwstep)));
        state.selectedGw = sd.gwList[nxtIdx];
        render(); return;
      }

      const tabBtn = e.target.closest("[data-tab]");
      if (tabBtn) { state.activeTab = tabBtn.dataset.tab; render(); return; }

      const rsort = e.target.closest("[data-rsort]");
      if (rsort) {
        const col = rsort.dataset.rsort;
        if (state.sortRatingCol === col) state.sortRatingAsc = !state.sortRatingAsc;
        else { state.sortRatingCol = col; state.sortRatingAsc = (col === "def" || col === "name"); }
        render(); return;
      }

      const fsort = e.target.closest("[data-fsort]");
      if (fsort) {
        const col = fsort.dataset.fsort;
        if (state.sortForecastCol === col) state.sortForecastAsc = !state.sortForecastAsc;
        else { state.sortForecastCol = col; state.sortForecastAsc = (col === "name" || col === "avg_pos"); }
        render(); return;
      }

      if (e.target.closest("#btn-clear-hl")) { state.hlTeam = null; render(); return; }
      const hlRow = e.target.closest("[data-hl-team]");
      if (hlRow) {
        const c = hlRow.dataset.hlTeam;
        state.hlTeam = (state.hlTeam === c) ? null : c;
        render(); return;
      }

      const calMet = e.target.closest("[data-cal-metric]");
      if (calMet) { state.calMetric = calMet.dataset.calMetric; render(); return; }
      const calMode = e.target.closest("[data-cal-mode]");
      if (calMode) { state.calMode = calMode.dataset.calMode; render(); return; }
      const calRelMethod = e.target.closest("[data-cal-rel-method]");
      if (calRelMethod) { state.calRelMethod = calRelMethod.dataset.calRelMethod; render(); return; }
      const calHide = e.target.closest("[data-cal-hide-gw]");
      if (calHide) {
        const gw = Number(calHide.dataset.calHideGw);
        if (!state.calExcludedGws.includes(gw)) state.calExcludedGws.push(gw);
        render(); return;
      }
      const calRestore = e.target.closest("[data-cal-restore-gw]");
      if (calRestore) {
        const gw = Number(calRestore.dataset.calRestoreGw);
        state.calExcludedGws = state.calExcludedGws.filter(g => g !== gw);
        render(); return;
      }
      if (e.target.closest("#btn-cal-restore-all")) {
        state.calExcludedGws = [];
        render(); return;
      }
      const csort = e.target.closest("[data-csort]");
      if (csort) {
        const k = csort.dataset.csort;
        if (window.innerWidth <= 640 && k.startsWith("gw:")) {
          if (calGwTapTimer && calGwTapKey === k) {
            clearTimeout(calGwTapTimer);
            calGwTapTimer = null;
            calGwTapKey = null;
            if (csort.dataset.canHide === "1") {
              const gw = Number(k.split(":")[1]);
              if (!state.calExcludedGws.includes(gw)) state.calExcludedGws.push(gw);
              render();
            }
            return;
          }
          if (calGwTapTimer) clearTimeout(calGwTapTimer);
          calGwTapKey = k;
          calGwTapTimer = setTimeout(() => {
            calGwTapTimer = null;
            calGwTapKey = null;
            if (state.calSortKey === k) state.calSortAsc = !state.calSortAsc;
            else { state.calSortKey = k; state.calSortAsc = false; }
            render();
          }, 280);
          return;
        }
        if (calGwTapTimer) {
          clearTimeout(calGwTapTimer);
          calGwTapTimer = null;
          calGwTapKey = null;
        }
        if (state.calSortKey === k) state.calSortAsc = !state.calSortAsc;
        else { state.calSortKey = k; state.calSortAsc = (k === "team"); }
        render(); return;
      }

      const calShift = e.target.closest("[data-cal-shift]");
      if (calShift) {
        const dir = Number(calShift.dataset.calShift);
        const cal = (getSeasonData(state.selectedSeason).calendar) || CALENDAR;
        const minGw = cal.active_gw || 1;
        const maxGw = cal.max_gw || 38;
        const curS = Math.max(minGw, Math.min(maxGw, Number(state.calStartGw || minGw)));
        const curE = Math.max(curS, Math.min(maxGw, Number(state.calEndGw || maxGw)));
        if (dir < 0 && curS > minGw) {
          state.calStartGw = curS - 1;
          state.calEndGw = curE - 1;
          render();
        } else if (dir > 0 && curE < maxGw) {
          state.calStartGw = curS + 1;
          state.calEndGw = curE + 1;
          render();
        }
        return;
      }

      const hm = e.target.closest("[data-hm]");
      if (hm) {
        state.histMetric = hm.dataset.hm;
        if (state.histTopPreset) {
          state.histTeams = getSortedTeamsForHistory(state.histMetric).slice(0, state.histTopPreset).map(t => t.code);
        }
        render(); return;
      }
      const hr = e.target.closest("[data-hr]");
      if (hr) {
        if (hr.dataset.hr === "seasons" && state.histRange === "seasons" && window.innerWidth <= 640) {
          state.histSeasonsCollapsed = !state.histSeasonsCollapsed;
          render(); return;
        }
        state.histRange = hr.dataset.hr;
        state.histSeasonsCollapsed = false;
        state.histHoverIdx = null;
        state.histZoomMinTs = null;
        state.histZoomMaxTs = null;
        if (state.histRange === "seasons" && !state.histSeasons.length) {
          state.histSeasons = BUNDLE.current_season ? [BUNDLE.current_season] : HIST_SEASONS.slice(0, 1);
        }
        render(); return;
      }
      if (e.target.closest("#btn-h-toggle-seasons") && window.innerWidth <= 640) {
        state.histSeasonsCollapsed = true;
        render(); return;
      }
      const htog = e.target.closest("[data-htoggle]");
      if (htog) {
        const code = htog.dataset.htoggle;
        const s = new Set(state.histTeams);
        if (s.has(code)) s.delete(code); else s.add(code);
        state.histTeams = Array.from(s);
        state.histTopPreset = null;
        render(); return;
      }
      const htop = e.target.closest("[data-htop]");
      if (htop) {
        const n = Number(htop.dataset.htop);
        state.histTopPreset = n;
        state.histTeams = getSortedTeamsForHistory(state.histMetric).slice(0, n).map(t => t.code);
        render(); return;
      }
      const hseason = e.target.closest("[data-hseason]");
      if (hseason) {
        const sVal = hseason.dataset.hseason;
        const s = new Set(state.histSeasons);
        if (s.has(sVal)) s.delete(sVal); else s.add(sVal);
        state.histSeasons = Array.from(s);
        if (sVal !== BUNDLE.current_season && s.has(sVal)) state.histShowHistorical = true;
        state.histHoverIdx = null;
        state.histZoomMinTs = null;
        state.histZoomMaxTs = null;
        render(); return;
      }
      if (e.target.closest("#btn-h-all-seasons")) {
        state.histSeasons = [...HIST_SEASONS];
        state.histShowHistorical = true;
        state.histHoverIdx = null;
        state.histZoomMinTs = null;
        state.histZoomMaxTs = null;
        render(); return;
      }
      if (e.target.closest("#btn-h-clr-seasons")) {
        state.histSeasons = [];
        state.histHoverIdx = null;
        state.histZoomMinTs = null;
        state.histZoomMaxTs = null;
        render(); return;
      }
      if (e.target.closest("#btn-h-clr-hist")) {
        const histOnlySet = new Set(HIST_ONLY_TEAMS.map(t => t.code));
        state.histTeams = state.histTeams.filter(c => !histOnlySet.has(c));
        state.histHoverIdx = null;
        render(); return;
      }
      if (e.target.closest("#btn-h-hist-toggle")) {
        state.histShowHistorical = !state.histShowHistorical;
        render(); return;
      }
      if (e.target.closest("#btn-h-zin")) {
        const meta = window.__HIST_META;
        if (meta && meta.maxTs > meta.minTs) {
          const span = meta.maxTs - meta.minTs;
          const nextSpan = Math.max(state.histRange === "live" ? 3600000 : 7 * 86400000, span * 0.55);
          const mid = 0.5 * (meta.minTs + meta.maxTs);
          state.histZoomMinTs = Math.max(meta.fullMinTs, mid - nextSpan / 2);
          state.histZoomMaxTs = Math.min(meta.fullMaxTs, state.histZoomMinTs + nextSpan);
          state.histHoverIdx = null;
          render();
        }
        return;
      }
      if (e.target.closest("#btn-h-zout")) {
        const meta = window.__HIST_META;
        if (meta && meta.fullMaxTs > meta.fullMinTs) {
          const span = meta.maxTs - meta.minTs;
          const fullSpan = meta.fullMaxTs - meta.fullMinTs;
          const nextSpan = Math.min(fullSpan, span * 1.8);
          if (nextSpan >= fullSpan * 0.96) {
            state.histZoomMinTs = null;
            state.histZoomMaxTs = null;
          } else {
            const mid = 0.5 * (meta.minTs + meta.maxTs);
            let z0 = Math.max(meta.fullMinTs, mid - nextSpan / 2);
            let z1 = Math.min(meta.fullMaxTs, z0 + nextSpan);
            if (z1 >= meta.fullMaxTs) z0 = Math.max(meta.fullMinTs, z1 - nextSpan);
            state.histZoomMinTs = z0;
            state.histZoomMaxTs = z1;
          }
          state.histHoverIdx = null;
          render();
        }
        return;
      }
      if (e.target.closest("#btn-h-panl") || e.target.closest("#btn-h-panr")) {
        const meta = window.__HIST_META;
        if (meta && meta.fullMaxTs > meta.fullMinTs) {
          const dir = e.target.closest("#btn-h-panl") ? -1 : 1;
          const span = meta.maxTs - meta.minTs;
          const step = span * 0.30 * dir;
          let z0 = meta.minTs + step;
          let z1 = meta.maxTs + step;
          if (z0 < meta.fullMinTs) { z0 = meta.fullMinTs; z1 = Math.min(meta.fullMaxTs, z0 + span); }
          if (z1 > meta.fullMaxTs) { z1 = meta.fullMaxTs; z0 = Math.max(meta.fullMinTs, z1 - span); }
          state.histZoomMinTs = z0;
          state.histZoomMaxTs = z1;
          state.histHoverIdx = null;
          render();
        }
        return;
      }
      if (e.target.closest("#btn-h-zreset")) {
        state.histZoomMinTs = null;
        state.histZoomMaxTs = null;
        state.histHoverIdx = null;
        render(); return;
      }
      if (e.target.closest("#btn-h-all")) { state.histTopPreset = null; state.histTeams = TEAMS.map(t => t.code); render(); return; }
      if (e.target.closest("#btn-h-clr")) { state.histTopPreset = null; state.histTeams = []; render(); return; }

      const qGw = e.target.closest("[data-qgw]");
      if (qGw) {
        const targetGw = String(qGw.dataset.qgw);
        const sd = getSeasonData(state.selectedSeason);
        if (sd.gwList.includes(targetGw)) {
          state.selectedGw = targetGw;
          render();
        }
        return;
      }

      const qt = e.target.closest("[data-qteam]");
      if (qt) { state.quadSelected = qt.dataset.qteam; render(); return; }
    });

    function syncCalSliderUI(changedId) {
      const startEl = document.getElementById("rng-cal-start");
      const endEl = document.getElementById("rng-cal-end");
      const fillEl = document.getElementById("cal-range-fill");
      const valEl = document.getElementById("cal-range-val");
      if (!startEl || !endEl) return null;
      const minV = Number(startEl.min), maxV = Number(startEl.max);
      let s = Number(startEl.value), e = Number(endEl.value);
      if (s > e) {
        if (changedId === "rng-cal-start") { s = e; startEl.value = s; }
        else { e = s; endEl.value = e; }
      }
      const span = Math.max(1, maxV - minV);
      const l = ((s - minV) / span) * 100;
      const r = ((e - minV) / span) * 100;
      if (fillEl) {
        fillEl.style.left = `${l.toFixed(2)}%`;
        fillEl.style.width = `${Math.max(0, r - l).toFixed(2)}%`;
      }
      if (valEl) valEl.textContent = s === e ? `GW${s}` : `GW${s} – GW${e}`;
      startEl.style.zIndex = s >= maxV ? "4" : "3";
      endEl.style.zIndex = s >= maxV ? "3" : "4";
      return [s, e];
    }

    document.addEventListener("input", (e) => {
      if (e.target.id === "rng-cal-start" || e.target.id === "rng-cal-end") {
        syncCalSliderUI(e.target.id);
      }
    });

    document.addEventListener("change", (e) => {
      if (e.target.id === "sel-tab1-season") {
        switchSeason(e.target.value);
      } else if (e.target.id === "sel-tab1-gw") { state.selectedGw = String(e.target.value); render(); }
      else if (e.target.id === "rng-cal-start" || e.target.id === "rng-cal-end") {
        const pair = syncCalSliderUI(e.target.id);
        if (pair) {
          state.calStartGw = pair[0];
          state.calEndGw = pair[1];
          render();
        }
      }
    });

    document.addEventListener("mousedown", (e) => {
      const svg = e.target.closest("#hist-svg");
      const meta = window.__HIST_META;
      if (!svg || !meta || e.button !== 0) return;
      const rect = svg.getBoundingClientRect();
      const svgX = Math.max(meta.PL, Math.min(meta.W - meta.PR, ((e.clientX - rect.left) / rect.width) * meta.W));
      window.__HIST_BRUSH = { active: true, startX: svgX, curX: svgX };
    });

    document.addEventListener("mouseup", () => {
      const b = window.__HIST_BRUSH;
      const meta = window.__HIST_META;
      if (!b || !b.active) return;
      window.__HIST_BRUSH = null;
      const brushEl = document.getElementById("hist-brush");
      if (brushEl) brushEl.style.display = "none";
      if (!meta || Math.abs(b.curX - b.startX) < 14 || meta.fullMaxTs <= meta.fullMinTs) return;
      const x0 = Math.min(b.startX, b.curX);
      const x1 = Math.max(b.startX, b.curX);
      const plotW = meta.W - meta.PL - meta.PR;
      if (plotW <= 0) return;
      const f0 = Math.max(0, Math.min(1, (x0 - meta.PL) / plotW));
      const f1 = Math.max(0, Math.min(1, (x1 - meta.PL) / plotW));
      const t0 = meta.minTs + f0 * (meta.maxTs - meta.minTs);
      const t1 = meta.minTs + f1 * (meta.maxTs - meta.minTs);
      const minBrush = state.histRange === "live" ? 3600000 : 6 * 86400000;
      if (t1 - t0 >= minBrush) {
        state.histZoomMinTs = Math.max(meta.fullMinTs, t0);
        state.histZoomMaxTs = Math.min(meta.fullMaxTs, t1);
        state.histHoverIdx = null;
        render();
      }
    });

    document.addEventListener("dblclick", (e) => {
      if (e.target.closest("#hist-svg") && (state.histZoomMinTs != null || state.histZoomMaxTs != null)) {
        state.histZoomMinTs = null;
        state.histZoomMaxTs = null;
        state.histHoverIdx = null;
        render();
      }
    });

    document.addEventListener("mousemove", (e) => {
      const qNode = e.target.closest("#quad-svg [data-qteam]");
      const tip = document.getElementById("quad-tip");
      if (qNode && tip) {
        const t = (window.__QUAD_MAP && window.__QUAD_MAP[qNode.dataset.qteam]) || ALL_TEAM_MAP[qNode.dataset.qteam] || TEAM_MAP[qNode.dataset.qteam];
        const stage = tip.parentElement;
        if (t && stage) {
          tip.innerHTML = `
            <div class="quad-tip-head">${crestHTML(t.code, 18, 2)}<span>${t.name}</span></div>
            <div class="quad-tip-grid">
              <span style="color:var(--muted);">Attack</span><b>${t.att.toFixed(2)} <span style="color:var(--primary)">#${t.att_rank}</span></b>
              <span style="color:var(--muted);">Defence</span><b>${t.def.toFixed(2)} <span style="color:var(--primary)">#${t.def_rank}</span></b>
              <span style="color:var(--muted);">Overall</span><b>${t.overall >= 0 ? "+" : ""}${t.overall.toFixed(2)} <span style="color:var(--primary)">#${t.ovr_rank}</span></b>
            </div>
          `;
          tip.style.display = "block";
          const sr = stage.getBoundingClientRect();
          let lx = e.clientX - sr.left + 14;
          let ly = e.clientY - sr.top - 12;
          if (lx + tip.offsetWidth + 8 > sr.width) lx = Math.max(8, e.clientX - sr.left - tip.offsetWidth - 14);
          if (ly + tip.offsetHeight + 8 > sr.height) ly = Math.max(8, sr.height - tip.offsetHeight - 8);
          if (ly < 8) ly = 8;
          tip.style.left = `${lx}px`;
          tip.style.top = `${ly}px`;
        }
      } else if (tip && !e.target.closest("#quad-svg [data-qteam]")) {
        tip.style.display = "none";
      }

      const svg = e.target.closest("#hist-svg");
      const meta = window.__HIST_META;
      if (window.__HIST_BRUSH && window.__HIST_BRUSH.active && meta) {
        const sEl = document.getElementById("hist-svg");
        const bEl = document.getElementById("hist-brush");
        if (sEl && bEl) {
          const rect = sEl.getBoundingClientRect();
          const svgX = Math.max(meta.PL, Math.min(meta.W - meta.PR, ((e.clientX - rect.left) / rect.width) * meta.W));
          window.__HIST_BRUSH.curX = svgX;
          const x = Math.min(window.__HIST_BRUSH.startX, svgX);
          const w = Math.abs(svgX - window.__HIST_BRUSH.startX);
          bEl.setAttribute("x", x.toFixed(1));
          bEl.setAttribute("width", w.toFixed(1));
          bEl.style.display = w >= 4 ? "block" : "none";
        }
        return;
      }
      if (!svg || !meta || !meta.datesTs || meta.datesTs.length <= 1) {
        if (!svg && state.histHoverIdx !== null) {
          state.histHoverIdx = null;
          render();
        }
        return;
      }
      const rect = svg.getBoundingClientRect();
      const relX = (e.clientX - rect.left) / rect.width;
      const svgX = relX * meta.W;
      const frac = Math.max(0, Math.min(1, (svgX - meta.PL) / (meta.W - meta.PL - meta.PR)));
      const targetTs = meta.minTs + frac * (meta.maxTs - meta.minTs);
      let bestIdx = 0, bestDiff = Infinity;
      for (let i = 0; i < meta.datesTs.length; i++) {
        const d = Math.abs(meta.datesTs[i] - targetTs);
        if (d < bestDiff) { bestDiff = d; bestIdx = i; }
      }
      if (bestIdx !== state.histHoverIdx) {
        state.histHoverIdx = bestIdx;
        render();
      }
    });

    document.addEventListener("mouseleave", () => {
      const tip = document.getElementById("quad-tip");
      if (tip) tip.style.display = "none";
      if (state.histHoverIdx !== null) {
        state.histHoverIdx = null;
        render();
      }
    });

    const _handleTouchInspect = (e) => {
      const t0 = e.touches && e.touches[0];
      if (!t0) return;
      const qNode = e.target.closest("#quad-svg [data-qteam]");
      const tip = document.getElementById("quad-tip");
      if (qNode && tip) {
        const t = (window.__QUAD_MAP && window.__QUAD_MAP[qNode.dataset.qteam]) || ALL_TEAM_MAP[qNode.dataset.qteam] || TEAM_MAP[qNode.dataset.qteam];
        const stage = tip.parentElement;
        if (t && stage) {
          tip.innerHTML = `
            <div class="quad-tip-head">${crestHTML(t.code, 18, 2)}<span>${t.name}</span></div>
            <div class="quad-tip-grid">
              <span style="color:var(--muted);">Attack</span><b>${t.att.toFixed(2)} <span style="color:var(--primary)">#${t.att_rank}</span></b>
              <span style="color:var(--muted);">Defence</span><b>${t.def.toFixed(2)} <span style="color:var(--primary)">#${t.def_rank}</span></b>
              <span style="color:var(--muted);">Overall</span><b>${t.overall >= 0 ? "+" : ""}${t.overall.toFixed(2)} <span style="color:var(--primary)">#${t.ovr_rank}</span></b>
            </div>
          `;
          tip.style.display = "block";
          const sr = stage.getBoundingClientRect();
          let lx = t0.clientX - sr.left + 12;
          let ly = t0.clientY - sr.top - 18;
          if (lx + tip.offsetWidth + 8 > sr.width) lx = Math.max(8, sr.width - tip.offsetWidth - 8);
          if (ly + tip.offsetHeight + 8 > sr.height) ly = Math.max(8, sr.height - tip.offsetHeight - 8);
          if (ly < 8) ly = 8;
          tip.style.left = `${lx}px`;
          tip.style.top = `${ly}px`;
        }
        return;
      } else if (tip && !e.target.closest("#quad-svg")) {
        tip.style.display = "none";
      }
      const svg = e.target.closest("#hist-svg");
      const meta = window.__HIST_META;
      if (!svg || !meta || !meta.datesTs || meta.datesTs.length <= 1) return;
      const rect = svg.getBoundingClientRect();
      const svgX = ((t0.clientX - rect.left) / rect.width) * meta.W;
      const frac = Math.max(0, Math.min(1, (svgX - meta.PL) / (meta.W - meta.PL - meta.PR)));
      const targetTs = meta.minTs + frac * (meta.maxTs - meta.minTs);
      let bestIdx = 0, bestDiff = Infinity;
      for (let i = 0; i < meta.datesTs.length; i++) {
        const d = Math.abs(meta.datesTs[i] - targetTs);
        if (d < bestDiff) { bestDiff = d; bestIdx = i; }
      }
      if (bestIdx !== state.histHoverIdx) {
        state.histHoverIdx = bestIdx;
        render();
      }
    };
    document.addEventListener("touchstart", _handleTouchInspect, { passive: true });
    document.addEventListener("touchmove", _handleTouchInspect, { passive: true });

    let lastIsMob = window.innerWidth <= 640;
    window.addEventListener("resize", () => {
      const nowMob = window.innerWidth <= 640;
      if (nowMob !== lastIsMob) {
        lastIsMob = nowMob;
        const defSpan = nowMob ? 6 : 12;
        const cal = (getSeasonData(state.selectedSeason).calendar) || CALENDAR;
        state.calEndGw = Math.min(cal.max_gw || 38, state.calStartGw + defSpan - 1);
        if (state.activeTab === "calendar") { render(); return; }
      }
      updateFrameHeight();
    });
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

@st.cache_data(ttl=600, max_entries=4, show_spinner=False)
def _build_league_bundle_gz(
    league_name: str,
    div_key: str,
    fixtures_endpoint: str,
    fixtures_local_filename: str,
    store_key: str,
    cur_ver: str | None,
    snap_ver: str | None,
    historical_slug: str | None,
    fallback_fotmob_items: tuple[tuple[str, int], ...],
    color_override_items: tuple[tuple[str, tuple[str, str]], ...],
    colors_sig: tuple[str, int, int],
    user_tz_name: str,
) -> tuple[bytes, str, bool]:
    country = str(div_key).split("__")[0] if div_key else ""
    with _BUNDLE_BUILD_SEMAPHORE:
        df_raw, last_update_str = load_data(league_name, div_key, cache_ver=5, version_key=cur_ver)
        df_fixtures = load_fixtures_model(fixtures_endpoint, fixtures_local_filename, version_key=cur_ver)
        df_snapshots = load_ratings_snapshots(country, league_name, snap_ver)
        df_hist_cal = load_historical_calendar(historical_slug, cache_ver=6) if historical_slug else pd.DataFrame()
        fb_dict = dict(fallback_fotmob_items) if fallback_fotmob_items else None
        co_dict = dict(color_override_items) if color_override_items else None
        try:
            utz = ZoneInfo(user_tz_name)
        except Exception:
            utz = get_user_tz()
        bundle = build_bundle(
            df_raw,
            df_fixtures,
            last_update_str,
            league_name=league_name,
            store_key=store_key,
            fallback_fotmob_ids=fb_dict,
            color_overrides=co_dict,
            df_hist_cal=df_hist_cal,
            df_snapshots=df_snapshots,
            user_tz=utz,
        )
        is_empty = bool(df_raw.empty)
        bundle_json = json.dumps(bundle, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        gz_bytes = gzip.compress(bundle_json.encode("utf-8"), compresslevel=6)
        del df_raw, df_fixtures, df_snapshots, df_hist_cal, bundle, bundle_json
        _trim_memory()
    return gz_bytes, last_update_str, is_empty


def render_league_page(
    *,
    league_name: str,
    div_key: str,
    fixtures_endpoint: str,
    fixtures_local_filename: str,
    store_key: str,
    session_ver_key: str,
    fallback_fotmob_ids: dict[str, int] | None = None,
    color_overrides: dict[str, tuple[str, str]] | None = None,
    historical_slug: str | None = None,
) -> None:
    _inject_page_chrome_css()

    cur_ver = _fetch_league_strength_version(div_key, fixtures_endpoint)
    snap_ver = None
    if cur_ver:
        try:
            _vj = json.loads(cur_ver)
            snap_ver = _vj.get("ts_lm") or _vj.get("ts_etag") or _vj.get("div_scraped")
        except Exception:
            snap_ver = None
    user_tz_name = get_user_tz_name()
    colors_sig = _team_colors_file_sig()
    fb_items = tuple(sorted((str(k), int(v)) for k, v in (fallback_fotmob_ids or {}).items()))
    co_items = tuple(sorted((str(k), (str(v[0]), str(v[1]))) for k, v in (color_overrides or {}).items()))
    try:
        gz_bytes, last_update_str, is_empty = _build_league_bundle_gz(
            league_name=league_name,
            div_key=div_key,
            fixtures_endpoint=fixtures_endpoint,
            fixtures_local_filename=fixtures_local_filename,
            store_key=store_key,
            cur_ver=cur_ver,
            snap_ver=snap_ver,
            historical_slug=historical_slug,
            fallback_fotmob_items=fb_items,
            color_override_items=co_items,
            colors_sig=colors_sig,
            user_tz_name=user_tz_name,
        )
        render_data_health_banner(last_update_str, sla_minutes=240, label=f"{league_name} ratings", data_empty=is_empty)
    except Exception as e:
        render_api_error(f"{league_name} dashboard", e)
        st.stop()

    st.session_state[session_ver_key] = cur_ver

    bundle_json = gzip.decompress(gz_bytes).decode("utf-8")
    rendered_html = inject_tz_cookie_sync(HTML_TEMPLATE.replace("__BUNDLE_JSON__", bundle_json))
    components.html(rendered_html, height=900, scrolling=False)
    del bundle_json, rendered_html
    _trim_memory()

    @st.fragment(run_every=300)
    def _league_strength_auto_refresh():
        latest_ver = _fetch_league_strength_version(div_key, fixtures_endpoint)
        cur_ver = st.session_state.get(session_ver_key)
        if latest_ver and cur_ver and latest_ver != cur_ver:
            st.session_state[session_ver_key] = latest_ver
            st.rerun(scope="app")

    _league_strength_auto_refresh()
