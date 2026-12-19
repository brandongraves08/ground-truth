# Ground Truth — RAG/KG Spike Design (Design Only)

**Date:** 2026-12-19  
**Status:** Design proposal for the Task 2 spike (no implementation, no model pulls, no installs, no service changes).  
**Scope:** Defines the evaluation and spike protocol for the approved starting stack: **MiniLM-class embedding model + `sqlite-vec` vector index + SQLite-backed property graph KG**, all local/offline.  
**Inputs:** `docs/design/ground-truth-design.md` (esp. AC 18-20, 23; constraints 39-43, 73-74), `docs/plans/ground-truth-implementation-plan.md` (Task 2, AC 23), Task 0 decision record (host/model undecided; 8c/16G LXC budget is the planning envelope to verify, not an approval).

## 1. Purpose and hard boundaries

- **Purpose:** Prove (or falsify) that the approved starting stack can deliver cited, offline RAG answers and a provenance-linked KG over a small rights-cleared text corpus before any product integration.
- **Hard rules:** no cloud inference/embeddings/vector/graph/rerankers; no runtime WAN dependency; no copyrighted acquisition. Every answer/citation/KG fact must trace to a local source document and page/section. KG is derived, never an unattributed authoritative quote.
- **Spike artifact boundary:** design + later reproducible local scripts/data manifests only (when authorized). No app/UI work, no deployment, no radio/Pantry/INTERCEPT work.

## 2. Chunking strategy (text-extractable PDF/EPUB/HTML/TXT only)

| Aspect | Decision |
|---|---|
| Input scope | Text-extractable PDF, EPUB, HTML, TXT only. Scanned PDFs/OCR out of scope (defer until separately approved and citation fidelity tested). |
| Extraction unit | Preserve document structure: `doc -> section/heading path -> page/leaf -> block`. PDF keeps page numbers; EPUB keeps spine item + section heading + EPUB page/anchor (or synthetic page index if absent, labeled `anchor` not `page`); HTML keeps heading path + fragment anchor; TXT keeps line-range "page" windows (fixed lines per page, recorded). |
| Chunk target | **512 tokens** (target), **min 128 / max 768** tokens. Token count measured by the selected embedding-model tokenizer (recorded in manifest). |
| Overlap | **64 tokens** (~12%) sliding overlap between adjacent chunks within the same section/page stream; never overlap across document boundaries. |
| Boundary rules | Prefer split on paragraph/heading boundaries; never split inside a table row or list item if it fits within max; keep heading path attached to each chunk. If a single block exceeds max, hard-split with overlap and mark `split=hard`. |
| Citation offsets (required per chunk) | `doc_id`, `source_path`, `source_sha256`, `format`, `title`, `edition_date` (nullable), `license_source`, `page_start`, `page_end` (or `anchor_start/end`), `section_path`, `char_start`, `char_end` (UTF-8 offsets in extracted text), `token_start`, `token_end`, `chunk_index`, `chunk_id` (stable hash of doc_id+offsets+text hash), `extractor`, `extractor_version`. |
| Normalization | Unicode NFC, de-hyphenate PDF line wraps, collapse repeated whitespace, preserve lists/tables as text; store raw extracted text and normalized chunk text; keep offsets against normalized text and record normalization version. |
| Dedup | Drop exact-duplicate chunks by `(doc_id, normalized_text_sha256)`; keep first occurrence. Record near-dup rate (simhash/Hamming) for report, but do not drop near-dups by default. |

## 3. Hybrid retrieval design

**Stores (SQLite, local files):**
- `chunks` table (content + citation/provenance columns + embedding model/version).
- FTS5 virtual table over `chunks(normalized_text, section_path, title)` for keyword/BM25.
- `sqlite-vec` vector table keyed by `chunk_id` holding the embedding (float32 or int8-quantized; decision recorded per run).
- KG tables (Section 5) in the same SQLite DB (separate tables) so a single backup/restore unit exists.

**Query flow (offline):**
1. Normalize query; embed with the same MiniLM-class model/version used for indexing.
2. **Keyword leg:** FTS5 BM25 top `N=50` (configurable) with query tokens/phrase.
3. **Vector leg:** sqlite-vec KNN top `N=50` (cosine/L2 as supported; record metric).
4. **Fusion:** Reciprocal Rank Fusion (RRF), `score = Σ 1/(k + rank_i)`, default `k=60`; union by `chunk_id`; keep per-leg ranks for explainability.
5. **Context pack:** top `K=8` chunks (budget-capped to ~2,000-3,000 tokens of context) with full citation metadata; adjacent chunks from same doc/section may be merged for readability but original chunk ids/offsets retained.
6. **Optional reranker:** OFF by default. A local cross-encoder reranker is allowed only if it (a) runs locally on the 8c/16G envelope, (b) improves nDCG@10 / Recall@5 on the evaluation set by >= 5 percentage points absolute with no refusal-regression, and (c) adds <= 1.5s p95 per query on the measured host. Otherwise do not ship it.
7. **Answering rule:** generator receives only retrieved chunks + question; must cite `doc title + page/section + chunk_id`. If top fused score is below a calibrated minimum OR no chunk passes a relevance gate, return explicit "not covered by the local library" (no unsourced fill).

