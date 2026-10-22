-- The reprose campaign database at user version 1, the schema the Python and Rust engines both read.
--
-- Times are UTC seconds since the epoch. JSON columns hold canonical JSON text: sorted keys, no spaces,
-- characters as written. Paths are stored in their shown form, never absolute. Deleting a campaign row
-- deletes every row that belongs to it. A shard is numbered from 0, and a campaign without shards keeps
-- every task in shard 0, as do the tasks that span a whole campaign.

PRAGMA user_version = 1;

-- One row per campaign: its name, its shard count, where it stands, and the owner's approval of its candidate.
CREATE TABLE IF NOT EXISTS campaigns (
    campaign_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    skill TEXT NOT NULL,
    -- The number of shards, or NULL when the campaign root is the campaign's own work folder.
    shards INTEGER CHECK (shards IS NULL OR shards >= 1),
    stage TEXT NOT NULL DEFAULT 'authoring'
        CHECK (stage IN ('authoring', 'conforming', 'review', 'deploying', 'complete')),
    -- JSON: the owner's words, the time, and the candidate and task digests they approve.
    approval TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
) STRICT;

-- One row per unit of work. A worker claims a ready task, holds it under a lease its controller renews,
-- and finishes, rejects, sets aside or releases it.
CREATE TABLE IF NOT EXISTS tasks (
    task_id INTEGER PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns (campaign_id) ON DELETE CASCADE,
    shard INTEGER NOT NULL DEFAULT 0 CHECK (shard >= 0),
    kind TEXT NOT NULL
        CHECK (kind IN ('author', 'audit', 'decompose', 'prepare', 'repair', 'review', 'stage', 'deploy')),
    -- The file's path below its campaign root for author and deploy tasks, else the batch or step name.
    subject TEXT NOT NULL,
    -- Manifest order for author tasks, creation order for the others.
    position INTEGER NOT NULL,
    state TEXT NOT NULL DEFAULT 'ready' CHECK (state IN ('ready', 'claimed', 'done', 'set_aside', 'skipped')),
    -- Verifier rejections since the task was last offered fresh; two set it aside.
    verdicts INTEGER NOT NULL DEFAULT 0 CHECK (verdicts >= 0),
    -- Leases lost, runners dead, timeouts and other failures that say nothing about the file.
    environment_failures INTEGER NOT NULL DEFAULT 0 CHECK (environment_failures >= 0),
    -- The claiming worker, '<controller_id>/<worker>', while the task is claimed.
    holder TEXT,
    lease_expires REAL,
    claimed_at REAL,
    finished_at REAL,
    -- The hash of the bytes the task works from, recorded when the task is created or claimed.
    input_sha256 TEXT,
    -- JSON: the completion record of a finished task.
    result TEXT,
    -- JSON: the accepted patches of a finished author task, which the accepted-completion replay reads.
    patches TEXT,
    -- JSON: progress while claimed, the latest rejection, and a step's own facts.
    detail TEXT,
    UNIQUE (campaign_id, shard, kind, subject),
    CHECK ((state = 'claimed') = (holder IS NOT NULL)),
    CHECK ((state = 'claimed') = (lease_expires IS NOT NULL))
) STRICT;

CREATE INDEX IF NOT EXISTS tasks_by_state ON tasks (campaign_id, state, kind, shard, verdicts, position);
CREATE INDEX IF NOT EXISTS tasks_by_holder ON tasks (holder) WHERE holder IS NOT NULL;

