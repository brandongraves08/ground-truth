# Ground Truth — Mobile Implementation Brief (Swift/Kotlin)

**Date:** 2026-12-19  
**Status:** Planning recommendation (no implementation authorized).  
**Scope:** Standalone on-device iPhone + Android apps (Swift + Kotlin, approved) with optional home-LAN server connection and local peer-to-peer sync. No cloud relay/telemetry/store listing.  
**Inputs read:** `docs/design/ground-truth-design.md`, `docs/plans/ground-truth-implementation-plan.md` (esp. Task 8, constraints 36-45/56-60).

## Decision summary (recommendations)

| Area | Recommendation | Why | Key risk / gate |
|---|---|---|---|
| On-device LLM runtime | **Primary (both): `llama.cpp` (GGUF) via native bindings** — Swift/ObjC++ XCFramework/SPM on iOS; NDK/JNI on Android. **Secondary:** MLX Swift (iOS, Apple-Silicon-only experiments) and LiteRT-LM/MediaPipe-genai (Android, only for Google-packaged `.litertlm/.task` models). | One GGUF model artifact/quantization story, broad model zoo, C/C++ portability, proven mobile embeds. Alternatives are narrower or less mature for cross-platform parity. | Must benchmark on real target devices (RAM, thermals, tok/s, battery). |
| Model format / quant / size | **GGUF + Q4_K_M default** (Q3_K_M for tight devices; Q5/Q6 flagship-only). **Default chat model tiers:** 1B Q4 (~0.7-1.0 GB) mid-range baseline; 3B Q4 (~1.8-2.2 GB) flagship; 7-8B Q4 (~4-5 GB) only high-end/explicit opt-in. Context 2k-4k on phone. | Fits mobile RAM budgets while keeping one format. Larger models become memory/thermal/battery problems, not just storage. | Measure quality on Ground Truth RAG/citation eval before selecting final model. |
| Embedding + search | **SQLite as the local store for all three:** FTS5 for keyword, **`sqlite-vec`** vector index (bundled extension), and relational tables for KG/provenance. Embeddings from a small on-device embedding model (GGUF via llama.cpp) or platform embedding API only if offline and deterministic. | One file/transaction model, offline, portable, aligns with plan's SQLite FTS5 direction; hybrid search is a known SQLite pattern. | Verify FTS5 on target Android SQLite builds; bundle SQLite if missing. Vector index build must be incremental/atomic. |
| KG storage | **SQLite property graph (nodes/edges/evidence) in same DB**, every fact carrying `doc_id`, `page/section`, `span`, `extractor_version`. | Provenance/citation requirement (design 43/73) is natural in SQL; no separate graph service. | Keep schema small; rebuild reproducibly from source+manifest. |
| P2P transport | **Cross-platform v1: app-level sync over local IP network** (one device hosts hotspot or both on same LAN) with mDNS/Bonjour discovery + TCP/TLS. **Same-platform accelerators (v2):** MultipeerConnectivity (iOS) and Wi-Fi Aware/Nearby Connections/Wi-Fi Direct (Android, capability-gated). **BLE only for discovery/bootstrap**, not bulk transfer. | No single native Apple/Android offline transport is fully cross-platform and high-bandwidth. Local-IP protocol is implementable in Swift+Kotlin and testable. | Requires explicit user action to join same hotspot/LAN for cross-platform; document UX. |
| Pairing / auth | **QR-code bootstrap (device ID + Ed25519 identity pubkey + endpoint + one-time code) + user fingerprint confirmation; session encrypted with TLS 1.3 using PAKE/PSK-derived secret or mTLS pinned to paired identity (Noise IK/XX as implementation option).** | Explicit pairing, no cloud, MITM-resistant with QR+fingerprint. | Key rotation/revocation and lost-device handling must be defined. |
| Sync data / atomicity | **Content-addressed chunks + signed manifest**. Exchange: manifest, library file chunks, FTS/vector/KG delta segments (or rebuilt index artifacts), model metadata, sync cursor/watermark. Apply to temp store, verify hashes/counts, then atomic swap; keep last-good snapshot. | Meets "interrupted sync leaves last complete cache usable" (design 44/74, plan 55/59/128). | Manifest versioning and schema migrations need forward-compat rules. |
| Cache / at-rest encryption | **Budget formula:** `library_bytes + fts_index(~20-40% text) + vector_index(vectors*dim*4 + overhead) + kg_db + model_artifact + 20% working headroom`. Small starter example below. **Encryption:** iOS Data Protection (files/DB) + Keychain keys; Android Keystore-backed AES-GCM for DB/files (SQLCipher/EncryptedFile/Jetpack Security as chosen impl), keys non-exportable. | Uses platform keystore/hardware-backed protection where available. | Encryption must cover temp/swap files; benchmark SQLCipher overhead on mid-range Android. |
| Build/signing (private) | **iOS:** macOS + Xcode + Apple Developer Program ($99/yr) for Ad Hoc distribution (UDID-registered devices, profile ~1 yr) or direct Xcode install; AltStore/Sideloadly only for dev/free-account 7-day refresh. **Android:** Android Studio/SDK/Gradle + release keystore (Play App Signing not used); distribute signed APK via direct install/adb/file share; keep keystore backed up. | Private household, no store listing; Ad Hoc is the least-friction honest private iOS path. | Apple requires Mac/Xcode and device UDID collection; free provisioning expires every 7 days. |

