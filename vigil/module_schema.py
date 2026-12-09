"""Additive case-owned storage for module API v2."""

DDL = (
    """CREATE TABLE module_runs (
        case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        id TEXT NOT NULL, module_id TEXT NOT NULL, module_version TEXT NOT NULL,
        manifest TEXT NOT NULL CHECK (json_valid(manifest)),
        scope TEXT NOT NULL CHECK (json_valid(scope)),
        parameters TEXT NOT NULL CHECK (json_valid(parameters)),
        provenance TEXT NOT NULL CHECK (json_valid(provenance)),
        started_at TEXT NOT NULL, ended_at TEXT,
        state TEXT NOT NULL CHECK (state IN ('running','completed','partial','failed','cancelled','interrupted','blocked')),
        CHECK ((state = 'running') = (ended_at IS NULL)),
        PRIMARY KEY (case_id, id)
    )""",
    """CREATE INDEX module_runs_by_case ON module_runs(case_id, ended_at DESC, id)""",
    """CREATE TABLE module_results (
        case_id TEXT NOT NULL, run_id TEXT NOT NULL,
        position INTEGER NOT NULL CHECK (position > 0),
        schema_id TEXT NOT NULL, schema_version INTEGER NOT NULL CHECK (schema_version > 0),
        kind TEXT NOT NULL CHECK (kind IN ('observation','negative','measurement','unavailable','error','partial')),
        target TEXT NOT NULL, examined INTEGER NOT NULL CHECK (examined >= 0),
        total INTEGER CHECK (total >= examined),
        payload TEXT NOT NULL CHECK (json_valid(payload)),
        diagnostic TEXT CHECK (diagnostic IS NULL OR json_valid(diagnostic)),
        PRIMARY KEY(case_id, run_id, position),
        FOREIGN KEY(case_id, run_id) REFERENCES module_runs(case_id, id) ON DELETE CASCADE
    )""",
)

PLAN_DDL = (
    """CREATE TABLE module_plans (
        case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        id TEXT NOT NULL, definition TEXT NOT NULL CHECK (json_valid(definition)),
        scope TEXT NOT NULL CHECK (json_valid(scope)),
        started_at TEXT NOT NULL, ended_at TEXT,
        state TEXT NOT NULL CHECK (state IN ('running','completed','partial','failed','cancelled','interrupted','blocked')),
        CHECK ((state = 'running') = (ended_at IS NULL)),
        PRIMARY KEY (case_id, id)
    )""",
    """CREATE TABLE module_plan_steps (
        case_id TEXT NOT NULL, plan_id TEXT NOT NULL, position INTEGER NOT NULL CHECK (position > 0),
        run_id TEXT NOT NULL,
        PRIMARY KEY (case_id, plan_id, position),
        UNIQUE (case_id, run_id),
        FOREIGN KEY (case_id, plan_id) REFERENCES module_plans(case_id, id) ON DELETE CASCADE,
        FOREIGN KEY (case_id, run_id) REFERENCES module_runs(case_id, id) ON DELETE CASCADE
    )""",
)


ARTIFACT_DDL = (
    """CREATE TABLE module_artifacts (
        case_id TEXT NOT NULL, run_id TEXT NOT NULL,
        id TEXT NOT NULL CHECK (length(id) = 32 AND id NOT GLOB '*[^0-9a-f]*'),
        name TEXT NOT NULL, size INTEGER NOT NULL CHECK (size >= 0),
        sha256 TEXT NOT NULL CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
        created_at TEXT NOT NULL,
        PRIMARY KEY (case_id, id),
        FOREIGN KEY (case_id, run_id) REFERENCES module_runs(case_id, id) ON DELETE CASCADE
    )""",
    "CREATE INDEX module_artifacts_by_run ON module_artifacts(case_id, run_id, id)",
)


REPORT_DDL = (
    """CREATE TABLE module_reports (
        case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        id TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('selected','complete','workflow')),
        plan_id TEXT,
        operator TEXT NOT NULL, created_at TEXT NOT NULL,
        renderer_version TEXT NOT NULL, language TEXT NOT NULL CHECK (language IN ('fr','en')),
        context TEXT NOT NULL CHECK (json_valid(context)),
        PRIMARY KEY (case_id,id),
        FOREIGN KEY (case_id,plan_id) REFERENCES module_plans(case_id,id),
        CHECK ((kind = 'workflow') = (plan_id IS NOT NULL))
    )""",
    """CREATE TABLE module_report_items (
        case_id TEXT NOT NULL, report_id TEXT NOT NULL, position INTEGER NOT NULL CHECK (position > 0),
        run_id TEXT NOT NULL,
        qualifications TEXT NOT NULL CHECK (json_valid(qualifications)),
        notice TEXT CHECK (notice IS NULL OR json_valid(notice)),
        PRIMARY KEY (case_id,report_id,position),
        UNIQUE (case_id,report_id,run_id),
        FOREIGN KEY (case_id,report_id) REFERENCES module_reports(case_id,id) ON DELETE CASCADE,
        FOREIGN KEY (case_id,run_id) REFERENCES module_runs(case_id,id)
    )""",
)


# Generic frozen target registry. A future normalized run uses a separate
# scope descriptor; existing inline-reference runs remain unchanged.
INPUT_DDL = (
    """CREATE TABLE module_run_inputs (
        case_id TEXT NOT NULL, run_id TEXT NOT NULL,
        position INTEGER NOT NULL CHECK(position BETWEEN 1 AND 10000),
        reference TEXT NOT NULL CHECK(length(reference) BETWEEN 1 AND 256),
        context TEXT NOT NULL CHECK(json_valid(context) AND length(CAST(context AS BLOB)) <= 65536),
        PRIMARY KEY(case_id, run_id, position),
        UNIQUE(case_id, run_id, reference),
        FOREIGN KEY(case_id, run_id) REFERENCES module_runs(case_id, id) ON DELETE CASCADE
    )""",
)
