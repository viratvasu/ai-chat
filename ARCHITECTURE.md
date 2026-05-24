# Architecture Notes

Detailed notes on ingestion flow, logging strategy, scaling, and failure handling.
For the project overview see [README.md](README.md).

---

## Components

| Service | Language | Purpose |
|---|---|---|
| `frontend` | React + Vite (JS) | Chat UI with SSE streaming, cancel, list, resume |
| `chat-api` | FastAPI (async) | REST + SSE endpoints, owns the `messages` / `conversations` tables |
| `middleware` | Python module | In-process wrapper around LiteLLM that captures metrics + ships events |
| `worker` | asyncio Python | Redis Stream consumer that persists `inference_logs` |
| `postgres` | 16-alpine | source of truth: messages, conversations, inference_logs |
| `redis` | 7-alpine | inference event queue (Streams + consumer groups) |
| `prometheus` | latest | scrapes `chat-api:/metrics` every 10s |
| `grafana` | latest | dashboards — Prometheus + Postgres datasources |
| `adminer` | latest | DB GUI for dev |

Eight services. One docker-compose file.

---

## Ingestion flow

End-to-end for a single send-message call:

```
1. Browser POST /conversations/{id}/messages
        │ body: {content, model?}
        │ header: X-User-Id, Accept: text/event-stream
        ▼
2. chat_api/app/routes/chat.py
   • verify ownership
   • redact() user input
   • INSERT user message (raw — we own this DB)
   • auto-set conversation.title on first message
   • load message history → trim by summary cutoff → maybe summarize older half
   • redact every message before sending to LLM
   • open SSE StreamingResponse
        │
        ▼
3. observed_completion() [middleware]
   • t0 = perf_counter()
   • litellm.acompletion(model=..., stream=True, stream_options={include_usage:true})
        │
        ▼
4. LiteLLM picks provider adapter by model prefix
   ("groq/..." → Groq, reads GROQ_API_KEY)
        │
        ▼
5. Provider streams chunks back
   • first chunk: middleware records TTFT, starts yielding
   • content chunks: yielded to chat route → SSE 'token' events to client
   • final chunk: contains usage (prompt / completion / total tokens) and finish_reason
        │
        ▼
6. After stream ends (finally block in middleware):
   • Prometheus: LATENCY.observe(), TOKENS.inc(), REQUESTS.inc(), ERRORS.inc() if needed
   • Compute cost via litellm.cost_per_token()
   • Build metadata dict (gen_params, finish_reason, provider_request_id, sizes, cost)
   • XADD to Redis stream 'inference_logs' (fire-and-forget; never raises)
        │
        ▼
7. chat route finally block:
   • INSERT assistant message into Postgres (raw text)
   • SSE 'done' event to client
        │
        ▼
8. worker/app/main.py (separate container, independent loop)
   • XREADGROUP > COUNT 32 BLOCK 5000
   • for each entry: process_event() → derive output_truncated → INSERT (ON CONFLICT DO NOTHING)
   • XACK only on successful insert (un-acked entries are redelivered)
```

User-visible latency = LLM call only. Everything else (XADD, worker, DB insert for inference_logs) is off the critical path.

---

## Logging strategy

Three sinks, three purposes:

| Sink | What | Why |
|---|---|---|
| **Prometheus** (`/metrics`) | Counters + histograms — `llm_requests_total`, `llm_latency_seconds`, `llm_ttft_seconds`, `llm_tokens_total`, `llm_errors_total` | Time-series; cheap p95/p99; ideal for SLO alerting |
| **Postgres `inference_logs`** | One row per LLM call — full record incl. cost, metadata JSONB | Drill-down, joins, per-user / per-model analytics |
| **Postgres `messages`** | Conversation transcript | Resume + audit |

What gets where:

| Data | Prometheus | inference_logs (cols) | inference_logs.metadata | messages |
|---|---|---|---|---|
| Latency | histogram | latency_ms, ttft_ms | — | — |
| Status | label | status, error_type, error_message | — | message.status |
| Tokens | counter | prompt/completion/total_tokens | input_chars, output_chars | — |
| Cost | — | — | cost_usd | — |
| Provider info | label | model, provider | provider_request_id | — |
| Gen params | — | — | gen_params | — |
| Content | — | — | — | content (raw) |

