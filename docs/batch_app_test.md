# 批量应用测试（HarmonyOS / HDC）

该脚本用于对一组 HarmonyOS 应用（bundleName）进行批量探索测试，并将每次运行保存为与 Web UI 一致的记录格式，方便在 `web/` 页面里直接回放查看。

## 脚本

- `scripts/batch_harmony_app_tester.py`

默认行为：

- 每个 app 生成 10 条低重复度任务（尽量覆盖主要场景）
- 使用 `bundleName` 启动：`hdc shell aa start -b <bundle> -a <ability>`
- `max_steps=20`
- `delays=0` 秒（默认不额外等待；可用 `--delays` 设置，兼容旧参数 `--delay`）
- 运行记录写入（按批次组织）：`docs/deploy/web_runs/<batch_ts>/<bundle_no_com>_t/taskXX/`
- 任务计划写入：`docs/deploy/batch_app_test/tasks.json`（可用 `--no-write-task-plan` 关闭）

## 运行前提

- 已按 `README.md` 创建好 Python 环境（`.venv`）
- 已连接 HarmonyOS 设备，`hdc list targets` 有输出
- 模型后端可用（OpenAI 兼容）：例如 `http://211.71.15.50:8100/v1`

## 常用用法

建议先进入虚拟环境（或使用 `.venv/bin/python`）：

```bash
source .venv/bin/activate
```

只跑一个 app（建议先小规模验证）：

```bash
python scripts/batch_harmony_app_tester.py \
  --base-url http://211.71.15.50:8100/v1 \
  --model autoglm-phone-9b \
  --apps com.sankuai.hmeituan \
  --tasks-per-app 2 \
  --delays 0
```

跑默认内置列表（量很大，可能耗时很久）：

```bash
python scripts/batch_harmony_app_tester.py \
  --base-url http://211.71.15.50:8100/v1 \
  --model autoglm-phone-9b \
  --delays 0
```

如果设备操作需要更稳（例如页面动画/加载较慢），可适当增加延迟（秒）：

```bash
python scripts/batch_harmony_app_tester.py \
  --base-url http://211.71.15.50:8100/v1 \
  --model autoglm-phone-9b \
  --apps com.sankuai.hmeituan \
  --tasks-per-app 2 \
  --delays 1
```

为避免长时间连续测试同一个应用，可开启“乱序执行”，将所有应用的所有任务打乱后执行（不遗漏、不重复，且尽量避免连续命中同一 bundle）：

```bash
python scripts/batch_harmony_app_tester.py \
  --base-url http://211.71.15.50:8100/v1 \
  --model autoglm-phone-9b \
  --max-apps 10 \
  --tasks-per-app 10 \
  --shuffle-tasks \
  --seed 20251228
```

只生成任务计划不执行（用于先审阅任务集）：

```bash
python scripts/batch_harmony_app_tester.py \
  --base-url http://211.71.15.50:8100/v1 \
  --dry-run
```

## 查看结果

- 运行记录目录：`docs/deploy/web_runs/`（截图较多，默认已被 `.gitignore` 忽略）
- Web UI 历史记录会直接读取该目录：
  - 启动 Web：`cd web && npm run dev`
  - 打开：`http://localhost:3000`

## 大图小用检测（可选）

批量脚本支持在每一步执行前（pre-action UI）对 focus window 做“大图小用”检测：

- 开关：`--image-size-analyze`
- 阈值：`--image-size-excess-mb`
- 超时：`--image-size-hidumper-timeout-s`

检测结果会保存到 run 的 `files/` 目录并在 Web UI 展示（不进入 prompt）。

详细原理与产物说明见：`docs/image_size_misuse.md`
