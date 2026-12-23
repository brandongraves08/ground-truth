# Ground Truth — design

**Status:** design draft for Brandon's approval (scope revised 2026-12-13: iPhone/Android apps, local RAG and KG, full mobile offline caching, Hermes dual-mode, standalone mobile apps with peer-to-peer connection; 2026-12-19 owner directive: every device is a node in one mesh and runs what it is capable of). No application code, purchases, book downloads, or deployment are authorized by this document alone.

## Intent

Create a home-use preparedness reference that remains useful when internet access is unavailable: a curated collection of survival/prepping books and guides, plus AI-powered chat that answers from that local collection and cites its sources. The project is for practical household readiness, not tactical or offensive use.

## Mesh of nodes

Every device that runs Ground Truth is a node in one mesh, and no device has a fixed role. The Pi 4, the household server, each iPhone and Android app, and any desktop install join the same mesh as peers. Each node runs what its hardware can run - storage, inference, the web interface, sync, radio bridges - and advertises those capabilities to the others. A node holding the full library and indexes can serve a phone that keeps only a cache; that phone still answers from its own on-device model when no larger node is reachable. Work goes to a node that can do it, and losing one node degrades the mesh instead of stopping it.

Nothing in the design assumes a particular device is permanently the server, the client, or the model host. The web interface, the model runtime, the library, the KG and the sync endpoint are capabilities, not device identities. Pairing between nodes stays explicit and authenticated, and the local-only boundary applies to every node.

## Goals

- Make selected books and guides available offline, searchable by title and full text where permitted.
- Run as a mesh: every device is a node that runs the part of Ground Truth it can, and no feature depends on one device being permanently the server.
- Let a user ask natural-language questions and receive answers grounded in the locally available sources, with page/section citations when the source format permits.
- Ground chat and agent answers with retrieval-augmented generation (RAG) over the local book library, and maintain a local knowledge graph (KG) of entities and relationships extracted from those books, both queryable offline.
- Cache the complete library, indexes, and KG snapshot on mobile devices when online, so offline use covers the full collection rather than a partial subset.
- Integrate fully with Hermes when it is available locally, and remain fully usable without Hermes; neither mode may depend on the internet.
- Run a local LLM for chat and agent use, with no cloud inference or remote fallback.
- Let local agents handle all tasks within Ground Truth's supported workflows, not only library questions and search.
- Make uncertainty visible: if the local library does not support an answer, say so rather than filling gaps with unsourced model knowledge.
- Keep the core reading, search, and chat functions independent of cloud services and internet access.
- Automatically sync configured, rights-cleared resources when internet connectivity is available; never make syncing or internet access a runtime dependency.
- Include the full INTERCEPT SDR/SIGINT application as a bundled, isolated local module within Ground Truth, rather than porting its feature set into the main application.
- Support offline Meshtastic mesh messaging through a locally connected node, with locally stored guides/resources.
- Include offline ham-radio references and connect compatible transceivers for monitoring/logging and deliberate, operator-controlled transmission.
- Make the software self-contained and straightforward to install, start, and use from one guided setup and one local interface.
- Support the existing Pantry Helper project from Ground Truth while preserving Pantry Helper's own inventory and emergency-plan data boundaries.
- Provide standalone iPhone and Android apps with on-device inference that can also connect to each other and to the home server, without internet access.

## Proposed first version

A small, self-hosted web application on the home network. It serves a local library and search/chat interface; a locally running language model handles chat, retrieval, and agent tasks using a configured local tool set. Inference and agent execution remain local, with no cloud fallback. Package and manage the required software as one self-contained local deployment with a guided first-run setup and one user-facing interface; normal operation should not require shell commands or separate service administration. Once setup has installed/synced its required resources and model, the full intended experience must work with internet disconnected, including after restart. When connectivity is available, the app automatically syncs configured, rights-cleared resources into its local collection. Sync must not interrupt or be required for offline use. The reader and search should continue to work even if the model service is stopped. The UI should clearly distinguish source-backed answers from unanswered questions and show the underlying book/document and page or section.

