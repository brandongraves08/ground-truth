# Ground Truth

![Ground Truth mesh](docs/illustrations/mesh-overview.svg)

A private, offline-first preparedness reference for the household: a local library with local RAG and a knowledge graph, run by local AI that works with Hermes or standalone without it. Planned integrations cover INTERCEPT, Pantry Helper, Meshtastic and ham radio. Standalone iPhone and Android apps cache the full library, indexes and KG, and sync directly with each other. Every device that runs it is a node in one mesh, running the part of Ground Truth its hardware can do.

**Status: early implementation.** The app shell and the library core (schema, ingest, FTS search, citations) are in the repo with tests. Deployment choices - host, mobile stack, radio hardware - are still open; nothing is deployed and no models are pulled.

## The shape of it

- Offline first: core features work with the internet disconnected - library, search, chat with citations, KG queries. The runtime stays local; cloud relay, account service and telemetry are excluded by design.
- One mesh, many kinds of node: the Pi 4, the household server, iPhones, Androids and desktops join as peers. No device is permanently the server; roles follow capability.
- Standalone mobile: each app runs its own on-device model and local RAG/KG, so it answers without a server, and pairs peer-to-peer when it wants to exchange library, index and KG updates.
- Hermes in or out: fully integrated with Hermes, fully operational without it. Ground Truth owns its library, indexes and citations in both modes.

## Node kinds

| Node | Card |
|---|---|
| Raspberry Pi 4 | ![Raspberry Pi 4 node](docs/illustrations/nodes/pi4-node.svg) |
| Household server | ![Household server node](docs/illustrations/nodes/server-node.svg) |
| iPhone | ![iPhone node](docs/illustrations/nodes/iphone-node.svg) |
| Android | ![Android node](docs/illustrations/nodes/android-node.svg) |
| Desktop | ![Desktop node](docs/illustrations/nodes/desktop-node.svg) |

The Pi 4 is the portable exception: display and battery in a carry case, so the mesh keeps running off mains for a while. Roles (archivist, oracle, gateway, bridge) are derived from capabilities, never assigned to a device permanently.

## Protocol flows

| Flow | Card |
|---|---|
| Pairing | ![Pairing](docs/illustrations/flows/pairing.svg) |
| Snapshot apply | ![Snapshot apply](docs/illustrations/flows/snapshot-apply.svg) |

Pairing is explicit on both nodes, with per-device trust and immediate local revocation. Snapshots apply atomically: verify every hash, then flip the last-good pointer.

## Documents

- [Design](docs/design/ground-truth-design.md) - requirements, constraints and open decisions.
- [Implementation plan](docs/plans/ground-truth-implementation-plan.md) - proposed workstreams and verification gates.
- [Planning briefs](docs/planning/) - mesh node protocol, mobile stack, Hermes integration surface, RAG/KG spike and more.
- [Task 0 decision record](docs/superpowers/specs/2026-11-19-ground-truth-task-0-decisions.md)
- [Illustrations](docs/illustrations/) - node, role and flow cards, plus the drawing style.

## Decisions so far (2026-12-22)

- Pair each device individually; no shared household mesh key.
- A phone may serve inference only while charging, off by default.
- The Pi 4 gets a storage cap set per node, not the full library by default.
- Radio transmissions are confirmed per node, by the operator at the radio.

## Boundaries

- **Pantry Helper's integration and data-sharing boundary remains open** pending an explicit decision; its existing data stores must not be merged or migrated by assumption.
- Private household project: no public distribution, no cloud dependency at runtime.
- Any radio transmission is operator-initiated from the UI; neither the AI nor a background task may transmit on its own.
