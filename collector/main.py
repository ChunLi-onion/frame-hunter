"""Hunter 采集入口：遍历公司 → 抓取 → 过滤 → 与上一版对比 → 写 data/jobs.json。

用法：
    python collector/main.py            # 正常采集（公司之间间隔 3 秒）
    python collector/main.py --delay 0  # 本地调试：不等待
退出码：所有启用数据源均为 degraded 时返回 1，让 GitHub Actions 任务变红。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime
from pathlib import Path

COLLECTOR_DIR = Path(__file__).resolve().parent
ROOT = COLLECTOR_DIR.parent
if str(COLLECTOR_DIR) not in sys.path:
    sys.path.insert(0, str(COLLECTOR_DIR))

import yaml  # noqa: E402

from adapters import ADAPTERS  # noqa: E402
from models import SCHEMA_VERSION, build_job  # noqa: E402

DATA_PATH = ROOT / "data" / "jobs.json"
COMPANIES_PATH = ROOT / "config" / "companies.yaml"
KEYWORDS_PATH = ROOT / "config" / "keywords.yaml"
CLOSED_RETENTION_DAYS = 30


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

    state = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "sources": sources,
        "jobs": jobs,
    }
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(DATA_PATH, "w", encoding="utf-8", newline="\n") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")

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