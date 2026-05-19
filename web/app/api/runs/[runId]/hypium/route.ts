import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";

import { getRepoRoot, getRunsRoot } from "../../../../../lib/repoPaths";

export const runtime = "nodejs";

type HypiumRequest = {
  output_dir?: string;
  screen_width?: number;
  screen_height?: number;
  steps?: number[];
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

  let body: HypiumRequest;
  try {
    body = (await req.json()) as HypiumRequest;
  } catch {
    return new Response("Invalid JSON", { status: 400 });
  }

  const repoRoot = getRepoRoot();
  const runsRoot = getRunsRoot();
  const python = findPython(repoRoot);
  const script = path.join(repoRoot, "scripts", "events_to_hypium.py");

  // Find run directory
  const runDir = path.join(runsRoot, runId);

  if (!existsSync(runDir)) {
    return new Response(
      JSON.stringify({ success: false, error: `Run not found: ${runId}` }),
      { status: 404, headers: { "content-type": "application/json" } },
    );
  }

  const args = [script, "--run-dir", runDir];

  if (body.output_dir) {
    args.push("--output-dir", body.output_dir);
  }
  if (body.screen_width) {
    args.push("--screen-width", String(body.screen_width));
  }
  if (body.screen_height) {
    args.push("--screen-height", String(body.screen_height));
  }
  if (body.steps?.length) {
    args.push("--steps", body.steps.join(","));
  }

  return new Promise<Response>((resolve) => {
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

    let stdout = "";
    let stderr = "";

    child.stdout.on("data", (chunk) => {
      stdout += chunk.toString("utf-8");
    });

    child.stderr.on("data", (chunk) => {
      stderr += chunk.toString("utf-8");
    });

    child.on("close", (code) => {
      if (code !== 0) {
        resolve(
          new Response(
            JSON.stringify({ error: stderr || "Script execution failed" ,
              stdout:stdout
            }),
            { status: 500, headers: { "content-type": "application/json" } },
          ),
        );
        return;
      }

      try {
        const result = JSON.parse(stdout);
        resolve(
          new Response(JSON.stringify(result), {
            headers: { "content-type": "application/json" },
          }),
        );
      } catch {
        resolve(
          new Response(
            JSON.stringify({
              success: false,
              error: "Invalid JSON from script",
              stdout,
              stderr,
            }),
            { status: 500, headers: { "content-type": "application/json" } },
          ),
        );
      }
    });

    child.on("error", (err) => {
      resolve(
        new Response(
          JSON.stringify({ error: err.message }),
          { status: 500, headers: { "content-type": "application/json" } },
        ),
      );
    });
  });
}