Bundle the complete INTERCEPT application inside the Ground Truth deployment as an isolated local module/service, exposed through the Ground Truth interface. Keep its dependencies and lifecycle separated from the main library/chat service rather than porting its many SDR features into that codebase. INTERCEPT was retired and its source archive is incomplete as a deployment: rebuild its environment and authentication/configuration for this integration; do not restore the deleted service or old auth database. The source project declares Apache-2.0; licenses/notices for the bundled native tools and other dependencies still require a component-by-component review before packaging.

Meshtastic must work through a locally connected node without internet, for mesh send/receive and locally stored operating guides; it must not rely on a cloud relay. Ham-radio support includes offline reference material and a hardware integration layer for compatible transceivers, including receive/monitoring and logging. Any transmission must be explicitly initiated by the operator from the UI; neither the AI nor a background task may transmit autonomously. Exact node/radio models and supported control interfaces remain to be selected during planning.

Pantry Helper support must preserve its existing inventory, recipes/meal planning, and Emergency Plan capabilities as applicable. Its regular stock data is database-backed, while Emergency Plan checklist and pet-supply entries are browser-local today; do not merge or silently migrate these stores. The proposed integration is to bundle Pantry Helper as a separate local module visible in the same Ground Truth interface, pending confirmation of the exact integration/data-sharing boundary. Its core workflows must remain usable offline; cloud vision or external product-catalog enrichment must use a configured local/cached path or report unavailable without breaking manual inventory and planning.

The first version should use a deliberately small, rights-respecting starter collection: public-domain, openly licensed, or personally supplied material that the household has permission to store and process. Do not scrape or redistribute copyrighted books. The implementation should record bibliographic metadata and source/license information for each item. The exact titles and acquisition workflow remain to be decided during planning.

iPhone and Android apps are part of the project, and they are standalone: each app runs its own on-device model and local RAG/KG so chat, search, and reading work with no server and no internet. Apps can also connect to each other directly over local transports (for example Wi-Fi Direct/hotspot or Bluetooth) to exchange approved library, index, and KG updates after explicit pairing, and they can optionally use the Ground Truth server on the home LAN when it is available. This is a private household project: no cloud relay, account service, telemetry, public app-store distribution, or sharing outside the owner's devices. The exact mobile stack, on-device model per platform, peer-to-peer transport/protocol, and exchanged data remain planning decisions; phone memory, battery, and thermal limits are real constraints to verify. Building/signing an iPhone app requires Apple tooling and an Apple developer identity; Android requires the Android SDK.

RAG and the KG are core to the library rather than optional add-ons. Text is chunked with page/section offsets, embedded by a locally running embedding model, and retrieved alongside keyword search; the KG stores entities and relationships extracted from the books, each linked back to its source document and page. Chat and agents may use both retrieval paths, and every answer still cites its sources. Embeddings, the vector index, the graph store, and any reranker run locally: no hosted embedding, vector, graph, or reranking service is permitted.

Full caching means the phone holds the complete permitted library plus the search index, embedding index, KG snapshot, and the on-device model artifact needed for standalone inference. It syncs from the Ground Truth service when reachable and can receive the same approved updates from a paired peer app. Cache updates are incremental and atomic: an interrupted sync leaves the last complete cache usable and clearly dated, never a silently partial "complete" library. Cache size, encryption at rest, and retention remain planning decisions constrained by device storage.

Hermes integration is a first-class mode, not a dependency: when a local Hermes instance is available on the home network, Ground Truth integrates with it for chat/agent work through an explicit local API (no cloud), and when Hermes is absent it runs standalone on its own bundled local model and agent runtime. Both modes share the same library, RAG index, KG, confirmation gates, and local-only boundary. The UI must show which mode is active and what differs; no core workflow may exist only in Hermes mode. The exact integration surface (API/MCP/A2A or equivalent), capability-parity matrix, and per-mode model choices remain planning decisions.

## Approaches considered

