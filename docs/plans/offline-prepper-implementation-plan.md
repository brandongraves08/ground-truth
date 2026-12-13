# Offline Prepper Implementation Plan

> **For agentic workers:** Use `superpowers:executing-plans` to implement this plan task-by-task. Native execution was selected. Each task must be verified before moving on.

**Goal:** Build a self-contained home-network preparedness app that remains useful without internet, syncs permitted resources when online, includes local AI, INTERCEPT, Pantry Helper, Meshtastic, and ham-radio support, ships iPhone and Android apps, and optionally connects to ChatGPT (MCP) and Walmart product lookup when online.

**Architecture:** One local web interface manages the library, LLM chat/agents, sync and device readiness. A locally managed deployment coordinates the main app, local model runtime, and isolated INTERCEPT and Pantry Helper services; expose them through the same local app origin rather than separate user-facing services. Keep their data stores isolated. The library feeds a local RAG pipeline (chunking, local embeddings, hybrid retrieval) and a provenance-linked knowledge graph, both rebuilt from the source files. The app runs in two modes: Hermes-integrated (using a local Hermes instance over an explicit local API) and standalone (its own bundled local model/agent runtime), with the same library, RAG/KG, gates, and no cloud dependency. Radio integrations connect to compatible local devices. iPhone and Android apps are standalone (on-device model plus local RAG/KG) and can sync with each other over explicitly paired local transports or with the server when available; they cache the library, indexes, KG snapshot, and on-device model artifact for full offline use, with no cloud relay or telemetry. Optional online companion integrations sit at the edge and never in the runtime path: an MCP server lets ChatGPT call scoped read-only Offline Prepper tools (ChatGPT is a client, never an inference backend), and a signed Walmart Affiliate API lookup enriches pantry shopping with locally cached, dated results. Nothing in the runtime depends on the internet, and sync updates preserve the last usable local copy.

**Tech Stack:** Proposed for review: Python/Flask for the main web app, SQLite FTS5 for local text search, a locally running embedding model plus a local vector index (e.g. sqlite-vec or an embedded vector store) for RAG, a local graph store for the KG (SQLite-backed property graph or equivalent), Ollama for local inference, and Docker Compose for the self-contained service stack. Keep INTERCEPT and the existing FastAPI/React Pantry Helper app isolated from the main app. Select Meshtastic and ham-radio adapters only after inspecting the actual node, transceiver, host, and connection interfaces; no remote LLM fallback. Mobile stack is undecided: native Swift/Kotlin or a cross-platform framework, chosen in Task 0; the iOS build needs macOS/Xcode plus an Apple signing identity, and Android needs the Android SDK. The apps are standalone with on-device inference and peer-to-peer sync, so the stack must support an on-device model runtime, local vector/keyword search, and local peer discovery/transfer without cloud services. The ChatGPT connector uses an MCP server (Python MCP SDK or equivalent) with scoped read-only tools; the Walmart lookup uses the Affiliate API on walmart.io with RSA-SHA256 request signing, so both stay optional online-only adapters with their credentials in local config.

**Spec:** [`docs/design/offline-prepper-design.md`](../design/offline-prepper-design.md)

## Scope summary (confirmed)

- Offline-first local library, search, and local-LLM chat grounded in the library.
- Local RAG (embeddings plus hybrid retrieval) and a provenance-linked knowledge graph over the books.
- iPhone and Android apps: standalone on-device inference with local RAG/KG, plus explicit-pairing peer sync between apps; private project.
- Dual-mode AI: integrated with a local Hermes instance, or standalone without Hermes; no cloud in either mode.
- Bundled/isolated integrations: INTERCEPT, Pantry Helper, Meshtastic, ham radio.
- Automatic sync of rights-cleared resources when online; never a runtime dependency.
- Optional online companion integrations: a ChatGPT MCP connector (ChatGPT as client, never inference backend) and a Walmart Affiliate API product lookup for pantry shopping with dated local caching.

**Planning status:** the project is planning-only. No implementation, purchases, deployment, or resource acquisition is authorized until the Task 0 decisions are resolved and the design is approved.

## Global Constraints

