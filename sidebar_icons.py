from urllib.parse import quote
import streamlit as st


def _svg_data_uri(svg: str) -> str:
    return f"url(\"data:image/svg+xml,{quote(svg, safe='')}\")"


def _png_data_uri(b64: str) -> str:
    return f'url("data:image/png;base64,{b64}")'


_PL_LIGHT_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAMAAABlApw1AAAAAXNSR0IArs4c6QAAAARnQU1BAACx"
    "jwv8YQUAAAMAUExURS4ALjcANzYANjoAOTcANzYANjgANy8ALzUANTkAOTYANjcANy4ARS8ALzcA"
    "NjcANjgANy8APzsAOzYANEUALjYANjcANzcANzYANjgANjsAOzMAPzkANjgANjYANjMAPEUARTUA"
    "NTsAMTUAPDcAP0QARD4AMjcAODYAOzkAOToAPEQAMzoAOjoATjYAOkQARDgAPDkAOTgAOEAAQDUA"
    "NTcAOzYANjkANzkAOTMAMzsAOzoANUIAODsANDgANzkAODoAODkAOTkAODkAODkAODkANjsAOzkA"
    "OTkAODkAODkAODkAODkAODkAOD0ALTwAQDoANToANTgAOD0ANDkAODoANTkAOE4AOjkAODoANTkA"
    "NToAOi8ALzMARDkANToANzkANUMANToANzUANTkANjoAN0QARDoAJzoANjkANzkANjcAOioAKioA"
    "Pz8AKjYASDkAOgAAAGYAZmYAmWYAzGYA/2YzAGYzM2YzZmYzmWYzzGYz/2ZmAGZmM2ZmZmZmmWZm"
    "zGZm/2aZAGaZM2aZZmaZmWaZzGaZ/2bMAGbMM2bMZmbMmWbMzGbM/2b/AGb/M2b/Zmb/mWb/zGb/"
    "/5kAAJkAM5kAZpkAmZkAzJkA/5kzAJkzM5kzZpkzmZkzzJkz/5lmAJlmM5lmZplmmZlmzJlm/5mZ"
    "AJmZM5mZZpmZmZmZzJmZ/5nMAJnMM5nMZpnMmZnMzJnM/5n/AJn/M5n/Zpn/mZn/zJn//8wAAMwA"
    "M8wAZswAmcwAzMwA/8wzAMwzM8wzZswzmcwzzMwz/8xmAMxmM8xmZsxmmcxmzMxm/8yZAMyZM8yZ"
    "ZsyZmcyZzMyZ/8zMAMzMM8zMZszMmczMzMzM/8z/AMz/M8z/Zsz/mcz/zMz///8AAP8AM/8AZv8A"
    "mf8AzP8A//8zAP8zM/8zZv8zmf8zzP8z//9mAP9mM/9mZv9mmf9mzP9m//+ZAP+ZM/+ZZv+Zmf+Z"
    "zP+Z///MAP/MM//MZv/Mmf/MzP/M////AP//M///Zv//mf//zP///4yBroAAAABydFJOUxawY/6L"
    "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"
)

_PL_DARK_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAMAAABlApw1AAAAAXNSR0IArs4c6QAAAARnQU1BAACx"
    "jwv8YQUAAAMAUExURejo6P39/f39/fz8/Pf39/39/fz8/P39/fPz8/39/f7+/v39/f7+/v39/f7+"
    "/vz8/P39/fT09P39/f7+/v39/f7+/v39/f39/fz8/P7+/v39/f39/f39/fz8/P7+/v7+/v7+/vDw"
    "8P7+/u7u7vb29gAAAAAAAAAAAAAAAAAAMwAAZgAAmQAAzAAA/wAzAAAzMwAzZgAzmQAzzAAz/wBm"
    "AABmMwBmZgBmmQBmzABm/wCZAACZMwCZZgCZmQCZzACZ/wDMAADMMwDMZgDMmQDMzADM/wD/AAD/"
    "MwD/ZgD/mQD/zAD//zMAADMAMzMAZjMAmTMAzDMA/zMzADMzMzMzZjMzmTMzzDMz/zNmADNmMzNm"
    "ZjNmmTNmzDNm/zOZADOZMzOZZjOZmTOZzDOZ/zPMADPMMzPMZjPMmTPMzDPM/zP/ADP/MzP/ZjP/"
    "mTP/zDP//2YAAGYAM2YAZmYAmWYAzGYA/2YzAGYzM2YzZmYzmWYzzGYz/2ZmAGZmM2ZmZmZmmWZm"
    "zGZm/2aZAGaZM2aZZmaZmWaZzGaZ/2bMAGbMM2bMZmbMmWbMzGbM/2b/AGb/M2b/Zmb/mWb/zGb/"
    "/5kAAJkAM5kAZpkAmZkAzJkA/5kzAJkzM5kzZpkzmZkzzJkz/5lmAJlmM5lmZplmmZlmzJlm/5mZ"
    "AJmZM5mZZpmZmZmZzJmZ/5nMAJnMM5nMZpnMmZnMzJnM/5n/AJn/M5n/Zpn/mZn/zJn//8wAAMwA"
    "M8wAZswAmcwAzMwA/8wzAMwzM8wzZswzmcwzzMwz/8xmAMxmM8xmZsxmmcxmzMxm/8yZAMyZM8yZ"
    "ZsyZmcyZzMyZ/8zMAMzMM8zMZszMmczMzMzM/8z/AMz/M8z/Zsz/mcz/zMz///8AAP8AM/8AZv8A"
    "mf8AzP8A//8zAP8zM/8zZv8zmf8zzP8z//9mAP9mM/9mZv9mmf9mzP9m//+ZAP+ZM/+ZZv+Zmf+Z"
    "zP+Z///MAP/MM//MZv/Mmf/MzP/M////AP//M///Zv//mf//zP///4DhGn0AAAAodFJOUxeyaelJ"
    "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"
    "QmCC"
)

