"""Hunter 采集入口：遍历公司 → 抓取 → 过滤 → 与上一版对比 → 写 data/jobs.json。

用法：
    python collector/main.py            # 正常采集（公司之间间隔 3 秒）
    python collector/main.py --delay 0  # 本地调试：不等待
退出码：所有启用数据源均为 degraded 时返回 1，让 GitHub Actions 任务变红。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

COLLECTOR_DIR = Path(__file__).resolve().parent
ROOT = COLLECTOR_DIR.parent
if str(COLLECTOR_DIR) not in sys.path:
    sys.path.insert(0, str(COLLECTOR_DIR))

import yaml  # noqa: E402

from adapters import ADAPTERS  # noqa: E402
from models import SCHEMA_VERSION, build_job  # noqa: E402

DATA_PATH = ROOT / "data" / "jobs.json"
HISTORY_PATH = ROOT / "data" / "history.json"
FEED_PATH = ROOT / "feed.xml"
COMPANIES_PATH = ROOT / "config" / "companies.yaml"
KEYWORDS_PATH = ROOT / "config" / "keywords.yaml"
CLOSED_RETENTION_DAYS = 30
SITE_URL = "https://chunli-onion.github.io/frame-hunter/"
CST = timezone(timedelta(hours=8))


def _feed_date(day: str, hour: int = 9) -> str:
    """把 YYYY-MM-DD 转成 RFC 822 时间（按北京时间当天 hour 点）。"""
    try:
        d = date.fromisoformat(day)
    except (TypeError, ValueError):
        d = date.today()
    dt = datetime(d.year, d.month, d.day, hour, 0, 0, tzinfo=CST).astimezone(timezone.utc)
    return format_datetime(dt, usegmt=True)


def write_feed(jobs: list[dict], generated_at: str) -> None:
    """输出 RSS 2.0：最新首次发现的在招岗位（最多 60 条）。"""
    items = [j for j in jobs if not j.get("closed_on")]
    items.sort(key=lambda j: j.get("first_seen") or "", reverse=True)
    items = items[:60]
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
        "<channel>",
        "<title>Hunter · 渲染 / 引擎岗位新增</title>",
        f"<link>{xml_escape(SITE_URL)}</link>",
        f'<atom:link href="{xml_escape(SITE_URL + "feed.xml")}" rel="self" type="application/rss+xml"/>',
        "<description>上海游戏公司渲染、引擎、图形、技术美术方向社招岗位的新增情报（每日更新）</description>",
        "<language>zh-CN</language>",
    ]
    try:
        build_dt = datetime.fromisoformat(generated_at).astimezone(timezone.utc)
        parts.append(f"<lastBuildDate>{format_datetime(build_dt, usegmt=True)}</lastBuildDate>")
    except (TypeError, ValueError):
        pass
    for j in items:
        desc = " · ".join(x for x in [j.get("location"), j.get("category"), j.get("employment")] if x)
        desc = f"{desc} · 首次发现 {j.get('first_seen')}" if desc else f"首次发现 {j.get('first_seen')}"
        parts += [
            "<item>",
            f"<title>{xml_escape('[' + str(j.get('company', '')) + '] ' + str(j.get('title', '')))}</title>",
            f"<link>{xml_escape(str(j.get('url', '')))}</link>",
            f'<guid isPermaLink="false">{xml_escape(str(j.get("key", "")))}</guid>',
            f"<pubDate>{_feed_date(j.get('first_seen'))}</pubDate>",
            f"<description>{xml_escape(desc)}</description>",
            "</item>",
        ]
    parts += ["</channel>", "</rss>", ""]
    FEED_PATH.write_text("\n".join(parts), encoding="utf-8", newline="\n")


def update_history(jobs: list[dict], company_names: list[str], today: str) -> None:
    """每日在招快照：记录每家公司当天在招数，供页面画趋势，不受以后规则变更影响。"""
    hist = {"schema_version": 1, "snapshots": []}
    if HISTORY_PATH.exists():
        try:
            with open(HISTORY_PATH, "r", encoding="utf-8") as f:
                hist = json.load(f) or hist
        except (ValueError, OSError):
            pass
    snaps = [s for s in hist.get("snapshots", []) if isinstance(s, dict) and s.get("date")]
    active: dict[str, int] = {}
    for j in jobs:
        if j.get("closed_on"):
            continue
        active[j.get("company", "")] = active.get(j.get("company", ""), 0) + 1
    counts = {name: active.get(name, 0) for name in company_names}
    for name, n in active.items():
        counts.setdefault(name, n)
    snaps = [s for s in snaps if s.get("date") != today]
    snaps.append({"date": today, "total": sum(counts.values()), "active": counts})
    snaps.sort(key=lambda s: s["date"])
    hist = {"schema_version": 1, "snapshots": snaps[-400:]}
    HISTORY_PATH.write_text(json.dumps(hist, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def notify_ntfy(new_today: list[dict]) -> None:
    """可选：设置环境变量 NTFY_TOPIC 后，有新岗位时推送一条 ntfy 通知。"""
    topic = (os.environ.get("NTFY_TOPIC") or "").strip()
    if not topic or not new_today:
        return
    lines = [f"[{j.get('company')}] {j.get('title')}  {j.get('location')}" for j in new_today[:15]]
    if len(new_today) > 15:
        lines.append(f"…另有 {len(new_today) - 15} 条")
    body = "\n".join(lines) + "\n" + SITE_URL
    try:
        import requests
        resp = requests.post(
            f"https://ntfy.sh/{topic}",
            data=body.encode("utf-8"),
            headers={"Title": f"Hunter: {len(new_today)} new job(s)", "Click": SITE_URL, "Tags": "briefcase"},
            timeout=15,
        )
        print(f"ntfy 推送: HTTP {resp.status_code}")
    except Exception as exc:  # 推送失败不影响采集结果
        print(f"ntfy 推送失败: {type(exc).__name__}: {exc}"[:160])


def load_yaml(path: Path):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_state(path: Path) -> dict:
    if not path.exists():
        return {"schema_version": SCHEMA_VERSION, "generated_at": "", "sources": [], "jobs": []}
    with open(path, "r", encoding="utf-8") as f:
        state = json.load(f)
    state.setdefault("jobs", [])
    state.setdefault("sources", [])
    return state


def contains_any(text: str, words: list[str]) -> list[str]:
    """返回 text 中命中的词（英文不区分大小写），保持配置顺序、去重。"""
    low = text.casefold()
    hits: list[str] = []
    for w in words or []:
        w = str(w)
        if w and w.casefold() in low and w not in hits:
            hits.append(w)
    return hits


def filter_jobs(raw_jobs: list[dict], company_cfg: dict, rules: dict, today: str) -> list[dict]:
    """把 RawJob 转成 Job 并按关键词 / 地点 / 用工类型过滤。"""
    include = rules.get("include") or []
    exclude = rules.get("exclude") or []
    locations = rules.get("location_include") or []
    employments = rules.get("employment_include") or []

    kept: list[dict] = []
    for raw in raw_jobs:
        title = str(raw.get("title") or "")
        hits = contains_any(title, include)
        if not hits:
            continue
        if contains_any(title, exclude):
            continue
        job = build_job(company_cfg["slug"], company_cfg["name"], raw, today)
        if locations and not any(loc in job["location"] for loc in locations):
            continue
        if employments and job["employment"] not in employments:
            continue
        job["matched"] = hits
        kept.append(job)
    return kept


def merge(old_jobs: list[dict], updates: list[tuple[dict, list[dict] | None]], today: str) -> tuple[list[dict], list[dict]]:
    """合并旧数据与本次结果。

    updates: [(company_cfg, filtered_jobs 或 None)]；None 表示该源本次失败，不动其旧记录。
    返回 (合并后的 jobs, 今日新增列表)。
    """
    result: dict[str, dict] = {j["key"]: dict(j) for j in old_jobs}
    new_today: list[dict] = []

    for cfg, filtered in updates:
        if filtered is None:
            continue
        company = cfg["name"]
        current_keys: set[str] = set()
        for job in filtered:
            key = job["key"]
            current_keys.add(key)
            prev = result.get(key)
            if prev is None:
                job["first_seen"] = today
                job["closed_on"] = None
                new_today.append(job)
            else:
                job["first_seen"] = prev.get("first_seen") or today
                job["closed_on"] = None  # 曾下架又重新出现：恢复在招
            job["last_seen"] = today
            result[key] = job
        # 同一家公司：旧的在招岗位本次没出现 → 记下架
        for key, job in result.items():
            if job.get("company") == company and job.get("closed_on") is None and key not in current_keys:
                job["closed_on"] = today

    # 清理下架超过保留期的记录
    today_date = date.fromisoformat(today)
    for key in list(result.keys()):
        closed = result[key].get("closed_on")
        if closed:
            try:
                if (today_date - date.fromisoformat(closed)).days > CLOSED_RETENTION_DAYS:
                    del result[key]
            except ValueError:
                pass

    jobs = sorted(result.values(), key=lambda j: j.get("first_seen") or "", reverse=True)
    return jobs, new_today


def main() -> int:
    parser = argparse.ArgumentParser(description="Hunter 每日岗位采集")
    parser.add_argument("--delay", type=float, default=3.0, help="公司之间的等待秒数（默认 3）")
    args = parser.parse_args()

    companies = load_yaml(COMPANIES_PATH) or []
    rules = load_yaml(KEYWORDS_PATH) or {}
    enabled = [c for c in companies if c.get("enabled", True)]
    if not enabled:
        print("没有启用中的公司，检查 config/companies.yaml")
        return 1

    old_state = load_state(DATA_PATH)
    old_jobs = old_state.get("jobs", [])
    today = date.today().isoformat()

    sources: list[dict] = []
    updates: list[tuple[dict, list[dict] | None]] = []
    ok_count = 0

    for idx, cfg in enumerate(enabled):
        name = cfg.get("name", cfg.get("slug", "?"))
        adapter = ADAPTERS.get(cfg.get("adapter", ""))
        if adapter is None:
            res = {"status": "degraded", "jobs": [], "fetched": 0, "error": f"未注册的适配器: {cfg.get('adapter')}"}
        else:
            try:
                res = adapter.fetch(cfg)
            except Exception as exc:  # 适配器内部未捕获的异常也不能拖垮整轮
                res = {"status": "degraded", "jobs": [], "fetched": 0, "error": f"{type(exc).__name__}: {exc}"[:200]}

        status = res.get("status", "degraded")
        if status == "ok":
            ok_count += 1
            filtered = filter_jobs(res.get("jobs", []), cfg, rules, today)
            updates.append((cfg, filtered))
            sources.append({
                "company": name,
                "status": "ok",
                "fetched": res.get("fetched", len(res.get("jobs", []))),
                "matched": len(filtered),
                "error": None,
            })
        else:
            updates.append((cfg, None))
            sources.append({
                "company": name,
                "status": "degraded",
                "fetched": res.get("fetched", 0),
                "matched": 0,
                "error": res.get("error") or "未知错误",
            })
        if idx < len(enabled) - 1 and args.delay > 0:
            time.sleep(args.delay)

    jobs, new_today = merge(old_jobs, updates, today)
    new_keys = {j["key"] for j in new_today}
    # 给来源列表补上新增数，便于日志一眼看出哪家有新岗
    for s in sources:
        s["new"] = sum(1 for j in new_today if j.get("company") == s["company"])

    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    state = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "sources": sources,
        "jobs": jobs,
    }
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(DATA_PATH, "w", encoding="utf-8", newline="\n") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")
    write_feed(jobs, generated_at)
    update_history(jobs, [s["company"] for s in sources], today)
    notify_ntfy(new_today)

    active = sum(1 for j in jobs if not j.get("closed_on"))
    print(f"== Hunter 采集 {today} ==")
    print(f"{'公司':<8}{'状态':<10}{'原始':>6}{'保留':>6}{'新增':>6}")
    for s in sources:
        print(f"{s['company']:<8}{s['status']:<10}{s['fetched']:>6}{s['matched']:>6}{s['new']:>6}")
        if s["error"]:
            print(f"    错误: {s['error']}")
    print(f"在招合计 {active} 条，今日新增 {len(new_today)} 条，下架保留期内 {len(jobs) - active} 条")
    for j in new_today:
        print(f"  [新增][{j['company']}] {j['title']}  {j['location']}  {j['url']}")

    if ok_count == 0:
        print("所有数据源均失败，退出码 1")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())