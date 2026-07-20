# Electron Desktop App + Auth + Role-Based Routing

## Context

Backend (LightRAG + custom calc/ engineering-calc engine) runs on owner's home PC. Goal: ship an Electron **frontend-only** app to end users, backend stays home, reachable via Cloudflare Tunnel. Add real DB-backed auth (today it's static `AUTH_ACCOUNTS` env var, no signup, no DB) with roles that control which LLM model AND which parsed version of a document a user's queries use. Zero new paid services.

Locked decisions (from user, do not re-litigate):
- Networking: start with **Cloudflare quick tunnel** (free, `trycloudflare.com`, no domain) for dev/test. Switch to **Cloudflare named Tunnel** (real domain, ~$10/yr) + **Cloudflare Access** (free Zero Trust tier) only when ready to distribute to real users. This is the one deferred-cost item in the whole plan — everything else is free.
- Auto-update: electron-updater + GitHub Releases.
- Auth tokens: JWT access + refresh, refresh token stored via Electron `safeStorage`, **multi-device** (per-device revocable refresh tokens).
- Roles: **admin, engineer, guest** (3-tier starting set).
- Signup: **admin-invite only**, no open self-signup.
- Role-based model routing applies to **both `/query` and `/calculate`**.
- Parsing: **ingestion-time multi-parse, query-time variant selection per role** — same source document must have multiple parsed variants (one per parser pipeline), and the querying user's role determines which variant is retrieved from. This is the largest/riskiest piece of the plan.
- Backend enforces all of this server-side — the Electron client is never trusted for authorization.

## Existing code to reuse (confirmed via exploration, not to be rebuilt)

- `lightrag/api/auth.py` — `AuthHandler`, `TokenPayload` (already has `role: str` and `metadata: dict` fields), JWT create/validate. Extend, don't replace the token shape.
- `lightrag/api/passwords.py` — `hash_password`/`verify_password`, `{bcrypt}`-prefixed hashes. Reuse as-is for the new `users` table.
- `lightrag/api/utils_api.py:91` — `get_combined_auth_dependency(api_key)`, used via `Depends(auth)` everywhere. Keep using it; payload now carries the real DB-backed role.
- `lightrag/api/routers/calculate_routes.py` — template factory pattern (`create_xxx_routes(rag, api_key) -> APIRouter`) for the new `auth_routes.py`.
- `lightrag_server.py:2086-2093` — router registration site; `~2163` inline `/login` handler to be moved out.
- `lightrag_server.py:1583-1700` (`resolve_role_llm_settings`, `create_role_llm_func`) — **function bodies** are reusable for user-RBAC model routing, but the existing `ROLES`/`role_llm_configs` registry (internal pipeline stages: entity extraction, summary, etc.) must NOT be conflated with user roles — build a separate `user_role_llm_funcs` map keyed by `admin`/`engineer`/`guest`.
- `lightrag/parser/routing.py` (`resolve_file_parser_engine`, `resolve_file_parser_directives`) — real per-file parser resolution logic, already validates engine availability/endpoint config/suffix support. Reuse this machinery per parsed variant instead of writing new validation.
- `lightrag_webui/vite.config.ts` — already builds with `base: './'` (relative paths), already has a runtime-config injection plugin pattern — reuse it for the Electron backend-URL override instead of inventing a new mechanism.

## Phase 1 — DB-backed authentication

**New:** `lightrag/api/db/users_db.py` (thin stdlib `sqlite3` DAL, no new ORM dependency — this is a 2-3 table solo-PC DB, SQLAlchemy is overkill).

Schema:
- `users`: `id, username UNIQUE, password_hash, role, created_at, is_active, created_by_admin_id`.
- `refresh_tokens`: `id, user_id FK, token_hash, device_label, issued_at, expires_at, revoked_at NULL` — multi-device, rotate-on-use.

Bootstrap: on first run, if `users` empty, create one admin from `BOOTSTRAP_ADMIN_USERNAME`/`BOOTSTRAP_ADMIN_PASSWORD` env vars (admin-invite-only means there must be a way to create the very first admin). If legacy `AUTH_ACCOUNTS` is set, migrate those rows once (reuse existing bcrypt hashes, no re-hash needed), then treat `AUTH_ACCOUNTS` as deprecated.

`AuthHandler` (`lightrag/api/auth.py`) changes: swap the in-memory `accounts` dict for `UsersRepo` lookups, keep `verify_password(username, plain)` signature. Add `create_refresh_token(user_id, device_label) -> str` (opaque `secrets.token_urlsafe(48)`, hash-stored, not a JWT) and `rotate_refresh_token(old_token) -> (access, refresh)`.

