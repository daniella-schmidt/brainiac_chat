import re
import unicodedata
from datetime import datetime


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text or "") if unicodedata.category(c) != "Mn")


def normalize(text: str) -> str:
    return strip_accents(text).lower().strip()


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", normalize(text)).strip("-")
    return s or "estabelecimento"


def digits(text: str) -> str:
    return re.sub(r"\D", "", text or "")


def format_dt(value) -> str:
    """Formata 'AAAA-MM-DD HH:MM[:SS]' como 'DD/MM/AAAA HH:MM'."""
    if not value:
        return ""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(value, fmt).strftime("%d/%m/%Y %H:%M")
        except ValueError:
            continue
    return value
