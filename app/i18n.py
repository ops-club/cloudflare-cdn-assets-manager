"""i18n — server-side translation loader.

Translation strings for Jinja2 templates are stored in app/i18n/<lang>.toml.
Dynamic JS strings (gallery, upload interactions) live in static/js/translations.js.

Usage in routes:
    from app.i18n import get_translations
    tr = get_translations(lang)  # returns a nested dict

Usage in templates:
    {{ tr.nav.gallery }}
    {{ tr.upload.title }}
"""

try:
    import tomllib           # Python 3.11+ standard library
except ImportError:
    import tomli as tomllib  # pip install tomli  (Python < 3.11)

from functools import lru_cache
from pathlib import Path

_I18N_DIR = Path(__file__).parent / "i18n"
_SUPPORTED = {"fr", "en"}
_DEFAULT = "fr"


@lru_cache(maxsize=None)
def get_translations(lang: str) -> dict:
    lang = lang if lang in _SUPPORTED else _DEFAULT
    with open(_I18N_DIR / f"{lang}.toml", "rb") as f:
        return tomllib.load(f)
