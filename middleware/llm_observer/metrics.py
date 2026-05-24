"""Prometheus metrics exposed by the middleware."""
from prometheus_client import Counter, Histogram, make_asgi_app

LATENCY = Histogram(
    "llm_latency_seconds",
    "End-to-end LLM call latency",
    ["model", "provider", "status"],
    buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60),
)

TTFT = Histogram(
    "llm_ttft_seconds",
    "Time to first token for streaming calls",
    ["model", "provider"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5),
)

TOKENS = Counter(
    "llm_tokens_total",
    "Tokens processed",
    ["model", "provider", "kind"],  # kind: prompt|completion
)

ERRORS = Counter(
    "llm_errors_total",
    "LLM errors by type",
    ["provider", "error_type"],
)

REQUESTS = Counter(
    "llm_requests_total",
    "LLM requests by status",
    ["model", "provider", "status"],
)

# Mount at /metrics in FastAPI: app.mount("/metrics", metrics_app)
metrics_app = make_asgi_app()
