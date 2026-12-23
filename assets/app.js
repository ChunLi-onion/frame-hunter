/* Hunter 静态页逻辑：读取 data/jobs.json，筛选、标记投递状态并渲染岗位列表。无任何第三方依赖。 */
(function () {
  "use strict";

  var STORAGE_KEY = "hunter:status:v1";
  var STATUS_OPTIONS = [
    { value: "", label: "未标记" },
    { value: "wish", label: "想看" },
    { value: "applied", label: "已投递" },
    { value: "interview", label: "面试中" },
    { value: "rejected", label: "已挂" },
    { value: "hidden", label: "已屏蔽" }
  ];
  var STATUS_LABEL = {};
  STATUS_OPTIONS.forEach(function (o) { STATUS_LABEL[o.value] = o.label; });

  var state = {
    data: null,
    refDate: "",              // 以数据生成日作为“今天”，避免跨时区误差
    companies: [],
    keywords: [],
    selectedCompanies: new Set(),
    selectedKeywords: new Set(),
    excludedKeywords: new Set(),
    statusFilter: "all",      // all | none | wish | applied | interview | rejected | hidden
    onlyNew: false,
    showClosed: false,
    search: "",
    history: null,            // data/history.json 的每日快照
    limit: 50,                // 列表分批渲染条数
    statuses: loadStatuses()  // { jobKey: "wish" | "applied" | ... }
  };

  var el = {
    statNew: document.getElementById("stat-new"),
    statRecent: document.getElementById("stat-recent"),
    statActive: document.getElementById("stat-active"),
    statUpdated: document.getElementById("stat-updated"),
    health: document.getElementById("health"),
    trend: document.getElementById("trend"),
    season: document.getElementById("season"),
    search: document.getElementById("search"),
    companyFilters: document.getElementById("company-filters"),
    keywordFilters: document.getElementById("keyword-filters"),
    statusFilters: document.getElementById("status-filters"),
    onlyNew: document.getElementById("only-new"),
    showClosed: document.getElementById("show-closed"),
    resultCount: document.getElementById("result-count"),
    list: document.getElementById("job-list"),
    empty: document.getElementById("empty"),
    loadError: document.getElementById("load-error")
  };

  /* ---------- 存储 ---------- */

  function loadStatuses() {
    try {
      var raw = window.localStorage.getItem(STORAGE_KEY);
      var obj = raw ? JSON.parse(raw) : {};
      return obj && typeof obj === "object" ? obj : {};
    } catch (e) {
      return {};
    }
  }

  function saveStatuses() {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state.statuses));
    } catch (e) { /* 隐私模式等场景下忽略 */ }
  }

  /* ---------- 工具函数 ---------- */

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function escapeRegExp(s) {
    return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  // 先按关键词切段，再逐段转义，命中段包 <mark>，避免把数据里的 HTML 当代码执行
  function highlight(text, keywords) {
    var words = (keywords || []).filter(Boolean).slice().sort(function (a, b) { return b.length - a.length; });
    if (!words.length) return escapeHtml(text);
    var re = new RegExp("(" + words.map(escapeRegExp).join("|") + ")", "gi");
    return String(text).split(re).map(function (part, i) {
      return i % 2 === 1 ? "<mark>" + escapeHtml(part) + "</mark>" : escapeHtml(part);
    }).join("");
  }

  function dayDiff(fromDate, toDate) {
    var a = Date.parse(fromDate + "T00:00:00Z");
    var b = Date.parse(toDate + "T00:00:00Z");
    if (isNaN(a) || isNaN(b)) return 9999;
    return Math.round((b - a) / 86400000);
  }

  function relativeDay(dateStr, refDate) {
    var d = dayDiff(dateStr, refDate);
    if (d === 0) return "今天";
    if (d === 1) return "昨天";
    if (d > 1 && d < 30) return d + " 天前";
    return dateStr;
  }

  function safeUrl(url) {
    return /^https?:\/\//i.test(url || "") ? url : "#";
  }

  function formatUpdated(iso) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso || "–").slice(0, 16).replace("T", " ");
    function pad(n) { return n < 10 ? "0" + n : "" + n; }
    return pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + " " + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  function statusOf(key) {
    var v = state.statuses[key];
    return STATUS_LABEL.hasOwnProperty(v) ? v : "";
  }

  /* ---------- URL hash 同步（筛选状态可收藏 / 分享） ---------- */

  function applyHash() {
    var raw = window.location.hash.replace(/^#/, "");
    if (!raw) return;
    var p = new URLSearchParams(raw);
    if (p.has("c")) {
      var cs = p.get("c").split(",").filter(Boolean);
      state.selectedCompanies = new Set(state.companies.filter(function (c) { return cs.indexOf(c) !== -1; }));
    }
    if (p.has("k")) {
      var ks = p.get("k").split(",").filter(Boolean);
      state.selectedKeywords = new Set(ks);
    }
    if (p.has("x")) {
      var xs = p.get("x").split(",").filter(Boolean);
      state.excludedKeywords = new Set(xs);
    }
    state.onlyNew = p.get("new") === "1";
    state.showClosed = p.get("closed") === "1";
    var st = p.get("st");
    if (st && (st === "all" || st === "none" || STATUS_LABEL.hasOwnProperty(st))) state.statusFilter = st;
    state.search = p.get("q") || "";
  }

  function saveHash() {
    var p = new URLSearchParams();
    if (state.selectedCompanies.size !== state.companies.length) {
      p.set("c", Array.from(state.selectedCompanies).join(","));
    }
    if (state.selectedKeywords.size) p.set("k", Array.from(state.selectedKeywords).join(","));
    if (state.excludedKeywords.size) p.set("x", Array.from(state.excludedKeywords).join(","));
    state.limit = 50;
    if (state.onlyNew) p.set("new", "1");
    if (state.showClosed) p.set("closed", "1");
    if (state.statusFilter !== "all") p.set("st", state.statusFilter);
    if (state.search.trim()) p.set("q", state.search.trim());
    var qs = p.toString();
    var url = window.location.pathname + window.location.search + (qs ? "#" + qs : "");
    try {
      window.history.replaceState(null, "", url);
    } catch (e) { /* file:// 下可能不可用，忽略 */ }
  }

  /* ---------- 初始化 ---------- */

  function loadJobs() {
    var historyReq = fetch("data/history.json", { cache: "no-store" })
      .then(function (res) { return res.ok ? res.json() : null; })
      .catch(function () { return null; });
    Promise.all([
      fetch("data/jobs.json", { cache: "no-store" }).then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      }),
      historyReq
    ])
      .then(function (pair) {
        var data = pair[0];
        state.history = pair[1];
        state.data = data;
        state.refDate = String(data.generated_at || "").slice(0, 10) || new Date().toISOString().slice(0, 10);
        var jobs = data.jobs || [];
        var companySet = [];
        var keywordSet = [];
        jobs.forEach(function (j) {
          if (companySet.indexOf(j.company) === -1) companySet.push(j.company);
          (j.matched || []).forEach(function (k) {
            if (keywordSet.indexOf(k) === -1) keywordSet.push(k);
          });
        });
        state.companies = companySet;
        state.keywords = keywordSet;
        state.selectedCompanies = new Set(companySet);
        applyHash();

        el.onlyNew.checked = state.onlyNew;
        el.showClosed.checked = state.showClosed;
        el.search.value = state.search;

        renderHeader();
        renderHealth();
        renderTrend();
        renderSeason();
        renderFilters();
        renderList();
      })
      .catch(function (err) {
        el.loadError.hidden = false;
        el.loadError.textContent = "读取 data/jobs.json 失败：" + err.message +
          "。本地预览请用 python -m http.server 起服务，不要直接双击打开 index.html。";
      });
  }

  function activeJobs() {
    return (state.data.jobs || []).filter(function (j) { return !j.closed_on; });
  }

  function isRecent(dayStr) {
    var d = dayDiff(dayStr, state.refDate);
    return d >= 0 && d < 7;
  }

  function renderHeader() {
    var active = activeJobs();
    var todayNew = active.filter(function (j) { return j.first_seen === state.refDate; }).length;
    el.statNew.textContent = todayNew;
    el.statRecent.textContent = active.filter(function (j) { return isRecent(j.first_seen); }).length;
    el.statActive.textContent = active.length;
    el.statUpdated.textContent = formatUpdated(state.data.generated_at);
    el.statUpdated.title = state.data.generated_at || "";
    document.title = todayNew > 0
      ? "(" + todayNew + ") Hunter · 今日新增岗位"
      : "Hunter · 渲染 / 引擎岗位情报台";
  }

  function renderHealth() {
    var sources = state.data.sources || [];
    var jobs = state.data.jobs || [];
    el.health.innerHTML = sources.map(function (s) {
      var ok = s.status === "ok";
      var companyJobs = jobs.filter(function (j) { return j.company === s.company; });
      var inRecent = companyJobs.filter(function (j) {
        var d = dayDiff(j.first_seen, state.refDate);
        return d >= 0 && d < 30;
      }).length;
      if (ok) {
        var activeCount = companyJobs.filter(function (j) { return !j.closed_on; }).length;
        var text = s.company + " · 在招 " + activeCount + " · 近30天 +" + inRecent;
        var title = "本次抓取 " + s.fetched + " 条，命中 " + s.matched + " 条";
        return '<span class="pill ok" title="' + escapeHtml(title) + '"><span class="dot"></span>' + escapeHtml(text) + "</span>";
      }
      var badText = s.company + " · 抓取异常，沿用上次数据";
      return '<span class="pill bad" title="' + escapeHtml(s.error || "") + '"><span class="dot"></span>' + escapeHtml(badText) + "</span>";
    }).join("");
  }

  /* ---------- 近 30 天在招趋势（由 first_seen / closed_on 反推每日在招数） ---------- */