**Refresh token reuse detection** (standard rotation-theft-detection, not optional): each row also gets a `family_id` (shared across all tokens descended from one login) and `used_at NULL`. On rotation, mark old row `used_at` instead of just `revoked_at`. If a token with `used_at` already set is presented again (replay of a stolen/already-rotated token), treat it as compromise: revoke every row in that `family_id` (kill that whole device session), not just the one token.

**New:** `lightrag/api/routers/auth_routes.py` (`create_auth_routes(api_key)`, same factory pattern as `calculate_routes.py`):
- `POST /admin/users` — creates a user (requires `Depends(auth)` with `role == "admin"`, admin-invite-only). Named to reflect admin-created accounts, not public self-signup.
- `POST /login` — moved from `lightrag_server.py:~2163`, now also mints+persists a refresh token; response is a superset of today's (`access_token` still present) so nothing breaks.
- `POST /refresh` — validates+rotates a refresh token, returns new pair.
- `POST /logout` — revokes the presented refresh token (single device) or all of a user's tokens (full logout).
- `GET /me` — returns `{username, role}` from the validated token.
- `GET /sessions` / `DELETE /sessions/{id}` — list/revoke individual devices (multi-device requirement).

`lightrag_server.py`: remove inline `/login`, `app.include_router(create_auth_routes(api_key))` next to the other routers (`~2086-2093`).

**Verify:** curl-test admin user create (`/admin/users`)/login/refresh/logout/sessions before touching anything else. Confirm existing `/query`/`/calculate`/`/documents` still authorize with tokens from the new `/login`.

## Phase 2 — Role-based model routing + ingestion-time multi-parse retrieval

Two independent mechanisms; both server-enforced.

### 2a. Role → model
**New:** `lightrag/api/user_roles.py` — `user_role_llm_funcs: dict[str, Callable]` built once at startup, one entry per `admin`/`engineer`/`guest`, via env vars mirroring the existing convention (`USERROLE_ADMIN_LLM_MODEL`, `USERROLE_ENGINEER_LLM_MODEL`, `USERROLE_GUEST_LLM_MODEL`, etc.), calling the *existing* `create_role_llm_func` body. Unmapped/legacy roles fall back to `rag.llm_model_func` (global default) — this guarantees the uncommitted, untested calc/ feature keeps working for anyone not explicitly configured.

Wire into `calculate_routes.py` and `query_routes.py`: today `calculate_routes.py:87` closes over `llm_func = rag.llm_model_func` once at router-factory time — change both routers to resolve the model **inside the request handler** from `Depends(auth)`'s role, not at factory/module-load time.

### 2b. Role → parsed variant (ingestion-time multi-parse, query-time variant selection), the big new piece
Renamed from "query-time re-parse" — re-parsing does NOT happen at query time. Parsing still happens once per engine at ingestion; what happens at query time is *selecting which already-parsed variant to retrieve from*. This requires a new storage dimension: a document is no longer "one parsed representation," it's "N parsed representations, one per parser pipeline in active use (mineru/docling/paddleocr/gemini-vision)."

**Hard design decision required before writing any code (the biggest open question in this plan):** how are variants isolated in storage? Three options, pick one explicitly — do not let this get decided implicitly by whatever's easiest to code:
1. **Separate LightRAG workspaces per parser engine** (one full KV/vector/graph storage instance per engine) — cleanest isolation, reuses existing multi-workspace support if LightRAG has it, but N× full storage instances (N× RAM/disk for graph+vector indexes), heaviest option.
2. **Separate storage namespaces/collections within one workspace** (engine name suffixed into collection/index keys) — what the original draft implied. Lighter than full workspaces, but retrieval code needs to thread a namespace param through every KV/vector/graph call — touches more surface area.
3. **One shared storage, `parser_engine` as a filter field** on chunks/entities — least storage overhead, but risks cross-contamination in graph community detection/entity resolution if entities from different parses of the same doc merge unless filtering is airtight at every retrieval path.
Implementation decision: use option 1, separate full LightRAG workspaces per parser engine (`{base_workspace}__parser_{engine}`). This is heavier than the original option-2 recommendation (N x KV/vector/graph/doc-status storage), but it reuses the existing workspace isolation path and avoids threading parser namespace arguments through every retrieval/storage call. Keep this documented as an intentional tradeoff, not an accidental shortcut.

