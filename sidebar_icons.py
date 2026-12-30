import importlib
import os
import sys
from urllib.parse import quote
import streamlit as st


def _svg_data_uri(svg: str) -> str:
    return f"url(\"data:image/svg+xml,{quote(svg, safe='')}\")"


def _png_data_uri(b64: str) -> str:
    return f'url("data:image/png;base64,{b64}")'


_PL_MASK_B64 = (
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

_UEFA_MASK_B64 = (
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
    # France flag
    "fra": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#002395"/>'
        '<rect width="8" height="18" x="8" fill="#ffffff"/>'
        '<rect width="8" height="18" x="16" fill="#ed2939"/>'
        '</svg>'
    ),
    # Portugal flag
    "por": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="9.6" height="18" x="0" fill="#006600"/>'
        '<rect width="14.4" height="18" x="9.6" fill="#ff0000"/>'
        '<circle cx="9.6" cy="9" r="3.4" fill="#ffcc00"/>'
        '<rect x="8.1" y="7.1" width="3" height="3.6" rx="0.8" fill="#ffffff" stroke="#d91023" stroke-width="0.9"/>'
        '</svg>'
    ),
    # Belgium flag
    "bel": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#111111"/>'
        '<rect width="8" height="18" x="8" fill="#fdda24"/>'
        '<rect width="8" height="18" x="16" fill="#ef3340"/>'
        '</svg>'
    ),
    # Netherlands flag
    "ned": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ae1c28"/>'
        '<rect width="24" height="6" y="6" fill="#ffffff"/>'
        '<rect width="24" height="6" y="12" fill="#21468b"/>'
        '</svg>'
    ),
    # Turkey flag
    "tur": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#e30a17"/>'
        '<circle cx="9.2" cy="9" r="4.5" fill="#ffffff"/>'
        '<circle cx="10.4" cy="9" r="3.6" fill="#e30a17"/>'
        '<polygon points="15.2,9 17.1,9.6 15.9,8 15.9,10 17.1,8.4" fill="#ffffff"/>'
        '</svg>'
    ),
    # Greece flag
    "gre": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#0d5eaf"/>'
        '<rect y="2" width="24" height="2" fill="#ffffff"/>'
        '<rect y="6" width="24" height="2" fill="#ffffff"/>'
        '<rect y="10" width="24" height="2" fill="#ffffff"/>'
        '<rect y="14" width="24" height="2" fill="#ffffff"/>'
        '<rect width="10" height="10" fill="#0d5eaf"/>'
        '<rect x="4" width="2" height="10" fill="#ffffff"/>'
        '<rect y="4" width="10" height="2" fill="#ffffff"/>'
        '</svg>'
    ),
    # Czech Republic flag
    "cze": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="9" y="0" fill="#ffffff"/>'
        '<rect width="24" height="9" y="9" fill="#d7141a"/>'
        '<polygon points="0,0 12,9 0,18" fill="#11457e"/>'
        '</svg>'
    ),
    # Denmark flag
    "den": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#c60c30"/>'
        '<rect x="7" width="3" height="18" fill="#ffffff"/>'
        '<rect y="7.5" width="24" height="3" fill="#ffffff"/>'
        '</svg>'
    ),
    # Norway flag
    "nor": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ba0c2f"/>'
        '<rect x="6.5" width="4.5" height="18" fill="#ffffff"/>'
        '<rect y="6.75" width="24" height="4.5" fill="#ffffff"/>'
        '<rect x="7.6" width="2.3" height="18" fill="#00205b"/>'
        '<rect y="7.85" width="24" height="2.3" fill="#00205b"/>'
        '</svg>'
    ),
    # Poland flag
    "pol": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="9" y="0" fill="#ffffff"/>'
        '<rect width="24" height="9" y="9" fill="#dc143c"/>'
        '</svg>'
    ),
    # Switzerland flag
    "sui": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ff0000"/>'
        '<rect x="10.2" y="3.6" width="3.6" height="10.8" fill="#ffffff"/>'
        '<rect x="6.6" y="7.2" width="10.8" height="3.6" fill="#ffffff"/>'
        '</svg>'
    ),
    # Austria flag
    "aut": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ed2939"/>'
        '<rect width="24" height="6" y="6" fill="#ffffff"/>'
        '<rect width="24" height="6" y="12" fill="#ed2939"/>'
        '</svg>'
    ),
    # Cyprus flag
    "cyp": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<path d="M5.5 10.6 L8.2 9.4 L11 7.6 L13.8 6.8 L16.2 5.9 L19.4 4.2 L17.3 6.8 L16.1 8.8 L13.3 10.2 L10.2 10.8 L7.1 11.1 Z" fill="#d57800"/>'
        '<path d="M7.5 13.6 Q10 14.9 11.7 13.1" fill="none" stroke="#4e5b31" stroke-width="1.3" stroke-linecap="round"/>'
        '<path d="M16.5 13.6 Q14 14.9 12.3 13.1" fill="none" stroke="#4e5b31" stroke-width="1.3" stroke-linecap="round"/>'
        '</svg>'
    ),
    # Scotland flag (Saltire)
    "sco": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#005eb8"/>'
        '<path d="M0 0 L24 18 M24 0 L0 18" stroke="#ffffff" stroke-width="3.6"/>'
        '</svg>'
    ),
    # Sweden flag
    "swe": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#006aa7"/>'
        '<rect x="7" width="3.6" height="18" fill="#fecc00"/>'
        '<rect y="7.2" width="24" height="3.6" fill="#fecc00"/>'
        '</svg>'
    ),
    # Croatia flag
    "cro": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ff0000"/>'
        '<rect width="24" height="6" y="6" fill="#ffffff"/>'
        '<rect width="24" height="6" y="12" fill="#171796"/>'
        '<rect x="9.6" y="6.2" width="4.8" height="5.6" rx="0.8" fill="#ffffff" stroke="#ff0000" stroke-width="0.6"/>'
        '<rect x="9.9" y="6.5" width="1.4" height="1.4" fill="#ff0000"/>'
        '<rect x="12.7" y="6.5" width="1.4" height="1.4" fill="#ff0000"/>'
        '<rect x="11.3" y="7.9" width="1.4" height="1.4" fill="#ff0000"/>'
        '<rect x="9.9" y="9.3" width="1.4" height="1.4" fill="#ff0000"/>'
        '<rect x="12.7" y="9.3" width="1.4" height="1.4" fill="#ff0000"/>'
        '</svg>'
    ),
    # Hungary flag
    "hun": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#cd2a3e"/>'
        '<rect width="24" height="6" y="6" fill="#ffffff"/>'
        '<rect width="24" height="6" y="12" fill="#436f4d"/>'
        '</svg>'
    ),
    # Romania flag
    "rou": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#002b7f"/>'
        '<rect width="8" height="18" x="8" fill="#fcd116"/>'
        '<rect width="8" height="18" x="16" fill="#ce1126"/>'
        '</svg>'
    ),
    # Ukraine flag
    "ukr": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="9" y="0" fill="#005bbb"/>'
        '<rect width="24" height="9" y="9" fill="#ffd500"/>'
        '</svg>'
    ),
    # Israel flag
    "isr": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<rect width="24" height="2.6" y="1.6" fill="#0038b8"/>'
        '<rect width="24" height="2.6" y="13.8" fill="#0038b8"/>'
        '<polygon points="12,5.6 15,10.8 9,10.8" fill="none" stroke="#0038b8" stroke-width="0.9"/>'
        '<polygon points="12,12.4 15,7.2 9,7.2" fill="none" stroke="#0038b8" stroke-width="0.9"/>'
        '</svg>'
    ),
    # Slovenia flag
    "svn": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ffffff"/>'
        '<rect width="24" height="6" y="6" fill="#005ce6"/>'
        '<rect width="24" height="6" y="12" fill="#ed1c24"/>'
        '<path d="M4.2 4.2 H7.2 V7.0 Q5.7 8.4 4.2 7.0 Z" fill="#005ce6" stroke="#ffffff" stroke-width="0.4"/>'
        '<path d="M4.6 6.8 L5.3 5.6 L5.7 6.2 L6.1 5.2 L6.8 6.8 Z" fill="#ffffff"/>'
        '</svg>'
    ),
    # Bulgaria flag
    "bul": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ffffff"/>'
        '<rect width="24" height="6" y="6" fill="#00966e"/>'
        '<rect width="24" height="6" y="12" fill="#d62612"/>'
        '</svg>'
    ),
    # Azerbaijan flag
    "aze": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#00b5e2"/>'
        '<rect width="24" height="6" y="6" fill="#ef3340"/>'
        '<rect width="24" height="6" y="12" fill="#509e2f"/>'
        '<circle cx="11.4" cy="9" r="2.2" fill="#ffffff"/>'
        '<circle cx="12.0" cy="9" r="1.75" fill="#ef3340"/>'
        '<polygon points="13.7,7.7 14.0,8.5 14.9,8.5 14.2,9.0 14.5,9.8 13.7,9.3 13.0,9.8 13.3,9.0 12.6,8.5 13.4,8.5" fill="#ffffff"/>'
        '</svg>'
    ),
    # Serbia flag
    "srb": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#c6363c"/>'
        '<rect width="24" height="6" y="6" fill="#0c4076"/>'
        '<rect width="24" height="6" y="12" fill="#ffffff"/>'
        '<path d="M6.2 5.4 H10.0 V9.8 Q8.1 11.7 6.2 9.8 Z" fill="#c6363c" stroke="#edb92e" stroke-width="0.6"/>'
        '<rect x="7.5" y="6.8" width="1.2" height="3.0" fill="#ffffff"/>'
        '<rect x="6.7" y="7.8" width="2.8" height="1.0" fill="#ffffff"/>'
        '</svg>'
    ),
    # Slovakia flag
    "svk": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ffffff"/>'
        '<rect width="24" height="6" y="6" fill="#0b4ea2"/>'
        '<rect width="24" height="6" y="12" fill="#ee1c25"/>'
        '<path d="M5.4 5.0 H9.6 V9.2 Q7.5 11.4 5.4 9.2 Z" fill="#ee1c25" stroke="#ffffff" stroke-width="0.6"/>'
        '<rect x="7.1" y="5.9" width="0.8" height="3.5" fill="#ffffff"/>'
        '<rect x="6.4" y="6.6" width="2.2" height="0.65" fill="#ffffff"/>'
        '<rect x="6.2" y="7.7" width="2.6" height="0.65" fill="#ffffff"/>'
        '<path d="M5.9 9.7 Q7.5 8.5 9.1 9.7 Q7.5 11.0 5.9 9.7 Z" fill="#0b4ea2"/>'
        '</svg>'
    ),
    # Iceland flag
    "isl": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#02529c"/>'
        '<rect x="6.5" width="4.4" height="18" fill="#ffffff"/>'
        '<rect y="6.8" width="24" height="4.4" fill="#ffffff"/>'
        '<rect x="7.6" width="2.2" height="18" fill="#dc1e35"/>'
        '<rect y="7.9" width="24" height="2.2" fill="#dc1e35"/>'
        '</svg>'
    ),
    # Ireland flag
    "irl": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#169b62"/>'
        '<rect width="8" height="18" x="8" fill="#ffffff"/>'
        '<rect width="8" height="18" x="16" fill="#ff883e"/>'
        '</svg>'
    ),
    # Finland flag
    "fin": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<rect x="6.5" width="4" height="18" fill="#003580"/>'
        '<rect y="7" width="24" height="4" fill="#003580"/>'
        '</svg>'
    ),
    # Armenia flag
    "arm": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#d90012"/>'
        '<rect width="24" height="6" y="6" fill="#0033a0"/>'
        '<rect width="24" height="6" y="12" fill="#f2a800"/>'
        '</svg>'
    ),
    # Kosovo flag
    "kos": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#244aa5"/>'
        '<path d="M12.2 6.2 L14.4 8.0 L13.8 11.4 L11.4 13.0 L9.6 10.6 L10.2 7.8 Z" fill="#d0a650"/>'
        '<g fill="#ffffff">'
        '<circle cx="7.4" cy="4.8" r="0.65"/><circle cx="9.2" cy="4.1" r="0.65"/><circle cx="11.1" cy="3.8" r="0.65"/>'
        '<circle cx="12.9" cy="3.8" r="0.65"/><circle cx="14.8" cy="4.1" r="0.65"/><circle cx="16.6" cy="4.8" r="0.65"/>'
        '</g>'
        '</svg>'
    ),
    # Bosnia and Herzegovina flag
    "bih": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#002395"/>'
        '<polygon points="6,0 20,0 20,18" fill="#fecb00"/>'
        '<g fill="#ffffff">'
        '<circle cx="5.2" cy="1.6" r="0.85"/><circle cx="7.5" cy="4.5" r="0.85"/><circle cx="9.8" cy="7.4" r="0.85"/>'
        '<circle cx="12.1" cy="10.3" r="0.85"/><circle cx="14.4" cy="13.2" r="0.85"/><circle cx="16.7" cy="16.1" r="0.85"/>'
        '</g>'
        '</svg>'
    ),
    # Kazakhstan flag
    "kaz": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#00afca"/>'
        '<rect x="1.2" y="1.5" width="1.6" height="15" rx="0.4" fill="#fec50c"/>'
        '<circle cx="12.8" cy="8.4" r="3.1" fill="#fec50c"/>'
        '<path d="M8.8 11.4 Q12.8 13.8 16.8 11.4 Q12.8 15.2 8.8 11.4 Z" fill="#fec50c"/>'
        '</svg>'
    ),
    # Latvia flag
    "lva": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#9e3039"/>'
        '<rect y="7.2" width="24" height="3.6" fill="#ffffff"/>'
        '</svg>'
    ),
    # Albania flag
    "alb": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#e41e20"/>'
        '<g fill="#111111">'
        '<path d="M12 4.2 L13.4 3.4 L14.1 4.4 L13.2 5.4 L13.8 6.8 L16.9 5.3 L16.3 8.0 L17.3 9.2 L14.0 10.6 L14.8 13.1 L13.2 12.1 L12 14.4 L10.8 12.1 L9.2 13.1 L10.0 10.6 L6.7 9.2 L7.7 8.0 L7.1 5.3 L10.2 6.8 L10.8 5.4 L9.9 4.4 L10.6 3.4 Z"/>'
        '</g>'
        '</svg>'
    ),
    # North Macedonia flag
    "mkd": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#d20000"/>'
        '<g fill="#ffe600">'
        '<polygon points="10.8,0 13.2,0 12,9"/>'
        '<polygon points="10.8,18 13.2,18 12,9"/>'
        '<polygon points="0,7.6 0,10.4 12,9"/>'
        '<polygon points="24,7.6 24,10.4 12,9"/>'
        '<polygon points="0,0 3.6,0 12,9"/>'
        '<polygon points="20.4,0 24,0 12,9"/>'
        '<polygon points="0,18 3.6,18 12,9"/>'
        '<polygon points="20.4,18 24,18 12,9"/>'
        '</g>'
        '<circle cx="12" cy="9" r="3.4" fill="#d20000"/>'
        '<circle cx="12" cy="9" r="2.6" fill="#ffe600"/>'
        '</svg>'
    ),
    # Lithuania flag
    "ltu": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#fdb913"/>'
        '<rect width="24" height="6" y="6" fill="#006a44"/>'
        '<rect width="24" height="6" y="12" fill="#c1272d"/>'
        '</svg>'
    ),
    # Moldova flag
    "mda": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#0046ae"/>'
        '<rect width="8" height="18" x="8" fill="#ffd200"/>'
        '<rect width="8" height="18" x="16" fill="#cc092f"/>'
        '<path d="M10.4 6.6 H13.6 V10.1 L12 11.7 L10.4 10.1 Z" fill="#8b5a2b"/>'
        '<circle cx="12" cy="8.9" r="0.9" fill="#cc092f"/>'
        '</svg>'
    ),
    # Estonia flag
    "est": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#0072ce"/>'
        '<rect width="24" height="6" y="6" fill="#000000"/>'
        '<rect width="24" height="6" y="12" fill="#ffffff"/>'
        '</svg>'
    ),
    # Georgia flag
    "geo": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<rect x="10" width="4" height="18" fill="#ff0000"/>'
        '<rect y="7" width="24" height="4" fill="#ff0000"/>'
        '<g fill="#ff0000">'
        '<rect x="4.3" y="1.7" width="1.4" height="3.6"/><rect x="3.2" y="2.8" width="3.6" height="1.4"/>'
        '<rect x="18.3" y="1.7" width="1.4" height="3.6"/><rect x="17.2" y="2.8" width="3.6" height="1.4"/>'
        '<rect x="4.3" y="12.7" width="1.4" height="3.6"/><rect x="3.2" y="13.8" width="3.6" height="1.4"/>'
        '<rect x="18.3" y="12.7" width="1.4" height="3.6"/><rect x="17.2" y="13.8" width="3.6" height="1.4"/>'
        '</g></svg>'
    ),
    # Northern Ireland flag (Ulster Banner)
    "nir": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<rect x="10" width="4" height="18" fill="#d91023"/>'
        '<rect y="7" width="24" height="4" fill="#d91023"/>'
        '<polygon points="12,5 13.4,7.8 16.5,7.8 14,9.6 15,12.6 12,10.8 9,12.6 10,9.6 7.5,7.8 10.6,7.8" fill="#ffffff" stroke="#d91023" stroke-width="0.4"/>'
        '<rect x="11.2" y="7.5" width="1.6" height="3" fill="#d91023"/>'
        '</svg>'
    ),
    # Montenegro flag
    "mne": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#d4af37"/>'
        '<rect x="1.3" y="1.3" width="21.4" height="15.4" fill="#c40308"/>'
        '<path d="M12 5.2 L13.8 6.4 L16 5.8 L14.8 9 L15.6 11.8 L12 13 L8.4 11.8 L9.2 9 L8 5.8 L10.2 6.4 Z" fill="#d4af37"/>'
        '<rect x="10.7" y="7.8" width="2.6" height="3" fill="#2a6cb8"/>'
        '</svg>'
    ),
    # Wales flag
    "wal": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="9" y="0" fill="#ffffff"/>'
        '<rect width="24" height="9" y="9" fill="#00ab39"/>'
        '<path d="M5.5 11.5 L7.5 6.8 L10.5 7.4 L12.5 5.2 L15 6.8 L18.5 5.8 L17.4 9.5 L18.6 12.2 L15.2 11.4 L13.2 13 L10.2 11.6 L7.6 13.2 Z" fill="#d30731"/>'
        '</svg>'
    ),
    # Malta flag
    "mlt": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="12" height="18" x="0" fill="#ffffff"/>'
        '<rect width="12" height="18" x="12" fill="#cf142b"/>'
        '<path d="M3.2 1.8 H4.8 V3.2 H6.2 V4.8 H4.8 V6.2 H3.2 V4.8 H1.8 V3.2 H3.2 Z" fill="#c0c0c0" stroke="#cf142b" stroke-width="0.45"/>'
        '</svg>'
    ),
    # Faroe Islands flag
    "fro": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" fill="#ffffff"/>'
        '<rect x="6" width="5" height="18" fill="#005eb8"/>'
        '<rect y="6.5" width="24" height="5" fill="#005eb8"/>'
        '<rect x="7.3" width="2.4" height="18" fill="#ed2939"/>'
        '<rect y="7.8" width="24" height="2.4" fill="#ed2939"/>'
        '</svg>'
    ),
    # Luxembourg flag
    "lux": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="6" y="0" fill="#ea141d"/>'
        '<rect width="24" height="6" y="6" fill="#ffffff"/>'
        '<rect width="24" height="6" y="12" fill="#51adfb"/>'
        '</svg>'
    ),
    # Andorra flag
    "and": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="8" height="18" x="0" fill="#10069f"/>'
        '<rect width="8" height="18" x="8" fill="#fedd00"/>'
        '<rect width="8" height="18" x="16" fill="#d50032"/>'
        '<path d="M10.2 6.8 H13.8 V10.2 L12 11.8 L10.2 10.2 Z" fill="#d50032" stroke="#8b5a2b" stroke-width="0.6"/>'
        '<rect x="10.8" y="7.3" width="1.2" height="1.5" fill="#fedd00"/>'
        '<rect x="12" y="8.8" width="1.2" height="1.4" fill="#fedd00"/>'
        '</svg>'
    ),
    # Gibraltar flag
    "gib": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="12" y="0" fill="#ffffff"/>'
        '<rect width="24" height="6" y="12" fill="#da000c"/>'
        '<rect x="8.2" y="6.8" width="7.6" height="5.2" fill="#da000c"/>'
        '<rect x="8.2" y="5.2" width="1.8" height="2" fill="#da000c"/>'
        '<rect x="11.1" y="4.2" width="1.8" height="3" fill="#da000c"/>'
        '<rect x="14" y="5.2" width="1.8" height="2" fill="#da000c"/>'
        '<rect x="11.4" y="10.5" width="1.2" height="4.5" fill="#f8d80e"/>'
        '<circle cx="12" cy="15.3" r="1.1" fill="#f8d80e"/>'
        '</svg>'
    ),
    # San Marino flag
    "smr": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="9" y="0" fill="#ffffff"/>'
        '<rect width="24" height="9" y="9" fill="#5eb6e4"/>'
        '<ellipse cx="12" cy="9" rx="2.4" ry="2.8" fill="#4f9a3f" stroke="#d4af37" stroke-width="0.6"/>'
        '<rect x="11.1" y="7.8" width="1.8" height="2.2" fill="#ffffff"/>'
        '</svg>'
    ),
    # UEFA Champions League badge
    "ucl_cup": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" rx="3" fill="#0b1f5b"/>'
        '<circle cx="12" cy="9" r="5.6" fill="none" stroke="#dbeafe" stroke-width="1.1"/>'
        '<polygon points="12,4.4 13.1,7.3 16.2,7.3 13.7,9.1 14.6,12.1 12,10.2 9.4,12.1 10.3,9.1 7.8,7.3 10.9,7.3" fill="#ffffff"/>'
        '</svg>'
    ),
    # UEFA Europa League badge
    "uel_cup": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" rx="3" fill="#18181b"/>'
        '<path d="M2 12 C7 10, 12 4, 22 6 L22 10 C13 8, 8 13, 2 15 Z" fill="#f97316"/>'
        '<circle cx="16.5" cy="11.5" r="2.2" fill="#fb923c"/>'
        '</svg>'
    ),
    # UEFA Conference League badge
    "uecl_cup": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" rx="3" fill="#111827"/>'
        '<path d="M2 12 C7 10, 12 4, 22 6 L22 10 C13 8, 8 13, 2 15 Z" fill="#10b981"/>'
        '<circle cx="16.5" cy="11.5" r="2.2" fill="#34d399"/>'
        '</svg>'
    ),
    # European Power Rankings badge (EU blue + gold ranking bars)
    "eu_power": _svg_data_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 18">'
        '<rect width="24" height="18" rx="3" fill="#003399"/>'
        '<rect x="5" y="10" width="3.4" height="5" rx="0.6" fill="#ffcc00"/>'
        '<rect x="10.3" y="4.5" width="3.4" height="10.5" rx="0.6" fill="#ffcc00"/>'
        '<rect x="15.6" y="7.5" width="3.4" height="7.5" rx="0.6" fill="#ffcc00"/>'
        '</svg>'
    ),
}

