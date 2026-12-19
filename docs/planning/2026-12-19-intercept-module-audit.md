# INTERCEPT module audit (Ground Truth first-release decision)

Read-only audit of the retired INTERCEPT source archive, done for Ground Truth planning. No service was restored, installed, launched, or configured. No hardware, USB device, network, or RF path was touched.

- Archive: `/root/archive-retired/intercept/intercept-host-20261101T142054-0600.tar.gz` (84,469,760 bytes, per `ls -lh`).
- SHA-256 (verified): `79540accb83937b079820d6c3575a36baed9d41838b4447df9043e7a014324bd` (matches retirement record).
- Extraction (read-only, scratch only): `/root/.hermes/cache/scratch/intercept-audit/intercept/` (`tar -tzf` / `tar -xzf` into scratch; nothing written under `/root/ground-truth`).
- Project license declared by INTERCEPT: Apache-2.0 (`intercept/LICENSE`, `intercept/pyproject.toml` `license = {text = "Apache-2.0"}`; README badge). That covers INTERCEPT's own code, not third-party tools it invokes or bundles.

## 1. Component / license inventory (bundled or externally invoked)

INTERCEPT is a Python/Flask UI that shells out to native decoders and radio tools. The Docker build compiles several from source and also installs distro packages (`intercept/Dockerfile`, `intercept/setup.sh`, `intercept/utils/dependencies.py`).