-- One row per authoring unit of an author task once a pass has judged it: accepted with the patches that passed,
-- flagged with the findings of its latest refusal for pass two, or set aside as a source defect for the owner.
-- Pass one judges every unit of a file once; pass two works the flagged units alone, so nothing accepted is
-- authored twice.
CREATE TABLE IF NOT EXISTS units (
    campaign_id TEXT NOT NULL REFERENCES campaigns (campaign_id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks (task_id) ON DELETE CASCADE,
    -- The packet's unit id, 'unit-<start>-<end>', stable while the file's source hash holds.
    unit_id TEXT NOT NULL,
    -- The unit's order in the file.
    position INTEGER NOT NULL CHECK (position >= 0),
    state TEXT NOT NULL CHECK (state IN ('accepted', 'flagged', 'set_aside')),
    -- The pass that gave the state: 1, the plow pass, or 2, the triage pass.
    pass_number INTEGER NOT NULL CHECK (pass_number IN (1, 2)),
    -- Model answers judged for this unit so far.
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    -- JSON: the finding codes of the latest refusal, empty for an accepted unit.
    codes TEXT,
    -- JSON: the structured findings of the latest refusal.
    findings TEXT,
    -- JSON: the patches of the unit's editable spans: the accepted ones, or the latest refused ones.
    patches TEXT,
    updated_at REAL NOT NULL,
    PRIMARY KEY (task_id, unit_id)
) STRICT;

CREATE INDEX IF NOT EXISTS units_by_campaign ON units (campaign_id, state, task_id);

-- One row per controller process. A controller is live while its state is not ended and its heartbeat is
-- younger than the stale bound. The workers of live controllers count against the worker budget.
CREATE TABLE IF NOT EXISTS controllers (
    -- '<harness>-<pid>'. A later process with a recycled number replaces the row.
    controller_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns (campaign_id) ON DELETE CASCADE,
    shard INTEGER NOT NULL DEFAULT 0 CHECK (shard >= 0),
    harness TEXT NOT NULL,
    pid INTEGER NOT NULL CHECK (pid > 0),
    -- JSON: the process identity that proves the process is this controller and not a recycled number.
    process_identity TEXT,
    -- JSON: for a controller a launch started, the launch journal entry it bound itself to: the launch ID, the
    -- entry's index and token, the identities of the launched process and of this controller, and how they relate.
    -- Launch reconciliation proves a launched process handed its ownership to this row.
    launcher_binding TEXT,
    workers INTEGER NOT NULL CHECK (workers >= 1),
    state TEXT NOT NULL CHECK (state IN ('running', 'draining', 'ended')),
    stop_requested INTEGER NOT NULL DEFAULT 0 CHECK (stop_requested IN (0, 1)),
    heartbeat_at REAL NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL,
    stop_reason TEXT,
    -- JSON: the effective settings the controller runs with.
    settings TEXT,
    -- JSON: the AI supervisor's model, effort, standing and latest decision.
    supervisor TEXT
) STRICT;

CREATE INDEX IF NOT EXISTS controllers_by_campaign ON controllers (campaign_id, state);

-- What happened: file results, controller starts and ends, supervisor decisions, reprocess and stop requests.
CREATE TABLE IF NOT EXISTS events (
    event_id INTEGER PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns (campaign_id) ON DELETE CASCADE,
    controller_id TEXT,
    task_id INTEGER,
    at REAL NOT NULL,
    kind TEXT NOT NULL,
    -- JSON: the event's facts.
    detail TEXT
) STRICT;

CREATE INDEX IF NOT EXISTS events_by_campaign ON events (campaign_id, kind, event_id);

-- One row per model exchange: a runner's work on one task, one supervisor review, or one conformance role call.
-- A runner reports its usage per task, so a runner row sums the model calls of that task, and its detail counts them.
CREATE TABLE IF NOT EXISTS calls (
    call_id INTEGER PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns (campaign_id) ON DELETE CASCADE,
    controller_id TEXT,
    task_id INTEGER,
    role TEXT NOT NULL CHECK (role IN ('runner', 'supervisor', 'decompose', 'repair', 'review')),
    model TEXT,
    effort TEXT,
    started_at REAL NOT NULL,
    seconds REAL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cache_read_tokens INTEGER,
    cache_creation_tokens INTEGER,
    -- US dollars at API pricing, as the provider reports it.
    cost REAL,
    outcome TEXT,
    -- The shown path of the call's archive folder.
    archive TEXT,
    -- JSON: the call's other facts, such as its error, repair rounds, or the supervisor's stage and action.
    detail TEXT
) STRICT;

CREATE INDEX IF NOT EXISTS calls_by_campaign ON calls (campaign_id, role, call_id);
