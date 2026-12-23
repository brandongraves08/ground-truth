# Node illustrations

![Ground Truth mesh](mesh-overview.svg)

One card per kind of node in the Ground Truth mesh. These are documentation illustrations, not app UI: they show what each kind of device is, not a screen design.

| Node | Card |
|---|---|
| Raspberry Pi 4 | ![Raspberry Pi 4 node](nodes/pi4-node.svg) |
| Household server | ![Household server node](nodes/server-node.svg) |
| iPhone | ![iPhone node](nodes/iphone-node.svg) |
| Android | ![Android node](nodes/android-node.svg) |
| Desktop | ![Desktop node](nodes/desktop-node.svg) |

What the cards claim, and nothing more:

- **Raspberry Pi 4** - the portable exception. Display and battery in a carry case, so it runs off mains for a while. First non-server node in the mesh.
- **Household server** - mains-powered home service. Holds the full library and indexes, serves the web UI to peers.
- **iPhone / Android** - standalone apps with an on-device model and local RAG/KG. Pair peer-to-peer, optionally use the home LAN.
- **Desktop** - any desktop install or browser on the home network, contributing whatever the machine can do.

Roles (archivist, oracle, gateway, bridge) are derived from capabilities, not tied to a device kind, so the device cards do not carry role labels. See [the mesh node protocol](../planning/2026-12-19-mesh-node-protocol.md) and the [design doc](../design/ground-truth-design.md).

## Derived roles

Roles are not devices and not assignments. A node takes a role by having the capability, and can hold several at once.

| Role | Card |
|---|---|
| Archivist | ![Archivist](roles/archivist.svg) |
| Oracle | ![Oracle](roles/oracle.svg) |
| Gateway | ![Gateway](roles/gateway.svg) |
| Bridge | ![Bridge](roles/bridge.svg) |

- **Archivist** - holds the library and indexes.
- **Oracle** - runs inference.
- **Gateway** - reaches the internet for rights-cleared sync.
- **Bridge** - has radio hardware, and still needs an operator on that node for every transmission.

The drawing conventions are in [STYLE.md](STYLE.md). Source files are the SVGs in `nodes/`, `roles/`, `flows/` and `mesh-overview.svg`; edit those, not exports.

## Protocol flows

| Flow | Card |
|---|---|
| Pairing | ![Pairing](flows/pairing.svg) |
| Snapshot apply | ![Snapshot apply](flows/snapshot-apply.svg) |

- **Pairing** - explicit on both nodes: one shows a QR with the address, node id and one-time token, the other confirms the SPKI fingerprint. TLS 1.3 with no central CA; scopes are granted per peer and default deny; revocation is local and immediate, and it all lands in the local audit log.
- **Snapshot apply** - the manifest (paths, hashes, sizes) then the content-addressed blobs. The target stages a new generation, verifies every hash, and only then flips the last-good pointer. A bad hash or an interrupted transfer leaves the previous snapshot in place.
