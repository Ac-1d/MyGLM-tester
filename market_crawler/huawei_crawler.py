"""
Huawei AppGallery crawler using API.
"""

import json
import time
import uuid
from typing import Dict, List, Optional
from urllib.parse import quote

import re
import requests

from .models import AppMarketInfo, Review


class HuaweiAppCrawler:
    """Crawler for Huawei AppGallery."""

    BASE_URL = "https://web-drcn.hispace.dbankcloud.com/edge/uowap/index"
    AUTH_URL = "https://web-drcn.hispace.dbankcloud.com/edge/webedge/getInterfaceCode"

    def __init__(self, session: Optional[requests.Session] = None):
        """
        Initialize crawler.

        Args:
            session: Optional requests session for connection pooling
        """
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "zh-CN,zh;q=0.9",
                "Referer": "https://appgallery.huawei.com/",
                "Origin": "https://appgallery.huawei.com",
            }
        )
        self.identity_id = None
        self.interface_code = None
        self.interface_code_expires = 0

    def _get_auth_headers(self) -> Dict[str, str]:
        """Get authentication headers (Identity-Id and Interface-Code)."""
        current_time = time.time()

        # Refresh interface code if expired (valid for 15 minutes)
        if not self.interface_code or current_time >= self.interface_code_expires:
            self._refresh_auth()

        return {
            "Identity-Id": self.identity_id,
            "Interface-Code": self.interface_code,
        }

    def _refresh_auth(self):
        """Refresh authentication tokens."""
        try:
            # Generate a unique Identity-Id (UUID without dashes)
            self.identity_id = uuid.uuid4().hex

            # Step 1: Call getInterfaceCode with Interface-Code = "null"
            timestamp_ms = str(int(time.time() * 1000))
            null_interface_code = f"null_{timestamp_ms}"

            response = self.session.post(
                self.AUTH_URL,
                json={},
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "Identity-Id": self.identity_id,
                    "Interface-Code": null_interface_code,
                },
                timeout=10,
            )
            response.raise_for_status()

            # Step 2: Get JWT token from response
            jwt_token = response.json()

            # Step 3: Create Interface-Code for subsequent requests: JWT_timestamp
            timestamp_ms = str(int(time.time() * 1000))
            self.interface_code = f"{jwt_token}_{timestamp_ms}"

            # JWT tokens are valid for 15 minutes
            self.interface_code_expires = time.time() + 14 * 60  # 14 minutes to be safe

            print(f"Auth refreshed: Identity-Id={self.identity_id[:8]}...")

        except Exception as e:
            print(f"Failed to refresh auth: {e}")
            raise

    def get_app_detail(self, app_id: str) -> Optional[AppMarketInfo]:
        """
        Get application details from Huawei AppGallery.

        Args:
            app_id: Application ID (e.g., "C100404489")

        Returns:
            AppMarketInfo object or None if failed
        """
        try:
            # Get auth headers
            auth_headers = self._get_auth_headers()

            # Construct API URL
            params = {
                "method": "internal.getTabDetail",
                "serviceType": "20",
                "reqPageNum": "1",
                "maxResults": "25",
                "uri": f"app|{app_id}",
                "currentUrl": quote(f"https://appgallery.huawei.com/app/{app_id}"),
                "appid": app_id,
                "locale": "zh",
            }

            # Merge auth headers with session headers
            headers = {**self.session.headers, **auth_headers}

            response = self.session.get(
                self.BASE_URL, params=params, headers=headers, timeout=10
            )
            response.raise_for_status()

            data = response.json()

            # Parse response
            if not data.get("layoutData"):
                print(f"No layoutData found for app {app_id}")
                return None

            layout_data = data["layoutData"]

            # Extract basic info and reviews
            app_info = self._extract_app_info(layout_data, app_id)
            reviews = self._extract_reviews(layout_data)
            app_info.reviews = reviews

            return app_info

        except requests.RequestException as e:
            print(f"Request failed for app {app_id}: {e}")
            return None
        except Exception as e:
            print(f"Error parsing app {app_id}: {e}")
            return None

    def _extract_app_info(self, layout_data: List[Dict], app_id: str) -> AppMarketInfo:
        """Extract app information from layout data."""
        app_name = ""
        package_name = ""
        category = ""
        description = ""
        features = []
        rating = 0.0
        screenshots = []
        download_count = 0
        version = ""
        update_date = None
        developer = ""
        size = ""

        for section in layout_data:
            if not isinstance(section, dict):
                continue

            data_list = section.get("dataList", [])
            if not isinstance(data_list, list):
                continue

            for item in data_list:
                if not isinstance(item, dict):
                    continue

                # App name and basic info
                if "name" in item and not app_name:
                    app_name = re.sub(r"[（(].*?[）)]", "", item["name"])
                if "package" in item and not package_name:
                    package_name = item["package"]
                if "categoryName" in item and not category:
                    category = item["categoryName"]

                # Description
                if "appIntro" in item and not description:
                    description = item["appIntro"]

                # Rating
                if "stars" in item and rating == 0.0:
                    try:
                        rating = float(item["stars"])
                    except (ValueError, TypeError):
                        pass

                # Download count from dedicated fields
                if ("downCount" in item or "downloadCount" in item) and download_count == 0:
                    count_str = item.get("downCount") or item.get("downloadCount", "")
                    download_count = self._parse_download_count(str(count_str))

                # Screenshots
                if "appPics" in item and not screenshots:
                    pics = item["appPics"]
                    if isinstance(pics, list):
                        screenshots = [pic.get("url", "") for pic in pics if isinstance(pic, dict) and pic.get("url")]

                # Version info
                if "versionName" in item and not version:
                    version = item["versionName"]
                if "releaseDate" in item and not update_date:
                    update_date = item["releaseDate"]

                # Developer
                if "provider" in item and not developer:
                    developer = item["provider"]
                elif "developerName" in item and not developer:
                    developer = item["developerName"]

                # Size
                if "size" in item and not size:
                    size = str(item["size"])

        return AppMarketInfo(
            app_id=app_id,
            app_name=app_name,
            package_name=package_name,
            category=category,
            description=description,
            features=features,
            reviews=[],
            rating=rating,
            screenshots=screenshots,
            download_count=download_count,
            version=version,
            update_date=update_date,
            developer=developer,
            size=size,
        )

    def _extract_reviews(self, layout_data: List[Dict]) -> List[Review]:
        """Extract reviews from layout data."""
        reviews = []
        for section in layout_data:
            if not isinstance(section, dict):
                continue
            data_list = section.get("dataList", [])
            for item in data_list:
                if not isinstance(item, dict):
                    continue
                # Check direct commentList
                for comment in item.get("commentList", []):
                    review = self._parse_review(comment)
                    if review:
                        reviews.append(review)
                # Check nested list -> commentList
                for list_item in item.get("list", []):
                    if isinstance(list_item, dict):
                        for comment in list_item.get("commentList", []):
                            review = self._parse_review(comment)
                            if review:
                                reviews.append(review)
        return reviews

    REVIEW_API_URL = "https://web-drcn.hispace.dbankcloud.com/edge/uowap/index"

    def get_app_reviews(
        self, app_id: str, page: int = 1, max_results: int = 25, max_pages: int = 5
    ) -> List[Review]:
        """
        Get application reviews using the commmentList3 API with pagination.

        Args:
            app_id: Application ID
            page: Starting page number (1-indexed)
            max_results: Maximum results per page (max 25)
            max_pages: Maximum number of pages to fetch

        Returns:
            List of Review objects
        """
        all_reviews = []
        seen_contents = set()

        for current_page in range(page, page + max_pages):
            try:
                auth_headers = self._get_auth_headers()

                params = {
                    "method": "internal.user.commenList3",
                    "serviceType": "20",
                    "reqPageNum": str(current_page),
                    "maxResults": str(max_results),
                    "appid": app_id,
                    "locale": "zh",
                    "version": "10.0.0",
                    "zone": "",
                }

                headers = {**self.session.headers, **auth_headers}

                response = self.session.get(
                    self.REVIEW_API_URL, params=params, headers=headers, timeout=10
                )
                response.raise_for_status()

                data = response.json()

                # commmentList3 returns {rtnCode, totalPages, count, list: [...]}
                if data.get("rtnCode") != 0:
                    print(f"  API error at page {current_page}: rtnCode={data.get('rtnCode')}")
                    break

                comment_list = data.get("list", [])
                reviews = []
                for comment in comment_list:
                    review = self._parse_review(comment)
                    if review and review.content not in seen_contents:
                        reviews.append(review)
                        seen_contents.add(review.content)

                if not reviews:
                    if comment_list:
                        print(f"  Page {current_page}: all {len(comment_list)} reviews are duplicates, stopping")
                    else:
                        print(f"  Page {current_page}: empty list from API, stopping")
                    break

                all_reviews.extend(reviews)
                total = data.get("totalPages", "?")
                print(f"  Page {current_page}/{total}: got {len(reviews)} reviews (total: {len(all_reviews)})")

                total_pages = data.get("totalPages", 0)
                if current_page >= total_pages:
                    print(f"  Reached last page ({total_pages}), stopping")
                    break

                time.sleep(0.5)

            except Exception as e:
                print(f"  Error fetching reviews page {current_page} for {app_id}: {e}")
                break

        return all_reviews

    def _parse_review(self, item: Dict) -> Optional[Review]:
        """Parse review from item data."""
        try:
            content = item.get("content") or item.get("commentInfo", "")
            if not content:
                return None

            author = item.get("nickName") or item.get("userName", "Anonymous")
            rating = float(item.get("rating") or item.get("stars", 0))
            date = item.get("date") or item.get("commentTime") or item.get("operTime")
            helpful_count = int(item.get("usefulCount") or item.get("helpfulCount") or item.get("approveCounts", 0))

            return Review(
                author=author,
                rating=rating,
                content=content,
                date=date,
                helpful_count=helpful_count,
            )
        except Exception:
            return None

    def _parse_download_count(self, count_str: str) -> int:
        """Parse download count string to integer."""
        if not count_str:
            return 0

        try:
            count_str = str(count_str).strip().lower()
        except Exception:
            return 0

        # Handle Chinese units
        if "亿" in count_str:
            try:
                # Extract number before 亿
                num_str = count_str.split("亿")[0].strip()
                # Remove non-numeric characters except decimal point
                num_str = ''.join(c for c in num_str if c.isdigit() or c == '.')
                if num_str:
                    num = float(num_str)
                    return int(num * 100_000_000)
            except (ValueError, IndexError):
                pass

        if "万" in count_str:
            try:
                num_str = count_str.split("万")[0].strip()
                num_str = ''.join(c for c in num_str if c.isdigit() or c == '.')
                if num_str:
                    num = float(num_str)
                    return int(num * 10_000)
            except (ValueError, IndexError):
                pass

        # Handle English units
        if "m" in count_str or "million" in count_str:
            try:
                num_str = count_str.replace("m", "").replace("million", "").strip()
                num_str = ''.join(c for c in num_str if c.isdigit() or c == '.')
                if num_str:
                    num = float(num_str)
                    return int(num * 1_000_000)
            except ValueError:
                pass

        if "k" in count_str or "thousand" in count_str:
            try:
                num_str = count_str.replace("k", "").replace("thousand", "").strip()
                num_str = ''.join(c for c in num_str if c.isdigit() or c == '.')
                if num_str:
                    num = float(num_str)
                    return int(num * 1_000)
            except ValueError:
                pass

        # Try direct conversion
        try:
            num_str = ''.join(c for c in count_str if c.isdigit())
            if num_str:
                return int(num_str)
        except ValueError:
            pass

        return 0

    def get_ranking_apps(self, uri: str, max_pages: int = 5) -> List[str]:
        """
        Get app IDs from ranking/list page.

        Args:
            uri: Ranking URI (e.g., "1ca1964fe0c343cbab12f94d6dc5ef7e")
            max_pages: Maximum pages to fetch

        Returns:
            List of app IDs
        """
        app_ids = []

        for page in range(1, max_pages + 1):
            try:
                auth_headers = self._get_auth_headers()

                params = {
                    "method": "internal.getTabDetail",
                    "serviceType": "20",
                    "reqPageNum": str(page),
                    "uri": uri,
                    "maxResults": "25",
                    "locale": "zh",
                }

                headers = {**self.session.headers, **auth_headers}

                response = self.session.get(
                    self.BASE_URL, params=params, headers=headers, timeout=10
                )
                response.raise_for_status()

                data = response.json()

                # Extract app IDs from layoutData
                if "layoutData" in data:
                    for section in data["layoutData"]:
                        if not isinstance(section, dict):
                            continue
                        for item in section.get("dataList", []):
                            if isinstance(item, dict) and "appid" in item:
                                app_ids.append(item["appid"])

                # Check if there are more pages
                has_next = data.get("hasNextPage", False)
                if not has_next:
                    break

                print(f"Page {page}: collected {len(app_ids)} app IDs so far")

            except Exception as e:
                print(f"Error fetching page {page}: {e}")
                break

        return list(set(app_ids))  # Remove duplicates

    def batch_collect(
        self, app_ids: List[str], delay: float = 2.0, include_reviews: bool = True,
        max_review_pages: int = 5,
    ) -> List[AppMarketInfo]:
        """
        Batch collect app information.

        Args:
            app_ids: List of application IDs
            delay: Delay between requests (seconds)
            include_reviews: Whether to collect reviews
            max_review_pages: Maximum pages of reviews per app

        Returns:
            List of AppMarketInfo objects
        """
        results = []

        for i, app_id in enumerate(app_ids):
            print(f"Collecting {i + 1}/{len(app_ids)}: {app_id}")

            app_info = self.get_app_detail(app_id)
            if app_info:
                if include_reviews:
                    reviews = self.get_app_reviews(app_id, max_pages=max_review_pages)
                    app_info.reviews = reviews

                results.append(app_info)

            # Rate limiting
            if i < len(app_ids) - 1:
                time.sleep(delay)

        return results

    PERF_PROMPT = """\
你是一个移动应用评论分析专家。请从以下评论中提取**应用本身的性能问题**。

性能问题的定义：用户操作应用时，由于客户端本地执行表现导致的体验问题。

允许的 issue 类型（必须严格从以下选择）：
- 闪退/崩溃：应用直接关闭或报错退出
- 黑屏/白屏/空白：页面显示为黑色、白色或没有任何内容
- 卡顿/无响应/卡死：点击后没有反应，界面冻结
- 加载慢/加载不出来：页面或内容长时间加载未完成
- 网络超时/网络错误：提示连接超时、网络异常（仅限应用网络层问题）

以下情况**不算**性能问题，请丢弃：
- 登录/认证相关：无法登录、登录失败、验证码收不到、人脸识别失败、自动退出登录、身份认证失败
- 业务逻辑/功能bug：订单无法取消、屏蔽失效、设置不生效、内容丢失、绑定失败、评论消失、自动跳转
- 服务端限制：消息发送频繁、服务器繁忙、404错误、接口返回错误
- 权限/存储问题：导出失败、保存失败、下载失败（除非是下载速度慢）
- 第三方问题：短信收不到、支付失败、广告加载失败
- 纯功能建议、UI设计、内容质量的评论
- 没有提到具体页面的泛泛评论（如"太卡了"、"老闪退"）

重要规则：
- 一条评论如果涉及多个页面的不同问题，可以拆分成多条记录
- 每条记录必须同时包含 action 和 symptom，两者严格分离：
  - action：从评论原文中提取用户执行的操作，去掉所有现象描述。格式为"打开{{应用}}APP，{{具体操作}}"，不超过30字。不要包含"卡顿"、"无法加载"、"闪退"等问题词汇，也不要包含时间描述（如"30分钟"、"半天"）。
  - symptom：从原文提炼用户观察到的现象描述，保留问题症状（如"页面一直转圈"、"界面变黑无画面"）。
- issue 必须严格从允许的列表中选择，禁止自创类别
- page 必须能定位到具体的功能模块，禁止以下泛称：应用整体、某些页面、任意页面、应用启动、启动页、应用首页（当作为泛称使用时）
- 排除由更新/升级/安装/卸载重装触发的问题（如"更新后首次打开闪退"、"安装时进度缓慢"），但保留具体页面内的性能问题（如"打开京东农场后加载慢"）

请以JSON数组格式返回，每条包含：
- index：评论索引（0-based）
- page：具体页面/功能名
- issue：必须从允许的 issue 类型中选择
- action：干净的操作指令（只描述做什么，不描述出现什么问题）
- symptom：现象描述（用户观察到了什么问题）

如果没有符合条件的评论则返回空数组 []。只返回JSON，不要其他文字。

示例：
[{{"index": 0, "page": "京东农场", "issue": "加载慢", "action": "打开京东APP，点击京东农场入口", "symptom": "页面一直转圈，超过10秒仍无法加载"}}, {{"index": 3, "page": "打卡录视频", "issue": "黑屏", "action": "打开钉钉APP，点击打卡后录制视频", "symptom": "界面突然变黑无画面，退出重进无效"}}]

评论列表：
{reviews}
"""

    def extract_perf_reviews(
        self, reviews: list[dict], model: str = "glm-4-flash",
        base_url: str = "https://aihubmix.com/v1", api_key: str = "",
        batch_size: int = 30,
    ) -> list[dict]:
        """
        Extract actionable performance-related reviews using LLM.
        Only keeps reviews that mention a specific page or feature.

        Returns:
            List of review dicts with added 'page' and 'issue' fields
        """
        from openai import OpenAI

        key = api_key or ""
        if not key:
            raise ValueError("api_key is required for LLM extraction")

        client = OpenAI(base_url=base_url, api_key=key, timeout=120.0)
        perf_reviews = []

        for start in range(0, len(reviews), batch_size):
            batch = reviews[start:start + batch_size]
            review_texts = []
            for i, r in enumerate(batch):
                content = r.content if hasattr(r, 'content') else r.get("content", "")
                rating = r.rating if hasattr(r, 'rating') else r.get("rating", "?")
                review_texts.append(f"[{i}] (评分{rating}星) {content}")

            prompt = self.PERF_PROMPT.format(reviews="\n".join(review_texts))

            try:
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0,
                    # max_tokens=500,
                )
                text = resp.choices[0].message.content.strip()
                import re
                # Extract JSON array — raw_decode handles trailing text after ].
                m = re.search(r'\[[\s\S]*\]', text)
                items = []
                if m:
                    try:
                        decoder = json.JSONDecoder()
                        items, _ = decoder.raw_decode(m.group())
                    except Exception:
                        items = []
                if isinstance(items, list):
                    for item in items:
                        if isinstance(item, dict):
                            idx = item.get("index", -1)
                            if 0 <= idx < len(batch):
                                r = batch[idx]
                                entry = r.to_dict() if hasattr(r, 'to_dict') else dict(r) if isinstance(r, dict) else {"content": str(r)}
                                entry["page"] = item.get("page", "")
                                entry["issue"] = item.get("issue", "")
                                entry["action"] = item.get("action", "")
                                entry["symptom"] = item.get("symptom", "")
                                perf_reviews.append(entry)

                print(f"  Batch {start}-{start + len(batch) - 1}: found {len(items) if isinstance(items, list) else 0} actionable perf reviews")
            except Exception as e:
                print(f"  Batch {start}-{start + len(batch) - 1}: error - {e}")

        # Post-filter: remove entries with vague page names
        vague_keywords = ["应用整体", "应用启动", "启动页", "某些页面", "任意页面","应用操作","应用界面"]
        filtered = []
        for r in perf_reviews:
            page = r.get("page", "")
            if not any(kw in page for kw in vague_keywords):
                filtered.append(r)

        print(f"  filter {len(perf_reviews)-len(filtered)} reviews.")
        return filtered
