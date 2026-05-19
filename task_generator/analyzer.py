"""Review analyzer for extracting insights from user reviews."""

from typing import List
from openai import OpenAI
from market_crawler.models import Review
from task_generator.prompts import REVIEW_SUMMARY_PROMPT


class ReviewAnalyzer:
    """Analyze user reviews to extract insights."""

    def __init__(self, base_url: str, model: str, api_key: str = "EMPTY"):
        """
        Initialize review analyzer.

        Args:
            base_url: API base URL.
            model: Model name.
            api_key: API key.
        """
        self.client = OpenAI(base_url=base_url, api_key=api_key)
        self.model = model

    def summarize_reviews(
        self, reviews: List[Review], max_reviews: int = 20
    ) -> str:
        """
        Summarize user reviews to extract key insights.

        Args:
            reviews: List of user reviews.
            max_reviews: Maximum number of reviews to analyze.

        Returns:
            Summary of reviews.
        """
        if not reviews:
            return "暂无用户评论数据"

        # Select top reviews (prioritize recent and high-rated)
        selected_reviews = self._select_reviews(reviews, max_reviews)

        # Format reviews for LLM
        review_texts = []
        for idx, review in enumerate(selected_reviews, 1):
            review_text = f"{idx}. [{review.rating}星] {review.content}"
            if review.date:
                review_text += f" ({review.date})"
            review_texts.append(review_text)

        reviews_str = "\n".join(review_texts)

        # Call LLM to summarize
        try:
            prompt = REVIEW_SUMMARY_PROMPT.format(reviews=reviews_str)
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
            )
            res = response.choices[0].message.content.strip()
            # print(f"  评论摘要：{res}")
            return res
        except Exception as e:
            # print(f"⚠️  评论摘要生成失败: {e}")
            return "评论摘要生成失败"
            # Fallback to basic summary
            return self._basic_summary(selected_reviews)

    def _select_reviews(self, reviews: List[Review], max_count: int) -> List[Review]:
        """
        Select most relevant reviews for analysis.

        Prioritizes:
        1. Reviews with substantive content (longer text)
        2. Mix of different ratings
        3. Recent reviews

        Args:
            reviews: All reviews.
            max_count: Maximum number to select.

        Returns:
            Selected reviews.
        """
        # Filter out very short reviews
        substantial_reviews = [r for r in reviews if len(r.content) > 10]

        if not substantial_reviews:
            return reviews[:max_count]

        # Sort by content length (descending) to get more detailed reviews
        sorted_reviews = sorted(
            substantial_reviews, key=lambda r: len(r.content), reverse=True
        )

        # Take top reviews, but ensure we have a mix of ratings
        selected = []
        ratings_seen = set()

        # First pass: diversify ratings
        for review in sorted_reviews:
            if len(selected) >= max_count:
                break
            rating_bucket = int(review.rating)
            if rating_bucket not in ratings_seen:
                selected.append(review)
                ratings_seen.add(rating_bucket)

        # Second pass: fill remaining slots with longest reviews
        for review in sorted_reviews:
            if len(selected) >= max_count:
                break
            if review not in selected:
                selected.append(review)

        return selected

    def _basic_summary(self, reviews: List[Review]) -> str:
        """
        Create a basic summary without LLM (fallback).

        Args:
            reviews: Reviews to summarize.

        Returns:
            Basic summary string.
        """
        if not reviews:
            return "暂无评论数据"

        avg_rating = sum(r.rating for r in reviews) / len(reviews)
        rating_dist = {i: 0 for i in range(1, 6)}
        for r in reviews:
            rating_dist[int(r.rating)] += 1

        # Extract common keywords (simple approach)
        all_text = " ".join(r.content for r in reviews)
        keywords = self._extract_keywords(all_text)

        summary = f"平均评分: {avg_rating:.1f}/5.0\n"
        summary += f"评分分布: " + ", ".join(
            f"{k}星({v})" for k, v in sorted(rating_dist.items(), reverse=True) if v > 0
        )
        if keywords:
            summary += f"\n高频词: {', '.join(keywords[:10])}"

        return summary

    def _extract_keywords(self, text: str, top_n: int = 10) -> List[str]:
        """
        Simple keyword extraction (frequency-based).

        Args:
            text: Text to analyze.
            top_n: Number of keywords to return.

        Returns:
            List of keywords.
        """
        # Simple word frequency (this is basic; could be enhanced)
        import re
        from collections import Counter

        # Remove punctuation and split
        words = re.findall(r"[\u4e00-\u9fa5]+", text)
        # Filter by length (2-4 chars for Chinese)
        words = [w for w in words if 2 <= len(w) <= 4]

        # Get most common
        counter = Counter(words)
        return [word for word, _ in counter.most_common(top_n)]
