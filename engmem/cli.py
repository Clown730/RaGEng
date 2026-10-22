"""Command line for the code library. No AI calls anywhere in here.

Run from the project root:

    python -m engmem build --doc-id ACI318M-25 --code "ACI 318M" --edition 2025 resources/test resources/ACI*.pdf
    python -m engmem ask "minimum shear reinforcement for beams"
    python -m engmem chain 9.6.1
    python -m engmem search "development length"
    python -m engmem crop 9.6.1.2
    python -m engmem stats
    python -m engmem unresolved

Project register and conversation: see engmem/cli_projects.py.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import json
import sys

from lightrag.ai_call_trace import stage, start_trace

from engmem.cli_projects import add_project_commands
from engmem.codes.answer import chain_as_dict, format_answer
from engmem.codes.build import build_code_document
from engmem.codes.crops import render_crops
from engmem.codes.search import find_entries
from engmem.codes.traverse import traverse
from engmem.store.db import DEFAULT_DB_PATH, CodeStore


def _doc_id(store: CodeStore, requested: str | None) -> str:
    docs = [d["doc_id"] for d in store.docs()]
    if requested:
        if requested not in docs:
            sys.exit(
                f"Unknown code document '{requested}'. Built: {', '.join(docs) or 'none'}"
            )
        return requested
    if len(docs) == 1:
        return docs[0]
    if not docs:
        sys.exit("No code documents built yet. Run: python -m engmem build ...")
    sys.exit(f"Several code documents built; pass --doc. Built: {', '.join(docs)}")


def _label(store: CodeStore, doc_id: str) -> str:
    d = store.doc(doc_id)
    return f"{d['code']} ({d['edition']})" if d else doc_id


def cmd_build(args, store: CodeStore) -> None:
    with start_trace("build", log=False) as trace:
        report = build_code_document(
            store,
            args.doc_id,
            args.code,
            args.edition,
            args.pdfs,
            title=args.title,
            amendment=args.amendment,
            national_annex=args.national_annex,
        )
    print(f"Built {report.doc_id} from {report.files} file(s), {report.pages} page(s)")
    print(f"  clauses by kind: {report.counts}")
    print(f"  unresolved references by reason: {report.unresolved_by_reason}")
    print(f"  overlapping pages skipped: {report.skipped_duplicate_pages}")
    print(
        f"  pages without a printed page number (cover, blank): {report.pages_without_number}"
    )
    print(
        f"  lines before the first clause (cover, foreword, contents): {report.orphan_lines}"
    )
    print(
        f"  figure labels and captions left out of clause text: {report.figure_lines}"
    )
    print(trace.summary())


def cmd_stats(args, store: CodeStore) -> None:
    for d in store.docs():
        print(f"{d['doc_id']}: {d['code']} {d['edition']} (built {d['built_at']})")
        print(f"  {store.counts(d['doc_id'])}")
        print(f"  unresolved by reason: {store.unresolved_by_reason(d['doc_id'])}")


def cmd_unresolved(args, store: CodeStore) -> None:
    doc_id = _doc_id(store, args.doc)
    rows = store.conn.execute(
        "SELECT src_id, dst_ref, reason, evidence FROM clause_edge"
        " WHERE doc_id = ? AND dst_id IS NULL ORDER BY reason, src_id",
        (doc_id,),
    ).fetchall()
    for r in rows:
        print(f"{r['src_id']} -> {r['dst_ref']}  [{r['reason']}]")
        print(f"    {(r['evidence'] or '')[:160]}")
    print(f"{len(rows)} unresolved reference(s)")


def cmd_search(args, store: CodeStore) -> None:
    doc_id = _doc_id(store, args.doc)
    for c in find_entries(store, doc_id, args.question, limit=args.limit):
        print(f"{c.clause_id:<22} {c.kind:<8} {c.match:<10} {c.title or ''}")


def _run_chain(args, store, doc_id, entry_ids, question=None, candidates=None) -> None:
    with start_trace("code_chain", log=False) as trace:
        with stage("traverse"):
            chain = traverse(
                store, doc_id, entry_ids, max_depth=args.depth, max_nodes=args.max_nodes
            )
    if args.json:
        data = chain_as_dict(chain)
        data["timing"] = trace.as_dict()
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return
    print(
        format_answer(
            chain,
            code_label=_label(store, doc_id),
            question=question,
            candidates=candidates,
            include_commentary=args.commentary,
            timings=trace.summary(),
        )
    )


def cmd_chain(args, store: CodeStore) -> None:
    _run_chain(args, store, _doc_id(store, args.doc), args.clause_ids)


def cmd_ask(args, store: CodeStore) -> None:
    doc_id = _doc_id(store, args.doc)
    candidates = find_entries(store, doc_id, args.question)
    if not candidates:
        print(f"No clause in {_label(store, doc_id)} matches: {args.question}")
        return
    entry = [args.entry] if args.entry else [candidates[0].clause_id]
    _run_chain(
        args, store, doc_id, entry, question=args.question, candidates=candidates
    )


def cmd_crop(args, store: CodeStore) -> None:
    doc_id = _doc_id(store, args.doc)
    spans = store.spans(doc_id, args.clause_id)
    if not spans:
        sys.exit(f"No clause {args.clause_id} in {doc_id}")
    stem = f"{doc_id}_{args.clause_id}".replace(" ", "_")
    for path in render_crops(spans, args.out, stem):
        print(path)


def cmd_selftest(args, store: CodeStore) -> None:
    from engmem.codes import selftest

    result = selftest.run(store, _doc_id(store, args.doc), args.limit, args.seed)
    print(selftest.report(result, args.show))


def cmd_review(args, store: CodeStore) -> None:
    from engmem.query.log import review

    print(review(Path(args.db).parent / "weak_questions.jsonl"))


def cmd_bench(args, store: CodeStore) -> None:
    from engmem.projects import bench
    from engmem.projects.store import ProjectStore

    if args.reader:
        from engmem.query.reader import check

        problem = check(args.model)
        if problem:
            sys.exit(f"Reader not run: {problem}")
    projects = ProjectStore(args.db)
    questions = bench.load_questions(args.questions)
    result = bench.run(
        projects,
        questions,
        use_reader=args.reader,
        model=args.model,
        k=args.k,
        prompt=args.prompt,
    )
    print(bench.report(result))
    if args.json:
        Path(args.json).write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
        )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m engmem", description=__doc__.splitlines()[0]
    )
    p.add_argument(
        "--db", default=str(DEFAULT_DB_PATH), help="SQLite file (default: %(default)s)"
    )
    sub = p.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build", help="parse code PDFs into clauses and links")
    b.add_argument("pdfs", nargs="+", help="PDF files or folders of page-range splits")
    b.add_argument("--doc-id", required=True, help="e.g. ACI318M-25")
    b.add_argument("--code", required=True, help='e.g. "ACI 318M"')
    b.add_argument("--edition", required=True, help="e.g. 2025")
    b.add_argument("--title")
    b.add_argument("--amendment")
    b.add_argument("--national-annex")
    b.set_defaults(func=cmd_build)

    s = sub.add_parser("stats", help="what is built")
    s.set_defaults(func=cmd_stats)

    def chain_opts(sp):
        sp.add_argument(
            "--doc", help="code document id (needed when several are built)"
        )
        sp.add_argument(
            "--depth", type=int, default=3, help="reference hops (default 3)"
        )
        sp.add_argument("--max-nodes", type=int, default=60)
        sp.add_argument(
            "--commentary", action="store_true", help="include commentary text"
        )
        sp.add_argument("--json", action="store_true")

    u = sub.add_parser("unresolved", help="list references that could not be resolved")
    u.add_argument("--doc")
    u.set_defaults(func=cmd_unresolved)

    bn = sub.add_parser("bench", help="measure open-question search (and reader)")
    bn.add_argument("--questions", default="resources/engmem_bench.json")
    bn.add_argument("--reader", action="store_true", help="also run the local model")
    bn.add_argument("--model", default="qwen3:8b")
    bn.add_argument("--prompt", default="v1", choices=["v1", "v2"])
    bn.add_argument("--k", type=int, default=5, help="passages given to the reader")
    bn.add_argument("--json", help="write the full result here")
    bn.set_defaults(func=cmd_bench)

    w = sub.add_parser("review", help="list questions that were answered weakly")
    w.set_defaults(func=cmd_review)

    t = sub.add_parser("selftest", help="ask the code about its own headings")
    t.add_argument("--doc")
    t.add_argument("--limit", type=int, default=0, help="sample size (0 = all)")
    t.add_argument("--seed", type=int, default=1)
    t.add_argument("--show", type=int, default=25, help="how many misses to list")
    t.set_defaults(func=cmd_selftest)

    q = sub.add_parser("search", help="find entry clauses")
    q.add_argument("question")
    q.add_argument("--doc")
    q.add_argument("--limit", type=int, default=10)
    q.set_defaults(func=cmd_search)

    a = sub.add_parser("ask", help="search, follow links, print cited clauses")
    a.add_argument("question")
    a.add_argument("--entry", help="use this clause instead of the top match")
    chain_opts(a)
    a.set_defaults(func=cmd_ask)

    c = sub.add_parser("chain", help="follow links from given clauses")
    c.add_argument("clause_ids", nargs="+")
    chain_opts(c)
    c.set_defaults(func=cmd_chain)

    r = sub.add_parser(
        "crop", help="save page images of a clause (for equations/tables)"
    )
    r.add_argument("clause_id")
    r.add_argument("--doc")
    r.add_argument("--out", default="data/engmem/crops")
    r.set_defaults(func=cmd_crop)
    add_project_commands(sub)
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    store = CodeStore(args.db)
    try:
        args.func(args, store)
    finally:
        store.close()
