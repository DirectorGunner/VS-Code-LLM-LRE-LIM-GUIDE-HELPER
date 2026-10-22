#!/usr/bin/env python3
"""Author one span per session call, banking each acceptance so restarts resume mid-document.

A document is accepted only when every span in it is accepted, so a file-at-a-time request is a
conjunction: measured over a fleet run, files of 1 to 5 spans were accepted at 0.74 and files of
36 to 60 at 0.15, while the per-span rate behind both was 0.975. One rejected span discards the
whole document and re-authors it blind. Authoring one span per call makes each answer small
enough to judge on its own, and banking the accepted text means a restart pays only for spans
that never passed.

The bank lives beside the campaign it serves and holds nothing the engine owns. It is keyed by
the source digest, so an edited source invalidates every banked span for that document.

When the engine rejects an assembled document it names the spans it rejected. Only those leave
the bank. A rejection the verifier could not attribute to one span is a statement about the
document, so it empties the bank instead, because there is nothing narrower to aim at.
"""

from __future__ import annotations

import json
import os
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable

from authoring_contract import (
    attach_repair_context,
    count_refusal,
    defects,
    engine_defects,
    prompt_text,
    repair_defects,
    repair_text,
)
from kaizen_components.json_text import json_text

BANK_DIRECTORY = "spans"
SCHEMA_VERSION = 1


class SpanBank:
    """Accepted replacements for one document, durable across restarts.

    The bank stores and forgets on instruction. It does not decide when a document has been
    rejected, because only the caller holding the packet knows that.
    """

    def __init__(
        self, root: Path, rel: str, source_sha256: str, span_ids: list[str], *, content_identity: str | None = None
    ) -> None:
        self.root = root
        self.rel = rel
        self.source_sha256 = source_sha256
        self.span_ids = list(span_ids)
        self.content_identity = content_identity
        self._displaced_bytes = None
        self.path = (
            root / BANK_DIRECTORY / f"{sha256(rel.encode('utf-8')).hexdigest()[:32]}.json"
        )
        self.accepted: dict[str, str] = {}
        self.rejections = 0
        self.evicted = 0
        self.reused = 0
        self._load()

    @property
    def complete(self) -> bool:
        return len(self.accepted) >= len(self.span_ids)

    def _load(self) -> None:
        try:
            raw = self.path.read_bytes()
            value = json.loads(raw.decode("utf-8"))
        except (OSError, UnicodeError, ValueError):
            return
        if not isinstance(value, dict) or value.get("source_sha256") != self.source_sha256:
            # The document changed under the bank, so nothing banked describes it any more.
            self._displaced_bytes = raw
            return
        if self.content_identity is not None and value.get("content_identity") != self.content_identity:
            self._displaced_bytes = raw
            return
        self.rejections = int(value.get("rejections") or 0)
        accepted = value.get("accepted")
        if not isinstance(accepted, dict):
            return
        known = set(self.span_ids)
        self.accepted = {
            key: item
            for key, item in accepted.items()
            if key in known and isinstance(item, str) and item
        }
        self.reused = len(self.accepted)

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self._displaced_bytes is not None:
            retained = self.path.parent / "history" / f"{sha256(self._displaced_bytes).hexdigest()}.json"
            retained.parent.mkdir(exist_ok=True)
            try:
                with retained.open("xb") as stream:
                    stream.write(self._displaced_bytes)
            except FileExistsError:
                if retained.read_bytes() != self._displaced_bytes:
                    raise ValueError("span-bank history identity mismatch")
            self._displaced_bytes = None
        payload = {
            "schema_version": SCHEMA_VERSION,
            "rel": self.rel,
            "source_sha256": self.source_sha256,
            "rejections": self.rejections,
            "accepted": self.accepted,
            "content_identity": self.content_identity,
        }
        raw = json_text(payload, indent=2, sort_keys=True) + "\n"
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(raw, encoding="utf-8", newline="\n")
        os.replace(temporary, self.path)

    def accept(self, span_id: str, replacement: str) -> None:
        """Bank one span that passed the deterministic checks."""

        self.accepted[span_id] = replacement
        self._write()

    def accept_group(self, patches) -> None:
        """Persist a validated logical unit atomically, including unchanged short parts."""
        self.accepted.update({patch["span_id"]: patch["replacement_text"] for patch in patches})
        self._write()

    def evict(self, span_ids: list[str]) -> int:
        """Forget the named spans and count the rejection that caused it.

        Everything the engine did not name stays banked, so a document rejected for one span
        pays for one span rather than for all of them.
        """

        removed = [span_id for span_id in span_ids if span_id in self.accepted]
        if not removed:
            return 0
        for span_id in removed:
            del self.accepted[span_id]
        self.evicted += len(removed)
        self.reused = max(0, self.reused - len(removed))
        self.rejections += 1
        self._write()
        return len(removed)

    def clear(self) -> None:
        """Drop every banked span and count the rejection, when nothing narrower is known."""

        if self.accepted:
            self.rejections += 1
        self.accepted = {}
        self.reused = 0
        self._write()