| Component | How INTERCEPT uses it | Evidence (archive path) | Upstream license (per upstream; not vendored in archive) | Bundling risk |
|---|---|---|---|---|
| rtl-sdr / librtlsdr (`rtl_fm`, `rtl_test`, `rtl_tcp`) | Core SDR capture/demod for pager/ADS-B/sensors/satellite | `Dockerfile:229-230,480-492`; `setup.sh` tool key `rtl_sdr`; `utils/dependencies.py:141-167,476-492`; `requirements.txt`/`pyproject.toml` no Python binding | GPL-2.0+ (librtlsdr/tools) | Copyleft. Invoking as external process is weaker coupling than linking, but Docker image distributes the binary. |
| multimon-ng | Pager (POCSAG/FLEX) decoder, APRS fallback | `Dockerfile:234`; `setup.sh:770-787`; `utils/dependencies.py:150-158,339-347`; `docs/FEATURES.md:7` | GPL-2.0+ | Copyleft; source-built in setup/Docker context. |
| rtl_433 | 433 MHz ISM/sensor decode | `Dockerfile:231-232`; `setup.sh` profile/tool refs; `utils/dependencies.py:173-181,448-456,494-501`; `docs/FEATURES.md:8` | GPL-2.0 | Copyleft. |
| dump1090 (FlightAware fork) | ADS-B decoder | `Dockerfile:49-57` clones `flightaware/dump1090`; `setup.sh:802-818,1218-1243`; `utils/dependencies.py:278-287`; `routes/adsb.py` | GPL-2.0 (FlightAware dump1090) | Copyleft; source cloned/built at image/build time. |
| readsb (wiedehopf) | ADS-B decoder alternative (SoapySDR) | `Dockerfile:69-75` clones `wiedehopf/readsb`; `setup.sh:1244-1260`; `utils/dependencies.py:416-424`; `config.py`/routes use readsb path logic | GPL-3.0 | GPLv3 is stricter compatibility-wise than Apache-2.0 for combined distribution; keep isolated. |
| AIS-catcher | AIS vessel decode | `Dockerfile:59-67` clones `jvde-github/AIS-catcher`; `setup.sh:989-1006,1352-1368`; `utils/dependencies.py:316-324`; `docs/FEATURES.md:12` | GPL-3.0 | GPLv3 copyleft distribution concern. |
| acarsdec | ACARS decode | `Dockerfile:87-100` clones `TLeconte/acarsdec` (patches `-march=native`); `setup.sh:836-895,1279-1295`; `utils/dependencies.py:302-310`; `routes/acars.py:66-79,268-283` | GPL-2.0 | Copyleft. |
| dumpvdl2 + libacars | VDL2 decode | `Dockerfile:102-122` clones `szpajder/libacars` + `szpajder/dumpvdl2`; `setup.sh:920-968,1307-1340`; `utils/dependencies.py` (VDL2 tool refs); `docs/FEATURES.md:14` | GPL-2.0 (dumpvdl2), MIT (libacars) | dumpvdl2 is copyleft; libacars permissive. |
| SatDump | NOAA APT / Meteor LRPT weather satellite decode | `Dockerfile:133-177` clones `SatDump/SatDump` tag `1.2.2`; `setup.sh:1031-1154,1687-1712`; `docs/FEATURES.md:16` | GPL-3.0 | GPLv3 + large bundled binary/assets; source build pulls network at build. |
| radiosonde_auto_rx | Radiosonde tracking | `Dockerfile:193-202` clones `projecthorus/radiosonde_auto_rx`, `pip install -r requirements.txt semver`, runs `build.sh`; `setup.sh:1156-1210,1714-1725`; `utils/dependencies.py:459-471` | GPL-3.0 (project) | GPLv3; also executes upstream `build.sh` and installs its Python deps at build time. |
| rtlamr | Utility meter decode (Go) | `Dockerfile:204-211` downloads Go tarball and `go install github.com/bemasher/rtlamr@latest`; `setup.sh:736-754`; `utils/dependencies.py:245-?`; `docs/FEATURES.md:22` | AGPL-3.0 (upstream rtlamr) | **AGPL is the sharpest flag.** Network-service adjacency in INTERCEPT makes AGPL distribution/compliance review mandatory before bundling. |
| direwolf | APRS decode | `Dockerfile:259` apt `direwolf`; `setup.sh` tool registry `direwolf`; `utils/dependencies.py:330-338`; `docs/FEATURES.md:20` | GPL-2.0 | Copyleft. |
| multimon-ng (APRS fallback) | APRS AFSK1200 fallback | `utils/dependencies.py:339-347` | GPL-2.0+ | Copyleft. |
| aircrack-ng suite (`airmon-ng`, `airodump-ng`, `aireplay-ng`, `aircrack-ng`) | WiFi scan/capture/deauth/crack | `Dockerfile:248-249`; `routes/wifi.py:798-817,1094-1155`; `utils/dependencies.py:187-222`; `docs/FEATURES.md:23-26` | GPL-2.0+ (aircrack-ng) | Copyleft; also includes active attack/deauth capability (see section 3). |
| hcxdumptool / hcxtools | PMKID capture/convert | `Dockerfile:261-262`; `utils/dependencies.py:223-240` | MIT (hcxtools) / GPL (hcxdumptool, per upstream) | Mixed; hcxdumptool is copyleft. |
| BlueZ (`bluetoothctl`, `hcitool`, `hciconfig`) | Bluetooth scanning/control | `Dockerfile:253-254`; `utils/dependencies.py:246-273,512-520`; `routes/bluetooth.py` | GPL-2.0+ (tools) / LGPL (libs) | Copyleft tools; normal system-package boundary. |
| Ubertooth (`ubertooth-btle`) | BLE sniffing via Ubertooth hardware | `Dockerfile` no build but setup installs; `setup.sh:1379-1396` clones `greatscottgadgets/ubertooth`; `utils/bluetooth/ubertooth_scanner.py:1-90`; `utils/dependencies.py` refs | GPL-2.0 | Copyleft; requires special hardware. |
| HackRF tools (`hackrf_transfer`, `hackrf_sweep`, `hackrf_info`) | Sub-GHz capture/replay/sweep | `Dockerfile:179-191` clones `greatscottgadgets/hackrf` host tools; `utils/dependencies.py:397-447`; `utils/subghz.py:1-140`; `routes/subghz.py` | GPL-2.0 | Copyleft; **transmit-capable** (see section 3). |
| SoapySDR + modules (rtlsdr/hackrf/lms7/airspy) | SDR abstraction | `Dockerfile:263-270`; `setup.sh` tool registry; `utils/dependencies.py:364-415` | Boost-1.0 (SoapySDR core) / mixed per module | Mostly permissive core, but modules/drivers vary; confirm per module before redistribution. |
| gpsd / gpsd-clients | GPS | `Dockerfile:256-257`; `utils/dependencies.py` (gpsd refs); `README` hardware section | BSD-2-Clause | Permissive. |
| ffmpeg | Audio decode/encode | `Dockerfile:235-236`; `setup.sh` tool registry; `utils/dependencies.py` | LGPL-2.1+ / GPL-2+ depending build/options | Build-option sensitive; avoid GPL-enabled builds unless compliance is explicit. |
| slowrx | SSTV decoder (external binary path) | `Dockerfile:124-131` clones `windytan/slowrx` and pins commit `ca6d7012` | GPL (slowrx; verify upstream NOTICE) | Copyleft; pinned commit is good for reproducibility but still unvendored license text. |
| Python deps (Flask, requests, numpy, scipy, skyfield, bleak, etc.) | App/runtime | `requirements.txt`, `pyproject.toml` | Mixed permissive (BSD/MIT/Apache) with a few copyleft-adjacent exceptions to verify (`psycopg2-binary` LGPL w/ exception; `pyserial` BSD) | Lower risk than GPL decoders, but still needs a full SBOM pass before release. |
| Frontend/map assets / Leaflet / CDN tiles | UI map rendering | `docs/FEATURES.md` references Leaflet; routes/templates use tile URLs (`routes/offline.py:21-22` defaults to `esri_world` tile provider) | Leaflet BSD-2-Clause; tile data/services have their own terms | Tile/provider terms are a distribution/use constraint, not a code-license issue. |

