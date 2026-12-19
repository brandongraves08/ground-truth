# Pi 4 node provisioning runbook

**Status:** pre-staged 2026-12-19, to execute when the Pi 4 is powered on and its address is known. Kanban card `t_2c398eb4` on the ground-truth board tracks it.

**Role of this node:** Ground Truth dev environment and a mesh node (library/sync/board services; inference only if the model fits).

## 0. Facts to settle at execution time

- The Pi 4 is unrecorded: not in NetBox, DNS, lab-docs or the UniFi client list as of 2026-12-19.
- Which OS is on its card (Raspberry Pi OS, Ubuntu, something else) and whether it is 64-bit. Confirm before touching anything.
- Whether it is wired (preferred for an always-on node) or Wi-Fi.

## 1. Identify and record before relying on it

1. Power the Pi, find it in the UniFi client list by MAC, note the MAC and current IP.
2. Add a UniFi DHCP reservation for that MAC. Never reserve offline from a stale address.
3. Add a NetBox device record (manufacturer, model, site, serial, primary IPv4) and a DNS name.
4. Confirm `getent hosts <name>` resolves to the reserved address.

## 2. Base system

- 64-bit OS, updated, hostname set, timezone America/Chicago.
- SSH key-only (Hermes key added), password auth disabled, root login disabled.
- `avahi-daemon` installed for mDNS (the mesh discovery path).
- Note RAM and free disk in the card comment; a 4 GB Pi should not be expected to run a large local model.

## 3. Hermes and the board

1. Install Hermes for arm64 Linux with the documented method (load the `hermes-agent` skill on the node before configuring).
2. Verify `hermes kanban boards list` shows `ground-truth`, and `hermes kanban boards switch ground-truth`.
3. Confirm the board is readable and commentable from the Pi.

## 4. Ground Truth dev toolchain

- Clone `brandongraves08/ground-truth` (docs only today) and create a Python venv.
- Install Node only if the mobile/web stack needs it.
- No app implementation: Task 0 and design approval still gate that.

## 5. Mesh node prerequisites

- Fixed LAN address (step 1), TLS certificate generation for the node identity, and the pairing QR flow once the mesh protocol draft is approved.
- Do not open the node to the internet.

## 6. Acceptance

- Reachable by recorded name, board readable, smoke command passes, NetBox and UniFi agree with reality.
- Evidence in the card: commands and output, not a claim.
