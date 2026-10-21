-- Project register. Facts are never stored without their evidence.

CREATE TABLE IF NOT EXISTS project (
    project_id  TEXT PRIMARY KEY,          -- slug, e.g. 'citizen-school'
    name        TEXT NOT NULL,             -- 'Citizen School'
    aliases     TEXT NOT NULL,             -- JSON list of lowercase names used to recognise it
    built_at    TEXT
);

CREATE TABLE IF NOT EXISTS project_doc (
    project_id  TEXT NOT NULL REFERENCES project(project_id) ON DELETE CASCADE,
    path        TEXT NOT NULL,
    sha256      TEXT NOT NULL,
    units       INTEGER NOT NULL,          -- pages / paragraphs read
    PRIMARY KEY (project_id, path)
);

-- strength: confirmed | indicated | mentioned | rejected
CREATE TABLE IF NOT EXISTS project_fact (
    project_id  TEXT NOT NULL REFERENCES project(project_id) ON DELETE CASCADE,
    field       TEXT NOT NULL,             -- location | building_type | foundation | codes_cited | ...
    value       TEXT NOT NULL,
    strength    TEXT NOT NULL,
    path        TEXT NOT NULL,
    loc         TEXT NOT NULL,             -- 'p. 19' | 'para 61' | 'table 10 row 2'
    quote       TEXT NOT NULL,             -- the sentence the fact came from
    rule        TEXT NOT NULL              -- which rule produced it (later: 'reviewed by <name>')
);
CREATE INDEX IF NOT EXISTS project_fact_field ON project_fact (project_id, field);

CREATE TABLE IF NOT EXISTS conversation (
    conv_id     TEXT PRIMARY KEY,
    state       TEXT NOT NULL,             -- JSON of engmem.query.state.ConversationState
    updated_at  TEXT NOT NULL
);
