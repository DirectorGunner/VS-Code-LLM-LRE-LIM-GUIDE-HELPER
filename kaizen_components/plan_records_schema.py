"""DDL for plan records schema."""

from .execution_records_schema import _CREATOR_CHECK, _HASH_CHECK

PLAN_DDL = [
    f"""
    CREATE TABLE IF NOT EXISTS goals (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        goal_text TEXT NOT NULL,
        scope_text TEXT NOT NULL,
        assumptions TEXT NOT NULL,
        acceptance_criteria TEXT NOT NULL,
        -- The ids of the plans, programs and research records the goal's work consists of, a JSON
        -- array; each exists when written. Nothing below a goal knows the goal.
        work_ids TEXT NOT NULL,
        -- The record's state lives here, on the head row only; a revision holds content.
        state TEXT NOT NULL CHECK (state IN ('ready','implemented','completed','abandoned')),
        current_revision_id TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        abandon_reason TEXT,
        -- NULL: nothing stands above a goal, so no abandonment cascades onto it. The column keeps
        -- the goal head row in the shape the program and plan head rows share.
        abandoned_by TEXT
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS goal_revision (
        id TEXT PRIMARY KEY,
        goal_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        revision_number INTEGER NOT NULL CHECK (revision_number > 0),
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        goal_text TEXT NOT NULL,
        scope_text TEXT NOT NULL,
        assumptions TEXT NOT NULL,
        acceptance_criteria TEXT NOT NULL,
        -- The work list this revision holds, a JSON array of ids, included in its hash.
        work_ids TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        previous_hash TEXT,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK}
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS plans (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        plan_type TEXT NOT NULL CHECK (plan_type IN ('plan','research')),
        plan_group_id TEXT,
        -- The record's state lives here, on the head row only; a revision holds content.
        state TEXT NOT NULL CHECK (state IN ('ready','progressing','implemented','completed','abandoned')),
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        current_revision_id TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        abandon_reason TEXT,
        -- The id of the record whose abandonment took this one down; NULL for a record abandoned
        -- on its own. A revision of that record returns every plan stamped with its id to the state
        -- its tasks give.
        abandoned_by TEXT,
        -- 0 = model-made, 1 = owner-explicit. Binary; 0 is the safe default so
        -- an unmarked row can never be mistaken for owner authority.
        owner_explicit INTEGER NOT NULL DEFAULT 0 CHECK (owner_explicit IN (0, 1)),
        -- Who may execute this plan. NULL means unassigned.
        executor TEXT CHECK (executor IS NULL OR executor IN ('owner', 'model', 'either')),
        design_spec_json TEXT,
        -- The rules and definitions the record follows: a JSON array of display id and permanent
        -- id pairs, written when the record is created or revised. NULL when none is recorded.
        doctrine_ids TEXT,
        -- The plan's work folder relative to the project data root, as work/<folder name>. Set once
        -- at creation and outside the hashed revision content. NULL only for a record created
        -- before the column existed and not yet bound.
        work_path TEXT,
        -- The number the plan's next created task takes. It only goes up, so a deleted task's number
        -- is never given again. Outside the hashed revision content.
        next_task_number INTEGER NOT NULL DEFAULT 1 CHECK (next_task_number > 0),
        -- Goes up with every write that changes a task's place, so a task listing read in pages
        -- refuses a cursor from before the change. Outside the hashed revision content.
        order_version INTEGER NOT NULL DEFAULT 0 CHECK (order_version >= 0)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS plan_revision (
        id TEXT PRIMARY KEY,
        plan_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        revision_number INTEGER NOT NULL CHECK (revision_number > 0),
        plan_type TEXT NOT NULL CHECK (plan_type IN ('plan','research')),
        plan_group_id TEXT,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        previous_hash TEXT,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        -- 0 = model-made, 1 = owner-explicit. Binary; 0 is the safe default so
        -- an unmarked row can never be mistaken for owner authority.
        owner_explicit INTEGER NOT NULL DEFAULT 0 CHECK (owner_explicit IN (0, 1)),
        -- Who may execute this plan. NULL means unassigned.
        executor TEXT CHECK (executor IS NULL OR executor IN ('owner', 'model', 'either')),
        design_spec_json TEXT,
        -- The rules and definitions the record follows: a JSON array of display id and permanent
        -- id pairs, written when the record is created or revised. NULL when none is recorded.
        doctrine_ids TEXT
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS work_allocation (
        id TEXT PRIMARY KEY,
        -- The allocated folder relative to the project data root, as work/<folder name>. The
        -- allocation is unbound while no plans row holds this path.
        work_path TEXT NOT NULL UNIQUE,
        -- The three or four validated words the folder name carries after its UTC minute stamp.
        words TEXT NOT NULL,
        created_at TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK}
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS plan_request_file (
        plan_id TEXT NOT NULL,
        -- The request file's name in the plan's work folder; a name is consumed once per plan.
        file_name TEXT NOT NULL,
        file_sha256 TEXT NOT NULL CHECK (length(file_sha256) = 64),
        consumed_at TEXT NOT NULL,
        -- The plan revision the file produced, or for a TASK_REVISION file the task revision, since
        -- scope task revise writes no plan revision.
        revision_id TEXT NOT NULL,
        PRIMARY KEY (plan_id, file_name)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY,
        plan_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        task_order INTEGER NOT NULL CHECK (task_order > 0),
        -- The task's permanent number within its plan, given once at creation from the plan's next_task_number.
        -- People and models cite a task by it, and task_order is only its place.
        task_number INTEGER NOT NULL CHECK (task_number > 0),
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        -- The one verb the task performs on its target. NULL action, target, and destination mark
        -- a task created before these columns existed.
        action TEXT CHECK (action IS NULL OR action IN ('create','edit','move','read','query','run','delete')),
        -- The path or command the action applies to, a path in the form stored_path writes.
        target TEXT,
        -- Where a move task's target goes, in stored path form; NULL for every other action.
        destination TEXT,
        -- The sha256 of an edit task's target, written at creation when the target exists then
        -- and again when an earlier task of the plan naming the same file completes.
        file2edit_sha256 TEXT CHECK (file2edit_sha256 IS NULL OR length(file2edit_sha256) = 64),
        -- The UTC time file2edit_sha256 was read.
        file2edit_timestamp TEXT,
        -- The sha256 of a move task's source before the move, compared with the destination at
        -- completion.
        file2move_sha256 TEXT CHECK (file2move_sha256 IS NULL OR length(file2move_sha256) = 64),
        -- The UTC time file2move_sha256 was read.
        file2move_timestamp TEXT,
        -- The task's state lives here, on the head row only; a revision holds content.
        state TEXT NOT NULL CHECK (state IN ('ready','completed','abandoned')),
        current_revision_id TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        abandon_reason TEXT,
        -- The id of the record whose abandonment took this task down; NULL for a task abandoned
        -- on its own. A revision of that record returns every task stamped with its id to ready.
        abandoned_by TEXT
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_task_number_immutable
    BEFORE UPDATE OF task_number ON tasks
    BEGIN
        SELECT RAISE(ABORT, 'a task number is permanent');
    END
    """,
    f"""
    CREATE TABLE IF NOT EXISTS task_revision (
        id TEXT PRIMARY KEY,
        task_id TEXT NOT NULL,
        plan_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        revision_number INTEGER NOT NULL CHECK (revision_number > 0),
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        -- The action, target, and destination this revision holds, as the tasks columns of the
        -- same names; NULL in a revision written before the columns existed.
        action TEXT CHECK (action IS NULL OR action IN ('create','edit','move','read','query','run','delete')),
        target TEXT,
        destination TEXT,
        content_hash TEXT NOT NULL,
        previous_hash TEXT,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK}
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS programs (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        -- The plan group whose plan and research records the program orders; a group holds one program.
        plan_group_id TEXT NOT NULL,
        -- The record's state lives here, on the head row only; a revision holds content.
        state TEXT NOT NULL CHECK (state IN ('ready','progressing','implemented','completed','abandoned')),
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        current_revision_id TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        abandon_reason TEXT,
        -- The id of the record whose abandonment took this one down; NULL for a program abandoned
        -- on its own. A revision of that record returns every record stamped with its id to ready.
        abandoned_by TEXT
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS program_revision (
        id TEXT PRIMARY KEY,
        program_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        revision_number INTEGER NOT NULL CHECK (revision_number > 0),
        plan_group_id TEXT NOT NULL,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        -- The digest of the member manifest this revision holds in program_member.
        member_manifest_hash TEXT NOT NULL CHECK (length(member_manifest_hash) = 64),
        content_hash TEXT NOT NULL,
        previous_hash TEXT,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK}
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS program_member (
        program_revision_id TEXT NOT NULL,
        execution_order INTEGER NOT NULL CHECK (execution_order > 0),
        plan_id TEXT NOT NULL,
        plan_revision_id TEXT NOT NULL,
        PRIMARY KEY (program_revision_id, execution_order),
        UNIQUE (program_revision_id, plan_id),
        UNIQUE (program_revision_id, plan_revision_id)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS program_checkpoint (
        id TEXT PRIMARY KEY,
        program_id TEXT NOT NULL,
        checkpoint_number INTEGER NOT NULL CHECK (checkpoint_number > 0),
        created_at TEXT NOT NULL,
        resume_context TEXT NOT NULL CHECK (length(resume_context) <= 8192),
        content_hash TEXT NOT NULL CHECK (length(content_hash) = 64),
        previous_hash TEXT CHECK (previous_hash IS NULL OR length(previous_hash) = 64),
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        UNIQUE (program_id, checkpoint_number)
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_program_revision_no_update
    BEFORE UPDATE ON program_revision
    BEGIN
        SELECT RAISE(ABORT, 'program revisions are append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_program_revision_no_delete
    BEFORE DELETE ON program_revision
    BEGIN
        SELECT RAISE(ABORT, 'program revisions are append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_program_member_parent_insert
    BEFORE INSERT ON program_member
    WHEN NOT EXISTS (
        SELECT 1 FROM program_revision WHERE id = NEW.program_revision_id
    )
    BEGIN
        SELECT RAISE(ABORT, 'program members require a program revision');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_program_member_target_insert
    BEFORE INSERT ON program_member
    WHEN NOT EXISTS (
        SELECT 1 FROM plan_revision
        WHERE id = NEW.plan_revision_id
          AND plan_id = NEW.plan_id
          AND plan_type IN ('plan','research')
    )
    BEGIN
        SELECT RAISE(ABORT, 'program member revision must belong to its exact plan or research record');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_program_checkpoint_parent_insert
    BEFORE INSERT ON program_checkpoint
    WHEN NOT EXISTS (
        SELECT 1 FROM programs WHERE id = NEW.program_id
    )
    BEGIN
        SELECT RAISE(ABORT, 'program checkpoints require a program');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_program_checkpoint_gapless_insert
    BEFORE INSERT ON program_checkpoint
    WHEN NEW.checkpoint_number != COALESCE(
        (
            SELECT MAX(checkpoint_number) FROM program_checkpoint
            WHERE program_id = NEW.program_id
        ),
        0
    ) + 1
    BEGIN
        SELECT RAISE(ABORT, 'program checkpoint sequence must be gapless');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_program_checkpoint_chain_insert
    BEFORE INSERT ON program_checkpoint
    WHEN NEW.previous_hash IS NOT (
        SELECT content_hash
        FROM program_checkpoint
        WHERE program_id = NEW.program_id
        ORDER BY checkpoint_number DESC
        LIMIT 1
    )
    BEGIN
        SELECT RAISE(ABORT, 'program checkpoint hash chain mismatch');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_program_checkpoint_no_update
    BEFORE UPDATE ON program_checkpoint
    BEGIN
        SELECT RAISE(ABORT, 'program checkpoints are append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_program_checkpoint_no_delete
    BEFORE DELETE ON program_checkpoint
    BEGIN
        SELECT RAISE(ABORT, 'program checkpoints are append-only');
    END
    """,
    f"""
    CREATE TABLE IF NOT EXISTS blocker (
        id TEXT PRIMARY KEY,
        task_revision_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        category TEXT NOT NULL CHECK (category IN ('decision','approval','guidance','dependency','terminal_failure')),
        state TEXT NOT NULL CHECK (state IN ('open','resolved','superseded')),
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        current_event_id TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK}
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS blocker_event (
        id TEXT PRIMARY KEY,
        blocker_id TEXT NOT NULL,
        event_number INTEGER NOT NULL CHECK (event_number > 0),
        created_at TEXT NOT NULL,
        event_kind TEXT NOT NULL CHECK (event_kind IN ('opened','resolved','reopened','superseded')),
        summary TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        previous_hash TEXT,
        model_execution_id TEXT,
        machine_id_hash TEXT NOT NULL {_HASH_CHECK},
        creator_kind TEXT NOT NULL {_CREATOR_CHECK},
        UNIQUE (blocker_id, event_number)
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_goal_revision_no_update
    BEFORE UPDATE ON goal_revision
    BEGIN
        SELECT RAISE(ABORT, 'goal revisions are append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_goal_revision_no_delete
    BEFORE DELETE ON goal_revision
    BEGIN
        SELECT RAISE(ABORT, 'goal revisions are append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_plan_revision_no_update
    BEFORE UPDATE ON plan_revision
    BEGIN
        SELECT RAISE(ABORT, 'plan revisions are append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_plan_revision_no_delete
    BEFORE DELETE ON plan_revision
    BEGIN
        SELECT RAISE(ABORT, 'plan revisions are append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_task_revision_no_update
    BEFORE UPDATE ON task_revision
    BEGIN
        SELECT RAISE(ABORT, 'task revisions are append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_task_revision_no_delete
    BEFORE DELETE ON task_revision
    BEGIN
        SELECT RAISE(ABORT, 'task revisions are append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_blocker_event_no_update
    BEFORE UPDATE ON blocker_event
    BEGIN
        SELECT RAISE(ABORT, 'blocker events are append-only');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_blocker_event_no_delete
    BEFORE DELETE ON blocker_event
    BEGIN
        SELECT RAISE(ABORT, 'blocker events are append-only');
    END
    """,
]