1. **Local-network web app plus local model plus mobile clients — recommended and selected as the starting proposal.** One maintained service makes the library accessible from household devices; iPhone and Android apps are thin clients over the LAN with a local library cache. No cloud or internet is required at runtime. It assumes the server, local network, and power are available.
2. **Portable laptop/mini-PC kit.** Better if the normal home server or network is unavailable, but adds a dedicated device, duplicated storage, and extra maintenance. Defer unless power/network resilience is a first-version requirement.
3. **Offline library without AI.** Most reliable and simplest to maintain, but misses the requested AI-powered chat. Keep as a degraded mode within option 1 rather than the whole product.

## Constraints and safety boundaries

- Offline means the complete intended reading, search, and local-AI chat experience works with internet disconnected, assuming the home server, LAN, and power remain available. No cloud inference, hosted embeddings, external search, analytics, or required internet calls are allowed at runtime. Resource sync happens automatically when internet is available, using configured, rights-cleared sources; sync failure must not degrade the already-installed offline experience.
- Self-contained refers to the software stack, model, and synced resources being managed locally as one deployment; compatible radio/SDR devices remain external hardware requirements. The first installation may need connectivity to obtain permitted resources and model/runtime files, but the installed system must restart and operate offline without external accounts or services.
- Pantry Helper's database-backed inventory and browser-local Emergency Plan/pet-supply data remain separate unless a future approved design specifies a safe, reversible bridge. If deployment changes browser origin, preserve access to existing browser-local data or use an explicit verified non-destructive migration.
- A home-network service is not power-independent. During a power outage it works only while the node and network have power; this design does not yet include UPS sizing for the household server. The Pi 4 node is the portable exception (owner directive 2026-12-19): it carries a display and a battery in a carry case, so it can run the mesh node off mains for a while.
- INTERCEPT features that use local receivers require compatible, connected hardware and their native system tools. Features that depend on remote services or live internet data cannot provide live results offline; retain and label cached/synced data where available, and clearly mark a feature unavailable when it cannot work offline.
- The archived INTERCEPT README warns that some RF/Wi-Fi/Bluetooth functions require authorization and may be legally restricted. Keep an authorization/compliance notice visible and require explicit enablement for monitoring/capture modes.
- Meshtastic and ham-radio operation require compatible local hardware. Transmission controls must be explicit operator actions, never AI-generated or automatic; users are responsible for operating within applicable licensing and radio regulations.
- **Confirmed agent scope:** local agents should cover all tasks within Ground Truth's supported workflows, including the library and configured resource sync, readiness/service status and lifecycle, and enabled Pantry Helper, INTERCEPT, Meshtastic, and ham-radio workflows. This grants app-scoped task coverage, not unrestricted machine access: expose only explicit local application APIs; no arbitrary shell, general host administration, cloud inference, or unconfigured external services.
- Agents may perform ordinary reversible in-app actions when the user's request authorizes them. Require explicit user confirmation before destructive or irreversible data changes, external writes/publication, or communications to other people. Configured rights-cleared resource sync remains allowed under its existing automatic-sync policy; agents must not invent new remote destinations. Any RF emission, including a Meshtastic send or ham transmission, requires an explicit operator review/confirmation in the UI; no AI response, agent, startup hook, background sync, or retry may transmit autonomously. INTERCEPT monitoring/capture retains its visible authorization notice and explicit operator enablement.
- Chat responses must identify their source documents and must not imply that retrieved text is authoritative, current, or a substitute for emergency services, medical care, or local official guidance. Display the edition/publication date when known.
- If retrieval returns no relevant material, the answer should state that the local library does not cover the question. No silent fallback to remote AI.
- No public exposure, external publication, or AWS deployment in this design. No personal household inventory, medical profile, or contact list is collected in the initial scope.
- The system should be usable on common phones/tablets and desktop browsers on the home network; exact supported devices and accessibility details are builder decisions unless Brandon specifies otherwise.
- The iPhone and Android apps are standalone with on-device inference and local RAG/KG; they can connect to each other over local peer-to-peer transports and optionally to the Ground Truth service on the home LAN. No cloud relay, internet dependency, telemetry, analytics, hosted services, or public app-store distribution. This is a private household project, not shared outside the owner's devices.
- Mobile offline depth: the apps are standalone with on-device inference (confirmed), so chat, search, and reading work with no server. Phone memory, battery, thermal limits, and model quality must be verified per platform; the server connection is an optional enhancement, not a requirement.
- iOS builds require macOS/Xcode and an Apple signing identity; Android builds require the Android SDK. These toolchain requirements are external prerequisites, not something the Ground Truth server can supply.
- RAG and KG run entirely locally: no hosted embeddings, vector databases, graph services, or rerankers. Index and graph artifacts are stored and backed up with the library and rebuilt reproducibly from the source files.
- The knowledge graph is derived, not authoritative: every entity and relationship retains provenance to its source document and page/section, and KG output must never be presented as a direct quotation or as sourced fact without that citation.
- The mobile full cache contains library content, the search/embedding indexes, the KG snapshot, and the on-device model artifact. It is stored with platform at-rest protection where available, respects device storage limits, and is updated atomically with a visible sync date; a stale or partial cache must not be presented as complete.
- Peer-to-peer app connections are local-only and explicitly paired: authenticated, user-approved, never publicly discoverable, and restricted to approved household content. No cloud relay or account service is used for sync between devices.
- The project is private: no public distribution, publication, store listing, or sharing outside the owner's devices.
- Hermes integration is local-only: no hosted Hermes service, cloud relay, or external account. In standalone mode the app must not require Hermes to start, answer questions, or perform supported agent tasks; integration-only features must be listed and degrade explicitly when Hermes is absent.
- The same safety gates apply in both modes: typed local tools, explicit confirmation for destructive/external actions and every RF emission, and no autonomous transmission or host shell access.

