# AutoGLM 应用测试自动化 — 三阶段总结

## 整体流程

```
华为应用市场数据 → TaskGeneratorAgent → 测试任务列表 → PhoneAgent → 执行结果
     阶段一                阶段二              阶段三集成
```

---

## 阶段一：数据收集 ✅

### 目标
从华为应用市场自动采集应用信息与用户评论，为任务生成提供数据基础。

### 实现

**`market_crawler/huawei_crawler.py`** — 爬虫核心
- `HuaweiAppCrawler` 类，通过华为 AppGallery API 采集数据
- 认证流程：`getInterfaceCode` 获取 JWT token，`getTabDetail` 获取应用详情
- 支持排行榜批量采集 `get_ranking_apps()` 和逐个采集 `get_app_detail()`
- 自动 token 刷新（15 分钟有效期）

**`market_crawler/models.py`** — 数据模型
- `AppMarketInfo`：应用名称、包名、类别、评分、简介、评论列表等
- `Review`：评论者、评分、内容、日期
- 提供 `to_dict()` / `from_dict()` 序列化方法

**`scripts/collect_market_data.py`** — 批量采集脚本
```bash
# 从排行榜批量采集
python scripts/collect_market_data.py --uri <uri> --max-pages 5

# 只收集 app ID
python scripts/collect_market_data.py --uri <uri> --ids-only
```

### 成果
- 已采集 **53 个应用**数据，保存于 `data/market_data/`
- 每个应用包含完整信息和用户评论

---

## 阶段二：任务生成 Agent ✅

### 目标
基于应用信息和用户评论，通过 LLM 自动生成可执行的测试任务。

### 模块结构
```
task_generator/
├── __init__.py       # 模块导出
├── agent.py          # TaskGeneratorAgent 主类
├── analyzer.py       # ReviewAnalyzer 评论分析器
└── prompts.py        # 提示词模板
```

### 核心类

**`TaskGeneratorAgent`** — 任务生成
```python
agent = TaskGeneratorAgent(base_url="...", model="glm-4.6v")
tasks = agent.generate_tasks(app_info, num_tasks=5)
```
- 先通过 `ReviewAnalyzer` 分析评论，提取核心场景
- 构建提示词，调用 LLM 生成任务
- 解析 LLM 输出，提取任务列表
- 失败时回退到基于类别的模板任务

**`ReviewAnalyzer`** — 评论分析
- 从评论中提取用户高频使用场景
- 智能选择有价值的评论（内容长度、评分多样性）
- LLM 失败时回退到基于关键词频率的基础摘要

### 提示词设计

**评论摘要** — 聚焦核心场景
- 从评论中提取用户日常使用的高频功能
- 推断应用的核心服务能力

**任务生成** — 广度优先
- 优先覆盖该类应用的所有核心功能模块（首页、搜索、个人中心、分类、详情页）
- 评论摘要仅作参考，补充高频场景
- 每条任务以 `"打开{app_name}，"` 开头
- 不涉及登录、支付等敏感操作

### 生成示例
```
1. 打开百度极速版，浏览首页推荐内容，尝试滑动查看更多信息。
2. 打开百度极速版，点击搜索框，搜索"美食"，查看搜索结果。
3. 打开百度极速版，进入任务中心，查看可用任务。
4. 打开百度极速版，播放一个推荐视频，测试暂停和继续功能。
5. 打开百度极速版，进入个人中心，查看个人信息和设置选项。
```

---

## 阶段三：Web 端集成 ✅

### 目标
将任务生成功能集成到现有 Web UI，实现"选择应用 → 生成任务 → 执行测试"的完整闭环。

### 后端 API

**`GET /api/apps`** — 获取应用列表
- 读取 `data/market_data/` 下所有应用
- 返回 `[{app_id, app_name, category, rating}]`

**`POST /api/generate-tasks`** — 生成测试任务
- 接收 `{app_id, num_tasks, base_url, model, api_key}`
- 调用 `scripts/web_generate_tasks.py` 执行生成
- 返回 `{success, tasks[], review_summary}`

**`scripts/web_generate_tasks.py`** — Python 桥接脚本
- 加载应用数据 → 创建 Agent → 生成任务 → 输出 JSON

### 前端 UI

在 `web/app/page.tsx` 中新增独立的**任务生成助手**区域：

```
┌──────────────────────────────────────────┐
│ 🤖 任务生成助手              [清空]       │
├──────────────────────────────────────────┤
│ 选择应用: [百度极速版 ▼]  [生成任务]      │
│                                          │
│ 候选任务（点击添加到下方任务栏）：         │
│ ┌──────────────────────────────────┐    │
│ │ 1. 打开百度极速版，浏览首页...   │    │
│ │ 2. 打开百度极速版，点击搜索...   │    │
│ │ 3. 打开百度极速版，进入任务...   │    │
│ └──────────────────────────────────┘    │
└──────────────────────────────────────────┘

┌──────────────────────────────────────────┐
│ 启动任务                       [开始执行]  │
│ 任务输入框（可手动输入，也可从上方添加）   │
└──────────────────────────────────────────┘
```

### 交互设计

| 操作 | 效果 |
|------|------|
| 选择应用 → 点击生成 | 调用 LLM 生成 5 个候选任务 |
| 点击候选任务 | 追加到下方任务输入框 |
| 继续点击其他候选 | 自动换行拼接 |
| 点击清空 | 清除候选列表 |
| 点击开始执行 | 启动 PhoneAgent 测试 |

---

## 完整闭环

```
阶段一：数据采集          阶段二：任务生成           阶段三：Web 集成
┌─────────────┐      ┌──────────────────┐      ┌──────────────────┐
│ 华为应用市场  │ ──→  │ 评论分析→LLM生成  │ ──→  │ Web UI 选择应用   │
│ 53个应用数据  │      │ 5条可执行测试任务  │      │ 一键生成→候选选择 │
│ + 用户评论    │      │ + 评论摘要        │      │ 添加任务→执行测试 │
└─────────────┘      └──────────────────┘      └──────────────────┘
```

### 文件清单

| 阶段 | 文件 | 说明 |
|------|------|------|
| 一 | `market_crawler/huawei_crawler.py` | 华为应用市场爬虫 |
| 一 | `market_crawler/models.py` | 数据模型 |
| 一 | `scripts/collect_market_data.py` | 批量采集脚本 |
| 一 | `data/market_data/*.json` | 53 个应用数据 |
| 二 | `task_generator/agent.py` | TaskGeneratorAgent |
| 二 | `task_generator/analyzer.py` | ReviewAnalyzer |
| 二 | `task_generator/prompts.py` | 提示词模板 |
| 三 | `web/app/api/apps/route.ts` | 应用列表 API |
| 三 | `web/app/api/generate-tasks/route.ts` | 任务生成 API |
| 三 | `scripts/web_generate_tasks.py` | Python 桥接脚本 |
| 三 | `web/app/page.tsx` | 前端 UI |