_PAGE_ICONS = [
    ("FPL_Player_Matrix", "pl"),
    ("FPL_Player_Stats", "pl"),
    ("FPL_Team_Stats", "pl"),
    ("FPL_Players_Form", "pl"),
    ("FPL_Ownership_Analysis", "pl"),
    ("FPL_Transfer_Room", "pl"),
    ("UCL_Main_Info", "uefa"),
    ("UEFA_Predictor", "uefa"),
    ("UCL_Transfer_Room", "uefa"),
    ("Champions_League", "ucl_cup"),
    ("Europa_League", "uel_cup"),
    ("Conference_League", "uecl_cup"),
    ("European_Power_Rankings", "eu_power"),
    ("Premier_League", "eng"),
    ("Championship", "eng"),
    ("League_One", "eng"),
    ("LaLiga", "esp"),
    ("LaLiga2", "esp"),
    ("Serie_A", "ita"),
    ("Serie_B", "ita"),
    ("Bundesliga", "ger"),
    ("2._Bundesliga", "ger"),
    ("Bundesliga_2", "ger"),
    ("3._Liga", "ger"),
    ("Ligue_1", "fra"),
    ("Ligue_2", "fra"),
    ("Liga_Portugal", "por"),
    ("Jupiler_Pro_League", "bel"),
    ("Eredivisie", "ned"),
    ("League_Two", "eng"),
    ("Super_Lig", "tur"),
    ("Super_League", "gre"),
    ("Chance_Liga", "cze"),
    ("Superliga", "den"),
    ("Eliteserien", "nor"),
    ("Ekstraklasa", "pol"),
    ("Swiss_Super_League", "sui"),
    ("Austrian_Bundesliga", "aut"),
    ("Cyprus_League", "cyp"),
    ("Premiership", "sco"),
    ("Allsvenskan", "swe"),
    ("HNL", "cro"),
    ("NB_I", "hun"),
    ("Romanian_Superliga", "rou"),
    ("Ukrainian_Premier_League", "ukr"),
    ("Ligat_Ha_Al", "isr"),
    ("Prva_Liga", "svn"),
    ("efbet_League", "bul"),
    ("Azerbaijan_Premier_League", "aze"),
    ("Serbian_Super_Liga", "srb"),
    ("Slovakia_Nike_Liga", "svk"),
    ("Besta_deild_karla", "isl"),
    ("Ireland_Premier_Division", "irl"),
    ("Veikkausliiga", "fin"),
    ("Armenia_Premier_League", "arm"),
    ("Kosovo_Superliga", "kos"),
    ("WWIN_Liga_BiH", "bih"),
    ("Kazakhstan_Premier_League", "kaz"),
    ("Virsliga", "lva"),
    ("Abissnet_Superiore", "alb"),
    ("1._MFL", "mkd"),
    ("Toplyga", "ltu"),
    ("Moldova_Super_Liga", "mda"),
    ("Meistriliiga", "est"),
    ("Erovnuli_Liga", "geo"),
    ("NIFL_Premiership", "nir"),
    ("Prva_Crnogorska_Liga", "mne"),
    ("Cymru_Premier", "wal"),
    ("Malta_Premier_League", "mlt"),
    ("Faroe_Islands_Premier_League", "fro"),
    ("BGL_Ligue", "lux"),
    ("Andorra_Primera_Divisio", "and"),
    ("Gibraltar_National_League", "gib"),
    ("Campionato_Sammarinese", "smr"),
]