## 1) On-device LLM runtime (per platform)

### Options compared

| Option | Platform | Model format | Pros | Cons | Fit |
|---|---|---|---|---|---|
| **llama.cpp (recommended)** | iOS + Android | **GGUF** (quantized) | Portable C/C++; GGUF ecosystem; supports CPU + Apple Metal / Android CPU (and Vulkan/OpenCL builds depending config); mature quantization/tooling; same model file across platforms. | JNI/Swift bridging work; you own memory/perf tuning; binary size/native build complexity. | Best default for private cross-platform parity. |
| MLX Swift / `mlx-swift-lm` | iOS (Apple Silicon) | MLX-converted weights (often from HF/quantized MLX formats) | Apple-Silicon-optimized; Swift-native API. | iOS memory budget tight (3B 4-bit ~2-4 GB working set; 7B impractical on phones); Mac-first maturity; not Android; Simulator not representative. | Secondary iOS experiment only after llama.cpp baseline. |
| Core ML / Swift Transformers | iOS | Core ML / mlpackage / converted weights | OS-integrated deployment path; good for small models. | Conversion friction per model; less convenient for GGUF/chat-model churn; format split from Android. | Only for narrow, preconverted models. |
| MediaPipe LLM Inference / LiteRT-LM | Android (primarily) | `.task` / `.litertlm` (LiteRT) | Simple Android API; Google-optimized path for Gemma-family small models. | Model zoo narrower; MediaPipe LLM Inference mobile marked deprecated/migration path to LiteRT-LM; not a GGUF path; iOS story limited. | Optional Android-only accelerator, not primary. |
| ONNX Runtime Mobile / GenAI | Android/iOS possible | ONNX | Cross-platform runtime family. | LLM packaging/quantization/tooling less straightforward than GGUF llama.cpp for this use case; model conversion burden. | Fallback if a selected model ships only as ONNX. |

### Runtime recommendation
- **Use llama.cpp as the common inference engine.** iOS: integrate prebuilt XCFramework or Swift package wrapping llama.cpp C API; run inference off-main thread, stream tokens, unload on background/memory pressure. Android: compile via NDK/CMake, expose JNI bridge, run in foreground-service/bound worker as appropriate for long generation.
- **Standardize on GGUF** so the same quantized artifact can be validated once and reused (subject to per-device perf).
- **Defer MLX/LiteRT unless benchmarks show a clear win** for the selected model/device.

### Quantization, RAM/thermal/battery constraints (rule-of-thumb)

