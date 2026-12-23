"""米哈游招聘（jobs.mihoyo.com）适配器。

侦察结论（2026-12-23）：
- 前端为 SPA，列表数据来自公开 JSON 接口，无签名、无需登录：
  POST https://ats.openout.mihoyo.com/ats-portal/v1/job/list
- 请求体：channelDetailIds=[1]（社招渠道）, hireType=0（社招）, pageNo, pageSize
- 响应：data.list[]、data.total；岗位字段 id / title / addressDetailList[].addressDetail /
  competencyType / projectName
- 请求头里的 Release-Tag 取首页 <meta name="version">，页面发版后会变，运行时现取
"""

from __future__ import annotations

import re
import time

import requests

SLUG = "mihoyo"
HOME_URL = "https://jobs.mihoyo.com/"
API_URL = "https://ats.openout.mihoyo.com/ats-portal/v1/job/list"
PAGE_SIZE = 100
PAGE_DELAY = 0.8
UA = "CheeseHunter/0.1 (personal job watch; +https://github.com/)"


def _release_tag(session: requests.Session) -> str:
    """从首页 meta 取当前前端版本号作为 Release-Tag；取不到就用空串。"""
    try:
        r = session.get(HOME_URL, timeout=20)
        m = re.search(r'<meta\s+name="version"\s+content="([^"]+)"', r.text)
        if m:
            return m.group(1)
    except requests.RequestException:
        pass
    return ""


def fetch(cfg: dict) -> dict:
    """抓取米哈游全部社招岗位，返回 {status, jobs, error, fetched}。"""
    session = requests.Session()
    session.headers.update({
        "User-Agent": UA,
        "Origin": "https://jobs.mihoyo.com",
        "Referer": HOME_URL,
        "current-request": "request",
        "Accept-Language": "zh-CN",
    })
    tag = _release_tag(session)
    if tag:
        session.headers["Release-Tag"] = tag

    raw_jobs: list[dict] = []
    total = None
    page = 1
    try:
        while True:
            payload = {
                "channelDetailIds": [1],
                "hireType": 0,
                "pageNo": page,
                "pageSize": PAGE_SIZE,
            }
            r = session.post(API_URL, json=payload, timeout=30)
            r.raise_for_status()
            body = r.json()
            if body.get("code") != 0 or not isinstance(body.get("data"), dict):
                return {"status": "degraded", "jobs": [], "fetched": 0,
                        "error": f"接口返回异常: code={body.get('code')} {body.get('message', '')}"[:200]}
            data = body["data"]
            items = data.get("list") or []
            total = data.get("total", 0)
            for it in items:
                addresses = [a.get("addressDetail", "") for a in (it.get("addressDetailList") or [])]
                location = "、".join(dict.fromkeys(a for a in addresses if a))
                raw_jobs.append({
                    "native_id": it.get("id"),
                    "title": it.get("title", ""),
                    "category": it.get("competencyType") or None,
                    "location": location,
                    "employment": it.get("projectName") or "社会招聘",
                    "url": f"https://jobs.mihoyo.com/#/position/{it.get('id')}",
                })
            if not items or len(raw_jobs) >= total:
                break
            page += 1
            time.sleep(PAGE_DELAY)
    except (requests.RequestException, ValueError) as exc:
        return {"status": "degraded", "jobs": [], "fetched": len(raw_jobs), "error": str(exc)[:200]}

    if not raw_jobs:
        return {"status": "degraded", "jobs": [], "fetched": 0, "error": "列表为空"}
    return {"status": "ok", "jobs": raw_jobs, "fetched": len(raw_jobs), "error": None}