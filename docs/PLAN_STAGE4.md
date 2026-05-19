# 阶段四：执行路径转 Hypium 脚本 & Hapray 重放

## Context

前三阶段已完成 **数据采集 → 任务生成 → Web 执行** 的闭环。现在需要扩展能力：将 PhoneAgent 执行后的操作路径（events.ndjson）转换为 Hypium 测试脚本（放入用户已有的 Hapray 项目），并通过 Hapray 项目的命令行工具执行脚本、收集性能数据。

**关键前提：** 用户有一个独立的 Hapray 项目，性能数据执行后存放在该项目的 `report/` 文件夹下。

## 整体架构

```
events.ndjson (执行路径)
       ↓
Python 转换器 (events → Hypium 脚本文件)
       ↓
放入 Hapray 项目指定目录
       ↓
命令行执行: python -m scripts.main perf --run_testcases "xxx" --memory
       ↓
从 Hapray 项目的 report/ 读取性能数据
       ↓
Web UI 展示性能报告
```

## 实现步骤

### 步骤 1：Python 转换器 — events 转 Hypium 脚本

**新建文件：** `scripts/events_to_hypium.py`

功能：读取指定 run 的 events.ndjson，提取所有 step 事件的 action，转换为 Hypium（@ohos.uitest）脚本文件。

**操作映射表：**

| Agent action | Hypium API |
|---|---|
| `Launch(app)` | `driver.startBundle(bundleName)` — 通过 `apps_harmonyos.APP_PACKAGES` 查找 bundle |
| `Tap(element=[x,y])` | `uiDriver.tap(absX, absY)` — 相对坐标(0-1000) 转绝对像素 |
| `Double Tap(element=[x,y])` | `uiDriver.doubleClick(absX, absY)` |
| `Long Press(element=[x,y])` | `uiDriver.longClick(absX, absY)` |
| `Swipe(start=[x1,y1], end=[x2,y2])` | `uiDriver.swipe(absX1, absY1, absX2, absY2, speed)` |
| `Type(text=...)` | `uiDriver.inputText(text)` |
| `Back` | `uiDriver.pressBack()` |
| `Home` | `uiDriver.pressHome()` |
| `Wait(duration=...)` | `driver.delayMs(ms)` |

**坐标转换：** Agent 输出相对坐标 (0-1000)，乘以屏幕分辨率得到绝对像素（默认 1080x2400，可配置）。

**输出：** 生成 Hypium 测试脚本文件，保存到两个位置：
1. `web_runs/<runId>/hypium_test.ets`（Web 项目中备份）
2. Hapray 项目指定目录（通过命令行参数 `--output-dir` 指定）

**脚本命名规范：** 文件名包含 app 名和 runId，如 `test_meituan_20260317_abc.ets`，方便 `--run_testcases` 正则匹配。

**关键复用：**
- `phone_agent/config/apps_harmonyos.py` → `APP_PACKAGES`（app名 → bundle名映射）
- `phone_agent/config/apps_harmonyos.py` → `APP_ABILITIES`（bundle → ability 映射）
- `phone_agent/actions/handler.py` → 坐标转换逻辑 `_convert_relative_to_absolute`

**命令行用法：**
```bash
python scripts/events_to_hypium.py \
  --run-dir web_runs/<runId> \
  --output-dir /path/to/hapray/testcases/ \
  --screen-width 1080 \
  --screen-height 2400
```

### 步骤 2：Web API — 生成 Hypium 脚本

**新建文件：** `web/app/api/runs/[runId]/hypium/route.ts`

```
POST /api/runs/[runId]/hypium
```

请求参数：
```json
{
  "output_dir": "/path/to/hapray/testcases/",
  "screen_width": 1080,
  "screen_height": 2400
}
```

流程：
1. 读取该 run 的 events.ndjson + meta.json
2. 调用 `scripts/events_to_hypium.py`
3. 返回生成的脚本内容 + 保存路径

响应：
```json
{
  "success": true,
  "script_content": "...",
  "script_path": "/path/to/hapray/testcases/test_meituan_xxx.ets",
  "run_id": "...",
  "steps": 8
}
```

### 步骤 3：Python 脚本 — Hapray 重放 + 性能数据收集

**新建文件：** `scripts/hapray_replay.py`

