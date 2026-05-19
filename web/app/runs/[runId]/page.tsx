"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

type StepEvent = {
  type: "step";
  ts: string;
  index: number;
  status: "PASS" | "FAIL" | "NEEDS_MANUAL";
  current_app?: string;
  screenshot_base64?: string;
  screenshot_file?: string;
  annotated_screenshot_base64?: string;
  annotated_screenshot_file?: string;
  image_size_file?: string;
  image_issues_file?: string;
  hidumper_file?: string;
  image_size_seen_file?: string;
  image_size_analysis?: unknown;
  image_size_duration_s?: number;
  model_duration_s?: number;
  image_size_pending?: boolean;
  action?: unknown;
  thinking?: string;
  message?: string;
  finished?: boolean;
  duration_s?: number;
};

type ImageSizeEvent = {
  type: "image_size";
  ts: string;
  index: number;
  current_app?: string;
  image_size_analysis?: unknown;
  image_size_file?: string;
  image_issues_file?: string;
  annotated_screenshot_file?: string;
  hidumper_file?: string;
  image_size_seen_file?: string;
  image_size_duration_s?: number;
};

type EventUnion =
  | StepEvent
  | ImageSizeEvent
  | { type: "run"; run_id: string; ts?: string }
  | { type: "start"; meta: Record<string, unknown> }
  | { type: "done"; status: string; message: string; steps: number; ts?: string }
  | { type: "error"; message: string; ts?: string }
  | { type: "takeover"; message: string; ts?: string }
  | { type: "stderr"; message: string; ts?: string };

function prettyJson(obj: unknown) {
  return JSON.stringify(obj, null, 2);
}

function toStringSafe(v: unknown) {
  if (v === null || v === undefined) return "";
  return String(v);
}

function parseIso(s: string) {
  const t = Date.parse(s);
  return Number.isFinite(t) ? t : null;
}

function fmtDurationMs(ms: number) {
  if (!Number.isFinite(ms) || ms < 0) return "—";
  const sec = Math.round(ms / 1000);
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  if (h > 0) return `${h}h ${m}m ${s}s`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
}

function shortText(s: string, max = 64) {
  const t = s.replace(/\s+/g, " ").trim();
  if (t.length <= max) return t;
  return t.slice(0, max - 1) + "…";
}

function extractHaprayTestcase(script: string) {
  const match = script.match(/class\s+(PerfLoad_autoglm_\w+)/);
  return match?.[1] ?? "";
}

function badgeStyle(status: StepEvent["status"]): React.CSSProperties {
  const bg =
    status === "PASS"
      ? "rgba(34,197,94,0.18)"
      : status === "FAIL"
        ? "rgba(239,68,68,0.18)"
        : "rgba(234,179,8,0.18)";
  const border =
    status === "PASS"
      ? "rgba(34,197,94,0.4)"
      : status === "FAIL"
        ? "rgba(239,68,68,0.4)"
        : "rgba(234,179,8,0.4)";
  return {
    fontSize: 12,
    padding: "2px 8px",
    borderRadius: 999,
    background: bg,
    border: `1px solid ${border}`,
    color: "var(--text)",
  };
}

function statusPillClass(s: string) {
  if (s === "PASS") return "pill pillPass";
  if (s === "FAIL") return "pill pillFail";
  if (s === "NEEDS_MANUAL") return "pill pillManual";
  return "pill";
}

function stepPrefix(index: number) {
  return `step-${String(index).padStart(4, "0")}`;
}

function issuesCountFromAnalysis(analysis: unknown): number | null {
  if (!analysis || typeof analysis !== "object") return null;
  const a = analysis as any;
  if (typeof a.issues_count === "number") return a.issues_count;
  if (Array.isArray(a.issues)) return a.issues.length;
  return null;
}

function stepHasIssues(step: StepEvent): boolean {
  const n = issuesCountFromAnalysis(step.image_size_analysis);
  return (n ?? 0) > 0;
}

