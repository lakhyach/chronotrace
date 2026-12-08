"""Export safe OpenAI Agents SDK trace metadata through a bounded background queue."""

from __future__ import annotations

import queue
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Union

from agents.tracing.processor_interface import TracingProcessor
from chronotrace import TraceWriter


@dataclass(frozen=True)
class ProcessorStats:
    events_written: int
    dropped_events: int


@dataclass(frozen=True)
class _Flush:
    completed: threading.Event


@dataclass(frozen=True)
class _Stop:
    dropped_events: int


class AgentsTraceProcessor(TracingProcessor):
    """Write agent trace structure to JSONL without exporting span payloads.

    The SDK invokes processor callbacks synchronously. Each callback therefore only
    builds a small metadata record and performs a nonblocking enqueue. A dedicated
    thread owns the file writer. Prompts, model inputs/outputs, tool arguments/results,
    span names, trace names, and SDK metadata are never read or serialized.

    Correlation identifiers are excluded by default because callers may supply custom
    IDs containing private data. Set ``include_identifiers=True`` only when the
    application guarantees its trace and span IDs are safe to persist.
    """

    def __init__(
        self,
        destination: Union[str, Path, BinaryIO],
        *,
        queue_capacity: int = 512,
        include_identifiers: bool = False,
    ) -> None:
        if isinstance(queue_capacity, bool) or not isinstance(queue_capacity, int) or queue_capacity <= 0:
            raise ValueError("queue_capacity must be a positive integer")
        if not isinstance(include_identifiers, bool):
            raise ValueError("include_identifiers must be a boolean")
        self._destination = destination
        self._capture_id = uuid.uuid4().hex
        self._include_identifiers = include_identifiers
        self._queue: queue.Queue[object] = queue.Queue(maxsize=queue_capacity)
        self._state_lock = threading.Lock()
        self._shutdown_lock = threading.Lock()
        self._closing = False
        self._dropped = 0
        self._events_written = 0
        self._writer_error: BaseException | None = None
        self._stats: ProcessorStats | None = None
        self._thread = threading.Thread(
            target=self._run_writer,
            name="chronotrace-openai-agents-writer",
            daemon=True,
        )
        self._thread.start()

    @property
    def dropped_events(self) -> int:
        with self._state_lock:
            return self._dropped

    @property
    def stats(self) -> ProcessorStats | None:
        return self._stats

    def on_trace_start(self, trace: object) -> None:
        fields: dict[str, object] = {}
        if self._include_identifiers:
            trace_id = self._safe_identifier(getattr(trace, "trace_id", None))
            if trace_id is not None:
                fields["trace_id"] = trace_id
        self._emit("chronotrace.openai_agents.trace.started", fields)

    def on_trace_end(self, trace: object) -> None:
        fields: dict[str, object] = {}
        if self._include_identifiers:
            trace_id = self._safe_identifier(getattr(trace, "trace_id", None))
            if trace_id is not None:
                fields["trace_id"] = trace_id
        self._emit("chronotrace.openai_agents.trace.completed", fields)

    def on_span_start(self, span: object) -> None:
        fields = self._span_fields(span)
        self._emit("chronotrace.openai_agents.span.started", fields)

    def on_span_end(self, span: object) -> None:
        fields = self._span_fields(span)
        self._emit("chronotrace.openai_agents.span.completed", fields)

    def shutdown(self) -> None:
        """Drain and close the output. A sink error is raised to the shutdown caller."""
        with self._shutdown_lock:
            if self._stats is not None:
                self._raise_writer_error()
                return
            with self._state_lock:
                self._closing = True
                dropped = self._dropped
            self._queue.put(_Stop(dropped))
            self._thread.join()
            self._raise_writer_error()

    def force_flush(self) -> None:
        """Wait until all previously accepted events are flushed to the sink."""
        with self._shutdown_lock:
            with self._state_lock:
                if self._closing:
                    raise RuntimeError("trace processor is shutting down")
            completed = threading.Event()
            self._queue.put(_Flush(completed))
            completed.wait()
            self._raise_writer_error()

    @staticmethod
    def _safe_identifier(value: object) -> str | None:
        if isinstance(value, str) and 1 <= len(value) <= 128:
            return value
        return None

    def _span_fields(self, span: object) -> dict[str, object]:
        fields: dict[str, object] = {}
        span_data = getattr(span, "span_data", None)
        span_type = getattr(span_data, "type", None)
        if isinstance(span_type, str) and span_type:
            fields["span_type"] = span_type[:128]
        if self._include_identifiers:
            for key in ("trace_id", "span_id", "parent_id"):
                value = self._safe_identifier(getattr(span, key, None))
                if value is not None:
                    fields[key] = value
        for key in ("started_at", "ended_at"):
            value = getattr(span, key, None)
            if isinstance(value, str):
                fields[key] = value[:64]
            elif hasattr(value, "isoformat"):
                fields[key] = value.isoformat()[:64]
        return fields

    def _emit(self, event_type: str, fields: dict[str, object]) -> None:
        data = {"capture_id": self._capture_id, "source": "openai-agents", **fields}
        with self._state_lock:
            if self._closing:
                return
            try:
                self._queue.put_nowait((event_type, data))
            except queue.Full:
                self._dropped += 1

    def _run_writer(self) -> None:
        writer: TraceWriter | None = None
        try:
            writer = TraceWriter(self._destination, unified=False)
            while True:
                item = self._queue.get()
                try:
                    if isinstance(item, _Stop):
                        self._finish_writer(writer, item.dropped_events)
                        return
                    if isinstance(item, _Flush):
                        writer.flush()
                        item.completed.set()
                        continue
                    event_type, data = item  # type: ignore[misc]
                    writer.record(event_type, data)
                    self._events_written += 1
                finally:
                    self._queue.task_done()
        except BaseException as error:
            self._writer_error = error
            self._drain_after_error()
        finally:
            if writer is not None:
                try:
                    writer.close()
                except BaseException as error:
                    if self._writer_error is None:
                        self._writer_error = error

    def _finish_writer(self, writer: TraceWriter, dropped_events: int) -> None:
        if dropped_events:
            writer.record(
                "chronotrace.capture.truncated",
                {
                    "capture_id": self._capture_id,
                    "source": "openai-agents",
                    "dropped_count": dropped_events,
                    "reason": "queue_full",
                },
            )
        writer.record(
            "chronotrace.capture.closed",
            {
                "capture_id": self._capture_id,
                "source": "openai-agents",
                "complete": dropped_events == 0,
            },
        )
        writer.close()
        self._stats = ProcessorStats(self._events_written, dropped_events)

    def _drain_after_error(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if isinstance(item, _Flush):
                    item.completed.set()
                elif isinstance(item, _Stop):
                    self._stats = ProcessorStats(self._events_written, self._dropped)
                    return
            finally:
                self._queue.task_done()

    def _raise_writer_error(self) -> None:
        if self._writer_error is not None:
            raise OSError("OpenAI Agents trace export failed") from self._writer_error


__all__ = ["AgentsTraceProcessor", "ProcessorStats"]
