import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";

import { getRepoRoot, getRunsRoot } from "../../../../../lib/repoPaths";

export const runtime = "nodejs";

type DedupRequest = {
  base_url?: string;
  model?: string;
  api_key?: string;
};

function findPython(root: string) {
  const fromEnv = process.env.PHONE_AGENT_PYTHON;
  if (fromEnv) return fromEnv;

  const candidates = [
    path.join(root, ".venv", "bin", "python"),
    path.join(root, ".venv", "Scripts", "python.exe"),
    path.join(root, "venv", "bin", "python"),
    path.join(root, "venv", "Scripts", "python.exe"),
  ];

  for (const candidate of candidates) {
    if (existsSync(candidate)) return candidate;
  }

  return "python3";
}

export async function POST(
  req: Request,
  { params }: { params: { runId: string } },
) {
  const runId = params.runId;
  if (!runId) return new Response("Missing runId", { status: 400 });

  let body: DedupRequest;
  try {
    body = (await req.json()) as DedupRequest;
  } catch {
    return new Response("Invalid JSON", { status: 400 });
  }

  const repoRoot = getRepoRoot();
  const runsRoot = getRunsRoot();
  const python = findPython(repoRoot);
  const script = path.join(repoRoot, "scripts", "path_dedup.py");

  const runDir = path.join(runsRoot, runId);

  if (!existsSync(runDir)) {
    return new Response(
      JSON.stringify({ success: false, error: `Run not found: ${runId}` }),
      { status: 404, headers: { "content-type": "application/json" } },
    );
  }

  const args = [script, "--run-dir", runDir];

  if (body.base_url) args.push("--base-url", body.base_url);
  if (body.model) args.push("--model", body.model);
  if (body.api_key) args.push("--api-key", body.api_key);

  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      const encoder = new TextEncoder();
      const decoder = new TextDecoder();
      let stderrBuffer = "";

      const child = spawn(python, args, {
        cwd: repoRoot,
        env: {
          ...process.env,
          PYTHONUNBUFFERED: "1",
          PYTHONIOENCODING: "utf-8",
          PYTHONPATH: repoRoot,
        },
        stdio: ["ignore", "pipe", "pipe"],
      });

      child.stdout.on("data", (chunk: Buffer) => {
        controller.enqueue(new Uint8Array(chunk));
      });

      child.stderr.on("data", (chunk: Buffer) => {
        stderrBuffer += decoder.decode(chunk, { stream: true });
        const lines = stderrBuffer.split("\n");
        stderrBuffer = lines.pop() ?? "";
        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) continue;
          try {
            const obj = JSON.parse(trimmed);
            controller.enqueue(encoder.encode(JSON.stringify(obj) + "\n"));
          } catch {
            // Forward non-JSON stderr as plain message
            controller.enqueue(
              encoder.encode(JSON.stringify({ type: "progress", message: trimmed }) + "\n"),
            );
          }
        }
      });

      child.on("close", () => {
        if (stderrBuffer.trim()) {
          try {
            const obj = JSON.parse(stderrBuffer.trim());
            controller.enqueue(encoder.encode(JSON.stringify(obj) + "\n"));
          } catch {
            controller.enqueue(
              encoder.encode(
                JSON.stringify({ type: "progress", message: stderrBuffer.trim() }) + "\n",
              ),
            );
          }
        }
        controller.close();
      });

      child.on("error", (err) => {
        controller.enqueue(
          encoder.encode(
            JSON.stringify({ type: "error", message: err.message }) + "\n",
          ),
        );
        controller.close();
      });
    },
  });

  return new Response(stream as unknown as BodyInit, {
    headers: {
      "content-type": "application/x-ndjson; charset=utf-8",
      "cache-control": "no-store",
    },
  });
}
