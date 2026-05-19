import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";

import { getRepoRoot } from "../../../lib/repoPaths";

export const runtime = "nodejs";

type AppInfo = {
  app_id: string;
  app_name: string;
  category: string;
  rating: number;
  download_count: number;
};

export async function GET() {
  try {
    const root = getRepoRoot();
    const dataDir = path.join(root, "data", "market_data");

    // 读取所有 C*.json 文件
    const files = readdirSync(dataDir)
      .filter((f) => f.startsWith("C") && f.endsWith(".json"))
      .sort();

    const apps: AppInfo[] = [];

    for (const file of files) {
      try {
        const filePath = path.join(dataDir, file);
        const content = readFileSync(filePath, "utf-8");
        const data = JSON.parse(content);

        apps.push({
          app_id: data.app_id || "",
          app_name: data.app_name || "",
          category: data.category || "",
          rating: data.rating || 0,
          download_count: data.download_count || 0,
        });
      } catch (err) {
        console.error(`Failed to parse ${file}:`, err);
      }
    }

    return new Response(JSON.stringify({ apps }), {
      headers: { "content-type": "application/json" },
    });
  } catch (error) {
    return new Response(JSON.stringify({ error: String(error) }), {
      status: 500,
      headers: { "content-type": "application/json" },
    });
  }
}