def _replacement(patches: list[dict[str, Any]], span_id: str) -> str | None:
    for patch in patches:
        if str(patch.get("span_id")) == span_id:
            text = patch.get("replacement_text")
            if isinstance(text, str):
                return text
    # A single-span request that answered with one unlabelled patch is still unambiguous.
    if len(patches) == 1 and isinstance(patches[0].get("replacement_text"), str):
        return str(patches[0]["replacement_text"])
    return None


def _reconcile(
    bank: SpanBank, packet: dict[str, Any], spans: list[dict[str, Any]]
) -> tuple[dict[str, list[Any]], list[Any], str]:
    """Bring the bank in line with what the engine said about the last assembled document.

    Returns the per-span reasons the engine gave, so a re-authored span is asked for with the
    complaint attached rather than blind, and the disposition taken, for the measurement record.
    """

    attributed, unattributed = engine_defects(packet, spans)
    if unattributed:
        # The verifier rejected the document without naming a span. Re-authoring one span would
        # reassemble a document the verifier already refused, so every span goes back.
        bank.clear()
        return attributed, unattributed, "cleared-unattributed"
    if attributed:
        bank.evict(sorted(attributed))
        return attributed, [], "evicted"
    if bank.complete:
        # A full bank arriving with no complaint means the assembled document was refused
        # somewhere that left no findings on this packet. The same bytes would fail the same way.
        bank.clear()
        return {}, [], "cleared-complete"
    return {}, [], "resumed"


