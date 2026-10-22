"""CLI commands for the project register and conversation. No AI calls.

python -m engmem projects build resources/DBR
python -m engmem projects show
python -m engmem projects show "Citizen School"
python -m engmem chat "show me school projects in Dubai"      (one turn, state kept)
python -m engmem chat "which of those had piles?"
python -m engmem chat                                          (interactive)
python -m engmem chat --reset
"""

from __future__ import annotations

from pathlib import Path

from lightrag.ai_call_trace import stage, start_trace

from engmem.projects.build import build_projects
from engmem.projects.store import ProjectStore
from engmem.query import answers
from engmem.query.chat import Chat
from engmem.service import reader_settings
from engmem.query.state import ConversationState
from engmem.store.db import CodeStore


def cmd_projects_build(args, codes: CodeStore) -> None:
    store = ProjectStore(args.db)
    try:
        with start_trace("projects_build", log=False) as trace:
            report = build_projects(store, args.folder)
        for name, files in report.projects.items():
            print(f"{name}: {len(files)} document(s), {report.facts[name]} fact(s)")
            for f in files:
                print(f"    {Path(f).name}")
        if report.skipped:
            print(f"Skipped {len(report.skipped)} file(s):")
            for s in report.skipped:
                print(f"    {s}")
        print(trace.summary())
    finally:
        store.close()


def cmd_projects_show(args, codes: CodeStore) -> None:
    store = ProjectStore(args.db)
    try:
        rows = store.projects()
        if not args.name:
            for i, p in enumerate(rows, 1):
                print(f"{i}. {answers.one_line(store, p)}")
            return
        wanted = args.name.lower()
        match = [p for p in rows if wanted in p.aliases or wanted == p.name.lower()]
        if not match:
            print(
                f"No project named '{args.name}'. Known: {', '.join(p.name for p in rows)}"
            )
            return
        print(answers.card(store, match[0]))
    finally:
        store.close()


def cmd_chat(args, codes: CodeStore) -> None:
    store = ProjectStore(args.db)
    try:
        if args.reset:
            store.clear_state(args.conv)
            print(f"Conversation '{args.conv}' cleared.")
            if not args.question:
                return
        chat = Chat(store, codes, **reader_settings())
        if args.question:
            _turn(chat, store, args.conv, " ".join(args.question), args.debug)
            return
        print("Ask about projects or codes. Empty line or 'exit' to stop.")
        while True:
            try:
                q = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not q or q.lower() in ("exit", "quit"):
                break
            _turn(chat, store, args.conv, q, args.debug)
    finally:
        store.close()


def _turn(
    chat: Chat, store: ProjectStore, conv: str, question: str, debug: bool
) -> None:
    state = ConversationState.from_dict(store.load_state(conv))
    with start_trace("chat", log=False) as trace:
        with stage("answer"):
            text, intent = chat.ask(question, state)
    store.save_state(conv, state.to_dict())
    print(text)
    if debug:
        print(
            f"[intent] {intent.kind} {intent.filters or ''} field={intent.field} projects={intent.projects}"
        )
        print(
            f"[state] results={state.results} selected={state.selected_project} code={state.code_doc}"
        )
    print(trace.summary())


def add_project_commands(sub) -> None:
    p = sub.add_parser("projects", help="project register: build from documents, show")
    psub = p.add_subparsers(dest="projects_command", required=True)
    b = psub.add_parser(
        "build", help="read project documents and extract facts with evidence"
    )
    b.add_argument(
        "folder",
        help="folder with one sub-folder per project, or '[Project] file' names",
    )
    b.set_defaults(func=cmd_projects_build)
    s = psub.add_parser("show", help="list projects, or one project's card")
    s.add_argument("name", nargs="?")
    s.set_defaults(func=cmd_projects_show)

    c = sub.add_parser(
        "chat", help="ask about projects or codes; the conversation is remembered"
    )
    c.add_argument("question", nargs="*", help="omit for interactive mode")
    c.add_argument(
        "--conv", default="default", help="conversation name (default: %(default)s)"
    )
    c.add_argument(
        "--reset", action="store_true", help="forget this conversation first"
    )
    c.add_argument(
        "--debug", action="store_true", help="show the routed intent and saved state"
    )
    c.set_defaults(func=cmd_chat)
