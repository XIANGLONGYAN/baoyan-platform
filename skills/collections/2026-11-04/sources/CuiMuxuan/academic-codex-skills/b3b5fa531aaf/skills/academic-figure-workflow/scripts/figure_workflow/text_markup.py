"""Backend-neutral scientific inline text markup.

The figure contract accepts ordinary Unicode text plus a deliberately small
inline syntax for scientific labels: ``_``/``^`` followed by one token or a
braced group, and optional ``$...$`` math spans.  The parser is intentionally
conservative so ordinary identifiers such as ``train_test`` remain unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
import html
import re
from typing import Iterable


SUBSCRIPT_MAP = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")
SUPERSCRIPT_MAP = str.maketrans("0123456789+-=()nix", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱˣ")
UNICODE_SUBSCRIPTS = set("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ")
UNICODE_SUPERSCRIPTS = set("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱˣ")


@dataclass(frozen=True)
class TextRun:
    text: str
    script: str = "normal"


def _group(value: str, index: int) -> tuple[str, int] | None:
    if index >= len(value):
        return None
    if value[index] == "{":
        end = value.find("}", index + 1)
        if end > index + 1:
            return value[index + 1 : end], end + 1
        return None
    if value[index].isalnum() or value[index] in "+-=()":
        return value[index], index + 1
    return None


def _iter_runs(value: str, *, math_mode: bool = False) -> Iterable[TextRun]:
    """Yield normal/sub/sup runs while preserving literal text exactly."""

    index = 0
    normal: list[str] = []

    def flush() -> Iterable[TextRun]:
        if normal:
            text = "".join(normal)
            normal.clear()
            yield TextRun(text)

    while index < len(value):
        char = value[index]
        if char in "_^":
            parsed = _group(value, index + 1)
            # Restrict bare ``_`` to numeric groups; variables should use an
            # explicit math span (``$x_i$``) to avoid changing snake_case IDs.
            if parsed is not None and (math_mode or char == "^" or value[index + 1 : index + 2].isdigit() or value[index + 1 : index + 2] == "{"):
                yield from flush()
                group, index = parsed
                yield TextRun(group, "sub" if char == "_" else "sup")
                continue
        if char == "$":
            end = value.find("$", index + 1)
            if end > index + 1:
                yield from flush()
                math_text = value[index + 1 : end]
                # Basic TeX scripts inside a math span are represented as
                # script runs for SVG/Draw.io; Matplotlib keeps the span.
                yield TextRun(math_text, "math")
                index = end + 1
                continue
        normal.append(char)
        index += 1
    yield from flush()


def iter_runs(value: str) -> Iterable[TextRun]:
    """Public run iterator; math spans are parsed with variable scripts."""

    for run in _iter_runs(value):
        if run.script == "math":
            yield from _iter_runs(run.text, math_mode=True)
        else:
            yield run


def to_unicode_scripts(value: str) -> str:
    """Convert conservative ASCII chemical scripts to Unicode scripts."""

    output: list[str] = []
    for run in iter_runs(value):
        if run.script == "sub":
            output.append(run.text.translate(SUBSCRIPT_MAP))
        elif run.script == "sup":
            output.append(run.text.translate(SUPERSCRIPT_MAP))
        elif run.script == "math":
            output.append(run.text)
        else:
            output.append(run.text)
    return "".join(output)


def to_matplotlib_text(value: str) -> str:
    """Return text suitable for Matplotlib's mathtext renderer."""

    # Explicit TeX spans are already the most faithful representation.
    if "$" in value:
        return value
    runs = tuple(iter_runs(value))
    if any(
        run.script in {"sub", "sup"}
        and any(
            char.translate(SUBSCRIPT_MAP if run.script == "sub" else SUPERSCRIPT_MAP) == char
            for char in run.text
        )
        for run in runs
    ):
        # Unicode has only a small set of superscript letters. Fall back to
        # mathtext for multi-letter/unsupported scripts rather than silently
        # placing part of a formula on the normal baseline.
        chunks: list[str] = []
        for run in runs:
            text = run.text.replace("\\", r"\backslash ").replace("{", r"\{").replace("}", r"\}")
            if run.script == "sub":
                chunks.append(f"_{{{text}}}")
            elif run.script == "sup":
                chunks.append(f"^{{{text}}}")
            else:
                chunks.append(text)
        return "$" + "".join(chunks) + "$"
    return to_unicode_scripts(value)


def to_drawio_html(value: str) -> str:
    """Encode inline scripts as Draw.io HTML ``sub``/``sup`` elements."""

    parts: list[str] = []
    for run in iter_runs(value):
        escaped = html.escape(run.text, quote=False)
        if run.script == "sub":
            parts.append(f"<sub>{escaped}</sub>")
        elif run.script == "sup":
            parts.append(f"<sup>{escaped}</sup>")
        else:
            parts.append(escaped)
    return "".join(parts)


def svg_runs(value: str) -> tuple[TextRun, ...]:
    """Return runs for editable SVG ``tspan`` rendering."""

    runs: list[TextRun] = []
    for run in iter_runs(value):
        if run.script == "math":
            runs.extend(iter_runs(run.text))
        else:
            runs.append(run)
    return tuple(runs)


def has_scientific_markup(value: str) -> bool:
    return any(run.script != "normal" for run in iter_runs(value)) or any(
        char in UNICODE_SUBSCRIPTS or char in UNICODE_SUPERSCRIPTS for char in value
    )
