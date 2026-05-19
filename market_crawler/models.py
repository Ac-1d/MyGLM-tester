"""
Data models for market crawler.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional


@dataclass
class Review:
    """User review data."""

    author: str
    rating: float
    content: str
    date: Optional[str] = None
    helpful_count: int = 0


@dataclass
class AppMarketInfo:
    """Application market information."""

    app_id: str
    app_name: str
    package_name: str
    category: str
    description: str
    features: List[str] = field(default_factory=list)
    reviews: List[Review] = field(default_factory=list)
    rating: float = 0.0
    screenshots: List[str] = field(default_factory=list)
    download_count: int = 0
    version: str = ""
    update_date: Optional[str] = None
    developer: str = ""
    size: str = ""
    collected_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self):
        """Convert to dictionary."""
        return {
            "app_id": self.app_id,
            "app_name": self.app_name,
            "package_name": self.package_name,
            "category": self.category,
            "description": self.description,
            "features": self.features,
            "reviews": [
                {
                    "author": r.author,
                    "rating": r.rating,
                    "content": r.content,
                    "date": r.date,
                    "helpful_count": r.helpful_count,
                }
                for r in self.reviews
            ],
            "rating": self.rating,
            "screenshots": self.screenshots,
            "download_count": self.download_count,
            "version": self.version,
            "update_date": self.update_date,
            "developer": self.developer,
            "size": self.size,
            "collected_at": self.collected_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AppMarketInfo":
        """Create AppMarketInfo from dictionary."""
        reviews = [
            Review(
                author=r.get("author", ""),
                rating=r.get("rating", 0.0),
                content=r.get("content", ""),
                date=r.get("date"),
                helpful_count=r.get("helpful_count", 0),
            )
            for r in data.get("reviews", [])
        ]
        return cls(
            app_id=data.get("app_id", ""),
            app_name=data.get("app_name", ""),
            package_name=data.get("package_name", ""),
            category=data.get("category", ""),
            description=data.get("description", ""),
            features=data.get("features", []),
            reviews=reviews,
            rating=data.get("rating", 0.0),
            screenshots=data.get("screenshots", []),
            download_count=data.get("download_count", 0),
            version=data.get("version", ""),
            update_date=data.get("update_date"),
            developer=data.get("developer", ""),
            size=data.get("size", ""),
            collected_at=data.get("collected_at", datetime.now().isoformat()),
        )
