# 实验一：评论驱动的性能问题复现

## 目标

验证真实用户评论能否有效转化为可执行的测试任务，并通过 Agent 复现报告的性能问题。

## 数据资产

- 数据源：`data/market_data/perf_reviews.json`
- 总量：118 条性能评论，覆盖 50 个应用
- 每条包含：`app_name`, `page`, `issue`, `action`, `symptom`, `content`

## 实验流程

### Step 1: 精选实验样本（人工筛选）

从 118 条中筛选 20-30 条，覆盖不同 issue 类型。

**筛选标准：**
- `action` 具体，有明确操作（如"点击领金币"而非"打开应用"）
- `symptom` 清晰，能判定是否复现
- 避开需要登录/账号的任务
- 覆盖不同 issue 类型：闪退/崩溃、黑屏/白屏、卡顿/无响应、加载慢

**输出：** `data/experiments/exp1/samples.json`

### Step 2: 批量执行

脚本：`scripts/exp1_run_batch.py`

每个任务调用 `scripts/web_run_task.py`，记录：
- 完整 events.ndjson（含每步截图路径）
- 最终状态：PASS / FAIL / NEEDS_MANUAL
- 执行步数、总耗时

**输出目录结构：**
```
data/experiments/exp1/
  run_{task_id}/
    events.ndjson
    files/
      step-0000.png
      step-0001.png
      ...
    result.json       # 执行结果
    meta.json         # 任务描述
```

### Step 3: 结果判定

**自动判定（辅助）：**
- 闪退/崩溃：执行后 `current_app` 变为其他应用或桌面
- 黑屏/白屏：截图像素分析（R/G/B 三通道方差 < 阈值）
- 卡顿/无响应：操作后连续 N 步截图无变化
- 加载慢：页面切换耗时 > 阈值

**人工复核（Gold Standard）：**
- 抽样 50% 的执行结果，人工查看截图序列
- 判定问题是否在执行过程中出现

**最终指标：**
| 指标 | 定义 |
|------|------|
| 任务生成成功率 | action 能转成可执行任务的比例 |
| 执行完成率 | Agent 能跑到目标页面的比例 |
| 问题复现率 | 人工判定为成功复现的比例 |
| 假阳性率 | 报告了问题但实际未复现的比例 |

## 设备与环境

- 设备：HarmonyOS 真机（通过 HDC 连接）
- Agent 模型：`glm-4-flash` 或 `deepseek-v4-flash`
- 每任务最大步数：20 步
- 截图分辨率：设备原生分辨率

## 待办

- [ ] `scripts/exp1_run_batch.py` — 批量执行脚本
- [ ] 人工筛选 20-30 条样本
- [ ] 执行实验
- [ ] 人工复核结果
- [ ] 统计指标
