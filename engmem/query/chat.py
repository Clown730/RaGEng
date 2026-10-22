"""One conversation turn: route, answer from the register or the code
library, and update the saved state. No AI calls."""

from __future__ import annotations

import re

from engmem.codes.friendly import friendly_markdown
from engmem.codes.search import (
    Candidate,
    correct_terms,
    find_entries,
    unknown_words,
)
from engmem.codes.traverse import traverse
from engmem.projects.store import ProjectRow, ProjectStore
from engmem.projects.summary import FIELD_LABELS, project_summary
from engmem.query import answers
from engmem.query.open_answer import answer_open
from engmem.query.router import Intent, route
from engmem.query.state import ConversationState
from engmem.store.db import CodeStore


class Chat:
    def __init__(
        self,
        projects: ProjectStore,
        codes: CodeStore | None = None,
        images: bool = False,
        reader: bool = False,
        reader_model: str = "qwen3:8b",
        reader_prompt: str = "v2",
    ):
        self.projects = projects
        self.codes = codes
        self.images = images  # embed page crops (UI); the terminal prints none
        self.meta: dict = {}  # what the last code answer rested on
        self.reader = reader  # a small local model summarises open answers
        self.reader_model = reader_model
        self.reader_prompt = reader_prompt

    def ask(self, question: str, state: ConversationState) -> tuple[str, Intent]:
        rows = self.projects.projects()
        intent = route(question, rows, state)
        state.turns += 1
        handler = getattr(self, f"_{intent.kind}")
        return handler(question, intent, state, rows), intent

    # ---- handlers -----------------------------------------------------

    def _list_all(self, q, intent, state, rows: list[ProjectRow]) -> str:
        if not rows:
            return "No projects in the register yet. Build it with: python -m engmem projects build <folder>"
        state.set_results([p.project_id for p in rows], {})
        lines = [
            f"{len(rows)} project(s) in the register (? = indicated, not confirmed):"
        ]
        lines += [
            f"  {i}. {answers.one_line(self.projects, p)}"
            for i, p in enumerate(rows, 1)
        ]
        return "\n".join(lines)

    def _filter(self, q, intent, state, rows: list[ProjectRow]) -> str:
        pool_ids = (
            state.results
            if intent.on_previous and state.results
            else [p.project_id for p in rows]
        )
        if intent.on_previous and not state.results:
            return "There is no earlier list to filter. Ask for a list first, e.g. 'show school projects in Dubai'."
        filters = dict(state.filters) if intent.on_previous else {}
        filters.update(intent.filters)
        pool = [p for p in rows if p.project_id in pool_ids]
        groups: dict[str, list[ProjectRow]] = {
            "confirmed": [],
            "indicated": [],
            "mentioned": [],
        }
        unknown: list[ProjectRow] = []
        for p in pool:
            m = answers.matches(self.projects, p, intent.filters)
            (groups[m] if m else unknown).append(p)
        hits = groups["confirmed"] + groups["indicated"]
        state.set_results([p.project_id for p in hits], filters)
        what = answers.describe_filters(filters)
        lines = [
            f"{answers.sentence_case(what)}: {len(hits)} of {len(pool)} project(s) searched."
        ]
        n = 0
        for label, title in (
            ("confirmed", "Confirmed"),
            ("indicated", "Indicated only"),
        ):
            if groups[label]:
                lines.append(f"  {title}:")
                for p in groups[label]:
                    n += 1
                    lines.append(f"    {n}. {answers.one_line(self.projects, p)}")
        if groups["mentioned"]:
            lines.append(
                "  Only mentioned, not established: "
                + ", ".join(p.name for p in groups["mentioned"])
            )
        if unknown:
            lines.append(
                "  Not shown by the documents (unknown, not 'no'): "
                + ", ".join(p.name for p in unknown)
            )
        if hits:
            ask = (
                "'which of those had piles?' or " if "foundation" not in filters else ""
            )
            lines.append(f"  Follow up with e.g. {ask}'details of the first one'.")
        return "\n".join(lines)

    def _fact(self, q, intent, state, rows) -> str:
        p = self._project(intent, state, rows)
        if isinstance(p, str):
            return p
        state.selected_project = p.project_id
        state.last_field = intent.field
        if intent.value_query:
            return answers.yes_no_answer(
                self.projects, p, intent.field, intent.value_query
            )
        max_evidence = 4 if re.search(r"\bdetails?\b", q.lower()) else 2
        return answers.field_answer(
            self.projects,
            p,
            intent.field,
            max_evidence=max_evidence,
            only=intent.only_value,
        )

    def _card(self, q, intent, state, rows) -> str:
        p = self._project(intent, state, rows)
        if isinstance(p, str):
            return p
        state.selected_project = p.project_id
        return answers.card(self.projects, p)

    def _across(self, q, intent, state, rows) -> str:
        field = intent.field
        known: dict[str, list[str]] = {}
        unknown: list[str] = []
        for p in rows:
            fs = project_summary(self.projects.facts(p.project_id)).get(field)
            vals = (
                [v.value for v in fs.values if v.strength == "confirmed"] if fs else []
            )
            if vals:
                for v in vals:
                    known.setdefault(v, []).append(p.name)
            else:
                unknown.append(p.name)
        lines = [
            f"{FIELD_LABELS.get(field, field)} across the register (confirmed values only; "
            f"{len(rows)} project(s), {len(rows) - len(unknown)} with a confirmed value):"
        ]
        for value, names in sorted(known.items(), key=lambda kv: -len(kv[1])):
            lines.append(
                f"  - {value}: {len(names)} of {len(rows)} ({', '.join(names)})"
            )
        if unknown:
            lines.append(f"  Unknown for: {', '.join(unknown)}")
        lines.append(
            "  Counts are over registered projects with confirmed records, not over search hits."
        )
        return "\n".join(lines)

    def _practice(self, q, intent, state, rows) -> str:
        topic = f" for {state.last_code_entry}" if state.last_code_entry else ""
        recorded = ", ".join(FIELD_LABELS[f].lower() for f in FIELD_LABELS)
        return (
            f"Company practice{topic} cannot be stated yet: the register does not record what each "
            "project actually used for that (it needs drawings or calculations). "
            f"Recorded fields: {recorded}. For example: 'concrete grades in our projects' or "
            "'codes used in our projects'. Any 'most projects used X' answer will count verified "
            "project records, with the number of projects stated."
        )

    def _drawing(self, q, intent, state, rows) -> str:
        name = None
        if intent.projects and not intent.projects[0].startswith("?"):
            row = self.projects.project(intent.projects[0])
            name = row.name if row else None
        target = f" for {name}" if name else ""
        return (
            f"No drawings are registered{target} yet. The register holds design basis reports only. "
            "Drawing search (number, title, revision, sheet crop) comes with drawing files."
        )

    def _code(self, q, intent, state, rows) -> str:
        if self.codes is None:
            return "No code library is open."
        docs = self.codes.docs()
        if not docs:
            return "No code documents are built. Run: python -m engmem build ..."
        loaded = {d["doc_id"]: f"{d['code']} ({d['edition']})" for d in docs}
        doc_id = self._pick_code(intent, state, docs)
        if doc_id is None and not intent.code_family:
            return f"Which code and edition? Loaded: {', '.join(loaded.values())}."
        if doc_id is None:
            return f"{intent.code_family} is not loaded. Loaded: {', '.join(loaded.values())}."
        notes: list[str] = []
        if not intent.code_family and state.code_doc != doc_id:
            notes.append(
                f"Using {loaded[doc_id]}, the only code loaded. Say another code to switch."
            )
        state.code_doc = doc_id
        q, fixed = correct_terms(self.codes, doc_id, q)
        candidates = find_entries(self.codes, doc_id, q)
        if fixed:
            notes.append(
                "Read " + ", ".join(f"'{a}' as '{b}'" for a, b in fixed.items()) + "."
            )
        missing = unknown_words(self.codes, doc_id, q)
        if missing:
            notes.append(
                "The code does not use the word "
                + ", ".join(f"'{w}'" for w in missing)
                + ", so it was not searched for."
            )
        top = candidates[0] if candidates else None
        if top and top.match == "member":
            notes.append(
                "You named a member, so this starts from that member's chapter."
            )
        elif top and top.match == "any_word":
            notes.append(
                "No clause heading contains all your words, so this is the closest text "
                "match. Check that the entry clause is what you meant."
            )
        self.meta = {
            "entry": top.clause_id if top else None,
            "match": top.match if top else None,
            "unknown_words": missing,
        }
        if not candidates:
            return f"No clause in {loaded[doc_id]} matches that question."
        state.last_code_entry = candidates[0].clause_id
        if top.kind == "chapter":
            return self._outline(loaded[doc_id], doc_id, top, notes, candidates)
        chain = traverse(self.codes, doc_id, [top.clause_id])
        return friendly_markdown(
            chain,
            code_label=loaded[doc_id],
            question=q,
            candidates=candidates,
            notes=notes,
            show_all=False,
            short_answer=top.match in ("heading", "all_words", "member"),
            images=self.images,
            hint_text=self._hint_text(doc_id, chain),
        )

    def _hint_text(self, doc_id, chain) -> dict[str, str]:
        out: dict[str, str] = {}
        for h in chain.symbol_hints[:5]:
            row = self.codes.clause(doc_id, h.clause_id)
            if row is not None and row.kind not in ("table", "chapter", "section"):
                out[h.clause_id] = row.text
        return out

    def _outline(self, label, doc_id, top, notes, candidates) -> str:
        """The question only reached a whole chapter: list its sections and let
        the user pick, instead of printing dozens of unrelated clauses."""
        lines = [f"**{label}** · Chapter {top.clause_id} {top.title or ''}".rstrip()]
        lines += [f"*{n}*" for n in notes]
        lines += [
            "",
            "I could not find a clause that answers this directly. This chapter covers:",
            "",
        ]
        for ch in self.codes.children(doc_id, top.clause_id):
            if ch.kind in ("section", "clause") and ch.title:
                lines.append(f"- **{ch.clause_id}** {ch.title}")
        others = "; ".join(
            f"{c.clause_id} {c.title or ''}".strip() for c in candidates[1:4]
        )
        if others:
            lines += ["", f"*Other matches: {others}.*"]
        lines += ["", "*Ask about one of these, for example by its heading.*"]
        return "\n".join(lines) + "\n"

    def _code_more(self, q, intent, state, rows) -> str:
        if self.codes is None or not state.code_doc or not state.last_code_entry:
            return "Ask a code question first, then I can show all its clauses."
        doc_id = state.code_doc
        label = next(
            (
                f"{d['code']} ({d['edition']})"
                for d in self.codes.docs()
                if d["doc_id"] == doc_id
            ),
            doc_id,
        )
        entry = self.codes.clause(doc_id, state.last_code_entry)
        chain = traverse(self.codes, doc_id, [state.last_code_entry])
        return friendly_markdown(
            chain,
            code_label=label,
            question=None,
            candidates=[
                Candidate(entry.clause_id, entry.kind, entry.title, 0.0, "entry")
            ]
            if entry
            else None,
            notes=[],
            show_all=True,
            images=self.images,
            hint_text=self._hint_text(doc_id, chain),
        )

    def _open(self, q, intent, state, rows) -> str:
        pid = None
        if intent.projects and not intent.projects[0].startswith("?"):
            pid = intent.projects[0]
        if pid:
            state.selected_project = pid
        text, self.meta = answer_open(
            self.projects, q, pid, self.reader, self.reader_model, self.reader_prompt
        )
        return text

    def _unknown(self, q, intent, state, rows) -> str:
        return (
            "I could not place that question with the rules. Try naming a project "
            "(e.g. 'foundation of DMC'), a filter ('school projects in Dubai'), or a code topic "
            "('minimum shear reinforcement per ACI'). Later, this is where the small model will help."
        )

    # ---- helpers ------------------------------------------------------

    def _project(
        self, intent: Intent, state: ConversationState, rows
    ) -> ProjectRow | str:
        if not intent.projects:
            return "Which project? Name it, or ask for a list first."
        pid = intent.projects[0]
        if pid == "?ordinal":
            n = len(state.results)
            return (
                f"The last list has {n} project(s), so I can't tell which one you mean. "
                "Name the project or pick a number from the list."
            )
        row = self.projects.project(pid)
        return row if row else "That project is not in the register."

    @staticmethod
    def _pick_code(intent: Intent, state: ConversationState, docs) -> str | None:
        if intent.code_family:
            family = intent.code_family.upper().replace(" ", "")
            for d in docs:
                if d["code"].upper().replace(" ", "").startswith(family[:3]):
                    return d["doc_id"]
            return None
        if state.code_doc and any(d["doc_id"] == state.code_doc for d in docs):
            return state.code_doc
        return docs[0]["doc_id"] if len(docs) == 1 else None
