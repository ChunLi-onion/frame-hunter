"""网易游戏招聘（hr.game.163.com）适配器。

侦察结论（2026-12-23）：
- 社会招聘列表页为服务端渲染的 HTML，无需接口、无签名、无需登录：
  GET https://hr.game.163.com/recruit.html?categoryStr=&typeStr=&cityStr=&searchStr=&pageSize=200&pageNumber=N
- 总数在 <br-pagination total="..."> 属性里；每条岗位是 ul.list-body 下的一个 li：
  标题/链接在 a[href*="job-detail.html?id="]，其余字段在 li.list-header 的各个 li 里
  （li-seven 部门、li-two 类别、li-four 地点、li-six 发布时间）
- 详情页跳转 hr.163.com/job-detail.html?id=<id>
"""

from __future__ import annotations

import re
import time

import requests
from bs4 import BeautifulSoup

SLUG = "netease"
LIST_URL = "https://hr.game.163.com/recruit.html"
PAGE_SIZE = 200
PAGE_DELAY = 0.8
UA = "CheeseHunter/0.1 (personal job watch; +https://github.com/)"
ID_RE = re.compile(r"job-detail\.html\?id=(\d+)")


def _parse_page(html: str) -> tuple[list[dict], int | None]:
    soup = BeautifulSoup(html, "html.parser")
    total = None
    pag = soup.find("br-pagination")
    if pag and pag.get("total"):
        try:
            total = int(pag.get("total"))
        except ValueError:
            total = None

    jobs: list[dict] = []
    body = soup.find("ul", class_="list-body")
    if not body:
        return jobs, total
    for li in body.find_all("li", recursive=False):
        head = li.find("ul", class_="list-header")
        link = head.find("a", href=ID_RE) if head else None
        if not head or not link:
            continue
        m = ID_RE.search(link.get("href", ""))
        if not m:
            continue
        native_id = m.group(1)
        # 链接文字里混着“该职位来源于 hr.163.com…”的提示，截掉
        title = link.get_text(" ", strip=True).split("该职位来源于")[0].strip()

        def col_text(cls: str) -> str:
            node = head.find("li", class_=cls)
            return node.get_text(" ", strip=True) if node else ""

        location = col_text("li-four").replace(" ", "")
        category = col_text("li-two") or None
        department = col_text("li-seven") or None
        jobs.append({
            "native_id": native_id,
            "title": title,
            "category": category,
            "location": location,
            "employment": "社会招聘",
            "url": f"https://hr.163.com/job-detail.html?id={native_id}",
            "published_at": col_text("li-six") or None,
            "_department": department,
        })
    return jobs, total


def fetch(cfg: dict) -> dict:
    """抓取网易游戏社招全部岗位，返回 {status, jobs, error, fetched}。"""
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Referer": "https://hr.game.163.com/"})

    params = {
        "categoryStr": "",
        "typeStr": "",
        "cityStr": "",
        "searchStr": "",
        "pageSize": PAGE_SIZE,
        "pageNumber": 1,
    }
    raw_jobs: list[dict] = []
    seen: set[str] = set()
    page = 1
    total = None
    try:
        while True:
            params["pageNumber"] = page
            r = session.get(LIST_URL, params=params, timeout=40)
            r.raise_for_status()
            items, total = _parse_page(r.text)
            for it in items:
                if it["native_id"] in seen:
                    continue
                seen.add(it["native_id"])
                raw_jobs.append(it)
            if not items:
                break
            if total is not None and len(raw_jobs) >= total:
                break
            if total is None and len(items) < PAGE_SIZE:
                break
            page += 1
            time.sleep(PAGE_DELAY)
    except (requests.RequestException, ValueError) as exc:
        return {"status": "degraded", "jobs": [], "fetched": len(raw_jobs), "error": str(exc)[:200]}

    if not raw_jobs:
        return {"status": "degraded", "jobs": [], "fetched": 0, "error": "列表为空"}
    # 去掉内部辅助字段
    for it in raw_jobs:
        it.pop("_department", None)
    return {"status": "ok", "jobs": raw_jobs, "fetched": len(raw_jobs), "error": None}