_UEFA_LIGHT_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAMAAABlApw1AAAAAXNSR0IArs4c6QAAAARnQU1BAACx"
    "jwv8YQUAAAMAUExURS4uLjIyMi8vLzIyMjIyMikpKTIyMjMzMzY2Ni8vLy0tLTIyMjAwMDIyMjQ0"
    "NDIyMi0tLTIyMjIyMi4uLi8vLzIyMi4uLjIyMiwsLDIyMjIyMjIyMjIyMjIyMjo6OjIyMjc3NzIy"
    "MjAwMDMzMzIyMiYmJjIyMjU1NTIyMjc3NzIyMjIyMjIyMjg4OC4uLioqKgAAAAAzmQAzzAAz/wBm"
    "AABmMwBmZgBmmQBmzABm/wCZAACZMwCZZgCZmQCZzACZ/wDMAADMMwDMZgDMmQDMzADM/wD/AAD/"
    "MwD/ZgD/mQD/zAD//zMAADMAMzMAZjMAmTMAzDMA/zMzADMzMzMzZjMzmTMzzDMz/zNmADNmMzNm"
    "ZjNmmTNmzDNm/zOZADOZMzOZZjOZmTOZzDOZ/zPMADPMMzPMZjPMmTPMzDPM/zP/ADP/MzP/ZjP/"
    "mTP/zDP//2YAAGYAM2YAZmYAmWYAzGYA/2YzAGYzM2YzZmYzmWYzzGYz/2ZmAGZmM2ZmZmZmmWZm"
    "zGZm/2aZAGaZM2aZZmaZmWaZzGaZ/2bMAGbMM2bMZmbMmWbMzGbM/2b/AGb/M2b/Zmb/mWb/zGb/"
    "/5kAAJkAM5kAZpkAmZkAzJkA/5kzAJkzM5kzZpkzmZkzzJkz/5lmAJlmM5lmZplmmZlmzJlm/5mZ"
    "AJmZM5mZZpmZmZmZzJmZ/5nMAJnMM5nMZpnMmZnMzJnM/5n/AJn/M5n/Zpn/mZn/zJn//8wAAMwA"
    "M8wAZswAmcwAzMwA/8wzAMwzM8wzZswzmcwzzMwz/8xmAMxmM8xmZsxmmcxmzMxm/8yZAMyZM8yZ"
    "ZsyZmcyZzMyZ/8zMAMzMM8zMZszMmczMzMzM/8z/AMz/M8z/Zsz/mcz/zMz///8AAP8AM/8AZv8A"
    "mf8AzP8A//8zAP8zM/8zZv8zmf8zzP8z//9mAP9mM/9mZv9mmf9mzP9m//+ZAP+ZM/+ZZv+Zmf+Z"
    "zP+Z///MAP/MM//MZv/Mmf/MzP/M////AP//M///Zv//mf//zP///8ZMicEAAAAxdFJOUxazX+qL"
    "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"
    "zaeAv8v1+j8ol0m5e9YrtgAAAABJRU5ErkJggg=="
)

