"""The six `manage graph` verbs over one selected project. `select` loads the checkout's registered graph or builds a
missing one and reports its freshness with the refresh command, loading only a registration of that checkout whose store
matches it by build project, build facts and sha256 and restoring a missing or mismatched page from that store in the
same call; `search` and `return` compare the registration and the store's build facts without hashing, and a mismatch
denies naming each failed check and the rebuild command; `rebuild` and `reconcile` derive the checkout's store in the
project's data root, at db/graph/knowledge.db for the project's own folder and at db/graph/<checkout id>/knowledge.db
for any other, register it under one db_settings key and write its page under graph/knowledge/<checkout id> there;
`search` and
`return` read the registered store and never build, refusing a checkout without one with the select command as the
required action. Every verb takes --repository, else the active root the harness passes, and every answer names the
project. The graph contains source nodes and calls. Every denial is typed, and a store is located only through its
registration. `select`, `rebuild` and `reconcile` also sweep the data root's checkout folders that no registration names
(orphans.py) and answer what they removed and kept, and a build leaves the data root's codebase wiki out of the graph
when it lies under the checkout. `wiki` checks or regenerates that wiki from the registered store (wiki_service.py)."""

from kaizen_components.language_text import word, command, flag as language_flag
import json
import sqlite3

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import attach_denial
from kaizen_components.message_display import capture
from kaizen_components.hashing import file_sha256
from kaizen_components.paths import named_join, path_in_root, stored_path
from kaizen_components.graph.knowledge import build, chooser, configuration, orphans, page, project, reads, store, wiki
from kaizen_components.graph.knowledge.relationship_contract import VERSION

SNAPSHOT_KEYS = ("built", "head", "dirty", "input_sha256", "revisions", "store_sha256", "page_sha256", "relationship_version")
DERIVE_VERBS = ("rebuild", "reconcile")
SELECT_LEAF = "manage graph select"
BUILD_FACTS = ("built", "head", "dirty", "input_sha256")


def execute(leaf, verb, options, active):
    """One verb over the project the options select, else the active root the caller names."""
    settings = configuration.settings(leaf)
    selected = project.select(options.get("--repository"), active)
    prior = registered(selected)
    if prior is not None:
        selected.identity = project.retain_identity(selected.identity, prior.get("project"))
    if verb in DERIVE_VERBS:
        return derive(verb, settings, selected, active)
    if verb == "select":
        return select(settings, selected, active)
    if verb == "search":
        return search(leaf, options, settings, selected)
    if verb == "return":
        return retrieve(leaf, options, settings, selected)
    if verb == "wiki":
        from kaizen_components.manage import wiki_service

        return wiki_service.execute(leaf, options, settings, selected)
    raise KaizenDenied("DENIED_USAGE", {"leaf": leaf_name(leaf), "required_action": word('runtime.manage.adapters.graph.verbs', verb_select=word('verb.select'), verb_rebuild=word('verb.rebuild'), verb_reconcile=word('verb.reconcile'), verb_search=word('verb.search'), verb_return=word('verb.return'), verb_wiki=word('verb.wiki'))}, exit_code=2)


def _repository_flag(selected):
    """Translate only the known option prefix; preserve the quoted repository value."""
    value = selected.repository_flag()
    prefix = " --repository "
    return " " + language_flag("--repository") + " " + value[len(prefix):] if value.startswith(prefix) else value


def leaf_name(leaf):
    return f"{leaf.family} {leaf.area} {leaf.verb}"


def registered(selected):
    """The checkout's registration, or None when none was written."""
    from kaizen_components import db

    text = db.get_setting(selected.setting)
    return json.loads(text) if text else None


def registrations():
    """Every checkout registration the control database holds."""
    from kaizen_components.database_lifecycle.queries_and_integrity import fetch_all

    return [json.loads(value) for _, value in fetch_all("SELECT key, value FROM db_settings WHERE key LIKE ?", (project.SETTING_PREFIX + "%",))]


def derive(mode, settings, selected, active):
    """Derive source structure and calls, publish its verified artifacts, then rewrite the chooser."""
    from kaizen_components import db

    try:
        report = build.run(selected.root, mode, settings, selected.store_path, selected.page_path, selected.staging,
                           register=lambda text: db.set_setting(selected.setting, text), render=page.render_page, project=selected.identity,
                           read_back=lambda: db.get_setting(selected.setting), exclude=wiki.excluded(selected.root, project.DATA_ROOT))
    except build.PublicationFailed as error:
        raise publication_failed(selected, error) from error
    selected.identity = project.retain_identity(selected.identity, report["project"])
    failures = list(report["failures_after_publication"])
    written = chooser_after_publication(selected, failures)
    return {**report, "project": selected.facts(), "chooser": written, "failures_after_publication": failures,
            "orphans": sweep_orphans(selected)}