- Full intended operation after setup with WAN disconnected, assuming the home server, LAN, and power are available.
- Automatic sync only while internet is available; it must never be required for offline operation or replace the last good local copy on failure.
- Use only locally available LLM inference and agent execution; disable cloud fallback.
- Bundle INTERCEPT as an isolated module managed by Offline Prepper; do not restore the deleted standalone service or old auth database.
- Support Pantry Helper as an isolated local service/module; preserve its database-backed inventory and browser-local Emergency Plan/pet data; no silent data merge or migration.
- Pantry Helper core inventory and emergency-plan functions must work offline; cloud vision and external catalog lookups require local/cached alternatives or clear unavailable states.
- Meshtastic must communicate through a local node without a cloud relay.
- Ham-radio transmit is user initiated from the UI; no AI or background process may key a transmitter.
- Use only rights-cleared resources; do not acquire or redistribute copyrighted books without permission.
- No public exposure or remote-access feature in the initial release.
- iPhone and Android apps are standalone: each runs an on-device model plus local RAG/KG, and they sync with each other over local peer-to-peer transports (explicit pairing) and optionally with the Offline Prepper server. Private household project: LAN-only/local-only, no cloud relay, telemetry, analytics, hosted services, or public app-store release.
- Mobile offline depth follows the approved design: apps are standalone with on-device inference, so chat/search/reading work with no server; the server is an optional enhancement. On-device model size, memory, battery, and thermal limits must be verified per platform.
- Peer-to-peer mobile sync is local-only and explicitly paired/authenticated; unpaired devices cannot connect, and no cloud relay or account service is used.
- RAG and KG run locally only: no hosted embeddings, vector databases, graph services, or rerankers. Index and graph artifacts are reproducible from the library sources and backed up with them.
- Every KG entity/relationship keeps source document and page provenance; KG output is never presented as a direct quote or unattributed fact.
- The mobile full cache contains library content, search/embedding indexes, the KG snapshot, and the on-device model artifact; it updates atomically and shows its sync date, and a partial or stale cache is never presented as complete.
- Hermes integration is local-only (no hosted Hermes, cloud relay, or external account). Standalone mode must start and complete core workflows without Hermes; integration-only features are listed and degrade explicitly.
- Both modes use the same typed local tools and confirmation gates; no autonomous RF emission or host-shell access in either.
- Compatible radio/SDR devices and any required system tools remain physical prerequisites; report missing hardware plainly.
- Agents should handle all supported Offline Prepper workflows through explicitly allowlisted local application APIs, without arbitrary shell, general host administration, cloud inference, or unconfigured external services. Ordinary reversible in-app tasks may run when authorized by the user's request; destructive/irreversible data changes, external writes/publication, and communications to other people require confirmation. Configured rights-cleared resource sync follows its automatic-sync policy; agents cannot add destinations. Every RF emission, including Meshtastic sends and ham transmission, requires explicit operator confirmation; agents/background jobs never transmit autonomously.
- UI completion requires real desktop/mobile inspection, primary-flow and error-state exercise, and screenshots; code/tests alone do not pass visual acceptance.
- ChatGPT is a client of Offline Prepper's MCP server, never an inference backend; no runtime path may depend on OpenAI or internet access. Exposing the MCP endpoint beyond the LAN requires explicit approval, scoped authentication, and least-privilege read-only tools; ChatGPT-side requests cannot bypass RF/destructive-action confirmation gates.
- Walmart lookup is optional online enrichment using signed Affiliate API requests (credentials and publisher ID in local config, never logged or shown in the UI). Cached results are dated and marked possibly stale, never presented as live. Cart/checkout/order actions are money-moving and out of scope without explicit approval and operator confirmation. The app stays fully usable via a manual list and deep link when the API is unavailable.

## Review Focus

