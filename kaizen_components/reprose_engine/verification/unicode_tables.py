"""Confusable, bidirectional-control, mojibake, and semantic-risk term tables."""

from __future__ import annotations

import re


_CONFUSABLE_ASCII = {
    "\u0391": "A", "\u0410": "A", "\u0392": "B", "\u0412": "B",
    "\u03f9": "C", "\u0421": "C", "\u0395": "E", "\u0415": "E",
    "\u0397": "H", "\u041d": "H", "\u0399": "I", "\u0406": "I",
    "\u0408": "J", "\u039a": "K", "\u041a": "K", "\u039c": "M",
    "\u041c": "M", "\u039d": "N", "\u039f": "O", "\u041e": "O",
    "\u03a1": "P", "\u0420": "P", "\u0405": "S", "\u03a4": "T",
    "\u0422": "T", "\u03a7": "X", "\u0425": "X", "\u03a5": "Y",
    "\u04ae": "Y", "\u0430": "a", "\u03b1": "a", "\u0441": "c",
    "\u03f2": "c", "\u0435": "e", "\u03b5": "e", "\u0456": "i",
    "\u03b9": "i", "\u0458": "j", "\u043e": "o", "\u03bf": "o",
    "\u0440": "p", "\u03c1": "p", "\u0455": "s", "\u0445": "x",
    "\u03c7": "x", "\u0443": "y", "\u03c5": "y", "\u04cf": "l",
}


_BIDI_CONTROLS = frozenset(
    {
        "\u061c",  # ARABIC LETTER MARK
        "\u200e",  # LEFT-TO-RIGHT MARK
        "\u200f",  # RIGHT-TO-LEFT MARK
        "\u202a",  # LEFT-TO-RIGHT EMBEDDING
        "\u202b",  # RIGHT-TO-LEFT EMBEDDING
        "\u202c",  # POP DIRECTIONAL FORMATTING
        "\u202d",  # LEFT-TO-RIGHT OVERRIDE
        "\u202e",  # RIGHT-TO-LEFT OVERRIDE
        "\u2066",  # LEFT-TO-RIGHT ISOLATE
        "\u2067",  # RIGHT-TO-LEFT ISOLATE
        "\u2068",  # FIRST STRONG ISOLATE
        "\u2069",  # POP DIRECTIONAL ISOLATE
    }
)


_MOJIBAKE_MARKERS = ("\u00c3", "\u00c2", "\u00e2\u20ac", "\u00f0\u0178")


_SEMANTIC_RISK_GROUPS = frozenset(
    {"negation", "default", "order", "limit", "deprecation", "concurrency"}
)


_SEMANTIC_TERM_WORD_RE = re.compile(r"[^\W_]+(?:'[^\W_]+)*", re.UNICODE)
