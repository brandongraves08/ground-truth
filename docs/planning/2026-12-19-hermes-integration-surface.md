# Hermes integration surface (Ground Truth dual-mode)

**Status:** planning brief (read-only research; no Hermes config/service/model changes).  
**Inputs:** `/root/ground-truth/docs/design/ground-truth-design.md` (Hermes dual-mode, local-only, parity/gates constraints, esp. lines 15-16, 41-46, 64-66, 75-78, 115-117, 139-142, 171, 174, 176), `/root/ground-truth/docs/plans/ground-truth-implementation-plan.md` (Task 0 item 89, Task 3 lines 134-148).  
**Local Hermes inspected (no secrets reproduced):** `/root/.hermes/config.yaml` (active model/provider/agent/platform config), `/usr/local/lib/hermes-agent/` source (gateway API/A2A/MCP transports).  
**Docs consulted:** https://hermes-agent.nousresearch.com/docs/user-guide/configuration, https://hermes-agent.nousresearch.com/docs/reference/faq, https://hermes-agent.nousresearch.com/docs/user-guide/messaging/a2a (also local copy `/usr/local/lib/hermes-agent/apps/docs/content/en/user-guide/messaging/a2a.md`).

## 1) What this Hermes instance actually exposes (observed)

| Surface | Observed evidence | Shape / auth | Fit for Ground Truth |
|---|---|---|---|
| **A2A platform (enabled)** | `/root/.hermes/config.yaml`: `gateway.platforms.a2a.enabled: true`, `extra.port: 9912`; `a2a_agents` includes local peers (`westonpc` at `http://127.0.0.1:19900`, remote peer on LAN) — URLs only. `platform_toolsets` includes `a2a` (cli/discord). | A2A v1.0 JSON-RPC `POST /`, Agent Card `GET /.well-known/agent-card.json` (legacy `agent.json` also), SSE for `SendStreamingMessage`, push webhooks HMAC-signed. Auth: `A2A_BEARER_TOKEN` or per-peer `A2A_PEER_TOKENS`; no token => loopback only + local-OS-user guard on Linux + browser-origin refusal. Inbound tasks run in live gateway session keyed by `contextId`; replies redacted for credential-shaped strings; audit `~/.hermes/a2a_audit.jsonl`. (`a2a.md`, config). | Good for agent-to-agent delegation/peer interop; weak as Ground Truth's primary runtime because it has no structured tool-confirmation callback channel to Ground Truth UI, no first-class library/RAG/KG tool schema, and inbound context is owned by Hermes session semantics. |
| **OpenAI-compatible API server (code present, not enabled in config)** | `/root/.hermes/config.yaml` has no `gateway.platforms.api_server` block. Implementation: `/usr/local/lib/hermes-agent/gateway/platforms/api_server.py` (`APIServerAdapter`, aiohttp). | Loopback default `127.0.0.1:8642` (`DEFAULT_HOST/PORT`), Bearer `API_SERVER_KEY` required for non-default/profiled use (`_check_auth`); CORS allowlist. Endpoints include `/v1/chat/completions`, `/v1/responses`, `/v1/models`, `/v1/capabilities`, `/v1/runs` + `/v1/runs/{id}/events|approval|steer|stop`, `/api/sessions/*` chat/stream/fork/model lock, `/api/jobs/*`, `/health*` (`_http_route_table`, `_CAPABILITY_ENDPOINTS`). Supports SSE streaming, tool-progress events, approval request/response events (`_approval_request_event`, `run_approval`), idempotency, session continuity headers, per-profile `/p/<profile>/...`. | Best available Hermes-side control surface for a Ground Truth-owned UI: streaming, explicit run lifecycle, approval endpoint/events, session model lock, local auth. Still a Hermes-agent runtime, not a Ground Truth library API. |
| **Gateway native WS/dashboard listener (local control plane)** | `/usr/local/lib/hermes-agent/gateway/run_api.py` (`GatewayRuntimeAPI`, ticketed `/api/ws`, dashboard mount). | Local ticketed WS for CLI/TUI/Desktop; not an OpenAI/A2A agent integration surface. | Not suitable as Ground Truth integration surface. |
| **Hermes-tools MCP stdio server (Hermes->Codex direction)** | `/usr/local/lib/hermes-agent/agent/transports/hermes_tools_mcp_server.py` (`EXPOSED_TOOLS`: web_search/extract, vision/image/skills/tts, kanban; excludes terminal/file/search/process/delegate/memory/session_search/todo by design). | Stdio MCP server for `codex_app_server` runtime; exposes *Hermes tools* to Codex. Not an MCP server that exposes Hermes as an agent to Ground Truth. | Wrong direction; not usable as Ground Truth->Hermes runtime bridge. |
| **MCP client config** | `/root/.hermes/config.yaml` `mcp_servers` contains configured MCP servers (comfy_weston ssh stdio, codegraph, roamer, homeassistant). | Hermes can consume MCP servers. | Relevant only if Ground Truth exposes an MCP server and Hermes is configured to use it (would require config change; not done). |

