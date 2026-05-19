# 分析脚本（analysis/）

本目录用于对批量测试产物（`docs/deploy/web_runs/<batch_ts>/...`）做离线统计分析，并输出表格/图片/报告。

## 快速开始

以你本次批量目录为例：

```bash
source .venv/bin/activate
python analysis/analyze_batch_image_size.py \
  --batch-dir docs/deploy/web_runs/20260104_131345 \
  --out-dir analysis/20260104_131345 \
  --export-samples 30
```

输出：

- `analysis/20260104_131345/report.md`
- `analysis/20260104_131345/data/*.csv` / `*.json`
- `analysis/20260104_131345/plots/*.png`
- `analysis/20260104_131345/samples/index.md`（可选，截图样例）

## AI 场景/区域/组件分析（可选）

在完成上面的统计分析后（已生成 `data/unique_issues.json`，包含截图 + 单个 issue + step_thinking），可用多模态模型对每个 issue 做 task/scene/region/component 归类，再汇总生成报告：

```bash
source .venv/bin/activate
python analysis/ai_scene_analyze.py \
  --analysis-dir analysis/20260104_131345 \
  --out-dir analysis/20260104_131345/ai_scene_qwen \
  --base-url http://211.71.15.50:8103/v1/ \
  --model Qwen/Qwen3-VL-8B-Instruct \
  --max-issues-per-app 20 \
  --workers 6
```

产物：

- `analysis/20260104_131345/ai_scene_qwen/report.md`
- `analysis/20260104_131345/ai_scene_qwen/data/issues_labeled.csv`
- `analysis/20260104_131345/ai_scene_qwen/raw/<bundle>/*.txt|.json`（模型原始输出与解析结果，便于回溯）

## Web 人工验收（可选）

在生成 `analysis/<batch>/ai_scene_qwen/` 后，可用 Next.js 页面查看“标注截图 + 输入信息（节选）+ AI 打标”：

```bash
cd web
npm ci
npm run dev
```

打开：

- `http://localhost:3000/analysis`

提示：`ai_scene_analyze.py` 运行过程中会持续写入 `ai_scene_qwen/raw/<bundle>/*.json` 缓存，Web 页面也会自动从 `raw/` 中读取已完成的部分，方便边跑边验收。

如需自定义分析目录：

- `AUTOGLM_ANALYSIS_ROOT=analysis npm run dev`
