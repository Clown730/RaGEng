"""Shared fixtures for engmem tests: an in-memory store with hand-written clauses."""

import pytest

from engmem.store.db import ClauseRow, CodeStore, EdgeRow

DOC = "TEST-1"


def add(store, cid, kind, text, parent=None, title=None, seq=[0]):
    seq[0] += 1
    store.add_clause(
        ClauseRow(DOC, cid, kind, title, text, parent, seq[0]), context=title or ""
    )
    store.add_span(DOC, cid, 1, 0, 100 + seq[0] % 3, (40.0, 100.0, 300.0, 140.0))


def edge(src, ref, dst, kind="refers_to", reason=None, evidence=None):
    return EdgeRow(src, ref, dst, kind, "parser", reason, evidence)


@pytest.fixture
def store():
    s = CodeStore(":memory:")
    s.reset_doc(DOC, "TEST", "2025")
    s.add_file(DOC, "nofile.pdf", "sha", 1)
    yield s
    s.close()
