"""飞书招聘（Feishu ATS）适配器，用于托管在 jobs.feishu.cn 或自定义域名的社招门户。

侦察结论（2026-12-23）：
- 页面是前端渲染，岗位列表来自 POST /api/v1/search/job/posts（每页 limit=10），
  请求带由 JS 生成的 `_signature`，无法用 requests 直接复现，所以走浏览器：
  Playwright 打开列表页，拦截接口响应收集岗位，再点击分页数字翻完所有页。
- 响应 data: {count, job_post_list[]}；每条含 id / title / city_list[].name /
  job_function.name / recruit_type.parent.name（社招/校招）
- 详情页 URL 由配置里的 detail_url 模板拼出。

配置（companies.yaml）：
  adapter: feishu
  site_url: https://lilithgames.jobs.feishu.cn/career
  detail_url: https://lilithgames.jobs.feishu.cn/career/position/{id}/detail
"""

from __future__ import annotations

import os
import time

SLUG = "feishu"
API_MARK = "search/job/posts"
MAX_PAGES = 80
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0")


def _launch(pw):
    """优先用本机已有的 Edge / Chrome，都没有再回退到 Playwright 自带 Chromium。"""
    env_ch = (os.environ.get("HUNTER_BROWSER_CHANNEL") or "").strip()
    for ch in [env_ch, "msedge", "chrome"]:
        if not ch:
            continue
        try:
            return pw.chromium.launch(channel=ch, headless=True)
        except Exception:
            continue
    return pw.chromium.launch(headless=True)


def _click_page(page, n: int) -> bool:
    return bool(page.evaluate(
        """(n) => {
          const cands = Array.from(document.querySelectorAll('li, button, a, span, div'))
            .filter(e => (e.innerText || '').trim() === String(n));
          for (const e of cands) { e.click(); return true; }
          return false;
        }""",
        n,
    ))


def fetch(cfg: dict) -> dict:
    """抓取一个飞书招聘门户的全部社招岗位，返回 {status, jobs, error, fetched}。"""
    url = cfg.get("site_url")
    detail_url = cfg.get("detail_url")
    if not url or not detail_url:
        return {"status": "degraded", "jobs": [], "fetched": 0, "error": "缺少 site_url / detail_url 配置"}

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"status": "degraded", "jobs": [], "fetched": 0, "error": "未安装 playwright"}

    items: dict[str, dict] = {}
    total = 0

    try:
        with sync_playwright() as pw:
            browser = _launch(pw)
            ctx = browser.new_context(locale="zh-CN", viewport={"width": 1280, "height": 900}, user_agent=UA)
            page = ctx.new_page()

            def on_resp(resp):
                nonlocal total
                if API_MARK not in resp.url or resp.request.method != "POST":
                    return
                try:
                    data = (resp.json() or {}).get("data") or {}
                except Exception:
                    return
                total = data.get("count", total) or total
                for it in data.get("job_post_list") or []:
                    if it.get("id"):
                        items[str(it["id"])] = it

            page.on("response", on_resp)
            page.goto(url, wait_until="domcontentloaded", timeout=60000)

            # 等首屏接口返回
            deadline = time.time() + 20
            while not items and time.time() < deadline:
                page.wait_for_timeout(500)

            if not items:
                ctx.close()
                browser.close()
                return {"status": "degraded", "jobs": [], "fetched": 0, "error": "首屏岗位列表未加载"}

            # 点击分页数字翻页，直到拿满 total 或连续无增长
            page_n = 2
            stagnant = 0
            while len(items) < total and page_n <= MAX_PAGES:
                before = len(items)
                if not _click_page(page, page_n):
                    break
                page.wait_for_timeout(1300)
                if len(items) == before:
                    # 页签点击未触发新数据（偶发慢加载）：原地补点一次，仍无增长才停下
                    _click_page(page, page_n)
                    page.wait_for_timeout(1500)
                if len(items) == before:
                    stagnant += 1
                else:
                    stagnant = 0
                    page_n += 1
                if stagnant >= 2:
                    break

            ctx.close()
            browser.close()
    except Exception as exc:  # 浏览器启动失败、超时等
        return {"status": "degraded", "jobs": [], "fetched": len(items),
                "error": f"{type(exc).__name__}: {exc}"[:200]}

    raw_jobs: list[dict] = []
    for jid, it in items.items():
        cities = [c.get("name") for c in (it.get("city_list") or []) if c.get("name")]
        rt = it.get("recruit_type") or {}
        parent = (rt.get("parent") or {}).get("name") if isinstance(rt, dict) else None
        job_func = (it.get("job_function") or {}).get("name") if isinstance(it.get("job_function"), dict) else None
        raw_jobs.append({
            "native_id": jid,
            "title": it.get("title", ""),
            "category": job_func or None,
            "location": "/".join(cities),
            "employment": parent or "社招",
            "url": detail_url.format(id=jid),
            "published_at": it.get("publish_time"),
        })

    if not raw_jobs:
        return {"status": "degraded", "jobs": [], "fetched": 0, "error": "列表为空"}
    return {"status": "ok", "jobs": raw_jobs, "fetched": len(raw_jobs), "error": None}