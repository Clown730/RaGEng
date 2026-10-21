# engmem: engineering memory, minimum AI

Structured retrieval that sits beside LightRAG (like `calc/`). This first
part is the **code library**: design codes parsed into clauses with
explicit cross-references, followed to the end before anything is answered.
No model is called for building, searching or answering.

## Quick start (from the project root)

```powershell
# 1. Build ACI 318M-25 from the page-range splits (about 5 s, 0 AI calls)
.\.venv\Scripts\python.exe -m engmem build --doc-id ACI318M-25 --code "ACI 318M" --edition 2025 resources\test "resources\ACI 318M-25-140-150.pdf"

# 2. Ask: finds the entry clause, follows links, prints original text + pages
.\.venv\Scripts\python.exe -m engmem ask "minimum flexural reinforcement for beams"
.\.venv\Scripts\python.exe -m engmem ask "minimum shear reinforcement for beams" --commentary

# 3. Other commands
.\.venv\Scripts\python.exe -m engmem search "development length"   # entry candidates only
.\.venv\Scripts\python.exe -m engmem chain 9.6.1 9.6.3             # start from known clauses
.\.venv\Scripts\python.exe -m engmem crop 9.6.1.2                  # page image (equations!)
.\.venv\Scripts\python.exe -m engmem stats
.\.venv\Scripts\python.exe -m engmem unresolved                   # references that could not be resolved
```

Add `--json` to `ask`/`chain` for machine-readable output. The database is
`data\engmem\engmem.sqlite` (git-ignored); `--db` changes it. Rebuilding a
`--doc-id` replaces it completely.

The full book is in `resources\aci_full` (15 parts of 50 pages). Build from
it, or straight from the original PDF:

```powershell
.\.venv\Scripts\python.exe -m engmem build --doc-id ACI318M-25 --code "ACI 318M" --edition 2025 resources\aci_full
```

Full book: 697 numbered pages (plus 5 cover/blank pages), 1,864 clauses,
773 sections, 122 tables, 1,584 commentary blocks, 2,017 links, built in
about 20–35 s with 0 AI calls. The build also reports figure labels it left
out of clause text and the front-matter lines that belong to no clause.

## How it works

| Step | File | What it does |
|---|---|---|
| Parse | `codes/aci_parser.py` | Reads each PDF line with its position and font. CODE = left column, COMMENTARY = right. A clause starts at a **bold** number ("9.6.1.2 …"); references in body text are never bold. Overlapping splits are read once; a gap in page numbers resets the open clause. |
| Links | `codes/references.py` | Finds references only after a cue ("in accordance with 25.4", "Table 9.6.3.4", "except as provided in 9.6.1.3"), so numbers like 0.5 or 2.5tf are ignored. Types: `refers_to`, `exception_in`, `exception_to`, `applies_under`. |
| Resolve | `codes/references.py` | Each reference is resolved or gets a reason: `page_not_loaded`, `not_found`, `not_in_contents` (a number or another standard), `unknown_page` (contents pages not loaded). |
| Store | `store/schema.sql`, `store/db.py` | SQLite: code + edition, files, pages, clauses, page/bbox spans, edges, full-text index. |
| Search | `codes/search.py` | Full-text search over clause titles and their parent titles first, then body text. Nested hits fold into the highest section. |
| Traverse | `codes/traverse.py` | From the entry: sub-clauses, references, exceptions both ways, conditions, parent scope, commentary. Detects cycles. A reference to a whole section is narrowed to sub-clauses using the symbol it names ("Tth is given in 22.7" → 22.7.4.1) and recorded as a note. |
| Answer | `codes/answer.py` | Original text in traversal order, each with page and why it is included, and a status block. |
| Crops | `codes/crops.py` | Renders the clause's page area to PNG. The PDF text layer garbles equations; the crop is exact. |

### Status: complete vs incomplete

`complete` only when every reference resolved, no section was narrowed and
no limit stopped the walk. Otherwise `incomplete`, with the reasons listed.
## Known limits (measured on the full book)

- 2 references point to clauses that do not exist in this edition's text:
  17.7.3.1 → 17.5.1.3.1 and 25.5.7.2.5 → 20.5.7.6. Their pages are loaded
  and parsed, so these look like errors in the code itself; check them by hand.
- 9.6.1.2 prints "80,000 psi" in this metric edition (printed p. 149). The
  page really says so; the metric value would be 550 MPa. Engineer to confirm.
- 366 lines in the first 50 pages (cover, foreword, contents) belong to no
  clause. That is expected.
- Figure labels are removed only when they are short and inside a drawing
  directly above a "Fig." caption. Labels beside a drawing, or that look like
  list items ("(a) Elevation"), can remain in a clause's text (e.g. 18.10.2.3).
  They create no links.
- A reference to a whole section with no symbol is narrowed by title words
  (≤ 2 sub-sections followed); otherwise the likely sub-sections are listed
  as "likely relevant (not read)" and the chain stays incomplete.
- Table text from equation-heavy tables is scrambled; use `crop`.
- Tables that span both columns may be read in the wrong order. Use `crop`.
- Definitions (Chapter 2) are stored but not yet linked from symbols.
- Only ACI 318's layout is parsed so far. IS 456 / Eurocode need their own
  `codes/<code>_parser.py` producing the same blocks.

## Phase 0: measurement and the current .env

Every `/query` and `/calculate` request now logs one line:

```
[trace] query[mix] 4.21s | keywords 1.10s (1 AI) | retrieval 0.35s (0 AI) | answer 2.70s (1 AI) | AI calls: 2 [keyword=1, query=1]
```

and every ingestion batch logs `[trace] ingest batch: N file(s) in Xs | AI calls: …`
by role (`extract`, `vlm`, …). Use these numbers for the baseline before
changing settings.