## Non-goals

- Buying hardware, batteries, books, or subscriptions.
- Automatically downloading or redistributing copyrighted books.
- Building a general-purpose internet chatbot or disaster-management authority.
- Public hosting, AWS testing, multi-household accounts, or remote access.
- A portable/off-grid power solution in the first version.
- Merging INTERCEPT's legacy code and dependency stack into the main library/chat service.

## Builder decisions

Choose the smallest maintained stack compatible with the lab's existing services. Prefer established local model and document-indexing components over custom inference or a bespoke vector database. Keep the book files in a plainly backed-up directory with metadata and make the indexed search data reproducible from those source files. The app should degrade cleanly if the model is unavailable. Package INTERCEPT as an isolated local service/module managed as part of Ground Truth, with no public exposure and with required hardware/system dependencies explicitly detected and reported. Keep setup, service lifecycle, resource-sync status, and hardware readiness accessible from one guided setup and one home interface.

## Acceptance criteria for the first usable release

1. With internet disconnected, a household device on the local network can open the library, search documents, and submit chat questions to the local model; no core feature requires WAN access.
2. Chat answers that use library content identify the relevant document and page/section; unsupported questions are explicitly marked as not covered by the library.
3. Stopping the model service does not prevent browsing or searching the library.
4. With internet available, configured rights-cleared resources sync automatically; a sync failure leaves existing local resources usable. No runtime request leaves the local network; verify through configuration review, network observation, and a test with WAN disconnected.
5. Each imported title has bibliographic and rights/source metadata; no unlicensed book content is included.
6. The running UI is exercised at desktop and phone-sized viewports, including empty library, loading/model unavailable, successful cited answer, and no-source answer states. Screenshots are included with the release.
7. README documents installation, offline operation, importing permitted documents, backups, model start/stop, limitations, and recovery.
8. INTERCEPT is available through Ground Truth without internet after installation; modules requiring local hardware report missing devices clearly, and internet-dependent modules use labeled cached data or explain why live operation is unavailable offline.
9. INTERCEPT's local module starts/stops with Ground Truth, remains isolated from its library/chat service, and is not exposed as the retired standalone service.
10. With internet disconnected, a compatible local Meshtastic node can send and receive mesh messages through Ground Truth; the app also exposes locally stored Meshtastic and ham-radio references.
11. A supported ham transceiver can be monitored/logged and transmission is available only through an explicit operator action; no AI response or background sync can key a transmitter. Verify against a simulator or controlled test setup before any authorized live RF test.
12. With internet disconnected, the local LLM completes chat and representative end-to-end agent tasks across enabled Ground Truth workflows. Verify tool calls remain local, cloud fallback and arbitrary host-shell access are absent, destructive/external actions require confirmation, and every RF transmission requires an explicit operator action.
13. A new user can install/initialize the complete software stack through a guided path, then launch and manage normal use from one local interface without routine shell commands or separate service administration.
14. On startup and in the UI, show clear offline/online and resource-sync status, local-model readiness, and Meshtastic/ham/INTERCEPT hardware or dependency readiness, with actionable plain-language guidance for missing components.
15. Pantry Helper's core inventory and Emergency Plan workflows are accessible from Ground Truth offline; its existing data stores remain intact, with no silent merge/reset. Online-only vision/catalog features degrade clearly when their local/cache data is unavailable.
16. With internet disconnected and no server running, each iPhone and Android app opens the library, searches, and answers chat questions using its on-device model with document/page citations; no feature requires WAN access, and no mobile telemetry or hosted call is observed.
17. Two paired apps connect directly over a local transport and exchange approved library/index/KG updates; an unpaired device cannot connect, and no cloud relay is used. The apps also keep the cached library readable/searchable when the Ground Truth server is unreachable and resume server features when it returns.
18. With internet disconnected, chat answers use RAG retrieval over the local library and cite the retrieved document and page/section; unsupported questions are still marked as not covered.
19. The local KG is queryable offline, returns entities/relationships with their source document and page, and can be rebuilt from the library sources with the recorded extraction model/version and no network access.
20. After one complete sync from the server or a paired peer, a mobile device with the server unreachable can open, search, and read the full permitted library, query the cached KG snapshot, and run on-device chat with citations; an interrupted sync preserves the previous complete cache and is labeled with its sync date rather than appearing current.
21. With a local Hermes instance available, Ground Truth integrates for chat/agent work over a local API, and all actions still pass the same confirmation/RF gates with no cloud inference.
22. With Hermes absent, Ground Truth starts and completes the core workflows (library, RAG chat with citations, KG query, mobile sync) on its own local model; the UI names the active mode, and no core feature or startup path depends on Hermes.
23. A documented retrieval evaluation set (questions with expected document/page answers) meets the agreed accuracy threshold, and KG extraction precision is measured on a recorded spot-check sample with every sampled fact traceable to its source.

