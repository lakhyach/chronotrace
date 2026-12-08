from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.request import urlopen

from chronotrace import CaptureWriter, TraceWriter

with TraceWriter("agent.jsonl") as trace:
    trace.record("session.init", {"sourceEngine": "chronotrace-example"})
    trace.record("user.message", {"content": "Check the weather in Paris."}, id="user-1")
    trace.record("assistant.message", {"content": "The example trace is ready to inspect."}, id="assistant-1")
print("wrote agent.jsonl")


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"fixture-ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        return


server = ThreadingHTTPServer(("127.0.0.1", 0), _HealthHandler)
server_thread = Thread(target=server.serve_forever, daemon=True)
server_thread.start()
try:
    capture = CaptureWriter(
        "capture.jsonl",
        capture_id="python-example-001",
        source="python-example",
    )
    with capture:
        with capture.operation("http.get"):
            with urlopen(f"http://127.0.0.1:{server.server_port}/health", timeout=3) as response:
                assert response.status == 200
                assert response.read() == b"fixture-ok"
finally:
    server.shutdown()
    server.server_close()
    server_thread.join(timeout=3)

print("wrote capture.jsonl; request and response bodies were not recorded")
