"""Build from two real ACI 318M-25 page splits and answer without any AI."""

from pathlib import Path

import pytest

from engmem.cli import main as cli_main
from engmem.codes.build import build_code_document
from engmem.codes.search import find_entries
from engmem.codes.traverse import traverse
from engmem.store.db import CodeStore

pytestmark = pytest.mark.offline

ROOT = Path(__file__).resolve().parents[2]
PDFS = [
    ROOT / "resources" / "ACI 318M-25-140-150.pdf",
    ROOT / "resources" / "test" / "ACI 318M-25-150-160.pdf",
]
DOC = "ACI318M-25"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not all(p.exists() for p in PDFS):
        pytest.skip("ACI sample PDFs not present")
    db = tmp_path_factory.mktemp("engmem") / "aci.sqlite"
    store = CodeStore(db)
    report = build_code_document(store, DOC, "ACI 318M", "2025", PDFS)
    yield store, report, db
    store.close()


def test_overlapping_page_is_read_once(built):
    _store, report, _db = built
    # Both files contain printed page 150.
    assert report.skipped_duplicate_pages == 1
    assert report.files == 2


def test_clause_text_and_page(built):
    store, _r, _db = built
    clause = store.clause(DOC, "9.6.1.2")
    assert clause.kind == "clause" and clause.parent_id == "9.6.1"
    assert clause.text.startswith("9.6.1.2 As,min shall be the larger of (a) and (b)")
    assert [s.printed_page for s in store.spans(DOC, "9.6.1.2")] == [149]
    assert store.clause(DOC, "R9.6.1.2").kind == "commentary"
    assert store.clause(DOC, "Table 9.6.3.1").parent_id == "9.6.3.1"


def test_heading_with_regular_weight_number_is_found(built):
    store, _r, _db = built
    # "9.3.1" is printed in regular weight followed by a bold space.
    assert store.clause(DOC, "9.3.1") is not None


def test_edges_from_parser(built):
    store, _r, _db = built
    out = {(e.dst_id, e.edge_type) for e in store.outgoing(DOC, "9.5.4.1")}
    assert ("22.7", "refers_to") not in out  # 22.7 is not in these two files
    assert ("9.6.4", "exception_to") in out
    assert {(e.dst_id, e.edge_type) for e in store.outgoing(DOC, "9.6.3.4")} == {
        ("9.5.4.1", "applies_under"),
        ("Table 9.6.3.4", "refers_to"),
    }
    [to_22_7] = [e for e in store.outgoing(DOC, "9.5.4.1") if e.dst_ref == "22.7"]
    # The contents pages are not among these two files, so the page is unknown.
    assert to_22_7.dst_id is None and to_22_7.reason == "unknown_page"


def test_flexure_chain_is_complete(built):
    store, _r, _db = built
    [entry, *_] = find_entries(store, DOC, "minimum flexural reinforcement for beams")
    assert entry.clause_id == "9.6.1"
    chain = traverse(store, DOC, [entry.clause_id])
    assert [n.clause.clause_id for n in chain.nodes] == [
        "9.6.1",
        "9.6.1.1",
        "9.6.1.2",
        "9.6.1.3",
    ]
    assert chain.status == "complete"


def test_shear_chain_reports_missing_pages(built):
    store, _r, _db = built
    chain = traverse(store, DOC, ["9.6.3"])
    assert chain.status == "incomplete"
    assert ("9.5.4.1", "22.7", "unknown_page") in {
        (u.from_id, u.ref, u.reason) for u in chain.unresolved
    }


def test_cli_ask_and_crop(built, tmp_path, capsys):
    _store, _r, db = built
    cli_main(["--db", str(db), "ask", "minimum flexural reinforcement beams"])
    out = capsys.readouterr().out
    assert (
        "Status: COMPLETE" in out and "[9.6.1.3] p. 149" in out and "AI calls: 0" in out
    )
    cli_main(["--db", str(db), "crop", "9.6.1.2", "--out", str(tmp_path)])
    [png] = list(tmp_path.glob("*.png"))
    cli_main(["--db", str(db), "unresolved"])
    assert "unresolved reference(s)" in capsys.readouterr().out
    assert png.stat().st_size > 1000
