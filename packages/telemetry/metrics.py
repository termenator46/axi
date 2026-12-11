import os
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.propagate import extract, inject
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter, Gauge, Histogram
from sqlalchemy import event as sql_event
from sqlalchemy.engine import Engine

LATENCY = Histogram("axi_stage_duration_seconds", "Elapsed time per workflow stage", ["stage"])


@lru_cache(maxsize=2)
def configure(service: str) -> None:
    if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        provider = TracerProvider(resource=Resource.create({"service.name": service}))
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(provider)


@contextmanager
def stage(name: str) -> Iterator[None]:
    with (
        trace.get_tracer("axi.graph").start_as_current_span(
            name, record_exception=False, set_status_on_exception=False
        ),
        LATENCY.labels(name).time(),
    ):
        yield


REQUESTS = Counter("axi_http_requests", "HTTP responses by status class", ["status_class"])
ERRORS = Counter("axi_workflow_errors", "Workflow failure or retry decisions", ["code"])
RETRIES = Counter("axi_workflow_retries", "Retried workflow attempts")
TOKENS = Counter("axi_model_tokens", "Observed provider tokens", ["provider", "direction"])
COST = Counter("axi_model_cost_usd", "Estimated cost where an explicit price exists", ["provider"])
QUEUE = Gauge("axi_queue_candidates", "Runnable jobs observed by the worker")
TOOL_TIME = Histogram("axi_tool_seconds", "Tool request latency", ["tool"])
MODEL_TIME = Histogram("axi_model_seconds", "Planner request latency", ["provider"])
POLICY = Counter("axi_policy_denials", "Blocked workflow actions", ["reason"])
RUN_TIME = Histogram("axi_workflow_seconds", "End-to-end duration at completion")


def carrier() -> dict[str, str]:
    fields: dict[str, str] = {}
    inject(fields)
    return {k: v for k, v in fields.items() if k == "traceparent"}


@contextmanager
def span(name: str, parent: dict[str, str] | None = None) -> Iterator[None]:
    with trace.get_tracer("axi").start_as_current_span(
        name,
        context=extract(parent) if parent else None,
        record_exception=False,
        set_status_on_exception=False,
    ):
        yield


def instrument_db(engine: Engine) -> None:
    if not os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return

    @sql_event.listens_for(engine, "before_cursor_execute")
    def before(
        conn: object, cursor: object, statement: str, parameters: object, ctx: Any, many: bool
    ) -> None:
        ctx.axi_span = trace.get_tracer("axi.sql").start_span("postgres.query")

    @sql_event.listens_for(engine, "after_cursor_execute")
    def after(
        conn: object, cursor: object, statement: str, parameters: object, ctx: Any, many: bool
    ) -> None:
        ctx.axi_span.end()

    @sql_event.listens_for(engine, "handle_error")
    def on_error(ctx: object) -> None:
        pending = getattr(getattr(ctx, "execution_context", None), "axi_span", None)
        if pending:
            pending.end()
