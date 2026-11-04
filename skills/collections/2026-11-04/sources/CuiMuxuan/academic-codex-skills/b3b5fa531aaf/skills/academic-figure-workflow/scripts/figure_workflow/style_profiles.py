"""Publication-oriented Matplotlib style profiles and font resolution.

The profiles in this module deliberately describe final physical artwork, not
the arbitrary canvas size of a notebook.  Keeping this information in one
place makes it possible for the renderer and the package QA to agree on the
same dimensions and typography.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Iterable


MM_PER_INCH = 25.4
MAX_HEIGHT_MM = 170.0


@dataclass(frozen=True)
class StyleProfile:
    """Fixed visual contract for a publication target."""

    name: str
    width_mm: float
    panel_height_mm: float
    font_size: float
    label_size: float
    tick_size: float
    legend_size: float
    line_width: float
    marker_size: float
    cjk_preferred: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


PROFILES: dict[str, StyleProfile] = {
    # This is intentionally a review canvas rather than a journal size.  It
    # remains physically specified so previews and exports are reproducible.
    "screen_preview": StyleProfile(
        "screen_preview", 160.0, 64.0, 10.0, 10.0, 9.0, 8.5, 0.85, 4.6
    ),
    "journal_single": StyleProfile(
        "journal_single", 89.0, 56.0, 8.0, 8.0, 7.0, 7.0, 0.65, 3.8
    ),
    "journal_double": StyleProfile(
        "journal_double", 183.0, 62.0, 8.5, 8.5, 7.25, 7.25, 0.7, 4.0
    ),
    "thesis_zh": StyleProfile(
        "thesis_zh", 160.0, 68.0, 10.0, 10.0, 9.0, 9.0, 0.8, 4.5, True
    ),
}


# Okabe-Ito remains legible for most common forms of colour vision deficiency.
# The ordering deliberately avoids a red/green-only comparison.
OKABE_ITO = (
    "#0072B2",  # blue
    "#D55E00",  # vermillion
    "#009E73",  # bluish green
    "#CC79A7",  # reddish purple
    "#E69F00",  # orange
    "#56B4E9",  # sky blue
    "#4D4D4D",  # charcoal
    "#F0E442",  # yellow
)

SEMANTIC_COLOURS = {
    "control": "#4D4D4D",
    "baseline": "#4D4D4D",
    "reference": "#4D4D4D",
    "treatment": "#0072B2",
    "method": "#0072B2",
    "comparison": "#D55E00",
    "highlight": "#CC79A7",
    "positive": "#009E73",
    "negative": "#D55E00",
    "uncertainty": "#7A7A7A",
}

CJK_SANS_FONTS = (
    "Noto Sans CJK SC",
    "Noto Sans SC",
    "Source Han Sans SC",
    "Microsoft YaHei",
    "Microsoft YaHei UI",
    "SimHei",
    "PingFang SC",
    "Heiti SC",
    "WenQuanYi Zen Hei",
    "Arial Unicode MS",
)

CJK_SERIF_FONTS = (
    "Noto Serif CJK SC",
    "Noto Serif SC",
    "Source Han Serif SC",
    "SimSun",
    "STSong",
    "Songti SC",
)


def mm_to_inches(value_mm: float) -> float:
    return float(value_mm) / MM_PER_INCH


def resolve_profile(name: str) -> StyleProfile:
    try:
        return PROFILES[name]
    except KeyError as exc:
        raise ValueError(f"Unknown style profile: {name}") from exc


def _available_font_names() -> set[str]:
    try:
        from matplotlib import font_manager
    except ImportError:
        return set()
    return {font.name for font in font_manager.fontManager.ttflist}


def resolve_cjk_font(*, serif: bool = False) -> str | None:
    """Return an installed CJK family without silently accepting a fallback."""

    available = _available_font_names()
    candidates = CJK_SERIF_FONTS if serif else CJK_SANS_FONTS
    return next((candidate for candidate in candidates if candidate in available), None)


def contains_cjk(value: str) -> bool:
    return any(
        "\u3400" <= char <= "\u4dbf"
        or "\u4e00" <= char <= "\u9fff"
        or "\uf900" <= char <= "\ufaff"
        for char in value
    )


def iter_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for nested in value.values():
            yield from iter_strings(nested)
    elif isinstance(value, (list, tuple)):
        for nested in value:
            yield from iter_strings(nested)


def spec_requires_cjk(spec: dict[str, Any], profile: StyleProfile) -> bool:
    language = str(spec.get("language", spec.get("figure", {}).get("language", ""))).lower()
    return profile.cjk_preferred or language.startswith(("zh", "cn")) or any(
        contains_cjk(text) for text in iter_strings(spec)
    )


def build_rcparams(profile: StyleProfile, cjk_font: str | None = None) -> dict[str, Any]:
    """Build rcParams which preserve text editability in SVG and PDF exports."""

    sans_fonts = ["Arial", "Helvetica", "DejaVu Sans"]
    if cjk_font:
        sans_fonts.insert(0, cjk_font)
    return {
        "figure.dpi": 150,
        "savefig.dpi": 450,
        "savefig.bbox": None,
        "savefig.pad_inches": 0.0,
        "savefig.transparent": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "font.family": "sans-serif",
        "font.sans-serif": sans_fonts,
        "font.size": profile.font_size,
        "axes.labelsize": profile.label_size,
        "xtick.labelsize": profile.tick_size,
        "ytick.labelsize": profile.tick_size,
        "legend.fontsize": profile.legend_size,
        "axes.linewidth": profile.line_width,
        "xtick.major.width": profile.line_width,
        "ytick.major.width": profile.line_width,
        "xtick.major.size": 3.0,
        "ytick.major.size": 3.0,
        "lines.linewidth": max(1.0, profile.line_width * 1.8),
        "lines.markersize": profile.marker_size,
        "patch.linewidth": profile.line_width,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "axes.unicode_minus": False,
        "axes.grid": False,
        "legend.frameon": False,
        "mathtext.default": "regular",
    }


def profile_dimensions(
    profile: StyleProfile,
    *,
    rows: int,
    requested_height_mm: float | None = None,
    shared_legend: bool = False,
) -> tuple[float, float, bool]:
    """Return fixed final dimensions and whether the requested height overflowed."""

    if rows < 1:
        rows = 1
    height_mm = float(requested_height_mm) if requested_height_mm is not None else profile.panel_height_mm * rows
    if shared_legend:
        height_mm += 9.0
    overflowed = height_mm > MAX_HEIGHT_MM
    return profile.width_mm, min(height_mm, MAX_HEIGHT_MM), overflowed


def colour_for(
    key: str | None,
    index: int,
    explicit: dict[str, str] | list[str] | None = None,
) -> str:
    """Resolve an explicit, semantic, or colour-blind-safe series colour."""

    if isinstance(explicit, dict) and key is not None and key in explicit:
        return str(explicit[key])
    if isinstance(explicit, list) and explicit:
        return str(explicit[index % len(explicit)])
    if key and key.lower() in SEMANTIC_COLOURS:
        return SEMANTIC_COLOURS[key.lower()]
    return OKABE_ITO[index % len(OKABE_ITO)]
