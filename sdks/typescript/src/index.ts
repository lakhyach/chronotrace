import { createWriteStream, type WriteStream } from "node:fs";
import { once } from "node:events";

export const MAX_EVENT_BYTES = 16 * 1024 * 1024;
export const UNIFIED_HEADER = {
  type: "session.format",
  data: { version: 1 },
  provenance: {
    component: "collector",
    phase: "conclusion",
    path: "usage/aw_session.jsonl",
    index: 0,
  },
} as const;

export class TraceWriter {
  private closed = false;
  private constructor(private readonly stream: WriteStream) {}

  static async open(path: string, options: { unified?: boolean } = {}): Promise<TraceWriter> {
    const stream = createWriteStream(path, { flags: "w" });
    await once(stream, "open");
    const writer = new TraceWriter(stream);
    if (options.unified ?? true) await writer.write(UNIFIED_HEADER);
    return writer;
  }

  async record(type: string, data: Record<string, unknown>, metadata: Record<string, unknown> = {}): Promise<void> {
    if (this.closed) throw new Error("trace writer is closed");
    if (!type.trim()) throw new Error("event type must be non-empty");
    if (data === null || typeof data !== "object" || Array.isArray(data)) throw new Error("event data must be an object");
    if ("type" in metadata || "data" in metadata) throw new Error("metadata cannot override the event envelope");
    await this.write({ type, ...metadata, data });
  }

  private async write(event: object): Promise<void> {
    const line = Buffer.from(`${JSON.stringify(event)}\n`, "utf8");
    if (line.byteLength > MAX_EVENT_BYTES) throw new Error(`event exceeds ${MAX_EVENT_BYTES} bytes`);
    if (!this.stream.write(line)) await once(this.stream, "drain");
  }

  async close(): Promise<void> {
    if (this.closed) return;
    this.closed = true;
    this.stream.end();
    await once(this.stream, "finish");
  }
}
