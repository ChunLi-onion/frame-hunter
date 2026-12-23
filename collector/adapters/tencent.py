"""腾讯招聘（careers.tencent.com）适配器。

侦察结论（2026-12-23）：
- 公开查询接口，GET，无签名、无需登录：
  https://careers.tencent.com/tencentcareer/api/post/Query
- 参数：countryId=1, area=cn, language=zh-cn, pageIndex, pageSize（最大 100）
- 响应：Data.Count、Data.Posts[]；岗位字段 PostId / RecruitPostName / LocationName /
  CategoryName / BGName / PostURL
- 接口不区分社招校招（该站为社招站），用工类型统一按“社招”处理
"""

from __future__ import annotations

import time

import requests

SLUG = "tencent"
API_URL = "https://careers.tencent.com/tencentcareer/api/post/Query"
PAGE_SIZE = 100
PAGE_DELAY = 0.6
UA = "CheeseHunter/0.1 (personal job watch; +https://github.com/)"


def fetch(cfg: dict) -> dict:
    """抓取腾讯招聘全部岗位，返回 {status, jobs, error, fetched}。"""
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Referer": "https://careers.tencent.com/"})

    params = {
        "timestamp": "1",
        "countryId": "1",
        "cityId": "",
        "bgIds": "",
        "productId": "",
        "categoryId": "",
        "parentCategoryId": "",
        "attrId": "",
        "keyword": "",
        "pageIndex": 1,
        "pageSize": PAGE_SIZE,
        "language": "zh-cn",
        "area": "cn",
    }
    raw_jobs: list[dict] = []
    processed = 0
    page = 1
    bg_include = cfg.get("bg_include") or []
    try:
        while True:
            params["pageIndex"] = page
            r = session.get(API_URL, params=params, timeout=30)
            r.raise_for_status()
            body = r.json()
            if body.get("Code") != 200 or not isinstance(body.get("Data"), dict):
                return {"status": "degraded", "jobs": [], "fetched": len(raw_jobs),
                        "error": f"接口返回异常: Code={body.get('Code')}"[:200]}
            data = body["Data"]
            posts = data.get("Posts") or []
            count = data.get("Count", 0)
            processed += len(posts)
            for it in posts:
                if bg_include and it.get("BGName") not in bg_include:
                    continue
                url = (it.get("PostURL") or "").replace("http://", "https://")
                raw_jobs.append({
                    "native_id": it.get("PostId"),
                    "title": it.get("RecruitPostName", ""),
                    "category": it.get("CategoryName") or None,
                    "location": it.get("LocationName", ""),
                    "employment": "社招",
                    "url": url,
                    "published_at": it.get("LastUpdateTime"),
                })
            if not posts or processed >= count:
                break
            page += 1
            time.sleep(PAGE_DELAY)
    except (requests.RequestException, ValueError) as exc:
        return {"status": "degraded", "jobs": [], "fetched": len(raw_jobs), "error": str(exc)[:200]}

    if not raw_jobs:
        return {"status": "degraded", "jobs": [], "fetched": 0, "error": "列表为空"}
    return {"status": "ok", "jobs": raw_jobs, "fetched": len(raw_jobs), "error": None}