"""Task generation agent for creating test tasks from app market data."""

from typing import List
from openai import OpenAI
from market_crawler.models import AppMarketInfo
from task_generator.analyzer import ReviewAnalyzer
from task_generator.prompts import TASK_GENERATION_PROMPT


class TaskGeneratorAgent:
    """Agent for generating test tasks based on app market information."""

    def __init__(
        self, base_url: str, model: str, api_key: str = "EMPTY", verbose: bool = True
    ):
        """
        Initialize task generator agent.

        Args:
            base_url: OpenAI-compatible API base URL.
            model: Model name to use for generation.
            api_key: API key (default "EMPTY" for local models).
            verbose: Whether to print progress information.
        """
        self.client = OpenAI(base_url=base_url, api_key=api_key)
        self.model = model
        self.verbose = verbose
        self.analyzer = ReviewAnalyzer(base_url, model, api_key)
        self.review_summary = ""

    def generate_tasks(
        self, app_info: AppMarketInfo, num_tasks: int = 5
    ) -> List[str]:
        """
        Generate test tasks based on app market information.

        Args:
            app_info: Application market information.
            num_tasks: Number of tasks to generate.

        Returns:
            List of task descriptions.
        """
        if self.verbose:
            print(f"📱 正在为应用 [{app_info.app_name}] 生成 {num_tasks} 个测试任务...")

        # Step 1: Analyze reviews to extract insights
        review_summary = self._get_review_summary(app_info)

        # Step 2: Build prompt for task generation
        prompt = self._build_prompt(app_info, review_summary, num_tasks)

        # Step 3: Call LLM to generate tasks
        try:
            if self.verbose:
                print("🤖 调用 LLM 生成任务中...")

            response = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.7,  # Slightly higher for creativity
                # max_tokens=2000,
            )

            content = response.choices[0].message.content

            # Step 4: Parse tasks from response
            tasks = self._parse_tasks(content)

            if self.verbose:
                print(f"✅ 成功生成 {len(tasks)} 个任务")

            return tasks

        except Exception as e:
            print(f"❌ 任务生成失败: {e}")
            # Fallback to basic tasks
            return self._generate_fallback_tasks(app_info, num_tasks)

    def _get_review_summary(self, app_info: AppMarketInfo) -> str:
        """
        Get summary of user reviews.

        Args:
            app_info: Application info with reviews.

        Returns:
            Review summary string.
        """
        if not app_info.reviews:
            return "暂无用户评论数据"

        if self.verbose:
            print(f"📊 分析 {len(app_info.reviews)} 条用户评论...")

        self.review_summary = self.analyzer.summarize_reviews(app_info.reviews)

        return self.review_summary

    def _build_prompt(
        self, app_info: AppMarketInfo, review_summary: str, num_tasks: int
    ) -> str:
        """
        Build prompt for task generation.

        Args:
            app_info: Application information.
            review_summary: Summary of user reviews.
            num_tasks: Number of tasks to generate.

        Returns:
            Formatted prompt string.
        """
        # Truncate description if too long
        description = app_info.description
        if len(description) > 500:
            description = description[:500] + "..."

        return TASK_GENERATION_PROMPT.format(
            num_tasks=num_tasks,
            app_name=app_info.app_name,
            category=app_info.category,
            description=description,
            review_summary=review_summary,
        )

    def _parse_tasks(self, content: str) -> List[str]:
        """
        Parse tasks from LLM response.

        Expects format like:
        1. Task description
        2. Task description
        ...

        Args:
            content: Raw LLM response.

        Returns:
            List of task descriptions.
        """
        tasks = []
        lines = content.strip().split("\n")

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # Try to match numbered format: "1. task" or "1、task" or "- task"
            import re

            # Pattern matches: "1. ", "1、", "- ", "* ", etc.
            match = re.match(r"^[\d]+[.、\s]+(.+)$", line)
            if match:
                task = match.group(1).strip()
                tasks.append(task)
            elif line.startswith(("-", "*", "•")):
                # Also accept bullet points
                task = line[1:].strip()
                if task:
                    tasks.append(task)

        # If parsing failed, try simpler approach
        if not tasks:
            for line in lines:
                line = line.strip()
                if line and len(line) > 5:  # Skip very short lines
                    tasks.append(line)

        return tasks

    def _generate_fallback_tasks(
        self, app_info: AppMarketInfo, num_tasks: int
    ) -> List[str]:
        """
        Generate basic fallback tasks when LLM fails.

        Args:
            app_info: Application information.
            num_tasks: Number of tasks to generate.

        Returns:
            List of basic task descriptions.
        """
        category = app_info.category.lower()
        app_name = app_info.app_name

        # Basic tasks based on category
        tasks = [
            f"打开{app_name}应用并浏览首页",
            f"探索{app_name}的主要功能模块",
            f"测试{app_name}的搜索功能",
            f"查看{app_name}的设置选项",
            f"尝试{app_name}的分享功能",
        ]

        # Category-specific tasks
        if "视频" in category or "播放" in category:
            tasks.extend(
                [
                    "播放一个视频并测试暂停/播放",
                    "测试视频的清晰度切换",
                    "尝试视频的全屏播放",
                ]
            )
        elif "购物" in category or "电商" in category:
            tasks.extend(
                [
                    "浏览商品分类",
                    "搜索并查看商品详情",
                    "将商品添加到购物车",
                ]
            )
        elif "音乐" in category:
            tasks.extend(["搜索并播放一首歌曲", "测试播放控制", "查看歌曲推荐"])
        elif "阅读" in category or "新闻" in category:
            tasks.extend(["浏览文章列表", "阅读一篇文章", "测试字体调整"])
        elif "社交" in category:
            tasks.extend(["查看动态", "浏览用户主页", "测试点赞功能"])

        return tasks[:num_tasks]
