from chronotrace import TraceWriter

with TraceWriter("agent.jsonl") as trace:
    trace.record("session.init", {"sourceEngine": "chronotrace-example"})
    trace.record("user.message", {"content": "Check the weather in Paris."}, id="user-1")
    trace.record("assistant.message", {"content": "The example trace is ready to inspect."}, id="assistant-1")
print("wrote agent.jsonl")
