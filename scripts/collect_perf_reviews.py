#!/usr/bin/env python3
"""
Collect app info and reviews from Huawei AppGallery, then extract performance-related
reviews using LLM. Saves in the same format as collect_market_data.py for web frontend.

Usage:
    # Default: collect from ranking + extract perf reviews
    python scripts/collect_perf_reviews.py

    # Only extract perf reviews from existing all_apps.json (skip crawling)
    python scripts/collect_perf_reviews.py --perf-only

    # Custom ranking URI
    python scripts/collect_perf_reviews.py --uri 1ca1964fe0c343cbab12f94d6dc5ef7e

    # Custom app IDs
    python scripts/collect_perf_reviews.py --app-ids C10374976 C100404489

    # More review pages (each app up to 25 pages * max_review_pages reviews)
    python scripts/collect_perf_reviews.py --max-pages 2 --max-review-pages 10

    # Custom LLM
    python scripts/collect_perf_reviews.py --model glm-4-flash --api-key <key>
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

repo_root = Path(__file__).parent.parent
sys.path.insert(0, str(repo_root))

from market_crawler import HuaweiAppCrawler

DEFAULT_URI = "1ca1964fe0c343cbab12f94d6dc5ef7e"
OUTPUT_DIR = repo_root / "data" / "market_data"


def extract_perf_reviews(crawler, apps_data, args, output_dir):
    print(f"\nExtracting performance reviews from {len(apps_data)} apps...\n")
    perf_results = []
    total_reviews = 0
    total_perf = 0

    for i, app in enumerate(apps_data):
        reviews = app.get("reviews", [])
        if not reviews:
            continue
        app_name = app.get("app_name", "?")
        app_id = app.get("app_id", "?")
        print(f"[{i+1}/{len(apps_data)}] {app_name} ({app_id}): {len(reviews)} reviews")

        perf = crawler.extract_perf_reviews(
            reviews, model=args.model, base_url=args.base_url,
            api_key=args.api_key, batch_size=args.batch_size,
        )

        app_dict = dict(app)
        app_dict["perf_reviews"] = perf
        perf_results.append(app_dict)
        total_reviews += len(reviews)
        total_perf += len(perf)
        print(f"  -> {len(perf)}/{len(reviews)} performance-related\n")
        time.sleep(0.3)

    perf_file = output_dir / "perf_reviews.json"
    with open(perf_file, "w", encoding="utf-8") as f:
        json.dump(perf_results, f, ensure_ascii=False, indent=2)

    print(f"Done! {total_perf}/{total_reviews} performance reviews from {len(apps_data)} apps")
    print(f"Saved to: {perf_file}")


def main():
    parser = argparse.ArgumentParser(description="Collect app data and extract performance reviews")
    parser.add_argument("--uri", default=DEFAULT_URI, help="Ranking URI")
    parser.add_argument("--app-ids", nargs="+", help="Specific app IDs")
    parser.add_argument("--max-pages", type=int, default=5, help="Max ranking pages (default: 5)")
    parser.add_argument("--max-review-pages", type=int, default=5, help="Max review pages per app (default: 5)")
    parser.add_argument("--delay", type=float, default=2.0, help="Delay between apps (default: 2.0)")
    parser.add_argument("--output-dir", default=None, help="Output directory (default: data/market_data)")
    parser.add_argument("--base-url", default="https://aihubmix.com/v1", help="LLM API base URL")
    parser.add_argument("--model", default="deepseek-v4-flash", help="LLM model name")
    parser.add_argument("--api-key", default=os.getenv("LLM_API_KEY", ""), help="LLM API key")
    parser.add_argument("--batch-size", type=int, default=15, help="Reviews per LLM call (default: 30)")
    parser.add_argument("--perf-only", action="store_true",
                        help="Only extract perf reviews from existing all_apps.json, skip crawling")
    args = parser.parse_args()

    if not args.api_key:
        print("Error: --api-key required. Set LLM_API_KEY env or pass --api-key")
        return

    output_dir = Path(args.output_dir) if args.output_dir else OUTPUT_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    crawler = HuaweiAppCrawler()

    if args.perf_only:
        combined_file = output_dir / "all_apps.json"
        if not combined_file.exists():
            print(f"Error: {combined_file} not found. Run without --perf-only first.")
            return
        apps_data = json.loads(combined_file.read_text(encoding="utf-8"))
        extract_perf_reviews(crawler, apps_data, args, output_dir)
        return

    app_ids = list(args.app_ids or [])

    # Step 1: Get app IDs from ranking
    if args.uri:
        print(f"Fetching app IDs from ranking URI: {args.uri}")
        ranking_ids = crawler.get_ranking_apps(args.uri, max_pages=args.max_pages)
        print(f"Found {len(ranking_ids)} app IDs from ranking")
        app_ids = list(set(app_ids + ranking_ids))

        ids_file = output_dir / "app_ids.json"
        with open(ids_file, "w", encoding="utf-8") as f:
            json.dump(app_ids, f, ensure_ascii=False, indent=2)
        print(f"App IDs saved to: {ids_file}")

    print(f"\nCollecting details for {len(app_ids)} apps...\n")
    results = []

    for i, app_id in enumerate(app_ids):
        print(f"[{i+1}/{len(app_ids)}] {app_id}", end=" ... ")

        app_info = crawler.get_app_detail(app_id)
        if not app_info:
            print("FAILED")
            continue

        reviews = crawler.get_app_reviews(app_id, max_pages=args.max_review_pages)
        app_info.reviews = reviews
        results.append(app_info)

        out_file = output_dir / f"{app_id}.json"
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(app_info.to_dict(), f, ensure_ascii=False, indent=2)
        print(f"OK ({app_info.app_name}, {len(reviews)} reviews)")

        if i < len(app_ids) - 1:
            time.sleep(args.delay)

    combined_file = output_dir / "all_apps.json"
    with open(combined_file, "w", encoding="utf-8") as f:
        json.dump([a.to_dict() for a in results], f, ensure_ascii=False, indent=2)
    print(f"\nCollected {len(results)}/{len(app_ids)} apps -> {combined_file}")

    # Step 2: Extract performance reviews
    extract_perf_reviews(crawler, [a.to_dict() for a in results], args, output_dir)


if __name__ == "__main__":
    main()
