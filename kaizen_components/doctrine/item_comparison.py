"""Advisory sequence comparisons retain exact spans and visible authored differences."""

from difflib import SequenceMatcher, unified_diff
import re

TOKEN = re.compile(r"https?://[^\s<>]+|\w+|[^\w\s]", re.UNICODE)
MAX_CHARACTERS = 16000
MAX_PARAGRAPHS = 32


def _tokens(text):
    return [(match.group().casefold(), match.start(), match.end()) for match in TOKEN.finditer(text)]


def _blocks(text):
    yield 0, text
    separators = list(re.finditer(r"\r?\n[ \t]*\r?\n", text))
    if separators:
        start = 0
        for separator in separators[:MAX_PARAGRAPHS - 1]:
            if text[start:separator.start()].strip():
                yield start, text[start:separator.start()]
            start = separator.end()
        if len(separators) < MAX_PARAGRAPHS and text[start:].strip():
            yield start, text[start:]


def compare_bodies(left: str, right: str, *, min_percent=90, min_words=12) -> dict:
    if type(min_percent) is not int or not 1 <= min_percent <= 100 or type(min_words) is not int or min_words < 1:
        raise ValueError("comparison thresholds require an integer percentage and positive shared-word count")
    bounded_left, bounded_right = left[:MAX_CHARACTERS], right[:MAX_CHARACTERS]
    truncated = len(left) > MAX_CHARACTERS or len(right) > MAX_CHARACTERS or \
        len(re.split(r"\r?\n\r?\n", left)) > MAX_PARAGRAPHS or len(re.split(r"\r?\n\r?\n", right)) > MAX_PARAGRAPHS
    matches = []
    for left_offset, left_block in _blocks(bounded_left):
        left_tokens = _tokens(left_block)
        if sum(token[0].isalnum() for token in left_tokens) < min_words:
            continue
        for right_offset, right_block in _blocks(bounded_right):
            right_tokens = _tokens(right_block)
            if not right_tokens or 200 * min(len(left_tokens), len(right_tokens)) < min_percent * (len(left_tokens) + len(right_tokens)):
                continue
            comparison = SequenceMatcher(None, [token[0] for token in left_tokens],
                                          [token[0] for token in right_tokens], autojunk=False)
            if comparison.ratio() * 100 < min_percent:
                continue
            blocks = comparison.get_matching_blocks()
            shared = sum(sum(token[0].isalnum() for token in left_tokens[block.a:block.a + block.size]) for block in blocks)
            if shared < min_words:
                continue
            differences = list(unified_diff(left_block.splitlines(keepends=True), right_block.splitlines(keepends=True),
                                            fromfile="selected", tofile="candidate"))
            match = {"matched_percent": format(comparison.ratio() * 100, ".2f"), "shared_words": shared,
                     "selected_span": [left_offset, left_offset + len(left_block)],
                     "candidate_span": [right_offset, right_offset + len(right_block)],
                     "selected_text": left_block, "candidate_text": right_block,
                     "differences": differences[:60], "differences_truncated": len(differences) > 60}
            matches.append(match)
            if left == right:
                return {"matches": matches, "truncated": truncated}
            if len(matches) == 5:
                return {"matches": matches, "truncated": True}
    return {"matches": matches, "truncated": truncated}