## Builder check

An independent builder review identified three decisions that materially affect the implementation plan:

1. **Outage boundary — answered:** Brandon requires the full intended app to work when disconnected from the internet. The current proposal assumes the home server, LAN, and power remain available; server/network/power outage operation is not included.
2. **Compute capacity:** What host hardware is available for local inference and indexing? Capacity determines feasible model and indexing choices and could change whether the local-chat design meets expectations. This can be checked during planning if the intended host is identified.
3. **Source formats:** Will the starter library include scans or other documents needing OCR, or only text-extractable files? OCR changes ingestion scope and can affect page/section citation reliability.

The builder skipped title selection and routine stack/UI choices as appropriate to leave for planning or the implementer. Risk noted: unknown source formats may add OCR and citation work. INTERCEPT integration adds a substantial native-tool and hardware matrix; verify compatibility before promising every radio mode on the selected host.

Scope added later (2026-12-13) does not change the outage boundary but adds material decisions: the mobile stack and signing path, standalone on-device inference and peer-to-peer sync, the embedding model/vector index/KG store and extraction pipeline, the mobile full-cache size and encryption, and the Hermes integration surface plus standalone parity. These are tracked in the confirmed requirements and open items below; none is approved by this document.

## Confirmed requirement and remaining planning defaults

- **Confirmed:** the full intended experience must work without internet, and configured resources should sync automatically when internet is available. Sync is not a runtime dependency and must not make offline use fail.
- **Confirmed:** a local LLM must power both chat and agent use, without cloud inference or remote fallback.
- **Confirmed:** local agents should handle all tasks related to Ground Truth. The design interprets this as end-to-end coverage of supported app workflows via local allowlisted APIs, not general host or unrestricted network control; destructive data changes, external writes/publication/communications, and RF emission retain explicit confirmation gates. Configured resource sync remains governed by its automatic-sync policy.
- **Confirmed:** include the full INTERCEPT application within Ground Truth as an isolated bundled module/service, not as a separate standalone deployment and not as a port into the main app.
- **Confirmed:** support offline Meshtastic messaging through a local node, and ham-radio reference plus compatible transceiver monitoring/logging and operator-controlled transmit.
- **Confirmed:** the product should be self-contained and easy to use; the proposed interpretation is one locally managed deployment, guided setup, and one user-facing interface. External radio devices remain hardware requirements.
- **Confirmed:** support the Pantry Helper project. **Integration boundary still open:** proposed default is a bundled, isolated local module with separate persistence; no inventory/plan data merge or migration without an approved design.
- **Confirmed:** include iPhone and Android apps. **Confirmed:** the apps are standalone with on-device inference and can connect to each other (local peer-to-peer) as well as optionally to the home server; the project is private, with no public distribution. **Mobile boundaries still open:** mobile stack, on-device model per platform, peer-to-peer transport/protocol and exchanged data, cache size/encryption, and signing/distribution details.
- **Confirmed:** the book library must be fully integrated with RAG and a knowledge graph, and mobile apps must fully cache library content, indexes, and KG when online for offline use. **Implementation choices still open:** local embedding model, vector index, KG schema/store, extraction pipeline, cache size/encryption, and delta-sync mechanics.
- **Confirmed:** full integration with Hermes and full operation without Hermes. **Still open:** the local integration surface, the capability-parity matrix, mode detection/UI, and which model each mode uses.
- **Current scope assumption:** the home server, LAN, and power remain available during internet disconnection; a portable fallback and operation through server/network/power outages are not included.
- **Recommended format default (not yet approved or implemented):** allow user-supplied/explicitly rights-cleared text-extractable PDF, EPUB, HTML and TXT; defer scanned PDFs/OCR unless approved and citation fidelity is tested.
- During planning, inspect the proposed host's actual capacity before selecting a local model; this is a verification task, not an assumption that current hardware is sufficient.