Notable absence: no third-party license texts/NOTICE bundle for the cloned/built tools is present in the archive beyond INTERCEPT's own `LICENSE`. That means "Apache-2.0 repo" is not a distributable compliance package for a bundle that includes GPL/AGPL tools.

## 2. Build reproducibility risks

High-risk (network + floating ref at build time):

- Unpinned source clones (default branch / moving target): `git clone --depth 1 https://github.com/flightaware/dump1090.git` (`Dockerfile:51`), `AIS-catcher` (`Dockerfile:61`, no `--depth 1`), `readsb` (`Dockerfile:71`), `rx_tools` (`Dockerfile:79`, no depth pin), `acarsdec` (`Dockerfile:92`), `libacars` (`Dockerfile:104`), `dumpvdl2` (`Dockerfile:116`), `hackrf` (`Dockerfile:182`). Same pattern in `setup.sh` for dump1090/AIS-catcher/readsb/acarsdec/libacars/dumpvdl2/ubertooth/rtlsdrblog/radiosonde_auto_rx (e.g. `setup.sh:772,804,838,922,949,991,1033,1167,1220,1245,1281,1309,1326,1354,1381,1409`).
- `go install github.com/bemasher/rtlamr@latest` (`Dockerfile:209`, `setup.sh:738`) — floating "latest".
- Go toolchain fetched by URL at build time: `curl -fsSL https://go.dev/dl/go1.22.5.linux-...tar.gz` (`Dockerfile:206`) — version pinned, but artifact not checksum-verified.
- `pip install --no-cache-dir -r requirements.txt semver` during radiosonde build (`Dockerfile:197`) and `pip3 install ... -r requirements.txt semver` in setup (`setup.sh:1175-1182`) — unpinned transitive deps.
- `setup.sh` installs/executes remote installer: Homebrew via `curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh | /bin/bash` (`setup.sh:635`).
- macOS SatDump prebuilt DMG downloaded at install time without checksum/signature verification in-script (`setup.sh:1112-1123`).
- `apt-get update/install` in Docker runtime/builder (`Dockerfile:13-44,228-274`) — distro package versions float by mirror/time.

