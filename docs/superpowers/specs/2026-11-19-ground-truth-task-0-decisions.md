# Ground Truth Task 0 — readiness decision record

**Observed:** 2026-11-19 (America/Chicago)
**Disposition:** Read-only assessment complete; recommendations below are not design approval. **Task 0 and design approval remain gates. Do not begin implementation or deployment.** No models, resources, services, hardware, networks, or Pantry Helper data were changed.

> **Update 2026-12-23:** Brandon approved the design ("approved" in chat). See [Owner decisions update](#owner-decisions-update-2026-12-23) at the end of this record. Deployment, purchases, model pulls, RF transmission and hardware use remain gated by the owner-only items listed there.

## Decision summary

| Area | Recommended default | Evidence / confidence | Still unresolved |
|---|---|---|---|
| App placement | Do not add Ground Truth to either existing constrained guest. Reserve a separate, owner-approved local target and size corpus/index/sidecars before packaging. | Live NetBox + Proxmox guest state; high for current limits, low for future free capacity. | Which host and storage; deployment target approval; corpus size/retention. |
| Local inference | Treat `ollama-gpu` on `proxmox-03` as an optional inference endpoint only. Use the already-present `llama3.2:3b` as a *candidate for evaluation*, not a selected production model; retain a conservative 3K context until full-loop tests. No pull. | Live Ollama API and PVE host GPU/guest state; high for the snapshot, not a performance or suitability test. | License review, actual tool-call behavior, cited-answer quality, latency, concurrency, long-context and offline-restart tests; final model/host. |
| Documents | Initial import allowlist: user-supplied or explicitly rights-cleared text PDFs, EPUB, HTML, and TXT. Require extractable text for PDFs; defer OCR/scans. Keep original bytes and source/license metadata. | Recommendation; app has no ingestion implementation yet. | Final parser/format support, OCR decision, citation accuracy per format. |
| Remote sources/sync | Default to no automatic external source until an individual item/source has documented rights for storage, extraction/indexing, and updates. Start with manual import of material the household owns or has permission to process. | FEMA Ready.gov terms reviewed; no general open license or machine-readable sync contract verified. | Named source allowlist, permissions for local extraction/indexing, schedule, deletion/update/withdrawal semantics, and retention. |
| Radio / SDR | No radio integration is hardware-approved. Inventory confirms one RTL2838 USB device attached to `hermes-01`; the old `dump1090` and INTERCEPT services are inactive/removed. Do not claim it is free for repurposing. | Live USB probe plus retirement record; high for that host at observation time. NetBox has 18 devices and no Meshtastic/radio/transceiver record. | Meshtastic node, ham transceiver, interface/protocol, device access/ownership, first supported receive-only workflow and permitted controlled test method. NetBox absence is not proof no such equipment exists elsewhere. |
| INTERCEPT | Treat the archive as source only, not a restore/deployment image. If separately approved later, scope the first review to local receive-only features and the exact authorized devices; omit WebSDR/live web feeds from offline claims. | Archive SHA-256 and gzip integrity are recorded in the retirement log; 1,255 source entries inspected. | Per-binary/dependency licenses and notices, build reproducibility/pinning, authentication/config recreation, hardware matrix, feature selection, and authorization/compliance review. No restoration authorized. |
| Pantry Helper | Keep the existing FastAPI/React service and its persistence isolated; expose by same-origin reverse-proxy path only if that preserves the current browser origin. No database bridge, merge, reset, or migration. Keep manual inventory/emergency workflows independent of cloud enrichment. | Live guest `pantry-helper` (CT301), source, README, Emergency Plan component and provider docs inspected. | Confirm current public/local ingress and browser origin at design time; choose proxy path; choose local/cached vision and catalog fallbacks. |
| Agent tools | Use a versioned, app-owned allowlist of narrow typed local APIs only. No shell, arbitrary filesystem, SQL, host/PVE administration, general LAN scanning, cloud inference, or unconfigured endpoints. Every radio emission requires a human confirmation at the UI boundary. | Recommendations align with existing design guardrails; no tool implementation exists to verify. | Final per-workflow schemas, authorization/undo rules, audit event fields/retention, confirmation UX, and enablement of each hardware-backed workflow. |

## Verified live capacity snapshot

- NetBox and Proxmox identify `ollama-gpu` as a running LXC on `proxmox-03`: 6 vCPU, 10 GiB configured RAM, 2 GiB swap, 48 GiB root disk. PVE reported 31.9 GB disk used of 50.4 GB; 2.37 GB RAM and essentially the full 2.0 GiB swap in use at observation. Reported memory pressure was ~33.6% (cumulative pressure counter), so it is not evidence of spare production headroom.
- The host GPU is an NVIDIA GeForce RTX 3050 Ti Laptop GPU with 4,096 MiB VRAM. At observation 2,768 MiB was used and 1,128 MiB free. Ollama `0.32.1` answered at `ollama-gpu.thelab.lan:11435`; `llama3.2:3b` (Q4_K_M, 2.02 GB model file) was resident at context 3,072 and occupied 2,788,541,070 bytes of VRAM. The same endpoint lists `qwen2.5:7b` (Q4_K_M, 4.68 GB model file) and two embedding models. Listing or residency does **not** prove tool-call behavior, throughput, answer quality, offline restart, license compatibility, or capacity alongside this app. In particular the 7B weights exceed physical VRAM, and swap pressure makes a CPU-spill assumption unsafe.
- NetBox/PVE identify `pantry-helper` as a running LXC on `proxmox-02`: 2 vCPU, 4 GiB RAM, 2 GiB swap, 20 GiB root disk; PVE reported 13.1 GB used of 21.0 GB, about 250 MiB RAM and 495 MiB swap used. This is the existing app guest, not an approved Ground Truth host; use only the already-authorized Pantry Helper service boundary if a same-origin proxy is chosen.
- These are point-in-time guest metrics, not sustained headroom or a storage quota. No separate app host, persistent volume allocation, model/index concurrency, or corpus sizing was verified. Do not infer that the existing guests can absorb the full stack.

## Content and rights

The proposed text-extractable PDF/EPUB/HTML/TXT allowlist is a conservative product default, not a parser capability already present in this repository. Scanned PDFs are out until OCR is explicitly selected and citation/page fidelity tested. Store source metadata, edition/date, origin, license/permission evidence, file hash, and sync/update status per item; a failed/partial update must not replace the last good original or index.

FEMA's [Ready.gov Free Publications page](https://www.ready.gov/publications) says files are free to download and permits reproducing its campaign publications subject to no alteration of content/photos/graphics/figures and no implied government endorsement. It also says the material was current as of 2025-09-30 and will not be updated regularly after then. This is narrower than a blanket open-content license and is not a verified machine-readable synchronization API. **Do not enable Ready.gov automatic sync by default.** Consider an unchanged, manually selected item only after confirming that private local extraction/indexing fits its terms and checking for third-party rights in that item. Do not scrape the site, transform/repackage the publication, or treat “free download” as permission to redistribute. No copyrighted title was downloaded.

## INTERCEPT source review

The source archive is 84,584,829 bytes, 1,255 entries; SHA-256 `79540accb83937b079820d6c3575a36baed9d41838b4447df9043e7a014324bd`; `gzip -t` passed. The retirement record confirms `.env`, virtualenv, `instance/` and auth DB are excluded; the independent sensitive app-data archive is not part of this review and must not be treated as deployment input. The source tree declares Apache-2.0, but that does not establish license compatibility for every bundled/native tool or redistribute rights; audit every component and preserve notices before packaging.

Archive README/manifests advertise ADS-B/AIS/VDL2 and other SDR decoders; WebSDR/KiwiSDR, Wi-Fi monitor-mode scanning, Bluetooth/Ubertooth discovery/location, Meshtastic, weather/space-weather web feeds and drone Remote-ID/RF scanning. It lists native tools including rtl_sdr, multimon-ng, rtl_433, dump1090, acarsdec, dumpvdl2, ffmpeg, gpsd, aircrack-ng, BlueZ/hcxtools, HackRF/SoapySDR/Ubertooth. Docker builds native components from upstream Git clones (some not commit-pinned) and requires network at build time; a reproducible build and all dependency licenses are not established. The package manifest lists optional `meshtastic`/`meshcore`, but no local node was found or connected. The complete feature list is not a promise of offline operation or hardware compatibility.

## Pantry Helper architecture and data boundary

The current project is a React/Vite web client plus FastAPI/Python backend. Backend persistence is SQLAlchemy-configurable (`DATABASE_URL`, SQLite default in source; deployed operations docs describe PostgreSQL); inventory/recipe records are server-side. The Emergency Plan page stores checklist state and pet-supply records in browser `localStorage` under `pantry-helper-emergency-plan-v1` and `pantry-helper-emergency-pet-supplies-v1`, separate from the API/database. The README/provider docs describe configurable external vision providers and product/catalog lookup (including Open Food Facts); these must not be represented as offline-ready without an independently verified local/cache path. Preserve both DB and current browser origin; an origin change strands browser-local records even if the backend database is untouched. Existing app should remain operational if optional enrichment is unavailable.

## Proposed app-scoped tool catalogue

Expose small, typed local service methods, not generic CRUD/transport primitives:

1. **Library:** search, read an item/section, list metadata/citations, report coverage/readiness; user-authorized file import; no arbitrary path read, arbitrary URL fetch, bulk export, or silent overwrite/delete.
2. **Sync/readiness:** read source allowlist and sync status; request a configured-source sync only within user-approved policy; preview changes and report per-item rights/hash/version. Agents cannot add/edit destinations, licenses, schedules, or retention rules.
3. **Local services:** read health/readiness/version and request only app-owned lifecycle actions. No systemd/Docker/PVE/raw shell controls; destructive service/data actions require confirmation and leave an audit record.
4. **Pantry Helper:** only documented Pantry Helper API operations, scoped to its app/auth rules; show preview for edits; explicit confirmation for deletion/bulk changes. No direct SQL, browser storage access, or cross-app data copy.
5. **INTERCEPT:** read feature/hardware/dependency status and configure app-owned non-transmitting receiver workflows. Require explicit user enablement for monitoring/capture; never enable offensive/unauthorized action, write outside the app, or expose the old auth DB.
6. **Meshtastic:** read node/link state, view allowed local message history, draft and preview. A distinct UI confirmation for each actual send; no agent/background/retry transmission.
7. **Ham radio:** read radio status, locally stored reference/log, prepare/preview an operator-selected action. Separate human confirmation for each transmission with radio/frequency/mode shown; no agent/background/retry keying.

Log actor/task, tool and typed arguments (redacting message/content secrets as needed), target, confirmation identity/time, result, and an idempotency key for consequential actions. Keep only an explicit minimum audit retention after review. The exact catalog, auth model, retention, undo behavior, and confirmation interaction remain design decisions; there is no tool runtime to test yet.

## Unresolved owner decisions required to clear Task 0

1. Name the approved app host and durable storage budget; decide whether the current inference endpoint is acceptable despite full swap and low GPU headroom, or whether a separately sized model target is required.
2. Approve the initial formats/scan-OCR boundary and a per-item rights/source allowlist. Decide whether a manually curated Ready.gov subset is worth a separate rights review; no automatic feed is currently recommended.
3. Identify the actual Meshtastic node and ham transceiver (model, interface, location/host, permission to connect). Decide whether the USB RTL2838 attached to `hermes-01` may be used without disrupting the retired ADS-B/INTERCEPT boundaries. No radio transmission is approved by this record.
4. Decide which INTERCEPT features, if any, are wanted in the first release. Resolve all component licenses, reproducible pinned builds, receiver hardware, legal authorization and configuration/authentication before any restoration or packaging.
5. Approve the Pantry Helper same-origin proxy path and current-origin preservation; select local/cached vision and catalog behavior. Keep both existing data stores separate.
6. Approve the exact typed agent tools, per-action confirmation/undo/audit design, and which workflows are enabled. These recommendations do not approve any agent or RF activity.

## Owner decisions update (2026-12-23)

**Design approved by Brandon on 2026-12-23** ("approved" in chat), after the mesh-of-nodes directive was written into the design. The design is no longer a draft and implementation proceeds on `main`. Deployment, purchases, model pulls, RF transmission and hardware use remain gated by the owner-only items at the end of this section.

Decisions recorded since the 2026-11-19 observation:

- **2026-12-18 ("Do your rec"):** text-extractable PDF/EPUB/HTML/TXT only, no OCR until citation fidelity is tested; a dedicated new LXC on `proxmox-01` sized 8 vCPU / 16 GiB RAM / 200 GiB disk with root on `synology-lvm-lxc`, never shared with `pantry-helper` or `ollama-gpu` (`ollama-gpu` stays an optional inference endpoint only); INTERCEPT bundled and isolated, reference/cached data first with radio modes only after hardware is identified; Pantry Helper bundled same-origin with separate persistence and no data merge; typed local app APIs only, with explicit confirmation for destructive/external actions and every RF transmission; native Swift + Kotlin mobile apps with private signing only; MiniLM-class embeddings + `sqlite-vec` + SQLite-backed KG for the spike.
- **2026-12-22 (mesh protocol):** individual per-device pairing with no shared mesh key; phones may serve inference only while charging and off by default; a per-node storage cap on the Pi 4; per-node radio confirmation.
- **Mesh of nodes (2026-12-19):** the Ground Truth deployment is a mesh of nodes with no fixed server/client role; the Pi 4 is the first non-server node, portable with display, battery and carry case. The remaining mesh protocol items are drafted in `docs/planning/2026-12-19-mesh-node-protocol.md`.
- The 2026-12-19 planning briefs' recommendations (INTERCEPT reference-only first release; mobile llama.cpp/GGUF stack; Hermes local `api_server` adapter with standalone parity; RAG/KG spike thresholds; starter-collection picks) are consolidated in `docs/planning/2026-12-19-task-0-consolidation.md` as accepted planning inputs. They are not deployment approvals.

Still owner-only before deployment:

1. **Radio hardware:** identify the Meshtastic node and ham transceiver (model, interface, location/host, permission to connect) and grant transmit authorization. None has been identified; no RF transmission is approved.
2. **Mobile signing:** Apple developer identity, macOS build host, and Android signing keystore.
3. **App host:** confirm provisioning of the approved LXC (and the Pi 4 node's role), supply the Pi 4's IP address for the blocked node card (`t_2c398eb4`), and approve any change to the 8c / 16G / 200G budget.

## Source record

- Live NetBox API and Proxmox `proxmox-02`/`proxmox-03` guest configuration/status at observation time; live Ollama `/api/version`, `/api/tags`, `/api/ps`.
- Pantry Helper README, `backend/app/db/database.py`, `backend/app/db/models.py`, `backend/app/services/{vision,barcode}.py`, `web/src/pages/EmergencyPlan.jsx`, `web/src/api/client.js`, `VISION_PROVIDERS.md`, `ops/OPERATIONS.md`.
- INTERCEPT source archive listed above and `/root/lab-docs/retirement-log.md` (2026-11-01 retirement record); no restore, install, or execution.
- FEMA Ready.gov [Free Publications](https://www.ready.gov/publications) (accessed 2026-11-19).
