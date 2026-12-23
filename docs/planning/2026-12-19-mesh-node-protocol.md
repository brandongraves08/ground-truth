# Mesh node protocol - v0 draft

**Status:** draft for Brandon's approval, 2026-12-19. Nothing here is approved design; the design doc only states the mesh principle ("every device is a node, running what it can"). This brief proposes the protocol that principle needs.

**Scope:** one private mesh of Ground Truth nodes on a household LAN: the Pi 4, the household server, iPhone and Android apps, and any desktop install. Local-only, no cloud relay, no account service.

## Principles

1. Every node is the same kind of thing. Capability differs; rank does not.
2. No device is permanently the server. Any node can serve the web UI, hold the library, run inference, or accept a sync if it can do the work.
3. Explicit pairing is the only way into the mesh.
4. A node that loses the mesh keeps working with what it holds, and says so.
5. Radio is special: a node with attached radio hardware never transmits without an operator confirming on that node.

## Identity and capabilities

- Each node generates a long-lived Ed25519 keypair on first run. Node id = base32 of SHA-256 over the public key. Private key stays in the platform's protected storage.
- A capability record is signed and versioned: platform and arch, free storage, models present (name, size class, runtime), services it can run (web UI, library, inference, KG query, source sync, board/dashboard), attached radios, power state (mains, battery level).
- Roles are derived from capabilities, not assigned: archivist (holds library), oracle (can infer), gateway (can reach the internet for rights-cleared sync), bridge (has radio). One node can hold several.
- Capability records expire (TTL with heartbeat), so a sleeping phone is not treated as available.

## Discovery

- LAN only: mDNS (`_groundtruth._tcp.local`) carrying node id, port and protocol version.
- Bootstrap without mDNS: a manual address or a QR code carrying address, node id and a one-time pairing token.
- No discovery outside the local link, no relay, no rendezvous service.

## Pairing and authentication

- Pairing is an explicit action on both nodes: one displays a QR code or short fingerprint, the operator confirms on the other.
- Transport is TLS 1.3 with per-node self-signed certificates. The certificate's SPKI fingerprint must match the pairing code. No central CA, and no trust-on-first-use without the operator seeing the fingerprint.
- After pairing each node stores: peer id, certificate fingerprint, granted scopes, last seen. Revocation is local and immediate.
- Per-node trust rather than one shared mesh secret, because revocation must be individual.

## Scopes

Granted per peer at pairing, default deny: `read-library`, `receive-snapshot`, `request-inference`, `manage-services`, `radio-status`, `radio-control`. `radio-control` never authorizes autonomous transmission; every RF emission needs the operator on the node with the radio.

## Replication

- Library content is content-addressed (SHA-256) and append-only. A node never overwrites a blob; deletes are tombstones retained for a fixed period.
- Indexes and the KG are derived artifacts, each tagged with the source-set hash and pipeline version. Nodes do not merge them: a node either rebuilds from sources or accepts a snapshot whose source hash matches its library. That removes merge conflicts by design.
- A snapshot is a manifest (paths, hashes, sizes) followed by the blobs. Applying is atomic: write a new generation directory, verify every hash, then flip a last-good pointer. An interrupted transfer leaves the previous complete snapshot.
- Settings are node-local by default. A small shared set (language, library source list) can sync last-writer-wins per field. Node-specific settings (model selection, storage caps) never replicate.
- Pantry Helper inventory and its browser-local emergency data stay out of mesh replication unless a separate approved design says otherwise.
- Mobile caches use the same manifest and hash rules the design already requires.

## Work routing

- To find a capability, a node queries the mesh and gets signed capability records with TTL. Actual work is point-to-point after that, no broadcast storms.
- If no node satisfies a request, the local node degrades explicitly (keyword search when no embedding service, a clear "model unavailable" state), never silently.
- An inference request names a model class and a data policy. A node may refuse content scoped above its policy.

## Failure handling

- Partition: every node keeps working standalone; on rejoin, manifests are compared by hash and only missing blobs move.
- Stale data is always dated and versioned in the UI, never presented as current.
- Conflicting tombstones resolve by a per-entry counter with node-id tiebreak, and the loser is kept in an audit log.
- A revoked node is dropped from the trust list and its records are ignored.

## Security boundaries

- The mesh never crosses the LAN boundary on its own: no relay, no account service, no public discovery.
- Every message is authenticated per node and checksummed.
- At-rest protection where the platform provides it.
- Pairing, scope changes, snapshot applies and radio actions are written to a local audit log.

## Hardware reality

Nodes differ sharply: a Pi 4 has 4-8 GB and no accelerator, phones have an NPU but a battery, a server may have a GPU. The protocol therefore never assumes a model fits everywhere. Model artifacts are named by size class and platform runtime, and a node advertises only what it actually has. A node without radio hardware reports "radio unavailable", not an error.

## v0 cut line

- Two-node mesh: Pi 4 plus household server, with mDNS discovery, QR pairing, capability query and a library snapshot.
- A phone joins as a cache node (receives snapshots, serves nothing) in v0.
- KG replication, shared settings and radio scopes wait until v0 proves pairing and transfer.

## Decisions (Brandon, 2026-12-22)

- **Trust default:** pair each device individually. No shared household mesh key - revocation must be per node.
- **Phones and inference:** a phone may serve inference to the mesh while charging, off by default per phone. Capability records carry power state, so an unplugged or thermal-limited phone stops advertising.
- **Pi 4 storage:** a storage cap set per node, tunable to whatever card or SSD is installed - not the full library by default.
- **Radio confirmation:** per node. The operator on the node with the radio confirms each transmission; no other paired node can key it.
