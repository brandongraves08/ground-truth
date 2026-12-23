# Node illustrations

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

Roles (archivist, oracle, gateway, bridge) are derived from capabilities, not tied to a device kind, so the cards do not carry role labels. See [the mesh node protocol](../planning/2026-12-19-mesh-node-protocol.md) and the [design doc](../design/ground-truth-design.md).

The drawing conventions are in [STYLE.md](STYLE.md). Source files are the SVGs in `nodes/`; edit those, not exports.
