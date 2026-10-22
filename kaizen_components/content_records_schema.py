"""DDL for content records schema."""

from .execution_records_schema import _CREATOR_CHECK, _HASH_CHECK

# Control and skill stores share the annotation shape and append-only trigger.
ANNOTATION_TABLE_DDL = f"""
    CREATE TABLE IF NOT EXISTS annotation_notes (
        id TEXT PRIMARY KEY,
        target_type TEXT NOT NULL CHECK (length(trim(target_type)) > 0),
        target_id TEXT NOT NULL CHECK (length(trim(target_id)) > 0),
        target_revision_id TEXT,
        line_start INTEGER,
        line_end INTEGER,
        owning_layer TEXT NOT NULL CHECK (
            owning_layer IN ('scope', 'adapt', 'verify', 'manage', 'improve')
        ),
        body TEXT NOT NULL CHECK (length(trim(body)) > 0),
        replaces_annotation_notes_id TEXT,
        created_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK}
    )
    """

ANNOTATION_TRIGGER_DDL = """
    CREATE TRIGGER IF NOT EXISTS annotation_notes_append_only
    BEFORE UPDATE ON annotation_notes
    BEGIN
        SELECT RAISE(ABORT, 'annotations are append-only; insert a replacement that names this row');
    END
    """

CONTENT_DDL = [
    f"""
    CREATE TABLE IF NOT EXISTS content_store (
        id TEXT PRIMARY KEY,
        role TEXT NOT NULL CHECK (role IN ('ingest','digest','skill_digest','vector')),
        scope_kind TEXT NOT NULL CHECK (scope_kind IN ('project','corpus','skill_root')),
        scope_name TEXT NOT NULL CHECK (length(trim(scope_name)) > 0),
        location TEXT NOT NULL CHECK (length(trim(location)) > 0),
        schema_contract TEXT NOT NULL CHECK (length(trim(schema_contract)) > 0),
        publication_posture TEXT NOT NULL CHECK (publication_posture IN ('published','unpublished')),
        current_generation INTEGER NOT NULL DEFAULT 0 CHECK (current_generation >= 0),
        current_digest TEXT CHECK (current_digest IS NULL OR length(current_digest) = 64),
        lineage_store_id TEXT,
        state TEXT NOT NULL CHECK (state IN ('active','retired')),
        retire_reason TEXT CHECK (retire_reason IS NULL OR length(trim(retire_reason)) > 0),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        CHECK ((state = 'retired') = (retire_reason IS NOT NULL))
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_content_store_identity_immutable
    BEFORE UPDATE OF id, role, scope_kind, scope_name, location, schema_contract,
        lineage_store_id, created_at ON content_store
    BEGIN
        SELECT RAISE(ABORT, 'content-store identity is immutable');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_content_store_retire_terminal
    BEFORE UPDATE ON content_store
    WHEN OLD.state = 'retired'
    BEGIN
        SELECT RAISE(ABORT, 'a retired content store is terminal');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_content_store_no_delete
    BEFORE DELETE ON content_store
    BEGIN
        SELECT RAISE(ABORT, 'content-store catalog rows are never deleted');
    END
    """,
    f"""
    CREATE TABLE IF NOT EXISTS content_store_object (
        id TEXT PRIMARY KEY,
        content_store_id TEXT NOT NULL,
        object_key TEXT NOT NULL CHECK (length(trim(object_key)) > 0),
        generation INTEGER NOT NULL CHECK (generation > 0),
        object_sha256 TEXT NOT NULL CHECK (length(object_sha256) = 64),
        store_digest_sha256 TEXT NOT NULL CHECK (length(store_digest_sha256) = 64),
        receipt_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        UNIQUE (content_store_id, object_key, generation)
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_content_store_object_no_update
    BEFORE UPDATE ON content_store_object
    BEGIN
        SELECT RAISE(ABORT, 'content-store object bindings are immutable');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_content_store_object_no_delete
    BEFORE DELETE ON content_store_object
    BEGIN
        SELECT RAISE(ABORT, 'content-store object bindings are immutable');
    END
    """,
    f"""
    CREATE TABLE IF NOT EXISTS content_operation_reconciliation (
        id TEXT PRIMARY KEY,
        receipt_id TEXT NOT NULL,
        reconciliation_number INTEGER NOT NULL CHECK (reconciliation_number > 0),
        observed TEXT NOT NULL CHECK (observed IN
            ('destination_absent','destination_mismatched','destination_matching','already_terminal')),
        outcome TEXT NOT NULL CHECK (outcome IN ('finalized','marked_failed','none')),
        observed_sha256 TEXT CHECK (observed_sha256 IS NULL OR length(observed_sha256) = 64),
        created_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        UNIQUE (receipt_id, reconciliation_number)
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_content_operation_reconciliation_no_update
    BEFORE UPDATE ON content_operation_reconciliation
    BEGIN
        SELECT RAISE(ABORT, 'reconciliation facts are append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_content_operation_reconciliation_no_delete
    BEFORE DELETE ON content_operation_reconciliation
    BEGIN
        SELECT RAISE(ABORT, 'reconciliation facts are append-only');
    END
    """,
    """
    CREATE TABLE IF NOT EXISTS config_sync (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        source_document TEXT NOT NULL CHECK (source_document = 'configuration.toml'),
        source_sha256 TEXT NOT NULL CHECK (length(source_sha256) = 64),
        setting_count INTEGER NOT NULL CHECK (setting_count >= 0),
        source_command TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS config_settings (
        sync_id TEXT NOT NULL REFERENCES config_sync(id) ON DELETE CASCADE,
        semantic_key TEXT NOT NULL,
        value_type TEXT NOT NULL CHECK (value_type IN ('integer','real','text','boolean')),
        integer_value INTEGER,
        real_value REAL,
        text_value TEXT,
        boolean_value INTEGER CHECK (boolean_value IS NULL OR boolean_value IN (0, 1)),
        source_document TEXT NOT NULL CHECK (source_document = 'configuration.toml'),
        source_sha256 TEXT NOT NULL CHECK (length(source_sha256) = 64),
        synced_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        CHECK (
            (value_type = 'integer' AND integer_value IS NOT NULL AND real_value IS NULL AND text_value IS NULL AND boolean_value IS NULL)
            OR (value_type = 'real' AND integer_value IS NULL AND real_value IS NOT NULL AND text_value IS NULL AND boolean_value IS NULL)
            OR (value_type = 'text' AND integer_value IS NULL AND real_value IS NULL AND text_value IS NOT NULL AND boolean_value IS NULL)
            OR (value_type = 'boolean' AND integer_value IS NULL AND real_value IS NULL AND text_value IS NULL AND boolean_value IS NOT NULL)
        ),
        PRIMARY KEY (sync_id, semantic_key)
    )
    """,
    ANNOTATION_TABLE_DDL,
    ANNOTATION_TRIGGER_DDL,
    f"""
    CREATE TABLE IF NOT EXISTS retrospective (
        id TEXT PRIMARY KEY,
        anchor TEXT NOT NULL CHECK (length(trim(anchor)) > 0),
        notes TEXT NOT NULL CHECK (length(trim(notes)) > 0),
        hypotheses TEXT NOT NULL,
        proposed_changes TEXT NOT NULL,
        replaces_retrospective_id TEXT,
        created_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK}
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS retrospective_append_only
    BEFORE UPDATE ON retrospective
    BEGIN
        SELECT RAISE(ABORT, 'a retrospective is append-only; revise inserts the version that replaces this row');
    END
    """,
    f"""
    CREATE TABLE IF NOT EXISTS irl_prediction (
        id TEXT PRIMARY KEY,
        record_type TEXT NOT NULL CHECK (record_type IN ('goal', 'plan', 'task')),
        record_id TEXT NOT NULL,
        record_revision_id TEXT NOT NULL,
        proposed_change TEXT NOT NULL CHECK (length(trim(proposed_change)) > 0),
        affected_parties TEXT,
        wider_systems TEXT,
        foreseeable_misuse TEXT,
        data_touched TEXT,
        workflow_touched TEXT,
        alternatives TEXT,
        mitigations TEXT,
        controls_monitoring TEXT,
        accountability TEXT,
        reassessment_trigger TEXT,
        evidence TEXT,
        reasoning TEXT NOT NULL CHECK (length(trim(reasoning)) > 0),
        assumptions TEXT NOT NULL CHECK (length(trim(assumptions)) > 0),
        accepted_at TEXT,
        accepted_note TEXT,
        created_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK}
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS irl_prediction_frozen
    BEFORE UPDATE ON irl_prediction
    WHEN OLD.accepted_at IS NOT NULL
        OR NEW.content_hash <> OLD.content_hash
        OR NEW.id <> OLD.id
        OR NEW.record_revision_id <> OLD.record_revision_id
    BEGIN
        SELECT RAISE(ABORT, 'a prediction is frozen once accepted; write a new prediction');
    END
    """,
    """
    CREATE TABLE IF NOT EXISTS irl_prediction_impact (
        prediction_id TEXT NOT NULL,
        impact_order INTEGER NOT NULL CHECK (impact_order >= 1),
        description TEXT NOT NULL CHECK (length(trim(description)) > 0),
        likelihood TEXT NOT NULL CHECK (length(trim(likelihood)) > 0),
        severity TEXT NOT NULL CHECK (length(trim(severity)) > 0),
        PRIMARY KEY (prediction_id, impact_order)
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS irl_prediction_impact_immutable
    BEFORE UPDATE ON irl_prediction_impact
    BEGIN
        SELECT RAISE(ABORT, 'prediction impacts freeze with their prediction');
    END
    """,
    f"""
    CREATE TABLE IF NOT EXISTS irl_observation (
        id TEXT PRIMARY KEY,
        prediction_id TEXT NOT NULL,
        what_happened TEXT NOT NULL CHECK (length(trim(what_happened)) > 0),
        impacts_occurred TEXT,
        impacts_absent TEXT,
        impacts_missed TEXT,
        surprises TEXT,
        created_at TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK}
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS irl_observation_append_only
    BEFORE UPDATE ON irl_observation
    BEGIN
        SELECT RAISE(ABORT, 'observations are append-only history');
    END
    """,
    """
    CREATE TABLE IF NOT EXISTS operation_receipt (
        request_id TEXT PRIMARY KEY,
        operation TEXT NOT NULL,
        action TEXT,
        payload_hash TEXT CHECK (payload_hash IS NULL OR length(payload_hash) = 64),
        state TEXT NOT NULL CHECK (state IN
            ('claimed','prepared','accepted','terminal','completed','finalized','failed')),
        result_id TEXT,
        result_revision_id TEXT,
        result_hash TEXT CHECK (result_hash IS NULL OR length(result_hash) = 64),
        session_id TEXT,
        turn_id TEXT,
        created_model_execution_id TEXT,
        response_code TEXT,
        content_store_id TEXT,
        object_key TEXT,
        input_sha256 TEXT CHECK (input_sha256 IS NULL OR length(input_sha256) = 64),
        expected_output_sha256 TEXT CHECK
            (expected_output_sha256 IS NULL OR length(expected_output_sha256) = 64),
        output_sha256 TEXT CHECK (output_sha256 IS NULL OR length(output_sha256) = 64),
        object_id TEXT,
        reconciliation_facts TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT CHECK (machine_id_hash IS NULL OR
            (length(machine_id_hash) = 64 AND machine_id_hash = lower(machine_id_hash))),
        creator_kind TEXT CHECK (creator_kind IS NULL OR creator_kind IN
            ('human','model','deterministic_tool','service_import')),
        result_json TEXT
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_operation_receipt_identity_immutable
    BEFORE UPDATE OF request_id, operation, payload_hash, created_at, content_store_id,
        object_key, input_sha256, expected_output_sha256 ON operation_receipt
    BEGIN
        SELECT RAISE(ABORT, 'operation-receipt identity is immutable');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_operation_receipt_terminal
    BEFORE UPDATE ON operation_receipt
    WHEN OLD.state NOT IN ('claimed','prepared')
    BEGIN
        SELECT RAISE(ABORT, 'a terminal operation receipt never changes');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_operation_receipt_no_delete
    BEFORE DELETE ON operation_receipt
    WHEN OLD.operation NOT IN ('session/start','session/turn')
    BEGIN
        SELECT RAISE(ABORT, 'operation receipts are never deleted');
    END
    """,
]