No network scan performed. No services/config/models changed.

## 2) Integration options (concrete) and tradeoffs

| Option | How it would work | Auth / locality | Streaming | Tool confirmation propagation | Versioning / coupling | Verdict |
|---|---|---|---|---|---|---|
| **A. Local HTTP `api_server` (recommended Hermes-side surface)** | Ground Truth Hermes-mode adapter calls loopback `api_server` (`/v1/runs` or session chat stream) for model/agent turns; receives SSE events; posts approval decisions to `/v1/runs/{id}/approval`. Ground Truth keeps library/RAG/KG/mobile sync as its own local tools/data and only passes Ground Truth-controlled context/results. | Bearer `API_SERVER_KEY` (`api_server.py` auth). Loopback by default; non-local bind requires explicit host/CORS. Secrets stay in Hermes env/config secret scope. | Yes: SSE for chat completions/responses/session chat and run events (`CHAT_COMPLETIONS_SSE_KEEPALIVE_SECONDS`, SSE headers). | **Best available:** explicit `approval.request` event payload + run approval endpoint/choices (`once/session/always/deny` filtered by policy) in same API. Still must be mapped to Ground Truth's own RF/destructive confirmation gates before any Ground Truth-side effect executes. | Versioned by HTTP routes/capabilities (`/v1/capabilities` feature flags/endpoints). Coupled to Hermes API schema, not Python internals. | **Recommend as Hermes integration transport** (when enabled by operator). |
| **B. A2A peer (local)** | Ground Truth acts as A2A client (`SendMessage`/`SendStreamingMessage`) to Hermes A2A server (already enabled :9912). | Bearer/per-peer token or localhost-only no-token mode with Linux same-user guard; browser-origin protections. | Yes, SSE for streaming tasks (spec envelopes). | **Poor for GT UI gates:** no equivalent per-tool approval callback to Ground Truth; task runs inside Hermes session. Could only approve by Hermes-side policy, which violates “same confirmation gates” unless Ground Truth remains the tool executor. | A2A v1.0 protocol versioned; interop-friendly. Semantic coupling to Hermes session/contextId behavior. | **Secondary/future** for cross-agent delegation only; not primary for GT core workflows. |
| **C. MCP (Ground Truth as MCP server consumed by Hermes)** | Ground Truth exposes library/KG/search/sync/RF-control tools as local MCP server; Hermes configured as MCP client. | Depends on MCP transport; local stdio is safest. `config.yaml` shows MCP client support exists. | Tool calls are request/response; chat streaming still depends on agent surface. | Confirmation would occur in Hermes unless tool calls are brokered back to GT; hard to make GT UI the single confirmation authority. | MCP schema versioning; requires Hermes config change to register server. | **Not recommended for v1** (requires config change, splits confirmation authority). |
| **D. Direct Python/tool-call bridge (import Hermes code)** | Ground Truth imports `hermes_cli`/`AIAgent` internals and runs in-process. | Local process only; inherits Hermes secrets/env. | Possible but custom. | Could be wired, but bypasses stable API boundaries. | **Highest coupling** to Hermes internals; breaks on updates (this machine runs source install under `/usr/local/lib/hermes-agent`). | **Reject**. |
| **E. “Hermes tools MCP server” (`hermes_tools_mcp_server.py`)** | Reuse existing stdio MCP server. | stdio local process. | N/A. | N/A. | Exposes Hermes tools to Codex; fixed curated tool list; cannot expose Hermes agent/runtime to GT. | **Not applicable** (wrong direction). |

## 3) Recommended surface

**Recommend A (local `api_server`) behind a Ground Truth `AgentRuntimeAdapter` interface.**