def sweep_orphans(selected):
    """Remove the folders of every checkout the data root keeps without a registration, the selected one aside; what was
    removed and what stays, with its reason. A registration's checkout id is read from its setting key."""
    from kaizen_components.database_lifecycle.queries_and_integrity import fetch_all

    keys = fetch_all("SELECT key FROM db_settings WHERE key LIKE ?", (project.SETTING_PREFIX + "%",))
    registered = [key[len(project.SETTING_PREFIX):] for (key,) in keys if key.startswith(project.SETTING_PREFIX)]
    return orphans.sweep(project.DATA_ROOT, registered, keep=(selected.checkout_id,))


def publication_failed(selected, error):
    """The denial of a failed publication: the step, the reason, what holds now and the recovery copies left."""
    action = word('runtime.manage.adapters.graph.publication_retry', value=f'{_repository_flag(selected)}', command_manage_graph_rebuild=command('manage', 'graph', 'rebuild'))
    if not error.consistent:
        action = word('runtime.manage.adapters.graph.recovery_copies', action=f'{action}')
    facts, step = selected.facts(), error.step
    reason = project.error_capture(error.error)
    denied = KaizenDenied("DENIED_GRAPH_PUBLICATION_FAILED", {"project": facts, "step": step, "reason": reason.canonical,
                          "outcome": error.outcome, "consistent": error.consistent, "recovery": error.recovery, "required_action": action}, exit_code=2)
    return attach_denial(denied, reason=reason)


def write_chooser(selected):
    """Write the chooser of the selected checkout's viewer root, listing only the registrations whose page lies under
    that root, so every link resolves beside the chooser. The chooser's tool-root-relative path."""
    listed = [entry for entry in registrations() if entry.get("page_path") and path_in_root(selected.ui_root, named_join(entry["page_path"])[1])]
    chooser.write(listed, selected.chooser_path)
    return stored_path(selected.chooser_path)


def chooser_after_publication(selected, failures):
    """Rewrite the chooser once a publication is complete: its path, or None with the failure added to the failures
    after publication, since the publication stands whatever the chooser write does."""
    try:
        return write_chooser(selected)
    except Exception as error:
        failures.append(word('runtime.manage.adapters.graph.chooser_failed', value=f'{project.error_text(error)}'))
        return None


def store_facts(path):
    """The build facts of the store at the path, or None when it is absent or cannot be read as a graph store."""
    try:
        conn = store.open_readonly(path)
    except store.StoreAbsent:
        return None
    try:
        return {**store.build_facts(conn), "contract_failures": store.contract_failures(conn)}
    except (sqlite3.DatabaseError, TypeError, ValueError, KeyError):
        return None
    finally:
        conn.close()


def store_failures(selected, registration, hashed=False):
    """The checks that fail, by name, between the selected checkout, its registration and its store: the store's
    presence, the registration's checkout and project ids and its store path against the selected checkout's
    own, the store's build project and its build facts (stamp, head, dirty flag and input sha256) against the
    registration's, and, when ``hashed``, the store's sha256 against the registered one."""
    if not selected.store_path.is_file():
        return ["store present"]
    facts = store_facts(selected.store_path)
    registered_project = registration.get("project") or {}
    own = {"store_path": stored_path(selected.store_path)}
    checks = {"registration checkout": all(registered_project.get(key) == selected.identity[key] for key in ("checkout_id", "project_id", "root")),
              "registration paths": all(registration.get(key) == value for key, value in own.items()),
              "store project": facts is not None and facts["project"] == registration.get("project"),
              "store build": facts is not None and all(facts[key] == registration.get(key) for key in BUILD_FACTS)}
    checks["relationship contract"] = (facts is not None and not facts["contract_failures"]
                                       and registration.get("relationship_version") == VERSION)
    if hashed:
        checks["store digest"] = file_sha256(selected.store_path) == registration.get("store_sha256")
    return [name for name, passed in checks.items() if not passed]


def stored_payload(selected):
    conn = store.open_readonly(selected.store_path)
    try:
        return store.load_payload(conn)
    finally:
        conn.close()


def page_failure(selected, registration):
    """The page check that fails, by name, or None: its registered location must be canonical; it must be present
    and carry the registered sha256, or, for a
    registration written before page digests were registered, embed exactly the store's payload."""
    if registration.get("page_path") != stored_path(selected.page_path):
        return "page location"
    if not selected.page_path.is_file():
        return "page present"
    if registration.get("page_sha256") is not None:
        return None if file_sha256(selected.page_path) == registration["page_sha256"] else "page digest"
    try:
        page.verify_page(selected.page_path, stored_payload(selected))
    except (OSError, ValueError, RuntimeError):
        return "page payload"
    return None


