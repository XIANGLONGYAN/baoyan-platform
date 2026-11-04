#!/usr/bin/env python3
"""
extract_stimuli.py  —  file→file stimulus extraction into window.<DECK>_STIMULI

WHAT  : reads stimulus material from a source file (a .docx appendix, a .csv table, or a
        directory/list of image files) and writes a JS data file that defines a single global
        (window.<DECK>_STIMULI) for an interaction template to load.
INPUT : a source path + a deck name. Source kind is auto-detected by extension (override with --kind).
OUTPUT: a .js file: `window.<DECK>_STIMULI = { ... };`  — ready for <script src> before the template.
WHY   : content safety, file→file (I-4). Sensitive stimulus bodies (bereavement, trauma, suicide
        references; IAPS violent/death imagery) must NOT be typed inline by the agent or pasted into
        HTML. This script is the only thing that touches the sensitive text — it moves bytes from the
        source file to the data file; the agent reviews STRUCTURE, never re-types the BODY. For image
        stimuli, only the PATH LIST is externalized (the HTML never hardcodes filenames either).

        This produces a SKELETON keyed by the declarative schema (trials + manipulations[] +
        stimulus.kind). The agent then fills the paradigm-specific framing/measures BY EDITING THE
        DATA FILE — not by hand-keying stimulus bodies. See references/interactive_components.md §4.

MODE — there is only ONE interaction model: faithful (reconstruct the participant's actual program,
zero results; see references/interactive_components.md §0). meta.mode is always "faithful".
(The old "experiential reveal-the-results" mode is DEPRECATED / an anti-pattern — see §0/§2; this
script no longer emits any norms/curve/tally reveal data.)

TWO PARADIGM REGISTERS — both run this script, but they externalize DIFFERENT things, and the
REASON the script is mandatory differs. Do not assume the SadArt (sensitive-text) workflow is universal:

  (A) TEXT / BODY-bearing stimuli  (e.g. SadArt vignettes: bereavement / trauma prose)
      → trials carry stimulus.kind:"text" with the actual sensitive body in `text`.
      → the script is mandatory BECAUSE it is the only thing that touches the sensitive prose
        (the agent must never hand-key those bodies). Output = window.<DECK>_STIMULI with bodies.
      → consumed by faithful.html (the read-material → measure faithful template).

  (B) PURE-IMAGE / choice-behavior paradigms  (e.g. Grisanzio IAPS: pick-an-image, NO sensitive
      text body to read — the "stimulus" is a picture)
      → emits a CLEAN paired a/b skeleton: trials with a:{armKey,src} / b:{armKey,src} plus
        instructions / practiceTrials / endText / timing. armKey is a DESIGN annotation only
        (the program never renders it — the participant saw a clean image). NO norms / curve /
        tally — those were the deprecated "reveal results" data; results live ONLY on the deck's
        results page. No image bytes are ever read or inlined; the file emits an honest EXTERNAL
        PATH LIST + a data skeleton.
      → the script is STILL run here (so the deck keeps a single source of truth for the trial set
        and the HTML never hardcodes filenames — I-4 is satisfied even though nothing inline is
        sensitive *text*). But it is NOT run "to hide a sensitive body" — there is no text body to
        hide. If a paper has no body-bearing stimulus at all, think of this step as "generate the
        stimuli DATA-FILE skeleton (path list + trial scaffold)", not "extract sensitive prose".
      → consumed by faithful_choice.html (the behavioral-choice faithful template).

USAGE :
  # text appendix (docx) → one trial per heading/paragraph block (faithful.html)
  python extract_stimuli.py --deck grisanzio --src appendix.docx --out interactive/_stimuli.js

  # tabular stimuli (csv with columns: id,source,text[,...]) → one trial per row (faithful.html)
  python extract_stimuli.py --deck sadart --src vignettes.csv --out interactive/_stimuli.js

  # image stimuli, behavioral-choice walkthrough → clean paired a/b skeleton (faithful_choice.html)
  python extract_stimuli.py --deck grisanzio --src images/ --kind images --out interactive/_stimuli_choice.js
"""

import argparse
import csv
import json
import os
import sys
import re


def die(msg):
    print(f"[extract_stimuli] {msg}", file=sys.stderr)
    sys.exit(1)


def deck_global_name(deck):
    # window.<DECK>_STIMULI — uppercase, non-alnum → underscore (e.g. "sad-art" → SAD_ART_STIMULI)
    token = re.sub(r"[^A-Za-z0-9]+", "_", deck).strip("_").upper()
    return f"{token}_STIMULI"


