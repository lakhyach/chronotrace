import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chronotrace import TraceWriter, UNIFIED_HEADER  # noqa: E402


class TraceWriterTests(unittest.TestCase):
    def test_writes_spec_header_and_canonical_events(self):
        output = io.BytesIO()
        with TraceWriter(output) as writer:
            writer.record("user.message", {"content": "hello 雪"}, id="native-1")
        lines = output.getvalue().decode("utf-8").splitlines()
        self.assertEqual(json.loads(lines[0]), UNIFIED_HEADER)
        event = json.loads(lines[1])
        self.assertEqual(event, {"type": "user.message", "id": "native-1", "data": {"content": "hello 雪"}})
        self.assertNotIn("timestamp", event)

    def test_canonical_mode_and_validation(self):
        output = io.BytesIO()
        writer = TraceWriter(output, unified=False)
        writer.record("assistant.message", {"content": "ok"})
        with self.assertRaises(ValueError):
            writer.record("", {})
        writer.close()
        with self.assertRaises(ValueError):
            writer.record("user.message", {})
        self.assertEqual(len(output.getvalue().splitlines()), 1)

    def test_enforces_event_size_bound(self):
        writer = TraceWriter(io.BytesIO(), unified=False)
        with self.assertRaises(ValueError):
            writer.record("user.message", {"content": "x" * (16 * 1024 * 1024)})


if __name__ == "__main__":
    unittest.main()