_PL_FIRST_SELECTORS = (
    '[data-testid="stSidebarNavItems"] > li:first-child a[data-testid="stSidebarNavLink"]::before,'
    'a[data-testid="stSidebarNavLink"][href$="/FPL_Main_Info"]::before,'
    'a[data-testid="stSidebarNavLink"][href="/"]::before'
)
_PL_FIRST_TEXT_SELECTORS = (
    '[data-testid="stSidebarNavItems"] > li:first-child a[data-testid="stSidebarNavLink"] > span,'
    'a[data-testid="stSidebarNavLink"][href$="/FPL_Main_Info"] > span,'
    'a[data-testid="stSidebarNavLink"][href="/"] > span'
)
_PL_FIRST_TEXT_AFTER_SELECTORS = (
    '[data-testid="stSidebarNavItems"] > li:first-child a[data-testid="stSidebarNavLink"]::after,'
    'a[data-testid="stSidebarNavLink"][href$="/FPL_Main_Info"]::after,'
    'a[data-testid="stSidebarNavLink"][href="/"]::after'
)
_PL_FIRST_TEXT_AFTER_ACTIVE_SELECTORS = (
    '[data-testid="stSidebarNavItems"] > li:first-child a[data-testid="stSidebarNavLink"][aria-current="page"]::after,'
    'a[data-testid="stSidebarNavLink"][href$="/FPL_Main_Info"][aria-current="page"]::after,'
    'a[data-testid="stSidebarNavLink"][href="/"][aria-current="page"]::after'
)