| Tier | Example device class | Practical chat model (GGUF) | Approx artifact size | Runtime RAM reality | Notes |
|---|---|---:|---:|---:|---|
| Mid-range phone | 4-6 GB RAM (older iPhone / mid Android) | **0.5B-1B, Q4_K_M** (or smaller) | ~0.3-1.0 GB | Keep total model+KV+runtime well under ~60% available RAM; expect tight context. | Usable for constrained RAG answers; quality/citation reliability must be tested. |
| Modern mainstream | 6-8 GB RAM (recent iPhone/Pixel-class) | **1B-2B, Q4_K_M** | ~0.7-1.8 GB | 1B comfortable; 2B possible with small context and careful memory mgmt. | Good default target for "works on supported phones". |
| Flagship | 8-12+ GB RAM (Pro/flagship Android) | **3B Q4_K_M** (default max) | ~1.8-2.2 GB | Feasible; 4k context and KV cache raise peak memory. | Best quality/size tradeoff if thermals allow. |
| High-end / tablet only | 12-16+ GB RAM | **7-8B Q4_K_M** (opt-in) | ~4-5 GB | Technically possible on some devices, but thermal throttling/battery drain likely. | Do not promise for phones; make downloadable/optional. |

**Constraints to enforce in code/planning:**
- Quantization: prefer Q4_K_M; Q3_K_M only after quality check; avoid FP16 on phones. (4-bit roughly halves bytes/param vs 8-bit and quarters vs FP16; actual runtime > file size due to KV cache, buffers, OS.)
- Context/window: cap default context (e.g., 2048-4096) on mobile; smaller context = lower KV-cache RAM.
- Thermal/battery: limit concurrent background inference, lower max tokens, throttle generation on thermal state / low power mode, unload model on background/memory warning.
- Storage: model artifact is large and must be part of atomic cache manifest (download/resume/verify hash).

## 2) On-device embedding + vector/keyword search + KG storage

### Recommendation

| Component | Recommendation | Notes |
|---|---|---|
| Keyword search | **SQLite FTS5** | Built into Apple platform SQLite; commonly available on modern Android system SQLite. For Android, detect FTS5 at runtime; if absent on a target build, ship/bundle a SQLite build with FTS5 (or use a vetted SQLite AAR). |
| Vector search | **`sqlite-vec` extension** loaded into the app's SQLite | Portable C extension; supports vec0 virtual table + KNN; can be bundled in Swift package / NDK build. Keep vectors in same DB as metadata. NEON-friendly on ARM64. |
| Hybrid retrieval | **FTS5 BM25 + sqlite-vec KNN, fused (RRF)** in app code | Standard local-first pattern; no external service. |
| Embedding model | **Small local embedding model (GGUF) run via llama.cpp** (separate from chat model) | Keeps offline/deterministic; size target 100-500 MB depending model. Alternative: platform embedding only if it is offline and stable across OS versions (verify). |
| KG store | **SQLite relational/property schema** (`entities`, `edges`, `mentions/evidence`, `doc_chunks` links) | Meets provenance requirement; easy delta sync and backup. Avoid separate graph engine initially. |
| DB layout | **One SQLite DB per cache version/snapshot + WAL mode** | Enables atomic swap and integrity checks. |

### Why not alternatives
- **Pure in-memory vector arrays:** simple but poor persistence/atomic update and scales badly for "full library".
- **Platform-only vector stores:** no cross-platform equivalent with same semantics; Android/iOS APIs diverge.
- **External vector DB / graph service:** forbidden by constraints.

## 3) Peer-to-peer sync transports and pairing/auth

### Transport comparison (decision-oriented)