**Logs vs metadata** is a deliberate split per the assignment:
- *Logs* = immutable facts captured at the call site → columns
- *Metadata* = enrichment / derivation, may evolve → JSONB

That gives us schema stability for the hot query path and flexibility for the "let's also track X" case.

---

## PII flow

| Stage | Raw or redacted? |
|---|---|
| User types in browser | raw |
| HTTP POST to chat API | raw (over TLS in real deploy) |
| **Stored in `messages.content`** | **raw** — we own this DB; user wants to see their original on resume |
| Sent to LLM provider | **redacted** — every message in the history is masked before LiteLLM call |
| Stored in `inference_logs` | n/a — we don't store content here |
| Stored in Redis stream | n/a — only metadata, no content |

Redaction is regex-based (~1 ms per message). Covers email, phone, SSN, credit card, IBAN, IPv4, plus credentials (OpenAI / Anthropic / Groq / Google / AWS / GitHub / Slack keys, JWTs, bearer tokens).

For the interview, the architectural decision is: *"We trust our own DB. We don't trust third-party providers. So redaction sits at the trust boundary — right before the LLM call."*

---

## Context-window management (rolling summary)

The naive approach — sending full history every turn — fails on long conversations: hits context limit, slows down, burns tokens.

Our approach (`chat_api/app/services/summarizer.py`):

1. After loading history, count tokens via `litellm.token_counter(model, messages)`
2. Trigger if `len(messages) >= 20` or `tokens >= 3000`
3. Summarize all messages older than the last 10 via the cheapest available model (default: `groq/llama-3.1-8b-instant`)
4. Persist `conversation.summary` + `summary_until_id` (cutoff)
5. Next turn: only load messages strictly after the cutoff; prepend summary as a system message

Cost characteristics:
- One extra small-model call per ~10 turns
- Subsequent main-model calls send ~250 tokens of summary + 10 messages instead of full history
- ~80% reduction in tokens passed to the *main* model for long chats

Alternative we did *not* implement: vector retrieval (pgvector). Overkill for assignment scope; useful at thousands of turns.

---

## Scaling considerations

### Where bottlenecks emerge first

| Component | First bottleneck | When | Mitigation |
|---|---|---|---|
| `chat-api` | LLM call concurrency | provider rate limits | horizontal scale; per-provider concurrency caps; queue-and-throttle in front of LiteLLM |
| `worker` | DB insert throughput | ~5k events/sec on default Postgres | scale worker replicas (Redis consumer group distributes); switch to batch `COPY`; partition `inference_logs` by month |
| `redis` | stream memory | when `XLEN` keeps growing | `MAXLEN ~ 1000000` trim on producer; multiple streams if topic separation needed |
| `postgres` | `inference_logs` scans | ~10M rows | partition by month; archive cold partitions; add purpose-specific indexes from slow-query log |
| `grafana` | Postgres queries past 24h | when `inference_logs` is huge | precompute summary tables via `pg_cron`; push hot dashboards to Prometheus only |
| `prometheus` | local disk | scrape retention | scrape less frequently; remote-write to long-term storage (Mimir/Thanos) |

### Horizontal scaling story

- **chat-api**: stateless; scale replicas, put behind a load balancer. Sticky sessions not required (SSE connections are per-request).
- **worker**: stateless; Redis Streams consumer group **automatically** distributes entries to whichever workers are reading. Spin up N workers, throughput goes up roughly N×.
- **postgres**: single primary until ~5k writes/sec. After that: read replicas for Grafana queries, partitioning for `inference_logs`.
- **redis**: single node fine up to millions of stream entries; Cluster mode if needed.

### Observability of the worker itself

The worker currently logs but doesn't expose its own Prometheus metrics. With more time we'd add:
- queue depth (`XLEN inference_logs`)
- per-batch insert latency
- pending entries by consumer (`XPENDING`)
- DB pool saturation