export default function RunDetailPage({ params }: { params: { runId: string } }) {
  const router = useRouter();
  const routeRunId = params.runId;
  const searchParams = useSearchParams();
  const isNewRun = routeRunId === "new";

  const abortRef = useRef<AbortController | null>(null);
  const pollRef = useRef<number | null>(null);
  const statusRef = useRef<string>("");
  const [running, setRunning] = useState(false);
  const [status, setStatus] = useState<string>("");
  const [effectiveRunId, setEffectiveRunId] = useState<string>(isNewRun ? "" : routeRunId);

  const [loading, setLoading] = useState(!isNewRun);
  const [error, setError] = useState<string>("");
  const [meta, setMeta] = useState<Record<string, unknown> | null>(null);
  const [events, setEvents] = useState<EventUnion[]>([]);
  const [showRawMeta, setShowRawMeta] = useState(false);
  const [selectedIndex, setSelectedIndex] = useState<number>(0);
  const [showAnnotated, setShowAnnotated] = useState(true);
  const [annotatedLoadFailed, setAnnotatedLoadFailed] = useState(false);
  const [onlyIssueSteps, setOnlyIssueSteps] = useState(false);
  const [loadedImageSize, setLoadedImageSize] = useState<any | null>(null);
  const [loadedIssues, setLoadedIssues] = useState<any[] | null>(null);
  const [issuesError, setIssuesError] = useState<string>("");

  // Hapray script generation
  const [haprayLoading, setHaprayLoading] = useState(false);
  const [haprayScript, setHaprayScript] = useState<string>("");
  const [haprayError, setHaprayError] = useState<string>("");
  const [showHapray, setShowHapray] = useState(false);

  // Hapray replay
  const [replayLoading, setReplayLoading] = useState(false);
  const [replayLog, setReplayLog] = useState<string[]>([]);
  const [replayReport, setReplayReport] = useState<any | null>(null);
  const [replayError, setReplayError] = useState<string>("");
  const [showReplay, setShowReplay] = useState(false);
  const [haprayDir, setHaprayDir] = useState<string>(() => localStorage.getItem("autoglm.haprayDir") || "");
  const [haprayMemory, setHaprayMemory] = useState(true);
  const replayLogRef = useRef<HTMLPreElement>(null);

  // Performance issue analysis
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisResult, setAnalysisResult] = useState<any | null>(null);
  const [analysisError, setAnalysisError] = useState<string>("");
  const [showAnalysis, setShowAnalysis] = useState(false);

  // Path deduplication
  const [dedupLoading, setDedupLoading] = useState(false);
  const [dedupProgress, setDedupProgress] = useState<string>("");
  const [dedupResult, setDedupResult] = useState<{
    elapsed_s: number;
    success: boolean;
    original_steps: number[];
    optimized_steps: number[];
    removed_steps: number[];
    comparison_log: Array<{ step_a: number; step_b: number; same: boolean; ts: string; elapsed: string; verified?: boolean; verify_reason?: string }>;
    removed_count: number;
    original_count: number;
    optimized_count: number;
  } | null>(null);
  const [dedupError, setDedupError] = useState<string>("");
  const [showDedup, setShowDedup] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const steps = useMemo(() => {
    const stepByIndex = new Map<number, StepEvent>();
    const imageByIndex = new Map<number, ImageSizeEvent>();

    for (const e of events) {
      if (e.type === "step") stepByIndex.set((e as StepEvent).index, e as StepEvent);
      if (e.type === "image_size") imageByIndex.set((e as ImageSizeEvent).index, e as ImageSizeEvent);
    }

    const merged: StepEvent[] = [];
    for (const step of stepByIndex.values()) {
      const img = imageByIndex.get(step.index);
      if (!img) {
        merged.push(step);
        continue;
      }
      merged.push({
        ...step,
        current_app: step.current_app ?? img.current_app,
        image_size_file: step.image_size_file ?? img.image_size_file,
        image_issues_file: step.image_issues_file ?? img.image_issues_file,
        annotated_screenshot_file: step.annotated_screenshot_file ?? img.annotated_screenshot_file,
        hidumper_file: step.hidumper_file ?? img.hidumper_file,
        image_size_seen_file: step.image_size_seen_file ?? img.image_size_seen_file,
        image_size_analysis: step.image_size_analysis ?? img.image_size_analysis,
        image_size_duration_s: step.image_size_duration_s ?? img.image_size_duration_s,
        image_size_pending: false,
      });
    }

    merged.sort((a, b) => a.index - b.index);
    return merged;
  }, [events]);

  const issueStepsCount = useMemo(() => steps.filter(stepHasIssues).length, [steps]);

  const visibleSteps = useMemo(() => {
    return onlyIssueSteps ? steps.filter(stepHasIssues) : steps;
  }, [onlyIssueSteps, steps]);

  const selectedStep = useMemo(() => {
    if (!visibleSteps.length) return null;
    const idx = selectedIndex || visibleSteps[visibleSteps.length - 1]!.index;
    return visibleSteps.find((s) => s.index === idx) ?? visibleSteps[visibleSteps.length - 1]!;
  }, [visibleSteps, selectedIndex]);

  const liveConfig = useMemo(() => {
    const deviceId = searchParams.get("deviceId") ?? "";
    const task = searchParams.get("task") ?? "";
    const baseUrl = searchParams.get("baseUrl") ?? "https://open.bigmodel.cn/api/paas/v4";
    const model = searchParams.get("model") ?? "autoglm-phone";
    let apiKey = searchParams.get("apiKey") ?? "";
    if (!apiKey && typeof window !== "undefined") {
      try {
        apiKey = sessionStorage.getItem("autoglm.run.apiKey") ?? "";
      } catch {}
    }
    if (!apiKey) apiKey = "EMPTY";
    const maxStepsRaw = searchParams.get("maxSteps") ?? "20";
    const maxSteps = Math.max(1, Math.min(100, Number(maxStepsRaw) || 20));
    const delaySRaw = searchParams.get("delayS") ?? searchParams.get("delay") ?? "0";
    const delayS = Math.max(0, Math.min(60, Number(delaySRaw) || 0));
    const imageSizeAnalyzeRaw = (searchParams.get("imageSizeAnalyze") ?? "").trim().toLowerCase();
    const imageSizeAnalyze =
      imageSizeAnalyzeRaw === "0" ||
      imageSizeAnalyzeRaw === "false" ||
      imageSizeAnalyzeRaw === "off" ||
      imageSizeAnalyzeRaw === "no"
        ? false
        : true;
    const auto = searchParams.get("auto") === "1";
    return { deviceId, task, baseUrl, model, apiKey, maxSteps, delayS, imageSizeAnalyze, auto };
  }, [searchParams]);

  async function generateHaprayScript(optSteps?: number[], options?: { showPanel?: boolean }) {
    const rid = effectiveRunId || routeRunId;
    if (!rid || rid === "new") return null;

    setHaprayLoading(true);
    setHaprayError("");
    setHaprayScript("");
    if (options?.showPanel !== false) setShowHapray(true);

    try {
      const body: Record<string, unknown> = {};
      if (optSteps) body.steps = optSteps;
      const res = await fetch(`/api/runs/${encodeURIComponent(rid)}/hypium`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });

      const data = await res.json();
      console.log(data)
      if (data.success && data.script_content) {
        setHaprayScript(data.script_content);
        return data.script_content as string;
      } else {
        setHaprayError(data.error || "生成失败");
        return null;
      }
    } catch (err) {
      setHaprayError(String(err));
      return null;
    } finally {
      setHaprayLoading(false);
    }
  }

  async function openReplayPanel() {
    setShowReplay(true);
    if (haprayScript || haprayLoading) return;
    await generateHaprayScript(undefined, { showPanel: false });
  }

  async function startReplay(testcase: string) {
    if (!haprayDir) {
      setReplayError("请先配置 Hapray 目录");
      console.log("请先配置 Hapray 目录")
      return null;
    }
    localStorage.setItem("autoglm.haprayDir", haprayDir);

    const rid = effectiveRunId || routeRunId;
    if (!rid || rid === "new") return null;

    setReplayLoading(true);
    setReplayLog([]);
    setReplayReport(null);
    setReplayError("");
    setShowReplay(true);
    let completedReport: any | null = null;

    try {
      const res = await fetch(`/api/runs/${encodeURIComponent(rid)}/replay`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          hapray_dir: haprayDir,
          testcase: testcase,
          memory: haprayMemory,
        }),
      });

      if (!res.ok || !res.body) {
        setReplayError(`HTTP ${res.status}`);
        return null;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder("utf-8");

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        const text = decoder.decode(value, { stream: true });
        const lines = text.split("\n");
        for (const line of lines) {
          if (!line.trim()) continue;
          try {
            const obj = JSON.parse(line);
            if (obj.type === "stdout" || obj.type === "stderr") {
              setReplayLog((prev) => [...prev, `[${obj.type === "stderr" ? "ERR" : "OUT"}] ${obj.message}`]);
            } 
            else if (obj.type === "start"){
               setReplayLog((prev) => [...prev, `[START] ${obj.message}`]);
            }
            else if (obj.type === "done") {
              if (obj.success && obj.report) {
                completedReport = obj.report;
                setReplayReport(obj.report);
                setReplayLog((prev) => [...prev, `[DONE] Report: ${obj.report.report_path}`]);
              } else {
                setReplayError(obj.message || "执行失败");
                setReplayLog((prev) => [...prev, `[ERROR] ${obj.error || "执行失败"}`]);
              }
            } else if (obj.type === "error") {
              setReplayError(obj.message);
              setReplayLog((prev) => [...prev, `[ERROR] ${obj.message}`]);
            }
          } catch {
            setReplayLog((prev) => [...prev, line]);
          }
        }
      }
      return completedReport;
    } catch (err) {
      setReplayError(String(err));
      return null;
    } finally {
      setReplayLoading(false);
    }
  }

  async function analyzePerformanceIssues() {
    const rid = effectiveRunId || routeRunId;
    if (!rid || rid === "new") return;

    setShowAnalysis(true);
    setAnalysisLoading(true);
    setAnalysisError("");
    setAnalysisResult(null);

    try {
      let report = replayReport?.report_path ? replayReport : null;
      if (!report) {
        const script = haprayScript || await generateHaprayScript(undefined, { showPanel: false });
        if (!script) {
          setAnalysisError(haprayError || "生成 Hapray 脚本失败，无法继续分析");
          return;
        }

        const testcase = extractHaprayTestcase(script);
        if (!testcase) {
          setAnalysisError("无法从 Hapray 脚本中识别 testcase 名称");
          return;
        }

        report = await startReplay(testcase);
      }
      if (!report?.report_path) {
        setAnalysisError(replayError || "Hapray 重放未返回报告目录");
        return;
      }

      const res = await fetch(`/api/runs/${encodeURIComponent(rid)}/performance-analysis`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ report_path: report.report_path }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        setAnalysisError(data.error || `HTTP ${res.status}`);
        return;
      }
      setAnalysisResult(data.analysis);
    } catch (err) {
      setAnalysisError(String(err));
    } finally {
      setAnalysisLoading(false);
    }
  }

  async function dedupRun() {
    const rid = effectiveRunId || routeRunId;
    if (!rid || rid === "new") return;

    setDedupLoading(true);
    setDedupError("");
    setDedupProgress("");
    setDedupResult(null);
    setShowDedup(true);

    try {
      const res = await fetch(`/api/runs/${encodeURIComponent(rid)}/dedup`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          base_url: "https://aihubmix.com/v1",
          model: "qwen3.5-flash",
          // model:"qwen3-vl-flash",
          // base_url: "http://211.71.15.50:8100/v1/",
          // model:"autoglm-phone-9b",
          api_key: liveConfig.apiKey === "EMPTY" ? "" : liveConfig.apiKey,
        }),
      });

      const reader = res.body?.getReader();
      if (!reader) throw new Error("No response body");

      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";
        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) continue;
          try {
            const obj = JSON.parse(trimmed);
            console.log(obj)
            if (obj.type === "progress") {
              setDedupProgress(obj.message);
            } else if (obj.success !== undefined) {
              setDedupResult(obj);
            } else if (obj.type === "error") {
              setDedupError(obj.message);
            }
          } catch {}
        }
      }
    } catch (err) {
      setDedupError(String(err));
    } finally {
      setDedupLoading(false);
    }
  }

  async function startLiveRun() {
    if (!liveConfig.task.trim()) return;
    setError("");
    setMeta(null);
    setEvents([]);
    setSelectedIndex(0);
    setEffectiveRunId("");
    setStatus("RUNNING");
    setRunning(true);

    const abort = new AbortController();
    abortRef.current = abort;

    try {
      const res = await fetch("/api/run", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          deviceType: "hdc",
          deviceId: liveConfig.deviceId || undefined,
          task: liveConfig.task,
          baseUrl: liveConfig.baseUrl,
          model: liveConfig.model,
          apiKey: liveConfig.apiKey,
          maxSteps: liveConfig.maxSteps,
          delayS: liveConfig.delayS,
          imageSizeAnalyze: liveConfig.imageSizeAnalyze,
        }),
        signal: abort.signal,
      });

      if (!res.ok) throw new Error(await res.text());

      const reader = res.body?.getReader();
      if (!reader) throw new Error("No response body");

      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split("\n");
        buffer = parts.pop() ?? "";
        for (const line of parts) {
          const trimmed = line.trim();
          if (!trimmed) continue;
          try {
            const evt = JSON.parse(trimmed) as any;
            if (evt?.type === "run" && typeof evt.run_id === "string") {
              setEffectiveRunId(evt.run_id);
              setEvents((prev) => [...prev, evt as EventUnion]);
              try {
                window.history.replaceState({}, "", `/runs/${encodeURIComponent(evt.run_id)}`);
              } catch {}
              continue;
            }

            if (evt?.type === "done") {
              if (typeof evt.status === "string") setStatus(evt.status);
              setEvents((prev) => [...prev, evt as EventUnion]);
              continue;
            }

            if (evt?.type === "step") {
              setEvents((prev) => [...prev, evt as EventUnion]);
              continue;
            }

            if (evt?.type === "start" || evt?.type === "error" || evt?.type === "takeover" || evt?.type === "stderr") {
              setEvents((prev) => [...prev, evt as EventUnion]);
              continue;
            }
          } catch {
            // ignore malformed lines
          }
        }
      }
    } catch (e) {
      setStatus("FAIL");
      setEvents((prev) => [
        ...prev,
        { type: "error", message: e instanceof Error ? e.message : String(e) } as EventUnion,
      ]);
    } finally {
      setRunning(false);
      abortRef.current = null;
    }
  }

  function stopLiveRun() {
    abortRef.current?.abort();
    abortRef.current = null;
    setRunning(false);
    setStatus("ABORTED");
  }

  useEffect(() => {
    if (isNewRun) {
      if (liveConfig.auto) startLiveRun().catch(() => {});
      return;
    }

    let cancelled = false;

    async function fetchRun(isInitial: boolean) {
      if (isInitial) setLoading(true);
      setError("");
      setEffectiveRunId(routeRunId);

      try {
        const res = await fetch(`/api/runs/${encodeURIComponent(routeRunId)}`, { cache: "no-store" });
        if (!res.ok) throw new Error(await res.text());
        const data = (await res.json()) as {
          meta: Record<string, unknown>;
          events: EventUnion[];
          hapray_replay_report?: any | null;
        };
        if (cancelled) return;

        setMeta(data.meta);
        setEvents(data.events);
        if (data.hapray_replay_report?.report_path) {
          setReplayReport(data.hapray_replay_report);
        }
        if (typeof (data.meta as any).status === "string") setStatus(String((data.meta as any).status));
      } catch (e) {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (cancelled) return;
        if (isInitial) setLoading(false);
      }
    }

    fetchRun(true).catch(() => {});

    // Poll while RUNNING so history views update in real time.
    if (pollRef.current) window.clearInterval(pollRef.current);
    pollRef.current = window.setInterval(() => {
      if (document.hidden) return;
      if (statusRef.current && statusRef.current !== "RUNNING") return;
      fetchRun(false).catch(() => {});
    }, 2000);

    return () => {
      cancelled = true;
      if (pollRef.current) window.clearInterval(pollRef.current);
      pollRef.current = null;
    };
  }, [isNewRun, liveConfig.auto, routeRunId]);

  const metaView = useMemo(() => {
    if (!meta) return null;
    const task = toStringSafe(meta.task);
    const created = toStringSafe(meta.created_at);
    const ended = toStringSafe((meta as any).ended_at) || toStringSafe(meta.updated_at);
    const status = toStringSafe(meta.status);
    const lastMsg = toStringSafe((meta as any).last_step_message) || toStringSafe(meta.message);

    const t0 = created ? parseIso(created) : null;
    const t1 = ended ? parseIso(ended) : null;
    const duration = t0 !== null && t1 !== null ? fmtDurationMs(t1 - t0) : "—";

    return { task, created, ended, duration, status, lastMsg };
  }, [meta]);

  const screenshotSrc = selectedStep?.screenshot_base64
    ? `data:image/png;base64,${selectedStep.screenshot_base64}`
    : effectiveRunId && selectedStep?.screenshot_file
      ? `/api/runs/${encodeURIComponent(effectiveRunId)}/files/${encodeURIComponent(selectedStep.screenshot_file)}`
      : "";
  const annotatedScreenshotSrc = selectedStep?.annotated_screenshot_base64
    ? `data:image/png;base64,${selectedStep.annotated_screenshot_base64}`
    : effectiveRunId && selectedStep?.annotated_screenshot_file
      ? `/api/runs/${encodeURIComponent(effectiveRunId)}/files/${encodeURIComponent(selectedStep.annotated_screenshot_file)}`
      : "";
  const canShowAnnotated = Boolean(annotatedScreenshotSrc);
  const effectiveScreenshotSrc =
    showAnnotated && canShowAnnotated && !annotatedLoadFailed ? annotatedScreenshotSrc : screenshotSrc;
  const infoAction = prettyJson(selectedStep?.action ?? null);
  const infoMessage = (selectedStep?.message ?? "").trim() || "（空）";
  const infoThinking = (selectedStep?.thinking ?? "").trim() || "（空）";
  const infoImageSize = prettyJson(loadedImageSize ?? selectedStep?.image_size_analysis ?? null);
  const issuesToShow =
    loadedIssues ??
    (Array.isArray((loadedImageSize as any)?.issues) ? ((loadedImageSize as any).issues as any[]) : null) ??
    ((selectedStep?.image_size_analysis as any)?.issues ?? null);
  const resolvedIssuesFile =
    selectedStep?.image_issues_file ||
    (typeof (loadedImageSize as any)?.issues_file === "string" ? String((loadedImageSize as any).issues_file) : "") ||
    (typeof (selectedStep?.image_size_analysis as any)?.issues_file === "string"
      ? String((selectedStep?.image_size_analysis as any).issues_file)
      : "");

  useEffect(() => {
    setLoadedImageSize(null);
    setLoadedIssues(null);
    setIssuesError("");
    if (!selectedStep) return;

    const inlineAnalysis = selectedStep.image_size_analysis as any;
    if (inlineAnalysis && typeof inlineAnalysis === "object") {
      setLoadedImageSize(inlineAnalysis);
      if (Array.isArray(inlineAnalysis.issues)) setLoadedIssues(inlineAnalysis.issues);
    }

    if (!effectiveRunId) return;
    const runId = effectiveRunId;
    const controller = new AbortController();

    async function loadJsonFile(filename: string) {
      const res = await fetch(
        `/api/runs/${encodeURIComponent(runId)}/files/${encodeURIComponent(filename)}`,
        { signal: controller.signal, cache: "no-store" },
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return (await res.json()) as any;
    }

    (async () => {
      let imageSizeData: any | null = null;
      try {
        if (selectedStep.image_size_file) {
          imageSizeData = await loadJsonFile(selectedStep.image_size_file);
          setLoadedImageSize(imageSizeData);
        }
      } catch (e) {
        const msg = e instanceof Error ? e.message : String(e);
        setIssuesError((prev) => prev || `加载 image_size 失败: ${msg}`);
      }
      try {
        const candidates: string[] = [];
        if (selectedStep.image_issues_file) candidates.push(selectedStep.image_issues_file);
        const inlineIssuesFile =
          typeof (selectedStep.image_size_analysis as any)?.issues_file === "string"
            ? String((selectedStep.image_size_analysis as any).issues_file)
            : "";
        if (inlineIssuesFile) candidates.push(inlineIssuesFile);
        const issuesFileFromImageSize =
          typeof imageSizeData?.issues_file === "string" ? String(imageSizeData.issues_file) : "";
        if (issuesFileFromImageSize) candidates.push(issuesFileFromImageSize);
        if (selectedStep.index) candidates.push(`${stepPrefix(selectedStep.index)}.image_issues.json`);

        for (const filename of candidates) {
          try {
            const issues = await loadJsonFile(filename);
            if (Array.isArray(issues)) {
              setLoadedIssues(issues);
              break;
            }
          } catch {
            // try next candidate
          }
        }
      } catch (e) {
        const msg = e instanceof Error ? e.message : String(e);
        setIssuesError((prev) => prev || `加载 issues 失败: ${msg}`);
      }
    })().catch(() => {});

    return () => controller.abort();
  }, [effectiveRunId, selectedStep?.index, selectedStep?.image_size_file, selectedStep?.image_issues_file]);

  useEffect(() => {
    setAnnotatedLoadFailed(false);
    if (!canShowAnnotated) setShowAnnotated(false);
  }, [canShowAnnotated, selectedStep?.index]);

  const columnsHeight = "clamp(420px, 58vh, 680px)";

  useEffect(() => {
    statusRef.current = status;
    if (!isNewRun && status && status !== "RUNNING" && pollRef.current) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, [isNewRun, status]);

  // Auto-scroll replay log to bottom
  useEffect(() => {
    if (replayLogRef.current) {
      replayLogRef.current.scrollTop = replayLogRef.current.scrollHeight;
    }
  }, [replayLog]);

  // Redirect from /runs/new to /runs/[runId] after live run finishes
  useEffect(() => {
    if (!isNewRun || running || !effectiveRunId) return;
    router.replace(`/runs/${encodeURIComponent(effectiveRunId)}`);
  }, [isNewRun, running, effectiveRunId, router]);

  return (
    <main className="container">
      <header className="row">
        <div style={{ display: "grid", gap: 6 }}>
          <h1 style={{ margin: 0, fontSize: 20, fontWeight: 800 }}>{isNewRun ? "运行中" : "运行详情"}</h1>
          <div className="muted" style={{ fontSize: 12, fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" }}>
            {effectiveRunId || routeRunId}
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <Link href="/" className="btn" style={{ textDecoration: "none" }}>
            返回首页
          </Link>
          {isNewRun ? (
            !running ? (
              <button className="btn btnPrimary" onClick={() => startLiveRun().catch(() => {})} disabled={!liveConfig.task.trim()}>
                开始执行
              </button>
            ) : (
              <button className="btn" onClick={stopLiveRun}>
                停止
              </button>
            )
          ) : (
            <span className="muted" style={{ fontSize: 12 }}>
              {status === "RUNNING" ? "自动刷新中…" : ""}
            </span>
          )}
        </div>
      </header>

      {error ? (
        <section className="panel" style={{ marginTop: 18 }}>
          <div style={{ fontWeight: 800 }}>加载失败</div>
          <pre className="pre" style={{ marginTop: 10 }}>
            {error}
          </pre>
        </section>
      ) : null}

      {loading ? (
        <section className="panel" style={{ marginTop: 18 }}>
          <div className="muted">加载中…</div>
        </section>
      ) : null}

      {isNewRun ? (
        <section className="panel" style={{ marginTop: 18 }}>
          <div className="row">
            <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
              <div style={{ fontWeight: 900, fontSize: 16 }}>
                Run{" "}
                <span style={{ fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace", fontWeight: 900 }}>
                  {effectiveRunId || "pending"}
                </span>
              </div>
              <span className={statusPillClass(status || "RUNNING")}>{status || (running ? "RUNNING" : "READY")}</span>
            </div>
            <span className="muted" style={{ fontSize: 12 }}>
              {running ? "（实时更新）" : ""}
            </span>
          </div>
          <div style={{ marginTop: 12 }}>
            <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
              task
            </div>
            <pre className="pre" style={{ maxHeight: 220 }}>
              {liveConfig.task || "（空）"}
            </pre>
          </div>
        </section>
      ) : !loading && metaView ? (
        <section className="panel" style={{ marginTop: 18 }}>
          <div className="row">
            <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
              <div style={{ fontWeight: 900, fontSize: 16 }}>
                Run{" "}
                <span style={{ fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace", fontWeight: 900 }}>
                  {effectiveRunId || routeRunId}
                </span>
              </div>
              <span className={statusPillClass(metaView.status)}>{metaView.status || "—"}</span>
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn" onClick={() => setShowRawMeta((v) => !v)}>
                {showRawMeta ? "隐藏 meta.json" : "查看 meta.json"}
              </button>
              <button
                className="btn btnPrimary"
                disabled={haprayLoading}
                onClick={() => generateHaprayScript()}
              >
                {haprayLoading ? "生成中..." : "生成 Hapray 脚本"}
              </button>
              <button
                className="btn"
                disabled={replayLoading || haprayLoading || analysisLoading}
                onClick={() => openReplayPanel()}
              >
                {replayLoading ? "执行中..." : haprayLoading ? "生成脚本中..." : "Hapray 重放"}
              </button>
              <button
                className="btn"
                disabled={analysisLoading || replayLoading || haprayLoading}
                onClick={() => analyzePerformanceIssues()}
                style={{ borderColor: "rgba(34,197,94,0.45)" }}
              >
                {analysisLoading ? "分析中..." : "性能问题分析"}
              </button>
              <button
                className="btn"
                disabled={dedupLoading}
                onClick={() => dedupRun()}
                style={{ borderColor: "rgba(168,85,247,0.5)" }}
              >
                {dedupLoading ? "分析中..." : "路径去冗余"}
              </button>
            </div>
          </div>

          <div style={{ marginTop: 12, display: "grid", gap: 12 }}>
            <div className="metaStats">
              <div className="stat">
                <div className="statLabel">开始时间</div>
                <div className="statValue">{metaView.created || "—"}</div>
              </div>
              <div className="stat">
                <div className="statLabel">结束时间</div>
                <div className="statValue">{metaView.ended || "—"}</div>
              </div>
              <div className="stat">
                <div className="statLabel">时长</div>
                <div className="statValue">{metaView.duration}</div>
              </div>
            </div>

            <div className="grid-2">
              <div>
                <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                  task
                </div>
                <pre className="pre" style={{ maxHeight: 220 }}>
                  {metaView.task || "—"}
                </pre>
              </div>
              <div>
                <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                  <div className="muted" style={{ fontSize: 12 }}>
                    last_step_message
                  </div>
                </div>
                <pre className="pre" style={{ maxHeight: 220 }}>
                  {metaView.lastMsg || "—"}
                </pre>
              </div>
            </div>

            {showRawMeta ? (
              <pre className="pre" style={{ maxHeight: 360 }}>
                {prettyJson(meta)}
              </pre>
            ) : null}
          </div>
        </section>
      ) : null}

      {showHapray ? (
        <section className="panel" style={{ marginTop: 18 }}>
          <div className="row">
            <div style={{ fontWeight: 700, fontSize: 14 }}>Hapray 性能测试脚本</div>
            <button className="btn" onClick={() => setShowHapray(false)} style={{ fontSize: 12, padding: "4px 8px" }}>
              关闭
            </button>
          </div>
          <div style={{ marginTop: 12 }}>
            {haprayLoading && <div className="muted">正在生成脚本...</div>}
            {haprayError && (
              <pre className="pre" style={{ borderColor: "rgba(239,68,68,0.4)" }}>{haprayError}</pre>
            )}
            {haprayScript && !haprayLoading && (
              <pre
                className="pre"
                style={{
                  maxHeight: 500,
                  overflow: "auto",
                  fontSize: 12,
                  lineHeight: 1.6,
                  whiteSpace: "pre",
                }}
              >
                {haprayScript}
              </pre>
            )}
          </div>
        </section>
      ) : null}

      {showReplay ? (
        <section className="panel" style={{ marginTop: 18 }}>
          <div className="row">
            <div style={{ fontWeight: 700, fontSize: 14 }}>Hapray 重放</div>
            <button className="btn" onClick={() => setShowReplay(false)} style={{ fontSize: 12, padding: "4px 8px" }}>
              关闭
            </button>
          </div>

          <div style={{ display: "grid", gap: 8, marginTop: 12 }}>
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <label style={{ fontSize: 12, display: "flex", gap: 4, alignItems: "center" }}>
                Hapray 目录：
                <input
                  type="text"
                  value={haprayDir}
                  onChange={(e) => setHaprayDir(e.target.value)}
                  placeholder="C:\Users\...\hapray"
                  style={{ width: 320, fontSize: 12, padding: "4px 6px" }}
                />
              </label>
              <label style={{ fontSize: 12, display: "flex", gap: 4, alignItems: "center" }}>
                <input
                  type="checkbox"
                  checked={haprayMemory}
                  onChange={(e) => setHaprayMemory(e.target.checked)}
                />
                采集内存数据
              </label>
              <button
                className="btn btnPrimary"
                disabled={replayLoading || haprayLoading || !haprayScript}
                onClick={() => {
                  const testcase = extractHaprayTestcase(haprayScript);
                  if (testcase) startReplay(testcase);
                }}
              >
                {replayLoading ? "执行中..." : haprayLoading ? "生成脚本中..." : "开始重放"}
              </button>
              {haprayError && (
                <span style={{ fontSize: 12, color: "rgba(239,68,68,0.9)" }}>{haprayError}</span>
              )}
              {/* {replayError && (
                <span style={{ fontSize: 12, color: "rgba(239,68,68,0.9)" }}>{replayError}</span>
              )} */}
            </div>

            {replayLoading && (
              <div className="muted" style={{ fontSize: 12 }}>执行 Hapray 中，请稍候...</div>
            )}

            {replayLog.length > 0 && (
              <pre ref={replayLogRef} className="pre" style={{ fontSize: 11, maxHeight: 240, overflow: "auto", background: "rgba(0,0,0,0.25)" }}>
                {replayLog.join("\n")}
              </pre>
            )}

            {replayReport && (
              <div>
                <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>性能报告</div>
                {replayReport.test_info && (
                  <div className="metaStats" style={{ marginBottom: 8 }}>
                    <div className="stat">
                      <div className="statLabel">应用</div>
                      <div className="statValue">
                        {replayReport.test_info.app_name || "—"}
                        {replayReport.test_info.app_version ? ` v${replayReport.test_info.app_version}` : ""}
                      </div>
                    </div>
                    <div className="stat">
                      <div className="statLabel">设备</div>
                      <div className="statValue">
                        {replayReport.test_info.device?.model
                          || replayReport.test_info.device_name
                          || replayReport.test_info.device
                          || "—"}
                      </div>
                    </div>
                    <div className="stat">
                      <div className="statLabel">系统</div>
                      <div className="statValue">
                        {replayReport.test_info.device?.platform
                          || replayReport.test_info.platform
                          || "—"}
                      </div>
                    </div>
                  </div>
                )}
                {replayReport.summary && (
                  <div className="metaStats" style={{ marginBottom: 8 }}>
                    <div className="stat">
                      <div className="statLabel">总耗时</div>
                      <div className="statValue">{replayReport.summary.exec_info?.execute_time || "—"}</div>
                    </div>
                    <div className="stat">
                      <div className="statLabel">通过率</div>
                      <div className="statValue" style={{ color: "rgba(34,197,94,0.9)" }}>
                        {replayReport.summary.summary?.passed !== undefined
                          ? `${replayReport.summary.summary.passed}/${replayReport.summary.summary.tests} 通过`
                          : "—"}
                      </div>
                    </div>
                    <div className="stat">
                      <div className="statLabel">设备 SN</div>
                      <div className="statValue" style={{ fontSize: 11 }}>
                        {replayReport.summary.devices?.[0]?.sn || "—"}
                      </div>
                    </div>
                  </div>
                )}
                {replayReport.steps && replayReport.steps.length > 0 && (
                  <div>
                    <div className="muted" style={{ marginBottom: 4, fontSize: 12 }}>操作步骤</div>
                    <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse" }}>
                      <thead>
                        <tr style={{ borderBottom: "1px solid rgba(255,255,255,0.1)" }}>
                          <th style={{ textAlign: "left", padding: "4px 8px" }}>#</th>
                          <th style={{ textAlign: "left", padding: "4px 8px" }}>步骤</th>
                          <th style={{ textAlign: "left", padding: "4px 8px" }}>描述</th>
                        </tr>
                      </thead>
                      <tbody>
                        {replayReport.steps.map((s: any, i: number) => (
                          <tr key={i} style={{ borderBottom: "1px solid rgba(255,255,255,0.05)" }}>
                            <td style={{ padding: "4px 8px", color: "rgba(255,255,255,0.4)" }}>{i + 1}</td>
                            <td style={{ padding: "4px 8px" }}>{s.name || `step${i + 1}`}</td>
                            <td style={{ padding: "4px 8px", color: "rgba(255,255,255,0.6)" }}>{s.description || "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {replayReport.perf ? (
                  <div style={{ marginTop: 8, fontSize: 12 }}>
                    <div className="muted" style={{ marginBottom: 4 }}>CPU/FPS 数据</div>
                    <pre className="pre" style={{ fontSize: 11 }}>{prettyJson(replayReport.perf)}</pre>
                  </div>
                ) : (
                  !replayReport.steps?.length && (
                    <div className="muted" style={{ fontSize: 12 }}>暂无可用性能数据</div>
                  )
                )}
                {replayReport.memory_traces && replayReport.memory_traces.length > 0 && (
                  <div style={{ marginTop: 8 }}>
                    <div className="muted" style={{ marginBottom: 4, fontSize: 12 }}>内存 Trace（可导入 ArkAnalyzer 分析）</div>
                    <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse" }}>
                      <thead>
                        <tr style={{ borderBottom: "1px solid rgba(255,255,255,0.1)" }}>
                          <th style={{ textAlign: "left", padding: "4px 8px" }}>步骤</th>
                          <th style={{ textAlign: "right", padding: "4px 8px" }}>Trace 大小</th>
                        </tr>
                      </thead>
                      <tbody>
                        {replayReport.memory_traces.map((t: any, i: number) => (
                          <tr key={i} style={{ borderBottom: "1px solid rgba(255,255,255,0.05)" }}>
                            <td style={{ padding: "4px 8px" }}>{t.step}</td>
                            <td style={{ padding: "4px 8px", textAlign: "right", color: "rgba(255,255,255,0.6)" }}>
                              {t.size_bytes > 0 ? `${(t.size_bytes / 1024 / 1024).toFixed(1)} MB` : "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </div>
        </section>
      ) : null}

      {showAnalysis ? (
        <section className="panel" style={{ marginTop: 18 }}>
          <div className="row">
            <div style={{ fontWeight: 700, fontSize: 14 }}>性能问题分析结果</div>
            <button className="btn" onClick={() => setShowAnalysis(false)} style={{ fontSize: 12, padding: "4px 8px" }}>
              关闭
            </button>
          </div>

          <div style={{ marginTop: 12, display: "grid", gap: 10 }}>
            {analysisLoading && (
              <div className="muted" style={{ fontSize: 12 }}>正在执行 Hapray 重放并分析性能问题...</div>
            )}
            {analysisError && (
              <pre className="pre" style={{ borderColor: "rgba(239,68,68,0.4)" }}>{analysisError}</pre>
            )}
            {analysisResult && !analysisLoading && (
              <div style={{ display: "grid", gap: 10 }}>
                <div className="metaStats">
                  <div className="stat">
                    <div className="statLabel">诊断状态</div>
                    <div className="statValue">
                      {analysisResult.diagnosis?.status === "problem_detected" ? "发现问题" : "未发现问题"}
                    </div>
                  </div>
                  <div className="stat">
                    <div className="statLabel">命中问题</div>
                    <div className="statValue">{analysisResult.diagnosis?.problem_count ?? 0}</div>
                  </div>
                  <div className="stat">
                    <div className="statLabel">规则数量</div>
                    <div className="statValue">{analysisResult.rules_count ?? "—"}</div>
                  </div>
                </div>

                <pre className="pre" style={{ fontSize: 12 }}>
                  {analysisResult.diagnosis?.summary || "—"}
                </pre>

                {analysisResult.diagnosis?.matched_rules?.length > 0 && (
                  <div>
                    <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>命中规则</div>
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                      {analysisResult.diagnosis.matched_rules.map((rule: any) => (
                        <span key={rule.rule_id} className="pill" style={{ fontSize: 12 }}>
                          {rule.rule_id} · {rule.rule_name} · {rule.severity}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {analysisResult.hit_problems?.items?.length > 0 ? (
                  <div style={{ display: "grid", gap: 10 }}>
                    {analysisResult.hit_problems.items.map((problem: any) => (
                      <div
                        key={`${problem.rule_id}-${problem.index}`}
                        className="pre"
                        style={{ fontSize: 12, whiteSpace: "normal", display: "grid", gap: 8 }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                          <div style={{ fontWeight: 700 }}>
                            #{problem.index} {problem.rule_name || problem.rule_id}
                          </div>
                          <span className="muted">{problem.problem_type || "—"} · {problem.severity || "—"}</span>
                        </div>
                        <div className="muted">
                          步骤：{problem.target_step_name || problem.target_step_id || "—"}
                        </div>
                        {problem.key_evidence?.length > 0 && (
                          <table style={{ width: "100%", borderCollapse: "collapse" }}>
                            <thead>
                              <tr style={{ borderBottom: "1px solid rgba(255,255,255,0.1)" }}>
                                <th style={{ textAlign: "left", padding: "4px 6px" }}>指标</th>
                                <th style={{ textAlign: "left", padding: "4px 6px" }}>实际值</th>
                                <th style={{ textAlign: "left", padding: "4px 6px" }}>条件</th>
                                <th style={{ textAlign: "left", padding: "4px 6px" }}>说明</th>
                              </tr>
                            </thead>
                            <tbody>
                              {problem.key_evidence.map((item: any, i: number) => (
                                <tr key={i} style={{ borderBottom: "1px solid rgba(255,255,255,0.05)" }}>
                                  <td style={{ padding: "4px 6px" }}>{item.metric}</td>
                                  <td style={{ padding: "4px 6px" }}>{String(item.actual ?? "—")}</td>
                                  <td style={{ padding: "4px 6px" }}>{item.condition || "—"}</td>
                                  <td style={{ padding: "4px 6px", color: "rgba(255,255,255,0.65)" }}>{item.description || "—"}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        )}
                        {problem.suggestion && (
                          <div>
                            <span className="muted">建议：</span>
                            {problem.suggestion}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="muted" style={{ fontSize: 12 }}>未检出已知性能问题。</div>
                )}
              </div>
            )}
          </div>
        </section>
      ) : null}

      {showDedup ? (
        <section className="panel" style={{ marginTop: 18 }}>
          <div className="row">
            <div style={{ fontWeight: 700, fontSize: 14 }}>路径去冗余</div>
            <button className="btn" onClick={() => setShowDedup(false)} style={{ fontSize: 12, padding: "4px 8px" }}>
              关闭
            </button>
          </div>
          <div style={{ marginTop: 12 }}>
            {dedupLoading && (
              <div className="muted" style={{ fontSize: 12 }}>{dedupProgress || "正在分析..."}</div>
            )}
            {dedupError && (
              <pre className="pre" style={{ borderColor: "rgba(239,68,68,0.4)" }}>{dedupError}</pre>
            )}
            {dedupResult && !dedupLoading && (
              <div style={{ display: "grid", gap: 12 }}>
                <div className="metaStats">
                  <div className="stat">
                    <div className="statLabel">原始步骤数</div>
                    <div className="statValue">{dedupResult.original_count}</div>
                  </div>
                  <div className="stat">
                    <div className="statLabel">优化步骤数</div>
                    <div className="statValue" style={{ color: "rgba(34,197,94,0.9)" }}>{dedupResult.optimized_count}</div>
                  </div>
                  <div className="stat">
                    <div className="statLabel">去除步骤数</div>
                    <div className="statValue" style={{ color: "rgba(239,68,68,0.9)" }}>{dedupResult.removed_count}</div>
                  </div>
                  <div className="stat">
                    <div className="statLabel">步骤压缩率</div>
                    <div className="statValue" style={{ color: "rgba(168,85,247,0.9)" }}>
                      {dedupResult.original_count > 0
                        ? `${((dedupResult.removed_count / dedupResult.original_count) * 100).toFixed(1)}%`
                        : "0%"}
                    </div>
                  </div>
                </div>
                {dedupResult.removed_count > 0 && (
                  <div style={{ display: "flex", gap: 8 }}>
                    <button className="btn btnPrimary" onClick={() => generateHaprayScript()}>
                      生成 Hapray（原始）
                    </button>
                    <button
                      className="btn"
                      onClick={() => generateHaprayScript(dedupResult.optimized_steps)}
                    >
                      生成 Hapray（优化）
                    </button>
                  </div>
                )}
                <div>
                  <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                    去除的步骤
                  </div>
                  <pre className="pre" style={{ fontSize: 12 }}>
                    {dedupResult.removed_steps.length > 0
                      ? dedupResult.removed_steps.join(", ")
                      : "无冗余步骤"}
                  </pre>
                </div>
                {dedupResult.comparison_log.length > 0 && (
                  <div>
                    <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                      对比日志
                    </div>
                    <pre className="pre" style={{ fontSize: 12, maxHeight: 200, overflow: "auto" }}>
                      {dedupResult.comparison_log
                        .map(
                          (c) => {
                            const base = `[${c.ts}] step ${c.step_a} vs step ${c.step_b}: ${c.same ? "相同" : "不同"} (${c.elapsed})`;
                            if (c.same && c.verified !== undefined) {
                              return base + ` → 验证: ${c.verified ? "可删除" : "保留"}${c.verify_reason ? ` (${c.verify_reason})` : ""}`;
                            }
                            return base;
                          },
                        )
                        .join("\n").concat(`\n总执行时间：${dedupResult.elapsed_s}s`)
                        }

                    </pre>
                    
                  </div>
                )}
              </div>
            )}
          </div>
        </section>
      ) : null}

      {!loading ? (
        <section className="grid-run" style={{ marginTop: 12, alignItems: "start" }}>
          <div className="panel" style={{ height: columnsHeight, display: "flex", flexDirection: "column" }}>
            <div className="row">
              <div style={{ display: "grid", gap: 4 }}>
                <h2 style={{ margin: 0, fontSize: 16 }}>步骤</h2>
                <div className="muted" style={{ fontSize: 12 }}>
                  共 {steps.length} 步（issue {issueStepsCount}）
                </div>
              </div>
              <div className="muted" style={{ fontSize: 12 }}>
                {steps.length ? `#${steps[steps.length - 1]!.index}` : "—"}
              </div>
              <label className="muted" style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 12 }}>
                <input
                  type="checkbox"
                  checked={onlyIssueSteps}
                  onChange={(e) => setOnlyIssueSteps(e.target.checked)}
                />
                只显示 issue 步骤
              </label>
            </div>

            <div
              className="listBox"
              style={{
                marginTop: 12,
                flex: 1,
                minHeight: 0,
                display: "flex",
                flexDirection: "column",
              }}
            >
              <div className="listHeader">
                <span>steps</span>
                <span>{visibleSteps.length ? `#${visibleSteps[visibleSteps.length - 1]!.index}` : "—"}</span>
              </div>
              <div className="listBody" style={{ flex: 1, minHeight: 0, maxHeight: "none" }}>
                {visibleSteps.length === 0 ? (
                  <div className="muted" style={{ padding: 10, fontSize: 12 }}>
                    {onlyIssueSteps ? "暂无 issue 步骤。" : "未找到 step 事件。"}
                  </div>
                ) : (
                  visibleSteps.map((s) => (
                    <button
                      key={s.index}
                      className={`listItem ${selectedStep?.index === s.index ? "listItemActive" : ""}`}
                      onClick={() => setSelectedIndex(s.index)}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", gap: 10, alignItems: "center" }}>
                        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                          <strong>#{s.index}</strong>
                          <span style={badgeStyle(s.status)}>{s.status}</span>
                        </div>
                        <span className="muted" style={{ fontSize: 12 }}>
                          {typeof s.duration_s === "number" ? `${s.duration_s.toFixed(3)}s` : "—"}
                        </span>
                      </div>
                      <div className="muted" style={{ fontSize: 12 }}>
                        {shortText(s.message ?? "", 80) || "（无 message）"}
                      </div>
                    </button>
                  ))
                )}
              </div>
            </div>
          </div>

          <div className="panel" style={{ height: columnsHeight, display: "flex", flexDirection: "column" }}>
            <div className="row">
              <h2 style={{ margin: 0, fontSize: 16 }}>截图</h2>
              <span className="muted" style={{ fontSize: 12 }}>
                {selectedStep ? `Step ${selectedStep.index}` : "—"}
              </span>
              <label className="muted" style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 12 }}>
                <input
                  type="checkbox"
                  disabled={!canShowAnnotated}
                  checked={showAnnotated && canShowAnnotated}
                  onChange={(e) => {
                    setAnnotatedLoadFailed(false);
                    setShowAnnotated(e.target.checked);
                  }}
                />
                显示标注
              </label>
              {annotatedLoadFailed ? (
                <span className="muted" style={{ fontSize: 12 }}>
                  （标注图加载失败，已回退原图）
                </span>
              ) : null}
            </div>
            <div
              style={{
                marginTop: 12,
                flex: 1,
                minHeight: 0,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                overflow: "hidden",
              }}
            >
              {effectiveScreenshotSrc ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={effectiveScreenshotSrc}
                  alt="screenshot"
                  onError={() => {
                    if (showAnnotated && canShowAnnotated && !annotatedLoadFailed) setAnnotatedLoadFailed(true);
                  }}
                  style={{
                    maxWidth: "100%",
                    maxHeight: "100%",
                    width: "auto",
                    height: "auto",
                    objectFit: "contain",
                    borderRadius: 12,
                    border: "1px solid var(--border)",
                    display: "block",
                  }}
                />
              ) : (
                <div className="muted" style={{ fontSize: 12 }}>
                  （暂无截图）
                </div>
              )}
            </div>
          </div>

          <div className="panel" style={{ height: columnsHeight, display: "flex", flexDirection: "column" }}>
            <div className="row">
              <h2 style={{ margin: 0, fontSize: 16 }}>信息</h2>
              <span className="muted" style={{ fontSize: 12 }}>
                {selectedStep?.current_app ?? ""}
              </span>
            </div>
            <div
              style={{
                marginTop: 12,
                display: "grid",
                gap: 10,
                overflow: "auto",
                overscrollBehavior: "contain",
                flex: 1,
                minHeight: 0,
              }}
            >
              <div>
                <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                  动作
                </div>
                <pre className="pre">{infoAction}</pre>
              </div>
              <div>
                <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                  message
                </div>
                <pre className="pre">{infoMessage}</pre>
              </div>
              <div>
                <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                  thinking
                </div>
                <pre className="pre">{infoThinking}</pre>
              </div>
              <div>
                <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                  Image size misuse
                  {selectedStep?.image_size_duration_s !== undefined
                    ? `（hidumper: ${selectedStep.image_size_duration_s}s）`
                    : ""}
                  {selectedStep?.model_duration_s !== undefined ? `（model: ${selectedStep.model_duration_s}s）` : ""}
                </div>
                {issuesError ? (
                  <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                    {issuesError}
                  </div>
                ) : null}
                {effectiveRunId && selectedStep?.image_size_file ? (
                  <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                    <a
                      href={`/api/runs/${encodeURIComponent(effectiveRunId)}/files/${encodeURIComponent(selectedStep.image_size_file)}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      下载 image_size.json
                    </a>
                    {resolvedIssuesFile ? (
                      <>
                        {" · "}
                        <a
                          href={`/api/runs/${encodeURIComponent(effectiveRunId)}/files/${encodeURIComponent(resolvedIssuesFile)}`}
                          target="_blank"
                          rel="noreferrer"
                        >
                          下载 issues.json
                        </a>
                      </>
                    ) : null}
                    {" · "}
                    <a
                      href={`/api/runs/${encodeURIComponent(effectiveRunId)}/files/image_size_seen.json`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      下载 seen.json
                    </a>
                  </div>
                ) : null}
                {Array.isArray(issuesToShow) && issuesToShow.length ? (
                  <div style={{ overflowX: "auto" }}>
                    <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
                      <thead>
                        <tr>
                          <th style={{ textAlign: "left", padding: "6px 8px", borderBottom: "1px solid var(--border)" }}>
                            id
                          </th>
                          <th style={{ textAlign: "right", padding: "6px 8px", borderBottom: "1px solid var(--border)" }}>
                            ratio
                          </th>
                          <th style={{ textAlign: "right", padding: "6px 8px", borderBottom: "1px solid var(--border)" }}>
                            excess(MB)
                          </th>
                          <th style={{ textAlign: "left", padding: "6px 8px", borderBottom: "1px solid var(--border)" }}>
                            bounds
                          </th>
                          <th style={{ textAlign: "left", padding: "6px 8px", borderBottom: "1px solid var(--border)" }}>
                            source
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {issuesToShow.slice(0, 50).map((it: any, i: number) => (
                          <tr key={i}>
                            <td style={{ padding: "6px 8px", borderBottom: "1px solid var(--border)" }}>
                              {String(it?.node_id ?? it?.id ?? "")}
                            </td>
                            <td style={{ padding: "6px 8px", textAlign: "right", borderBottom: "1px solid var(--border)" }}>
                              {Number.isFinite(it?.ratio_x) ? it.ratio_x.toFixed(2) : ""}
                            </td>
                            <td style={{ padding: "6px 8px", textAlign: "right", borderBottom: "1px solid var(--border)" }}>
                              {Number.isFinite(it?.excess_mb) ? it.excess_mb.toFixed(2) : ""}
                            </td>
                            <td style={{ padding: "6px 8px", borderBottom: "1px solid var(--border)" }}>
                              {Array.isArray(it?.bounds_rect) ? JSON.stringify(it.bounds_rect) : ""}
                            </td>
                            <td style={{ padding: "6px 8px", borderBottom: "1px solid var(--border)" }}>
                              {String(it?.raw_bytes_source ?? "")}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {issuesToShow.length > 50 ? (
                      <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>
                        仅展示前 50 条（共 {issuesToShow.length} 条）
                      </div>
                    ) : null}
                  </div>
                ) : (
                  <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                    （无问题或未产出 issues）
                  </div>
                )}
                <pre className="pre">{infoImageSize}</pre>
              </div>
            </div>
          </div>
        </section>
      ) : null}
    </main>
  );
}
