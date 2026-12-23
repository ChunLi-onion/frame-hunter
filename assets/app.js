/* Hunter 静态页逻辑：读取 data/jobs.json，筛选并渲染岗位列表。无任何第三方依赖。 */
(function () {
  "use strict";

  var state = {
    data: null,
    refDate: "",          // 以数据生成日作为“今天”，避免跨时区误差
    companies: [],        // 全部公司名
    keywords: [],         // 全部命中过的关键词
    selectedCompanies: null, // Set，null 表示尚未初始化
    selectedKeywords: new Set(),
    onlyNew: false,
    showClosed: false
  };

  var el = {
    statNew: document.getElementById("stat-new"),
    statRecent: document.getElementById("stat-recent"),
    statActive: document.getElementById("stat-active"),
    statUpdated: document.getElementById("stat-updated"),
    health: document.getElementById("health"),
    companyFilters: document.getElementById("company-filters"),
    keywordFilters: document.getElementById("keyword-filters"),
    onlyNew: document.getElementById("only-new"),
    showClosed: document.getElementById("show-closed"),
    resultCount: document.getElementById("result-count"),
    list: document.getElementById("job-list"),
    empty: document.getElementById("empty"),
    loadError: document.getElementById("load-error")
  };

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

  function safeUrl(url) {
    return /^https?:\/\//i.test(url || "") ? url : "#";
  }

  function formatUpdated(iso) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso || "–").slice(0, 16).replace("T", " ");
    function pad(n) { return n < 10 ? "0" + n : "" + n; }
    return pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + " " + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  /* ---------- 初始化 ---------- */

  function loadJobs() {
    fetch("data/jobs.json", { cache: "no-store" })
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then(function (data) {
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
        renderHeader();
        renderHealth();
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

  function renderHeader() {
    var jobs = state.data.jobs || [];
    var ref = state.refDate;
    var active = activeJobs();
    el.statNew.textContent = active.filter(function (j) { return j.first_seen === ref; }).length;
    el.statRecent.textContent = active.filter(function (j) {
      var d = dayDiff(j.first_seen, ref);
      return d >= 0 && d < 7;
    }).length;
    el.statActive.textContent = active.length;
    el.statUpdated.textContent = formatUpdated(state.data.generated_at);
    el.statUpdated.title = state.data.generated_at || "";
  }

  function renderHealth() {
    var sources = state.data.sources || [];
    el.health.innerHTML = sources.map(function (s) {
      var ok = s.status === "ok";
      var text = s.company + " · " + (ok ? "正常 · 命中 " + s.matched : "抓取异常，沿用上次数据");
      var title = ok ? ("本次抓取 " + s.fetched + " 条") : (s.error || "");
      return '<span class="pill ' + (ok ? "ok" : "bad") + '" title="' + escapeHtml(title) + '">' +
        '<span class="dot"></span>' + escapeHtml(text) + "</span>";
    }).join("");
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
      var on = state.selectedKeywords.has(kw);
      return '<button type="button" class="chip" data-keyword="' + escapeHtml(kw) + '" aria-pressed="' + on + '">' +
        escapeHtml(kw) + '<span class="count">' + count + "</span></button>";
    }).join("");
  }

  function effectiveKeywords(job) {
    if (!state.selectedKeywords.size) return job.matched || [];
    return (job.matched || []).filter(function (k) { return state.selectedKeywords.has(k); });
  }

  function visibleJobs() {
    var ref = state.refDate;
    return (state.data.jobs || []).filter(function (j) {
      if (j.closed_on && !state.showClosed) return false;
      if (!state.selectedCompanies.has(j.company)) return false;
      if (state.selectedKeywords.size) {
        var hit = (j.matched || []).some(function (k) { return state.selectedKeywords.has(k); });
        if (!hit) return false;
      }
      if (state.onlyNew) {
        var d = dayDiff(j.first_seen, ref);
        if (d < 0 || d >= 7) return false;
      }
      return true;
    }).sort(function (a, b) {
      if (!!a.closed_on !== !!b.closed_on) return a.closed_on ? 1 : -1;
      if (a.first_seen !== b.first_seen) return a.first_seen < b.first_seen ? 1 : -1;
      if (a.company !== b.company) return a.company < b.company ? -1 : 1;
      return a.title < b.title ? -1 : a.title > b.title ? 1 : 0;
    });
  }

  function renderList() {
    var ref = state.refDate;
    var jobs = visibleJobs();
    var activeTotal = activeJobs().length;
    el.resultCount.textContent = "显示 " + jobs.length + " / 在招 " + activeTotal + " 条";

    if (!jobs.length) {
      el.list.innerHTML = "";
      el.empty.hidden = false;
      return;
    }
    el.empty.hidden = true;

    el.list.innerHTML = jobs.map(function (j) {
      var age = dayDiff(j.first_seen, ref);
      var isNew = !j.closed_on && age >= 0 && age < 7;
      var badges = "";
      if (isNew) badges += '<span class="badge badge-new">NEW</span>';
      if (j.closed_on) badges += '<span class="badge badge-closed">已下架 ' + escapeHtml(j.closed_on) + "</span>";

      var meta = [
        '<span class="company">' + escapeHtml(j.company) + "</span>",
        escapeHtml(j.location || "地点未知"),
        j.category ? escapeHtml(j.category) : "",
        escapeHtml(j.employment || "")
      ].filter(Boolean).join("<span>·</span>");

      return '<article class="job' + (isNew ? " is-new" : "") + (j.closed_on ? " is-closed" : "") + '">' +
        '<div class="job-main">' +
          '<div class="job-title-row">' +
            '<h2 class="job-title">' + highlight(j.title, effectiveKeywords(j)) + "</h2>" + badges +
          "</div>" +
          '<div class="job-meta">' + meta +
            '<span class="seen">首次发现 ' + escapeHtml(j.first_seen) + "</span>" +
          "</div>" +
        "</div>" +
        '<a class="job-link" href="' + escapeHtml(safeUrl(j.url)) + '" target="_blank" rel="noopener noreferrer">' +
          (j.closed_on ? "查看原页" : "去投递 ↗") +
        "</a>" +
      "</article>";
    }).join("");
  }

  /* ---------- 事件绑定 ---------- */

  el.companyFilters.addEventListener("click", function (e) {
    var btn = e.target.closest("button[data-company]");
    if (!btn) return;
    var name = btn.getAttribute("data-company");
    if (state.selectedCompanies.has(name)) state.selectedCompanies.delete(name);
    else state.selectedCompanies.add(name);
    btn.setAttribute("aria-pressed", state.selectedCompanies.has(name) ? "true" : "false");
    renderList();
  });

  el.keywordFilters.addEventListener("click", function (e) {
    var btn = e.target.closest("button[data-keyword]");
    if (!btn) return;
    var kw = btn.getAttribute("data-keyword");
    if (state.selectedKeywords.has(kw)) state.selectedKeywords.delete(kw);
    else state.selectedKeywords.add(kw);
    btn.setAttribute("aria-pressed", state.selectedKeywords.has(kw) ? "true" : "false");
    renderList();
  });

  el.onlyNew.addEventListener("change", function () {
    state.onlyNew = el.onlyNew.checked;
    renderList();
  });

  el.showClosed.addEventListener("change", function () {
    state.showClosed = el.showClosed.checked;
    renderList();
  });

  loadJobs();
})();