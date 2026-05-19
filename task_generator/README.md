# Task Generator 模块使用说明

## 概述

Task Generator 模块基于应用市场数据（应用描述、用户评论等）自动生成测试任务。

## 目录结构

```
task_generator/
├── __init__.py         # 模块导出
├── agent.py            # TaskGeneratorAgent 主类
├── analyzer.py         # ReviewAnalyzer 评论分析器
└── prompts.py          # 提示词模板
```

## 快速开始

### 1. 基本使用

```python
import json
from pathlib import Path
from market_crawler.models import AppMarketInfo
from task_generator import TaskGeneratorAgent

# 配置 LLM API
base_url = "http://localhost:8000/v1"
model = "glm-4.6v"
api_key = "EMPTY"

# 加载应用数据
with open("data/market_data/C100404489.json", "r", encoding="utf-8") as f:
    app_data = json.load(f)

app_info = AppMarketInfo.from_dict(app_data)

# 初始化 Agent
agent = TaskGeneratorAgent(
    base_url=base_url,
    model=model,
    api_key=api_key,
    verbose=True
)

# 生成任务
tasks = agent.generate_tasks(app_info, num_tasks=5)

# 打印结果
for idx, task in enumerate(tasks, 1):
    print(f"{idx}. {task}")
```

### 2. 运行测试脚本

```bash
# 修改测试脚本中的 API 配置
# 编辑 scripts/test_task_generator.py，设置 base_url 和 model

# 运行测试
python scripts/test_task_generator.py
```

## 核心类说明

### TaskGeneratorAgent

任务生成的主类，协调评论分析和任务生成流程。

**初始化参数：**
- `base_url`: OpenAI 兼容 API 的 URL
- `model`: 模型名称
- `api_key`: API 密钥（默认 "EMPTY"）
- `verbose`: 是否打印详细信息（默认 True）

**主要方法：**
- `generate_tasks(app_info, num_tasks=5)`: 生成测试任务

### ReviewAnalyzer

评论分析器，负责从用户评论中提取关键信息。

**主要方法：**
- `summarize_reviews(reviews, max_reviews=20)`: 生成评论摘要

## 工作流程

1. **评论分析**：分析用户评论，提取高频场景和痛点
2. **提示词构建**：基于应用信息和评论摘要构建提示词
3. **LLM 生成**：调用 LLM 生成测试任务
4. **结果解析**：解析 LLM 输出，提取任务列表
5. **兜底策略**：如果 LLM 调用失败，使用基于类别的模板生成任务

## 输出格式

生成的任务为字符串列表，例如：

```python
[
    "打开快手极速版应用并浏览首页推荐视频",
    "搜索关键词'美食'并查看搜索结果",
    "播放一个视频并测试暂停/播放功能",
    "测试视频的评论功能",
    "查看个人主页和设置选项"
]
```

## 配置说明

### API 配置

根据你的 LLM 部署方式修改：

```python
# 本地部署（如 vLLM）
base_url = "http://localhost:8000/v1"
model = "glm-4.6v"
api_key = "EMPTY"

# 远程 API（如 OpenAI、GLM）
base_url = "https://api.openai.com/v1"
model = "gpt-4"
api_key = "your-api-key"
```

### 提示词自定义

可以修改 `task_generator/prompts.py` 中的模板：

- `TASK_GENERATION_PROMPT`: 任务生成主提示词
- `REVIEW_SUMMARY_PROMPT`: 评论摘要提示词

## 依赖项

- `openai`: OpenAI Python SDK
- `market_crawler.models`: 应用数据模型

## 下一步

完成阶段三的集成工作：
- 修改 `scripts/batch_harmony_app_tester.py`
- 添加命令行参数支持市场数据驱动的任务生成
- 端到端测试