## Task 0 readiness assessment (2026-11-19)

The read-only evidence and recommendations are recorded in [`docs/superpowers/specs/2026-11-19-ground-truth-task-0-decisions.md`](../superpowers/specs/2026-11-19-ground-truth-task-0-decisions.md). This document is still a draft: **the assessment does not approve the design, select a deployment host/model, authorize hardware use, or clear implementation.**

Recommended defaults from the live assessment:

- Keep `ollama-gpu` on `proxmox-03` as an optional inference endpoint only. The observed 4-GiB RTX 3050 Ti had about 1.1 GiB free while `llama3.2:3b` was resident; its 10-GiB container had nearly all 2-GiB swap consumed. That existing model is only a candidate for later tool/citation/offline evaluation, not a production choice. Do not place the full app/library/INTERCEPT stack on this guest or infer performance from its model list.
- Do not add the app to the existing `pantry-helper` guest. Approve and size a separate host/storage target before packaging. Keep Ground Truth's stores, Pantry Helper's database and its browser-local emergency-plan/pet data separate.
- Begin with text-extractable PDF/EPUB/HTML/TXT and no OCR. Import only material the household owns or has permission to process. Do not enable automatic remote sync until per-item rights for storage, extraction/indexing and updates are recorded; the reviewed Ready.gov page is not a general open license or a verified sync API.
- Treat the INTERCEPT archive as source only. Its project declares Apache-2.0, but dependency/native-tool rights, reproducible builds, configuration, compatible receivers and selected modes remain unreviewed. A single RTL2838 USB device was visible on `hermes-01`; retired ADS-B/INTERCEPT services are inactive/removed. No Meshtastic node or ham transceiver/interface is confirmed in the inspected NetBox records or host probe; this does not prove none exists elsewhere.
- Restrict agents to explicit typed local app APIs; do not expose shell, arbitrary file/SQL access, host administration, cloud inference or unconfigured endpoints. Require a separate operator confirmation for each RF emission.

