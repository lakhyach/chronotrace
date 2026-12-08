# Live OpenAI Agents inventory workflow benchmark

**Run date:** 2026-12-08  
**Model:** `gpt-6-luna`  
**Runtime:** Python 3.12.13 on Windows 11 (`10.0.26300`), Intel Core(TM) 5 210H, 8 cores / 12 logical processors  
**Iterations:** five capture-off and five capture-on runs, alternated by pair  
**Queue capacity:** 256 events

The maintained [`inventory_workflow.py`](../../examples/openai_agents/inventory_workflow.py) agent calls a deterministic, in-memory inventory tool and uses the OpenAI provider for agent orchestration. Each workflow is run once with SDK tracing disabled and once with the ChronoTrace processor installed. The runner checks the expected answer; captured runs must include a function span, close completely, omit the prompt, and report zero dropped events.

Reproduce from the repository root after [installing the SDK and plugin](../../plugins/openai-agents-python/README.md#install-from-the-chronotrace-checkout):

```powershell
$env:OPENAI_API_KEY = "<your-key>"
python benchmarks/openai_agents_provider.py --iterations 5 --model gpt-6-luna --output benchmarks/results/openai-agents-inventory-live-2026-12-08.json
```

## Results

| Mode | Runs | Median latency | Observed range | Events per captured workflow | Trace bytes | Dropped events |
|---|---:|---:|---:|---:|---:|---:|
| Capture off | 5 | 4,286 ms | 2,500–16,035 ms | 0 | 0 | 0 |
| ChronoTrace processor | 5 | 2,924 ms | 2,471–9,657 ms | 16 | 3,560 | 0 |

All five captured traces had `complete: true` and exactly 16 lifecycle events. The raw, machine-readable measurements are in [`openai-agents-inventory-live-2026-12-08.json`](openai-agents-inventory-live-2026-12-08.json).

The lower median in the captured sample is **not evidence that capture improves latency**. The broad ranges show provider-side and network variance dwarfing this small local workflow; five pairs cannot isolate recorder overhead. These numbers must not be presented as a general performance result, and they do not justify a binary format or a queue-capacity change.

## Scope and next evidence

This is a live provider-backed SDK integration measurement using a maintained example application, but its inventory tool and dataset are synthetic. It does not measure a user production workflow, concurrent traffic, retries, persistence, payload capture, or a representative service. The provider-backed example check is complete; the roadmap's representative application workload gate remains open. A participating user or maintainer must select a real, privacy-reviewed application workflow before ChronoTrace can claim representative performance evidence.
