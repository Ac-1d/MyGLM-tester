# Hapray 脚本重放实现计划

## Context

步骤 1（events_to_hypium 转换器）和步骤 2（Web API）已完成。现在需要实现步骤 3-5：Hapray 脚本重放 + 性能数据收集 + Web UI 集成。

**环境：** Hapray 项目在本机 Windows (`C:\Users\32685\Desktop\ArkAnalyzer-HapRay\perf_testing\hapray`)，执行命令 `python -m scripts.main perf --run_testcases "xxx" --memory`，Hapray 路径需要用户可配置。

## 现有 Hapray 项目结构参考

```
ArkAnalyzer-HapRay/perf_testing/hapray/
├── testcases/
│   ├── autoglm/                    # AutoGLM 自动生成的脚本目录
│   │   ├── PerfLoad_xhs.py
│   │   └── PerfLoad_xhs.json       # 每个脚本必须配一个同名的 .json
│   └── com.sankuai.hmeituan/       # 手动编写的脚本（按 bundle_name 分目录）
│       ├── PerfLoad_meituan_0010.py
│       └── PerfLoad_meituan_0010.json
└── report/                         # 执行后性能报告输出
```

### 脚本命名规范

- **目录**: `autoglm/`（AutoGLM 生成的统一放这里）
- **文件名**: `PerfLoad_{pinyin_app_id}.py`（文件名与类名一致）
- **配套 JSON**: 同名 `.json` 文件，内容固定模板：
```json
{
    "description": "",
    "environment": [
        {
            "type": "device",
            "label": "phone"
        }
    ],
    "driver": {
        "type": "DeviceTest",
        "py_file": [
            "PerfLoad_xhs.py"
        ]
    },
    "kits": []
}
```

### 报告目录结构

```
report_path/
├── hiperf/              # CPU 性能数据
│   ├── steps.json       # 步骤元数据（各步骤耗时）
│   └── perf.json        # perf 数据
├── htrace/              # 内存/追踪数据
│   └── trace.htrace
└── testInfo.json        # 测试元信息（应用名、版本、设备、时间）
```

## 需要修复的问题

### events_to_hypium.py 当前问题

1. **文件名前缀不一致**: 当前生成 `Autoglm_xhs.py`，但参考示例是 `PerfLoad_xhs.py`，Hapray 框架 `--run_testcases` 按 `PerfLoad_` 前缀匹配 → **需改回 `PerfLoad_`**
2. **缺少配套 .json 文件**: 每个脚本需要同名 `.json` 配置文件 → **需新增生成逻辑**
3. **step1 是 wait 不需要采集**: 参考示例中 `step1()` 直接调用不包 `execute_performance_step`，仅导航用的步骤不采集 → 当前已处理（Wait 单独一步，但 description 中标注了"等待"，应可接受）

## 实现步骤

### 步骤 1：修复 `scripts/events_to_hypium.py`

1. 文件名前缀改回 `PerfLoad_`
2. 生成脚本时同时生成同名 `.json` 配置文件（内容为固定模板，`py_file` 指向脚本文件名）
3. `.json` 与 `.py` 保存到相同位置（run 目录和 output-dir）

### 步骤 2：新建 `scripts/hapray_replay.py`

**功能：** 在 Hapray 项目目录下执行测试，流式输出进度，完成后解析 report 目录返回性能数据。

**命令行参数：**
- `--hapray-dir` (必须): Hapray 项目根目录
- `--testcase` (必须): 测试用例名称，如 `PerfLoad_xhs`
- `--memory`: 是否采集内存数据

**执行流程：**
1. 校验 `--hapray-dir` 存在
2. emit `{"type": "start", ...}`
3. spawn 执行 `python -m scripts.main perf --run_testcases "<testcase>" [--memory]`，cwd 设为 hapray-dir
4. 流式读取 stdout/stderr，emit `{"type": "stdout", "message": "..."}` 进度行
5. 执行完成后，扫描 `hapray-dir/report/` 下最新的报告目录（按时间排序取最新）
6. 解析报告文件：
   - `testInfo.json` → 应用名、设备、时间等元信息
   - `hiperf/steps.json` → 各步骤耗时
   - `hiperf/perf.json` → CPU/FPS 数据（如果存在）
   - `htrace/` → 内存追踪数据（如果存在）
7. emit `{"type": "done", "report": {...}, "steps": [...]}`

**关键设计：** 与 `web_run_task.py` 保持一致的 NDJSON 流式输出模式。

### 步骤 3：新建 `web/app/api/runs/[runId]/replay/route.ts`

**端点：** `POST /api/runs/{runId}/replay`

**请求：**
```json
{
  "hapray_dir": "C:\\Users\\32685\\Desktop\\ArkAnalyzer-HapRay\\perf_testing\\hapray",
  "testcase": "PerfLoad_xhs",
  "memory": true
}
```

**流程：** 与 `/api/run` 类似的 ReadableStream 模式：
- spawn `hapray_replay.py`
- 流式转发 stdout（进度）给前端
- 完成后返回性能报告 JSON

### 步骤 4：修改 `web/app/runs/[runId]/page.tsx`

**新增状态：**
```typescript
const [showReplay, setShowReplay] = useState(false);
const [replayLoading, setReplayLoading] = useState(false);
const [replayLog, setReplayLog] = useState<string>("");
const [replayReport, setReplayReport] = useState<any>(null);
const [haprayDir, setHaprayDir] = useState(() => localStorage.getItem("autoglm.haprayDir") || "");
```

**UI 改动：**
1. 在"生成 Hapray 脚本"按钮旁边添加 "Hapray 重放" 按钮
2. 点击后展开配置区域（内联，非弹窗）：
   - Hapray 目录输入框（持久化到 localStorage，默认 `C:\Users\32685\Desktop\ArkAnalyzer-HapRay\perf_testing\hapray`）
   - testcase 名称输入框（自动从已生成的脚本文件名读取，如 `PerfLoad_xhs`）
   - 内存采集开关
   - 执行按钮
3. 执行过程：实时日志输出区域（等宽字体，可滚动），Loading 状态
4. 完成后展示性能报告面板：基本信息 + 各步骤耗时表格 + CPU/内存数据

## 文件清单

| 操作 | 文件 | 说明 |
|------|------|------|
| 修改 | `scripts/events_to_hypium.py` | 文件名改回 `PerfLoad_`，生成配套 `.json` |
| 新建 | `scripts/hapray_replay.py` | Hapray 重放 + 报告解析 |
| 新建 | `web/app/api/runs/[runId]/replay/route.ts` | 重放流式 API |
| 修改 | `web/app/runs/[runId]/page.tsx` | 重放按钮 + 配置 + 日志 + 报告面板 |
