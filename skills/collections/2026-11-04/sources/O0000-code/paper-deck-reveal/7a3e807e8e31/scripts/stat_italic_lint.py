#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
stat_italic_lint.py — find Latin statistic symbols that are NOT wrapped in <em>.

WHAT: Scans a reveal.js deck HTML for *bare* single-letter Latin statistic symbols
      (p, t, M, SD, N, b, r, F, ...) that sit in visible text without an <em> wrapper,
      i.e. they will render upright when APA 7 §6.44 wants them italic. Turns the
      manual "hunt for the 5 upright residuals" pass into a re-runnable lint.

INPUT:  one or more HTML files (the assembled deck and/or interactive/*.html).
OUTPUT: a list of suspect locations (file:line, the matched symbol, the surrounding
        text) on stdout; exit code 1 if any suspect found, 0 if clean.

WHY (the load-bearing design choices):
  - The rule is by SYMBOL CATEGORY, not by "symbols some paper used". Single Latin
    letter acting as a statistic -> italic. Greek (chi-square, eta-squared) -> upright,
    so they are EXEMPT (matching them would be a false positive). Multi-letter
    abbreviations (ACME, ADE, AIC, CI, GAMM ...) -> upright, also EXEMPT.
  - The abbreviation whitelist is PARAMETERIZED (D-15). The rule "multi-letter
    abbreviation = upright" is universal; the *set* is per-paper. SadArt = {ACME,ADE,CI};
    Grisanzio = {AIC,GAMM,CI}. Pass --abbrev to extend per paper. DO NOT hardcode the
    SadArt set as the only set.
  - This lint assumes the D-3 container convention: <em> is the ONLY italic owner. If a
    deck also puts font-style:italic on .stat, that is a separate defect this lint cannot
    see — fix the container first (see references/paper_correctness.md, Gate 1).
  - A lint cannot prove a letter is *being used as a statistic* (e.g. "N" in "N/A" is not).
    It flags candidates near a statistical context (an '=' or a digit close by); a human
    confirms. Better a few false positives a human dismisses than a silent upright p.

USAGE:
    python3 stat_italic_lint.py index.html
    python3 stat_italic_lint.py index.html interactive/*.html
    python3 stat_italic_lint.py index.html --abbrev AIC GAMM CI   # Grisanzio set
    python3 stat_italic_lint.py index.html --symbols p t M N SD b  # restrict the symbol set

Requires: Python 3 stdlib only.
"""
import argparse
import html
import re
import sys

# APA Table 6.5 single-letter Latin statistic symbols that should be italic.
# This is the RULE's covering set (a superset of any one paper). A paper uses a subset.
DEFAULT_SYMBOLS = ["M", "N", "n", "p", "t", "F", "r", "R", "b", "B", "d", "g",
                   "z", "U", "Q", "h", "SD", "SE", "Mdn", "HR", "OR"]

# Multi-letter abbreviations that are UPRIGHT by rule -> exempt from the lint.
# Parameterized per paper via --abbrev. Seed = symbols seen across SadArt + Grisanzio.
DEFAULT_ABBREV = ["ACME", "ADE", "AIC", "BIC", "CI", "GAMM", "ANOVA", "OLS",
                  "lme4", "RMSEA", "CFI", "TLI", "SEM", "SES", "IQR"]

# Greek statistic glyphs are upright by APA rule -> never flagged (we just don't match them).
# (Cronbach's alpha / standardized beta are the documented italic exception; the skill
#  handles those by wrapping them in <em> deliberately, so an *unwrapped* alpha/beta near a
#  statistic is still worth a human glance — see --greek-warn.)
GREEK = "αβγδεζηθικλμνξοπρστυφχψω"


def strip_for_scan(text):
    """Return a copy of `text` containing ONLY visible academic body text — everything
    else blanked to equal-length spaces so original line/column offsets are preserved.

    What gets blanked (and why):
      - <style>...</style> / <script>...</script>  — code, not claims (CSS class names
        like .bv / letters in JS would be massive false positives).
      - <aside class="notes">...</aside>  — speaker notes, not the visible academic text
        this gate is about; lint the slides, not the script.
      - <em>...</em> / <i>...</i>  — already italic, i.e. ALREADY CORRECT. Blanking them
        is the whole point: what remains are the *un-italicized* candidates.
      - every HTML TAG itself (<h1>, <p>, <b ...>, attributes)  — so a tag name like
        <h1> never exposes a bare 'h', and a class="b1" attribute never reads as a stat.
        This was the v1 bug: leaving tags in matched letters inside tag names.

    The order matters: kill big blocks first, then inline italic spans, then bare tags."""
    def blank(m):
        # preserve newlines so line numbers stay aligned; everything else -> space
        return "".join("\n" if ch == "\n" else " " for ch in m.group(0))

    t = text
    t = re.sub(r"<style\b[^>]*>.*?</style>", blank, t, flags=re.DOTALL | re.IGNORECASE)
    t = re.sub(r"<script\b[^>]*>.*?</script>", blank, t, flags=re.DOTALL | re.IGNORECASE)
    t = re.sub(r"<aside\b[^>]*\bnotes\b[^>]*>.*?</aside>", blank, t, flags=re.DOTALL | re.IGNORECASE)
    t = re.sub(r"<em\b[^>]*>.*?</em>", blank, t, flags=re.DOTALL | re.IGNORECASE)
    t = re.sub(r"<i\b[^>]*>.*?</i>", blank, t, flags=re.DOTALL | re.IGNORECASE)
    # finally blank every remaining tag (opening, closing, self-closing, with attrs)
    t = re.sub(r"<[^>]+>", blank, t)
    return t


def find_suspects(raw, symbols, abbrev, greek_warn):
    """Yield (line_no, symbol, context, kind) for bare statistic symbols."""
    # Unescape entities on the cleaned text so "p &lt; .001" reads as "p < .001".
    scan = html.unescape(strip_for_scan(raw))
    lines = scan.splitlines()
    raw_lines = raw.splitlines()
    abbrev_upper = {a.upper() for a in abbrev}

    # A symbol is "in statistical context" if within ~12 chars there is a comparison
    # operator or a digit (incl. full-width forms). This separates "N = 565" (flag) from
    # prose "N". A leading decimal point (= .18, < .001) also counts.
    ctx = re.compile(r"[=<>＜＞＝]|\d|(?<=[ (])\.\d")

    for i, line in enumerate(lines):
        # Skip lines that are clearly inside <style> or <script> — crude but effective.
        # (We only care about visible text; tags were left in place so attributes can
        #  carry letters, but those rarely sit in statistical context.)
        for sym in symbols:
            # word-boundary match so "M" doesn't match inside "Multi"; allow the symbol
            # to be followed by digits/sub only via boundary.
            for m in re.finditer(r"(?<![A-Za-z])" + re.escape(sym) + r"(?![A-Za-z])", line):
                start, end = m.start(), m.end()
                window = line[max(0, start - 12):min(len(line), end + 12)]
                if not ctx.search(window):
                    continue  # not in a statistical context; skip (avoid prose false hits)
                # Exempt if this token is actually the head of a whitelisted abbreviation
                # that happens to start with the symbol (defensive; boundary usually handles it).
                trailing = line[end:end + 6]
                token = (sym + re.match(r"[A-Za-z]*", trailing).group(0)).upper()
                if token in abbrev_upper:
                    continue
                context = html.unescape(raw_lines[i].strip()) if i < len(raw_lines) else window.strip()
                yield (i + 1, sym, context[:160], "latin")

        if greek_warn:
            for m in re.finditer(r"(?<![A-Za-z])(?:Cronbach[^αβ]{0,12})?([αβ])", line):
                # a bare alpha/beta near '=' may be the italic exception (Cronbach's a / std beta)
                start = m.start(1)
                window = line[max(0, start - 14):start + 10]
                if "=" in window or any(c.isdigit() for c in window):
                    context = html.unescape(raw_lines[i].strip()) if i < len(raw_lines) else window.strip()
                    yield (i + 1, m.group(1), context[:160], "greek-exception")


def main():
    ap = argparse.ArgumentParser(description="Lint for un-italicized Latin statistic symbols in deck HTML.")
    ap.add_argument("files", nargs="+", help="HTML file(s) to scan")
    ap.add_argument("--symbols", nargs="*", default=DEFAULT_SYMBOLS,
                    help="single/short Latin statistic symbols that must be italic (default = APA 6.5 set)")
    ap.add_argument("--abbrev", nargs="*", default=DEFAULT_ABBREV,
                    help="multi-letter abbreviations that are upright (per-paper; extend this set)")
    ap.add_argument("--greek-warn", action="store_true",
                    help="also warn on bare alpha/beta near a statistic (Cronbach's a / std beta italic exception)")
    args = ap.parse_args()

    total = 0
    for path in args.files:
        try:
            with open(path, encoding="utf-8") as f:
                raw = f.read()
        except OSError as e:
            print("ERR cannot open %s: %s" % (path, e), file=sys.stderr)
            continue
        hits = list(find_suspects(raw, args.symbols, args.abbrev, args.greek_warn))
        for line_no, sym, context, kind in hits:
            tag = "GREEK?" if kind == "greek-exception" else "BARE"
            print("%s:%d  [%s %s]  %s" % (path, line_no, tag, sym, context))
        total += len(hits)

    if total:
        print("\n%d suspect symbol(s) — confirm by eye: a true statistic glyph here should be in <em>." % total)
        print("(Dismiss any that are prose, not statistics. χ²/η²/abbreviations are exempt by rule.)")
        sys.exit(1)
    print("stat-italic lint: clean (no bare Latin statistic symbols found).")
    sys.exit(0)


if __name__ == "__main__":
    main()