- **New:** `parsed_variants` tracking (extend doc-status storage or a small new table `document_parses`: `doc_id, parser_engine, parsed_at, status, storage_ref`) recording which parser engines have produced a variant for which source document. **Storage-backend scope caveat:** the backend supports pluggable KV/vector/graph/doc-status storage (JSON files by default, Postgres optionally, per `LIGHTRAG_*_STORAGE` env vars) — a bolted-on SQLite table for this tracking is only valid for the default/solo-PC deployment. If Postgres storage is ever enabled, this tracking must live in the same backend (or be explicitly documented as "auth/variant-tracking DB is always local SQLite regardless of which storage backend the RAG data uses" — pick one and state it, don't leave it ambiguous).
- **Ingestion path change** (`document_routes.py`): on upload, instead of picking one parser via `resolve_file_parser_directives` and stopping, kick off parsing with **every parser engine configured as reachable for at least one role** (reuse `resolve_file_parser_engine`'s availability/endpoint validation per engine, just loop it). Each engine's output is stored as its own variant per the namespacing decision above.
- **Query path change** (`query_routes.py`, `/calculate`): before retrieval, resolve `parser_engine = USERROLE_{ROLE}_PARSER` (new env var, same convention as model routing) for the requesting user's role, and scope the retrieval call to that variant's namespace. If that role's preferred variant doesn't exist yet for a given document (parse still pending, or engine unavailable), fall back to whatever variant does exist and flag it in the response metadata rather than failing the query.
- **Deletion/clear cascade (not optional):** every place documents can be removed or reset — `/documents/clear`, per-document delete, failed-scan retry, stale-doc cleanup — must delete **all** parser variants for that doc, not just a default one, or orphaned variants leak silently forever across all three storage-option designs above.
- **Migration/backfill for pre-existing documents:** documents ingested before this feature exists have exactly one parsed version already. On rollout, treat that existing parse as the "default engine" variant (tag it with whatever engine actually produced it, from existing parser-routing metadata if recorded, else a `legacy` tag). Implemented rollout behavior seeds existing processed primary-workspace documents as `legacy` variants on startup and falls back to the primary workspace when a role's preferred parser workspace has no processed docs yet. Missing role-specific engine variants can still be backfilled later by an explicit reparse job.
- **Cost/perf tradeoff to flag back to the owner during implementation:** parsing every document with every engine multiplies ingestion time/compute N-fold (N = number of distinct engines mapped across the 3 roles). If some roles intentionally share the same parser, dedupe by engine, not by role, to avoid wasted reparse work.

**Verify:** upload one doc, confirm N parsed variants land in storage under the chosen isolation scheme; query the same question as each of the 3 roles, confirm (via response metadata/logs) each hits its own role's variant; delete/clear a doc and confirm zero orphaned variants remain; confirm a pre-existing (pre-migration) document still answers queries via its backfilled/default variant; confirm calc/ smoke test still passes; confirm a role with no dedicated variant gracefully falls back instead of erroring.

## Phase 3 — Cloudflare Tunnel (start free, upgrade later)

**3a. Dev/test (free, no domain, do this first):**
1. Install `cloudflared` on backend PC, run `cloudflared tunnel --url http://localhost:9621` — instant free `*.trycloudflare.com` URL, no account/domain needed.
2. Use this URL for all Phase 1-4 testing (curl, Electron shell dev).
3. Known limitation: URL changes every time cloudflared restarts — fine for solo dev/test, not for shipping to real users.

**3b. Distribution (deferred, ~$10/yr domain, do only when ready to ship to real users):**
1. Buy domain (or use one already owned), add as Cloudflare zone.
2. `cloudflared tunnel login`, `cloudflared tunnel create lightrag-backend`.
3. `cloudflared tunnel route dns lightrag-backend api.<domain>` — CNAME, no port-forwarding, no static IP needed.
4. `~/.cloudflared/config.yml`: ingress `api.<domain>` → `http://localhost:9621`.
5. `cloudflared service install` — persists across reboots as a Windows service.
6. Cloudflare Access (Zero Trust free tier, ≤50 users) in front of the tunnel hostname — second auth factor before requests reach FastAPI at all. **Unresolved design point, must decide before enabling:** Access is built for browser-based SSO login flows; it will intercept and block the Electron app's plain JWT-bearer API calls unless the Electron app participates in Access auth. Do **not** embed a shared Cloudflare Access service-token secret in a distributed Electron app; end users can extract it. Safer options: (a) implement the proper Cloudflare Access browser/user login flow for Electron, or (b) scope Access to only guard non-API paths (e.g. an admin dashboard) and leave the API hostname/path outside Access, relying on app-level JWT alone. Recommendation for v1: (b), because it avoids shipping an extractable shared edge-auth secret while keeping the API flow simple.
7. Update Electron's runtime backend-URL config once, from quick-tunnel URL to the stable named-tunnel URL.

App-side (needed either way): check/adjust CORS `allow_origins` in `lightrag_server.py` for the Electron app's origin (Electron typically loads via `file://` or a custom scheme — bearer-JWT auth, not cookies, is the safe pattern here so strict origin-checking can stay loose without a CSRF risk).

**Verify:** backend reachable externally with a valid JWT via whichever tunnel URL is active; (3b only) blocked by Access without passing the edge auth layer first.

## Phase 4 — Electron shell wrapping the existing webui

**New:** `electron/` at repo root — `main.ts` (creates main `BrowserWindow`, registers `electron-updater`), `preload.ts` (`contextBridge` surface: `secureStore.set/get` wrapping `safeStorage.encryptString/decryptString` persisted under `app.getPath('userData')`, `getBackendUrl()`, `checkForUpdates()`).

Webui changes:
- Backend URL becomes **runtime-configurable**, not build-time — reuse the existing runtime-config injection plugin already present in `vite.config.ts` (same mechanism used for other runtime overrides) to let the Electron shell inject the Cloudflare Tunnel hostname (first-run prompt, persisted).
- Locate the webui's API client (likely `lightrag_webui/src/api/lightrag.ts`) and point its base URL read at this runtime config instead of assuming same-origin.
- Auth storage: add an Electron-detection branch (`window.electronAPI` presence) in the auth context — refresh token goes through `secureStore` (safeStorage/OS keychain). In the Electron build specifically, keep the access token **memory-only** (JS variable/React state, not `localStorage`) — it's short-lived and re-derivable from the refresh token on relaunch, so there's no need to persist it to disk at all; this tightens the attack surface vs. today's browser-hosted webui, which can keep using `localStorage` for the access token unchanged since that's a separate deployment target.
- Separate build output dir for Electron packaging (e.g. `dist-electron`) distinct from the existing `../lightrag/api/webui` output used by the backend's own static-serving fallback, so the two build targets don't collide.

`electron-builder` config: Windows target, `publish: { provider: 'github', owner, repo }`. `autoUpdater.checkForUpdatesAndNotify()` on launch. Flag to owner: unsigned Windows builds trigger SmartScreen warnings — no free code-signing option exists; unavoidable under the zero-paid-services constraint.

**Verify:** packaged app logs in against the tunneled backend, refresh token survives app restart, a test GitHub Release triggers a real auto-update.

**Regression coverage for the existing browser webui (not just the new Electron app):** the `/login` response is growing new fields (refresh token, superset shape) in Phase 1. The existing webui's auth-consuming code (login form, token-refresh/expiry handling, logout) was written against the old single-`access_token` response and must be explicitly re-tested — log in via the plain browser webui (not Electron), confirm session persists and expiry/refresh behaves, before assuming Phase 1's "backward compatible" claim actually holds in the deployed frontend and not just in theory.

## Sequencing / gates

| Phase | Ships | Gate |
|---|---|---|
| 1 | DB auth, signup/login/refresh/logout/sessions | curl-verified end-to-end before any frontend work |
| 2 | Role→model + role→parsed-variant routing | Multi-role test matrix (3 roles × query/calculate/upload) passes; calc/ smoke test still green |
| 3 | Cloudflare Tunnel path verified | Quick tunnel works for dev/test; named tunnel + Access only before distribution |
| 4 | Electron shell, safeStorage, auto-update | Full login→use→relaunch cycle in packaged app against real tunnel |

Do not start Phase 4 until Phases 1-3 are independently verified via curl/Postman — debugging auth/routing is much harder once wrapped in Electron+tunnel.

## Notes/risks carried forward

- Phase 2b (ingestion-time multi-parse with query-time variant selection) is the largest unknown — cost scales with number of distinct parser engines in play; watch for storage/namespace collisions across variants.
- No code-signing for Windows builds — SmartScreen warnings are expected and unavoidable for free.
- calc/ package is uncommitted and untested today — every phase must preserve its current behavior for unmapped roles via fallback-to-global-default.