def _slug_selectors(slug: str) -> str:
    return (
        f'a[data-testid="stSidebarNavLink"][href$="/{slug}" i]::before,'
        f'a[data-testid="stSidebarNavLink"][href*="/{slug}?" i]::before,'
        f'a[data-testid="stSidebarNavLink"][href*="/{slug}#" i]::before'
    )


def _emblem_mask_rule(selectors: str, uri: str) -> str:
    return (
        f"{selectors} {{"
        f" height: 18px; border-radius: 0; box-shadow: none;"
        f" background-image: none; background-color: var(--text-color, currentColor);"
        f" -webkit-mask-image: {uri}; mask-image: {uri};"
        f" -webkit-mask-size: contain; mask-size: contain;"
        f" -webkit-mask-repeat: no-repeat; mask-repeat: no-repeat;"
        f" -webkit-mask-position: center; mask-position: center;"
        f" }}"
    )


def _build_css() -> str:
    tournament_uris = {
        "pl": _png_data_uri(_PL_MASK_B64),
        "uefa": _png_data_uri(_UEFA_MASK_B64),
    }

    rules = [
        'a[data-testid="stSidebarNavLink"] { display: flex !important; align-items: center !important; min-height: 32px !important; height: 32px !important; padding-top: 0 !important; padding-bottom: 0 !important; }',
        (
            'a[data-testid="stSidebarNavLink"]::before {'
            ' content: ""; display: inline-block; width: 18px; height: 13.5px; min-width: 18px;'
            ' border-radius: 2.5px; margin-right: 7px; background-size: cover;'
            ' background-position: center; background-repeat: no-repeat;'
            ' box-shadow: 0 0 0 0.6px rgba(128, 128, 128, 0.35); flex-shrink: 0; }'
        ),
        f"{_PL_FIRST_TEXT_SELECTORS} {{ display: none !important; }}",
        (
            f'{_PL_FIRST_TEXT_AFTER_SELECTORS} {{'
            f' content: "FPL Main Hub"; display: block; flex: 1 1 auto; min-width: 0;'
            f' font-family: inherit; font-size: 0.875rem; font-weight: 400;'
            f' color: inherit; line-height: 1.4; white-space: nowrap;'
            f' overflow: hidden; text-overflow: ellipsis; }}'
        ),
        f"{_PL_FIRST_TEXT_AFTER_ACTIVE_SELECTORS} {{ font-weight: 600 !important; }}",
    ]

    grouped_selectors: dict[str, list[str]] = {"pl": [_PL_FIRST_SELECTORS]}
    for slug, icon_key in _PAGE_ICONS:
        grouped_selectors.setdefault(icon_key, []).append(_slug_selectors(slug))

    for icon_key, sel_list in grouped_selectors.items():
        selectors = ",".join(sel_list)
        if icon_key in tournament_uris:
            rules.append(_emblem_mask_rule(selectors, tournament_uris[icon_key]))
        else:
            rules.append(f"{selectors} {{ background-image: {_FLAG_ICONS[icon_key]}; }}")

    return "<style>\n" + "\n".join(rules) + "\n</style>"


try:
    _LOADED_MTIME = os.path.getmtime(__file__)
except OSError:
    _LOADED_MTIME = 0.0

_SIDEBAR_ICONS_CSS = _build_css()


def inject_sidebar_icons() -> None:
    """Inject cross-platform official tournament logos and country flags into the Streamlit sidebar."""
    try:
        cur_mtime = os.path.getmtime(__file__)
    except OSError:
        cur_mtime = _LOADED_MTIME
    if cur_mtime != _LOADED_MTIME:
        mod = importlib.reload(sys.modules[__name__])
        mod.inject_sidebar_icons()
        return
    st.html(_SIDEBAR_ICONS_CSS)
