# Hunter

上海游戏公司「渲染 / 引擎 / 图形 / 技术美术」方向社招岗位的每日情报台。每天由 GitHub Actions 自动采集公开岗位，筛选、对比出新增与下架，写入 `data/jobs.json` 和 `feed.xml`，由 GitHub Pages 托管的静态页展示。

线上页面：`https://chunli-onion.github.io/frame-hunter/`
RSS 订阅：`https://chunli-onion.github.io/frame-hunter/feed.xml`

## 页面功能

- 公司 / 关键词 / 投递状态筛选，支持标题、公司、类别搜索；关键词 chip 三态：默认 → 只看 → 排除（虚线红框）→ 默认
- 卡片显示岗位发布时间；快捷键 `/` 聚焦搜索框、`Esc` 清空搜索；列表每次渲染 50 条，底部按钮加载更多
- 投递状态标记（想看 / 已投递 / 面试中 / 已挂 / 已屏蔽），保存在浏览器本地 `localStorage`，不上传；标为「已屏蔽」的岗位默认不显示，可在「已屏蔽」筛选项里找回或恢复
- 筛选条件写入 URL `#hash`，可收藏或分享；自动跟随系统暗色模式
- 顶部显示今日新增、7 天内新增、在招总数，以及每家公司 30 天内新增数
- 「近 30 天在招岗位趋势」：优先读 `data/history.json` 的每日快照（每次采集写入当天各公司在招数，不受以后规则调整影响），快照之前的日子按首次发现日与下架日反推
- 「近 12 个月岗位发布月份分布」：用各招聘站自带的岗位发布时间（`published_at`）按月统计，看招聘的季节性；米哈游接口不提供发布时间，该行显示“暂无”
- 页签标题带今日新增数

## 提醒方式

- **RSS**：订阅上方 `feed.xml`，用任意 RSS 阅读器（如 Feedly、Inoreader、NetNewsWire）即可，无需额外配置
- **ntfy（可选）**：手机装 ntfy App 并订阅一个自定义 topic；在仓库 Settings → Secrets and variables → Actions 新建 secret `NTFY_TOPIC`（值为 topic 名），每天有新增时会推一条通知

## 当前数据源

| 公司 | 方式 | 说明 |
| --- | --- | --- |
| 米哈游 | 公开 JSON 接口 | `jobs.mihoyo.com` 社招岗位 |
| 腾讯 | 公开 JSON 接口 | `careers.tencent.com`，只保留 IEG 事业群（游戏业务） |
| 网易游戏 | 服务端渲染 HTML | `hr.game.163.com` 社招列表页 |
| 莉莉丝 | 浏览器抓取（飞书招聘） | `lilithgames.jobs.feishu.cn/career`，拦截列表接口并按分页翻完 |
| 叠纸游戏 | 浏览器抓取（飞书招聘） | `career.papegames.com/social/position/list`，同上 |
| 沐瞳 | 浏览器抓取（飞书招聘） | `moonton.jobs.feishu.cn/index`，同上 |
| 心动 | 浏览器抓取（飞书招聘） | `xd-legacy.jobs.feishu.cn/index/position/list`，同上 |
| 鹰角 | 浏览器抓取（Moka） | `app.mokahr.com/social-recruitment/hypergryph/26325`，展开职位搜索按关键词逐个搜，从卡片读标题/城市/类别 |

## 本地运行

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 采集（会更新 data/jobs.json 和 feed.xml）
.\.venv\Scripts\python.exe collector\main.py --delay 0.2

# 本地预览（必须走 http，不能直接双击 index.html）
.\.venv\Scripts\python.exe -m http.server 8000
# 浏览器打开 http://localhost:8000
```

浏览器档数据源（莉莉丝 / 叠纸）默认优先用本机已装的 Edge 或 Chrome，无需额外下载；也可以用环境变量 `HUNTER_BROWSER_CHANNEL` 指定（如 `chrome`）。CI 上由工作流安装 Playwright 自带 Chromium。

## 目录

```
config/companies.yaml   公司清单（增删数据源改这里）
config/keywords.yaml    关键词、地点、用工类型过滤规则
collector/main.py       采集入口：抓取 → 过滤 → diff → 写 data/jobs.json、feed.xml
collector/adapters/     每家公司的适配器
data/jobs.json          岗位数据
data/history.json       每日在招快照（趋势图用）
feed.xml                RSS 订阅源
index.html / assets/    静态页面
.github/workflows/      每日定时采集
```

## 日常调整

- 增删公司：改 `config/companies.yaml`，新公司需在 `collector/adapters/` 加对应适配器并注册
- 调关键词：改 `config/keywords.yaml` 的 `include` / `exclude`
- 本地重新采集：`.\.venv\Scripts\python.exe collector\main.py --delay 0.2`
- 手动触发采集：仓库 Actions → `daily-collect` → Run workflow