# 测试路径去冗余实现计划

## Context

AutoGLM 执行测试任务后会生成一条操作路径（events.ndjson），其中可能存在冗余步骤——比如来回滑动后回到了相同页面。通过 LLM 对比步骤截图判断页面状态是否相同，可以将冗余路径删除，生成更精简的测试路径和 Hapray 脚本。

**去冗余规则：** 如果 step A 和 step C 页面状态相同，删除 A 到 C（含 A），保留 C 开始的后续路径。

## 实现步骤

### 1. 新建 `scripts/path_dedup.py` — 核心去冗余脚本

**命令行参数：**
- `--run-dir` (必须): run 目录路径
- `--base-url`: LLM API 地址
- `--model`: 模型名称
- `--api-key`: API Key

**算法（从后往前扫描）：**
1. 从 events.ndjson 提取所有 step 事件
2. 从最后一个 step 开始，向前扫描所有更早的 step
3. 将两个 step 的截图发给 LLM（多模态），问"是否相同页面"
4. 如果相同，标记当前 step 及之前的所有未标记 step 为待删除，然后从匹配到的 step 的前一个继续扫描
5. 第一个 step（通常是 Launch）永远不删除
6. 剩余未标记的 step 组成优化后路径

**LLM 调用：**
- 使用 OpenAI 兼容 API，发送两张截图（base64）
- Prompt 要求只回答 "same" 或 "different"
- `temperature=0, max_tokens=10`
- 流式输出进度到 stderr（供 API 转发给前端）

**输出（stdout JSON）：**
```json
{
  "success": true,
  "original_steps": [1, 2, 3, 4, 5],
  "optimized_steps": [2, 5],
  "removed_steps": [1, 3, 4],
  "comparison_log": [
    {"step_a": 4, "step_b": 5, "same": true},
    {"step_a": 1, "step_b": 2, "same": true}
  ]
}
```

### 2. 修改 `scripts/events_to_hypium.py` — 添加 `--steps` 过滤

在 argparse 中新增 `--steps` 参数（逗号分隔的 step 索引列表），在 `extract_steps()` 之后过滤：

```python
parser.add_argument("--steps", default=None, help="步骤索引列表，如 '1,3,5'")

# 在 steps = extract_steps(events) 之后：
if args.steps:
    allowed = set(int(x.strip()) for x in args.steps.split(","))
    steps = [s for s in steps if s["index"] in allowed]
```

### 3. 修改 `web/app/api/runs/[runId]/hypium/route.ts` — 传递 steps

在 `HypiumRequest` 中新增 `steps?: number[]`，构建 args 时传递 `--steps`：

```typescript
if (body.steps?.length) args.push("--steps", body.steps.join(","));
```

### 4. 新建 `web/app/api/runs/[runId]/dedup/route.ts` — 去冗余 API

**端点：** `POST /api/runs/{runId}/dedup`

**请求：** `{ base_url, model, api_key }`

**流程：** spawn `path_dedup.py`，流式返回 NDJSON（进度行 + 最终结果），与 `run/route.ts` 的 ReadableStream 模式一致。

### 5. 修改 `web/app/runs/[runId]/page.tsx` — UI 集成

**新增状态：** `dedupLoading`, `dedupProgress`, `dedupResult`, `showDedup`

**UI 改动：**
1. 在"生成 Hapray 脚本"按钮旁添加"路径去冗余"按钮
2. 点击后调用 dedup API，流式显示进度（"对比 step 5 vs 3..."）
3. 完成后展示去冗余结果面板：
   - 统计：原始步骤数、优化步骤数、去除步骤数
   - 两个按钮：生成 Hapray（原始路径）/ 生成 Hapray（优化路径）
   - 去除的步骤列表
4. 在步骤列表中，被去除的 step 显示为灰色删除线样式

## 文件清单

| 操作 | 文件 | 说明 |
|------|------|------|
| 新建 | `scripts/path_dedup.py` | LLM 截图对比 + 路径去冗余 |
| 修改 | `scripts/events_to_hypium.py` | 新增 `--steps` 过滤参数 |
| 新建 | `web/app/api/runs/[runId]/dedup/route.ts` | 去冗余流式 API |
| 修改 | `web/app/api/runs/[runId]/hypium/route.ts` | 传递 steps 参数 |
| 修改 | `web/app/runs/[runId]/page.tsx` | 去冗余按钮 + 结果面板 + 路径对比 |

## 验证

1. 命令行测试：`python scripts/path_dedup.py --run-dir docs/deploy/web_runs/<id> --base-url ... --model ... --api-key ...`
2. 验证 events_to_hypium 的 --steps 过滤：`python scripts/events_to_hypium.py --run-dir ... --steps "1,3,5"`
3. Web UI：打开一个有多个步骤的 run → 路径去冗余 → 查看优化结果 → 生成优化 Hapray 脚本