def incomplete(leaf, selected, failed):
    """The denial of a graph whose registration or store does not match: each failed check and the rebuild command."""
    action = (word('runtime.manage.adapters.graph.reconcile', value=f'{_repository_flag(selected)}', command_manage_graph_reconcile=command('manage', 'graph', 'reconcile'))
              if failed == ["relationship contract"]
              else word('runtime.manage.adapters.graph.rebuild', value=f'{_repository_flag(selected)}', command_manage_graph_rebuild=command('manage', 'graph', 'rebuild')))
    return KaizenDenied("DENIED_GRAPH_INCOMPLETE", {"leaf": leaf, "project": selected.facts(), "setting": selected.setting, "failed": failed,
                        "required_action": action}, exit_code=2)


def verified(selected, registration):
    """Deny naming each failed check unless the registration belongs to the selected checkout and the store, hashed, to
    the registration; then the page check that fails, or None."""
    failed = store_failures(selected, registration, hashed=True)
    if failed:
        raise incomplete(SELECT_LEAF, selected, failed)
    return page_failure(selected, registration)


def restore(selected):
    """Render the checkout's page again from its verified store and publish it with the registration read back, under
    the build lock, checking the registration, the store and the page again once the lock is held; the publication
    facts, or None when the page needed no restoring by then."""
    from kaizen_components import db

    def current():
        registration = registered(selected)
        if registration is None:
            raise incomplete(SELECT_LEAF, selected, ["registration present"])
        if verified(selected, registration) is None:
            return None
        return registration, stored_payload(selected)

    try:
        return build.restore_page(selected.store_path, selected.page_path, selected.staging, current, lambda text: db.set_setting(selected.setting, text),
                                  lambda: db.get_setting(selected.setting), page.render_page)
    except build.PublicationFailed as error:
        raise publication_failed(selected, error) from error


def select(settings, selected, active):
    """Load the selected checkout's graph when it is registered and present, else build it; then report its snapshot,
    its freshness against its own working tree, the refresh command and the page and chooser paths. A registered graph
    loads only when its registration names the selected checkout and that checkout's own store path and the store matches the
    registration's build project, build facts and sha256; otherwise select denies, naming each failed check and the
    rebuild command. A page whose registered location differs, that is missing or fails its registered sha256, or for a registration without one its
    embedded payload, is rendered again from the verified store and published in the same call, and the state says so.
    A chooser write that fails after the build or the restore published is reported with that publication's failures,
    never raised; after a load, which published nothing, it raises."""
    registration = registered(selected)
    report = restored = None
    if registration is None or not selected.store_path.is_file():
        report = derive("rebuild", settings, selected, active)
        registration = registered(selected)
    elif verified(selected, registration) is not None:
        restored = restore(selected)
        registration = registered(selected)
    assert registration is not None
    conn = store.open_readonly(selected.store_path)
    try:
        facts = store.build_facts(conn)
        held = len(store.revisions(conn))
        extraction = store.revision_extraction(conn, held)
    finally:
        conn.close()
    freshness = reads.freshness(selected.root, facts, settings.get("source_policy"))
    failures = None if restored is None else list(restored["failures"])
    written = report["chooser"] if report is not None else write_chooser(selected) if restored is None else chooser_after_publication(selected, failures)
    answer = {"status": "OK", "state": "built" if report is not None else "page restored" if restored is not None else "loaded", "project": selected.facts(),
              "store": {"path": registration["store_path"], "page": registration["page_path"], "registered": {key: registration.get(key) for key in SNAPSHOT_KEYS}},
              "snapshot": {**facts, "revisions": held, **extraction}, "freshness": freshness, "refresh": word('runtime.manage.adapters.graph.refresh', value=f'{_repository_flag(selected)}', command_manage_graph_reconcile=command('manage', 'graph', 'reconcile')),
              "page": registration["page_path"], "chooser": written,
              "orphans": report["orphans"] if report is not None else sweep_orphans(selected)}
    if report is not None:
        answer["build"] = {key: report[key] for key in ("mode", "store", "page", "phases", "history", "stats", "typescript", "seconds",
                                                         "failures_after_publication")}
    if restored is not None:
        answer["failures_after_publication"] = failures
    return answer


def located(leaf, selected):
    """The selected checkout's registered store opened read-only, with its registration facts; an unregistered or
    missing store denies and names the select command that builds it; a registration or store that does not match
    denies as select does, without hashing the store."""
    registration = registered(selected)
    if registration is None or not selected.store_path.is_file():
        fields = {"leaf": leaf_name(leaf), "project": selected.facts(), "setting": selected.setting,
                  "reason": word('runtime.manage.adapters.graph.registration_missing') if registration is None else word('runtime.manage.adapters.graph.store_missing', store_path=f"{registration['store_path']}")}
        fields["required_action"] = word('runtime.manage.adapters.graph.select', value=f'{_repository_flag(selected)}', command_manage_graph_select=command('manage', 'graph', 'select'))
        raise KaizenDenied("DENIED_GRAPH_STORE_ABSENT", fields, exit_code=2)
    failed = store_failures(selected, registration)
    if failed:
        raise incomplete(leaf_name(leaf), selected, failed)
    conn = store.open_readonly(selected.store_path)
    return conn, {"path": registration["store_path"], "page": registration["page_path"], "registered": {key: registration.get(key) for key in SNAPSHOT_KEYS}}