Lower-risk / mitigations already present:

- SatDump is pinned to tag `1.2.2` (`Dockerfile:136`, `setup.sh:1033,1112`).
- slowrx is pinned to commit `ca6d7012` (`Dockerfile:126-128`).
- `acarsdec` build patches out `-march=native` for portability (`Dockerfile:88-95`).

Build result is not hermetic: no lockfile for system packages, no SBOM, no source vendoring, no hash pinning for cloned repos/tarballs/DMG/go modules.

## 3. Hardware matrix (per feature) and receive-only vs transmitting

| Feature / mode | Hardware | Receive-only? | Evidence |
|---|---|---:|---|
| Pager (POCSAG/FLEX) | RTL-SDR | Yes (receive/decode) | `README.md` features; `utils/dependencies.py:138-169`; `docs/USAGE.md:5-20` |
| 433 MHz sensors | RTL-SDR | Yes | `docs/USAGE.md:21-29`; `utils/dependencies.py:170-183` |
| ADS-B aircraft | RTL-SDR (+ dump1090/readsb) | Yes | `routes/adsb.py`; `utils/dependencies.py:275-298`; `docs/USAGE.md` ADS-B section |
| AIS vessels / DSC | RTL-SDR + AIS-catcher | Yes | `utils/dependencies.py:313-326`; `docs/FEATURES.md:12` |
| ACARS | RTL-SDR + acarsdec | Yes | `routes/acars.py`, `utils/dependencies.py:299-312` |
| VDL2 | RTL-SDR + dumpvdl2 | Yes | `docs/USAGE.md:72-80`; `Dockerfile:114-122` |
| APRS | RTL-SDR or TNC + direwolf/multimon-ng | Yes (decode/listen) | `utils/dependencies.py:327-349`; `docs/FEATURES.md:20` |
| Weather satellites (NOAA/Meteor) | RTL-SDR + SatDump | Yes | `Dockerfile:133-177`; `docs/FEATURES.md:16` |
| Radiosonde | RTL-SDR + radiosonde_auto_rx | Yes | `utils/dependencies.py:459-471`; `setup.sh:1156-1188` |
| Utility meters (rtlamr) | RTL-SDR | Yes | `Dockerfile:204-211`; `docs/FEATURES.md:22` |
| Listening Post / audio monitor | RTL-SDR/HackRF (rx) | Yes | `docs/FEATURES.md:15` |
| TSCM baseline scan | RTL-SDR + WiFi/BT adapters (scan) | Mostly receive/scan; depends on enabled subtools | `utils/dependencies.py:473-520` |
| Satellite tracking (passes) | None required (TLE math) / SDR optional | Yes | `routes/satellite.py`; `docs/FEATURES.md:21` |
| Space weather | None (web data fetch) | N/A (no RF) | `routes/space_weather.py:53,288,338` |
| WebSDR / KiwiSDR | None local; remote receiver over internet | Remote listen (not local RF transmit) | `routes/websdr.py:75-78,92-140`; `utils/kiwisdr.py:1-110` |
| GPS | GPS receiver + gpsd | Yes | `Dockerfile:256-257`; `docs/FEATURES.md:27` |
| WiFi scanning | WiFi adapter (monitor mode) | Passive scan | `routes/wifi.py:84-120` |
| WiFi deauth | WiFi adapter + aireplay-ng | **Transmitting/active attack** | `routes/wifi.py:761-817` (`--deauth`, sends packets) |
| WiFi handshake capture/crack | WiFi adapter + aircrack-ng | Capture passive; crack is local compute; often paired with deauth | `routes/wifi.py:820+`, `1094-1155` |
| PMKID/hcxdumptool | WiFi adapter + hcxdumptool | Active capture behavior possible (tool-dependent) | `Dockerfile:261-262`; `utils/dependencies.py:223-231` |
| Bluetooth scan | Bluetooth adapter / BlueZ | Scan (active/inquiry possible by stack) | `utils/dependencies.py:243-273` |
| BT Locate (SAR) | Bluetooth + GPS | Active scanning/locate workflow | `routes/bt_locate.py:1-80`; `docs/FEATURES.md:25` |
| Ubertooth BLE sniff | Ubertooth One | Passive sniff (receive) | `utils/bluetooth/ubertooth_scanner.py:2-6,63-90` |
| Sub-GHz RX/capture/decode | HackRF (+ rtl_433 for decode) | RX path is receive-only | `utils/subghz.py:3-6,117-140,330-360`; `routes/subghz.py:15-38` |
| Sub-GHz transmit/replay | HackRF | **Transmitting** | `utils/subghz.py` TX process/validation (`SUBGHZ_TX_*` constants, `_tx_process`); `routes/subghz.py` exposes send/transmit controls |
| HackRF spectrum sweep | HackRF | Receive sweep | `utils/subghz.py` sweep process; `utils/dependencies.py:439-447` |

