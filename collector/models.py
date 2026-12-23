"""统一数据结构的构造与工具函数。

适配器只产出 RawJob（native_id / title / category / location / employment / url），
本模块负责把 RawJob 变成带稳定 key 的 Job 字典，并提供用工类型归一化。
"""

from __future__ import annotations

import hashlib
import re
from datetime import date

SCHEMA_VERSION = 1
KEYWORD_FIELDS = ("title",)


def make_job_key(slug: str, native_id: str | None, title: str, location: str) -> str:
    """生成岗位的稳定唯一标识。

    优先使用来源方的岗位编号；没有编号时退化为 标题|地点 的 sha1 前 12 位。
    """
    if native_id:
        return f"{slug}:{native_id}"
    raw = f"{title}|{location}".encode("utf-8")
    return f"{slug}:{hashlib.sha1(raw).hexdigest()[:12]}"


def normalize_employment(text: str | None) -> str:
    """把各来源五花八门的用工类型文案归一为 社招 / 校招 / 实习 / 其他。"""
    text = text or ""
    if "实习" in text:
        return "实习"
    if "校招" in text or "校园" in text or "应届" in text:
        return "校招"
    if "社招" in text or "社会招聘" in text:
        return "社招"
    return "其他"


def normalize_date(value: object) -> str | None:
    """把各来源的发布时间统一成 YYYY-MM-DD；无法识别时返回 None。"""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        from datetime import datetime, timedelta, timezone
        try:
            ms = float(value)
            if ms < 1e11:  # 秒级时间戳
                ms *= 1000
            dt = datetime.fromtimestamp(ms / 1000, tz=timezone(timedelta(hours=8)))
            return dt.date().isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    m = re.search(r"(\d{4})[-/年.](\d{1,2})[-/月.](\d{1,2})", str(value))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return None


def build_job(slug: str, company: str, raw: dict, today: str) -> dict:
    """由 RawJob 构造统一 Job 记录（matched 与日期字段由调用方补齐）。"""
    title = clean_text(raw.get("title", ""))
    location = clean_text(raw.get("location", ""))
    native_id = raw.get("native_id")
    native_id = str(native_id) if native_id not in (None, "") else None
    employment_raw = " ".join(filter(None, [raw.get("employment"), title]))
    return {
        "key": make_job_key(slug, native_id, title, location),
        "company": company,
        "title": title,
        "category": clean_text(raw.get("category", "")) or None,
        "location": location,
        "employment": normalize_employment(employment_raw),
        "url": raw.get("url", ""),
        "published_at": normalize_date(raw.get("published_at")),
        "matched": [],
        "first_seen": today,
        "last_seen": today,
        "closed_on": None,
    }


def clean_text(value: object) -> str:
    """压掉多余空白，去掉零宽字符。"""
    if value is None:
        return ""
    text = str(value).replace("\u200b", "").replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def today_iso() -> str:
    return date.today().isoformat()