def positive_integer(options, flag, upper=None, upper_name=None):
    raw = options.get(flag)
    if raw is None:
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 0
    if value < 1 or (upper is not None and value > upper):
        bound = word('runtime.manage.adapters.graph.upper_bound', upper=f'{upper}', upper_name=f'{upper_name}') if upper is not None else ""
        raise KaizenDenied("DENIED_FLAG_VALUE_INVALID", {"flag": flag, "value": raw, "required_action": word('runtime.manage.adapters.graph.positive_integer', flag=f'{language_flag(flag)}', bound=f'{bound}')},
                           exit_code=2)
    return value


def search(leaf, options, settings, selected):
    query, identifier = options.get("--query"), options.get("--id")
    mode = options.get("--mode") or reads.MODES[0]
    if query and identifier:
        raise KaizenDenied("DENIED_ARGUMENT_CONFLICT", {"required_action": word('runtime.manage.adapters.graph.seed_conflict', flag_query=language_flag('--query'), flag_id=language_flag('--id'))}, exit_code=2)
    if not query and not identifier:
        raise KaizenDenied("DENIED_USAGE", {"leaf": leaf_name(leaf), "message": word('runtime.manage.adapters.graph.seed_missing'),
                           "required_action": word('runtime.manage.adapters.graph.seed_required', flag_query=language_flag('--query'), flag_id=language_flag('--id'))}, exit_code=2)
    if mode not in reads.MODES:
        raise KaizenDenied("DENIED_FLAG_VALUE_INVALID", {"flag": "--mode", "value": mode, "allowed": list(reads.MODES),
                           "required_action": word('runtime.manage.adapters.graph.mode', flag_mode=language_flag('--mode'), mode_neighbourhood=word('choice.graph_mode.neighbourhood'), mode_impact=word('choice.graph_mode.impact'))}, exit_code=2)
    limit = positive_integer(options, "--limit", settings["rows_limit"], configuration.key("rows_limit"))
    revision = positive_integer(options, "--revision")
    conn, location = located(leaf, selected)
    try:
        answer = reads.search(conn, selected.root, settings, query=query, anchor=identifier, mode=mode, limit=limit, revision=revision)
    except store.ContractMismatch as error:
        raise incomplete(leaf_name(leaf), selected, ["relationship contract"]) from error
    except reads.NodeAbsent as error:
        raise node_absent(identifier, location, selected) from error
    except reads.RevisionAbsent as error:
        raise revision_absent(revision, error) from error
    finally:
        conn.close()
    return {"status": "OK", "project": selected.facts(), "store": location, **answer}


def node_absent(identifier, location, selected):
    return KaizenDenied("DENIED_RECORD_NOT_FOUND", {"id": identifier, "store": location["path"], "project": selected.facts(),
                        "required_action": word('runtime.manage.adapters.graph.node_missing', value=f'{_repository_flag(selected)}', command_manage_graph_search=command('manage', 'graph', 'search'), flag_query=language_flag('--query'))},
                        exit_code=1)


def revision_absent(revision, error):
    reason = capture(error, conversion="s")
    denied = KaizenDenied("DENIED_FLAG_VALUE_INVALID", {"flag": "--revision", "value": revision, "reason": reason.canonical,
                          "required_action": word('runtime.manage.adapters.graph.revision_missing', flag_revision=language_flag('--revision'))}, exit_code=2)
    return attach_denial(denied, reason=reason)


def retrieve(leaf, options, settings, selected):
    identifier = options.get("--id")
    if not identifier:
        raise KaizenDenied("DENIED_ID_REQUIRED", {"leaf": leaf_name(leaf), "required_action": word('runtime.manage.adapters.graph.id_required', flag_id=language_flag('--id'))}, exit_code=2)
    revision = positive_integer(options, "--revision")
    conn, location = located(leaf, selected)
    try:
        answer = reads.retrieve(conn, selected.root, settings, identifier, revision=revision)
    except store.ContractMismatch as error:
        raise incomplete(leaf_name(leaf), selected, ["relationship contract"]) from error
    except reads.NodeAbsent as error:
        raise node_absent(identifier, location, selected) from error
    except reads.RevisionAbsent as error:
        raise revision_absent(revision, error) from error
    finally:
        conn.close()
    return {"status": "OK", "project": selected.facts(), "store": location, **answer}