| Transport | iOS | Android | Cross-platform offline? | Bandwidth / use | Recommendation |
|---|---|---|---|---|---|
| MultipeerConnectivity | Yes (framework present; Apple docs mark deprecated, suggest Network framework migration) | No | No | Good for nearby Apple devices (Wi-Fi infra/peer Wi-Fi/Bluetooth) | Same-platform Apple accelerator, v2. |
| Wi-Fi Direct | No public API | Yes | No | High (good for bulk) | Android same-platform accelerator, v2. |
| Nearby Connections | Limited (Google iOS lib: Wi-Fi LAN only per third-party/Google notes) | Yes (BLE/Wi-Fi/BT abstractions) | Partial/awkward, not reliable fully-offline arbitrary peers | Medium-high | Not primary for cross-platform; consider only if validated on real device matrix. |
| Wi-Fi Aware (NAN) | iOS 26+ (limited/availability to confirm) | Android 8+ | Theoretically possible, practically version/entitlement constrained | Medium | Future option; not v1 baseline. |
| BLE | Yes (CoreBluetooth) | Yes | Yes, but low throughput | Discovery/bootstrap/small control messages only | Use for pairing discovery/token exchange, not library transfer. |
| **Local IP over hotspot/LAN (Bonjour/mDNS + TCP)** | Yes | Yes (NSD/mDNS) | **Yes (with user joining same network/hotspot)** | High (Wi-Fi) | **Recommended v1 cross-platform data plane.** |

### Recommended v1 design
1. **Discovery/bootstrap:** QR code shown by sender/receiver contains: protocol version, device display name, device Ed25519 identity pubkey fingerprint, connection mode (LAN IP/port or hotspot SSID hint), one-time pairing code, expiry. Optional BLE advertisement carries only a short rendezvous token.
2. **Connection:** user puts both devices on same local network (existing LAN) or joins host-created hotspot. Resolve endpoint via mDNS/Bonjour (`_groundtruth._tcp`) or QR-provided IP:port.
3. **Authentication/encryption:** 
   - QR + one-time code establishes trust (SAS/fingerprint confirmation shown on both screens).
   - Derive session keys via **Noise** (e.g., IK/XX with pinned identity) or TLS 1.3 with PSK/mTLS pinned to QR-exchanged identity. 
   - Require explicit "Pair/Accept" UI; store trusted peer identity locally; reject unknown peers.
4. **Data exchange (approved content only):**
   - `manifest.json` (signed): schema version, snapshot id, created_at, device id, content hashes, chunk list, index/KG/model versions, total bytes, counts.
   - `library/` content-addressed chunks/files (PDF/EPUB/HTML/TXT + metadata).
   - `rag/` delta: chunk table rows, embedding vectors, FTS rowids/map (or versioned index segments).
   - `kg/` delta: nodes/edges/evidence rows with provenance and extractor version.
   - `model/` metadata + optional model artifact chunks (large; user-confirmed).
5. **Atomicity/completeness:**
   - Receiver writes to `cache/incoming/<snapshot>/...` and verifies SHA-256 per chunk + manifest signature/hash.
   - Build/apply DB changes in transaction/temp DB; fsync.
   - Only after full verification, atomically swap "current" pointer/symlink/DB alias.
   - Persist `last_complete_snapshot`, `last_sync_at`, source peer, and partial status; UI shows "complete as of <date>" or "incomplete - last good kept".
   - Never delete last-good cache until new cache is fully verified.

### Security properties (minimum)
- Local-only, no relay/internet account.
- Explicit user pairing + fingerprint confirmation.
- Encrypted transport + authenticated peer identity.
- Per-snapshot manifest signature/hash; per-chunk hash.
- Rate-limit/timeout failed pairing attempts; allow "forget peer".

## 4) Rough full-cache size math (starter library)

**Assumptions (starter, text-extractable):** 20 books/docs, avg 3 MB each (mostly PDF/EPUB/text) = 60 MB raw; extracted text ~20 MB. Embedding dim 384 float32 (4 bytes), chunk 500-800 tokens (~1500 chars), ~13k chunks. On-device chat model 1B-3B Q4.