function isoDay(ms) {
    var d = new Date(ms);
    function pad(n) { return n < 10 ? "0" + n : "" + n; }
    return d.getUTCFullYear() + "-" + pad(d.getUTCMonth() + 1) + "-" + pad(d.getUTCDate());
  }

  function activeOn(job, day) {
    var fs = job.first_seen || "";
    if (fs > day) return false;
    var co = job.closed_on || "";
    return !co || co > day;
  }

  function sparklineSvg(series) {
    var w = 120, h = 26, pad = 2;
    var min = Math.min.apply(null, series);
    var max = Math.max.apply(null, series);
    var span = max - min;
    var pts = series.map(function (v, i) {
      var x = series.length > 1 ? (i / (series.length - 1)) * (w - pad * 2) + pad : w / 2;
      var y = span === 0 ? h / 2 : (1 - (v - min) / span) * (h - pad * 2 - 2) + pad + 1;
      return x.toFixed(1) + "," + y.toFixed(1);
    }).join(" ");
    var lastPt = pts.split(" ").pop().split(",");
    return '<svg class="spark" viewBox="0 0 ' + w + " " + h + '" preserveAspectRatio="none" aria-hidden="true">' +
      '<polyline fill="none" stroke="var(--accent)" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" points="' + pts + '"/>' +
      '<circle cx="' + lastPt[0] + '" cy="' + lastPt[1] + '" r="2.2" fill="var(--accent)"/>' +
      "</svg>";
  }

  function renderTrend() {
    var jobs = state.data.jobs || [];
    if (!state.refDate || !state.companies.length) {
      el.trend.hidden = true;
      return;
    }
    var days = 30;
    var todayMs = Date.parse(state.refDate + "T00:00:00Z");
    // 优先用 data/history.json 的每日快照；快照之前的日子用 first_seen/closed_on 反推补齐
    var snapByDate = {};
    var snaps = (state.history && state.history.snapshots) || [];
    snaps.forEach(function (s) { if (s && s.date) snapByDate[s.date] = s.active || {}; });
    var rows = state.companies.map(function (name) {
      var mine = jobs.filter(function (j) { return j.company === name; });
      var series = [];
      for (var i = days - 1; i >= 0; i--) {
        var day = isoDay(todayMs - i * 86400000);
        var n = 0;
        if (snapByDate[day] && typeof snapByDate[day][name] === "number") {
          n = snapByDate[day][name];
        } else {
          mine.forEach(function (j) { if (activeOn(j, day)) n += 1; });
        }
        series.push(n);
      }
      var now = series[series.length - 1];
      var before = series[0];
      return { name: name, series: series, now: now, delta: now - before };
    }).sort(function (a, b) {
      if (b.now !== a.now) return b.now - a.now;
      return a.name < b.name ? -1 : 1;
    });

    el.trend.hidden = false;
    el.trend.innerHTML = '<div class="trend-head"><h2>近 30 天在招岗位趋势</h2><span>优先读每日快照，之前按首次发现日与下架日反推 · 右侧为 30 天净变化</span></div>' +
      rows.map(function (r) {
        var cls = r.delta > 0 ? "up" : r.delta < 0 ? "down" : "flat";
        var sign = r.delta > 0 ? "+" : "";
        var tip = r.name + "：30 天前 " + r.series[0] + " → 今天 " + r.now + "（" + sign + r.delta + "）";
        return '<div class="trend-row" title="' + escapeHtml(tip) + '">' +
          '<span class="trend-name">' + escapeHtml(r.name) + "</span>" +
          sparklineSvg(r.series) +
          '<span class="trend-val">' + r.now + "</span>" +
          '<span class="trend-delta ' + cls + '">' + sign + r.delta + "</span>" +
          "</div>";
      }).join("");
  }

  /* ---------- 发布月份分布（用各源自带的发布时间，看季节性） ---------- */

