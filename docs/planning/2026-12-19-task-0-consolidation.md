# Ground Truth — Task 0 consolidation (2026-12-19)

**Status:** paper work complete for everything that does not require radio hardware or signing identities. Design approval remains the gate for implementation. Owner-only items are listed at the end.

## Approved decisions (recorded 2026-12-18, "Do your rec")

- Source/format policy: text-extractable PDF/EPUB/HTML/TXT only; no OCR until citation fidelity is tested.
- Host: dedicated new LXC on proxmox-01, not shared with `pantry-helper` or `ollama-gpu`; starting budget 8c / 16G / 200G, root disk on `synology-lvm-lxc`. `ollama-gpu` stays an optional inference endpoint only.
- INTERCEPT: bundled isolated module, reference/cached data first; radio modes only after hardware is identified.
- Pantry Helper: bundled same-origin module with separate persistence; no data merge.
- Agent surface: typed local app APIs only; explicit confirmation for destructive/external actions and every RF transmission.
- Mobile: native Swift + Kotlin, private signing only.
- Spike stack: MiniLM-class embedding + sqlite-vec + SQLite-backed KG.

## Recommendations from the 2026-12-19 briefs (recorded on owner acceptance)

Source: `docs/planning/2026-12-19-*.md` (commit 6cd75b0).

- **INTERCEPT first release:** reference/cached data only. No live SDR receive modes, no transmit/active modes, no WebSDR proxying, no outbound fetches. Any bundled tool requires an SBOM and confirmed upstream license texts first (rtlamr is AGPL-3.0; several tools are GPLv3/GPLv2).
- **Mobile:** llama.cpp + GGUF on both platforms, Q4_K_M; ~1B model baseline, ~3B flagship cap, 7-8B opt-in only. One SQLite store with FTS5, sqlite-vec and KG tables. Peer sync over shared LAN/hotspot with mDNS discovery, TLS, QR-bootstrap pairing and signed manifests; no seamless Apple↔Android transport exists. Full cache roughly 1.0-3.5 GB. At-rest encryption via Keychain/Keystore. Private installs: iOS Ad Hoc, Android sideload.
- **Hermes integration surface:** local HTTP `api_server` behind an `AgentRuntimeAdapter`, A2A as optional peer delegation only. Mode detection is bounded and fails open to standalone; Hermes mode is marked unavailable unless its model endpoint is local-model compliant. Note: this host's current Hermes config uses remote endpoints, so it would not qualify as-is.
- **RAG/KG:** adopt the spike protocol in `2026-12-19-rag-kg-spike-design.md` (chunking with citation offsets, RRF hybrid retrieval, 15-question eval set, Recall@5 >= 0.80, refusal on uncovered questions = 1.00, groundedness >= 0.95, KG provenance schema, deterministic rebuild and restore checks, explicit falsification criteria).
- **Starter collection:** text-extractable only. Best rights-clean picks: FEMA/Ready.gov planning guides, FM 4-25.11 First Aid, USDA home canning guide, FM 21-76, Ready.gov comms sheets, Project Gutenberg homesteading texts. Avoid Hesperian "Where There Is No Doctor" (restricted license). Gaps with no clean source yet: modern civilian first aid, off-grid power, ham-radio operations.

## Owner-only items (hardware and identities)

1. Meshtastic node: model, interface, location, authorization. No integration design beyond the confirmation gate until the device is identified.
2. Ham transceiver: model, interface, location, transmit authorization.
3. Apple developer identity, macOS build host, Android signing key.
4. Any change to the 8c / 16G / 200G host budget.

## Build order once the design is approved

1. Provision the dedicated LXC on proxmox-01 (8c/16G/200G, root on `synology-lvm-lxc`).
2. Task 1: app shell, readiness, guided setup.
3. Task 2: library, ingestion, RAG, KG, resource sync, evaluation set.
4. Task 3: local chat, agent runtime, Hermes/standalone dual mode.
5. Task 5: Pantry Helper same-origin proxy with preserved origin and offline enrichment states.
6. Task 4: INTERCEPT reference module (cached data only).
7. Task 8: mobile shells; the iOS build waits on the macOS host and signing identity.
8. Tasks 6 and 7: Meshtastic and ham integrations, blocked on hardware.
9. Task 9: integrated acceptance, offline test, release package.
