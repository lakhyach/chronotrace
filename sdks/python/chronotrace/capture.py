"""Opt-in, metadata-only operation capture for explicit Python boundaries."""

from __future__ import annotations

import asyncio
import queue
import threading
import time
import warnings
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator, BinaryIO, Iterator, Optional, Union

from . import TraceWriter

MAX_LABEL_BYTES = 256
MAX_CAPTURE_ID_BYTES = 128


class CaptureCloseError(OSError):
    """The capture sink could not be drained or flushed."""


class CaptureClosedError(RuntimeError):
    """An operation was started after the capture session began closing."""


@dataclass(frozen=True)
class CaptureStats:
    events_written: int
    dropped_events: int
    unmatched_operations: int


@dataclass(frozen=True)
class _Close:
    dropped_events: int


class CaptureWriter:
    """Capture explicit sync or async operation boundaries to bounded JSONL.

    Payloads and exception messages are never recorded. Queue overflow drops the newest
    event and is surfaced by a truncation marker and an incomplete close record.
    Call :meth:`close` after synchronous operations have finished. In async applications,
    await :meth:`aclose` so waiting for active operations does not block the event loop.
    """

    def __init__(
        self,
        destination: Union[str, Path, BinaryIO],
        *,
        capture_id: str,
        source: str,
        queue_capacity: int = 256,
    ) -> None:
        if not capture_id.strip() or len(capture_id.encode("utf-8")) > MAX_CAPTURE_ID_BYTES:
            raise ValueError("capture_id must be non-empty and at most 128 UTF-8 bytes")
        if not source.strip() or len(source.encode("utf-8")) > MAX_LABEL_BYTES:
            raise ValueError("source must be non-empty and at most 256 UTF-8 bytes")
        if (
            isinstance(queue_capacity, bool)
            or not isinstance(queue_capacity, int)
            or queue_capacity <= 0
        ):
            raise ValueError("queue_capacity must be a positive integer")

        self._destination = destination
        self._capture_id = capture_id
        self._source = source
        self._queue: queue.Queue[object] = queue.Queue(maxsize=queue_capacity)
        self._condition = threading.Condition()
        self._close_lock = threading.Lock()
        self._next_operation = 1
        self._active_operations = 0
        self._operation_depth: ContextVar[int] = ContextVar(
            f"chronotrace_operation_depth_{id(self)}", default=0
        )
        self._dropped_events = 0
        self._sequence = 0
        self._events_written = 0
        self._open_operations: set[str] = set()
        self._closing = False
        self._close_sent = False
        self._close_error: Optional[BaseException] = None
        self._stats: Optional[CaptureStats] = None
        self._writer_thread = threading.Thread(
            target=self._writer_loop,
            name="chronotrace-python-capture-writer",
            daemon=True,
        )
        self._writer_thread.start()
        self._enqueue(
            "chronotrace.capture.started",
            {"contract_version": 1},
        )

    @property
    def dropped_events(self) -> int:
        with self._condition:
            return self._dropped_events

    @property
    def close_error(self) -> BaseException | None:
        """Return a sink error observed while closing, if one occurred."""
        return self._close_error

    @contextmanager
    def operation(self, name: str) -> Iterator[None]:
        """Explicitly wrap a synchronous operation; its result and exception are untouched."""
        operation_id, depth_token = self._begin_operation(name)
        started_ns = time.perf_counter_ns()
        try:
            yield
        except BaseException:
            self._enqueue_terminal(operation_id, started_ns, failed=True)
            raise
        else:
            self._enqueue_terminal(operation_id, started_ns, failed=False)
        finally:
            self._finish_operation(depth_token)

    @asynccontextmanager
    async def async_operation(self, name: str) -> AsyncIterator[None]:
        """Explicitly wrap an async operation without blocking its event loop on sink I/O."""
        operation_id, depth_token = self._begin_operation(name)
        started_ns = time.perf_counter_ns()
        try:
            yield
        except BaseException:
            self._enqueue_terminal(operation_id, started_ns, failed=True)
            raise
        else:
            self._enqueue_terminal(operation_id, started_ns, failed=False)
        finally:
            self._finish_operation(depth_token)

    def close(self) -> CaptureStats:
        """Stop accepting operations, drain the bounded queue, and flush the JSONL sink."""
        if self._operation_depth.get() > 0:
            raise CaptureClosedError("cannot close capture from inside a wrapped operation")
        with self._close_lock:
            should_send_close = False
            with self._condition:
                if not self._closing:
                    self._closing = True
                    self._condition.wait_for(lambda: self._active_operations == 0)
                if not self._close_sent:
                    self._close_sent = True
                    dropped = self._dropped_events
                    should_send_close = True
                else:
                    dropped = 0

            if should_send_close:
                self._queue.put(_Close(dropped))
            self._writer_thread.join()
            if self._close_error is not None:
                raise CaptureCloseError(str(self._close_error)) from self._close_error
            assert self._stats is not None
            return self._stats

    async def aclose(self) -> CaptureStats:
        """Close without blocking an async event loop while operations or the sink drain."""
        if self._operation_depth.get() > 0:
            raise CaptureClosedError("cannot close capture from inside a wrapped operation")
        return await asyncio.to_thread(self.close)

    def __enter__(self) -> "CaptureWriter":
        return self

    def __exit__(self, exc_type: object, exc: Optional[BaseException], *_: object) -> bool:
        try:
            self.close()
        except CaptureCloseError as error:
            if exc is None:
                raise
            self._close_error = error
            warnings.warn(
                f"capture sink also failed while preserving the application exception: {error}",
                RuntimeWarning,
                stacklevel=2,
            )
        return False

    def _begin_operation(self, name: str) -> tuple[str, Token[int]]:
        if not name.strip():
            name = "unnamed-operation"
        else:
            try:
                if len(name.encode("utf-8")) > MAX_LABEL_BYTES:
                    name = "operation-label-omitted"
            except UnicodeEncodeError:
                name = "operation-label-omitted"
        with self._condition:
            if self._closing:
                raise CaptureClosedError("capture session is closing")
            self._active_operations += 1
            operation_id = f"op-{self._next_operation}"
            self._next_operation += 1
        depth_token = self._operation_depth.set(self._operation_depth.get() + 1)
        self._enqueue(
            "chronotrace.operation.started",
            {"operation_id": operation_id, "operation": name},
        )
        return operation_id, depth_token

    def _enqueue_terminal(self, operation_id: str, started_ns: int, *, failed: bool) -> None:
        event_type = (
            "chronotrace.operation.failed" if failed else "chronotrace.operation.completed"
        )
        data: dict[str, object] = {
            "operation_id": operation_id,
            "duration_ns": max(0, time.perf_counter_ns() - started_ns),
        }
        if failed:
            data["error"] = {"kind": "application_error"}
        self._enqueue(event_type, data)

    def _finish_operation(self, depth_token: Token[int]) -> None:
        self._operation_depth.reset(depth_token)
        with self._condition:
            self._active_operations -= 1
            self._condition.notify_all()

    def _enqueue(self, event_type: str, fields: dict[str, object]) -> None:
        data = {
            "capture_id": self._capture_id,
            "source": self._source,
            **fields,
        }
        try:
            self._queue.put_nowait((event_type, data))
        except queue.Full:
            with self._condition:
                self._dropped_events += 1

    def _writer_loop(self) -> None:
        writer: Optional[TraceWriter] = None
        writer_error: Optional[BaseException] = None
        try:
            writer = TraceWriter(self._destination, unified=False)
        except BaseException as error:
            writer_error = error

        while True:
            item = self._queue.get()
            try:
                if isinstance(item, _Close):
                    dropped = item.dropped_events
                    unmatched = len(self._open_operations)
                    if writer is not None and writer_error is None:
                        if dropped:
                            writer_error = self._write_event(
                                writer,
                                "chronotrace.capture.truncated",
                                {
                                    "capture_id": self._capture_id,
                                    "source": self._source,
                                    "dropped_count": dropped,
                                    "reason": "queue_full",
                                },
                            )
                        if writer_error is None:
                            writer_error = self._write_event(
                                writer,
                                "chronotrace.capture.closed",
                                {
                                    "capture_id": self._capture_id,
                                    "source": self._source,
                                    "complete": dropped == 0 and unmatched == 0,
                                    "incomplete_operation_count": unmatched,
                                },
                            )
                        if writer_error is None:
                            try:
                                writer.close()
                            except BaseException as error:
                                writer_error = error
                    elif writer is not None:
                        try:
                            writer.close()
                        except BaseException as error:
                            if writer_error is None:
                                writer_error = error
                    self._close_error = writer_error
                    self._stats = CaptureStats(
                        events_written=self._events_written,
                        dropped_events=dropped,
                        unmatched_operations=unmatched,
                    )
                    return

                if writer is not None and writer_error is None:
                    event_type, data = item  # type: ignore[misc]
                    writer_error = self._write_event(writer, event_type, data)
            finally:
                self._queue.task_done()

    def _write_event(
        self, writer: TraceWriter, event_type: str, data: dict[str, object]
    ) -> Optional[BaseException]:
        try:
            data["sequence"] = self._sequence
            writer.record(event_type, data)
        except BaseException as error:
            return error
        else:
            self._sequence += 1
            self._events_written += 1
            self._track_operation(event_type, data)
            return None

    def _track_operation(self, event_type: str, data: dict[str, object]) -> None:
        operation_id = data.get("operation_id")
        if not isinstance(operation_id, str):
            return
        if event_type == "chronotrace.operation.started":
            self._open_operations.add(operation_id)
        elif event_type in (
            "chronotrace.operation.completed",
            "chronotrace.operation.failed",
        ):
            self._open_operations.discard(operation_id)


__all__ = ["CaptureWriter", "CaptureStats", "CaptureCloseError", "CaptureClosedError"]
