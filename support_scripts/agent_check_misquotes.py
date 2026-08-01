"""Deterministic misquote detector for agent/model-reported findings. Advisory, not a hard gate.

Verifies that each finding's quote is a verbatim span of the source file, inside the claimed
line range, and classifies HOW the model mangled the source when it did not (typo-correction,
unicode punctuation folding, HTML-entity decode, whitespace collapse, elision). Flags inform
the user and/or orchestrator, who decide per finding: re-anchor and keep a strong premise with
a minor mangle, or discard and redo only when the result is fabricated/ungrounded. Auto-reject
on flag wastes tokens redoing otherwise-sound results over typo-class misquotes.

Usage:
  python agent_check_misquotes.py --findings findings.json --default-file <path> [--root <dir>]

findings.json: list of objects; recognized keys: id, quote, lines (free text, digits extracted),
file (optional, else --default-file). Extra keys ignored.

Classes:
  OK                verbatim match inside claimed range
  LINE_MISMATCH     verbatim match, but outside claimed range (found lines reported)
  NORMALIZED_MATCH  matches only after listed canonicalizations (model altered source bytes)
  ELIDED_MATCH      quote has .../… gaps; all segments verbatim and in order
  NOT_FOUND         no match under any ladder level; nearest-span diff reported
  FILE_MISSING      cited file does not exist
  NO_QUOTE / WEAK_ANCHOR  missing or too-short quote to anchor a claim

Exit 0 = no flags (WEAK_ANCHOR warns, passes); exit 2 = flags present, investigate before use.
JSON report on stdout.

v1 candidates from first live run (2026-07-21, 50-finding UI/UX contract audit): interpunct
"·" in the punctuation fold; an HTML tag-strip ladder level (models quote rendered text);
literal "\\n" -> newline in quotes; an ELIDED_UNORDERED class for real fragments joined out of
document order.
"""

import argparse
import difflib
import html
import json
import re
import sys
from pathlib import Path

QUOTE_MIN = 12

PUNCT_FOLD = {
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "–": "-", "—": "-", "…": "...", " ": " ",
}


def fold_punct(text):
    for src, dst in PUNCT_FOLD.items():
        text = text.replace(src, dst)
    return text


def collapse_ws(text):
    return re.sub(r"\s+", " ", text).strip()


# Ordered canonicalization ladder; first level that matches names the mangle.
LADDER = [
    ("punct_fold", fold_punct),
    ("entity_decode", lambda t: fold_punct(html.unescape(t))),
    ("ws_collapse", lambda t: collapse_ws(fold_punct(html.unescape(t)))),
]


def load_text(path):
    raw = path.read_bytes().decode("utf-8", errors="replace")
    return raw.replace("\r\n", "\n").replace("\r", "\n")


def line_of(text, index):
    return text.count("\n", 0, index) + 1


def find_all(haystack, needle):
    out, start = [], 0
    while True:
        i = haystack.find(needle, start)
        if i < 0:
            return out
        out.append(i)
        start = i + 1


def claimed_range(lines_field):
    nums = [int(n) for n in re.findall(r"\d+", str(lines_field or ""))]
    return (min(nums), max(nums)) if nums else None


def span_lines(text, start, length):
    return line_of(text, start), line_of(text, start + max(length - 1, 0))


def nearest_diff(text, quote, rng):
    if rng:
        lines = text.split("\n")
        lo = max(rng[0] - 3, 1)
        hi = min(rng[1] + 3, len(lines))
        window = "\n".join(lines[lo - 1:hi])
    else:
        window = text
    ratio = difflib.SequenceMatcher(None, quote, window).ratio()
    diff = list(difflib.unified_diff(
        quote.splitlines(), window.splitlines(),
        fromfile="quote", tofile="source", lineterm="", n=1))
    return {"similarity": round(ratio, 3), "diff": diff[:24]}


def check_one(finding, text):
    quote = finding.get("quote") or ""
    rng = claimed_range(finding.get("lines"))
    entry = {"id": finding.get("id", "?"), "claimed_lines": finding.get("lines")}

    if not quote.strip():
        entry["class"] = "NO_QUOTE"
        return entry
    if len(quote.strip()) < QUOTE_MIN:
        entry["class"] = "WEAK_ANCHOR"
        entry["detail"] = "quote under %d chars matches spuriously" % QUOTE_MIN
        return entry

    qnorm = quote.replace("\r\n", "\n")
    hits = find_all(text, qnorm)
    if hits:
        found = [span_lines(text, h, len(qnorm)) for h in hits]
        entry["found_lines"] = found
        in_range = rng is None or any(a <= rng[1] and b >= rng[0] for a, b in found)
        entry["class"] = "OK" if in_range else "LINE_MISMATCH"
        return entry

    for name, canon in LADDER:
        c_text, c_quote = canon(text), canon(qnorm)
        c_hits = find_all(c_text, c_quote)
        if c_hits:
            entry["class"] = "NORMALIZED_MATCH"
            entry["transforms"] = name
            if name != "ws_collapse":  # ws_collapse destroys line structure; no line claim
                entry["found_lines_approx"] = [line_of(c_text, c_hits[0])]
            return entry

    segments = [s for s in re.split(r"\s*(?:\.{3}|…)\s*", qnorm) if len(s) >= QUOTE_MIN]
    if len(segments) >= 2:
        pos, spans = 0, []
        for seg in segments:
            i = text.find(seg, pos)
            if i < 0:
                spans = None
                break
            spans.append(span_lines(text, i, len(seg)))
            pos = i + len(seg)
        if spans:
            entry["class"] = "ELIDED_MATCH"
            entry["found_lines"] = spans
            return entry

    entry["class"] = "NOT_FOUND"
    entry["nearest"] = nearest_diff(text, qnorm, rng)
    return entry


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--findings", required=True)
    ap.add_argument("--default-file", required=True)
    ap.add_argument("--root", default=".")
    args = ap.parse_args()

    findings = json.loads(Path(args.findings).read_text(encoding="utf-8"))
    root = Path(args.root)
    cache = {}
    results = []
    for f in findings:
        target = f.get("file") or args.default_file
        path = Path(target) if Path(target).is_absolute() else root / target
        key = str(path)
        if key not in cache:
            cache[key] = load_text(path) if path.is_file() else None
        if cache[key] is None:
            results.append({"id": f.get("id", "?"), "class": "FILE_MISSING", "file": key})
            continue
        results.append(check_one(f, cache[key]))

    counts = {}
    for r in results:
        counts[r["class"]] = counts.get(r["class"], 0) + 1
    ok = all(r["class"] in ("OK", "WEAK_ANCHOR") for r in results)
    print(json.dumps({"pass": ok, "counts": counts, "results": results}, indent=2))
    sys.exit(0 if ok else 2)


if __name__ == "__main__":
    main()