_UEFA_DARK_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAMAAAADACAMAAABlApw1AAAAAXNSR0IArs4c6QAAAARnQU1BAACx"
    "jwv8YQUAAAMAUExURefn5/39/f39/fz8/P39/fX19fz8/Pz8/P7+/v39/f39/f39/f7+/v39/ff3"
    "9/z8/P39/f7+/vDw8P39/f39/f39/f39/f7+/vz8/P39/f39/fz8/Pz8/P39/f7+/v7+/v7+/vT0"
    "9P7+/uzs7PLy8gAAAAAAAAAAAAAAAAAAMwAAZgAAmQAAzAAA/wAzAAAzMwAzZgAzmQAzzAAz/wBm"
    "AABmMwBmZgBmmQBmzABm/wCZAACZMwCZZgCZmQCZzACZ/wDMAADMMwDMZgDMmQDMzADM/wD/AAD/"
    "MwD/ZgD/mQD/zAD//zMAADMAMzMAZjMAmTMAzDMA/zMzADMzMzMzZjMzmTMzzDMz/zNmADNmMzNm"
    "ZjNmmTNmzDNm/zOZADOZMzOZZjOZmTOZzDOZ/zPMADPMMzPMZjPMmTPMzDPM/zP/ADP/MzP/ZjP/"
    "mTP/zDP//2YAAGYAM2YAZmYAmWYAzGYA/2YzAGYzM2YzZmYzmWYzzGYz/2ZmAGZmM2ZmZmZmmWZm"
    "zGZm/2aZAGaZM2aZZmaZmWaZzGaZ/2bMAGbMM2bMZmbMmWbMzGbM/2b/AGb/M2b/Zmb/mWb/zGb/"
    "/5kAAJkAM5kAZpkAmZkAzJkA/5kzAJkzM5kzZpkzmZkzzJkz/5lmAJlmM5lmZplmmZlmzJlm/5mZ"
    "AJmZM5mZZpmZmZmZzJmZ/5nMAJnMM5nMZpnMmZnMzJnM/5n/AJn/M5n/Zpn/mZn/zJn//8wAAMwA"
    "M8wAZswAmcwAzMwA/8wzAMwzM8wzZswzmcwzzMwz/8xmAMxmM8xmZsxmmcxmzMxm/8yZAMyZM8yZ"
    "ZsyZmcyZzMyZ/8zMAMzMM8zMZszMmczMzMzM/8z/AMz/M8z/Zsz/mcz/zMz///8AAP8AM/8AZv8A"
    "mf8AzP8A//8zAP8zM/8zZv8zmf8zzP8z//9mAP9mM/9mZv9mmf9mzP9m//+ZAP+ZM/+ZZv+Zmf+Z"
    "zP+Z///MAP/MM//MZv/Mmf/MzP/M////AP//M///Zv//mf//zP////+AC4AAAAAodFJOUxazYeuK"
    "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"
)

_FLAG_ICONS = {
    # England flag (St George's Cross)
    "eng": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<rect x="10" y="0" width="4" height="18" fill="#ce1124"/>'
        '<rect x="0" y="7" width="24" height="4" fill="#ce1124"/>'
        '</svg>'
    ),
    # Spain flag
    "esp": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="4.5" y="0" fill="#aa151b"/>'
        '<rect width="24" height="9" y="4.5" fill="#f1bf00"/>'
        '<rect width="24" height="4.5" y="13.5" fill="#aa151b"/>'
        '<rect x="5.2" y="6.8" width="2.8" height="4.2" rx="0.8" fill="#aa151b"/>'
        '<circle cx="6.6" cy="6.4" r="1" fill="#c88a00"/>'
        '</svg>'
    ),
    # Italy flag
    "ita": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#009246"/>'
        '<rect width="8" height="18" x="8" fill="#ffffff"/>'
        '<rect width="8" height="18" x="16" fill="#ce2b37"/>'
        '</svg>'
    ),
    # Germany flag
    "ger": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#111111"/>'
        '<rect width="24" height="6" y="6" fill="#dd0000"/>'
        '<rect width="24" height="6" y="12" fill="#ffce00"/>'
        '</svg>'
    ),
}

_PAGE_ICONS = [
    ("FPL_xGI_Rating_Graph", "pl"),
    ("FPL_Attacking_Stats", "pl"),
    ("FPL_Defensive_Stats", "pl"),
    ("FPL_GK_Stats", "pl"),
    ("FPL_Players_Form", "pl"),
    ("FPL_Price_Changes", "pl"),
    ("UCL_Main_Info", "uefa"),
    ("UEFA_Predictor", "uefa"),
    ("UCL_Attacking_Stats", "uefa"),
    ("UCL_Defensive_Stats", "uefa"),
    ("UCL_GK_Stats", "uefa"),
    ("UCL_Players_Form", "uefa"),
    ("Premier_League", "eng"),
    ("Championship", "eng"),
    ("League_One", "eng"),
    ("LaLiga", "esp"),
    ("LaLiga2", "esp"),
    ("Serie_A", "ita"),
    ("Serie_B", "ita"),
    ("Bundesliga", "ger"),
    ("Bundesliga_2", "ger"),
]