- WAN disappears during use or restart: core pages, local search, local LLM, and local device integrations remain available without external calls.
- Resource sync is interrupted or receives invalid content: preserve the last good corpus/index and report sync state.
- Model missing, unloaded, or too large for the selected host: keep library/search usable, explain the state, and never fall back to cloud.
- Required SDR, Meshtastic, or ham hardware is absent or inaccessible: show a recoverable readiness state without crashing other features.
- Pantry Helper is accessed through a new origin or offline vision/catalog sources are missing: preserve its existing inventory and browser-local checklist data, and leave manual workflows usable.
- An agent invokes an unallowlisted tool, host-shell/admin action, destructive change, external write/communication, or RF send: reject or require the corresponding explicit confirmation, with no autonomous transmission.
- A mobile app loses the LAN/server or WAN: the standalone on-device model and cached library keep chat/search/reading working, the unavailable state is explicit, and no cloud model or hosted service is used as a fallback.
- An unpaired device attempts a peer connection, or a peer sends unapproved data: the connection is refused, and no cloud relay is used.
- The embedding model, vector index, or KG store is missing/corrupt: chat degrades to keyword search with an explicit state, never a cloud embedding or graph service, and the KG can be rebuilt from sources.
- A mobile full-cache sync is interrupted or the device is out of storage: the previous complete cache stays usable and dated, and no partial cache is shown as complete.
- Hermes is unavailable, unreachable, or misconfigured: the app starts in standalone mode, names the mode, and core workflows still run on the local model; no startup path waits on Hermes.
- The ChatGPT connector is removed, misconfigured, or the MCP endpoint is unreachable: every offline feature still works, no startup path waits on it, and ChatGPT can only see/read the approved read-only tools when it is connected.
- Walmart credentials are missing/expired or WAN is down: the pantry shopping flow shows a dated cache or a clear unavailable state, falls back to a manual list and search link, and never blocks Pantry Helper or Offline Prepper.

---

## Workstreams

The product spans independent subsystems, so build and verify these as separately reviewable workstreams, then integrate them. Do not start implementation until the design/plan is approved and Task 0 has resolved the hardware, host, resource, and agent-tool choices.

### Task 0: Resolve deployment and integration prerequisites

**Gate status (2026-11-19, scope revised 2026-12-13):** Read-only assessment is recorded in [`docs/superpowers/specs/2026-11-19-offline-prepper-task-0-decisions.md`](../superpowers/specs/2026-11-19-offline-prepper-task-0-decisions.md). Recommendations are not approvals; Task 0 and design approval remain open. The 2026-12-13 scope additions (mobile apps, RAG/KG, full offline caching, Hermes dual-mode) add decisions below that are not yet assessed. A later 2026-12-13 request adds ChatGPT and Walmart integrations whose shape is unconfirmed. Do not begin application implementation, install/pull a model, alter services/network/hardware, transmit RF, download copyrighted resources, migrate Pantry Helper data, or deploy until the owner resolves the listed choices.

**Files:**
- Read: `docs/design/offline-prepper-design.md`
- Read: `/root/pantry-helper/README.md` and its Emergency Plan plans/specs
- Read: `/root/archive-retired/intercept/intercept-host-20261101T142054-0600.tar.gz` (source only; do not restore the old service)
- Create: `docs/superpowers/specs/2026-11-19-offline-prepper-task-0-decisions.md`

**Deliverable:** A concise recommendation/decision record for app/runtime, local LLM, resource sync, INTERCEPT, Pantry Helper, Meshtastic, ham radio, and the agent tool/approval boundary. Record live evidence, unknowns and owner choices separately; do not label any recommendation approved. The INTERCEPT archive checksum is verified in the retirement record; its deployment config, environment, virtualenv, and auth database are not in the source archive.

