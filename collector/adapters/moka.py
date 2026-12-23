"""Moka 招聘门户适配器（app.mokahr.com/social-recruitment/...）。

侦察结论（2026-12-23）：
- 页面为前端渲染，岗位列表接口响应是 AES 加密串（带 necromancer 字段），无法直连。
- 改走浏览器：在列表页点开“职位搜索”，按配置里的关键词逐个搜索（回车触发），
  等结果刷新后从 DOM 卡片读取：href（#/job/<uuid>）与卡片文本
  “急 <标题> 发布于 <日期> 全职 全职 | <类别> | <城市> 岗位职责：...”
- 搜索结果为空时页面显示 “0 结果”，不会清掉旧卡片，所以按文本里含“发布于”过滤。

配置（companies.yaml）：
  adapter: moka
  site_url: https://app.mokahr.com/social-recruitment/hypergryph/26325?locale=zh-CN#/jobs
  detail_url: https://app.mokahr.com/social-recruitment/hypergryph/26325?locale=zh-CN#/job/{id}
  queries: [引擎, 渲染, 技术美术, 着色器, 图形, Shader, Vulkan, GPU]
"""

from __future__ import annotations

import os
import re
import time

SLUG = "moka"
DEFAULT_QUERIES = ["引擎", "渲染", "图形", "技术美术", "着色器", "Shader", "Vulkan", "GPU", "Rendering", "Graphics"]
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0")

_READ_CARDS_JS = """
() => Array.from(document.querySelectorAll('a[href*="#/job/"]')).map(a => {
  const t = (a.innerText || '').replace(/\\s+/g, ' ').trim();
  return {href: a.getAttribute('href') || '', text: t};
})
"""


def _launch(pw):
    env_ch = (os.environ.get("HUNTER_BROWSER_CHANNEL") or "").strip()
    for ch in [env_ch, "msedge", "chrome"]:
        if not ch:
            continue
        try:
            return pw.chromium.launch(channel=ch, headless=True)
        except Exception:
            continue
    return pw.chromium.launch(headless=True)


def _parse_card(text: str, href: str, detail_url: str) -> dict | None:
    if "发布于" not in text or "#/job/" not in href:
        return None
    head, _, rest = text.partition("发布于")
    title = re.sub(r"^急\s*", "", head).strip()
    if not title:
        return None
    jid = href.split("#/job/", 1)[1].split("?")[0].strip("/")
    if not jid:
        return None
    day_m = re.match(r"\s*(\d{4}-\d{2}-\d{2})", rest)
    parts = [p.strip() for p in rest.split("|")]
    category = None
    location = ""
    if len(parts) >= 2:
        category = parts[1].split()[0] if parts[1].split() else None
    if len(parts) >= 3:
        location = parts[2].split()[0] if parts[2].split() else ""
    return {
        "native_id": jid,
        "title": title,
        "category": category,
        "location": location,
        "employment": "社招",
        "url": detail_url.format(id=jid),
        "published_at": day_m.group(1) if day_m else None,
    }


def fetch(cfg: dict) -> dict:
    url = cfg.get("site_url")
    detail_url = cfg.get("detail_url")
    if not url or not detail_url:
        return {"status": "degraded", "jobs": [], "fetched": 0, "error": "缺少 site_url / detail_url 配置"}
    queries = cfg.get("queries") or DEFAULT_QUERIES
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"status": "degraded", "jobs": [], "fetched": 0, "error": "未安装 playwright"}

    found: dict[str, dict] = {}
    try:
        with sync_playwright() as pw:
            browser = _launch(pw)
            ctx = browser.new_context(locale="zh-CN", viewport={"width": 1280, "height": 900}, user_agent=UA)
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(5000)

            # 展开搜索面板
            try:
                page.get_by_text("职位搜索", exact=True).first.click(timeout=8000)
                page.wait_for_timeout(800)
            except Exception:
                pass
            box = page.get_by_placeholder("搜索职位关键词")
            if box.count() == 0:
                ctx.close()
                browser.close()
                return {"status": "degraded", "jobs": [], "fetched": 0, "error": "未找到职位搜索框"}

            for q in queries:
                box.click()
                box.fill(q)
                page.keyboard.press("Enter")
                # Moka 搜索结果刷新有延迟，实测 2 秒偶尔读到上一轮结果，3.2 秒稳定
                page.wait_for_timeout(3200)
                cards = page.evaluate(_READ_CARDS_JS)
                for c in cards:
                    job = _parse_card(c.get("text", ""), c.get("href", ""), detail_url)
                    if job and job["native_id"] not in found:
                        found[job["native_id"]] = job
                time.sleep(0.3)

            ctx.close()
            browser.close()
    except Exception as exc:
        return {"status": "degraded", "jobs": [], "fetched": len(found),
                "error": f"{type(exc).__name__}: {exc}"[:200]}

    jobs = list(found.values())
    if not jobs:
        return {"status": "degraded", "jobs": [], "fetched": 0, "error": "搜索结果为空"}
    return {"status": "ok", "jobs": jobs, "fetched": len(jobs), "error": None}