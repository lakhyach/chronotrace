import { TraceWriter } from "../../sdks/typescript/src/index.js";

async function main(): Promise<void> {
  const trace = await TraceWriter.open("agent.jsonl");
  await trace.record("session.init", { sourceEngine: "chronotrace-example" });
  await trace.record("user.message", { content: "Check the weather in Paris." }, { id: "user-1" });
  await trace.record("assistant.message", { content: "The example trace is ready to inspect." }, { id: "assistant-1" });
  await trace.close();
  console.log("wrote agent.jsonl");
}

void main();