- [x] Inspect the current inference guest/model and existing Pantry Helper guest capacity; document limits. **No app host or production model is selected.**
- [ ] Identify/authorize the actual Meshtastic node, ham transceiver and interface; confirm where each is attached and safe test methods. NetBox has no matching radio/node record; `hermes-01` exposes one RTL2838 USB device, but its re-use is not approved.
- [x] Inspect the archived INTERCEPT dependency manifests/features without launching/restoring it; record missing runtime/auth data and unresolved bundled dependency licenses/build reproducibility.
- [x] Review rights terms for a source candidate and define a conservative format/import recommendation. **No automatic source, license for indexing, update cadence or sync schedule is approved.**
- [x] Propose typed app-scoped tools and safety boundaries for supported workflows. **Final schemas, confirmation UX, audit retention and workflow enablement remain open.**
- [x] Inspect Pantry Helper's FastAPI/React architecture, database configuration, Emergency Plan/pet `localStorage`, and cloud-dependent vision/catalog paths. Recommend isolation and data preservation; the active origin/proxy path and offline enrichment choice remain unconfirmed.
- [x] Record recommendations, live evidence, explicit unknowns, and workstream gates in the Task 0 decision record.
- [ ] Choose the mobile stack (native Swift/Kotlin or cross-platform), offline-cache scope, and confirm the Apple/Android build and signing prerequisites.
- [ ] Choose the local embedding model, vector index, KG schema/store, extraction pipeline, and mobile full-cache budget/encryption; verify host capacity for all of it alongside the chat model.
- [ ] Define the Hermes integration surface, mode detection, and the Hermes-vs-standalone capability matrix; verify the standalone model fits the host.
- [x] Confirm the intended meaning of the ChatGPT and Walmart integrations and where they live. **Decided 2026-12-13:** ChatGPT = MCP connector as online-only client (no OpenAI inference backend); Walmart = Affiliate-API lookup with dated cache; both in Offline Prepper's integrations layer, reading Pantry Helper read-only. Endpoint exposure, credentials, and the exact tool set remain open.
- [ ] Resolve the owner choices listed in that decision record and obtain design approval before any implementation.

**Owner decision queue (proposed defaults, not approvals):**

- **Mobile stack:** cross-platform framework proposed for one codebase; confirm on-device model runtime, local search, peer-to-peer APIs, and signing path before approving. Native remains an option if a platform capability requires it.
- **On-device model:** select per platform (size/quantization) and measure RAM, battery, thermal behavior, and answer quality; the model artifact is part of the app cache.
- **Peer-to-peer:** choose transports (Wi-Fi Direct/hotspot, Bluetooth, platform equivalents), pairing/authentication, and exchanged data (library/index/KG updates).
- **Mobile cache:** full library plus indexes, KG snapshot, and model artifact; measure real size on the approved library before accepting device storage requirements.
- **RAG:** local embedding model sized to the host, vector index in SQLite (or equivalent embedded store), hybrid keyword+vector retrieval, reranker only if it measurably improves the evaluation set.
- **KG:** SQLite-backed property graph with document/page provenance; extraction by the local LLM with a recorded model/version and a measured precision spot-check.
- **Hermes integration:** local API/MCP or equivalent; standalone mode uses the bundled Ollama model. Record which Hermes capabilities (chat, tools, memory, skills) are used and what data is shared.
- **Host:** separate from `pantry-helper`; capacity verified for chat model, embedding model, indexing, and KG build together.
- **ChatGPT Connector:** decided 2026-12-13 as an MCP server exposing read-only library/readiness tools with ChatGPT as client only (no OpenAI inference). Endpoint exposure beyond the LAN and the auth model must still be approved before enabling; exact tool set open; Apps SDK public listing not proposed for the first version.
- **Walmart:** decided 2026-12-13 as Affiliate API on walmart.io for catalog lookup (RSA-SHA256 signing, consumer ID + private key, optional publisher ID) with a dated local cache plus manual-list/deep-link fallback and no cart/checkout automation. Walmart.io app/credentials still need setup.

### Task 1: Self-contained local app shell and lifecycle

**Proposed files in the new `offline-prepper` project:**
- Create: `compose.yaml`, `Dockerfile`, `pyproject.toml`
- Create: `src/offline_prepper/app.py`, `src/offline_prepper/readiness.py`
- Create: `templates/base.html`, `templates/dashboard.html`, `static/app.css`
- Test: `tests/test_startup_offline.py`, `tests/test_readiness.py`

- [ ] Create the minimal Flask app and single home screen; show internet/sync, model, and hardware readiness without blocking the rest of the app.
- [ ] Add one guided setup/launch path that manages the local services together; normal use must not require shell commands or separate service administration.
- [ ] Add startup/readiness tests with optional services and devices absent; core web/library routes still respond and the UI gives plain-language status.
- [ ] Start the complete stack after removing WAN access and after a local restart; verify no runtime internet dependency.

### Task 2: Local resource library and automatic sync

**Proposed files:**
- Create: `src/offline_prepper/library/manifest.py`, `ingest.py`, `search.py`, `sync.py`
- Create: `resources/README.md`
- Test: `tests/library/test_ingest.py`, `test_search.py`, `test_sync.py`

