"""Shared Premier League club metadata, color overrides, and API constants for FPL pages."""

from __future__ import annotations

import io
import json
import logging
import math
import os
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone, tzinfo
from http.cookiejar import DefaultCookiePolicy
from typing import Any, Callable
from urllib.parse import unquote as _url_unquote
from zoneinfo import ZoneInfo

KYIV_TZ = ZoneInfo("Europe/Kyiv")

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
import streamlit as st

COOKIE_FPL_TEAM_ID = "fpl_dash_team_id"
COOKIE_FPL_LEAGUE_ID = "fpl_dash_league_id"
COOKIE_FPL_RIVAL_ID = "fpl_dash_rival_id"
COOKIE_UCL_GUID = "fpl_dash_ucl_guid"
COOKIE_USER_TZ = "fpl_dash_tz"


def _normalize_tz_label(raw_label: str | None) -> str:
    lbl = str(raw_label or "").strip()
    if not lbl:
        return "EET"
    if lbl.startswith("GMT+") or lbl.startswith("GMT-"):
        return "UTC" + lbl[3:]
    return lbl


def get_user_tz() -> tzinfo:
    """Detect user's browser timezone safely via st.context, cookie, offset, or Kyiv fallback."""
    try:
        tz_name = getattr(st.context, "timezone", None)
        if tz_name and str(tz_name).strip():
            return ZoneInfo(str(tz_name).strip())
    except Exception:
        pass
    try:
        cookie_tz = get_cookie_val(COOKIE_USER_TZ)
        if cookie_tz:
            return ZoneInfo(cookie_tz)
    except Exception:
        pass
    try:
        off = getattr(st.context, "timezone_offset", None)
        if isinstance(off, (int, float)) and -840 <= int(off) <= 840:
            return timezone(timedelta(minutes=-int(off)))
    except Exception:
        pass
    return KYIV_TZ


def get_user_tz_name(user_tz: tzinfo | None = None) -> str:
    tz = user_tz or get_user_tz()
    key = getattr(tz, "key", None)
    if key:
        return str(key)
    try:
        return _normalize_tz_label(datetime.now(tz).tzname())
    except Exception:
        return "Europe/Kyiv"


def get_user_tz_label(user_tz: tzinfo | None = None, ref_dt: datetime | pd.Timestamp | None = None) -> str:
    tz = user_tz or get_user_tz()
    try:
        if ref_dt is not None:
            dt = ref_dt
            if getattr(dt, "tzinfo", None) is None:
                dt = dt.replace(tzinfo=tz) if isinstance(dt, datetime) and not isinstance(dt, pd.Timestamp) else dt.tz_localize(tz)
            else:
                dt = dt.astimezone(tz) if isinstance(dt, datetime) and not isinstance(dt, pd.Timestamp) else dt.tz_convert(tz)
            return _normalize_tz_label(dt.tzname())
        return _normalize_tz_label(datetime.now(tz).tzname())
    except Exception:
        return "EET"


def to_user_tz(raw_ts, source_tz: tzinfo = KYIV_TZ, user_tz: tzinfo | None = None) -> pd.Timestamp | None:
    if raw_ts is None or str(raw_ts).strip() == "":
        return None
    target_tz = user_tz or get_user_tz()
    try:
        dt = pd.to_datetime(raw_ts, errors="coerce")
        if pd.isna(dt):
            return None
        if dt.tzinfo is not None:
            return dt.tz_convert(target_tz)
        return dt.tz_localize(source_tz, nonexistent="shift_forward", ambiguous="NaT").tz_convert(target_tz)
    except Exception:
        return None


def format_ts_user(
    raw_ts,
    fmt: str = "%a, %d %b %H:%M",
    source_tz: tzinfo = KYIV_TZ,
    round_5min: bool = False,
    include_tz: bool = False,
    strip_day_zero: bool = False,
    user_tz: tzinfo | None = None,
) -> str:
    target_tz = user_tz or get_user_tz()
    dt = to_user_tz(raw_ts, source_tz=source_tz, user_tz=target_tz)
    if dt is None or pd.isna(dt):
        return ""
    if round_5min:
        add_min = (5 - (dt.minute % 5)) % 5
        dt = dt.replace(second=0, microsecond=0) + pd.Timedelta(minutes=add_min)
    if strip_day_zero:
        out = f"{dt.strftime('%a')}, {dt.day} {dt.strftime('%b %H:%M')}"
    else:
        out = dt.strftime(fmt)
    if include_tz:
        out = f"{out} {get_user_tz_label(target_tz, dt)}"
    return out