Ground Truth implication: any mode with deauth/injection/transmit capability must be excluded from a safe first release unless there is an explicit licensed/operator-controlled RF path and legal review. Passive receive modes still carry RF/legal/operational constraints but are a different class than transmit.

## 4. Internet-dependent features (cannot work offline as-is)

| Feature | Internet dependency | Evidence | First-release handling |
|---|---|---|---|
| WebSDR / KiwiSDR directory + audio | Fetches public KiwiSDR receiver lists from `rx.skywavelinux.com` / `rx.linkfanel.net`; connects to remote KiwiSDR hosts over WebSocket | `routes/websdr.py:75-125,239-365`; `utils/kiwisdr.py:77-110` | Mark unavailable offline; hide/disable in Ground Truth offline mode. |
| Satellite TLE refresh | Pulls CelesTrak TLE groups over HTTPS | `routes/satellite.py:977-1088` (`https://celestrak.org/NORAD/elements/gp.php...`) | Bundle/cached TLE snapshot only; no live refresh in offline first release. |
| SatNOGS transmitter DB | Fetches `https://db.satnogs.org/api/transmitters/?format=json` (24h cache) | `utils/satnogs.py:28,130-160` | Use only built-in/cached transmitter table offline; mark live SatNOGS refresh unavailable. |
| Space weather | Pulls NOAA SWPC/NASA SDO/HamQSL endpoints | `routes/space_weather.py:53,221-340` (`services.swpc.noaa.gov`, `hamqsl.com`, `sdo.gsfc.nasa.gov`) | Mark unavailable offline. |
| Map tiles / online basemaps | Default tile provider `esri_world` / tile server URL config; Leaflet assets may be local but tile imagery is online | `routes/offline.py:21-22`; README/FEATURES mention maps | Ship local/offline basemap bundle or disable map tiles with explicit "offline/no tiles" state. |
| Update checks / release metadata | GitHub API calls for releases/commits | `utils/updater.py:101` (`api.github.com/repos/.../releases/latest`); `utils/aircraft_db.py:27`; `utils/meshtastic.py:1371` | Disable auto-update/release checks in offline build. |
| ADS-B history dashboard (Postgres path) | Not internet, but requires external DB service/profile | `docker-compose.yml:70-145` (`adsb_db` profile), `routes/adsb.py` psycopg2 | Not offline-blocked, but out of scope for first-release "reference/cached data only" unless local DB is bundled and justified. |
| Build/install flows | Clone/fetch from GitHub, go.dev, Homebrew, PyPI during build/setup | `Dockerfile`/`setup.sh` evidence in section 2 | Not a runtime feature; blocks reproducible offline packaging. |