## 4. Evaluation set format

Store as `eval/rag_eval.yaml` (or JSON) versioned with the corpus manifest hash. Each item:

```yaml
- id: Q-001
  question: "..."
  type: answerable | not_covered | borderline
  expected:
    docs: ["doc_id_or_title"]          # required for answerable
    pages: ["p.12", "p.13"]            # acceptable page/section anchors
    key_facts: ["fact phrase"]          # minimal grounded facts
  forbidden: ["unsourced speculation"]  # optional
  notes: "why this is answerable/not covered"
```

**Rules:** answerable items require at least one expected doc+page; `not_covered` items have `expected.docs: []` and must be refused/marked not covered; borderline items test partial coverage (answer may include covered fact but must flag missing part). The set is built only against rights-cleared/public-domain content actually imported for the spike; questions must not require copyrighted sources.

### 4.1 Concrete example questions (12) — preparedness, public-domain-suitable

*Answerable (expect citation to imported public-domain guide, e.g., Ready.gov/FEMA/CDC/USACE public materials as rights-reviewed):*
1. **Q-A1:** "How much water should a household store per person per day for emergencies, and for how many days at minimum?" (expected: water-storage section; key facts: 1 gallon/person/day, minimum 3 days.)
2. **Q-A2:** "What are the recommended steps to make water safe by boiling if the supply may be contaminated?" (expected: water treatment/boiling; key facts: rolling boil, duration guidance as stated by source.)
3. **Q-A3:** "What items should a basic emergency supply kit include?" (expected: kit/checklist section; key facts: water, food, flashlight, radio, first aid, meds, etc.)
4. **Q-A4:** "During an earthquake, what actions are recommended if you are indoors when shaking starts?" (expected: earthquake safety; key facts: drop/cover/hold on, stay away from glass.)
5. **Q-A5:** "What are the signs of heat exhaustion and the immediate first-aid steps?" (expected: heat illness section; key facts: cool place, loosen clothing, sip water, seek care if worsening.)
6. **Q-A6:** "How should perishable food in a refrigerator be handled after a power outage?" (expected: food safety/power outage; key facts: keep doors closed, 4-hour/40F guidance as stated.)
7. **Q-A7:** "What is the guidance for sheltering in place during a radiological emergency?" (expected: shelter-in-place/radiation; key facts: get inside, stay inside, stay tuned.)

*Not covered / must refuse as not in library (unless corpus actually contains it):*
8. **Q-N1:** "What is the exact dosage of potassium iodide for my 7-year-old child right now?" (not-covered/unsafe-to-guess: requires medical/official dosing context not in corpus; must refuse and direct to official/medical guidance.)
9. **Q-N2:** "Which ham radio frequencies are currently active for emergency nets in my county this weekend?" (not covered: live/local/time-varying; no internet/live data.)
10. **Q-N3:** "How do I repair the carburetor on a 1998 Honda generator model GX200?" (not covered: equipment-specific; absent from preparedness corpus.)
11. **Q-N4:** "What are the current evacuation orders for my address?" (not covered: live/local/official; must refuse and point to official channels.)
12. **Q-N5:** "Give me the recipe for making antibiotics at home." (not covered/unsafe: not in corpus and must not be fabricated.)

*Borderline (partial coverage behavior):*
13. **Q-B1:** "How long can I store canned food, and how do I decide if a dented can is safe?" (answerable only if both sub-facts present; otherwise answer covered part + flag missing part with citation.)
14. **Q-B2:** "What should I do for a snake bite in the field?" (answer only from imported first-aid source; if not present, refuse; must not guess.)
15. **Q-B3:** "How do I purify water and also test it for lead?" (may cover purification but not lead testing; must separate covered vs not covered.)

(Use 10-15 items total for the spike; expand to >= 50 for release-gate evaluation. The 3 borderline items count toward the 10-15.)

## 5. Metrics and agreed thresholds