- **Hermes-integrated adapter:** GT client -> `http://127.0.0.1:8642` (or configured loopback port) using `API_SERVER_KEY`. Use `/v1/capabilities` for feature detection, `/v1/runs` + `/events` (SSE) + `/approval` for agentic turns that may request tool approvals, and `/api/sessions/*/chat/stream` or `/v1/chat/completions` for plain chat where no GT-managed tool approval is needed. Keep all calls loopback; never expose non-loopback without explicit operator-approved auth/CORS.
- **Standalone adapter:** same GT interface implemented by GT’s bundled local runtime (local Ollama on approved host per design/plan), no Hermes process/API required.
- **A2A role:** keep as optional peer-delegation channel (already present) for “ask another Hermes/agent” tasks; do not make core GT workflows depend on A2A.

Why this fits the design constraints: it keeps a single GT-owned library/RAG/KG/tool-confirmation boundary (design lines 41-46, 64-66, 75-78), allows explicit mode selection/detection (lines 46, 116, 142), and avoids cloud/network dependency. It also uses a stable local HTTP contract rather than Hermes internals.

## 4) Mode detection (no blocking startup)

A startup probe must be **bounded, local, and fail-open to standalone**:

1. **Config/readiness check (sync, no network):** look for operator-provided GT setting `hermes.mode=auto|hermes|standalone` and Hermes endpoint/key source (e.g. `HERMES_API_BASE_URL` default `http://127.0.0.1:8642`, key from local secret env/file). If mode=`standalone` or no endpoint/key configured, select standalone immediately.
2. **Fast probe (async, timeout <= 300-500 ms):** `GET /health` or `/v1/capabilities` on loopback with bearer auth. Success criteria: HTTP 200 JSON, expected capability fields (`run_approval`/`run_events_sse` or `chat_completions`) present.
3. **No blocking:** startup uses standalone by default and flips to “Hermes available” only after probe succeeds; UI shows `Checking local Hermes…` then `Hermes (local)` or `Standalone (local)`. Probe runs after local DB/library readiness starts; never gate library/search/KG load on Hermes.
4. **Recheck policy:** periodic/lightweight re-probe on user action or backoff interval (e.g. 30s) only when in auto mode; no tight loop. A mid-run Hermes loss fails the current Hermes turn with actionable local error and offers “retry in standalone”.
5. **Version/capability guard:** pin minimum required capabilities from `/v1/capabilities`; if endpoint exists but lacks required features, treat as unavailable and show reason.

Evidence for probeability: `api_server.py` exposes `/health`, `/v1/capabilities`, bearer auth, loopback bind defaults.

## 5) Capability parity matrix (core workflows must exist in both modes)

Legend: **GT-owned** = must be implemented in Ground Truth regardless of mode. **Hermes can assist** only in Hermes mode; standalone must use GT runtime.

| Capability | Hermes-integrated mode | Standalone mode | Parity rule / gap |
|---|---|---|---|
| Chat with citations | Hermes may generate response text/plans; GT supplies retrieved chunks and renders citations from GT RAG store. | GT local model generates response; same retrieval/citation renderer. | **Core, required in both.** No answer without GT citation/provenance path; “not covered” remains GT rule. |
| KG query | GT executes KG query locally; Hermes may help phrase/interpret results. | GT executes/query/render locally. | **Core, required in both.** Hermes never becomes KG source of truth. |
| Library search / read / ingest metadata | GT local library + FTS/vector/KG indexes. | Same. | **Core, GT-owned in both.** |
| Mobile sync | GT sync service/protocol. | Same. | **Core, GT-owned in both.** Hermes not in data path. |
| Agent tools (GT workflows) | Hermes may orchestrate tool calls, but callable tools are GT allowlisted APIs (library, sync, readiness, Pantry/INTERCEPT/Meshtastic/ham as enabled). | GT local agent runtime calls same allowlisted APIs. | **Required parity for supported workflows.** Tool schemas/allowlist must be identical at GT boundary. |
| Confirmations / RF gates | GT UI/command layer enforces destructive/external/RF confirmations before executing GT tool. Hermes approval events may inform UI but cannot authorize by themselves. | Same GT confirmation gate. | **Identical gate in both modes** (design 64-66, 78, 146-147). Any RF emission requires explicit operator confirmation; no auto transmit. |
| Memory | Hermes has its own memory (`config.yaml` memory enabled, provider supermemory in this instance) — **Hermes-only by default** and not GT source of truth. | GT may have local conversation/session memory; no Hermes memory dependency. | **Gap to control:** GT must not store sensitive library/household data in Hermes memory unless explicitly designed; default = keep GT RAG/KG/session state local and disable/avoid Hermes memory for GT data paths. |
| Skills | Hermes skills/toolsets available in Hermes mode (`skills_list/skill_view`, platform toolsets). | No Hermes skills; GT uses fixed local workflows/tools. | **Integration-only convenience.** No core workflow may depend on Hermes skills (design 46/116/142). |

