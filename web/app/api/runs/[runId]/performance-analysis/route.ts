import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";

import { getRepoRoot, getRunsRoot } from "../../../../../lib/repoPaths";

export const runtime = "nodejs";

type AnalysisRequest = {
  report_path: string;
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

function parseJsonOrNull(text: string) {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

export async function POST(
  req: Request,
  { params }: { params: { runId: string } },
) {
  const runId = params.runId;
  if (!runId) return new Response("Missing runId", { status: 400 });

  let body: AnalysisRequest;
  try {
    body = (await req.json()) as AnalysisRequest;
  } catch {
    return new Response("Invalid JSON", { status: 400 });
  }

  if (!body.report_path) {
    return new Response(
      JSON.stringify({ success: false, error: "report_path is required" }),
      { status: 400, headers: { "content-type": "application/json" } },
    );
  }

  const repoRoot = getRepoRoot();
  const runsRoot = getRunsRoot();
  const runDir = path.join(runsRoot, runId);
  if (!existsSync(runDir)) {
    return new Response(
      JSON.stringify({ success: false, error: `Run not found: ${runId}` }),
      { status: 404, headers: { "content-type": "application/json" } },
    );
  }

  const python = findPython(repoRoot);
  const script = path.join(repoRoot, "scripts", "hapray_performance_analysis.py");
  const outputPath = path.join(runDir, "performance_issue_analysis.json");
  const args = [
    script,
    "--report-dir",
    body.report_path,
    "--output",
    outputPath,
  ];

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
      const parsed = parseJsonOrNull(stdout);
      if (code !== 0 || !parsed?.success) {
        resolve(
          new Response(
            JSON.stringify({
              success: false,
              error: parsed?.error || stderr || "Performance analysis failed",
              stdout,
              stderr,
            }),
            { status: 500, headers: { "content-type": "application/json" } },
          ),
        );
        return;
      }

      resolve(
        new Response(JSON.stringify(parsed), {
          headers: { "content-type": "application/json" },
        }),
      );
    });

    child.on("error", (err) => {
      resolve(
        new Response(
          JSON.stringify({ success: false, error: err.message }),
          { status: 500, headers: { "content-type": "application/json" } },
        ),
      );
    });
  });
}
