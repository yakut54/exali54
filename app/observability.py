import time
from contextlib import asynccontextmanager

from prometheus_client import Counter, Gauge, Histogram

_WEBHOOK_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)
_EXTERNAL_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 30, 60)
_WORKER_BUCKETS = (0.01, 0.05, 0.1, 0.5, 1, 5, 15, 30, 60, 120, 300)

WEBHOOK_REQUESTS = Counter("exali54_webhook_requests_total", "Webhook HTTP requests", ["status"])
WEBHOOK_DURATION = Histogram("exali54_webhook_request_duration_seconds", "Webhook latency", ["status"], buckets=_WEBHOOK_BUCKETS)
WEBHOOK_RESULTS = Counter("exali54_webhook_results_total", "Webhook processing results", ["result"])
BOT_WEBHOOK_READY = Gauge("exali54_bot_webhook_ready", "Webhook registration readiness")
BOT_READY = Gauge("exali54_bot_ready", "Bot readiness")

WORKER_HEARTBEAT = Gauge("exali54_worker_heartbeat_timestamp_seconds", "Worker loop heartbeat", ["loop"])
WORKER_ITERATIONS = Counter("exali54_worker_iterations_total", "Worker loop iterations", ["loop", "outcome"])
WORKER_ITERATION_DURATION = Histogram(
    "exali54_worker_iteration_duration_seconds", "Worker iteration latency", ["loop", "outcome"], buckets=_WORKER_BUCKETS
)
INBOX_PROCESSED = Counter("exali54_inbox_updates_processed_total", "Processed inbox updates", ["outcome"])

PUBLICATION_ENQUEUE = Counter("exali54_publication_enqueue_total", "Publication enqueue results", ["kind", "result"])
PUBLICATION_ATTEMPTS = Counter("exali54_publication_attempts_total", "Publication attempts", ["kind", "outcome"])
PUBLICATION_LATENCY = Histogram(
    "exali54_publication_latency_seconds", "Enqueue to sent latency", ["kind"], buckets=(1, 2, 5, 10, 30, 60, 120, 300, 900, 3600, 21600)
)
OUTBOX_LEASE_EXPIRATIONS = Counter("exali54_outbox_lease_expirations_total", "Expired outbox leases")

MAX_API_REQUESTS = Counter("exali54_max_api_requests_total", "MAX API requests", ["operation", "status_code"])
MAX_API_DURATION = Histogram(
    "exali54_max_api_request_duration_seconds", "MAX API latency", ["operation", "status_code"], buckets=_EXTERNAL_BUCKETS
)
DEEPSEEK_REQUESTS = Counter("exali54_deepseek_requests_total", "DeepSeek requests", ["outcome"])
DEEPSEEK_DURATION = Histogram(
    "exali54_deepseek_request_duration_seconds", "DeepSeek latency", ["outcome"], buckets=_EXTERNAL_BUCKETS
)
DEEPSEEK_PARSE = Counter("exali54_deepseek_parse_total", "DeepSeek parse results", ["result"])
DISTANCE_REQUESTS = Counter("exali54_distance_provider_requests_total", "Distance provider requests", ["provider", "outcome"])
DISTANCE_DURATION = Histogram(
    "exali54_distance_provider_request_duration_seconds", "Distance provider latency", ["provider", "outcome"], buckets=_EXTERNAL_BUCKETS
)
DISTANCE_RESULTS = Counter("exali54_distance_results_total", "Distance results", ["result"])


class Observation:
    def __init__(self, default: str) -> None:
        self.value = default

    def set_status(self, status_code: int) -> None:
        self.value = str(status_code)

    def set_outcome(self, outcome: str) -> None:
        self.value = outcome


@asynccontextmanager
async def observe_max(operation: str):
    started = time.monotonic()
    observation = Observation("transport_error")
    try:
        yield observation
    finally:
        MAX_API_REQUESTS.labels(operation, observation.value).inc()
        MAX_API_DURATION.labels(operation, observation.value).observe(time.monotonic() - started)


@asynccontextmanager
async def observe_deepseek():
    started = time.monotonic()
    observation = Observation("transport_error")
    try:
        yield observation
    finally:
        DEEPSEEK_REQUESTS.labels(observation.value).inc()
        DEEPSEEK_DURATION.labels(observation.value).observe(time.monotonic() - started)


@asynccontextmanager
async def observe_distance(provider: str):
    started = time.monotonic()
    observation = Observation("transport_error")
    try:
        yield observation
    finally:
        DISTANCE_REQUESTS.labels(provider, observation.value).inc()
        DISTANCE_DURATION.labels(provider, observation.value).observe(time.monotonic() - started)