_PL_FIRST_SELECTORS = (
    '[data-testid="stSidebarNavItems"] > li:first-child a[data-testid="stSidebarNavLink"]::before,'
    'a[data-testid="stSidebarNavLink"][href$="/FPL_Main_Info"]::before,'
    'a[data-testid="stSidebarNavLink"][href="/"]::before'
)


def _slug_selectors(slug: str) -> str:
    return (
        f'a[data-testid="stSidebarNavLink"][href$="/{slug}"]::before,'
        f'a[data-testid="stSidebarNavLink"][href*="/{slug}?"]::before,'
        f'a[data-testid="stSidebarNavLink"][href*="/{slug}#"]::before'
    )


def _build_css(theme: str = "auto") -> str:
    pl_uri = _png_data_uri(_PL_DARK_B64 if theme == "dark" else _PL_LIGHT_B64)
    uefa_uri = _png_data_uri(_UEFA_DARK_B64 if theme == "dark" else _UEFA_LIGHT_B64)
    tournament_uris = {"pl": pl_uri, "uefa": uefa_uri}

    emblem_style = (
        "height: 18px; border-radius: 0; box-shadow: none; background-size: contain;"
    )

    rules = [
        'a[data-testid="stSidebarNavLink"] { display: flex !important; align-items: center !important; }',
        (
            'a[data-testid="stSidebarNavLink"]::before {'
            ' content: ""; display: inline-block; width: 18px; height: 13.5px; min-width: 18px;'
            ' border-radius: 2.5px; margin-right: 7px; background-size: cover;'
            ' background-position: center; background-repeat: no-repeat;'
            ' box-shadow: 0 0 0 0.6px rgba(128, 128, 128, 0.35); flex-shrink: 0; }'
        ),
        f"{_PL_FIRST_SELECTORS} {{ {emblem_style} background-image: {pl_uri}; }}",
    ]

    dark_overrides = [f"{_PL_FIRST_SELECTORS} {{ background-image: {_png_data_uri(_PL_DARK_B64)}; }}"]

    for slug, icon_key in _PAGE_ICONS:
        selectors = _slug_selectors(slug)
        if icon_key in tournament_uris:
            uri = tournament_uris[icon_key]
            rules.append(f"{selectors} {{ {emblem_style} background-image: {uri}; }}")
            dark_b64 = _PL_DARK_B64 if icon_key == "pl" else _UEFA_DARK_B64
            dark_overrides.append(f"{selectors} {{ background-image: {_png_data_uri(dark_b64)}; }}")
        else:
            uri = _FLAG_ICONS[icon_key]
            rules.append(f"{selectors} {{ background-image: {uri}; }}")

    if theme == "auto":
        rules.append(
            "@media (prefers-color-scheme: dark) {\n  "
            + "\n  ".join(dark_overrides)
            + "\n}"
        )

    return "<style>\n" + "\n".join(rules) + "\n</style>"


_SIDEBAR_ICONS_CSS_LIGHT = _build_css("light")
_SIDEBAR_ICONS_CSS_DARK = _build_css("dark")
_SIDEBAR_ICONS_CSS_AUTO = _build_css("auto")
_SIDEBAR_ICONS_CSS = _SIDEBAR_ICONS_CSS_AUTO


def _detect_theme() -> str:
    try:
        if hasattr(st, "context") and hasattr(st.context, "theme"):
            t_obj = st.context.theme
            t_val = None
            if isinstance(t_obj, dict):
                t_val = t_obj.get("type") or t_obj.get("base")
            elif hasattr(t_obj, "type") and t_obj.type:
                t_val = t_obj.type
            elif hasattr(t_obj, "base") and t_obj.base:
                t_val = t_obj.base
            if t_val:
                norm = str(t_val).strip().lower()
                if norm in ("light", "dark"):
                    return norm
    except Exception:
        pass
    return "auto"


def inject_sidebar_icons() -> None:
    """Inject cross-platform official tournament logos and country flags into the Streamlit sidebar."""
    theme = _detect_theme()
    if theme == "dark":
        css = _SIDEBAR_ICONS_CSS_DARK
    elif theme == "light":
        css = _SIDEBAR_ICONS_CSS_LIGHT
    else:
        css = _SIDEBAR_ICONS_CSS_AUTO
    st.html(css)
