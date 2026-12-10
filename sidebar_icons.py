from urllib.parse import quote
import streamlit as st


def _svg_data_uri(svg: str) -> str:
    return f"url(\"data:image/svg+xml,{quote(svg, safe='')}\")"


_ICONS = {
    # Premier League badge (deep purple + crown emblem)
    "pl": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" rx="3" fill="#38003c"/>'
        '<path d="M5.5 13.2h13l1.2-6.2-4 2.7L12 4.3 8.3 9.7l-4-2.7 1.2 6.2z" fill="#ffffff"/>'
        '<circle cx="12" cy="3.6" r="1.1" fill="#00ff85"/>'
        '</svg>'
    ),
    # UEFA badge (deep navy + star ring)
    "uefa": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" rx="3" fill="#00205b"/>'
        '<circle cx="12" cy="9" r="5.6" fill="none" stroke="#ffffff" stroke-width="0.9" stroke-opacity="0.35"/>'
        '<circle cx="12" cy="3.4" r="1.15" fill="#ffffff"/>'
        '<circle cx="15.9" cy="5.1" r="1.15" fill="#ffffff"/>'
        '<circle cx="17.6" cy="9" r="1.15" fill="#ffffff"/>'
        '<circle cx="15.9" cy="12.9" r="1.15" fill="#ffffff"/>'
        '<circle cx="12" cy="14.6" r="1.15" fill="#ffffff"/>'
        '<circle cx="8.1" cy="12.9" r="1.15" fill="#ffffff"/>'
        '<circle cx="6.4" cy="9" r="1.15" fill="#ffffff"/>'
        '<circle cx="8.1" cy="5.1" r="1.15" fill="#ffffff"/>'
        '</svg>'
    ),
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


def _build_css() -> str:
    rules = [
        'a[data-testid="stSidebarNavLink"] { display: flex !important; align-items: center !important; }',
        (
            'a[data-testid="stSidebarNavLink"]::before {'
            ' content: ""; display: inline-block; width: 18px; height: 13.5px; min-width: 18px;'
            ' border-radius: 2.5px; margin-right: 7px; background-size: cover;'
            ' background-position: center; background-repeat: no-repeat;'
            ' box-shadow: 0 0 0 0.6px rgba(128, 128, 128, 0.35); flex-shrink: 0; }'
        ),
        (
            '[data-testid="stSidebarNavItems"] > li:first-child a[data-testid="stSidebarNavLink"]::before,'
            'a[data-testid="stSidebarNavLink"][href$="/FPL_Main_Info"]::before,'
            'a[data-testid="stSidebarNavLink"][href="/"]::before'
            f' {{ background-image: {_ICONS["pl"]}; }}'
        ),
    ]
    for slug, icon_key in _PAGE_ICONS:
        uri = _ICONS[icon_key]
        rules.append(
            f'a[data-testid="stSidebarNavLink"][href$="/{slug}"]::before,'
            f'a[data-testid="stSidebarNavLink"][href*="/{slug}?"]::before,'
            f'a[data-testid="stSidebarNavLink"][href*="/{slug}#"]::before'
            f' {{ background-image: {uri}; }}'
        )
    return "<style>\n" + "\n".join(rules) + "\n</style>"


_SIDEBAR_ICONS_CSS = _build_css()


def inject_sidebar_icons() -> None:
    """Inject cross-platform SVG tournament and country flags into the Streamlit sidebar."""
    st.html(_SIDEBAR_ICONS_CSS)