功能：在 Hapray 项目中执行测试脚本，并从 report/ 读取性能数据。

**命令行用法：**
```bash
python scripts/hapray_replay.py \
  --hapray-dir /path/to/hapray \
  --testcase-pattern "test_meituan_xxx" \
  --collect-memory
```

**执行流程：**
1. 进入 Hapray 项目目录
2. 执行命令：`python -m scripts.main perf --run_testcases "<pattern>" --memory`
3. 等待执行完成
4. 从 `report/` 文件夹解析性能数据（FPS、内存、CPU、各步骤耗时等）
5. 输出 JSON 格式的性能报告

**输出：**
```json
{
  "success": true,
  "testcase": "test_meituan_xxx",
  "total_duration_ms": 3500,
  "steps": [
    {"name": "Launch", "duration_ms": 1200},
    {"name": "Tap", "duration_ms": 300},
    ...
  ],
  "performance": {
    "avg_fps": 58.2,
    "peak_memory_mb": 256,
    "peak_cpu_percent": 32
  },
  "report_dir": "/path/to/hapray/report/xxx"
}
```

### 步骤 4：Web API — Hapray 重放

**新建文件：** `web/app/api/runs/[runId]/replay/route.ts`

```
POST /api/runs/[runId]/replay
```

请求参数：
```json
{
  "hapray_dir": "/path/to/hapray",
  "testcase_pattern": "test_meituan_xxx"
}
```

流程：
1. 调用 `scripts/hapray_replay.py`
2. 流式返回执行进度
3. 返回性能数据 JSON

### 步骤 5：Web UI — 在运行详情页添加操作按钮

**修改文件：** `web/app/runs/[runId]/page.tsx`

在页面顶部操作栏添加两个按钮：

```
[📋 生成 Hypium 脚本]  [▶️ Hapray 重放]
```

**生成 Hypium 脚本：**
- 弹出配置弹窗：Hapray 项目输出目录
- 点击确认后调用 API
- 成功后展示脚本内容（可复制），并显示已保存路径

**Hapray 重放：**
- 弹出配置弹窗：Hapray 项目路径、testcase pattern
- 点击确认后调用 API（长时间执行，显示进度）
- 完成后展示性能报告面板

**性能报告面板：**
```
┌──────────────────────────────────────┐
│ 📊 Hapray 性能报告                    │
├──────────────────────────────────────┤
│ 总耗时：3.5s  |  步骤数：8            │
│ FPS (平均)：58.2                      │
│ 内存峰值：256MB  |  CPU 峰值：32%     │
│                                      │
│ 各步骤耗时：                          │
│ Step 1: Launch    → 1.2s             │
│ Step 2: Tap       → 0.3s             │
│ Step 3: Swipe     → 0.5s             │
│ ...                                  │
└──────────────────────────────────────┘
```

## 文件清单

| 操作 | 文件路径 | 说明 |
|------|---------|------|
| 新建 | `scripts/events_to_hypium.py` | events → Hypium 脚本转换器 |
| 新建 | `scripts/hapray_replay.py` | Hapray 重放 + 性能数据收集 |
| 新建 | `web/app/api/runs/[runId]/hypium/route.ts` | 生成脚本 API |
| 新建 | `web/app/api/runs/[runId]/replay/route.ts` | Hapray 重放 API |
| 修改 | `web/app/runs/[runId]/page.tsx` | 添加 UI 按钮 + 性能面板 |

## 依赖关系

```
步骤1 (转换器)
  ↓
步骤2 (Hypium API) ←→ 步骤5 (UI：生成脚本按钮)
  ↓
步骤3 (重放脚本)
  ↓
步骤4 (Replay API) ←→ 步骤5 (UI：Hapray 重放按钮 + 性能面板)
```

## 验证方式

1. **转换单元测试：** 用已有 run 数据测试 `events_to_hypium.py`，检查 .ets 脚本正确性
2. **API 测试：**
   ```bash
   curl -X POST http://localhost:3000/api/runs/<runId>/hypium \
     -H "Content-Type: application/json" \
     -d '{"output_dir": "/path/to/hapray/testcases/"}'
   ```
3. **端到端测试：** Web UI → 生成脚本 → 验证脚本保存到 Hapray 项目 → 执行重放 → 查看性能报告
