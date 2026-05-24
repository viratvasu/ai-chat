# ai-chat

A lightweight multi-provider chatbot with end-to-end inference observability.

- Streaming chat UI (React + Vite)
- FastAPI backend with LiteLLM for provider-agnostic LLM calls
- In-process middleware captures inference metadata + ships events to Redis Streams
- A separate worker drains the stream and writes to Postgres
- Prometheus + Grafana for live and historical dashboards
- PII redaction, rolling-summary context management, conversation cancel/resume

See [ARCHITECTURE.md](ARCHITECTURE.md) for ingestion flow, scaling, and failure-handling notes.

---

## Quick start

Prereqs: Docker in your system

```bash
git clone <repo>
cd ai-chat
cp .env.example .env
# put at least one provider key in .env (GROQ_API_KEY is free, no card)
docker compose up -d --build
```

Wait ~30 seconds for everything to boot. Then:

| Service | URL | Purpose |
|---|---|---|
| Chat UI | http://localhost:5173 | the app |
| Chat API docs | http://localhost:8000/docs | OpenAPI |
| Chat API metrics | http://localhost:8000/metrics | Prometheus scrape target |
| Grafana | http://localhost:3000 (admin / admin) | dashboards |
| Prometheus | http://localhost:9090 | metric explorer |
| Adminer | http://localhost:8080 | Postgres GUI (`postgres / aichat / aichat / aichat`) |

### Provider keys

LiteLLM picks a provider from the model prefix and reads the matching env var.

| Provider | Env var | How to get | Cost |
|---|---|---|---|
| Groq | `GROQ_API_KEY` | https://console.groq.com/keys | free |
| Google Gemini | `GEMINI_API_KEY` | https://aistudio.google.com/app/apikey | free tier |
| OpenRouter | `OPENROUTER_API_KEY` | https://openrouter.ai/settings/keys | ~$5 unlocks many models |
| OpenAI | `OPENAI_API_KEY` | https://platform.openai.com | paid |
| Anthropic | `ANTHROPIC_API_KEY` | https://console.anthropic.com | paid |

Only the providers whose env var is set appear in the in-app model picker.
Env changes require a recreate (not just restart):

```bash
docker compose up -d --force-recreate chat-api
```

---

## Architecture at a glance

```
React UI ──HTTP/SSE──► Chat API ──► LiteLLM ──► Provider (Groq / Gemini / ...)
                          │
                          │   middleware (in-process)
                          │     ├─► Prometheus metrics (in-process /metrics)
                          │     └─► XADD to Redis Stream
                          │                       │
                          │                       ▼
                          ▼                  Worker (async consumer)
                       Postgres ◄──────────────────┘
                          ▲                       writes inference_logs
                          │
                       Grafana ◄── Prometheus
                       Grafana ◄── Postgres
```

**Why two paths for observability?**
Prometheus is purpose-built for time-series aggregations (p50/p95/p99 latency, throughput, error rate). Postgres holds the richer per-request record for drill-down, joins, and business analytics like per-model cost. Both feed Grafana.

**Why a separate worker?**
The chat API stays on the user-latency critical path. Persisting inference logs is fire-and-forget into Redis; the worker absorbs spikes, retries on DB blips, and can scale independently. Redis Streams give us at-least-once delivery with consumer groups for free.

---

## Database schema

Three tables. SQL in [db/init.sql](db/init.sql).

### `conversations`
| Column | Type | Why |
|---|---|---|
| id | UUID PK | — |
| user_id | TEXT (indexed) | per-user listing |
| title | TEXT | auto-set from first user message |
| is_active | BOOL | archive without delete |
| summary | TEXT | rolling-summary of older turns |
| summary_until_id | UUID | last message covered by summary |
| created_at / updated_at | TIMESTAMPTZ | sort + audit |

### `messages`
| Column | Type | Why |
|---|---|---|
| id | UUID PK | — |
| conversation_id | UUID, FK CASCADE | hot join |
| role | TEXT | user / assistant / system |
| content | TEXT | raw text (we own this DB; LLM only sees redacted) |
| status | TEXT | complete / cancelled |
| created_at | TIMESTAMPTZ | ordering |

Index: `(conversation_id, created_at)` — the hot path is "load conversation in order."

### `inference_logs`
Write-heavy; minimal columns, JSONB for everything that may evolve.

| Column | Type | Why a column (not JSONB) |
|---|---|---|
| id | UUID PK | — |
| message_id | UUID UNIQUE | **idempotency key** — worker retries are safe |
| conversation_id, user_id | UUID, TEXT | filter / group-by in dashboards |
| model, provider | TEXT | hot dashboard dimensions |
| status, error_type, error_message | TEXT | error inspection |
| latency_ms, ttft_ms | INT | p50/p95/p99 calcs |
| prompt_tokens, completion_tokens, total_tokens | INT | token analytics |
| request_started_at, created_at | TIMESTAMPTZ | start vs persisted = ingestion lag |
| metadata | JSONB | enrichment bag (below) |

Single index: `(created_at DESC)`. Grafana queries are always time-bounded; we'd add more indexes based on observed slow queries rather than guess.

### `inference_logs.metadata` (extracted/derived, JSONB)