def solve_by_span(
    session: Any,
    packet: dict[str, Any],
    task_id: str,
    report: Callable[[int], None],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Author each unbanked span in its own call, then hand back the assembled patch set.

    `session` supplies the call transport: `_call`, `preamble`, `campaign_root`, and
    `args.max_repairs`. `report` receives the count of spans currently banked, which only rises
    within one task, so a monitor reading it never sees progress run backwards.
    """

    if "authoring_units" in packet:
        from kaizen_components.reprose_engine.runners.unit_authoring import solve_by_unit

        return solve_by_unit(session, packet, task_id, report, SpanBank, _reconcile)
    from kaizen_components.reprose_engine.runners.unit_requests import decode_response

    spans = [span for span in (packet.get("spans") or []) if isinstance(span, dict)]
    span_ids = [str(span.get("span_id")) for span in spans]
    bank = SpanBank(
        session.campaign_root,
        str(packet.get("rel")),
        str(packet.get("source_sha256")),
        span_ids,
        content_identity=sha256(json.dumps({
            "catalog": packet.get("content_catalog_sha256"), "parser": packet.get("parser_sha256"),
            "verifier": packet.get("verifier_sha256"), "spans": spans,
        }, sort_keys=True).encode("utf-8")).hexdigest(),
    )
    complaints, document_findings, disposition = _reconcile(bank, packet, spans)
    reused_at_start = len(bank.accepted)
    report(reused_at_start)

    calls: list[dict[str, Any]] = []
    unbanked: dict[str, str] = {}
    unresolved: list[str] = []
    repairs = 0
    # The codes the local checks refuse before each answer is given, reported as inner_codes.
    inner: dict[str, int] = {}
    if document_findings:
        fallback_rows = repair_defects(
            packet, spans, {}, document_findings
        )
        fallback, measurement = session._call(
            repair_text(
                packet,
                fallback_rows,
                session.preamble,
                whole_file=True,
                document_findings=document_findings,
            ),
            task_id,
            "wholefile",
        )
        fallback = decode_response(fallback, packet)
        calls.append(measurement)
        repairs += 1
        fallback_by_id = {
            str(patch.get("span_id")): patch
            for patch in fallback
            if isinstance(patch, dict)
        }
        for span in spans:
            span_id = str(span.get("span_id"))
            patch = fallback_by_id.get(span_id)
            if patch is None or not isinstance(patch.get("replacement_text"), str):
                continue
            candidate = {
                "span_id": span_id,
                "replacement_text": str(patch["replacement_text"]),
            }
            refused = defects([span], [candidate], packet.get("authoring_units"))
            if refused:
                count_refusal(refused, inner)
                unbanked[span_id] = candidate["replacement_text"]
            else:
                bank.accept(span_id, candidate["replacement_text"])
        report(len(bank.accepted))
    for index, span in enumerate(spans):
        span_id = span_ids[index]
        if span_id in bank.accepted:
            continue
        one = {
            "rel": packet.get("rel"),
            "author_contract": packet.get("author_contract"),
            "spans": [span],
            "action": packet.get("action"),
            "findings": packet.get("findings"),
            "rejection": packet.get("rejection"),
        }
        reasons = complaints.get(span_id)
        if span_id in unbanked:
            patches = [
                {"span_id": span_id, "replacement_text": unbanked[span_id]}
            ]
            found = defects([span], patches, packet.get("authoring_units"))
        elif reasons or document_findings:
            # This span is being written again because the engine rejected it. Asking for it the
            # same way that produced the rejection would most likely reproduce the rejection.
            rows = repair_defects(
                one,
                [span],
                {span_id: list(reasons or [])},
                document_findings,
            )
            patches, measurement = session._call(
                repair_text(one, rows, session.preamble),
                task_id,
                f"span{index}e",
            )
            patches = decode_response(patches, one)
            calls.append(measurement)
            found = defects([span], patches, packet.get("authoring_units"))
        else:
            patches, measurement = session._call(
                prompt_text(one, session.preamble), task_id, f"span{index}"
            )
            patches = decode_response(patches, one)
            calls.append(measurement)
            found = defects([span], patches, packet.get("authoring_units"))
        found = attach_repair_context(
            one, found, complaints, document_findings
        )
        count_refusal(found, inner)
        rounds = 0
        while found and rounds < session.args.max_repairs:
            rounds += 1
            repairs += 1
            patches, measurement = session._call(
                repair_text(one, found, session.preamble), task_id, f"span{index}r{rounds}"
            )
            patches = decode_response(patches, one)
            calls.append(measurement)
            found = defects([span], patches, packet.get("authoring_units"))
            found = attach_repair_context(
                one, found, complaints, document_findings
            )
            count_refusal(found, inner)
        text = _replacement(patches, span_id)
        if text is None:
            raise RuntimeError(f"the session returned no patch for span {span_id}")
        if found:
            # Never banked: a span that never passed must be retried, not made permanent.
            unbanked[span_id] = text
            unresolved.append(span_id)
        else:
            bank.accept(span_id, text)
        report(len(bank.accepted))

    ordered = [
        {
            "span_id": span_id,
            "replacement_text": bank.accepted.get(span_id, unbanked.get(span_id, "")),
        }
        for span_id in span_ids
    ]
    missing = [row["span_id"] for row in ordered if not row["replacement_text"]]
    if missing:
        raise RuntimeError(f"no replacement was produced for {len(missing)} span(s)")
    totals = {
        "rel": packet.get("rel"),
        "task_id": task_id,
        "authoring_mode": "span",
        "spans": len(spans),
        "spans_authored": len(spans) - reused_at_start,
        "spans_reused_from_bank": reused_at_start,
        "spans_evicted": bank.evicted,
        "bank_rejections": bank.rejections,
        "bank_disposition": disposition,
        "calls": len(calls),
        "repair_rounds": repairs,
        "inner_codes": dict(sorted(inner.items())),
        "unresolved_spans": len(unresolved),
        "seconds": round(sum(float(row.get("seconds") or 0) for row in calls), 3),
        "input_tokens": sum(int(row.get("input_tokens") or 0) for row in calls),
        "output_tokens": sum(int(row.get("output_tokens") or 0) for row in calls),
        "cache_creation_tokens": sum(int(row.get("cache_creation_tokens") or 0) for row in calls),
        "cache_read_tokens": sum(int(row.get("cache_read_tokens") or 0) for row in calls),
        "rate_at_api_pricing_usd": round(
            sum(float(row.get("rate_at_api_pricing_usd") or 0.0) for row in calls), 6
        ),
    }
    return ordered, totals
