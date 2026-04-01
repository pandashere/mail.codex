CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    cwd TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    latest_session_id TEXT,
    latest_session_is_explicit INTEGER NOT NULL DEFAULT 0,
    archived INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(task_id),
    codex_thread_id TEXT,
    cwd TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    archived INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS commands (
    command_id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL,
    source_sender TEXT NOT NULL,
    request_id TEXT NOT NULL,
    source_message_id TEXT NOT NULL,
    parsed_command_json TEXT NOT NULL,
    status TEXT NOT NULL,
    decision_reason TEXT NOT NULL DEFAULT '',
    result_summary_json TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT,
    UNIQUE (source_sender, request_id)
);

CREATE TABLE IF NOT EXISTS executions (
    execution_id TEXT PRIMARY KEY,
    command_id TEXT NOT NULL REFERENCES commands(command_id),
    session_id TEXT NOT NULL REFERENCES sessions(session_id),
    pid INTEGER,
    process_group_id INTEGER,
    last_message_path TEXT,
    state TEXT NOT NULL,
    exit_reason TEXT,
    report_status TEXT,
    report_payload_json TEXT,
    report_attached_at TEXT,
    report_delivery_status TEXT,
    report_delivery_updated_at TEXT,
    report_delivery_to TEXT,
    report_delivery_request_id TEXT,
    report_delivery_subject TEXT,
    last_event_at TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT
);

CREATE TABLE IF NOT EXISTS execution_reports (
    report_id INTEGER PRIMARY KEY AUTOINCREMENT,
    execution_id TEXT NOT NULL REFERENCES executions(execution_id),
    report_status TEXT,
    report_payload_json TEXT NOT NULL,
    attached_at TEXT NOT NULL,
    source_priority INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_execution_reports_execution_id
    ON execution_reports(execution_id);

CREATE TABLE IF NOT EXISTS runtime_lock (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    active_task_id TEXT,
    active_session_id TEXT,
    active_command_id TEXT,
    active_execution_id TEXT,
    lock_state TEXT NOT NULL,
    heartbeat_at TEXT,
    since TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS controller_state (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    current_task_id TEXT
);
