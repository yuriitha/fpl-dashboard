"""Shared Premier League club metadata, color overrides, and API constants for FPL pages."""

from __future__ import annotations

import io
import json
import math
import os
from urllib.parse import unquote as _url_unquote
from zoneinfo import ZoneInfo

KYIV_TZ = ZoneInfo("Europe/Kyiv")

import pandas as pd
import requests
import streamlit as st

COOKIE_FPL_TEAM_ID = "fpl_dash_team_id"
COOKIE_FPL_LEAGUE_ID = "fpl_dash_league_id"
COOKIE_FPL_RIVAL_ID = "fpl_dash_rival_id"
COOKIE_UCL_GUID = "fpl_dash_ucl_guid"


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


def inject_cookie_sync(html_str: str, cookies: dict[str, str]) -> str:
    if not cookies:
        return html_str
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


def api_get(path_or_url: str, **kwargs) -> requests.Response:
    url = _resolve_api_url(path_or_url)
    hdrs = api_headers(kwargs.pop("headers", None))
    return requests.get(url, headers=hdrs, **kwargs)


def api_head(path_or_url: str, **kwargs) -> requests.Response:
    url = _resolve_api_url(path_or_url)
    hdrs = api_headers(kwargs.pop("headers", None))
    return requests.head(url, headers=hdrs, **kwargs)


def api_read_parquet(
    path_or_url: str,
    columns: list[str] | None = None,
    timeout: int = 25,
) -> pd.DataFrame:
    url = _resolve_api_url(path_or_url)
    r = requests.get(url, headers=api_headers(), timeout=timeout)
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