def read_docx_blocks(path):
    """Extract text blocks from a .docx. Each non-empty paragraph run becomes a candidate block;
    consecutive paragraphs are merged within a block until a heading/blank boundary.
    Requires python-docx if available; otherwise falls back to unzip+xml parsing (stdlib only)."""
    try:
        import docx  # python-docx
        doc = docx.Document(path)
        paras = [p.text for p in doc.paragraphs]
    except Exception:
        # stdlib fallback: docx is a zip of xml; pull <w:t> text runs in order
        import zipfile
        import xml.etree.ElementTree as ET
        try:
            with zipfile.ZipFile(path) as z:
                xml = z.read("word/document.xml")
        except Exception as e:
            die(f"could not read docx ({e}); install python-docx for better results")
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        root = ET.fromstring(xml)
        paras = []
        for p in root.iter("{%s}p" % ns["w"]):
            text = "".join(t.text or "" for t in p.iter("{%s}t" % ns["w"]))
            paras.append(text)

    # group paragraphs into blocks separated by blank lines
    blocks, cur = [], []
    for line in paras:
        if line.strip():
            cur.append(line.strip())
        elif cur:
            blocks.append("\n\n".join(cur))
            cur = []
    if cur:
        blocks.append("\n\n".join(cur))
    return blocks


def build_from_text_blocks(blocks):
    """One trial per block, stimulus.kind:"text". Framing/measures are left as TODO for the agent
    to fill IN THE DATA FILE (not by re-typing the body)."""
    trials = []
    for i, body in enumerate(blocks):
        trials.append({
            "id": f"t{i+1}",
            "source": "TODO: source",
            "manipulations": [
                # TODO(agent): declare the real manipulation arms for this paper.
                # SadArt example: {"key":"framing","control":"toggle","arms":[{"id":"art","label":"艺术"},{"id":"non","label":"非艺术"}]}
            ],
            "stimulus": {"kind": "text", "source": "TODO: source", "text": body},
        })
    return trials


def build_from_csv(path):
    """One trial per row. Recognized columns: id, source, text. Any extra columns are kept under
    `extra` so nothing is lost; the agent maps them to manipulations/framing in the data file."""
    trials = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            die("csv has no header row")
        for i, row in enumerate(reader):
            text = (row.get("text") or "").replace("\\n", "\n")
            known = {"id", "source", "text"}
            extra = {k: v for k, v in row.items() if k not in known and v}
            trial = {
                "id": row.get("id") or f"t{i+1}",
                "source": row.get("source") or "TODO: source",
                "manipulations": [],  # TODO(agent): declare arms; extra columns are candidates
                "stimulus": {"kind": "text", "source": row.get("source") or "", "text": text},
            }
            if extra:
                trial["extra"] = extra
            trials.append(trial)
    return trials


def _image_paths(path):
    if os.path.isdir(path):
        return sorted(
            os.path.join(path, n) for n in os.listdir(path)
            if n.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".webp"))
        )
    # treat the argument as a newline/comma list file or a single path
    with open(path, encoding="utf-8") as f:
        return [ln.strip() for ln in re.split(r"[,\n]", f.read()) if ln.strip()]


def build_from_images(path):
    """PURE-IMAGE / behavioral-choice paradigm branch (register B; e.g. Grisanzio IAPS).
    Externalize the PATH LIST only — no image bytes are read or inlined (I-4 for image stimuli).
    There is NO sensitive text body here; the output is an honest external path list + trial skeleton,
    so the deck keeps one source of truth and the HTML never hardcodes filenames.

    Emits the CLEAN paired a/b skeleton that faithful_choice.html consumes — adjacent images paired
    into a/b, each {armKey, src}. armKey is a DESIGN annotation only (the program never renders it —
    the participant saw a clean image; see §0 / I-3a). There is NO norms / curve / tally: those were
    the deprecated "reveal results" data; results live ONLY on the deck's results page, never in the
    program. The agent then fills instructions / practiceTrials / endText / timing in the data file
    (see assets/interactive_template/_stimuli.example.js)."""
    names = _image_paths(path)
    trials = []
    for i in range(0, len(names), 2):
        a = names[i]
        b = names[i + 1] if i + 1 < len(names) else None
        trial = {
            "a": {"armKey": "TODO-arm-a", "src": a},                       # TODO(agent): real armKey (design note only)
            "b": ({"armKey": "TODO-arm-b", "src": b} if b else
                  {"armKey": "TODO-arm-b", "placeholder": "（配对图缺失 / 版权占位）"}),
        }
        trials.append(trial)
    return trials, names