## 6) Model choice per mode

| Mode | Model source | Local-only proof/check | Notes |
|---|---|---|---|
| **Hermes-integrated** | Hermes’ configured model/provider stack (`/root/.hermes/config.yaml` shows `default: subq-savant-1.4-free` provider `subq-savant` base URL OpenCode endpoint; fallbacks include OpenRouter/custom endpoints). | **Not local-only as currently configured.** This violates Ground Truth’s “local LLM… no cloud inference or remote fallback” (design 16, 56, 65, 77, 138). | Before using Hermes mode for GT, operator must run Hermes with an approved local model endpoint (e.g. Ollama/custom local OpenAI-compatible URL) and no remote fallbacks; GT should verify endpoint is loopback/LAN-local and refuse cloud-mode Hermes for GT tasks. |
| **Standalone** | Ground Truth-bundled local model via local Ollama on approved host (plan/design). | Must point to loopback/LAN-local Ollama only; no remote fallback. | Default safe mode. |

**Detection implication:** “Hermes reachable” is insufficient; GT must also classify Hermes as “local-model compliant” (endpoint host allowlist + config assertion) before enabling Hermes mode for GT workflows that send content.

## 7) Data boundary (what may cross) and privacy note

| Data class | May cross to Hermes (Hermes mode) | Must NOT cross | Controls |
|---|---|---|---|
| User prompt / chat text | Yes, to local Hermes API only. | No cloud Hermes, no remote model endpoint. | Loopback HTTP, bearer auth, local-model-compliant Hermes only. |
| Retrieved library excerpts (RAG chunks) | Only minimal necessary excerpts/snippets for the current turn; include doc/page IDs. | Full library dump by default; unneeded personal/household records. | GT retrieval budget/redaction; cite by GT source IDs; avoid sending entire books. |
| KG facts | Only query-relevant nodes/edges with provenance IDs. | Whole graph export unless explicitly requested for a local admin task. | Query-scoped payloads. |
| Citations/provenance | IDs/page refs may be exchanged; GT renders final citation. | Unverifiable free-form “citations” from Hermes. | GT verifies citations against local index before display. |
| Tool calls/results | Only allowlisted GT tool names/args/results. | Arbitrary shell/host-admin commands, secrets, raw tokens, unrelated filesystem. | GT tool broker allowlist; schema validation; scrub secrets from logs; no host shell. |
| Confirmation/RF actions | Approval requests/results (action, target, risk). | Autonomous RF emission or destructive execution without GT UI confirmation. | GT-owned confirmation gate; Hermes `always`/session approval cannot bypass GT RF/destructive policy. |
| Memory/skills | Prefer none from GT private content; only explicit non-sensitive operator-approved notes. | Pantry inventory, emergency plans, household contacts, medical/personal profile, keys/tokens. | Disable Hermes memory for GT by default; separate session/profile if used. |

**Privacy note:** Hermes-integrated mode sends GT prompts and selected local excerpts to the local Hermes process; in this machine’s current config Hermes’ active model endpoints are remote (`opencode.ai/zen/go/v1` etc., per `/root/.hermes/config.yaml`), which is **not acceptable for Ground Truth content**. Therefore Hermes mode must be considered **unavailable for GT** until Hermes is reconfigured to a local-only model/runtime and remote fallbacks disabled. Standalone mode keeps data within the Ground Truth local process/Ollama boundary.

## 8) Concrete next decisions (planning)

- Enable/configure `gateway.platforms.api_server` on loopback with `API_SERVER_KEY` (operator action) for Hermes mode; document capability probe (`/v1/capabilities`).
- Define GT `AgentRuntimeAdapter` interface used by both modes (chat, stream, tool-call events, approval hook, cancel).
- Decide tool bridge: GT-owned local tool executor invoked by GT runtime in both modes; Hermes receives only text/context, not direct uncontrolled tool power (preserves identical gates).
- Add “local-model compliant Hermes” validator (loopback/LAN endpoint allowlist, no remote provider/fallback) before exposing Hermes mode in GT UI.
- Record capability matrix in Task 3 tests: same core workflow suite passes in `mode=hermes` and `mode=standalone` with WAN disconnected (plan lines 142-148).