| Component | Estimate (starter) | Formula / note |
|---|---:|---|
| Library source files | 60 MB | `docs * avg_size` |
| Extracted text/chunk table | 20-40 MB | text + metadata/offsets |
| FTS5 index | 8-20 MB | ~20-40% of extracted text (varies) |
| Vector index (384d, 13k chunks) | 20-35 MB | raw vectors 13,000*384*4 = ~19 MB + sqlite-vec overhead |
| KG (small starter graph) | 5-20 MB | nodes/edges/evidence/provenance rows |
| Chat model (GGUF Q4) | 700 MB (1B) to 2.2 GB (3B) | dominant term |
| Embedding model (optional local) | 100-500 MB | can be shared/runtime-loaded |
| Working headroom / temp swap | 20% of above | needed for atomic update/download |
| **Total (1B chat model, no separate embed model)** | **~1.0-1.2 GB** | starter, before growth |
| **Total (3B chat model + embed model)** | **~3.0-3.5 GB** | realistic flagship starter |

**Implication:** model artifact dominates. Full-cache "complete" status must count library+indexes+KG+model manifest; partial model download is not complete.

### At-rest encryption options

| Platform | Recommended | Details |
|---|---|---|
| iOS | **iOS Data Protection** (`NSFileProtectionComplete` / `CompleteUnlessOpen` as UX allows) for cache files; **Keychain** for DB/key material/peer identities; optional SQLCipher for DB-layer encryption. | Hardware-backed keys on modern devices; protect temp/incoming files too. |
| Android | **Android Keystore** (hardware-backed when available, StrongBox when supported) to wrap AES-GCM keys; encrypt DB/files via **SQLCipher** or Jetpack Security/EncryptedFile (per file type). | Use `setUserAuthenticationParameters` only if UX requires; avoid making offline startup depend on biometric for every launch unless approved. |
| Both | Encrypt peer trust store, sync tokens, manifests' sensitive metadata; store keys non-exportable. | Also exclude cache from backups/cloud backup where possible. |

## 5) Build/signing prerequisites and private-install workflow

### Prerequisites

| Platform | Required | Notes |
|---|---|---|
| iOS | macOS build host, Xcode (matching iOS SDK), Apple Developer Program membership for household distribution, Apple ID/team, device UDIDs for Ad Hoc. | iPhone app cannot be signed for broad private install without Apple tooling/identity. CI can build but signing/assets still need Apple credentials/profiles. |
| Android | Android Studio or Android SDK + JDK + Gradle, Android device with USB debugging / "install unknown apps" for sideload. | No paid account required for private sideload. |
| Both | Real-device test matrix, USB cables, local-network test environment. | Emulators are insufficient for P2P, thermals, memory pressure, radios. |

### Private iOS install workflow (no public App Store)

| Method | When to use | Limits |
|---|---|---|
| **Xcode direct install (dev)** | Developer/owner device during build | Free Apple ID provisioning expires ~7 days; paid team still easiest for dev. Needs Mac+Xcode+cable/trusted device. |
| **Ad Hoc distribution (recommended private household)** | Up to 100 registered devices per device family/year | Requires paid Apple Developer Program, device UDIDs, ad hoc provisioning profile, signed `.ipa`; install via Apple Configurator/Finder/Xcode/MDM-like ad hoc link. Profile/build valid until profile/cert expiry (typically ~1 year). |
| **TestFlight** | Not recommended here (Apple-hosted) | Conflicts with "no store listing/public distribution" spirit and adds Apple service dependency; avoid unless Brandon explicitly accepts. |
| **AltStore/Sideloadly (owner-only fallback)** | Personal dev/testing only | Uses personal Apple ID signing; 7-day refresh with free account; not a household deployment workflow. |

**Recommended:** Apple Developer Program + Ad Hoc signed IPA for household devices; keep Xcode direct install for development.

### Private Android install workflow

| Method | When to use | Limits |
|---|---|---|
| **`adb install` / Gradle installDebug** | Development | Needs USB debugging enabled. |
| **Signed release APK sideload (recommended)** | Household/private install | Generate upload/release keystore, build signed APK/AAB-to-APK, transfer file, enable install from trusted source. No Play Store required. |
| **Internal file share / MDM** | Small household fleet | Still private; manage versioning manually. |

**Android signing notes:** create a release keystore (`keytool`/Android Studio), store it offline with backup; use Gradle signing config from non-committed secrets; versionCode/versionName bump per release; verify APK signature (`apksigner verify`).

