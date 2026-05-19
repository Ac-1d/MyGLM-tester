import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";

import { getRepoRoot } from "../../../lib/repoPaths";

export const runtime = "nodejs";

type GenerateTasksRequest = {
  app_id: string;
  num_tasks?: number;
  base_url?: string;
  model?: string;
  api_key?: string;
};

function findPython(root: string) {
  const fromEnv = process.env.PHONE_AGENT_PYTHON;
  if (fromEnv) return fromEnv;

  // Check common venv paths (both Unix and Windows)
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

export async function POST(req: Request) {
  let body: GenerateTasksRequest;
  try {
    body = (await req.json()) as GenerateTasksRequest;
  } catch {
    return new Response("Invalid JSON", { status: 400 });
  }

  const app_id = (body.app_id ?? "").trim();
  if (!app_id) {
    return new Response("Missing app_id", { status: 400 });
  }

  const root = getRepoRoot();
  const python = findPython(root);
  const script = path.join(root, "scripts", "web_generate_tasks.py");

  const args = [
    script,
    "--app-id",
    app_id,
    "--num-tasks",
    String(body.num_tasks ?? 5),
  ];

  if (body.base_url) {
    args.push("--base-url", body.base_url);
  }
  if (body.model) {
    args.push("--model", body.model);
  }
  if (body.api_key) {
    args.push("--api-key", body.api_key);
  }

  return new Promise<Response>((resolve) => {
    const child = spawn(python, args, {
      cwd: root,
      env: {
        ...process.env,
        PYTHONUNBUFFERED: "1",
        PYTHONIOENCODING: "utf-8",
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
            JSON.stringify({ error: stderr || "Generation failed", code }),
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
      } catch (err) {
        resolve(
          new Response(
            JSON.stringify({
              error: "Invalid JSON response from script",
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
        new Response(JSON.stringify({ error: err.message }), {
          status: 500,
          headers: { "content-type": "application/json" },
        }),
      );
    });
  });
}
