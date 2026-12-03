"""Ícones SVG (estilo linha) e filtros usados nos templates."""
import re

from markupsafe import Markup, escape

PATHS = {
    "grid": '<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/>',
    "building": '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4M8 6h.01M12 6h.01M16 6h.01M8 10h.01M12 10h.01M16 10h.01M8 14h.01M12 14h.01M16 14h.01"/>',
    "bot": '<rect x="3" y="8" width="18" height="12" rx="3"/><path d="M12 8V4M8 14h.01M16 14h.01M9 17h6"/>',
    "tag": '<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><path d="M7.5 7.5h.01"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3M12 17h.01"/>',
    "calendar": '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
    "chat": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/>',
    "bars": '<path d="M18 20V10M12 20V4M6 20v-6"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
    "external": '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6M15 3h6v6M10 14 21 3"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "x": '<path d="M18 6 6 18M6 6l12 12"/>',
    "send": '<path d="m22 2-7 20-4-9-9-4zM22 2 11 13"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    "users": '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
    "back": '<path d="M19 12H5M12 19l-7-7 7-7"/>',
    "menu": '<path d="M3 6h18M3 12h18M3 18h18"/>',
    "trash":'<path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6"/>',
}


def icon(name: str, size: int = 18) -> Markup:
    return Markup(
        f'<svg class="ico" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{PATHS.get(name, "")}</svg>')


def hue(text: str) -> int:
    """Cor estável por nome, usada nos avatares com iniciais."""
    return sum(ord(c) for c in (text or "?")) * 37 % 360


def initial(text: str) -> str:
    return (text or "?").strip()[:1].upper() or "?"


def smooth_area(values: list[int], width: int = 640, height: int = 240):
    """Gera os caminhos SVG (linha suave + área) de um gráfico de série temporal."""
    left, right, top, bottom = 34, 10, 12, 26
    peak = max(values + [1])
    top_tick = max(4, -(-peak // 4) * 4)               # múltiplo de 4 acima do máximo
    n = len(values)
    xs = [left + (width - left - right) * i / max(n - 1, 1) for i in range(n)]
    ys = [height - bottom - (height - top - bottom) * v / top_tick for v in values]
    lo, hi = top, height - bottom
    pts = list(zip(xs, ys))
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(n - 1):
        p0, p1, p2 = pts[max(i - 1, 0)], pts[i], pts[i + 1]
        p3 = pts[min(i + 2, n - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, min(max(p1[1] + (p2[1] - p0[1]) / 6, lo), hi))
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, min(max(p2[1] - (p3[1] - p1[1]) / 6, lo), hi))
        d += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    area = f"{d} L{pts[-1][0]:.1f},{hi} L{pts[0][0]:.1f},{hi} Z"
    step = top_tick // 4
    yticks = [{"y": height - bottom - (height - top - bottom) * k * step / top_tick, "label": k * step} for k in range(5)]
    return {"line": d, "area": area, "xs": xs, "ys": ys, "yticks": yticks,
            "w": width, "h": height, "left": left, "right": width - right, "base": hi}


def rich(text: str) -> Markup:
    """**texto** vira negrito e "* item" vira "• item". Escapa antes: mensagem de cliente não injeta HTML.
    Mesma regra de app/static/rich.js."""
    safe = re.sub(r"^(\s*)\* ", r"\1• ", str(escape(text or "")), flags=re.M)
    return Markup(re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", safe, flags=re.S))
