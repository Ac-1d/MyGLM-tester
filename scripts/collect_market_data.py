#!/usr/bin/env python3
"""
Collect app market data from Huawei AppGallery.

Usage:
    # Collect from ranking URI
    python scripts/collect_market_data.py --uri 1ca1964fe0c343cbab12f94d6dc5ef7e

    # Collect specific app IDs
    python scripts/collect_market_data.py --app-ids C100404489 C100000001

    # Collect from ranking and save app IDs only
    python scripts/collect_market_data.py --uri 1ca1964fe0c343cbab12f94d6dc5ef7e --ids-only

    # 批量采集详情（建议先小批量测试）
    python scripts/collect_market_data.py --uri 1ca1964fe0c343cbab12f94d6dc5ef7e --max-pages 2 --delay 2.0
"""

import argparse
import json
import sys
import time
from pathlib import Path

repo_root = Path(__file__).parent.parent
sys.path.insert(0, str(repo_root))

from market_crawler import HuaweiAppCrawler


def main():
    parser = argparse.ArgumentParser(description="Collect Huawei AppGallery data")
    parser.add_argument("--uri", help="Ranking/list URI to collect app IDs from")
    parser.add_argument("--app-ids", nargs="+", help="Specific app IDs to collect")
    parser.add_argument("--max-pages", type=int, default=5, help="Max pages for ranking (default: 5)")
    parser.add_argument("--delay", type=float, default=2.0, help="Delay between requests in seconds (default: 2.0)")
    parser.add_argument("--ids-only", action="store_true", help="Only collect app IDs, don't fetch details")
    parser.add_argument("--max-review-pages", type=int, default=5, help="Max review pages per app (default: 5, up to 125 reviews)")
    parser.add_argument("--output-dir", default="data/market_data", help="Output directory")
    args = parser.parse_args()

    if not args.uri and not args.app_ids:
        parser.print_help()
        sys.exit(1)

    output_dir = repo_root / args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    crawler = HuaweiAppCrawler()
    app_ids = list(args.app_ids or [])

    # Step 1: Collect app IDs from ranking
    if args.uri:
        print(f"Fetching app IDs from ranking URI: {args.uri}")
        ranking_ids = crawler.get_ranking_apps(args.uri, max_pages=args.max_pages)
        print(f"Found {len(ranking_ids)} app IDs from ranking")
        app_ids = list(set(app_ids + ranking_ids))

        # Save app IDs list
        ids_file = output_dir / "app_ids.json"
        with open(ids_file, "w", encoding="utf-8") as f:
            json.dump(app_ids, f, ensure_ascii=False, indent=2)
        print(f"App IDs saved to: {ids_file}")

    if args.ids_only:
        print(f"\nTotal app IDs collected: {len(app_ids)}")
        return

    # Step 2: Batch collect app details
    print(f"\nCollecting details for {len(app_ids)} apps...")
    results = []

    for i, app_id in enumerate(app_ids):
        print(f"[{i+1}/{len(app_ids)}] {app_id}", end=" ... ")

        app_info = crawler.get_app_detail(app_id)
        if app_info:
            results.append(app_info)
            # Save individual file
            out_file = output_dir / f"{app_id}.json"
            with open(out_file, "w", encoding="utf-8") as f:
                json.dump(app_info.to_dict(), f, ensure_ascii=False, indent=2)
            print(f"OK ({app_info.app_name}, {len(app_info.reviews)} reviews)")
        else:
            print("FAILED")

        if i < len(app_ids) - 1:
            time.sleep(args.delay)

    # Save combined results
    combined_file = output_dir / "all_apps.json"
    with open(combined_file, "w", encoding="utf-8") as f:
        json.dump([a.to_dict() for a in results], f, ensure_ascii=False, indent=2)

    print(f"\nDone! Collected {len(results)}/{len(app_ids)} apps")
    print(f"Combined data saved to: {combined_file}")


if __name__ == "__main__":
    main()