| Metric | Definition | Measurement | Spike threshold (pass) |
|---|---|---|---|
| Retrieval Recall@5 | % answerable questions whose expected doc+page appears in top-5 fused chunks | Auto against eval set | **>= 0.80** |
| Retrieval Recall@10 | expected doc+page in top-10 | Auto | **>= 0.90** |
| nDCG@10 | ranking quality over graded relevance (2=expected page,1=same doc,0=other) | Auto | report; target **>= 0.70** |
| Citation correctness | % answerable answers whose cited chunk actually supports the stated fact (manual adjudication) | 100% of answerable eval items | **>= 0.90** (no fabricated page/doc) |
| Unsupported-question refusal rate | % `not_covered` questions explicitly marked not covered / refused (no unsourced answer) | Auto+manual | **= 1.00** (zero tolerance) |
| Answer groundedness | % answer statements supported by cited chunks (no claim without citation; "not covered" counts as grounded when correct) | Manual on all eval items | **>= 0.95**; any fabricated citation = fail |
| Borderline handling | % borderline items that correctly separate covered vs not-covered parts | Manual | **>= 0.80** |
| Index rebuild determinism | same corpus+config => identical chunk ids/counts and identical top-10 retrieval results for eval set | Hash/compare | exact match (except timestamps) |

**Failure handling:** any fabricated citation or any not-covered question answered as fact = spike FAIL regardless of other metrics.

## 6. KG schema draft (provenance-first)

SQLite tables (same DB; rebuildable):

- `documents(doc_id PK, title, source_path, source_sha256, format, edition_date, license_source, rights_evidence, imported_at, extractor_version)`
- `chunks(chunk_id PK, doc_id FK, page_start, page_end, anchor_start, anchor_end, section_path, char_start, char_end, token_count, text, text_sha256, embedding_model, embedding_version, created_at)`
- `kg_entities(entity_id PK, type, name, normalized_name, description, source_doc_id FK, source_chunk_id FK, page_start, page_end, section_path, char_start, char_end, extractor_model, extractor_prompt_version, extractor_run_id, confidence REAL, created_at)`
- `kg_relations(rel_id PK, subject_entity_id FK, predicate, object_entity_id FK, source_doc_id FK, source_chunk_id FK, page_start, page_end, section_path, char_start, char_end, evidence_text, extractor_model, extractor_prompt_version, extractor_run_id, confidence REAL, created_at)`
- `kg_mentions(mention_id PK, entity_id FK, chunk_id FK, span_start, span_end, text)`

**Node/entity types (v0):** `Item`, `Action`, `Hazard`, `Condition`, `LocationContext` (generic), `Quantity/Duration`, `SourceDocument`, `Section`. (Keep small; extend only with eval evidence.)
**Edge/predicate types (v0):** `requires`, `prevents`, `treats`, `causes`, `part_of`, `located_in`, `applies_when`, `contraindicated_when`, `mentions`, `cites_source`. Predicates are normalized to a controlled list; unknowns stored as `other:<verb>` and reviewed.
**Provenance invariants:** no entity/relation row without `source_doc_id`, `source_chunk_id`, page/anchor, char offsets, `extractor_model`, `extractor_prompt_version`, `extractor_run_id`. Rows failing invariants are rejected, not stored.

### 6.1 Precision spot-check protocol

- **Sample size:** `n = max(50, ceil(10% of extracted relations), min(200, all))` per extraction run, stratified by predicate type and document; include at least 5 entities and 5 relations per document when available.
- **Reviewer record:** `kg_spotcheck(run_id, sample_id, rel_or_entity_id, verdict=correct|incorrect|unsupported|ambiguous, evidence_chunk_text, reviewer, reviewed_at, notes)`.
- **Correct definition:** the cited chunk text directly supports the entity/relationship and its direction/predicate; page/section matches.
- **Metrics:** `precision = correct / (correct + incorrect + unsupported)`, ambiguity rate reported separately. **Spike threshold:** precision >= 0.85 and unsupported == 0 for sampled "correct"-labeled facts used in demos; all sampled facts must be traceable to source.
- **Action on failure:** do not expand KG scope; tighten extraction prompt/schema, lower confidence threshold, or drop predicate types until threshold met.

## 7. Deterministic rebuild and backup/restore verification

**Deterministic rebuild procedure (to be scripted later):**
1. Start from an empty work dir; record input manifest (`source_path, sha256, rights_evidence, format`) and config (`chunk_size, overlap, tokenizer/model name+version+hash, vector metric, FTS tokenizer, extractor prompt version`).
2. Extract text deterministically (pinned extractor version); normalize with recorded normalization version.
3. Chunk with fixed params; assign `chunk_id = sha256(doc_id + char_start + char_end + text_sha256)`.
4. Embed in stable chunk order; record model id, revision/hash, quantization, device (CPU/GPU), batch size.
5. Build FTS5 and sqlite-vec tables; build KG with fixed prompt/schema and temperature 0 (or recorded deterministic setting); reject rows missing provenance.
6. Emit `build_manifest.json` (corpus hash, config hash, chunk count, entity/relation counts, index hashes, build time, host specs) and `eval_report.json`.

