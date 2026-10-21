-- Code library schema. One row set per code document (code + edition).
-- Original clause text is the authority; everything here points back to the
-- source file, page and bounding box it came from.

CREATE TABLE IF NOT EXISTS code_doc (
    doc_id          TEXT PRIMARY KEY,      -- e.g. 'ACI318M-25'
    code            TEXT NOT NULL,         -- e.g. 'ACI 318M'
    edition         TEXT NOT NULL,         -- e.g. '2025'
    amendment       TEXT,
    national_annex  TEXT,
    title           TEXT,
    built_at        TEXT
);

CREATE TABLE IF NOT EXISTS source_file (
    file_id     INTEGER PRIMARY KEY,
    doc_id      TEXT NOT NULL REFERENCES code_doc(doc_id) ON DELETE CASCADE,
    path        TEXT NOT NULL,
    sha256      TEXT NOT NULL,
    pages       INTEGER NOT NULL,
    UNIQUE (doc_id, sha256)
);

-- Printed pages actually present, so a missing reference can be explained
-- as "page not loaded" rather than "does not exist".
CREATE TABLE IF NOT EXISTS loaded_page (
    doc_id        TEXT NOT NULL,
    printed_page  INTEGER NOT NULL,
    file_id       INTEGER NOT NULL,
    page_index    INTEGER NOT NULL,
    PRIMARY KEY (doc_id, printed_page)
);

-- Table of contents: section -> printed start page (from the code's TOC).
CREATE TABLE IF NOT EXISTS toc_entry (
    doc_id        TEXT NOT NULL,
    section_id    TEXT NOT NULL,
    title         TEXT,
    printed_page  INTEGER NOT NULL,
    PRIMARY KEY (doc_id, section_id)
);

-- kind: chapter | section | clause | table | commentary
CREATE TABLE IF NOT EXISTS clause (
    doc_id      TEXT NOT NULL,
    clause_id   TEXT NOT NULL,
    kind        TEXT NOT NULL,
    title       TEXT,
    text        TEXT NOT NULL DEFAULT '',
    parent_id   TEXT,
    seq         INTEGER NOT NULL,          -- reading order within the document
    PRIMARY KEY (doc_id, clause_id)
);
CREATE INDEX IF NOT EXISTS clause_parent ON clause (doc_id, parent_id);

CREATE TABLE IF NOT EXISTS clause_span (
    doc_id        TEXT NOT NULL,
    clause_id     TEXT NOT NULL,
    file_id       INTEGER NOT NULL,
    page_index    INTEGER NOT NULL,
    printed_page  INTEGER,
    x0 REAL, y0 REAL, x1 REAL, y1 REAL
);
CREATE INDEX IF NOT EXISTS clause_span_id ON clause_span (doc_id, clause_id);

-- edge_type: refers_to | exception_in | exception_to | applies_under
-- (contains is the clause.parent_id column).
-- dst_id is NULL when the reference could not be resolved; reason says why.
CREATE TABLE IF NOT EXISTS clause_edge (
    doc_id      TEXT NOT NULL,
    src_id      TEXT NOT NULL,
    dst_ref     TEXT NOT NULL,             -- as written, e.g. '26.12.8.1(a)'
    dst_id      TEXT,
    edge_type   TEXT NOT NULL,
    method      TEXT NOT NULL,             -- 'parser' (later: 'model', 'human')
    reason      TEXT,                      -- unresolved: page_not_loaded | not_found | not_in_contents | unknown_page
    evidence    TEXT,                      -- sentence the reference came from
    PRIMARY KEY (doc_id, src_id, dst_ref, edge_type)
);
CREATE INDEX IF NOT EXISTS clause_edge_dst ON clause_edge (doc_id, dst_id);

CREATE VIRTUAL TABLE IF NOT EXISTS clause_fts USING fts5(
    doc_id UNINDEXED,
    clause_id UNINDEXED,
    title,
    context,                               -- ancestor titles, e.g. 'Beams > Reinforcement limits'
    text,
    tokenize = 'porter unicode61'
);