Task 0 remains **open** until Brandon chooses the app host/storage, confirms source/format policy, identifies and authorizes radio hardware, selects any INTERCEPT modes after dependency/license review, approves the Pantry Helper same-origin route and offline enrichment path, and accepts the exact tool/confirmation/audit catalog. See the decision record for evidence, limits and the full unresolved list.

## Open items for planning

- Select the starter book list and verify each source's license/permission before acquiring or importing it; automatic sync has no approved source yet.
- Select and approve a dedicated app host/storage budget. `ollama-gpu` capacity and the existing `pantry-helper` guest have been inspected but neither is approved to host the full stack.
- Approve the text-extractable PDF/EPUB/HTML/TXT default or choose an OCR scope for scans.
- Identify the Meshtastic node, ham-radio transceiver and supported interfaces; verify location/permission and safe test methods. No such hardware was confirmed in the inspected NetBox records or host probe; that does not prove none exists elsewhere.
- Choose any INTERCEPT first-release modes after reviewing component licenses, build reproducibility, legal/authorization boundaries and compatible hardware. Do not restore the retired service or old auth database.
- Approve the typed local agent tool inventory, reversible-action/undo policy, audit trail and confirmation UI for destructive/external actions and RF emission; do not grant arbitrary shell or host-administration access.
- Confirm Pantry Helper's same-origin proxy path and local/cached vision/catalog behavior while preserving its existing database and browser-local data.
- Approve the decisions in [`docs/superpowers/specs/2026-11-19-ground-truth-task-0-decisions.md`](../superpowers/specs/2026-11-19-ground-truth-task-0-decisions.md) before implementation begins.
- Define extraction/indexing coverage per supported format and preserve page/section references where possible.
- Define the mesh node protocol: what a node advertises (capabilities), discovery, pairing/authentication, which data replicates between nodes (library, indexes, KG snapshot, settings), conflict handling, and the trust model. The Pi 4 is the first non-server node. Draft: [`docs/planning/2026-12-19-mesh-node-protocol.md`](../planning/2026-12-19-mesh-node-protocol.md). Decided by Brandon 2026-12-22: individual per-device pairing (no shared mesh key), phones may serve inference only while charging and off by default, a per-node storage cap on the Pi 4, and per-node radio confirmation.
- Choose the mobile approach: native Swift/Kotlin versus a cross-platform framework; select the on-device model per platform (size, quantization, RAM, battery, thermal limits) and verify it can run RAG chat with citations.
- Define the peer-to-peer app protocol and transports (Wi-Fi Direct/hotspot, Bluetooth, or platform equivalents), pairing/authentication, and exactly what library/index/KG data is exchanged.
- Confirm the Apple developer identity, macOS build host, and Android SDK/signing setup for private device installation; no public app-store release is planned.
- Choose the local embedding model, vector index, KG schema/store, and extraction pipeline; verify they fit the approved host's compute/memory alongside the chat model.
- Define the mobile full-cache budget, at-rest encryption, delta-sync and verification method, and how the app proves a cache is complete rather than partial.
- Define the Hermes integration surface (local API/MCP/A2A), mode detection, the Hermes-vs-standalone capability matrix, and per-mode model choices; verify the standalone model fits the host without Hermes.

## Planning update (2026-12-19)

The dev team produced five decision briefs under [`docs/planning/`](../planning/) covering the INTERCEPT module audit, starter-collection rights, mobile stack, Hermes integration surface, and the RAG/KG spike protocol, plus a [Task 0 consolidation](../planning/2026-12-19-task-0-consolidation.md) that lists what is approved, what is recommended pending owner acceptance, and the hardware/signing items only the owner can resolve. These are recommendations, not approvals; this design remains a draft until Brandon approves it.