Also note: `INTERCEPT offline mode` exists as a concept (`docs/FEATURES.md:34`, `routes/offline.py`), but the code still contains live external endpoints above; "offline mode" must be verified by denying egress, not by label.

## 5. Recommended first-release mode set (Ground Truth)

Recommendation: ship **reference/cached data only** for the INTERCEPT-derived module in Ground Truth v1. No live RF, no SDR process control, no WiFi/BT active tooling, no WebSDR proxying.

Recommended v1 (safe, offline, no hardware):

- Bundled reference docs/UI only: mode descriptions, frequency/reference tables, protocol glossaries, and operator checklists derived from INTERCEPT's static content where licensing allows.
- Cached/static datasets already present or explicitly imported as data (not live-fetched): satellite pass math over a bundled TLE snapshot; local equipment/protocol reference pages.
- No process spawning, no device enumeration, no `rtl_*`/`dump1090`/`aircrack`/`hackrf`/`bluez` execution paths.
- No network listeners beyond Ground Truth's own local app surface; no outbound fetches.

Explicitly defer (not first release):

- All SDR-backed receive modes (pager, ADS-B, AIS, ACARS, VDL2, APRS, 433 MHz, radiosonde, weather satellite, meters, listening post) until hardware matrix, legal/operator posture, and per-tool license compliance are settled.
- All transmit/active modes: WiFi deauth/capture-attack flows, Sub-GHz transmit/replay, any HackRF TX path.
- BT/WiFi locate/surveillance workflows (BT locate, WiFi locate, TSCM) — privacy/legal review and hardware policy needed.
- WebSDR/KiwiSDR, live TLE/SatNOGS/space-weather/update checks — internet dependent.
- ADS-B history/Postgres stack — service complexity and not needed for reference-first release.

Rationale (plain): INTERCEPT's value is broad, but its implementation is a shell-out wrapper around many copyleft RF tools plus a few active RF capabilities. Ground Truth's first release needs a clean, offline, auditable surface. The smallest defensible slice is reference data with no radio execution and no external calls.

## Open risks / gates before any broader release

1. **License compliance (blocking):** build a real SBOM and include upstream license texts/NOTICEs for every distributed binary. Give special review to AGPL (`rtlamr`) and GPLv3 (`readsb`, `AIS-catcher`, `SatDump`, `radiosonde_auto_rx`). Apache-2.0 for INTERCEPT does not clear these.
2. **Reproducibility (blocking for packaged build):** pin every git clone to commit/tag, pin Go modules (`go install ...@version`), checksum the Go tarball/DMG, vendor or lock Python deps, and remove network-at-build steps from the release path.
3. **Transmit/active capability gating (blocking):** keep deauth (`routes/wifi.py:761-817`), handshake cracking workflow (`routes/wifi.py:1094-1155`), and HackRF TX/replay (`utils/subghz.py` TX path) out of the product unless a separate authorized mode is designed.
4. **Offline claim integrity:** verify with egress denied; current code contains direct fetches to CelesTrak, SatNOGS, NOAA SWPC, HamQSL, NASA SDO, KiwiSDR directories, GitHub API.
5. **Privileged/runtime risk:** Docker compose runs privileged with USB passthrough (`docker-compose.yml:23-27`); setup uses sudo and remote installers (`setup.sh`). Not acceptable for a hardened Ground Truth first release.
6. **Data/terms risk:** map tiles and third-party web feeds have usage terms; cached reference copies need provenance and refresh policy.

## Audit limits

- This was a static source audit of the archive contents only. No binaries were executed, no containers built, no devices probed, no endpoints contacted.
- License identification for third-party tools is based on upstream project identity as referenced by the archive; upstream license files were not vendored in the archive and must be confirmed during SBOM/compliance work.
- The archive also contains unrelated working artifacts (`intercept/data/drone_incidents.json`, `data/oui_cache.json`, etc.); they were not used as evidence for feature licensing and should not be imported into Ground Truth without review.
