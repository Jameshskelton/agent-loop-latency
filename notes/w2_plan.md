# W2 plan: retrieval agent (draft for owner approval, 2026-12-10)

Spec: design doc §W2 and check V8. Owner decision 2026-12-10: models may issue parallel tool calls (not forced to one per turn); W2 reports calls per turn alongside turns. The agent has two tools, `search(query, k)` and `fetch(doc_id)`, and works over a fixed corpus. Search goes through the standalone retrieve endpoint `POST https://kbaas.do-ai.run/v1/<kb-uuid>/retrieve`, called as an ordinary tool so its time shows up as `tool_exec`. 30 tasks, target 4–12 turns.

## What exists today (checked 2026-12-10)

- There is no knowledge base or OpenSearch cluster in RIC1 on the account. The existing KBs and clusters (TOR1, NYC2, BLR1) belong to other teams. We won't touch them or reuse them.
- Embeddings models offered for KBs: GTE Large v1.5, All-MiniLM-L6-v2, Multi-QA-MPNet, Qwen3 Embedding 0.6B (preview), E5 Large V2, BGE-M3.
- Inside DO, `kbaas.do-ai.run` still resolves to Cloudflare anycast, unlike `inference.do-ai.run` (verification.md V4). So every W2 search goes through a Cloudflare edge. The baseline probes measure this and the article must say so.

## Proposed pins (go in `config/run.yaml`, `w2:` block)

| Setting | Proposal | Why |
|---|---|---|
| KB region | ric1 | co-located region (design doc) |
| OpenSearch | new cluster, `db-s-1vcpu-2gb`, ric1 | smallest size; the corpus is small |
| Embeddings model | BGE-M3 | 8192-token window; $0.02 per 1M tokens |
| Chunking | section-based, max_chunk_size 500 | the default strategy, with a predictable chunk size |
| Reranking | off | adds a second model to the retrieval time; can be a sweep later |
| `num_results` | the model passes `k`, clamped to 1–10 (default 5) | keeps the size of tool results bounded |
| `alpha` | 0.5 | the docs recommend 0.5–0.7 for hybrid search |
| `fetch(doc_id)` | served from the versioned snapshot by the small RIC1 HTTP service (the W3 mock server gets a `/v1/docs/<id>` route; no injected latency) | the KB has no fetch-a-whole-document call. Stitching chunks back together would be lossy and the order isn't guaranteed. The RIC1 service gives the same network path in both placements |

## Corpus

- Snapshot about 250 public DigitalOcean docs pages from a fixed list of products: Knowledge Bases, Inference, Droplets, Spaces, Managed Databases, App Platform, Kubernetes, VPC, Load Balancers. Fetch them once as markdown (the `index.html.md` form).
- Each document gets a `doc_id` and a sha256 in `workloads/w2/corpus/manifest.json`, along with the snapshot date. The KB is built from exactly these files, uploaded through the KB file-upload data source. If uploads through the API don't work, the fallback is a Spaces bucket in RIC1, which costs extra ($5/month).
- **Open question for the public repo:** check the docs' licence before committing the corpus text. If we can't redistribute it, ship the manifest and a fetch script, and verify the hashes.

## Tasks (30)

- Fact-finding questions whose answers are specific values from the snapshot: limits, prices, region lists, flag names. About a third need two or more documents to answer.
- Graded like W3: regex checks on the answer, plus the answer must cite the `doc_id`s it used. If a model answers from memory without searching, the task is logged as `no_retrieval` and not as a pass. Both models probably know DO docs to some degree.
- A validator checks that each answer occurs in the snapshot text and that each oracle search (fixed queries) returns the target document in its top 10.

## Build steps

1. Snapshot the corpus and write the manifest (free).
2. **Billable:** create the RIC1 OpenSearch cluster and the KB, then index the corpus.
3. `harness/tools/retrieval.py`: a keep-alive HTTPS client for kbaas plus the docs route. Results are capped by `tool_result_max_chars` as in W1. Add a `kb_retrieve` probe to `baseline.py`.
4. `workloads/w2/` (tasks, system prompt) and `scripts/validate_w2_tasks.py`, `scripts/run_w2.py`, following the W3 scripts.
5. Smoke run: 30 tasks × M1/M2, cache_on, Mode A, local placement. Check turn counts against the 4–12 target, the pass rate, and the share of time spent in `tool_exec` on retrieval.

## Cost estimate

| Item | Estimate | Basis |
|---|---|---|
| OpenSearch `db-s-1vcpu-2gb` | $19/month ≈ $0.026/hour; about $13 if kept for 3 weeks (Phases 1–3) | OpenSearch pricing page (last verified 2025-06-17), billed while the cluster exists |
| Indexing embeddings | about $0.02 (≈250 pages × ~4k tokens ≈ 1M tokens at $0.02/1M) | KB pricing page; **extrapolated** |
| Query vectorization | well under $0.01 across all runs | same rate; queries are short |
| W2 smoke inference (60 runs) | ≤ about $7 (M2 ≈ $6.50 if nothing is cached, M1 ≈ $0.40) | assumes ~8 turns and ~100k input tokens per task; **extrapolated**, to be replaced with measured numbers |

**Total to build and smoke-test W2: about $20**, mostly the OpenSearch cluster for the life of the experiment. The cluster and the KB are deleted at the end of the experiment, or sooner if you'd rather.
