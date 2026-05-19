"""Web API script for generating tasks from app market data."""

import argparse
import json
import os
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from market_crawler.models import AppMarketInfo
from task_generator import TaskGeneratorAgent


def main():
    parser = argparse.ArgumentParser(description="Generate tasks for app testing")
    parser.add_argument("--app-id", required=True, help="App ID (e.g., C100404489)")
    parser.add_argument(
        "--num-tasks", type=int, default=5, help="Number of tasks to generate"
    )
    parser.add_argument(
        "--base-url",
        default="https://aihubmix.com/v1",
        help="LLM API base URL",
    )
    parser.add_argument("--model", default="gpt-4o", help="Model name")
    parser.add_argument(
        "--api-key",
        default=os.getenv("LLM_API_KEY", ""),
        help="API key",
    )

    args = parser.parse_args()

    # Load app data
    data_file = project_root / "data" / "market_data" / f"{args.app_id}.json"

    if not data_file.exists():
        result = {
            "success": False,
            "error": f"App data file not found: {args.app_id}",
            "tasks": [],
        }
        print(json.dumps(result, ensure_ascii=False))
        sys.exit(1)

    try:
        with open(data_file, "r", encoding="utf-8") as f:
            app_data = json.load(f)

        app_info = AppMarketInfo.from_dict(app_data)
    except Exception as e:
        result = {
            "success": False,
            "error": f"Failed to load app data: {str(e)}",
            "tasks": [],
        }
        print(json.dumps(result, ensure_ascii=False))
        sys.exit(1)

    # Generate tasks
    try:
        agent = TaskGeneratorAgent(
            base_url=args.base_url,
            model=args.model,
            api_key=args.api_key,
            verbose=False,  # Disable verbose for web API
        )

        tasks = agent.generate_tasks(app_info, num_tasks=args.num_tasks)

        result = {
            "success": True,
            "app_id": app_info.app_id,
            "app_name": app_info.app_name,
            "tasks": tasks,
            "num_tasks": len(tasks),
            "review_summary":agent.review_summary
        }

        print(json.dumps(result, ensure_ascii=False))
        sys.exit(0)

    except Exception as e:
        result = {
            "success": False,
            "error": f"Task generation failed: {str(e)}",
            "tasks": [],
        }
        print(json.dumps(result, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
