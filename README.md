# Hunter

上海游戏公司「渲染 / 引擎 / 图形」方向社招岗位的每日情报台。每天由 GitHub Actions 自动采集公开岗位，筛选、对比出新增与下架，写入 `data/jobs.json`，由 GitHub Pages 托管的静态页展示。

线上页面：`https://chunli-onion.github.io/frame-hunter/`

## 当前数据源

| 公司 | 方式 | 说明 |
| --- | --- | --- |
| 米哈游 | 公开 JSON 接口 | `jobs.mihoyo.com` 社招岗位 |
| 腾讯 | 公开 JSON 接口 | `careers.tencent.com` 全部岗位，本地按地点/关键词过滤 |
| 网易游戏 | 服务端渲染 HTML | `hr.game.163.com` 社招列表页 |

## 本地运行

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 采集（会更新 data/jobs.json）
.\.venv\Scripts\python.exe collector\main.py --delay 0.2

# 本地预览（必须走 http，不能直接双击 index.html）
.\.venv\Scripts\python.exe -m http.server 8000
# 浏览器打开 http://localhost:8000
```

## 目录

```
config/companies.yaml   公司清单（增删数据源改这里）
config/keywords.yaml    关键词、地点、用工类型过滤规则
collector/main.py       采集入口：抓取 → 过滤 → diff → 写 data/jobs.json
collector/adapters/     每家公司的适配器
data/jobs.json          唯一数据文件
index.html / assets/    静态页面
.github/workflows/      每日定时采集
```

## 上线步骤（一次性，已完成）

1. GitHub 仓库 `frame-hunter`（Public）
2. 仓库 Settings → Pages → Source 选 `Deploy from a branch`，分支 `main`，目录 `/ (root)`
3. 仓库 Actions → `daily-collect` → Run workflow 手动跑一次验证

## 日常调整

- 增删公司：改 `config/companies.yaml`，新公司需在 `collector/adapters/` 加对应适配器并注册
- 调关键词：改 `config/keywords.yaml` 的 `include` / `exclude`
- 本地重新采集：`.\.venv\Scripts\python.exe collector\main.py --delay 0.2`
- 手动触发采集：仓库 Actions → `daily-collect` → Run workflow