- [ ] Implement permitted-file import, metadata, SQLite FTS5 search, and source/page citations for supported text-extractable formats.
- [ ] Build the local RAG index: chunk with page/section offsets, embed with the approved local model, store vectors locally, and support hybrid keyword+vector retrieval with reranking (if used) entirely offline.
- [ ] Build the provenance-linked KG from the library: extract entities/relationships with the local model, store each with source document and page, and make the build reproducible with a recorded extraction model/version.
- [ ] Implement background sync for configured rights-cleared sources; use a validated manifest and preserve last-good files/index on failed, partial, or invalid updates. Rebuild affected RAG/KG entries from the same source version so content, index, and graph never disagree.
- [ ] Add tests for WAN-unavailable use, interrupted sync, malformed items, duplicate items, license/source metadata, RAG citation accuracy, KG provenance, and deterministic KG rebuild.
- [ ] Build a retrieval evaluation set (questions with expected document/page) and record retrieval and citation accuracy; tune chunking and retrieval against it before calling RAG done.
- [ ] Measure KG extraction precision on a spot-check sample; every sampled fact must trace to its source, and the measured result is recorded.
- [ ] Add backup/restore for the library, RAG index, and KG; verify a restore reproduces search results and citations.
- [ ] Surface last-success, sync-in-progress/failure, and offline-cache status in the main UI.

### Task 3: Local LLM chat and full-scope app-agent runtime

**Proposed files:**
- Create: `src/offline_prepper/llm/client.py`, `chat.py`, `agent.py`, `tools.py`
- Create: `templates/chat.html`
- Test: `tests/llm/test_chat_local.py`, `test_agent_tools.py`, `test_agent_confirmations.py`, `test_agent_no_host_shell.py`, `test_agent_rf_gate.py`, `test_no_cloud_fallback.py`

- [ ] Probe the selected local model/runtime on the approved host; verify model fit, generation, structured/tool-call behavior, and offline startup before enabling it.
- [ ] Implement source-grounded chat with RAG retrieval and KG lookups, document/page citations, and explicit “not covered” responses; stop or degrade cleanly if the model is unavailable.
- [ ] Implement dual-mode operation: detect a local Hermes instance, integrate over the approved local API with typed tools, and fall back to the standalone bundled runtime when it is absent; show the active mode and capability differences in the UI.
- [ ] Verify the capability-parity matrix: core workflows (library, RAG chat, KG query, mobile sync) pass with Hermes present and absent, with identical confirmation/RF gates and no cloud inference in either mode.
- [ ] Evaluate answer quality against the retrieval set: citation correctness, explicit “not covered” behavior, and no unsupported claims; record the results.
- [ ] Implement app-scoped tools covering the enabled library/resource-sync, readiness/service lifecycle, Pantry Helper, INTERCEPT, Meshtastic, and ham-radio workflows; deny tools outside the allowlist and do not expose general host shell/admin access.
- [ ] Allow requested reversible in-app tasks; require explicit confirmation for destructive/irreversible data changes, external writes/publication, and communications to other people. Configured rights-cleared resource sync keeps its automatic-sync policy. Require explicit operator confirmation for every RF emission, including mesh sends; agents and background jobs cannot transmit.
- [ ] Test representative end-to-end tasks across enabled workflows with WAN disconnected; prove no prompt/completion/tool call reaches a hosted model, no unallowlisted tool runs, and all confirmation/RF gates fail closed.

### Task 4: INTERCEPT bundled module

**Proposed files:**
- Create: `services/intercept/` packaging files (chosen after Task 0 dependency review)
- Create: `src/offline_prepper/integrations/intercept.py`
- Create: `deploy/intercept-proxy.conf`
- Test: `tests/integrations/test_intercept_lifecycle.py`, `test_intercept_offline.py`, `test_intercept_proxy.py`

