import { existsSync } from "node:fs";
import path from "node:path";

export function getRepoRoot() {
  const cwd = process.cwd();
  // Support running `next` from either `web/` or repo root.
  const direct = path.join(cwd, "scripts", "web_run_task.py");
  if (existsSync(direct)) return cwd;
  const parent = path.resolve(cwd, "..");
  const viaParent = path.join(parent, "scripts", "web_run_task.py");
  if (existsSync(viaParent)) return parent;
  return cwd;
}

export function getRunsRoot() {
  const repoRoot = getRepoRoot();
  const override = (process.env.AUTOGLM_RUNS_ROOT ?? "").trim();
  if (override) {
    return path.isAbsolute(override) ? override : path.join(repoRoot, override);
  }
  return path.join(repoRoot, "docs", "deploy", "web_runs");
}

export function getAnalysisRoot() {
  const repoRoot = getRepoRoot();
  const override = (process.env.AUTOGLM_ANALYSIS_ROOT ?? "").trim();
  if (override) {
    return path.isAbsolute(override) ? override : path.join(repoRoot, override);
  }
  return path.join(repoRoot, "analysis");
}
