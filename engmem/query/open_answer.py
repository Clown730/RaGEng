"""The answer to an open project question: passages first, a verified summary
only when the local reader is on and its answer passes the source checks.
Every line says where it came from; "not found" never means "does not exist"."""

from __future__ import annotations

from pathlib import Path

from engmem.projects import passages
from engmem.projects.passages import Hit
from engmem.projects.store import ProjectStore
from engmem.query import reader as reader_mod
from engmem.query.markdown import _escape

NOTE = {
    "not_found": "The reader found no direct statement in the top passages.",
    "bad_quote": "A draft answer failed the source check (quote not in the document).",
    "bad_number": "A draft answer failed the source check (a number is not in the quote).",
    "weak_quote": "A draft answer failed the source check (the quote does not match the question).",
    "bad_name": "A draft answer failed the source check (it named something not in the quote).",
    "error": "The local model could not be reached, so only the passages are shown.",
}


def _source(store: ProjectStore, hit: Hit) -> str:
    row = store.project(hit.project_id)
    name = row.name if row else hit.project_id
    return f"{name} · {Path(hit.path).name} · {hit.loc}"


def answer_open(
    store: ProjectStore,
    question: str,
    project_id: str | None,
    use_reader: bool,
    model: str,
    prompt: str,
) -> tuple[str, dict]:
    row = store.project(project_id) if project_id else None
    scope = row.name if row else "all projects"
    drop: set[str] = set()
    if row:
        for alias in row.aliases:
            drop.update(alias.replace("-", " ").split())
    hits = passages.search(store.conn, question, project_id, 5, drop)
    n_pass = store.conn.execute(
        "SELECT COUNT(*) FROM project_passage"
        + (" WHERE project_id = ?" if project_id else ""),
        (project_id,) if project_id else (),
    ).fetchone()[0]
    n_docs = (
        len(store.docs(project_id))
        if project_id
        else store.conn.execute("SELECT COUNT(*) FROM project_doc").fetchone()[0]
    )
    coverage = (
        f"*Searched {n_pass} passages in {n_docs} document(s) of {scope}. "
        "Scanned pages, drawings and images are not searched. Not found here does not "
        "mean it is absent from the project.*"
    )
    meta: dict = {"problem": None}
    out = [f"**{_escape(scope)} · from the documents**", ""]
    if not hits:
        meta["problem"] = "no_passages"
        out += ["No passage matches these words.", "", coverage]
        return "\n".join(out) + "\n", meta
    result = None
    if use_reader:
        terms = passages.question_terms(question, drop)
        result = reader_mod.read(question, hits, model, terms=terms, prompt=prompt)
        meta["verdict"] = result.verdict
        meta["seconds"] = round(result.seconds, 1)
    if result is not None and result.verdict == "verified":
        out.append(_escape(result.answer))
        out.append("")
        for q in result.quotes:
            hit = hits[int(q["n"]) - 1]
            out.append(f"> {_escape(str(q['text']))}  ")
            out.append(f"> *{_escape(_source(store, hit))}*")
            out.append("")
        out.append(
            "*Summary written by the local model from the quotes above. Check the source before relying on it.*"
        )
    else:
        if result is not None:
            meta["problem"] = f"reader_{result.verdict}"
            out += [f"*{NOTE.get(result.verdict, result.verdict)}*", ""]
        if hits[0].covered < hits[0].asked:
            out += [
                "*No passage contains all of your words; these are the closest matches, "
                "so the answer may not be stated.*",
                "",
            ]
        out.append("**Closest passages:**")
        out.append("")
        for hit in hits[:3]:
            out.append(f"> {_escape(hit.text[:420])}  ")
            out.append(f"> *{_escape(_source(store, hit))}*")
            out.append("")
    out += ["", coverage]
    return "\n".join(out) + "\n", meta