- [ ] Rebuild the INTERCEPT runtime from the verified source archive in isolation; create fresh configuration/authentication rather than recovering the deleted auth database.
- [ ] Manage its lifecycle from Offline Prepper and expose it through the same local app origin via a private reverse-proxy route; preserve its access control and do not re-create the retired standalone hostname/service.
- [ ] Test that the proxy is reachable through Offline Prepper, the sidecar is not directly exposed, and access control is not bypassed.
- [ ] Detect missing system tools and receiver hardware, and show clear status without taking down library/chat.
- [ ] Validate offline startup and representative supported modes; label internet-dependent modes as cached/stale or unavailable when offline.

### Task 5: Pantry Helper integration

**Proposed files:**
- Add the existing Pantry Helper service to the local deployment without merging its database into Offline Prepper.
- Create: `src/offline_prepper/integrations/pantry_helper.py`, `deploy/pantry-helper-proxy.conf`
- Test: `tests/integrations/test_pantry_helper_proxy.py`, `test_pantry_helper_offline.py`, `test_pantry_helper_data_preservation.py`

- [ ] Confirm the integration mode in Task 0; recommended is the existing FastAPI/React app as an isolated local service, exposed under the same local app origin.
- [ ] Preserve Pantry Helper's database-backed inventory and Emergency Plan/pet-supply behavior; do not merge databases or silently reset/migrate data.
- [ ] If moving the UI to a different browser origin, provide a user-triggered, backup-first, non-destructive migration path for browser-local checklist/pet data or preserve access to the existing origin.
- [ ] Keep manual inventory and Emergency Plan workflows usable offline; route image analysis to a configured local vision provider and use cached/local product data, or clearly mark optional online enrichment unavailable.
- [ ] Test same-origin routing/access control, offline inventory and emergency-plan flows, interrupted/unavailable cloud enrichment, and preservation of existing DB/browser-local records.

### Task 6: Meshtastic integration

**Proposed files:**
- Create: `src/offline_prepper/integrations/meshtastic.py`, `templates/meshtastic.html`
- Test: `tests/integrations/test_meshtastic.py`

- [ ] Implement local-node connection using the approved model/interface from Task 0; no cloud relay.
- [ ] Support offline send/receive, message history/status, and locally stored operating guidance.
- [ ] Let agents prepare and preview messages, but require the operator to explicitly confirm each Meshtastic send; no autonomous mesh transmission.
- [ ] Test with a simulator or test node for disconnected internet, reconnect, missing node, and malformed/disconnected sessions; ensure no silent message loss.

### Task 7: Ham-radio integration

**Proposed files:**
- Create: `src/offline_prepper/integrations/ham_radio.py`, `templates/ham_radio.html`
- Test: `tests/integrations/test_ham_radio.py`, `test_transmit_guard.py`

- [ ] Implement the approved transceiver control interface for monitoring/logging and offline reference access.
- [ ] Gate every transmit operation behind a deliberate operator action that displays the selected radio/frequency/mode; no agent, sync job, startup hook, or retry may initiate transmission.
- [ ] Test receive/logging and transmit controls using a simulator or controlled safe setup; verify disconnects, unavailable hardware, and denied authorization fail closed. Perform any live RF validation only under appropriate authorization.

### Task 8: iPhone and Android apps

**Proposed files (path depends on the Task 0 stack choice):**
- Create: `mobile/` project (Swift/Kotlin or cross-platform), on-device model runtime, local search/index/KG stores, peer sync
- Test: `mobile/tests/` for standalone inference, offline cache, peer pairing/transfer, cache integrity, and no-cloud checks

- [ ] Implement the standalone app shell for both platforms with an on-device model, local library/search/embedding index, and KG store; no server is required to start, chat, or search.
- [ ] Implement on-device RAG chat with document/page citations and explicit "not covered" responses; degrade clearly if the model is missing or unsupported on the device.
- [ ] Cache the complete library, indexes, KG snapshot, and on-device model artifact; implement atomic incremental sync from the server or a paired peer with a visible sync date and completeness manifest.
- [ ] Implement peer discovery, explicit pairing/authentication, and approved library/index/KG transfer over local transports; refuse unpaired devices and use no cloud relay.
- [ ] Support an optional server connection on the home LAN when available, without any feature depending on it.
- [ ] Measure on-device model/cache size, RAM, battery, and thermal behavior per supported device; record limits and never present a partial cache as complete.
- [ ] Verify with WAN disconnected and no server: library open/search, on-device cited chat, KG query, two paired devices exchanging updates, interrupted-sync recovery, and no telemetry/hosted calls.
- [ ] Exercise the app UI at phone and tablet sizes, including empty library, loading, model-unavailable, server-unavailable, cited answer, and no-source states; attach screenshots as evidence.
- [ ] Document private installation/signing (Apple identity + macOS build host, Android SDK/signing) and update README.

