# Hapray Report Performance Analysis Design

## Goal

Add a homepage panel that can analyze an existing Hapray report directly. The user can either pick a report already produced by Hapray replay from historical AutoGLM runs, or paste a Hapray report directory path manually. The panel should run the existing rule-based performance analysis and show the detected performance problems on the homepage.

## Existing Context

The run detail page already supports Hapray replay and performance issue analysis:

- `web/app/runs/[runId]/page.tsx` can run Hapray replay, persist `hapray_replay_report.json`, and call `POST /api/runs/[runId]/performance-analysis`.
- `web/app/api/runs/[runId]/performance-analysis/route.ts` invokes `scripts/hapray_performance_analysis.py`.
- `scripts/hapray_performance_analysis.py` delegates to `scripts/hapray_detector.cli.run`.
- The detector output contains `diagnosis`, `hit_problems`, `matches_count`, `matches`, `rules_count`, and `features`.

Historical AutoGLM run directories live under `docs/deploy/web_runs/` by default. Some runs may contain `hapray_replay_report.json` with a `report_path` field.

## User Experience

Add a panel below the homepage history section titled `性能问题分析`.

The panel contains:

- A select control for historical Hapray reports.
- A text input for manually entering a Hapray report directory.
- A primary button labeled `分析 report`.
- A result area showing loading, error, empty, and completed states.

Selecting a historical report fills the manual path input with that report's `report_path`. The user can still edit or replace the path before analysis.

When analysis succeeds, the result area shows:

- Overall diagnosis: `发现问题` or `未发现问题`.
- Problem count.
- Rule count.
- Diagnosis summary.
- Matched rules, when present.
- Hit problem details: rule name, problem type, severity, target step, key evidence, and suggestion.

The visual style should match the existing homepage panels: compact controls, restrained dark UI, no nested decorative cards, and no new landing-style content.

## API Design

Add `GET /api/performance-reports`.

This endpoint scans the configured runs root and returns historical reports found in run directories.

Response shape:

```json
{
  "reports": [
    {
      "run_id": "20260518_093430_56fbc744",
      "report_path": "D:\\hapray\\reports\\20260518\\PerfLoad_demo",
      "task": "打开小红书...",
      "created_at": "2026-05-18T09:34:30",
      "app_name": "..."
    }
  ]
}
```

Only entries with a non-empty string `report_path` are included. Missing or malformed `hapray_replay_report.json` files are ignored. Results are sorted newest first using run metadata when available, otherwise filesystem modification time.

Add `POST /api/performance-analysis`.

Request shape:

```json
{
  "report_path": "D:\\hapray\\reports\\20260518\\PerfLoad_demo"
}
```

The endpoint invokes the existing `scripts/hapray_performance_analysis.py` script. Since the analysis is not tied to a single run, it writes output under `docs/deploy/performance_analysis/` with a timestamped filename. The response mirrors the existing run-scoped endpoint:

```json
{
  "success": true,
  "output_path": "...",
  "analysis": {}
}
```

Invalid JSON, missing `report_path`, missing script, or detector failures return structured JSON errors.

## Data Flow

1. Homepage mounts and calls `GET /api/performance-reports`.
2. The user selects a historical report or enters a path manually.
3. Homepage calls `POST /api/performance-analysis` with `report_path`.
4. API route spawns Python with `PYTHONPATH` set to the repository root.
5. Python writes the detector result JSON and prints a success envelope.
6. Homepage renders the returned `analysis` object.

## Error Handling

The homepage should show clear inline errors instead of alerts:

- No path entered: disable the analyze button or show a small validation message.
- No historical reports found: keep the manual path input usable.
- Report directory missing or detector failure: show the returned error text.
- Non-JSON subprocess output: show a generic analysis failure plus captured stdout/stderr where available.

The historical report list endpoint should degrade gracefully. A bad run directory must not break the entire list.

## Security And Path Handling

Manual paths are local server-side paths. This feature is intended for local development use, consistent with existing run and Hapray tooling.

The API should not delete, modify, or recursively enumerate arbitrary report contents outside the detector's normal read flow. It only passes the path to the existing analysis script and writes its own output under the repository deployment directory.

## Testing And Verification

Use test-first implementation where practical:

- Add a unit-style test for report discovery logic if it is extracted into a small helper.
- Keep the existing `tests/test_hapray_performance_analysis.py` passing.
- Run the focused Python tests for Hapray performance analysis and replay.
- Run frontend verification from `web/`, preferably `npm run lint` and `npm run build` if available.

Manual verification:

- Homepage loads with no historical reports and still permits manual path entry.
- Historical reports populate the select when `hapray_replay_report.json` exists.
- Selecting a report fills the path input.
- A valid report produces diagnosis and hit problem details.
- An invalid path produces an inline error.

## Out Of Scope

- Re-running Hapray from the homepage.
- Editing detector rules from the UI.
- Comparing multiple reports.
- Uploading report archives.
- AI-generated natural language explanations beyond the existing detector output.