That gives a real "ingestion lag" SLI.

---

## Failure handling

### Provider call fails (network, rate limit, bad model)
- Middleware catches the exception, records `error_type` / `error_message`, increments `llm_errors_total`
- Ship event with `status='error'` so it shows in dashboards
- Chat route emits SSE `error` event → UI shows ⚠ message
- User sees the error, can retry

### Client cancels (Stop button)
- `fetch` `AbortController` closes the SSE connection
- Server-side `request.is_disconnected()` returns True in the loop → break
- Status becomes `cancelled`; assistant message saved with `status='cancelled'` and whatever was generated so far
- Metrics still recorded

### Redis is down when middleware tries XADD
- `shipper.ship()` catches everything and logs a warning
- Chat continues — the user response is unaffected
- The inference event is **lost** for that one call (no local buffering yet)
- Improvement: buffer to disk and replay on Redis recovery

### Worker dies mid-batch
- Entries already read but not acked stay in the consumer's PEL (Pending Entries List)
- On restart, the consumer's first action drains its own PEL with `XREADGROUP id="0"`
- DB inserts are idempotent (`message_id UNIQUE` + `ON CONFLICT DO NOTHING`), so retries are safe
- Worst case: an event is processed twice → no row duplication

### DB unreachable from worker
- Insert raises → no ack → entry stays pending
- Worker logs and backs off 2s, then retries
- When DB comes back, queued entries drain

### DB unreachable from chat-api
- Saving `messages` fails before the LLM call → 500 to user (correct — we can't proceed)
- Or LLM call succeeds but we can't save the assistant message → middleware still ships the inference event (so we have observability), but the conversation is missing the assistant turn. UI gets a `done` event; on refresh the message is gone.
- Improvement: write-behind cache for messages; reconcile from `inference_logs` on recovery.

### Prometheus down
- Metrics still recorded in-process
- Grafana panels show "no data" for the gap
- On Prometheus recovery, **scrape resumes** — but the gap is permanent (Prometheus is pull-based, no backfill)
- Postgres-backed dashboards are unaffected (no gap)

### Conversation deleted while inference in flight
- We removed FK from `inference_logs.message_id` exactly so this is safe — log row keeps `conversation_id` even if the conversation row is gone
- Audit trail preserved

### Hot key in Redis (single conversation getting hammered)
- N/A — we use a single stream `inference_logs`; partition key isn't conversation
- If we later partition streams by user, would need to watch for hot users

---

## Security notes

- No real auth; `X-User-Id` header is trust-on-claim. Sufficient for a take-home; never ship this.
- CORS is `allow_origins=["*"]` for dev. Tighten in prod.
- DB passwords in `.env` for the demo. Real deploy uses Docker/k8s secrets or a secret manager.
- Grafana anonymous viewer is on for easy demo access. Disable in prod.
- All inter-service communication is HTTP within the compose network. TLS at the edge in real deploy.

---

## What we deliberately did not build

- **k8s manifests** — scope skipped per discussion; docker-compose is the deployment artifact for this submission.
- **Auth / multi-tenancy** — out of scope.
- **Streaming summaries** — fixed-trigger summarization is simpler and good enough for chats up to a few hundred turns.
- **Per-message embedding / RAG** — not justified by assignment requirements.
- **Output PII redaction** — by design (per discussion). We trust the LLM output; we redact only what we *send* the LLM.

---

## Operational quick reference

```bash
# spin up
docker compose up -d --build

# add provider keys → recreate
docker compose up -d --force-recreate chat-api

# tail logs
docker compose logs -f chat-api worker

# inspect Redis stream
docker compose exec redis redis-cli XLEN inference_logs
docker compose exec redis redis-cli XINFO STREAM inference_logs
docker compose exec redis redis-cli XPENDING inference_logs ingest

# inspect DB
docker compose exec postgres psql -U aichat -d aichat -c \
  "SELECT model, status, latency_ms, total_tokens, metadata->>'cost_usd' AS cost
   FROM inference_logs ORDER BY created_at DESC LIMIT 10;"

# wipe everything
docker compose down -v
```