Your local assessment found settings that cannot work as they are. Change
these in your own `.env` (it is not in git):

| Setting now | Problem | Change to |
|---|---|---|
| `LLM_MODEL` / `QUERY_LLM_MODEL=qwen3-coder-30b-a3b-instruct` on LM Studio | model not downloaded; too big for 8 GB VRAM | an installed model, e.g. Ollama `qwen3:8b` (`LLM_BINDING=ollama`, `LLM_BINDING_HOST=http://localhost:11434`) |
| `EMBEDDING_MODEL=...nomic...@q4_k_m`, `EMBEDDING_DIM=768` | file on disk is Q8_0; the main store `data/rag_storage` holds 3072-dim vectors | for a **new** working dir: `bge-m3` via Ollama, `EMBEDDING_DIM=1024`. Never point a new model at the old store. |
| `RERANK_BINDING_HOST=http://host.containers.internal:8000/rerank`, `RERANK_BY_DEFAULT=True` | container-only host; nothing listening | `RERANK_BY_DEFAULT=False` until a reranker runs locally |
| `MAX_GLEANING` not set | defaults to 1: two extraction calls per chunk | `MAX_GLEANING=0` |
| `VLM_PROCESS_ENABLE=true`, `MINERU_LOCAL_IMAGE_ANALYSIS=true` | a vision call per image | `false` for the pilot |
| `ENABLE_LLM_CACHE=false` | nothing reused between runs | `true` |
| `start_project.ps1` uses `data/rag_storage` | 3072-dim store built with OpenAI embeddings | keep it untouched; use a new `--working-dir` for local-only data |

Also: `StartGuid.md` contains plain-text passwords and is committed. Change
those passwords and remove them from the file.

## Project register and conversation (Phase 3)

Facts about past projects, pulled from their documents by rules, each with
the sentence and page it came from. No AI.

```powershell
.\.venv\Scripts\python.exe -m engmem projects build resources\DBR     # one sub-folder per project, or "[Project] file" names
.\.venv\Scripts\python.exe -m engmem projects show
.\.venv\Scripts\python.exe -m engmem projects show "Citizen School"

.\.venv\Scripts\python.exe -m engmem chat "Show me school projects we have done in Dubai"
.\.venv\Scripts\python.exe -m engmem chat "Which of those had piles?"
.\.venv\Scripts\python.exe -m engmem chat "Give me the pile details from School 1"
.\.venv\Scripts\python.exe -m engmem chat "Who prepared the Gurugram report?"
.\.venv\Scripts\python.exe -m engmem chat "concrete grades in our projects"
.\.venv\Scripts\python.exe -m engmem chat "minimum shear reinforcement for beams"   # goes to the code library
.\.venv\Scripts\python.exe -m engmem chat                 # interactive; --reset forgets, --conv names a conversation, --debug shows routing
```

| Part | File | What it does |
|---|---|---|
| Read | `projects/reader.py` | PDF pages and DOCX paragraphs / table rows, each with a location ("p. 19", "para 61", "table 10 row 2") |
| Rules | `projects/rules.py` | location, building type, foundation, codes cited, concrete grades, storeys, project number, people in document roles |
| Summary | `projects/summary.py` | one answer per field: best strength, evidence, conflicts (e.g. two project numbers) |
| Build | `projects/build.py` | groups files by project, skips files whose pages repeat another file (page-range splits) |
| Store | `projects/schema.sql`, `projects/store.py` | projects, documents, facts, conversation state |
| Route | `query/router.py` | rules turn the question into an intent; 'unknown' when nothing matches |
| State | `query/state.py` | last result list ("which of those", "School 2"), selected project, code edition |
| Answer | `query/answers.py`, `query/chat.py` | template answers; code questions go to the code library |

### Evidence strength

| Strength | Meaning | Example |
|---|---|---|
| confirmed | stated as a decision or description | "the proposed foundation system for this project is piled foundations" |
| indicated | implied by design criteria | "Settlements of the piled footings will be limited to 10mm" |
| mentioned | only in a table or generic text | cover table row "Bored cast in-situ piles \| 75" |
| rejected | ruled out | "raft foundations ... is not recommended" |

A field with no fact is **unknown**, never "no". Counts across projects use
confirmed values only and always state the number of projects.

### Known limits

- Only fields the rules know are recorded; what reinforcement a project
  actually used needs drawings or calculations (not in the register yet).
- People are only those named next to document roles (Prepared / Checked /
  Approved By); initials in title blocks are not read yet.
- Location is taken only from "located in / situated in / project at"
  sentences; a code being used (e.g. Dubai Building Code) does not place a
  project.
- No drawings yet, so drawing questions say so.

## In the app (API and WebUI)

The server tries the engineering memory first on `/query` and `/query/stream`.
If the rules place the question and the data is built, the answer comes from
engmem (0 AI calls, `metadata.answered_by = "engmem"`). Otherwise the request
goes to LightRAG exactly as before. `bypass` mode always goes to LightRAG,
and any engmem error falls back to LightRAG.

- The WebUI sends a `conversation_id` per chat; **Clear** starts a new one,
  so "which of those" and "School 2" refer to the current chat only.
- Endpoints: `GET /engmem/status` (what is built), `POST /engmem/chat`
  (engmem only, `handled=false` when it cannot place the question),
  `POST /engmem/reset`.
- Settings (`.env`): `ENGMEM_ENABLED=false` turns it off;
  `ENGMEM_DB` points at the SQLite file (default `data/engmem/engmem.sqlite`).
  Build that file first with `python -m engmem build ...` and
  `python -m engmem projects build ...`.
