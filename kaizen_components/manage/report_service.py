"""Create, search and return generated inventory, periodic and topic reports."""

from kaizen_components.language_text import command, flag, word
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.request import _identifier
from kaizen_components.savmi.request import _payload
from kaizen_components.savmi.request import _reject_extra
from kaizen_components.savmi.search_filters import fetch_limit, read_filters


# Reports preserve observed evidence. Speculative fields are refused, never stripped,
# because their author needs the retrospective process record.
_SPECULATION_FIELDS = ("hypothesis", "hypotheses", "proposal", "proposals",
                       "proposed_change", "proposed_changes")


def _report(leaf, verb, options):
    if verb == "create":
        from kaizen_components.manage.reports import make_report

        payload = _payload(options)
        carried = [field for field in _SPECULATION_FIELDS if field in payload]
        if carried:
            raise KaizenDenied(
                "DENIED_REPORT_SPECULATION",
                {"fields": carried,
                 "required_action": word('operation.manage.report.speculation', command_improve_retrospective_create=command('improve', 'retrospective', 'create'))},
                exit_code=2,
            )
        _reject_extra(payload, ("kind", "query", "limit", "scope", "severity", "actionability"))
        return make_report(payload)
    if verb == "search":
        kind = _report_kind(options)
        limit = fetch_limit(options, None, filtered=("--query",))
        return read_filters(_report_search(kind, limit), options, status=False)
    return _report_return(_identifier(leaf, options))


def _generated_kinds() -> tuple[str, ...]:
    """Every kind the generated report store holds."""
    from kaizen_components.manage.reports import REPORT_MAP

    return tuple(REPORT_MAP)


def _report_kind(options):
    kind = options.get("--kind")
    allowed = _generated_kinds()
    if kind is not None and kind not in allowed:
        raise KaizenDenied("DENIED_FLAG_VALUE_INVALID", {"flag": "--kind", "value": kind, "allowed": list(allowed),
            "required_action": word('operation.manage.report.kind_filter', flag_kind=flag('--kind'))}, exit_code=2)
    return kind


def _report_search(kind, limit):
    from kaizen_components.db import fetch_all

    where, parameters = (" WHERE report_type = ?", [kind]) if kind else ("", [])
    if limit:
        parameters.append(limit)
    rows = fetch_all("SELECT id,created_at,report_type,scope,path,summary,content_hash FROM reports" + where +
                     " ORDER BY created_at DESC,id DESC" + (" LIMIT ?" if limit else ""), tuple(parameters))
    columns = ("id", "created_at", "kind", "scope", "path", "summary", "sha256")
    records = [dict(zip(columns, row, strict=True)) for row in rows]
    return {"status": "OK", "records": records, "count": len(records)}


def _report_return(anchor):
    from kaizen_components.db import fetch_one

    row = fetch_one("SELECT id,created_at,report_type,scope,path,summary,content_hash FROM reports WHERE id=?", (anchor,))
    if row is None:
        raise KaizenDenied("DENIED_RECORD_NOT_FOUND", {"id": anchor, "area": "report",
            "required_action": word('operation.manage.report.record_unknown', command_manage_report_search=command('manage', 'report', 'search'))}, exit_code=1)
    columns = ("id", "created_at", "kind", "scope", "path", "summary", "sha256")
    return {"status": "OK", **dict(zip(columns, row, strict=True))}