## Hard constraints / risks to carry into Task 0/8

- **No cloud fallback:** model download/sync is only for setup or explicit local update; runtime inference/search/KG must work offline.
- **Model memory is the real limit:** file size underestimates RAM (KV cache + runtime). Gate model selection on real-device tests.
- **Cross-platform P2P is the hardest networking item:** do not promise AirDrop/Nearby-style zero-config across iOS+Android without a shared LAN/hotspot step.
- **Atomicity is mandatory:** manifest+hash verify+temp swap+last-good retained.
- **Privacy/private distribution:** no telemetry, no public store listing, no cloud relay; keep signing keys and device identifiers private.
- **Legal/rights:** only rights-cleared library content; model/license terms for chosen GGUF models must be recorded.

## Sources (platform/capability references)

- Apple MultipeerConnectivity (deprecated; local-network/Bonjour entitlements noted): https://developer.apple.com/documentation/multipeerconnectivity
- Apple ad hoc provisioning profile (UDID-registered devices, Xcode-managed option): https://developer.apple.com/help/account/provisioning-profiles/create-an-ad-hoc-provisioning-profile/
- Android Keystore system (hardware-backed/StrongBox, key use controls): https://developer.android.com/privacy-and-security/keystore
- Android Nearby Connections overview (capability reference; page path used): https://developer.android.com/develop/connectivity/nearby/connections/overview
- llama.cpp (GGUF local inference engine, cross-platform): https://github.com/ggml-org/llama.cpp
- llama.cpp iOS/Swift demo (XCFramework/SPM integration pattern): https://github.com/ggml-org/llama.cpp (Swift package/docs) and https://github.com/elizabetemunzlinger/cvpr-iphone-llamacpp-demo
- Practical mobile GGUF deployment notes (llama.cpp, Q4/Q8, RAM): https://www.ertas.ai/blog/gguf-llama-cpp-mobile-app-guide
- MLX Swift on-device constraints (memory/quantization guidance): https://www.typingmind.com/fr/skills/dpearson2699-apple-on-device-ai and https://mvpfactory.io/blog/wiring-mlx-to-swift-running-fine-tuned-models-on-apple-silicon-with-zero-coreml
- MediaPipe LLM Inference / LiteRT-LM model-format and migration note (`.task`/`.litertlm`, Gemma family): https://github.com/brentmercado/android-on-device-ai/blob/main/wiki/sources/2026-03-31-mediapipe-llm-inference.md and https://mljourney.com/mediapipe-llm-inference-api-on-device-llms-on-android-and-ios
- Android on-device GGUF/MediaPipe examples: https://ghostinthedroid.com/features/on-device-llm
- sqlite-vec (SQLite vector search extension, embeddable): https://github.com/asg017/sqlite-vec and https://alexgarcia.xyz/blog/2024/sqlite-vec-hybrid-search/index.html
- sqlite-vec mobile integration notes: https://aiot.csdn.net/69df61850a2f6a37c5a01fd3.html
- FTS5 availability caveat on Android/Termux builds (must verify/bundle): https://github.com/AidanPark/openclaw-android/issues/18
- Hybrid FTS5+vector RAG pattern: https://joinloop.co.in/blog/local-first-rag-sqlite-vec-fts5-hybrid-search
- Cross-platform Nearby/Multipeer limitations (Nearby iOS Wi-Fi LAN only; cross-platform caveats): https://www.offlineprotocol.com/compare/nearby-connections and https://www.offlineprotocol.com/learning/resilience/multipeer-connectivity-alternatives-for-android
- Private iOS sideload/Ad Hoc tradeoffs (AltStore/Sideloadly 7-day vs Ad Hoc ~1 year): https://appforshare.io/blog/sideloadly-vs-install-link
- Android packaging note (GGUF large-model handling pattern): https://ghostinthedroid.com/features/on-device-llm

*Research-only brief. No app code, no installs, no model downloads, no device changes performed.*