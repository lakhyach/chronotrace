"""Run an offline scripted OpenAI Agents workflow into a ChronoTrace JSONL file."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from agents import Agent, RunConfig, Runner, set_trace_processors
from agents.testing import ScriptedModel, assistant_message
from chronotrace_agents import AgentsTraceProcessor


async def main(destination: Path) -> None:
    processor = AgentsTraceProcessor(destination)
    set_trace_processors([processor])
    model = ScriptedModel([[assistant_message("The local trace is ready to inspect.")]])
    agent = Agent(name="ChronoTrace offline example", model=model)

    try:
        result = await Runner.run(
            agent,
            "Show me an offline trace example.",
            run_config=RunConfig(
                workflow_name="ChronoTrace offline example",
                tracing_disabled=False,
                trace_include_sensitive_data=False,
            ),
        )
        model.assert_complete()
        processor.force_flush()
        print(result.final_output)
    finally:
        processor.shutdown()

    assert processor.stats is not None
    print(
        f"Wrote {processor.stats.events_written} trace events to {destination} "
        f"({processor.stats.dropped_events} dropped)."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path("openai-agent.jsonl"))
    asyncio.run(main(parser.parse_args().output))