def shift_iso_labels_to_user_tz(
    labels: list[str],
    out_fmt: str = "%Y-%m-%dT%H:%M",
    source_tz: tzinfo = KYIV_TZ,
    user_tz: tzinfo | None = None,
) -> list[str]:
    if not labels:
        return []
    target_tz = user_tz or get_user_tz()
    try:
        s = pd.to_datetime(labels, errors="coerce")
        if getattr(s, "tz", None) is None:
            s = s.tz_localize(source_tz, nonexistent="shift_forward", ambiguous="NaT")
        s = s.tz_convert(target_tz)
        out = []
        for orig, dt in zip(labels, s):
            out.append(dt.strftime(out_fmt) if pd.notna(dt) else str(orig))
        return out
    except Exception:
        return list(labels)


def parse_ts_kyiv(raw_ts) -> pd.Timestamp | None:
    if raw_ts is None or str(raw_ts).strip() == "":
        return None
    try:
        dt = pd.to_datetime(raw_ts, errors="coerce")
        if pd.isna(dt):
            return None
        if dt.tzinfo is not None:
            return dt.tz_convert(KYIV_TZ)
        return dt.tz_localize(KYIV_TZ, nonexistent="shift_forward", ambiguous="NaT")
    except Exception:
        return None


def format_updated_ts_kyiv(raw_ts, fmt: str = "%a, %d %b %H:%M") -> str:
    dt = parse_ts_kyiv(raw_ts)
    if dt is None or pd.isna(dt):
        return ""
    return dt.strftime(fmt)


def get_cookie_val(name: str) -> str:
    try:
        raw = st.context.cookies.get(name, "")
        if raw is None:
            return ""
        return _url_unquote(str(raw)).strip()
    except Exception:
        return ""


def get_cookie_int_str(name: str) -> str:
    val = get_cookie_val(name)
    if val.isdigit() and int(val) > 0:
        return str(int(val))
    return ""


_TZ_SYNC_JS = (
    "try{const _tz=Intl.DateTimeFormat().resolvedOptions().timeZone;"
    "if(_tz){"
    "const _t=encodeURIComponent('" + COOKIE_USER_TZ + "')+'='+encodeURIComponent(_tz);"
    "if(!(doc.cookie||'').split('; ').includes(_t)){"
    "doc.cookie=_t+'; max-age=31536000; path=/; SameSite=Lax'+sec;"
    "}"
    "}}catch(_){}"
)


def inject_tz_cookie_sync(html_str: str) -> str:
    snippet = (
        "<script>(function(){"
        "const targets=[];"
        "try{if(window.parent&&window.parent.document)targets.push(window.parent.document);}catch(_){}"
        "try{if(window.top&&window.top.document&&!targets.includes(window.top.document))targets.push(window.top.document);}catch(_){}"
        "if(!targets.length)targets.push(document);"
        "for(const doc of targets){"
        "try{const sec=(doc.location&&doc.location.protocol==='https:')?'; Secure':'';"
        + _TZ_SYNC_JS +
        "}catch(_){}"
        "}"
        "})();</script>"
    )
    idx = html_str.lower().rfind("</body>")
    if idx != -1:
        return html_str[:idx] + snippet + html_str[idx:]
    return html_str + snippet


