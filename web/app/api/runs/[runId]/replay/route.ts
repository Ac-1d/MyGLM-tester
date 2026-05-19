import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";

import { getRepoRoot, getRunsRoot } from "../../../../../lib/repoPaths";

export const runtime = "nodejs";

type ReplayRequest = {
  hapray_dir: string;
  testcase: string;
  memory?: boolean;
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

  let body: ReplayRequest;
  try {
    body = (await req.json()) as ReplayRequest;
  } catch {
    return new Response("Invalid JSON", { status: 400 });
  }

  if (!body.hapray_dir || !body.testcase) {
    return new Response(
      JSON.stringify({ error: "hapray_dir and testcase are required" }),
      { status: 400, headers: { "content-type": "application/json" } },
    );
  }

  const repoRoot = getRepoRoot();
  const runsRoot = getRunsRoot();
  const python = findPython(repoRoot);
  const script = path.join(repoRoot, "scripts", "hapray_replay.py");
  const runDir = path.join(runsRoot, runId);

  const args = [
    script,
    "--run-dir",
    runDir,
    "--hapray-dir",
    body.hapray_dir,
    "--testcase",
    body.testcase,
  ];
  if (body.memory) {
    args.push("--memory");
  }

  // Return a ReadableStream that forwards NDJSON lines from the subprocess
  const stream = new ReadableStream({
    async start(controller) {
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

      child.stdout.on("data", (chunk) => {
        try {
          controller.enqueue(new TextEncoder().encode(chunk.toString("utf-8")));
        } catch {
          // controller may be closed
        }
      });

      child.stderr.on("data", (chunk) => {
        try {
          const line = chunk.toString("utf-8").trim();
          if (line) {
            controller.enqueue(
              new TextEncoder().encode(JSON.stringify({ type: "stderr", message: line }) + "\n"),
            );
          }
        } catch {
          // controller may be closed
        }
      });

      child.on("close", () => {
        try {
          controller.close();
        } catch {
          // already closed
        }
      });

      child.on("error", (err) => {
        try {
          controller.enqueue(
            new TextEncoder().encode(JSON.stringify({ type: "error", message: err.message }) + "\n"),
          );
          controller.close();
        } catch {
          // already closed
        }
      });
    },
  });

  return new Response(stream, {
    headers: {
      "Content-Type": "application/x-ndjson; charset=utf-8",
      "Transfer-Encoding": "chunked",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