### Task 9: Integrated UX, offline acceptance, and release package

**Files:**
- Modify: `README.md`
- Create: `docs/OPERATIONS.md`, `docs/OFFLINE-TEST.md`
- Test: `tests/e2e/` and visual captures under `tests/evidence/`

- [ ] Exercise the complete primary workflow at desktop, phone, and tablet sizes across the web UI and both mobile apps: first-run setup, library search/cited chat, agent tasks across enabled modules, resource sync, INTERCEPT, Pantry Helper, Meshtastic, and ham-radio status/actions.
- [ ] Exercise empty library, disconnected WAN, failed sync, missing model, missing hardware, and rejected agent/transmit actions.
- [ ] Inspect actual rendered UI for legibility, hierarchy, clipping/overflow, keyboard/focus and input accessibility; attach screenshots as evidence.
- [ ] Disconnect WAN and restart the deployment; prove all promised offline features work and capture network evidence showing no runtime cloud dependency.
- [ ] Verify automatic sync resumes when connectivity returns without losing prior resources; document backup, restore, update, and recovery steps.
- [ ] Ship only after tests, UI evidence, rights metadata, local-only inference verification, and full README/operations docs pass.

### Task 10: Online companion integrations (ChatGPT MCP connector and Walmart lookup)

**Proposed files:**
- Create: `src/offline_prepper/integrations/mcp_server.py`, `src/offline_prepper/integrations/walmart.py`
- Create: `templates/integrations.html`
- Test: `tests/integrations/test_mcp_tools.py`, `test_mcp_auth.py`, `test_walmart.py`, `test_walmart_offline.py`

- [x] Confirm where these live and the intended ChatGPT/Walmart behavior. **Decided 2026-12-13:** both are Offline Prepper integrations (not Pantry Helper modules); ChatGPT is a client via MCP, never an inference backend; Walmart is Affiliate-API lookup reading Pantry Helper's shopping items read-only. Do not build them as inference backends or write to Pantry Helper's stores.
- [ ] Implement the MCP server exposing only scoped read-only tools (library search/read, citations, readiness/mode status); do not expose INTERCEPT control, RF transmit, or Pantry Helper write/delete tools. Document the tool list.
- [ ] Add scoped authentication and a documented exposure method (e.g. a private HTTPS tunnel or approved reverse proxy) for the ChatGPT connector; keep it disabled by default and required for no offline feature.
- [ ] Implement Walmart catalog lookup via signed Affiliate API requests (RSA-SHA256), reading consumer ID/private key/publisher ID from local config; cache results with a fetch date and show them as possibly stale, never as live stock.
- [ ] Provide the offline fallback: a manual shopping list and a plain Walmart search link when credentials are missing, requests fail, or WAN is down; never block Pantry Helper or Offline Prepper.
- [ ] Add tests proving ChatGPT sees only the approved tools and cannot emit RF or perform destructive actions, that the connector's absence does not affect offline workflows, that Walmart credentials are never logged or shown, and that cached results are dated and clearly marked.

## Release Gate

Release is not complete until the system has passed the WAN-disconnected restart test, local LLM chat and cross-workflow agent checks, RAG citation and KG provenance/rebuild checks, Hermes-integrated and standalone mode parity checks, no-cloud/no-host-shell and confirmation-gate tests, resource-sync failure preservation, INTERCEPT lifecycle test, Pantry Helper offline/data-preservation checks, explicit-confirmation tests for Meshtastic sends and ham transmission, standalone mobile on-device inference and peer-to-peer sync checks on real devices, ChatGPT-connector tool-scope and no-bypass checks, Walmart lookup cache/offline-fallback checks, and desktop/mobile visual QA. Physical hardware compatibility and model-fit claims must name the exact tested devices/host; unsupported combinations must be disclosed rather than guessed.