def inject_cookie_sync(html_str: str, cookies: dict[str, str]) -> str:
    if not cookies:
        return inject_tz_cookie_sync(html_str)
    clean_map = {
        str(k): (str(v).strip() if v is not None else "")
        for k, v in cookies.items()
    }
    payload = json.dumps(clean_map, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    snippet = (
        "<script>(function(){"
        "const data=" + payload + ";"
        "const targets=[];"
        "try{if(window.parent&&window.parent.document)targets.push(window.parent.document);}catch(_){}"
        "try{if(window.top&&window.top.document&&!targets.includes(window.top.document))targets.push(window.top.document);}catch(_){}"
        "if(!targets.length)targets.push(document);"
        "for(const doc of targets){"
        "try{"
        "const sec=(doc.location&&doc.location.protocol==='https:')?'; Secure':'';"
        "for(const [k,v] of Object.entries(data)){"
        "if(v){doc.cookie=encodeURIComponent(k)+'='+encodeURIComponent(v)+'; max-age=31536000; path=/; SameSite=Lax'+sec;}"
        "else{doc.cookie=encodeURIComponent(k)+'=; max-age=0; path=/; SameSite=Lax'+sec;}"
        "}"
        + _TZ_SYNC_JS +
        "}catch(_){}"
        "}"
        "})();</script>"
    )
    idx = html_str.lower().rfind("</body>")
    if idx != -1:
        return html_str[:idx] + snippet + html_str[idx:]
    return html_str + snippet


_LEGACY_API_BASE = "http://198.244.151.163:8000"


def _read_secret(name: str, default: str = "") -> str:
    val = os.getenv(name, "").strip()
    if val:
        return val
    try:
        sv = st.secrets.get(name, "")
        if sv is not None:
            sv_s = str(sv).strip()
            if sv_s:
                return sv_s
    except Exception:
        pass
    return default


def get_api_base() -> str:
    return _read_secret("FANTASY_API_BASE", _LEGACY_API_BASE).rstrip("/")


def get_api_key() -> str:
    return _read_secret("FANTASY_API_KEY", "")


API_BASE = get_api_base()
API_KEY = get_api_key()
_ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
LOCAL_STREAMLIT_DIR = "/opt/streamlit"


def _resolve_api_url(path_or_url: str) -> str:
    base = get_api_base()
    if path_or_url.startswith(_LEGACY_API_BASE):
        return f"{base}{path_or_url[len(_LEGACY_API_BASE):]}"
    if path_or_url.startswith(("http://", "https://")):
        return path_or_url
    return f"{base}/{path_or_url.lstrip('/')}"


def api_headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    hdrs: dict[str, str] = {}
    key = get_api_key()
    if key:
        hdrs["X-API-Key"] = key
    if extra:
        hdrs.update(extra)
    return hdrs


@st.cache_resource
def _get_http_session() -> requests.Session:
    sess = requests.Session()
    sess.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
    adapter = HTTPAdapter(pool_connections=16, pool_maxsize=32)
    sess.mount("https://", adapter)
    sess.mount("http://", adapter)
    return sess


def _release_pyarrow_memory() -> None:
    try:
        import pyarrow as pa
        pa.default_memory_pool().release_unused()
    except Exception:
        pass


@st.cache_resource
def _get_shared_executor() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(max_workers=2)


def run_parallel(
    tasks: dict[str, Callable[[], Any]],
    max_workers: int = 2,
) -> dict[str, Any]:
    if not tasks:
        return {}
    if len(tasks) == 1:
        k, fn = next(iter(tasks.items()))
        return {k: fn()}
    # Warm secrets, API constants, and HTTP session on the main thread
    get_api_base()
    get_api_key()
    _get_http_session()
    try:
        from streamlit.runtime.scriptrunner import add_script_run_ctx, get_script_run_ctx
        ctx = get_script_run_ctx()
    except Exception:
        add_script_run_ctx = None
        ctx = None

    def _wrap(fn: Callable[[], Any]) -> Callable[[], Any]:
        def _runner() -> Any:
            if ctx is not None and add_script_run_ctx is not None:
                try:
                    add_script_run_ctx(threading.current_thread(), ctx)
                except Exception:
                    pass
            return fn()
        return _runner

    pool = _get_shared_executor()
    futures = {k: pool.submit(_wrap(fn)) for k, fn in tasks.items()}
    return {k: fut.result() for k, fut in futures.items()}


def api_get(path_or_url: str, **kwargs) -> requests.Response:
    url = _resolve_api_url(path_or_url)
    hdrs = api_headers(kwargs.pop("headers", None))
    return _get_http_session().get(url, headers=hdrs, **kwargs)


def api_head(path_or_url: str, **kwargs) -> requests.Response:
    url = _resolve_api_url(path_or_url)
    hdrs = api_headers(kwargs.pop("headers", None))
    return _get_http_session().head(url, headers=hdrs, **kwargs)


def api_read_parquet(
    path_or_url: str,
    columns: list[str] | None = None,
    timeout: int = 25,
) -> pd.DataFrame:
    url = _resolve_api_url(path_or_url)
    r = _get_http_session().get(url, headers=api_headers(), timeout=timeout)
    bio = None
    try:
        r.raise_for_status()
        bio = io.BytesIO(r.content)
        if columns is not None:
            try:
                return pd.read_parquet(bio, columns=columns)
            except Exception:
                bio.seek(0)
                df = pd.read_parquet(bio)
                keep = [c for c in columns if c in df.columns]
                return df[keep].copy() if keep else df
        return pd.read_parquet(bio)
    finally:
        if bio is not None:
            try:
                bio.close()
            except Exception:
                pass
        r.close()
        del r, bio
        _release_pyarrow_memory()


_LOCAL_STREAMLIT_DIR = "/opt/streamlit"


@st.cache_data(ttl=120, max_entries=1)
def load_shared_fpl_metadata() -> dict:
    try:
        r = api_get(f"{API_BASE}/fpl_metadata", timeout=8)
        if r.ok:
            return r.json()
    except Exception:
        pass
    local_p = os.path.join(_LOCAL_STREAMLIT_DIR, "fpl_metadata.json")
    if os.path.exists(local_p):
        try:
            with open(local_p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


@st.cache_data(ttl=180, max_entries=1)
def load_shared_fpl_players_df() -> pd.DataFrame:
    try:
        return api_read_parquet(f"{API_BASE}/fpl_players")
    except Exception:
        local_p = os.path.join(_LOCAL_STREAMLIT_DIR, "fpl_players.parquet")
        if os.path.exists(local_p):
            return pd.read_parquet(local_p)
        raise


@st.cache_data(ttl=180, max_entries=1)
def load_shared_ucl_metadata() -> dict:
    try:
        r = api_get(f"{API_BASE}/ucl_metadata", timeout=8)
        if r.ok:
            return r.json()
    except Exception:
        pass
    local_p = os.path.join(_LOCAL_STREAMLIT_DIR, "ucl_metadata.json")
    if os.path.exists(local_p):
        try:
            with open(local_p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


@st.cache_data(ttl=180, max_entries=1)
def load_shared_ucl_players_df() -> pd.DataFrame:
    try:
        return api_read_parquet(f"{API_BASE}/ucl_players")
    except Exception:
        local_p = os.path.join(_LOCAL_STREAMLIT_DIR, "ucl_players.parquet")
        if os.path.exists(local_p):
            return pd.read_parquet(local_p)
        raise


def render_data_health_banner(
    raw_ts,
    sla_minutes: int = 45,
    label: str = "Data",
    data_empty: bool = False,
) -> None:
    if data_empty:
        st.warning(f"⚠️ {label} is currently empty from the API — reload the page in 30–60s.")
        return
    if not raw_ts or str(raw_ts).strip() in ("", "Recent", "Unknown", "None"):
        return
    dt = to_user_tz(raw_ts)
    if dt is None or pd.isna(dt):
        return
    try:
        age_min = (pd.Timestamp.now(tz=get_user_tz()) - dt).total_seconds() / 60.0
    except Exception:
        return
    if age_min > sla_minutes:
        st.warning(
            f"⚠️ {label} is {int(age_min)} min old "
            f"(last sync {format_ts_user(raw_ts, include_tz=True)}) — "
            f"showing cached snapshot while next refresh runs."
        )


def render_api_error(label: str, exc: Exception) -> None:
    """Log raw exception server-side and display a clean, non-leaking UI message."""
    logging.getLogger("dashboard").error("%s load error: %s", label, exc)
    st.error(f"⚠️ {label} is temporarily unreachable. Cached data is unavailable — reload the page in 30–60s.")


PL_FOTMOB_IDS: dict[str, int] = {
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

PL_COLOR_OVERRIDES: dict[str, tuple[str, str]] = {
    "CHE": ("#051495", "#2563eb"),
    "AVL": ("#7D1142", "#c43c76"),
    "CRY": ("#0055A5", "#1d7be0"),
    "IPS": ("#0333A0", "#2974e6"),
}

PL_COLOR_OVERRIDES_EXT: dict[str, tuple[str, str]] = {
    "COV": ("#2b82c9", "#6bb5ea"),
    "HUL": ("#c76f00", "#fd9416"),
    "MCI": ("#2e7db8", "#76b4e5"),
    "LIV": ("#911712", "#e02424"),
    **PL_COLOR_OVERRIDES,
}


def _safe_str(val, default: str = "") -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return default
    s = str(val).strip()
    return default if s.lower() in ("none", "nan", "nat") else s


@st.cache_data(ttl=86400, max_entries=2)
def load_team_meta(extended_colors: bool = False) -> dict[str, dict]:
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
                for r in df_c.to_dict("records"):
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

    overrides = PL_COLOR_OVERRIDES_EXT if extended_colors else PL_COLOR_OVERRIDES
    for code, fid in PL_FOTMOB_IDS.items():
        name, cl, cd = color_rows.get(code, (code, "#0284c7", "#38bdf8"))
        if code in overrides:
            cl, cd = overrides[code]
        by_code[code] = {
            "code": code,
            "name": name,
            "color_light": cl,
            "color_dark": cd,
            "logo": f"https://images.fotmob.com/image_resources/logo/teamlogo/{fid}.png",
        }
    return by_code