function monthKey(y, m) {
    return y + "-" + (m < 10 ? "0" + m : "" + m);
  }

  function recentMonths(refDate, n) {
    var y = parseInt(refDate.slice(0, 4), 10);
    var m = parseInt(refDate.slice(5, 7), 10);
    var out = [];
    for (var i = n - 1; i >= 0; i--) {
      var mm = m - i;
      var yy = y;
      while (mm <= 0) { mm += 12; yy -= 1; }
      out.push(monthKey(yy, mm));
    }
    return out;
  }

  function barsSvg(counts, labels) {
    var w = 120, h = 26, n = counts.length;
    var max = Math.max.apply(null, counts.concat([1]));
    var gap = 1.5;
    var bw = (w - gap * (n - 1)) / n;
    var rects = counts.map(function (c, i) {
      var bh = c === 0 ? 1.5 : Math.max(2, (c / max) * (h - 2));
      var x = i * (bw + gap);
      var y = h - bh;
      return '<rect x="' + x.toFixed(1) + '" y="' + y.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + bh.toFixed(1) +
        '" rx="1" fill="' + (c === 0 ? "var(--line-strong)" : "var(--accent)") + '" opacity="' + (c === 0 ? "0.6" : "0.85") + '">' +
        "<title>" + escapeHtml(labels[i] + "：" + c + " 条") + "</title></rect>";
    }).join("");
    return '<svg class="spark" viewBox="0 0 ' + w + " " + h + '" preserveAspectRatio="none" aria-hidden="true">' + rects + "</svg>";
  }

  function renderSeason() {
    var jobs = state.data.jobs || [];
    if (!state.refDate || !state.companies.length) {
      el.season.hidden = true;
      return;
    }
    var months = recentMonths(state.refDate, 12);
    var labels = months.map(function (k) { return parseInt(k.slice(5, 7), 10) + "月"; });
    var rows = state.companies.map(function (name) {
      var mine = jobs.filter(function (j) { return j.company === name; });
      var counts = months.map(function () { return 0; });
      var withDate = 0;
      mine.forEach(function (j) {
        var p = j.published_at;
        if (!p) return;
        withDate += 1;
        var idx = months.indexOf(p.slice(0, 7));
        if (idx !== -1) counts[idx] += 1;
      });
      var total = counts.reduce(function (a, b) { return a + b; }, 0);
      return { name: name, counts: counts, hasData: withDate > 0, total: total, latest: counts[counts.length - 1] };
    }).sort(function (a, b) {
      if (b.total !== a.total) return b.total - a.total;
      return a.name < b.name ? -1 : 1;
    });

    var anyData = rows.some(function (r) { return r.hasData; });
    el.season.hidden = false;
    el.season.innerHTML = '<div class="trend-head"><h2>近 12 个月岗位发布月份分布</h2><span>按各招聘站自带的发布时间统计（当前收录岗位）· 条形从旧到新</span></div>' +
      (anyData ? rows.map(function (r) {
        if (!r.hasData) {
          return '<div class="trend-row">' +
            '<span class="trend-name">' + escapeHtml(r.name) + "</span>" +
            '<span class="no-date">该数据源未提供岗位发布时间</span>' +
            '<span class="trend-val">–</span><span class="trend-delta flat"></span>' +
            "</div>";
        }
        var tip = r.name + "：近 12 个月合计 " + r.total + " 条，本月 " + r.latest + " 条";
        return '<div class="trend-row" title="' + escapeHtml(tip) + '">' +
          '<span class="trend-name">' + escapeHtml(r.name) + "</span>" +
          barsSvg(r.counts, labels) +
          '<span class="trend-val">' + r.total + "</span>" +
          '<span class="trend-delta flat">本月 ' + r.latest + "</span>" +
          "</div>";
      }).join("") : "")
      + (anyData ? "" : '<p class="season-empty">各数据源暂未返回岗位发布时间。</p>');
  }

  function renderFilters() {
    var jobs = state.data.jobs || [];
    el.companyFilters.innerHTML = state.companies.map(function (name) {
      var count = jobs.filter(function (j) { return j.company === name && !j.closed_on; }).length;
      var on = state.selectedCompanies.has(name);
      return '<button type="button" class="chip" data-company="' + escapeHtml(name) + '" aria-pressed="' + on + '">' +
        escapeHtml(name) + '<span class="count">' + count + "</span></button>";
    }).join("");

    el.keywordFilters.innerHTML = state.keywords.map(function (kw) {
      var count = jobs.filter(function (j) { return !j.closed_on && (j.matched || []).indexOf(kw) !== -1; }).length;
      var inc = state.selectedKeywords.has(kw);
      var exc = state.excludedKeywords.has(kw);
      var cls = "chip" + (exc ? " is-excluded" : "");
      return '<button type="button" class="' + cls + '" data-keyword="' + escapeHtml(kw) + '" aria-pressed="' + inc + '"' +
        (exc ? ' title="已排除，点击恢复"' : ' title="点击只看；再点一次排除"') + '>' +
        escapeHtml(kw) + '<span class="count">' + count + "</span></button>";
    }).join("");

    var statusCounts = { all: 0, none: 0, wish: 0, applied: 0, interview: 0, rejected: 0, hidden: 0 };
    jobs.forEach(function (j) {
      var st = statusOf(j.key);
      if (st === "hidden") { statusCounts.hidden += 1; return; }
      statusCounts.all += 1;                    // “全部”不计被屏蔽的
      statusCounts[st === "" ? "none" : st] += 1;
    });
    var statusDefs = [{ value: "all", label: "全部" }].concat(STATUS_OPTIONS.map(function (o) {
      return { value: o.value === "" ? "none" : o.value, label: o.label };
    }));
    el.statusFilters.innerHTML = statusDefs.map(function (d) {
      var on = state.statusFilter === d.value;
      return '<button type="button" class="chip" data-status="' + d.value + '" aria-pressed="' + on + '">' +
        escapeHtml(d.label) + '<span class="count">' + (statusCounts[d.value] || 0) + "</span></button>";
    }).join("");
  }

  function effectiveKeywords(job) {
    if (!state.selectedKeywords.size) {
      return (job.matched || []).filter(function (k) { return !state.excludedKeywords.has(k); });
    }
    return (job.matched || []).filter(function (k) { return state.selectedKeywords.has(k); });
  }

  function matchesSearch(job, q) {
    if (!q) return true;
    var hay = [job.title, job.company, job.category, job.location, (job.matched || []).join(" ")]
      .filter(Boolean).join(" ").toLowerCase();
    return hay.indexOf(q) !== -1;
  }

  function visibleJobs() {
    var q = state.search.trim().toLowerCase();
    return (state.data.jobs || []).filter(function (j) {
      if (j.closed_on && !state.showClosed) return false;
      if (!state.selectedCompanies.has(j.company)) return false;
      if (state.excludedKeywords.size) {
        var excluded = (j.matched || []).some(function (k) { return state.excludedKeywords.has(k); });
        if (excluded) return false;
      }
      if (state.selectedKeywords.size) {
        var hit = (j.matched || []).some(function (k) { return state.selectedKeywords.has(k); });
        if (!hit) return false;
      }
      var st = statusOf(j.key) || "none";
      if (state.statusFilter === "hidden") {
        if (st !== "hidden") return false;      // “已屏蔽”视图只看被屏蔽的
      } else {
        if (st === "hidden") return false;      // 已屏蔽的默认不打扰
        if (state.statusFilter !== "all" && st !== state.statusFilter) return false;
      }
      if (state.onlyNew && !isRecent(j.first_seen)) return false;
      if (!matchesSearch(j, q)) return false;
      return true;
    }).sort(function (a, b) {
      if (!!a.closed_on !== !!b.closed_on) return a.closed_on ? 1 : -1;
      if (a.first_seen !== b.first_seen) return a.first_seen < b.first_seen ? 1 : -1;
      if (a.company !== b.company) return a.company < b.company ? -1 : 1;
      return a.title < b.title ? -1 : a.title > b.title ? 1 : 0;
    });
  }

  function statusSelectHtml(key) {
    var cur = statusOf(key);
    var opts = STATUS_OPTIONS.map(function (o) {
      return '<option value="' + o.value + '"' + (o.value === cur ? " selected" : "") + ">" + o.label + "</option>";
    }).join("");
    return '<select class="status-select" data-key="' + escapeHtml(key) + '" data-status="' + cur + '" aria-label="投递状态">' + opts + "</select>";
  }

  function renderList() {
    var jobs = visibleJobs();
    var activeTotal = activeJobs().length;
    var shown = Math.min(jobs.length, state.limit);
    el.resultCount.textContent = "显示 " + shown + " / 匹配 " + jobs.length + " · 在招 " + activeTotal + " 条";

    if (!jobs.length) {
      el.list.innerHTML = "";
      el.empty.hidden = false;
      return;
    }
    el.empty.hidden = true;

    var html = jobs.slice(0, state.limit).map(function (j) {
      var isNew = !j.closed_on && isRecent(j.first_seen);
      var badges = "";
      if (isNew) badges += '<span class="badge badge-new">NEW</span>';
      if (j.closed_on) badges += '<span class="badge badge-closed">已下架 ' + escapeHtml(j.closed_on) + "</span>";

      var meta = [
        '<span class="company">' + escapeHtml(j.company) + "</span>",
        escapeHtml(j.location || "地点未知"),
        j.category ? escapeHtml(j.category) : "",
        escapeHtml(j.employment || "")
      ].filter(Boolean).join("<span>·</span>");

      var dateBits = [];
      if (j.published_at) dateBits.push('<span class="published">发布 ' + escapeHtml(j.published_at) + "</span>");
      dateBits.push('<span class="seen">发现 ' + escapeHtml(relativeDay(j.first_seen, state.refDate)) + "</span>");

      return '<article class="job' + (isNew ? " is-new" : "") + (j.closed_on ? " is-closed" : "") + '">' +
        '<div class="job-main">' +
          '<div class="job-title-row">' +
            '<h2 class="job-title">' + highlight(j.title, effectiveKeywords(j)) + "</h2>" + badges +
          "</div>" +
          '<div class="job-meta">' + meta + dateBits.join("") +
          "</div>" +
        "</div>" +
        '<div class="job-side">' +
          statusSelectHtml(j.key) +
          '<a class="job-link" href="' + escapeHtml(safeUrl(j.url)) + '" target="_blank" rel="noopener noreferrer">' +
            (j.closed_on ? "查看原页" : "去投递 ↗") +
          "</a>" +
        "</div>" +
      "</article>";
    }).join("");

    if (jobs.length > state.limit) {
      html += '<button type="button" id="load-more" class="load-more">加载更多（还剩 ' + (jobs.length - state.limit) + " 条）</button>";
    }
    el.list.innerHTML = html;
  }

  /* ---------- 事件绑定 ---------- */

  el.companyFilters.addEventListener("click", function (e) {
    var btn = e.target.closest("button[data-company]");
    if (!btn) return;
    var name = btn.getAttribute("data-company");
    if (state.selectedCompanies.has(name)) state.selectedCompanies.delete(name);
    else state.selectedCompanies.add(name);
    btn.setAttribute("aria-pressed", state.selectedCompanies.has(name) ? "true" : "false");
    saveHash();
    renderList();
  });

  el.keywordFilters.addEventListener("click", function (e) {
    var btn = e.target.closest("button[data-keyword]");
    if (!btn) return;
    var kw = btn.getAttribute("data-keyword");
    // 三态循环：默认 → 只看（include）→ 排除（exclude）→ 默认
    if (state.selectedKeywords.has(kw)) {
      state.selectedKeywords.delete(kw);
      state.excludedKeywords.add(kw);
    } else if (state.excludedKeywords.has(kw)) {
      state.excludedKeywords.delete(kw);
    } else {
      state.selectedKeywords.add(kw);
    }
    renderFilters();
    saveHash();
    renderList();
  });

  el.statusFilters.addEventListener("click", function (e) {
    var btn = e.target.closest("button[data-status]");
    if (!btn) return;
    state.statusFilter = btn.getAttribute("data-status");
    Array.prototype.forEach.call(el.statusFilters.querySelectorAll("button"), function (b) {
      b.setAttribute("aria-pressed", b === btn ? "true" : "false");
    });
    saveHash();
    renderList();
  });

  el.list.addEventListener("change", function (e) {
    var sel = e.target.closest("select.status-select");
    if (!sel) return;
    var key = sel.getAttribute("data-key");
    var val = sel.value;
    if (val) state.statuses[key] = val;
    else delete state.statuses[key];
    sel.setAttribute("data-status", val);
    saveStatuses();
    renderFilters();
    if (state.statusFilter !== "all") renderList();
  });

  el.search.addEventListener("input", function () {
    state.search = el.search.value;
    saveHash();
    renderList();
  });

  el.onlyNew.addEventListener("change", function () {
    state.onlyNew = el.onlyNew.checked;
    saveHash();
    renderList();
  });

  el.showClosed.addEventListener("change", function () {
    state.showClosed = el.showClosed.checked;
    saveHash();
    renderList();
  });

  window.addEventListener("hashchange", function () {
    if (!state.data) return;
    state.selectedCompanies = new Set(state.companies);
    state.selectedKeywords = new Set();
    state.excludedKeywords = new Set();
    state.statusFilter = "all";
    state.onlyNew = false;
    state.showClosed = false;
    state.search = "";
    applyHash();
    el.onlyNew.checked = state.onlyNew;
    el.showClosed.checked = state.showClosed;
    el.search.value = state.search;
    renderFilters();
    renderList();
  });

  el.list.addEventListener("click", function (e) {
    if (e.target && e.target.id === "load-more") {
      state.limit += 50;
      renderList();
    }
  });

  document.addEventListener("keydown", function (e) {
    var t = e.target || {};
    var tag = (t.tagName || "").toLowerCase();
    var typing = tag === "input" || tag === "textarea" || tag === "select" || t.isContentEditable;
    if (e.key === "/" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      el.search.focus();
      el.search.select();
    } else if (e.key === "Escape") {
      if (el.search.value || document.activeElement === el.search) {
        el.search.value = "";
        state.search = "";
        el.search.blur();
        saveHash();
        renderList();
      }
    }
  });

  loadJobs();
})();