def main():
    ap = argparse.ArgumentParser(description="file→file stimulus extraction into window.<DECK>_STIMULI")
    ap.add_argument("--deck", required=True, help="deck name → window.<DECK>_STIMULI global")
    ap.add_argument("--src", required=True, help="source: .docx | .csv | image dir/list")
    ap.add_argument("--out", required=True, help="output .js path (e.g. interactive/_stimuli.js)")
    ap.add_argument("--kind", choices=["text", "csv", "images", "auto"], default="auto",
                    help="source kind (default: auto-detect by extension)")
    args = ap.parse_args()
    # mode is always faithful — the only interaction model (§0). The deprecated experiential
    # "reveal results" mode no longer exists, so there is no --mode flag.

    if not os.path.exists(args.src):
        die(f"source not found: {args.src}")

    kind = args.kind
    if kind == "auto":
        ext = os.path.splitext(args.src)[1].lower()
        if ext == ".docx":
            kind = "text"
        elif ext == ".csv":
            kind = "csv"
        elif os.path.isdir(args.src):
            kind = "images"
        else:
            die("could not auto-detect kind; pass --kind text|csv|images")

    meta = {"deck": args.deck, "mode": "faithful"}
    image_paths = None
    if kind == "text":
        trials = build_from_text_blocks(read_docx_blocks(args.src))
        # read-material → measure faithful template (faithful.html): trials + measures.
        data = {
            "meta": meta,
            "trials": trials,
            # measures left empty: the agent declares them in the data file (likert / forced-choice /
            # qc) — they are paradigm-specific, not extractable from stimuli.
            "measures": [],
        }
    elif kind == "csv":
        trials = build_from_csv(args.src)
        data = {"meta": meta, "trials": trials, "measures": []}
    elif kind == "images":
        trials, image_paths = build_from_images(args.src)
        # behavioral-choice faithful template (faithful_choice.html): a CLEAN paired-trial program,
        # zero results. The agent fills instructions / practiceTrials / endText (the participant's
        # actual on-screen text) in the data file. NO norms / curve / tally (those were the deprecated
        # "reveal results" data — results live ONLY on the deck's results page; see §0 / I-2).
        data = {
            "meta": meta,
            # palette is only a motif fallback color when an arm has no real image (faithful draws no results).
            "palette": {},  # TODO(agent): {positive, neutral, negative} — paper data-semantic colors, fallback only
            "timing": {"viewMaxMs": 10000},          # TODO(agent): the program's view-cap, if the paper stated one
            "realTotal": len(trials),                # TODO(agent): the REAL trial count (progress shows "n / realTotal")
            "instructions": ["TODO(agent): 被试屏上所读的操作说明，纯第一人称，每行一条（无试次数 / 条件 / 秒数说明）"],
            "practiceTrials": [],                    # TODO(agent): practice trial(s), same {a,b:{armKey,src}} shape
            "trials": trials,
            "endText": "任务结束，谢谢你的参与。",      # TODO(agent): the real end screen the participant saw
        }
    else:
        die(f"unhandled kind: {kind}")

    gname = deck_global_name(args.deck)
    header = (
        "/* AUTO-GENERATED by extract_stimuli.py — stimulus BODIES came from the source file,\n"
        "   not hand-typed (content safety, I-4). Edit STRUCTURE here (manipulations / measures /\n"
        "   framing); do NOT re-key sensitive bodies. The template loads this before its main script. */\n"
    )
    body = f"window.{gname} = " + json.dumps(data, ensure_ascii=False, indent=2) + ";\n"
    # the templates read window.DECK_STIMULI by convention; alias if the deck name differs.
    alias = "" if gname == "DECK_STIMULI" else f"window.DECK_STIMULI = window.{gname};\n"

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(header + body + alias)

    print(f"[extract_stimuli] wrote {len(trials)} trial(s) → {args.out} (window.{gname})")
    if image_paths is not None:
        print(f"[extract_stimuli] PURE-IMAGE paradigm: externalized {len(image_paths)} image PATH(s) "
              "as an honest path list — no bytes inlined, no sensitive text body involved.")
        print("[extract_stimuli] (this step still keeps one source of truth + keeps filenames out of "
              "the HTML — I-4 — even though nothing inline is sensitive text.)")
        print("[extract_stimuli] NEXT: edit the data file to fill instructions / practiceTrials / endText "
              "(the participant's actual on-screen text) — NO results (see _stimuli.example.js).")
    else:
        print("[extract_stimuli] NEXT: edit the data file to declare manipulations + measures "
              "(see assets/interactive_template/_stimuli.example.js).")


if __name__ == "__main__":
    main()