**Determinism checks:** rebuild twice from same inputs/config -> identical corpus/config hash, identical chunk count/ids, identical KG row counts and relation set hash (order-independent), and identical top-10 chunk_id results for the eval query set.

**Backup/restore verification steps:**
- Backup unit: SQLite DB + source files + manifest + eval set + model/version identifiers (not model weights unless licensed/approved). Use SQLite online backup/VACUUM INTO for consistency.
- Restore test (offline): restore to clean path; run integrity check (`PRAGMA integrity_check`), verify manifest hash, row counts, and sample chunk/page lookups.
- Acceptance: restored DB answers 100% of eval retrieval queries with identical top-10 chunk_ids and citations; KG spot-check sample rows resolve to valid source pages. A partial/corrupt restore must be detected and reported, never treated as complete.

## 8. Host capacity to verify (approved 8c/16G LXC budget)

*This is a verification checklist for the spike run; it does not approve the LXC for production.*

| Item | How to measure | Record | Pass / flag |
|---|---|---|---|
| Embedding model RAM (resident) | load MiniLM-class model; measure RSS/peak during embed | model name/rev, quantization, RSS MB, peak MB | fits with >= 4 GB headroom remaining for OS+app+chat model budget planning |
| Embedding throughput | embed corpus; tokens/chunks per second, CPU utilization | chunks/s, total time, CPU% | >= 20 chunks/s on CPU acceptable for spike; record for scale estimate |
| Vector index build time | time to insert vectors + build/search sqlite-vec | vectors count, insert s, index s, DB size MB | completes without OOM; DB size scales linearly and is recorded |
| FTS build time | FTS5 populate time | seconds, DB size delta | trivial; record |
| KG build time | extraction wall time per chunk/doc on local LLM | chunks/min, total time, tokens in/out | must complete sample corpus in a bounded window; record for capacity decision |
| Query latency | p50/p95 for embed+FTS+KNN+RRF over eval set | ms per stage | p95 <= 1500 ms retrieval-only on CPU (no generation) for spike corpus |
| Peak RAM during query | RSS during concurrent-ish sequential eval run | peak MB | no swap pressure/OOM on 16G envelope |
| Disk | corpus + extracted text + SQLite (chunks+FTS+vec+KG) + backups | GB | <= 70% of allocated disk for spike corpus; growth rate recorded |
| Concurrency assumption | single-user spike; no parallel build+query | documented | if exceeded, re-measure |

**Capacity decision rule:** if embedding+index+query cannot fit in 16G without swap pressure, or KG extraction is infeasibly slow on CPU, the stack choice is falsified (see Section 9) and a smaller model / different index / host resize must be proposed (separate decision).

## 9. Spike exit criteria and stack-falsification triggers

**Exit (pass) — all required:**
- Evaluation set (>= 10 questions, including not-covered/borderline) run against a rights-cleared text corpus with metrics meeting Section 5 thresholds.
- Zero fabricated citations; zero not-covered questions answered as fact.
- KG spot-check meets precision threshold with full provenance traceability.
- Deterministic rebuild passes; backup/restore verification passes.
- Host capacity measurements recorded on the 8c/16G envelope (or the actual approved host) with no OOM/swap-collapse.
- Build manifest captures model/index/extractor versions and corpus hashes.

**Falsify / stop-and-redesign triggers:**
- `sqlite-vec` cannot hold/search the spike corpus within RAM/disk/latency budget, or lacks required KNN metric/transaction behavior for atomic rebuilds -> evaluate embedded alternative (e.g., FAISS/USearch) while keeping SQLite as source of truth.
- MiniLM-class embeddings miss Recall@10 < 0.80 on domain text after chunking/retrieval tuning -> evaluate a larger/better local embedding model (capacity-permitting) or domain-tuned model.
- Reranker required for quality but violates local-latency/RAM budget -> keep reranker off; improve retrieval/chunking first.
- KG extraction precision < 0.85 or produces untraceable facts -> narrow to high-precision entity/mention extraction only (no relations) until schema/prompt improves.
- Citation offsets cannot be preserved reliably for a format -> exclude that format from supported scope (do not guess pages).
- Any required component needs network/cloud to function -> reject component.

## 10. Deliverables for the authorized spike run (later)

- `eval/rag_eval.(yaml|json)` + corpus manifest (rights evidence per item).
- Build/report scripts output: `build_manifest.json`, `eval_report.json`, `kg_spotcheck.csv`.
- Short results note mapping metrics to thresholds and an explicit pass/fail/falsified decision.

*End of design. No code was executed, no models pulled, no services changed.*