| Key | Source |
|---|---|
| `stream` | always true |
| `gen_params` | snapshot of temperature, max_tokens, top_p, reasoning_effort |
| `finish_reason` | from provider response (stop / length / tool_calls / ...) |
| `provider_request_id` | for support / correlation |
| `input_chars`, `output_chars` | size analytics |
| `cost_usd` | computed via `litellm.cost_per_token` (LiteLLM owns the pricing table) |
| `output_truncated` | derived in the worker: `finish_reason == "length"` |

---

## Logs vs metadata — the distinction

The assignment explicitly separates **inference logs** from **extracted metadata**. We do too:

| | inference logs (columns) | metadata (JSONB) |
|---|---|---|
| Source | captured at the call site | extracted/enriched during ingestion |
| Schema | fixed | flexible — add keys without migrations |
| Query pattern | filters, sorts, aggregates | drill-down |

In an interview the answer is: *"Logs are immutable facts queried as time-series. Metadata is enrichment that evolves. Splitting lets us add new extraction rules without monthly migrations."*

---

## Tradeoffs we made

| Decision | Why | Cost |
|---|---|---|
| **Single ingestion API** (none — middleware → Redis directly) | Middleware is in-process; HTTP hop adds no value and adds failure points | If a future SDK is non-Python, it needs a Redis client (we'd add an HTTP shim then) |
| **No FK on `inference_logs.message_id`** | Preserve audit trail even if a conversation is deleted | Soft referential integrity |
| **JSONB for metadata** | Add fields without migrations | Slightly slower JSONB queries vs flat columns |
| **PII redaction only when calling the LLM** | We own the DB; user wants to see their original text on resume | Raw PII lives in `messages` (mitigated via DB access controls in real deployment) |
| **Pure regex redaction** (no Presidio NLP) | <1 ms per call, no spaCy dependency | Misses free-text names/addresses |
| **Rolling summary at the chat API** (synchronous) | Predictable, no infra | Adds ~500 ms on the *one* turn that triggers it |
| **One index on `inference_logs(created_at)`** | Write-heavy table; Grafana queries are always time-bounded | Slower for ad-hoc queries — would add more after observing real patterns |
| **Postgres as Grafana source** (not Loki/ELK) | One less moving piece; Postgres is plenty up to ~1M rows | Past ~10M rows we'd add Prometheus-only for hot metrics and partition `inference_logs` by month |
| **No auth** | Out of scope per assignment | `X-User-Id` header is trust-on-claim |

---

## Bonus features completed

- [x] Multi-provider via LiteLLM (Groq, Gemini, OpenRouter, OpenAI, Anthropic + others)
- [x] Streaming responses (SSE, with TTFT metric)
- [x] Latency + Throughput + Errors dashboards (Grafana — two dashboards)
- [x] Docker Compose one-command setup
- [x] Event-driven architecture (Redis Streams + worker consumer group)
- [x] PII redaction (regex-based; covers email, phone, SSN, CC, IBAN, IP, API keys, JWT)
- [x] Frontend: cancel, list, resume conversations
- [x] Bonus we added on our own: rolling-summary context window management
- [x] Demo recording

Not done:
- [ ] k8s manifests / Helm chart (scope skipped per discussion)

---

## What I'd improve with more time

1. **Real auth** — JWT or OAuth, not a `X-User-Id` header.
2. **Alembic migrations** — currently using `init.sql` + a one-off `ALTER` for the summary columns.
3. **k8s deployment** — Helm chart with HPA on the worker (Redis stream depth as a scaling signal).
4. **NER-based PII** — async enrichment in the worker for names/addresses using spaCy; keep the on-path layer regex-only.
5. **Tests** — integration tests against the test compose stack, especially for cancel + idempotency.
6. **Partition `inference_logs` by month** — past ~10M rows, single-table inserts hurt.
7. **Cost guards** — per-user / per-day spend cap; reject requests if exceeded.
8. **Streaming summary** — summarize *during* generation for very long conversations (sliding window of N + incremental summary).
9. **Frontend**: optimistic message rollback on error, retry button, copy code button, markdown syntax highlighting.
10. **Loki** for log search; OpenTelemetry traces across services.

---

## Layout

```
ai-chat/
├── docker-compose.yml
├── .env.example
├── README.md
├── ARCHITECTURE.md
├── chat_api/                 FastAPI — chat + observability mount
│   └── app/{routes, services, db, schemas}
├── middleware/               in-process LLM wrapper (the "SDK")
│   └── llm_observer/{wrapper, metrics, shipper}
├── worker/                   Redis Stream consumer → Postgres
│   └── app/{main, processor}
├── frontend/                 React + Vite + JS
│   └── src/{api, components, hooks}
├── db/init.sql               schema
└── infra/
    ├── prometheus/prometheus.yml
    └── grafana/
        ├── provisioning/{datasources,dashboards}
        └── dashboards/{llm-inference,llm-analytics}.json
```

---

## Day-to-day commands

```bash
# Logs
docker compose logs -f chat-api worker

# Restart one service (picks up code changes via volume mount + hot reload)
docker compose restart chat-api

# Recreate after env change
docker compose up -d --force-recreate chat-api

# Drop into Postgres
docker compose exec postgres psql -U aichat -d aichat

# Inspect Redis stream
docker compose exec redis redis-cli XLEN inference_logs
docker compose exec redis redis-cli XINFO GROUPS inference_logs

# Tear it all down
docker compose down -v
```
