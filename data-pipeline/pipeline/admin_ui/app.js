(() => {
  "use strict";

  const THEME_STORAGE_KEY = "edumap_admin_theme";
  const PAGE_SIZE_STORAGE_KEY = "edumap_admin_page_size";
  const DIST_EXPANDED_STORAGE_KEY = "edumap_admin_dist_expanded";
  const DRAWER_AUTO_NEXT_KEY = "edumap_admin_drawer_auto_next";
  const LOG_WRAP_KEY = "edumap_admin_log_wrap";
  const AUTO_REFRESH_STORAGE_KEY = "edumap_admin_auto_refresh_sec";
  const VALID_AUTO_REFRESH_SECS = [0, 60, 300];
  const PAGE_SIZE_OPTIONS = [20, 50, 100, 200];
  const VALID_TABS = ["runs", "stores", "failures", "logs"];
  const REASON_ONLINE_URL = "ONLINE_URL";

  function loadSavedAutoRefreshSec() {
    try {
      const parsed = Number(localStorage.getItem(AUTO_REFRESH_STORAGE_KEY));
      if (VALID_AUTO_REFRESH_SECS.includes(parsed)) return parsed;
    } catch (_e) {}
    return 0;
  }

  function loadSavedPageSize() {
    try {
      const parsed = Number(localStorage.getItem(PAGE_SIZE_STORAGE_KEY));
      if (PAGE_SIZE_OPTIONS.includes(parsed)) return parsed;
    } catch (_e) {}
    return 50;
  }

  function loadSavedDistExpanded() {
    try {
      return localStorage.getItem(DIST_EXPANDED_STORAGE_KEY) === "1";
    } catch (_e) {}
    return false;
  }

  function loadSavedBool(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      if (raw === "1") return true;
      if (raw === "0") return false;
    } catch (_e) {}
    return fallback;
  }

  function parseHashRoute() {
    const raw = (window.location.hash || "").replace(/^#/, "").trim();
    if (!raw) return { tab: null, params: new URLSearchParams() };
    const qIdx = raw.indexOf("?");
    const tabPart = (qIdx >= 0 ? raw.slice(0, qIdx) : raw).toLowerCase();
    const queryPart = qIdx >= 0 ? raw.slice(qIdx + 1) : "";
    return {
      tab: VALID_TABS.includes(tabPart) ? tabPart : null,
      params: new URLSearchParams(queryPart),
    };
  }

  function buildCurrentHashUrl(tabName) {
    const qs = new URLSearchParams();
    if (tabName === "runs") {
      if (state.runsStatus) qs.set("status", state.runsStatus);
      if (state.runsPage > 1) qs.set("runsPage", String(state.runsPage));
      if (state.selectedRunId) qs.set("runId", String(state.selectedRunId));
      if (state.runChangeType) qs.set("type", state.runChangeType);
      if (state.runChangeSearch) qs.set("q", state.runChangeSearch);
      if (state.runChangesPage > 1) qs.set("page", String(state.runChangesPage));
    } else if (tabName === "stores") {
      const q = document.getElementById("stores-search")?.value.trim() || "";
      const status = document.getElementById("stores-filter-status")?.value || "";
      const sigungu = document.getElementById("stores-filter-sigungu")?.value || "";
      const category = document.getElementById("stores-filter-category")?.value || "";
      const geo = document.getElementById("stores-filter-geocode")?.value || "";
      const sort = document.getElementById("stores-sort")?.value || "recent";
      if (q) qs.set("q", q);
      if (status) qs.set("status", status);
      if (sigungu) qs.set("sigungu", sigungu);
      if (category) qs.set("category", category);
      if (geo) qs.set("geocode", geo);
      if (sort && sort !== "recent") qs.set("sort", sort);
      if (state.storesPage > 1) qs.set("page", String(state.storesPage));
    } else if (tabName === "failures") {
      if (state.failuresRunId) qs.set("runId", state.failuresRunId);
      if (state.failuresReason) qs.set("reason", state.failuresReason);
      if (state.failuresSigungu) qs.set("sigungu", state.failuresSigungu);
      if (state.failuresSearch) qs.set("q", state.failuresSearch);
      if (state.failuresExcludeOnline) qs.set("excludeOnline", "1");
      if (state.failuresPage > 1) qs.set("page", String(state.failuresPage));
    }
    const qStr = qs.toString();
    return `#${tabName}${qStr ? `?${qStr}` : ""}`;
  }

  function syncUrlHash() {
    if (!filtersPopulated && (state.activeTab === "stores" || state.activeTab === "failures")) {
      return;
    }
    const targetHash = buildCurrentHashUrl(state.activeTab);
    if (window.location.hash !== targetHash) {
      try {
        window.history.replaceState(null, "", targetHash);
      } catch (_e) {
        window.location.hash = targetHash;
      }
    }
  }

  function applyHashParamsToState(tab, params) {
    if (tab === "runs") {
      const st = params.get("status") || "";
      state.runsStatus = ["success", "failed", "no_change"].includes(st) ? st : "";
      document.querySelectorAll("#runs-status-filter .seg-btn").forEach((b) => {
        b.classList.toggle("active", (b.getAttribute("data-status") || "") === state.runsStatus);
      });
      state.runsPage = Math.max(1, Number(params.get("runsPage") || 1) || 1);
      const rid = Number(params.get("runId") || 0);
      if (rid > 0) state.selectedRunId = rid;
      const ctype = params.get("type") || "";
      state.runChangeType = ["added", "updated", "removed"].includes(ctype) ? ctype : "";
      document.querySelectorAll("#run-change-filter .seg-btn").forEach((b) => {
        b.classList.toggle("active", (b.getAttribute("data-type") || "") === state.runChangeType);
      });
      state.runChangeSearch = params.get("q") || "";
      const sInput = document.getElementById("run-changes-search");
      if (sInput) sInput.value = state.runChangeSearch;
      state.runChangesPage = Math.max(1, Number(params.get("page") || 1) || 1);
    } else if (tab === "stores") {
      const sInput = document.getElementById("stores-search");
      if (sInput) sInput.value = params.get("q") || "";
      const stSel = document.getElementById("stores-filter-status");
      if (stSel) stSel.value = params.get("status") || "";
      const sgSel = document.getElementById("stores-filter-sigungu");
      if (sgSel) sgSel.value = params.get("sigungu") || "";
      const catSel = document.getElementById("stores-filter-category");
      if (catSel) catSel.value = params.get("category") || "";
      const geoSel = document.getElementById("stores-filter-geocode");
      if (geoSel) geoSel.value = params.get("geocode") || "";
      const sortSel = document.getElementById("stores-sort");
      if (sortSel) sortSel.value = params.get("sort") || "recent";
      state.storesPage = Math.max(1, Number(params.get("page") || 1) || 1);
      updateResetButtonState("stores");
    } else if (tab === "failures") {
      state.failuresRunId = params.get("runId") || "";
      state.failuresReason = params.get("reason") || "";
      state.failuresSigungu = params.get("sigungu") || "";
      state.failuresSearch = params.get("q") || "";
      state.failuresExcludeOnline = params.get("excludeOnline") === "1";
      state.failuresPage = Math.max(1, Number(params.get("page") || 1) || 1);
      const rSel = document.getElementById("failures-filter-run");
      if (rSel && state.failuresRunId) rSel.value = state.failuresRunId;
      const rsSel = document.getElementById("failures-filter-reason");
      if (rsSel) rsSel.value = state.failuresReason;
      const sgSel = document.getElementById("failures-filter-sigungu");
      if (sgSel) sgSel.value = state.failuresSigungu;
      const qInput = document.getElementById("failures-search");
      if (qInput) qInput.value = state.failuresSearch;
      const exChk = document.getElementById("failures-exclude-online");
      if (exChk) exChk.checked = state.failuresExcludeOnline;
      updateResetButtonState("failures");
    }
  }

  function updateResetButtonState(tabName) {
    if (tabName === "stores") {
      const btn = document.getElementById("stores-filter-reset");
      if (!btn) return;
      const searchEl = document.getElementById("stores-search");
      const statusEl = document.getElementById("stores-filter-status");
      const sigunguEl = document.getElementById("stores-filter-sigungu");
      const categoryEl = document.getElementById("stores-filter-category");
      const geocodeEl = document.getElementById("stores-filter-geocode");
      const sortEl = document.getElementById("stores-sort");

      const hasSearch = Boolean(searchEl?.value.trim());
      const hasStatus = Boolean(statusEl?.value);
      const hasSigungu = Boolean(sigunguEl?.value);
      const hasCategory = Boolean(categoryEl?.value);
      const hasGeocode = Boolean(geocodeEl?.value);
      const sortVal = sortEl?.value || "recent";
      const hasSort = Boolean(sortVal && sortVal !== "recent");

      searchEl?.classList.toggle("is-filter-active", hasSearch);
      statusEl?.classList.toggle("is-filter-active", hasStatus);
      sigunguEl?.classList.toggle("is-filter-active", hasSigungu);
      categoryEl?.classList.toggle("is-filter-active", hasCategory);
      geocodeEl?.classList.toggle("is-filter-active", hasGeocode);
      sortEl?.classList.toggle("is-filter-active", hasSort);

      const activeFilters = [];
      if (hasSearch) activeFilters.push("검색어");
      if (hasStatus) activeFilters.push("상태");
      if (hasSigungu) activeFilters.push("시·군");
      if (hasCategory) activeFilters.push("업종");
      if (hasGeocode) activeFilters.push("지오코딩");
      if (hasSort) activeFilters.push("정렬");
      const count = activeFilters.length;
      btn.classList.toggle("is-idle", count === 0);
      btn.title =
        count > 0
          ? `적용된 필터 ${count}개 (${activeFilters.join(", ")}) — 클릭하여 모두 초기화`
          : "적용된 필터 없음";
      const labelEl = btn.querySelector(".btn-reset-label");
      const nextText = count > 0 ? `초기화 (${count})` : "초기화";
      if (labelEl) labelEl.textContent = nextText;
      else btn.textContent = nextText;
    } else if (tabName === "failures") {
      const btn = document.getElementById("failures-filter-reset");
      if (!btn) return;
      const runEl = document.getElementById("failures-filter-run");
      const reasonEl = document.getElementById("failures-filter-reason");
      const sigunguEl = document.getElementById("failures-filter-sigungu");
      const searchEl = document.getElementById("failures-search");
      const excludeOnlineChipEl = document.getElementById("failures-exclude-online")?.closest(".filter-check-chip");

      const hasRun = Boolean(state.failuresRunId);
      const hasReason = Boolean(state.failuresReason);
      const hasSigungu = Boolean(state.failuresSigungu);
      const hasSearch = Boolean(searchEl ? searchEl.value.trim() : state.failuresSearch);
      const hasExcludeOnline = Boolean(state.failuresExcludeOnline);

      runEl?.classList.toggle("is-filter-active", hasRun);
      reasonEl?.classList.toggle("is-filter-active", hasReason);
      sigunguEl?.classList.toggle("is-filter-active", hasSigungu);
      searchEl?.classList.toggle("is-filter-active", hasSearch);
      excludeOnlineChipEl?.classList.toggle("is-filter-active", hasExcludeOnline);

      const activeFilters = [];
      if (hasRun) activeFilters.push("수집 회차");
      if (hasReason) activeFilters.push("실패 사유");
      if (hasSigungu) activeFilters.push("시·군");
      if (hasSearch) activeFilters.push("검색어");
      if (hasExcludeOnline) activeFilters.push("온라인 URL 제외");
      const count = activeFilters.length;
      btn.classList.toggle("is-idle", count === 0);
      btn.title =
        count > 0
          ? `적용된 필터 ${count}개 (${activeFilters.join(", ")}) — 클릭하여 모두 초기화`
          : "적용된 필터 없음";
      const labelEl = btn.querySelector(".btn-reset-label");
      const nextText = count > 0 ? `초기화 (${count})` : "초기화";
      if (labelEl) labelEl.textContent = nextText;
      else btn.textContent = nextText;
    }
  }

  function setTableLoading(tbodyId, isLoading) {
    const tbody = document.getElementById(tbodyId);
    const wrap = tbody?.closest(".table-wrap");
    if (!wrap) return;
    wrap.classList.toggle("is-loading", Boolean(isLoading));
    wrap.setAttribute("aria-busy", isLoading ? "true" : "false");
  }

  function highlightKeywordHtml(text, keyword) {
    const raw = String(text || "");
    const kw = String(keyword || "").trim();
    if (!kw) return esc(raw);
    const lowerRaw = raw.toLowerCase();
    const lowerKw = kw.toLowerCase();
    let result = "";
    let start = 0;
    while (start < raw.length) {
      const idx = lowerRaw.indexOf(lowerKw, start);
      if (idx === -1) {
        result += esc(raw.slice(start));
        break;
      }
      result += esc(raw.slice(start, idx));
      result += `<mark class="log-highlight">${esc(raw.slice(idx, idx + kw.length))}</mark>`;
      start = idx + kw.length;
    }
    return result;
  }

  const state = {
    csrfToken: "",
    activeTab: "runs",
    overview: null,
    wasSyncInProgress: false,
    pollTimer: null,
    autoRefreshSec: loadSavedAutoRefreshSec(),
    autoRefreshTimer: null,
    autoRefreshCountdownTimer: null,
    nextAutoRefreshAt: 0,
    lastLoadedAt: 0,
    isRefreshing: false,
    lastModalFocusedEl: null,
    pageSize: loadSavedPageSize(),
    distMode: "sigungu",
    distExpanded: loadSavedDistExpanded(),
    runsPage: 1,
    runsStatus: "",
    runsItems: [],
    selectedRunId: null,
    runChangeType: "",
    runChangeSearch: "",
    runChangesPage: 1,
    storesPage: 1,
    failuresPage: 1,
    failuresRunId: "",
    failuresReason: "",
    failuresSigungu: "",
    failuresSearch: "",
    failuresExcludeOnline: false,
    selectedFailureIds: new Set(),
    lastFailedBatchIds: [],
    failuresBulkRunning: false,
    failuresBulkRunningCount: 0,
    failuresViewingPastRun: false,
    logFiles: [],
    selectedLogFile: null,
    logLevel: "all",
    logWrap: loadSavedBool(LOG_WRAP_KEY, true),
    logFollow: false,
    logFollowTimer: null,
    lastLogLines: [],
    lastLogMeta: null,
    currentDrawerStoreId: null,
    currentDrawerData: null,
    drawerInitialForm: null,
    drawerPreviewPending: false,
    drawerGeocodeRunning: false,
    drawerMutating: false,
    drawerAutoNext: loadSavedBool(DRAWER_AUTO_NEXT_KEY, false),
    drawerListIds: [],
    drawerListIndex: -1,
  };

  function applyTheme(theme) {
    const next = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    const btn = document.getElementById("btn-theme-toggle");
    if (btn) {
      btn.textContent = next === "light" ? "🌙 다크 모드" : "☀️ 라이트 모드";
    }
    try {
      localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch (_e) {}
  }

  function formatUptime(seconds) {
    const s = Math.max(0, Math.floor(Number(seconds) || 0));
    const days = Math.floor(s / 86400);
    const hours = Math.floor((s % 86400) / 3600);
    const mins = Math.floor((s % 3600) / 60);
    if (days > 0) return `${days}일 ${hours}시간`;
    if (hours > 0) return `${hours}시간 ${mins}분`;
    if (mins > 0) return `${mins}분`;
    return `${s}초`;
  }

  function formatAutoRefreshLabel(sec) {
    if (sec <= 0) return "수동";
    return sec >= 60 ? `${sec / 60}분` : `${sec}초`;
  }

  function formatAutoRefreshCountdown(remainSec) {
    const safeSec = Math.max(1, Math.ceil(remainSec));
    if (safeSec >= 60) {
      const mins = Math.floor(safeSec / 60);
      const secs = safeSec % 60;
      return secs > 0 ? `다음 자동 갱신까지 ${mins}분 ${secs}초` : `다음 자동 갱신까지 ${mins}분`;
    }
    return `다음 자동 갱신까지 ${safeSec}초`;
  }

  function updateAutoRefreshCountdownTooltip() {
    const group = document.getElementById("refresh-split-group");
    const menuBtn = document.getElementById("auto-refresh-menu-btn");
    if (!group) return;
    if (state.autoRefreshSec <= 0 || state.nextAutoRefreshAt <= 0) {
      group.dataset.countdown = "";
      if (menuBtn) menuBtn.title = "자동 갱신 주기 설정 (현재 수동)";
      return;
    }
    const remainSec = Math.max(1, Math.ceil((state.nextAutoRefreshAt - Date.now()) / 1000));
    const text = formatAutoRefreshCountdown(remainSec);
    group.dataset.countdown = text;
    if (menuBtn) menuBtn.title = text;
  }

  function updateAutoRefreshUI() {
    const isActive = state.autoRefreshSec > 0;
    const group = document.getElementById("refresh-split-group");
    const dot = document.getElementById("auto-refresh-dot");
    const label = document.getElementById("auto-refresh-label");
    const menu = document.getElementById("auto-refresh-menu");
    if (group) group.classList.toggle("is-auto-active", isActive);
    if (dot) dot.classList.toggle("hidden", !isActive);
    if (label) label.textContent = formatAutoRefreshLabel(state.autoRefreshSec);
    if (menu) {
      menu.querySelectorAll(".auto-refresh-option").forEach((opt) => {
        const active = Number(opt.dataset.autoRefreshSec) === state.autoRefreshSec;
        opt.classList.toggle("active", active);
        opt.setAttribute("aria-checked", active ? "true" : "false");
      });
    }
    document.querySelectorAll(".mobile-auto-refresh-btn").forEach((btn) => {
      const active = Number(btn.dataset.autoRefreshSec) === state.autoRefreshSec;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    updateAutoRefreshCountdownTooltip();
  }

  function stopAutoRefresh() {
    if (state.autoRefreshTimer) {
      clearInterval(state.autoRefreshTimer);
      state.autoRefreshTimer = null;
    }
    if (state.autoRefreshCountdownTimer) {
      clearInterval(state.autoRefreshCountdownTimer);
      state.autoRefreshCountdownTimer = null;
    }
    state.nextAutoRefreshAt = 0;
    updateAutoRefreshCountdownTooltip();
  }

  function isShortcutModalOpen() {
    const modal = document.getElementById("shortcut-modal");
    return Boolean(modal && !modal.classList.contains("hidden"));
  }

  function closeSettingsMenu() {
    const menu = document.getElementById("settings-menu");
    const btn = document.getElementById("settings-menu-btn");
    if (menu) menu.classList.add("hidden");
    if (btn) btn.setAttribute("aria-expanded", "false");
  }

  function closeAutoRefreshMenu() {
    const menu = document.getElementById("auto-refresh-menu");
    const btn = document.getElementById("auto-refresh-menu-btn");
    const group = document.getElementById("refresh-split-group");
    if (menu) menu.classList.add("hidden");
    if (btn) btn.setAttribute("aria-expanded", "false");
    if (group) group.classList.remove("is-menu-open");
  }

  function closeAllMenus(except = "") {
    if (except !== "settings") closeSettingsMenu();
    if (except !== "autoRefresh") closeAutoRefreshMenu();
  }

  function toggleDropdownMenu(menuEl, btnEl, key) {
    if (!menuEl || !btnEl) return;
    const isHidden = menuEl.classList.contains("hidden");
    if (!isHidden) {
      menuEl.classList.add("hidden");
      btnEl.setAttribute("aria-expanded", "false");
      return;
    }
    closeAllMenus(key);
    menuEl.classList.remove("is-align-left");
    menuEl.classList.remove("hidden");
    btnEl.setAttribute("aria-expanded", "true");
    const rect = menuEl.getBoundingClientRect();
    if (rect.left < 12) {
      menuEl.classList.add("is-align-left");
      const shifted = menuEl.getBoundingClientRect();
      if (shifted.right > window.innerWidth - 12) {
        menuEl.classList.remove("is-align-left");
      }
    }
  }

  function openShortcutModal(returnFocusEl = null) {
    const modal = document.getElementById("shortcut-modal");
    if (!modal) return;
    const activeEl = returnFocusEl || (document.activeElement instanceof HTMLElement ? document.activeElement : null);
    const settingsMenu = document.getElementById("settings-menu");
    const settingsBtn = document.getElementById("settings-menu-btn");
    state.lastModalFocusedEl = activeEl && settingsMenu?.contains(activeEl) ? settingsBtn : activeEl;
    closeAllMenus();
    modal.classList.remove("hidden");
    document.body.classList.add("is-modal-open");
    const focusTarget = modal.querySelector('button:not([disabled]):not(.modal-close), .modal-close:not([disabled])');
    if (focusTarget) {
      requestAnimationFrame(() => focusTarget.focus());
    }
  }

  function closeShortcutModal() {
    const modal = document.getElementById("shortcut-modal");
    if (!modal || modal.classList.contains("hidden")) return;
    modal.classList.add("hidden");
    document.body.classList.remove("is-modal-open");
    if (state.lastModalFocusedEl && document.contains(state.lastModalFocusedEl)) {
      state.lastModalFocusedEl.focus();
      state.lastModalFocusedEl = null;
    }
  }

  function isImeComposing(e) {
    return Boolean(e && (e.isComposing || e.keyCode === 229));
  }

  function canRunAutoRefresh() {
    const settingsMenu = document.getElementById("settings-menu");
    const autoMenu = document.getElementById("auto-refresh-menu");
    const isMenuOpen = Boolean(
      (settingsMenu && !settingsMenu.classList.contains("hidden")) ||
      (autoMenu && !autoMenu.classList.contains("hidden"))
    );
    const activeTag = (document.activeElement?.tagName || "").toUpperCase();
    const isEditingInput =
      activeTag === "INPUT" ||
      activeTag === "TEXTAREA" ||
      activeTag === "SELECT" ||
      Boolean(document.activeElement?.isContentEditable);
    return (
      document.visibilityState === "visible" &&
      !state.isRefreshing &&
      !state.overview?.sync?.syncInProgress &&
      !state.failuresBulkRunning &&
      !state.drawerMutating &&
      !state.drawerGeocodeRunning &&
      !isDrawerDirty() &&
      !isShortcutModalOpen() &&
      !isMenuOpen &&
      !isEditingInput
    );
  }

  async function refreshDashboard({ manual = false } = {}) {
    if (state.isRefreshing) return;
    const refreshBtn = document.getElementById("btn-refresh-all");
    const refreshLabel = document.getElementById("refresh-btn-label");
    state.isRefreshing = true;
    if (manual && refreshBtn) {
      refreshBtn.disabled = true;
      refreshBtn.classList.add("is-spinning");
      if (refreshLabel) refreshLabel.textContent = "갱신 중...";
    }
    try {
      await loadOverview();
      if (state.activeTab === "runs") {
        await loadRuns();
      } else if (state.activeTab === "stores") {
        await loadStores();
      } else if (state.activeTab === "failures") {
        await loadFailures();
      } else if (state.activeTab === "logs") {
        if (manual || !state.logFollow) {
          await loadLogFiles(state.selectedLogFile);
        }
      }
      if (manual) {
        if (state.autoRefreshSec > 0) {
          startAutoRefresh(state.autoRefreshSec);
        }
        showToast("최신 상태로 새로고침했습니다.");
      }
    } finally {
      state.isRefreshing = false;
      if (manual && refreshBtn) {
        refreshBtn.disabled = false;
        refreshBtn.classList.remove("is-spinning");
        if (refreshLabel) refreshLabel.textContent = "새로고침";
      }
    }
  }

  function startAutoRefresh(sec) {
    stopAutoRefresh();
    const parsed = Number(sec);
    const nextSec = VALID_AUTO_REFRESH_SECS.includes(parsed) ? parsed : 0;
    state.autoRefreshSec = nextSec;
    try {
      localStorage.setItem(AUTO_REFRESH_STORAGE_KEY, String(nextSec));
    } catch (_e) {}
    if (nextSec <= 0) {
      updateAutoRefreshUI();
      return;
    }

    state.nextAutoRefreshAt = Date.now() + nextSec * 1000;
    updateAutoRefreshUI();

    state.autoRefreshCountdownTimer = setInterval(() => {
      updateAutoRefreshCountdownTooltip();
    }, 1000);

    state.autoRefreshTimer = setInterval(() => {
      state.nextAutoRefreshAt = Date.now() + nextSec * 1000;
      updateAutoRefreshCountdownTooltip();
      if (!canRunAutoRefresh()) return;
      refreshDashboard({ manual: false }).catch(() => {});
    }, nextSec * 1000);
  }

  const SYNC_PHASE_ORDER = ["starting", "fetching", "normalizing", "geocoding", "building"];

  function fmtDuration(seconds) {
    const total = Math.max(0, Math.round(Number(seconds || 0)));
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    if (h > 0) return `${h}시간 ${m}분 ${s}초`;
    if (m > 0) return `${m}분 ${s}초`;
    return `${s}초`;
  }

  function renderSyncSteps(activeIdx, labelMap) {
    const el = document.getElementById("sync-progress-steps");
    if (!el) return;
    el.innerHTML = SYNC_PHASE_ORDER.map((p, i) => {
      const cls = i < activeIdx ? "done" : i === activeIdx ? "active" : "";
      const mark = i < activeIdx ? "✓" : String(i + 1);
      return `<span class="sync-step ${cls}"><b>${mark}</b>${esc(labelMap[p] || p)}</span>`;
    }).join("");
  }

  // 서버가 내려준 경과 시간에 클라이언트 경과분을 더해 1초 단위로 갱신(폴링 주기와 무관하게 흐르도록)
  function tickSyncTiming() {
    const t = state.syncTiming;
    if (!t) return;
    const drift = (Date.now() - t.receivedAt) / 1000;
    const total = t.elapsed + drift;
    const phase = t.phaseElapsed + drift;
    const elapsedEl = document.getElementById("sync-progress-elapsed");
    const phaseEl = document.getElementById("sync-progress-phase-elapsed");
    const etaEl = document.getElementById("sync-progress-eta");
    if (elapsedEl) elapsedEl.textContent = `전체 경과 ${fmtDuration(total)}`;
    if (phaseEl) phaseEl.textContent = `현재 단계 ${fmtDuration(phase)}째`;
    if (etaEl) {
      if (t.total > 0 && t.processed > 0 && t.processed < t.total && phase >= 5) {
        const remain = (phase / t.processed) * (t.total - t.processed);
        etaEl.textContent = `예상 남은 시간 약 ${fmtDuration(remain)}`;
      } else {
        etaEl.textContent = "";
      }
    }
  }

  let syncTimingTimer = null;
  function startSyncTimingTicker() {
    if (syncTimingTimer) return;
    syncTimingTimer = setInterval(tickSyncTiming, 1000);
  }
  function stopSyncTimingTicker() {
    if (!syncTimingTimer) return;
    clearInterval(syncTimingTimer);
    syncTimingTimer = null;
  }

  function fmtElapsed(seconds) {
    const sec = Number(seconds || 0);
    if (sec < 60) return `${sec.toFixed(1)}초`;
    const totalSec = Math.round(sec);
    const hours = Math.floor(totalSec / 3600);
    const mins = Math.floor((totalSec % 3600) / 60);
    const remSec = totalSec % 60;
    if (hours > 0) return `${hours}시간 ${mins}분 ${remSec}초`;
    return `${mins}분 ${remSec}초`;
  }

  // ------------------------------------------------------------------
  // 유틸리티
  // ------------------------------------------------------------------
  function esc(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtNum(n) {
    return Number(n || 0).toLocaleString("ko-KR");
  }

  function fmtDateTime(iso) {
    if (!iso) return "-";
    return String(iso).replace("T", " ").replace("+09:00", "");
  }

  function fmtShortDate(iso) {
    if (!iso) return "-";
    return String(iso).slice(0, 10);
  }

  function fmtBytes(bytes) {
    const n = Number(bytes || 0);
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function fmtRemaining(iso) {
    if (!iso) return "";
    const target = Date.parse(iso);
    if (Number.isNaN(target)) return "";
    const diffSec = Math.floor((target - Date.now()) / 1000);
    if (diffSec <= 0) return "곧 실행 예정";
    const days = Math.floor(diffSec / 86400);
    const hours = Math.floor((diffSec % 86400) / 3600);
    const mins = Math.floor((diffSec % 3600) / 60);
    if (days > 0) return `${days}일 ${hours}시간 후`;
    if (hours > 0) return `${hours}시간 ${mins}분 후`;
    return `${Math.max(1, mins)}분 후`;
  }

  function debounce(fn, delayMs) {
    let timer = null;
    return (...args) => {
      clearTimeout(timer);
      timer = setTimeout(() => fn(...args), delayMs);
    };
  }

  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (_err) {
        // 폴백으로 진행
      }
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (_err) {
      ok = false;
    }
    document.body.removeChild(ta);
    return ok;
  }

  function showToast(msg, isError = false) {
    const el = document.getElementById("toast-banner");
    el.textContent = msg;
    el.setAttribute("role", isError ? "alert" : "status");
    el.classList.toggle("toast-error", isError);
    el.classList.remove("hidden");
    clearTimeout(el._timer);
    el._timer = setTimeout(() => el.classList.add("hidden"), 5000);
  }

  async function apiFetch(url, options = {}) {
    const headers = Object.assign({}, options.headers || {});
    if (options.method && options.method !== "GET" && state.csrfToken) {
      headers["X-CSRF-Token"] = state.csrfToken;
    }
    const resp = await fetch(url, { ...options, headers });
    if (resp.status === 401) {
      window.location.href = "/login";
      throw new Error("unauthorized");
    }
    return resp;
  }

  async function apiJson(url, options = {}) {
    const resp = await apiFetch(url, options);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const err = new Error(data.message || `요청 처리에 실패했습니다 (HTTP ${resp.status}).`);
      err.status = resp.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  async function downloadWithAuth(url, fallbackFilename) {
    try {
      const resp = await apiFetch(url);
      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}));
        showToast(errData.message || `다운로드에 실패했습니다 (HTTP ${resp.status}).`, true);
        return;
      }
      const disp = resp.headers.get("Content-Disposition") || "";
      const match = disp.match(/filename="([^"]+)"/i);
      const filename = match ? match[1] : fallbackFilename;
      const blob = await resp.blob();
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = objUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(objUrl), 2000);
    } catch (err) {
      if (err && err.message === "unauthorized") return;
      showToast("파일 다운로드 중 통신 오류가 발생했습니다.", true);
    }
  }

  const reqSeq = {
    overview: 0,
    runs: 0,
    runChanges: 0,
    stores: 0,
    failures: 0,
    logFiles: 0,
    logContent: 0,
  };

  const reqControllers = {
    runs: null,
    runChanges: null,
    stores: null,
    failures: null,
    logContent: null,
  };

  function beginAbortableRequest(key) {
    if (reqControllers[key]) {
      try {
        reqControllers[key].abort();
      } catch (_e) {}
    }
    const ctrl = new AbortController();
    reqControllers[key] = ctrl;
    return ctrl;
  }

  function isAbortError(err) {
    return Boolean(err && err.name === "AbortError");
  }

  const MAP_ICON_KAKAO = `<svg class="map-btn-icon" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2C7.86 2 4.5 5.36 4.5 9.5c0 5.33 6.67 11.73 6.95 12a.78.78 0 0 0 1.1 0c.28-.27 6.95-6.67 6.95-12C19.5 5.36 16.14 2 12 2zm0 10.5a3 3 0 1 1 0-6 3 3 0 0 1 0 6z"/></svg>`;
  const MAP_ICON_NAVER = `<svg class="map-btn-icon" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path fill-rule="evenodd" d="M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zm2.5 4.2v9.6h3.05v-4.88l3.08 4.88h2.87V7.2h-3.05v4.88L10.37 7.2H7.5z" clip-rule="evenodd"/></svg>`;
  const MAP_ICON_GOOGLE = `<svg class="map-btn-icon" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12.24 10.285V14.4h6.806c-.275 1.765-2.056 5.174-6.806 5.174-4.095 0-7.439-3.389-7.439-7.574s3.345-7.574 7.439-7.574c2.33 0 3.891.989 4.785 1.849l3.254-3.138C18.189 1.186 15.479 0 12.24 0c-6.635 0-12 5.365-12 12s5.365 12 12 12c6.926 0 11.52-4.869 11.52-11.726 0-.788-.085-1.39-.189-1.989H12.24z"/></svg>`;
  const COPY_HINT_ICON_SVG = `<span class="copy-hint" aria-hidden="true"><svg class="copy-hint-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg></span>`;
  const BTN_ICON_COPY = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>`;
  const BTN_ICON_PIN = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 17v5"></path><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"></path></svg>`;
  const BTN_ICON_UNPIN = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="2" y1="2" x2="22" y2="22"></line><line x1="12" y1="17" x2="12" y2="22"></line><path d="M9 9v1.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V17h12"></path><path d="M15 9.34V6h1a2 2 0 0 0 0-4H7.89"></path></svg>`;
  const BTN_ICON_REFRESH = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"></path><path d="M3 3v5h5"></path><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"></path><path d="M16 16h5v5"></path></svg>`;
  const BTN_ICON_SEARCH = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>`;
  const SEG_ICON_SEARCH = `<svg class="seg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>`;
  const SEG_ICON_CROSSHAIR = `<svg class="seg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"></circle><line x1="22" y1="12" x2="18" y2="12"></line><line x1="6" y1="12" x2="2" y2="12"></line><line x1="12" y1="6" x2="12" y2="2"></line><line x1="12" y1="22" x2="12" y2="18"></line></svg>`;

  function buildMapLinks(item, { extended = false } = {}) {
    const name = item.name || "";
    const sigungu = item.sigungu || "";
    const keyword = sigungu && sigungu !== "전남 외" ? `${sigungu} ${name}` : name;
    const lat = Number(item.latitude);
    const lng = Number(item.longitude);
    const hasCoords =
      item.latitude !== null &&
      item.latitude !== undefined &&
      item.longitude !== null &&
      item.longitude !== undefined &&
      Number.isFinite(lat) &&
      Number.isFinite(lng);

    const safeKakaoName = name.replace(/,/g, " ").replace(/\s+/g, " ").trim();
    const kakaoUrl = hasCoords
      ? `https://map.kakao.com/link/map/${encodeURIComponent(safeKakaoName)},${lat},${lng}`
      : `https://map.kakao.com/link/search/${encodeURIComponent(keyword)}`;

    if (!extended) {
      return `
        <div class="map-links">
          <a class="map-btn map-btn-kakao" href="${esc(kakaoUrl)}" target="_blank" rel="noopener noreferrer" title="${hasCoords ? "카카오맵 좌표 위치 보기" : "카카오맵 상호 검색"}">${MAP_ICON_KAKAO}<span>카카오맵</span></a>
        </div>
      `;
    }

    const naverUrl = hasCoords
      ? `https://map.naver.com/p/search/${encodeURIComponent(`${lat},${lng}`)}`
      : `https://map.naver.com/p/search/${encodeURIComponent(keyword)}`;
    const googleUrl = hasCoords
      ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${lat},${lng}`)}`
      : `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(keyword)}`;

    return `
      <div class="map-links">
        <a class="map-btn map-btn-kakao" href="${esc(kakaoUrl)}" target="_blank" rel="noopener noreferrer" title="${hasCoords ? "카카오맵 좌표 위치 보기" : "카카오맵 상호 검색"}">${MAP_ICON_KAKAO}<span>카카오맵</span></a>
        <a class="map-btn map-btn-naver" href="${esc(naverUrl)}" target="_blank" rel="noopener noreferrer" title="${hasCoords ? "네이버지도 좌표 위치 보기" : "네이버지도 상호 검색"}">${MAP_ICON_NAVER}<span>네이버지도</span></a>
        <a class="map-btn map-btn-google" href="${esc(googleUrl)}" target="_blank" rel="noopener noreferrer" title="${hasCoords ? "구글맵 좌표 위치 보기" : "구글맵 상호 검색"}">${MAP_ICON_GOOGLE}<span>구글맵</span></a>
      </div>
    `;
  }

  function renderGeocodeBadge(item, { badgeOnly = false } = {}) {
    const gs = item.geocodeStatus;
    const isManual = item.geocodeStage === "manual" || Boolean(item.isManualCoordinate);
    if (gs === "geocoded") {
      const badgeHtml = isManual
        ? `<span class="badge badge-manual">수동 지정</span>`
        : `<span class="badge badge-geocoded">변환성공</span>`;
      if (badgeOnly) {
        return badgeHtml;
      }
      const coords =
        item.latitude !== null && item.longitude !== null
          ? `<div class="cell-mono cell-coords">${Number(item.latitude).toFixed(5)}, ${Number(item.longitude).toFixed(5)}</div>`
          : "";
      const stage = item.geocodeStage ? `<div class="cell-sub">${esc(item.geocodeStage)}</div>` : "";
      return `${badgeHtml}${coords}${stage}`;
    }
    if (gs === "online_url") {
      return `<span class="badge badge-online">온라인 URL</span>`;
    }
    if (gs === "transient_error") {
      return `<span class="badge badge-transient">일시 오류</span>`;
    }
    if (gs === "noop") {
      return `<span class="badge badge-muted">미사용(none)</span>`;
    }
    if (badgeOnly) {
      return `<span class="badge badge-failed">변환실패</span>`;
    }
    const reason = item.geocodeFailReasonLabel
      ? `<div class="cell-sub">${esc(item.geocodeFailReasonLabel)}</div>`
      : "";
    return `<span class="badge badge-failed">변환실패</span>${reason}`;
  }

  function renderChangeBadge(changeType) {
    if (changeType === "added") return `<span class="badge badge-added">추가</span>`;
    if (changeType === "updated") return `<span class="badge badge-updated">수정</span>`;
    if (changeType === "removed") return `<span class="badge badge-removed">삭제</span>`;
    return `<span class="badge badge-muted">${esc(changeType)}</span>`;
  }

  function renderRunStatusBadge(status) {
    if (status === "success") return `<span class="badge badge-success">갱신완료</span>`;
    if (status === "no_change") return `<span class="badge badge-no_change">변동없음</span>`;
    if (status === "running") return `<span class="badge badge-running">수집중</span>`;
    if (status === "failed") return `<span class="badge badge-failed">오류</span>`;
    return `<span class="badge badge-muted">${esc(status)}</span>`;
  }

  function renderPagination(containerEl, total, page, pageSize, onPage) {
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    const iconFirst = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="11 17 6 12 11 7"></polyline><polyline points="18 17 13 12 18 7"></polyline></svg>`;
    const iconPrev = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 18 9 12 15 6"></polyline></svg>`;
    const iconNext = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"></polyline></svg>`;
    const iconLast = `<svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="13 17 18 12 13 7"></polyline><polyline points="6 17 11 12 6 7"></polyline></svg>`;
    containerEl.innerHTML = `
      <span>총 ${fmtNum(total)}건 (${page} / ${totalPages} 페이지)</span>
      <div class="pagination-controls">
        <button type="button" class="btn btn-ghost btn-sm" ${page <= 1 ? "disabled" : ""} data-page="1">${iconFirst}<span>처음</span></button>
        <button type="button" class="btn btn-ghost btn-sm" ${page <= 1 ? "disabled" : ""} data-page="${page - 1}">${iconPrev}<span>이전</span></button>
        <button type="button" class="btn btn-ghost btn-sm" ${page >= totalPages ? "disabled" : ""} data-page="${page + 1}"><span>다음</span>${iconNext}</button>
        <button type="button" class="btn btn-ghost btn-sm" ${page >= totalPages ? "disabled" : ""} data-page="${totalPages}"><span>마지막</span>${iconLast}</button>
      </div>
    `;
    containerEl.querySelectorAll("button[data-page]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const next = Number(btn.getAttribute("data-page"));
        if (next >= 1 && next <= totalPages && next !== page) {
          onPage(next);
          const card = containerEl.closest(".panel-card");
          if (card && !containerEl.classList.contains("compact")) {
            const tableWrap = card.querySelector(".table-wrap");
            if (tableWrap) tableWrap.scrollTop = 0;
            card.scrollIntoView({ block: "start", behavior: "smooth" });
          }
        }
      });
    });
  }

  function syncPageSizeSelects() {
    document.querySelectorAll("select[data-page-size-select]").forEach((sel) => {
      sel.value = String(state.pageSize);
    });
  }

  // ------------------------------------------------------------------
  // 상단 상태 바 & 개요 로드
  // ------------------------------------------------------------------
  let filtersPopulated = false;
  let pendingHashFilter = null;

  async function loadOverview() {
    const mySeq = ++reqSeq.overview;
    let shouldScheduleSyncPoll = false;
    try {
      const data = await apiJson("/api/overview");
      if (mySeq !== reqSeq.overview) return;
      state.overview = data;
      state.lastLoadedAt = Date.now();
      state.csrfToken = data.user?.csrfToken || "";

      const username = data.user?.username || "admin";
      const userChipName = document.getElementById("user-chip-name");
      if (userChipName) userChipName.textContent = username;
      const menuUserBadge = document.getElementById("menu-user-badge");
      if (menuUserBadge) menuUserBadge.textContent = username;

      const bm = data.buildMeta || {};
      const metaEl = document.getElementById("build-meta-text");
      if (metaEl) {
        metaEl.textContent = `화면 갱신: ${fmtDateTime(data.serverTime)}`;
        metaEl.title = "대시보드가 서버에서 최신 상태를 불러온 시각";
      }

      // 설정 메뉴: 서버 상태 / 빌드 버전 업데이트 (notify-server 대시보드 형식과 동일)
      const settingsStatusEl = document.getElementById("settings-server-status");
      if (settingsStatusEl) {
        const uptimeStr = typeof data.uptimeSeconds === "number" ? ` · 가동 ${formatUptime(data.uptimeSeconds)}` : "";
        let statusText = "대기";
        let statusCls = "is-idle";
        if (data.serverStatus === "ok") {
          statusText = "정상";
          statusCls = "is-healthy";
        } else if (data.serverStatus === "running") {
          statusText = "수집 중";
          statusCls = "is-running";
        } else if (data.serverStatus === "error") {
          statusText = "오류";
          statusCls = "is-unhealthy";
        }
        settingsStatusEl.textContent = `${statusText}${uptimeStr}`;
        settingsStatusEl.className = `settings-server-val ${statusCls}`;
      }
      const settingsVersionEl = document.getElementById("settings-server-version");
      if (settingsVersionEl) {
        const rawVer = String(bm.version || "dev");
        const verStr = rawVer.startsWith("v") ? rawVer : `v${rawVer}`;
        const rawBuild = bm.buildNumber && bm.buildNumber !== "unknown" ? String(bm.buildNumber) : "";
        const buildSuffix = rawBuild ? (/^\d+$/.test(rawBuild) ? ` (#${rawBuild})` : ` (${rawBuild})`) : "";
        settingsVersionEl.textContent = `${verStr}${buildSuffix}`;
        settingsVersionEl.title =
          bm.gitCommit && bm.gitCommit !== "unknown" ? `Git 커밋: ${bm.gitCommit}` : "";
      }

      // 서버 상태 배지
      const pill = document.getElementById("server-status-pill");
      const statusLabel = document.getElementById("server-status-label");
      pill.className = "status-pill";
      if (data.serverStatus === "running") {
        pill.classList.add("status-running");
        statusLabel.textContent = "수집 중";
        pill.title = "클릭하여 수집 이력 보기 (수집 진행 중)";
      } else if (data.serverStatus === "error") {
        pill.classList.add("status-error");
        statusLabel.textContent = "오류";
        pill.title = "클릭하여 에러 로그 확인";
      } else if (data.serverStatus === "ok") {
        pill.classList.add("status-ok");
        statusLabel.textContent = "정상";
        pill.title = "클릭하여 수집 이력 보기";
      } else {
        pill.classList.add("status-idle");
        statusLabel.textContent = "대기";
        pill.title = "클릭하여 수집 이력 보기";
      }

      // 즉시 수집 버튼 상태 및 실시간 진행률 포매팅
      const triggerBtn = document.getElementById("btn-trigger-sync");
      const inProgress = Boolean(data.sync?.syncInProgress);
      const adminTaskBusy = Boolean(data.sync?.adminTaskInProgress);
      const syncPhase = data.sync?.syncPhase || "";
      const syncProcessed = Number(data.sync?.syncProcessed || 0);
      const syncTotal = Number(data.sync?.syncTotal || 0);
      const phaseLabelMap = {
        starting: "수집 준비 중",
        fetching: "교육청 목록 수집 중",
        normalizing: "데이터 정규화 중",
        geocoding: "좌표 변환(지오코딩) 중",
        building: "앱 배포 데이터·이력 DB 반영 중",
      };
      const phaseText = data.sync?.syncProgressDetail || phaseLabelMap[syncPhase] || "현재 백그라운드 수집 진행 중";
      const pct = syncTotal > 0 ? Math.min(100, (syncProcessed / syncTotal) * 100) : null;
      const progressText =
        inProgress && syncTotal > 0
          ? `${phaseText} (${fmtNum(syncProcessed)} / ${fmtNum(syncTotal)}건 · ${pct.toFixed(1)}%)`
          : phaseText;

      triggerBtn.disabled = !data.canTriggerSync || inProgress || adminTaskBusy;
      const triggerLabel = document.getElementById("trigger-sync-label");
      const triggerText = inProgress
        ? (pct !== null ? `수집 진행 중 (${Math.round(pct)}%)...` : "수집 진행 중...")
        : adminTaskBusy
        ? "작업 처리 중..."
        : "지금 즉시 수집 실행";
      if (triggerLabel) triggerLabel.textContent = triggerText;
      else triggerBtn.textContent = triggerText;

      // 알림 테스트 버튼 상태
      const notifyBtn = document.getElementById("btn-test-notify");
      if (notifyBtn) {
        const canNotify = Boolean(data.canTestNotify);
        notifyBtn.disabled = !canNotify;
        notifyBtn.title = canNotify
          ? "텔레그램(notify-server)으로 테스트 알림을 발송합니다"
          : "NOTIFY_API_URL / NOTIFY_APP_KEY 미설정 상태입니다";
      }

      // 수집 진행 중 전용 프로그레스 배너
      const bannerEl = document.getElementById("sync-progress-banner");
      if (bannerEl) {
        if (inProgress) {
          bannerEl.classList.remove("hidden");
          const phaseIdx = SYNC_PHASE_ORDER.indexOf(syncPhase);
          const stageName = phaseLabelMap[syncPhase] || "데이터 수집 진행 중";
          const stageTitle = phaseIdx >= 0 ? `단계 ${phaseIdx + 1}/${SYNC_PHASE_ORDER.length} · ${stageName}` : stageName;
          renderSyncSteps(phaseIdx, phaseLabelMap);
          state.syncTiming = {
            elapsed: Number(data.sync?.syncElapsedSeconds ?? 0),
            phaseElapsed: Number(data.sync?.syncPhaseElapsedSeconds ?? 0),
            receivedAt: Date.now(),
            phase: syncPhase,
            processed: syncProcessed,
            total: syncTotal,
          };
          tickSyncTiming();
          startSyncTimingTicker();
          document.getElementById("sync-progress-title").textContent = stageTitle;
          document.getElementById("sync-progress-detail").textContent =
            data.sync?.syncProgressDetail || "백그라운드에서 공식 사용처 데이터를 수집·반영하고 있습니다.";
          const countEl = document.getElementById("sync-progress-count");
          const fillEl = document.getElementById("sync-progress-fill");
          if (syncTotal > 0 && pct !== null) {
            countEl.textContent = `${fmtNum(syncProcessed)} / ${fmtNum(syncTotal)}건 (${pct.toFixed(1)}%)`;
            fillEl.classList.remove("indeterminate");
            fillEl.style.width = `${pct.toFixed(1)}%`;
          } else {
            countEl.textContent = "처리 중 · 건수 집계 전";
            fillEl.classList.add("indeterminate");
            fillEl.style.width = "";
          }
        } else {
          bannerEl.classList.add("hidden");
          state.syncTiming = null;
          stopSyncTimingTicker();
        }
      }

      // KPI 1: 이전 수집 (하단 수집 이력·지오코딩 실패와 동일하게 수집 시작 시각 기준으로 통일)
      const latestRun = data.history?.latestRun;
      const latestCompleted = data.history?.latestCompletedRun;
      const displayRun = inProgress ? latestCompleted : latestRun;
      const lastSyncAt = displayRun?.startedAt || displayRun?.finishedAt || data.sync?.lastSyncAt;
      const lastSyncEl = document.getElementById("kpi-last-sync");
      lastSyncEl.textContent = fmtDateTime(lastSyncAt);
      if (displayRun?.startedAt && displayRun?.finishedAt) {
        lastSyncEl.title = `수집 시작: ${fmtDateTime(displayRun.startedAt)} · 완료: ${fmtDateTime(displayRun.finishedAt)}`;
      } else if (lastSyncAt) {
        lastSyncEl.title = `수집 시작: ${fmtDateTime(lastSyncAt)}`;
      } else {
        lastSyncEl.title = "";
      }
      const lastSyncSubEl = document.getElementById("kpi-last-sync-sub");
      if (inProgress) {
        lastSyncSubEl.textContent = progressText;
        lastSyncSubEl.title = progressText;
      } else if (latestRun) {
        if (latestRun.status === "failed") {
          const fullErr = `실패 (${latestRun.errorType || "Error"}): ${latestRun.errorMessage || ""}`;
          lastSyncSubEl.textContent = `실패 (${latestRun.errorType || "Error"}): ${(latestRun.errorMessage || "").slice(0, 48)}`;
          lastSyncSubEl.title = fullErr;
        } else if (latestRun.status === "running") {
          lastSyncSubEl.textContent = progressText;
          lastSyncSubEl.title = progressText;
        } else {
          const okText = `추가 ${fmtNum(latestRun.addedCount)} · 수정 ${fmtNum(latestRun.updatedCount)} · 삭제 ${fmtNum(latestRun.removedCount)} · 소요 ${fmtElapsed(latestRun.elapsedSeconds)}`;
          lastSyncSubEl.textContent = okText;
          lastSyncSubEl.title = okText;
        }
      } else {
        lastSyncSubEl.textContent = "아직 수집 이력이 없습니다.";
        lastSyncSubEl.title = "";
      }

      // KPI 2: 다음 수집 예정
      const nextAt = data.sync?.nextSyncAt;
      document.getElementById("kpi-next-sync").textContent = nextAt ? fmtDateTime(nextAt) : (inProgress ? "수집 진행 중" : "-");
      const rem = fmtRemaining(nextAt);
      const intervalH = data.sync?.intervalHours || 168;
      document.getElementById("kpi-next-sync-sub").textContent =
        rem ? `${rem} (주기 ${intervalH}시간)` : `정기 주기 ${intervalH}시간`;

      // KPI 3: 누적 사용처
      const hist = data.history || {};
      document.getElementById("kpi-stores-total").textContent = `${fmtNum(hist.totalMasterCount)}건`;
      document.getElementById("kpi-stores-sub").textContent =
        `등록 ${fmtNum(hist.activeStoreCount)}건 · 삭제 ${fmtNum(hist.deletedStoreCount)}건 · 총 ${fmtNum(hist.totalRunCount)}회 수집`;

      // KPI 4: 지오코딩 현황
      const rate = Number(hist.geocodeSuccessRate || 0);
      const failCount = Number(hist.activeUngeocodedCount || 0);
      const onlineUrlCount = Number(hist.activeOnlineUrlCount || 0);
      const manualCount = Number(hist.manualCoordinateCount || 0);
      const onlineNote = onlineUrlCount > 0 ? ` (온라인 URL ${fmtNum(onlineUrlCount)})` : "";
      document.getElementById("kpi-geo-provider").textContent = data.sync?.geocoderProvider || "kakao";
      document.getElementById("kpi-geo-rate").textContent = `${rate.toFixed(1)}%`;
      document.getElementById("kpi-geo-bar").style.width = `${Math.min(100, Math.max(0, rate))}%`;
      const geoSubEl = document.getElementById("kpi-geo-sub");
      geoSubEl.textContent = `전체 ${fmtNum(hist.activeStoreCount)} · 성공 ${fmtNum(hist.activeGeocodedCount)}${onlineNote} · 실패 ${fmtNum(failCount)}`;
      geoSubEl.title =
        `전체 ${fmtNum(hist.activeStoreCount)}건 중 성공 ${fmtNum(hist.activeGeocodedCount)} · 실패 ${fmtNum(failCount)}` +
        (onlineUrlCount > 0 ? ` (온라인 URL ${fmtNum(onlineUrlCount)}건 포함)` : "") +
        (manualCount > 0 ? ` · 수동 지정 ${fmtNum(manualCount)}건` : "");
      const latestCompletedForMeta = hist.latestCompletedRun;
      const geoSubMetaEl = document.getElementById("kpi-geo-sub-meta");
      if (geoSubMetaEl) {
        if (latestCompletedForMeta) {
          const apiCalls = fmtNum(latestCompletedForMeta.geocodeApiCalls);
          const cacheHits = fmtNum(latestCompletedForMeta.geocodeCacheHits);
          geoSubMetaEl.textContent = `직전 변환: API ${apiCalls}회 호출 · 캐시 재사용 ${cacheHits}건`;
          geoSubMetaEl.title = `직전 완료 회차 지오코딩 결과 — 외부 API ${apiCalls}회 호출, 기존 저장된 좌표 캐시 ${cacheHits}건 재사용`;
        } else {
          geoSubMetaEl.textContent = "최근 변환 이력 없음";
          geoSubMetaEl.title = "";
        }
      }

      const manualBadge = document.getElementById("kpi-manual-badge");
      if (manualBadge) {
        if (manualCount > 0) {
          manualBadge.textContent = `수동 ${fmtNum(manualCount)}건`;
          manualBadge.classList.remove("hidden");
        } else {
          manualBadge.classList.add("hidden");
        }
      }

      renderDistribution();

      const failBadge = document.getElementById("tab-badge-failures");
      if (failCount > 0) {
        failBadge.textContent = fmtNum(failCount);
        failBadge.classList.remove("hidden");
      } else {
        failBadge.classList.add("hidden");
      }

      if (!filtersPopulated) {
        populateFilterOptions(data);
        filtersPopulated = true;
        if (pendingHashFilter) {
          const { tab: pTab, params: pParams } = pendingHashFilter;
          pendingHashFilter = null;
          applyHashParamsToState(pTab, pParams);
          if (state.activeTab === pTab) {
            if (pTab === "stores") loadStores();
            else if (pTab === "failures") loadFailures();
          }
        }
      }

      // 수집 진행 중일 때만 2.5초 상태 폴링 유지 (평상시에는 사용자 자동 갱신 주기를 따름)
      const finishedJustNow = state.wasSyncInProgress && !inProgress;
      state.wasSyncInProgress = inProgress;
      shouldScheduleSyncPoll = inProgress;

      if (finishedJustNow) {
        if (data.serverStatus === "error") {
          showToast("데이터 수집 중 오류가 발생했습니다. 수집 이력 또는 에러 로그를 확인하세요.", true);
        } else {
          showToast("데이터 수집이 완료되어 최신 데이터로 갱신했습니다.");
        }
        // 열려 있는 드로어는 최신 서버 데이터로 재조회해 수집 결과와 불일치를 방지
        if (state.currentDrawerStoreId && !isDrawerDirty()) {
          openStoreDrawer(state.currentDrawerStoreId, state.drawerListIds, { skipDirtyCheck: true });
        } else if (state.currentDrawerStoreId) {
          syncDrawerMutationAvailability();
        }
        loadFailureRunOptions().catch(() => {});
        if (state.activeTab === "runs") loadRuns();
        else if (state.activeTab === "stores") loadStores();
        else if (state.activeTab === "failures") loadFailures();
        else if (state.activeTab === "logs") loadLogFiles(state.selectedLogFile);
      } else if (state.currentDrawerStoreId) {
        syncDrawerMutationAvailability();
      }
      updateFailuresBulkBar();
    } catch (err) {
      if (err && err.message === "unauthorized") {
        clearTimeout(state.pollTimer);
        stopAutoRefresh();
        return;
      }
      if (mySeq !== reqSeq.overview) return;
      shouldScheduleSyncPoll = state.wasSyncInProgress;
      const settingsStatusEl = document.getElementById("settings-server-status");
      if (settingsStatusEl) {
        settingsStatusEl.textContent = "연결 확인 필요";
        settingsStatusEl.className = "settings-server-val is-unhealthy";
      }
      if (!state.overview) {
        showToast(err?.message || "서버 상태를 불러오지 못했습니다. 새로고침으로 다시 시도해 주세요.", true);
      }
    } finally {
      if (mySeq === reqSeq.overview) {
        clearTimeout(state.pollTimer);
        state.pollTimer = null;
        if (shouldScheduleSyncPoll) {
          state.pollTimer = setTimeout(() => {
            loadOverview().catch(() => {});
          }, 2500);
        }
      }
    }
  }

  function populateFilterOptions(data) {
    const sigunguTargets = [
      document.getElementById("stores-filter-sigungu"),
      document.getElementById("failures-filter-sigungu"),
    ];
    sigunguTargets.forEach((sel) => {
      (data.sigungus || []).forEach((sg) => {
        const opt = document.createElement("option");
        opt.value = sg;
        opt.textContent = sg;
        sel.appendChild(opt);
      });
    });

    const catSel = document.getElementById("stores-filter-category");
    (data.categories || []).forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.code;
      opt.textContent = c.displayName;
      catSel.appendChild(opt);
    });

    const reasonSel = document.getElementById("failures-filter-reason");
    Object.entries(data.failReasons || {}).forEach(([code, label]) => {
      const opt = document.createElement("option");
      opt.value = code;
      opt.textContent = `${label} (${code})`;
      reasonSel.appendChild(opt);
    });
  }

  function applyDistExpandUi() {
    const bodyEl = document.getElementById("distribution-body");
    const toggleBtn = document.getElementById("btn-toggle-distribution");
    if (!bodyEl || !toggleBtn) return;
    bodyEl.classList.toggle("hidden", !state.distExpanded);
    toggleBtn.setAttribute("aria-expanded", state.distExpanded ? "true" : "false");
    toggleBtn.title = state.distExpanded ? "클릭하여 접기" : "클릭하여 펼치기";
  }

  function renderDistribution() {
    const gridEl = document.getElementById("distribution-grid");
    const metaEl = document.getElementById("dist-summary-meta");
    if (!gridEl) return;
    applyDistExpandUi();

    const dist = state.overview?.history?.distribution;
    const list =
      state.distMode === "category"
        ? (dist?.byCategory || [])
        : (dist?.bySigungu || []);
    const activeTotal = Number(state.overview?.history?.activeStoreCount || 0);

    if (metaEl) {
      metaEl.textContent =
        state.distMode === "category"
          ? `활성 사용처 ${fmtNum(activeTotal)}건 · ${list.length}개 업종 (클릭 시 필터 이동)`
          : `활성 사용처 ${fmtNum(activeTotal)}건 · ${list.length}개 시·군 (클릭 시 필터 이동)`;
    }

    if (!list.length) {
      gridEl.innerHTML = `<div class="muted-count">집계된 분포 데이터가 아직 없습니다.</div>`;
      return;
    }

    const maxCount = Math.max(1, ...list.map((x) => Number(x.total || 0)));
    gridEl.innerHTML = list
      .map((item) => {
        const count = Number(item.total || 0);
        const fail = Number(item.ungeocoded || 0);
        const rate = Number(item.rate || 0);
        const barPct = Math.max(2, Math.round((count / maxCount) * 100));
        const sharePct = activeTotal > 0 ? ((count / activeTotal) * 100).toFixed(1) : "0.0";
        const keyVal = state.distMode === "category" ? item.code : item.name;
        return `
          <button type="button" class="dist-item" data-dist-key="${esc(keyVal)}" title="${esc(item.name)} — 클릭하여 전체 사용처 필터 보기">
            <div class="dist-item-top">
              <span class="dist-item-name">${esc(item.name)}</span>
              <span class="dist-item-count">${fmtNum(count)}건</span>
            </div>
            <div class="dist-bar"><div class="dist-bar-fill" style="width:${barPct}%"></div></div>
            <div class="dist-item-meta">
              <span>비중 ${sharePct}% · 변환 ${rate.toFixed(1)}%</span>
              ${fail > 0 ? `<span class="dist-item-fail">미확인 ${fmtNum(fail)}</span>` : `<span>완료</span>`}
            </div>
          </button>
        `;
      })
      .join("");

    gridEl.querySelectorAll(".dist-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        const val = btn.getAttribute("data-dist-key") || "";
        document.getElementById("stores-search").value = "";
        document.getElementById("stores-filter-status").value = "active";
        document.getElementById("stores-filter-sigungu").value = state.distMode === "sigungu" ? val : "";
        document.getElementById("stores-filter-category").value = state.distMode === "category" ? val : "";
        document.getElementById("stores-filter-geocode").value = "";
        state.storesPage = 1;
        switchTab("stores");
      });
    });
  }

  // ------------------------------------------------------------------
  // 화면 1: 수집 이력
  // ------------------------------------------------------------------
  async function loadRuns() {
    const mySeq = ++reqSeq.runs;
    const ctrl = beginAbortableRequest("runs");
    const qs = new URLSearchParams({
      page: String(state.runsPage),
      page_size: "25",
    });
    if (state.runsStatus) qs.set("status", state.runsStatus);
    syncUrlHash();
    let data;
    try {
      data = await apiJson(`/api/runs?${qs.toString()}`, { signal: ctrl.signal });
    } catch (err) {
      if (isAbortError(err) || (err && err.message === "unauthorized")) return;
      if (mySeq !== reqSeq.runs) return;
      document.getElementById("runs-list").innerHTML =
        `<div class="empty-state">수집 이력을 불러오지 못했습니다.</div>`;
      showToast(err?.message || "수집 이력 조회 중 오류가 발생했습니다.", true);
      return;
    }
    if (mySeq !== reqSeq.runs) return;
    state.runsItems = data.items || [];
    document.getElementById("runs-total-count").textContent = `${fmtNum(data.total)}회`;

    // 화면 3 회차 드롭다운은 실패 회차에 밀리지 않도록 완료 회차 최대 30개를 별도 동기화
    if (state.runsPage === 1 && !state.runsStatus) {
      loadFailureRunOptions().catch(() => {});
    }

    const listEl = document.getElementById("runs-list");
    if (!state.runsItems.length) {
      reqSeq.runChanges++;
      state.selectedRunId = null;
      listEl.innerHTML = `<div class="empty-state">${state.runsStatus ? "해당 상태의 수집 이력이 없습니다." : "아직 수집 이력이 없습니다."}</div>`;
      document.getElementById("selected-run-title").textContent = "수집 일자를 선택하세요";
      document.getElementById("selected-run-meta").textContent = "";
      document.getElementById("selected-run-actions").innerHTML = "";
      const errBox = document.getElementById("selected-run-error");
      errBox.textContent = "";
      errBox.classList.add("hidden");
      document.getElementById("cnt-added").textContent = "0";
      document.getElementById("cnt-updated").textContent = "0";
      document.getElementById("cnt-removed").textContent = "0";
      document.getElementById("run-changes-tbody").innerHTML =
        `<tr><td colspan="5" class="empty-cell">표시할 수집 이력이 없습니다.</td></tr>`;
      renderPagination(document.getElementById("runs-pagination"), 0, 1, 25, () => {});
      renderPagination(document.getElementById("run-changes-pagination"), 0, 1, state.pageSize, () => {});
      syncUrlHash();
      return;
    }

    if (!state.selectedRunId || !state.runsItems.some((r) => r.id === state.selectedRunId)) {
      state.selectedRunId = state.runsItems[0].id;
    }

    listEl.innerHTML = state.runsItems
      .map((r) => {
        const modeLabel = r.mode === "initial" ? "최초" : "정기";
        const triggerLabel = r.triggerSource === "cli" ? "CLI" : r.triggerSource === "admin" ? "수동" : "자동";
        const isActive = r.id === state.selectedRunId;
        return `
          <button type="button" class="run-item ${isActive ? "active" : ""}" data-run-id="${r.id}">
            <div class="run-item-top">
              <span class="run-date">${esc(fmtDateTime(r.startedAt))}</span>
              ${renderRunStatusBadge(r.status)}
            </div>
            <div class="run-counts">
              <span>#${r.id} · ${modeLabel}(${triggerLabel})</span>
              <span class="c-add">추가 ${fmtNum(r.addedCount)}</span>
              <span class="c-upd">수정 ${fmtNum(r.updatedCount)}</span>
              <span class="c-del">삭제 ${fmtNum(r.removedCount)}</span>
              <span>${fmtElapsed(r.elapsedSeconds)}</span>
            </div>
          </button>
        `;
      })
      .join("");

    listEl.querySelectorAll(".run-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextId = Number(btn.getAttribute("data-run-id"));
        const nextRun = state.runsItems.find((r) => r.id === nextId);
        state.selectedRunId = nextId;
        state.runChangesPage = 1;
        // 회차 전환 시 이전 변동 타입 필터가 새 회차에서 0건이면 자동으로 전체 복귀
        if (state.runChangeType && nextRun) {
          const countMap = {
            added: Number(nextRun.addedCount || 0),
            updated: Number(nextRun.updatedCount || 0),
            removed: Number(nextRun.removedCount || 0),
          };
          if (countMap[state.runChangeType] === 0) {
            state.runChangeType = "";
            document.querySelectorAll("#run-change-filter .seg-btn").forEach((b) => {
              b.classList.toggle("active", (b.getAttribute("data-type") || "") === "");
            });
          }
        }
        listEl.querySelectorAll(".run-item").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        loadSelectedRunChanges();
      });
    });

    renderPagination(
      document.getElementById("runs-pagination"),
      data.total,
      data.page,
      data.pageSize,
      (nextPage) => {
        state.runsPage = nextPage;
        loadRuns();
      }
    );

    await loadSelectedRunChanges();
  }

  async function loadFailureRunOptions() {
    try {
      const data = await apiJson("/api/runs?completed_only=1&page=1&page_size=30");
      syncFailureRunOptions(data.items || []);
    } catch (_err) {
      // 401은 apiFetch에서 처리되며 일시 실패 시 기존 옵션 유지
    }
  }

  function ensureFailureRunOption(run) {
    const sel = document.getElementById("failures-filter-run");
    const val = String(run.id);
    if (!Array.from(sel.options).some((opt) => opt.value === val)) {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = `#${run.id} · ${fmtDateTime(run.startedAt)} (실패 ${fmtNum(run.geocodeFailedCount)}건)`;
      sel.appendChild(opt);
    }
    sel.value = val;
  }

  function syncFailureRunOptions(runs) {
    const sel = document.getElementById("failures-filter-run");
    const prevVal = state.failuresRunId;
    const prevOption = prevVal
      ? Array.from(sel.options).find((opt) => opt.value === prevVal)
      : null;
    sel.innerHTML = `<option value="">수집 회차: 최신 회차 (최종 목록)</option>`;
    runs
      .filter((r) => r.status === "success" || r.status === "no_change")
      .forEach((r) => {
        const opt = document.createElement("option");
        opt.value = String(r.id);
        opt.textContent = `#${r.id} · ${fmtDateTime(r.startedAt)} (실패 ${fmtNum(r.geocodeFailedCount)}건)`;
        sel.appendChild(opt);
      });
    if (prevVal && !Array.from(sel.options).some((opt) => opt.value === prevVal) && prevOption) {
      sel.appendChild(prevOption.cloneNode(true));
    }
    sel.value = prevVal;
  }

  async function loadSelectedRunChanges() {
    if (!state.selectedRunId) return;
    const mySeq = ++reqSeq.runChanges;
    const ctrl = beginAbortableRequest("runChanges");
    const qs = new URLSearchParams({
      page: String(state.runChangesPage),
      page_size: String(state.pageSize),
    });
    if (state.runChangeType) qs.set("change_type", state.runChangeType);
    if (state.runChangeSearch) qs.set("q", state.runChangeSearch);
    syncUrlHash();
    setTableLoading("run-changes-tbody", true);

    let data;
    try {
      data = await apiJson(`/api/runs/${state.selectedRunId}/changes?${qs.toString()}`, {
        signal: ctrl.signal,
      });
    } catch (err) {
      if (isAbortError(err) || (err && err.message === "unauthorized")) return;
      if (mySeq !== reqSeq.runChanges) return;
      setTableLoading("run-changes-tbody", false);
      document.getElementById("run-changes-tbody").innerHTML =
        `<tr><td colspan="5" class="empty-cell">변동 사용처 목록을 불러오지 못했습니다.</td></tr>`;
      showToast(err?.message || "회차 상세 조회 중 오류가 발생했습니다.", true);
      return;
    }
    if (mySeq !== reqSeq.runChanges) return;
    setTableLoading("run-changes-tbody", false);
    const run = data.run;
    const counts = data.changeCounts || { added: 0, updated: 0, removed: 0 };

    document.getElementById("selected-run-title").textContent =
      `#${run.id} · ${fmtDateTime(run.startedAt)} (${run.mode === "initial" ? "최초 전체 수집" : "정기 전체 재동기화"})`;
    document.getElementById("selected-run-meta").innerHTML =
      `${renderRunStatusBadge(run.status)}<span>전체 ${fmtNum(run.totalCount)}건 · 지오코딩 성공 ${fmtNum(run.geocodedCount)} / 실패 ${fmtNum(run.ungeocodedCount)} (API ${fmtNum(run.geocodeApiCalls)}회 호출 · 캐시 재사용 ${fmtNum(run.geocodeCacheHits)}건) · 소요 시간 ${fmtElapsed(run.elapsedSeconds)} · 버전 ${esc(run.version || "-")}</span>`;

    const actionsEl = document.getElementById("selected-run-actions");
    if (run.geocodeFailedCount > 0 && run.status !== "failed") {
      if (run.failuresPruned) {
        actionsEl.innerHTML = `<span class="muted-count" title="최근 30회차 보존 정책에 따라 이 회차의 실패 상세 목록은 자동 정리되었습니다.">지오코딩 실패 ${fmtNum(run.geocodeFailedCount)}건 (상세 보존 기간 경과)</span>`;
      } else {
        actionsEl.innerHTML = `<button type="button" class="btn btn-secondary btn-sm" id="btn-jump-run-failures">이 회차 지오코딩 실패 ${fmtNum(run.geocodeFailedCount)}건 보기 →</button>`;
        document.getElementById("btn-jump-run-failures").addEventListener("click", () => {
          state.failuresRunId = String(run.id);
          state.failuresPage = 1;
          ensureFailureRunOption(run);
          switchTab("failures");
        });
      }
    } else {
      actionsEl.innerHTML = "";
    }

    const errBox = document.getElementById("selected-run-error");
    if (run.status === "failed" && (run.errorType || run.errorMessage)) {
      errBox.textContent = `[수집 오류] ${run.errorType || "Error"}: ${run.errorMessage || ""}`;
      errBox.classList.remove("hidden");
    } else {
      errBox.classList.add("hidden");
    }

    document.getElementById("cnt-added").textContent = fmtNum(counts.added);
    document.getElementById("cnt-updated").textContent = fmtNum(counts.updated);
    document.getElementById("cnt-removed").textContent = fmtNum(counts.removed);

    const tbody = document.getElementById("run-changes-tbody");
    if (!data.items.length) {
      const emptyMsg =
        run.status === "no_change"
          ? "이번 수집 회차에서는 변동된 사용처가 없습니다 (기존 앱 배포 데이터 유지)."
          : run.status === "failed"
          ? "수집 중 오류가 발생하여 반영된 변동 사용처가 없습니다."
          : "조건에 해당하는 변동 사용처가 없습니다.";
      tbody.innerHTML = `<tr><td colspan="5" class="empty-cell">${esc(emptyMsg)}</td></tr>`;
    } else {
      tbody.innerHTML = data.items
        .map(
          (item) => `
          <tr class="clickable-row" data-store-id="${esc(item.storeId)}">
            <td>${renderChangeBadge(item.changeType)}</td>
            <td>
              <div class="cell-main">${esc(item.name)}</div>
              <div class="cell-sub">${esc(item.categoryName)}${item.rawCategory ? ` · ${esc(item.rawCategory)}` : ""}</div>
            </td>
            <td>
              <div class="cell-main">${esc(item.sigungu)}</div>
              <div class="cell-sub">${esc(item.address || "-")}</div>
            </td>
            <td>${renderGeocodeBadge(item)}</td>
            <td class="map-cell">${buildMapLinks(item)}</td>
          </tr>
        `
        )
        .join("");

      const runChangeStoreIds = Array.from(
        new Set(data.items.map((item) => item.storeId).filter(Boolean))
      );
      tbody.querySelectorAll("tr[data-store-id]").forEach((tr) => {
        tr.addEventListener("click", (e) => {
          if (e.target && e.target.closest(".map-links")) return;
          openStoreDrawer(tr.getAttribute("data-store-id"), runChangeStoreIds);
        });
      });
      syncSelectedTableRow(state.currentDrawerStoreId);
    }

    renderPagination(
      document.getElementById("run-changes-pagination"),
      data.total,
      data.page,
      data.pageSize,
      (nextPage) => {
        state.runChangesPage = nextPage;
        loadSelectedRunChanges();
      }
    );
  }

  // ------------------------------------------------------------------
  // 화면 2: 누적 전체 사용처 (삭제 포함)
  // ------------------------------------------------------------------
  function buildStoreQueryParams(includePaging = true) {
    const qs = new URLSearchParams();
    if (includePaging) {
      qs.set("page", String(state.storesPage));
      qs.set("page_size", String(state.pageSize));
    }
    const q = document.getElementById("stores-search").value.trim();
    const status = document.getElementById("stores-filter-status").value;
    const sigungu = document.getElementById("stores-filter-sigungu").value;
    const category = document.getElementById("stores-filter-category").value;
    const geo = document.getElementById("stores-filter-geocode").value;
    const sort = document.getElementById("stores-sort")?.value || "recent";

    if (q) qs.set("q", q);
    if (status) qs.set("status", status);
    if (sigungu) qs.set("sigungu", sigungu);
    if (category) qs.set("category", category);
    if (geo) qs.set("geocode_status", geo);
    if (sort && sort !== "recent") qs.set("sort", sort);
    return qs;
  }

  async function loadStores() {
    const mySeq = ++reqSeq.stores;
    const ctrl = beginAbortableRequest("stores");
    const qs = buildStoreQueryParams(true);
    updateResetButtonState("stores");
    syncUrlHash();
    setTableLoading("stores-tbody", true);

    let data;
    try {
      data = await apiJson(`/api/stores?${qs.toString()}`, { signal: ctrl.signal });
    } catch (err) {
      if (isAbortError(err) || (err && err.message === "unauthorized")) return;
      if (mySeq !== reqSeq.stores) return;
      setTableLoading("stores-tbody", false);
      document.getElementById("stores-tbody").innerHTML =
        `<tr><td colspan="6" class="empty-cell">사용처 목록을 불러오지 못했습니다.</td></tr>`;
      showToast(err?.message || "사용처 목록 조회 중 오류가 발생했습니다.", true);
      return;
    }
    if (mySeq !== reqSeq.stores) return;
    if (data.total > 0 && !(data.items || []).length && state.storesPage > 1) {
      state.storesPage = Math.max(1, Math.ceil(data.total / (data.pageSize || state.pageSize)));
      return loadStores();
    }
    setTableLoading("stores-tbody", false);

    document.getElementById("stores-total-label").textContent = `검색 결과 ${fmtNum(data.total)}건`;
    const tbody = document.getElementById("stores-tbody");

    if (!data.items.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="empty-cell">조건에 해당하는 사용처가 없습니다.</td></tr>`;
    } else {
      tbody.innerHTML = data.items
        .map((s) => {
          const statusBadge =
            s.status === "deleted"
              ? `<span class="badge badge-deleted">삭제</span>`
              : `<span class="badge badge-active">등록</span>`;
          const historyLines = [
            `<div>추가: ${esc(fmtShortDate(s.firstSeenAt))}</div>`,
            s.lastUpdatedAt ? `<div class="c-upd">수정: ${esc(fmtShortDate(s.lastUpdatedAt))}</div>` : "",
            s.deletedAt ? `<div class="c-del">삭제: ${esc(fmtShortDate(s.deletedAt))}</div>` : "",
          ].join("");

          return `
            <tr class="clickable-row" data-store-id="${esc(s.id)}">
              <td>${statusBadge}</td>
              <td>
                <div class="cell-main">${esc(s.name)}</div>
                <div class="cell-sub">${esc(s.categoryName)}${s.rawCategory ? ` · ${esc(s.rawCategory)}` : ""}</div>
              </td>
              <td>
                <div class="cell-main">${esc(s.sigungu)}</div>
                <div class="cell-sub">${esc(s.address || "-")}</div>
              </td>
              <td>${renderGeocodeBadge(s)}</td>
              <td class="cell-mono">${historyLines}</td>
              <td class="map-cell">${buildMapLinks(s)}</td>
            </tr>
          `;
        })
        .join("");

      const storeListIds = Array.from(
        new Set(data.items.map((s) => s.id).filter(Boolean))
      );
      tbody.querySelectorAll("tr[data-store-id]").forEach((tr) => {
        tr.addEventListener("click", (e) => {
          if (e.target && e.target.closest(".map-links")) return;
          openStoreDrawer(tr.getAttribute("data-store-id"), storeListIds);
        });
      });
      syncSelectedTableRow(state.currentDrawerStoreId);
    }

    renderPagination(
      document.getElementById("stores-pagination"),
      data.total,
      data.page,
      data.pageSize,
      (nextPage) => {
        state.storesPage = nextPage;
        loadStores();
      }
    );
  }

  // ------------------------------------------------------------------
  // 화면 3: 지오코딩 실패 추적
  // ------------------------------------------------------------------
  function buildFailureQueryParams(includePaging = true) {
    const qs = new URLSearchParams();
    if (includePaging) {
      qs.set("page", String(state.failuresPage));
      qs.set("page_size", String(state.pageSize));
    }
    if (state.failuresRunId) qs.set("run_id", state.failuresRunId);
    if (state.failuresReason) qs.set("reason_code", state.failuresReason);
    else if (state.failuresExcludeOnline) qs.set("exclude_online_url", "1");
    if (state.failuresSigungu) qs.set("sigungu", state.failuresSigungu);
    if (state.failuresSearch) qs.set("q", state.failuresSearch);
    return qs;
  }

  function updateFailuresBulkBar() {
    const bar = document.getElementById("failures-bulk-bar");
    const countEl = document.getElementById("failures-bulk-count");
    const retryBtn = document.getElementById("btn-failures-bulk-retry");
    const clearBtn = document.getElementById("btn-failures-bulk-clear");
    const selectAllChk = document.getElementById("failures-select-all");
    const bulkSelectAllChk = document.getElementById("failures-bulk-select-all");
    const rowChks = Array.from(document.querySelectorAll(".failure-row-check"));
    const selectedCount = state.selectedFailureIds.size;
    const canRetry = Boolean(state.overview?.canGeocodeRetry);
    const syncBusy = Boolean(state.overview?.sync?.syncInProgress);
    const bulkRunning = Boolean(state.failuresBulkRunning);
    const pastRun = Boolean(state.failuresViewingPastRun);

    const MAX_FAILURES_BATCH = 50;
    const trimBtn = document.getElementById("btn-failures-bulk-trim");
    const overLimit = selectedCount > MAX_FAILURES_BATCH;
    const isVisible = state.activeTab === "failures" && (bulkRunning || selectedCount > 0);

    if (bar && countEl) {
      bar.classList.toggle("is-visible", isVisible);
      bar.classList.toggle("is-over-limit", !bulkRunning && overLimit);
      bar.setAttribute("aria-hidden", isVisible ? "false" : "true");
      document.body.classList.toggle("has-bulk-bar", isVisible);
      countEl.innerHTML = bulkRunning
        ? `일괄 재시도 진행 중 (<strong>${fmtNum(state.failuresBulkRunningCount)}</strong>건 처리 중)`
        : `<strong>${fmtNum(selectedCount)}</strong>건 선택됨`;
    }
    if (trimBtn) {
      trimBtn.classList.toggle("hidden", bulkRunning || !overLimit);
      trimBtn.disabled = bulkRunning || pastRun;
    }
    if (clearBtn) {
      clearBtn.disabled = bulkRunning;
    }
    if (retryBtn) {
      retryBtn.disabled =
        selectedCount === 0 || overLimit || !canRetry || syncBusy || bulkRunning || pastRun;
      const retryLabel = document.getElementById("failures-bulk-retry-label") || retryBtn;
      if (bulkRunning) {
        retryLabel.textContent = "일괄 재시도 중...";
      } else if (pastRun) {
        retryLabel.textContent = "일괄 재시도 (최신 회차 전용)";
      } else if (!canRetry) {
        retryLabel.textContent = "일괄 재시도 (공급자 미설정)";
      } else if (syncBusy) {
        retryLabel.textContent = "일괄 재시도 (수집 진행 중)";
      } else if (overLimit) {
        retryLabel.textContent = `지오코딩 일괄 재시도 (최대 ${MAX_FAILURES_BATCH}건)`;
      } else {
        retryLabel.textContent = `지오코딩 일괄 재시도 (${fmtNum(selectedCount)}건)`;
      }
    }
    rowChks.forEach((chk) => {
      chk.disabled = bulkRunning || pastRun;
      if (pastRun) {
        chk.title = "일괄 재시도는 최신 회차에서만 가능합니다.";
      } else if (bulkRunning) {
        chk.title = "일괄 재시도가 진행 중입니다.";
      } else {
        chk.removeAttribute("title");
      }
    });
    const checkedCount = rowChks.filter((c) => c.checked).length;
    [selectAllChk, bulkSelectAllChk].forEach((chk) => {
      if (!chk) return;
      chk.disabled = bulkRunning || pastRun || rowChks.length === 0;
      if (pastRun) {
        chk.checked = false;
        chk.indeterminate = false;
        chk.title = "일괄 재시도는 최신 회차에서만 가능합니다.";
      } else {
        chk.checked = rowChks.length > 0 && checkedCount === rowChks.length;
        chk.indeterminate = checkedCount > 0 && checkedCount < rowChks.length;
        chk.removeAttribute("title");
      }
    });
    const retryFailedBtn = document.getElementById("btn-bulk-retry-failed");
    if (retryFailedBtn) {
      const failedCount = state.lastFailedBatchIds.length;
      retryFailedBtn.disabled =
        failedCount === 0 || !canRetry || syncBusy || bulkRunning || pastRun;
      if (bulkRunning) {
        retryFailedBtn.textContent = "일괄 재시도 중...";
      } else if (pastRun) {
        retryFailedBtn.textContent = "실패 건 재시도 (최신 회차 전용)";
      } else if (!canRetry) {
        retryFailedBtn.textContent = "실패 건 재시도 (공급자 미설정)";
      } else if (syncBusy) {
        retryFailedBtn.textContent = "실패 건 재시도 (수집 진행 중)";
      } else {
        retryFailedBtn.textContent = `실패 건만 다시 시도 (${fmtNum(failedCount)}건)`;
      }
    }
  }

  function renderFailuresBulkResult(res) {
    const box = document.getElementById("failures-bulk-result");
    if (!box) return;
    if (!res) {
      state.lastFailedBatchIds = [];
      box.classList.add("hidden");
      box.innerHTML = "";
      return;
    }
    const failedItems = (res.items || []).filter((x) => !x.ok);
    state.lastFailedBatchIds = failedItems.map((x) => x.storeId).filter(Boolean);
    box.className = `bulk-result-box${failedItems.length > 0 ? " has-failures" : ""}`;
    const listHtml = failedItems.length
      ? `<ul class="bulk-result-list">${failedItems
          .map(
            (x) =>
              `<li><button type="button" class="bulk-result-store-btn" data-store-id="${esc(x.storeId)}" title="클릭하여 상세 정보 및 수동 좌표 지정 드로어 열기">${esc(x.name || x.storeId)}</button> (<code>${esc(x.storeId)}</code>): ${esc(x.reasonDetail || x.reasonLabel || "실패")}</li>`
          )
          .join("")}</ul>`
      : "";
    box.innerHTML = `
      <div class="bulk-result-header">
        <div>
          <strong>일괄 재시도 결과</strong> · 전체 ${fmtNum(res.total)}건 중
          <span class="c-add">성공 ${fmtNum(res.succeeded)}건</span> ·
          <span class="c-del">실패 ${fmtNum(res.failed)}건</span>
          ${res.bundleRebuilt ? ` · 앱 배포 데이터 ${esc(res.datasetVersion || "")} 반영` : ""}
          ${res.abortedReason ? ` · <span class="c-del">${esc(res.abortedReason)}</span>` : ""}
        </div>
        <div class="bulk-bar-actions">
          ${failedItems.length > 0 ? `<button type="button" class="btn btn-secondary btn-sm" id="btn-bulk-retry-failed">실패 건만 다시 시도 (${fmtNum(failedItems.length)}건)</button>` : ""}
          <button type="button" class="btn btn-ghost btn-sm" id="btn-bulk-result-close">닫기</button>
        </div>
      </div>
      ${listHtml}
    `;
    box.querySelectorAll(".bulk-result-store-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sid = btn.getAttribute("data-store-id");
        if (sid) {
          openStoreDrawer(sid, state.lastFailedBatchIds.slice());
        }
      });
    });
    document.getElementById("btn-bulk-result-close")?.addEventListener("click", () => {
      renderFailuresBulkResult(null);
    });
    document.getElementById("btn-bulk-retry-failed")?.addEventListener("click", () => {
      if (state.lastFailedBatchIds.length) {
        runFailuresBatchRetry(state.lastFailedBatchIds.slice());
      }
    });
    updateFailuresBulkBar();
  }

  async function runFailuresBatchRetry(storeIds) {
    const ids = Array.from(new Set((storeIds || []).filter(Boolean)));
    if (!ids.length || state.failuresBulkRunning) return;
    if (state.failuresViewingPastRun) {
      showToast("일괄 재시도는 최신 회차에서만 실행할 수 있습니다.", true);
      return;
    }
    if (ids.length > 50) {
      showToast("한 번에 최대 50건까지 일괄 재시도할 수 있습니다.", true);
      return;
    }
    if (!window.confirm(`선택한 ${ids.length}건의 지오코딩을 일괄 재시도하시겠습니까?\n(성공한 건은 즉시 반영되며 마지막에 앱 배포 데이터가 1회 갱신됩니다.)`)) {
      return;
    }
    state.failuresBulkRunning = true;
    state.failuresBulkRunningCount = ids.length;
    updateFailuresBulkBar();
    try {
      const res = await apiJson("/api/stores/geocode-retry-batch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ storeIds: ids }),
      });
      renderFailuresBulkResult(res);
      state.selectedFailureIds.clear();
      showToast(res.message || "일괄 재시도가 완료되었습니다.", res.failed > 0 && res.succeeded === 0);
      await loadOverview().catch(() => {});
      await loadFailures();
    } catch (err) {
      if (err && err.message === "unauthorized") return;
      showToast(err?.message || "지오코딩 일괄 재시도 중 오류가 발생했습니다.", true);
    } finally {
      state.failuresBulkRunning = false;
      state.failuresBulkRunningCount = 0;
      updateFailuresBulkBar();
    }
  }

  async function loadFailures() {
    const mySeq = ++reqSeq.failures;
    const ctrl = beginAbortableRequest("failures");
    const qs = buildFailureQueryParams(true);
    updateResetButtonState("failures");
    syncUrlHash();
    setTableLoading("failures-tbody", true);
    let data;
    try {
      data = await apiJson(`/api/geocode-failures?${qs.toString()}`, { signal: ctrl.signal });
    } catch (err) {
      if (isAbortError(err) || (err && err.message === "unauthorized")) return;
      if (mySeq !== reqSeq.failures) return;
      setTableLoading("failures-tbody", false);
      document.getElementById("failures-tbody").innerHTML =
        `<tr><td colspan="6" class="empty-cell">지오코딩 실패 목록을 불러오지 못했습니다.</td></tr>`;
      showToast(err?.message || "지오코딩 실패 조회 중 오류가 발생했습니다.", true);
      return;
    }
    if (mySeq !== reqSeq.failures) return;
    if (!data.failuresPruned && data.total > 0 && !(data.items || []).length && state.failuresPage > 1) {
      state.failuresPage = Math.max(1, Math.ceil(data.total / (data.pageSize || state.pageSize)));
      return loadFailures();
    }
    setTableLoading("failures-tbody", false);

    const sub = document.getElementById("failures-subtitle");
    const latestBtn = document.getElementById("btn-failures-latest");
    const latestCompletedId = state.overview?.history?.latestCompletedRun?.id;
    const viewingPastRun =
      Boolean(state.failuresRunId) &&
      (!latestCompletedId || Number(state.failuresRunId) !== Number(latestCompletedId));
    state.failuresViewingPastRun = viewingPastRun;
    if (viewingPastRun) {
      state.selectedFailureIds.clear();
    }
    latestBtn?.classList.toggle("hidden", !viewingPastRun);

    if (data.run) {
      if (state.failuresRunId) {
        ensureFailureRunOption(data.run);
      }
      const badgeClass = viewingPastRun ? "badge-run-past" : "badge-run-latest";
      const tag = viewingPastRun ? "과거 회차" : "최신 회차";
      const pastNoteHtml = viewingPastRun
        ? ` <span class="run-past-note">· 일괄 재시도 불가(최신 회차 전용)</span>`
        : "";
      sub.innerHTML = `<span class="run-scope-badge ${badgeClass}"><span class="run-scope-dot" aria-hidden="true"></span>${tag}</span><span class="run-scope-meta">회차 #${esc(data.run.id)} (${esc(fmtDateTime(data.run.startedAt))}) · 검색 결과 ${fmtNum(data.total)}건${pastNoteHtml}</span>`;
    } else {
      sub.textContent = "기록된 수집 회차가 없습니다.";
    }

    // 사유별 요약 카드
    const isPruned = Boolean(data.failuresPruned);
    const cardsEl = document.getElementById("failures-summary-cards");
    const summary = data.summaryByReason || [];
    if (isPruned) {
      cardsEl.innerHTML = `<span class="muted-count">보존 기간(최근 30회차) 경과로 이 회차의 실패 상세 내역은 자동 정리되었습니다.</span>`;
    } else if (!summary.length) {
      cardsEl.innerHTML = `<span class="muted-count">지오코딩 실패 건이 없습니다.</span>`;
    } else {
      cardsEl.innerHTML = summary
        .map((s) => {
          const isActive = state.failuresReason === s.reasonCode;
          return `
            <button type="button" class="summary-chip ${isActive ? "active" : ""}" data-reason="${esc(s.reasonCode)}">
              <span>${esc(s.reasonLabel)}</span>
              <strong>${fmtNum(s.count)}</strong>
            </button>
          `;
        })
        .join("");

      cardsEl.querySelectorAll(".summary-chip").forEach((btn) => {
        btn.addEventListener("click", () => {
          const code = btn.getAttribute("data-reason");
          state.failuresReason = state.failuresReason === code ? "" : code;
          if (state.failuresReason === REASON_ONLINE_URL) {
            state.failuresExcludeOnline = false;
            const chk = document.getElementById("failures-exclude-online");
            if (chk) chk.checked = false;
          }
          state.failuresPage = 1;
          document.getElementById("failures-filter-reason").value = state.failuresReason;
          loadFailures();
        });
      });
    }

    const tbody = document.getElementById("failures-tbody");
    let visibleFailureIds = [];
    if (isPruned) {
      state.selectedFailureIds.clear();
      tbody.innerHTML = `<tr><td colspan="6" class="empty-cell">보존 기간(최근 30회차) 경과로 이 회차의 지오코딩 실패 상세 내역이 자동 정리되었습니다. 최신 회차를 확인해 주세요.</td></tr>`;
    } else if (!data.items.length) {
      state.selectedFailureIds.clear();
      tbody.innerHTML = `<tr><td colspan="6" class="empty-cell">조건에 해당하는 지오코딩 실패 내역이 없습니다.</td></tr>`;
    } else {
      visibleFailureIds = Array.from(
        new Set(data.items.map((item) => item.storeId).filter(Boolean))
      );
      // 현재 페이지에 없는 선택 ID 정리
      state.selectedFailureIds = new Set(
        Array.from(state.selectedFailureIds).filter((id) => visibleFailureIds.includes(id))
      );
      tbody.innerHTML = data.items
        .map((item) => {
          const queries = item.attemptedQueries || [];
          const qSummary = queries.length
            ? `<div class="cell-mono">시도 쿼리 ${queries.length}건: ${esc(queries[0])}${queries.length > 1 ? ` 외 ${queries.length - 1}건` : ""}</div>`
            : "";
          const checked = state.selectedFailureIds.has(item.storeId) ? "checked" : "";
          const checkDisabled = state.failuresBulkRunning || viewingPastRun ? "disabled" : "";
          return `
            <tr class="clickable-row" data-store-id="${esc(item.storeId)}">
              <td class="col-check">
                <input type="checkbox" class="failure-row-check" data-store-id="${esc(item.storeId)}" ${checked} ${checkDisabled} aria-label="${esc(item.name)} 선택" />
              </td>
              <td>
                <span class="badge badge-failed">${esc(item.reasonLabel)}</span>
                <div class="cell-mono">${esc(item.reasonCode)}</div>
              </td>
              <td>
                <div class="cell-main">${esc(item.name)}</div>
                <div class="cell-sub">${esc(item.categoryName)}</div>
              </td>
              <td>
                <div class="cell-main">${esc(item.sigungu)}</div>
                <div class="cell-sub">${esc(item.address || "-")}</div>
              </td>
              <td>
                <div>${esc(item.reasonDetail || "-")}</div>
                ${qSummary}
              </td>
              <td class="map-cell">${buildMapLinks(item)}</td>
            </tr>
          `;
        })
        .join("");

      tbody.querySelectorAll(".failure-row-check").forEach((chk) => {
        chk.addEventListener("change", (e) => {
          e.stopPropagation();
          const sid = chk.getAttribute("data-store-id");
          if (!sid) return;
          if (chk.checked) state.selectedFailureIds.add(sid);
          else state.selectedFailureIds.delete(sid);
          updateFailuresBulkBar();
        });
      });

      tbody.querySelectorAll("tr[data-store-id]").forEach((tr) => {
        tr.addEventListener("click", (e) => {
          if (e.target && (e.target.closest(".map-links") || e.target.closest(".col-check"))) return;
          openStoreDrawer(tr.getAttribute("data-store-id"), visibleFailureIds);
        });
      });
      syncSelectedTableRow(state.currentDrawerStoreId);
    }
    updateFailuresBulkBar();
    renderPagination(
      document.getElementById("failures-pagination"),
      data.total,
      data.page,
      data.pageSize,
      (nextPage) => {
        state.failuresPage = nextPage;
        loadFailures();
      }
    );
    return visibleFailureIds;
  }

  // ------------------------------------------------------------------
  // 화면 4: 서버 로그 뷰어
  // ------------------------------------------------------------------
  async function loadLogFiles(preferredFile = null) {
    const mySeq = ++reqSeq.logFiles;
    let data;
    try {
      data = await apiJson("/api/logs");
    } catch (err) {
      if (err && err.message === "unauthorized") return;
      if (mySeq !== reqSeq.logFiles) return;
      document.getElementById("log-files-list").innerHTML =
        `<div class="empty-state">로그 파일 목록을 불러오지 못했습니다.</div>`;
      showToast(err?.message || "로그 목록 조회 중 오류가 발생했습니다.", true);
      return;
    }
    if (mySeq !== reqSeq.logFiles) return;
    state.logFiles = data.files || [];

    const listEl = document.getElementById("log-files-list");
    if (!state.logFiles.length) {
      state.lastLogMeta = null;
      listEl.innerHTML = `<div class="empty-state">표시할 로그 파일이 없습니다.</div>`;
      document.getElementById("log-content-box").textContent = "로그 파일이 아직 생성되지 않았습니다.";
      document.getElementById("selected-log-meta").textContent = "";
      document.getElementById("btn-download-log").disabled = true;
      return;
    }

    if (preferredFile && state.logFiles.some((f) => f.name === preferredFile)) {
      state.selectedLogFile = preferredFile;
    } else if (!state.selectedLogFile || !state.logFiles.some((f) => f.name === state.selectedLogFile)) {
      state.selectedLogFile = state.logFiles[0].name;
    }

    listEl.innerHTML = state.logFiles
      .map((f) => {
        const isActive = f.name === state.selectedLogFile;
        const badge = f.isError
          ? `<span class="badge badge-failed">ERROR</span>`
          : f.isActive
          ? `<span class="badge badge-active">ACTIVE</span>`
          : `<span class="badge badge-muted">ARCHIVE</span>`;
        return `
          <button type="button" class="run-item ${isActive ? "active" : ""}" data-log-file="${esc(f.name)}">
            <div class="run-item-top">
              <span class="run-date" style="word-break:break-all;">${esc(f.name)}</span>
              ${badge}
            </div>
            <div class="run-counts">
              <span>${fmtBytes(f.size)}</span>
              <span>${esc(fmtDateTime(f.modifiedAt))}</span>
            </div>
          </button>
        `;
      })
      .join("");

    listEl.querySelectorAll(".run-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedLogFile = btn.getAttribute("data-log-file");
        listEl.querySelectorAll(".run-item").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        loadLogContent();
      });
    });

    await loadLogContent();
  }

  function renderSelectedLogMeta() {
    const metaEl = document.getElementById("selected-log-meta");
    const meta = state.lastLogMeta;
    if (!metaEl || !meta) return;
    const levelLabel =
      meta.level === "error"
        ? " · 레벨 ERROR"
        : meta.level === "warn"
        ? " · 레벨 WARN+"
        : "";
    const followLabel = state.logFollow ? " · 실시간 추적 중(3초)" : "";
    const tailWarn =
      meta.tailScannedOnly && meta.hasFilter
        ? " · 최근 20MB 범위 내 검색 (이전 구간은 전체 로그 다운로드 후 확인)"
        : "";
    metaEl.textContent =
      meta.totalLines !== null && meta.totalLines !== undefined
        ? `크기 ${fmtBytes(meta.size)} · 전체 ${fmtNum(meta.totalLines)}줄 · 일치 ${fmtNum(meta.matchedLines)}줄 · 표시 ${fmtNum(meta.returnedLines)}줄${levelLabel}${followLabel} · 수정 ${fmtDateTime(meta.modifiedAt)}`
        : `크기 ${fmtBytes(meta.size)} · 최근 ${fmtNum(meta.returnedLines)}줄 표시${tailWarn || " (대용량 빠른 조회)"}${levelLabel}${followLabel} · 수정 ${fmtDateTime(meta.modifiedAt)}`;
  }

  function stopLogFollow() {
    state.logFollow = false;
    if (state.logFollowTimer) {
      clearTimeout(state.logFollowTimer);
      state.logFollowTimer = null;
    }
    const btn = document.getElementById("btn-log-follow");
    if (btn) {
      btn.classList.remove("btn-follow-active");
      btn.setAttribute("aria-pressed", "false");
    }
    renderSelectedLogMeta();
  }

  function scheduleNextLogFollowPoll() {
    if (!state.logFollow) return;
    if (state.logFollowTimer) {
      clearTimeout(state.logFollowTimer);
    }
    state.logFollowTimer = setTimeout(async () => {
      state.logFollowTimer = null;
      if (state.activeTab !== "logs" || !state.logFollow) {
        stopLogFollow();
        return;
      }
      if (!document.hidden) {
        await loadLogContent({ silent: true }).catch(() => {});
      }
      scheduleNextLogFollowPoll();
    }, 3000);
  }

  function startLogFollow() {
    stopLogFollow();
    state.logFollow = true;
    const btn = document.getElementById("btn-log-follow");
    if (btn) {
      btn.classList.add("btn-follow-active");
      btn.setAttribute("aria-pressed", "true");
    }
    renderSelectedLogMeta();
    scheduleNextLogFollowPoll();
  }

  async function loadLogContent({ silent = false } = {}) {
    if (!state.selectedLogFile) return;
    const mySeq = ++reqSeq.logContent;
    const ctrl = beginAbortableRequest("logContent");
    const lines = document.getElementById("log-lines-select").value;
    const q = document.getElementById("log-search").value.trim();
    const qs = new URLSearchParams({ file: state.selectedLogFile, lines });
    if (q) qs.set("q", q);
    if (state.logLevel && state.logLevel !== "all") qs.set("level", state.logLevel);

    const box = document.getElementById("log-content-box");
    const wasNearBottom =
      !silent || (box.scrollHeight - box.scrollTop - box.clientHeight < 60);

    let data;
    try {
      data = await apiJson(`/api/logs/content?${qs.toString()}`, { signal: ctrl.signal });
    } catch (err) {
      if (isAbortError(err)) return;
      if (err && err.message === "unauthorized") {
        stopLogFollow();
        return;
      }
      if (mySeq !== reqSeq.logContent) return;
      if (!silent) {
        state.lastLogLines = [];
        const copyBtn = document.getElementById("btn-copy-log");
        if (copyBtn) copyBtn.disabled = true;
        box.textContent = err?.message || "로그 파일을 읽지 못했습니다.";
        showToast(err?.message || "로그 파일을 읽지 못했습니다.", true);
      }
      return;
    }
    if (mySeq !== reqSeq.logContent) return;

    state.lastLogLines = data.lines || [];
    const hasFilter = Boolean(q || (state.logLevel && state.logLevel !== "all"));
    state.lastLogMeta = {
      size: data.size,
      totalLines: data.totalLines,
      matchedLines: data.matchedLines,
      returnedLines: data.returnedLines,
      tailScannedOnly: Boolean(data.tailScannedOnly),
      modifiedAt: data.modifiedAt,
      level: state.logLevel,
      hasFilter,
    };

    document.getElementById("selected-log-title").textContent = data.file;
    renderSelectedLogMeta();
    document.getElementById("btn-download-log").disabled = false;
    const copyBtn = document.getElementById("btn-copy-log");
    if (copyBtn) copyBtn.disabled = state.lastLogLines.length === 0;

    if (!state.lastLogLines.length) {
      box.textContent = "(조건에 일치하는 로그가 없습니다)";
      return;
    }
    box.innerHTML = state.lastLogLines
      .map((line) => {
        let cls = "log-line-info";
        if (line.includes("[ERROR]") || line.includes("[CRITICAL]") || line.includes("Traceback")) {
          cls = "log-line-error";
        } else if (line.includes("[WARNING]") || line.includes("[WARN]")) {
          cls = "log-line-warn";
        } else if (line.includes("[DEBUG]")) {
          cls = "log-line-debug";
        }
        return `<span class="${cls}">${highlightKeywordHtml(line, q)}</span>`;
      })
      .join("\n");
    if (wasNearBottom) {
      box.scrollTop = box.scrollHeight;
    }
  }

  // ------------------------------------------------------------------
  // 공통 우측 슬라이드 상세 드로어
  // ------------------------------------------------------------------
  let drawerRequestSeq = 0;
  let drawerMutationSeq = 0;

  function syncSelectedTableRow(storeId) {
    document.querySelectorAll(".data-table tbody tr.selected-row").forEach((tr) => {
      tr.classList.remove("selected-row");
    });
    if (!storeId) return;
    const activePanel = document.getElementById(`panel-${state.activeTab}`);
    if (!activePanel) return;
    activePanel.querySelectorAll("tr[data-store-id]").forEach((tr) => {
      if (tr.getAttribute("data-store-id") === storeId) {
        tr.classList.add("selected-row");
      }
    });
  }

  function updateDrawerNavUi() {
    const navEl = document.getElementById("drawer-nav");
    const posEl = document.getElementById("drawer-nav-pos");
    const prevBtn = document.getElementById("drawer-prev");
    const nextBtn = document.getElementById("drawer-next");
    if (!navEl || !posEl || !prevBtn || !nextBtn) return;
    const total = state.drawerListIds.length;
    const idx = state.drawerListIndex;
    if (total > 1 && idx >= 0 && idx < total) {
      navEl.classList.remove("hidden");
      document.getElementById("drawer-shortcut-hint")?.classList.remove("hidden");
      posEl.textContent = `${idx + 1} / ${total}`;
      prevBtn.disabled = idx <= 0;
      nextBtn.disabled = idx >= total - 1;
    } else {
      navEl.classList.add("hidden");
      document.getElementById("drawer-shortcut-hint")?.classList.add("hidden");
    }
  }

  function isDrawerDirty() {
    if (!state.currentDrawerStoreId || !state.drawerInitialForm) return false;
    if (state.drawerPreviewPending) return true;
    const latVal = document.getElementById("manual-lat")?.value ?? state.drawerInitialForm.lat;
    const lngVal = document.getElementById("manual-lng")?.value ?? state.drawerInitialForm.lng;
    const memoVal = document.getElementById("manual-memo")?.value ?? state.drawerInitialForm.memo;
    return (
      String(latVal).trim() !== String(state.drawerInitialForm.lat).trim() ||
      String(lngVal).trim() !== String(state.drawerInitialForm.lng).trim() ||
      String(memoVal).trim() !== String(state.drawerInitialForm.memo).trim()
    );
  }

  function updateDrawerDirtyBadge() {
    const badgesEl = document.getElementById("drawer-badges");
    if (!badgesEl) return;
    const existing = badgesEl.querySelector(".badge-dirty");
    const dirty = isDrawerDirty();
    if (dirty && !existing) {
      const span = document.createElement("span");
      span.className = "badge badge-dirty";
      span.textContent = "미저장 변경 있음";
      badgesEl.appendChild(span);
    } else if (!dirty && existing) {
      existing.remove();
    }
  }

  function confirmDiscardIfDirty(actionLabel = "이동") {
    if (!isDrawerDirty()) return true;
    return window.confirm(
      `저장되지 않은 좌표/메모 입력(또는 미리 조회 결과)이 있습니다. 저장하지 않고 ${actionLabel}하시겠습니까?`
    );
  }

  function syncDrawerMutationAvailability() {
    const syncBusy = Boolean(state.overview?.sync?.syncInProgress);
    const canRetry = Boolean(state.overview?.canGeocodeRetry);
    const isDeleted = state.currentDrawerData?.store?.status === "deleted";
    const geoBusy = Boolean(state.drawerGeocodeRunning || state.drawerMutating);
    const blockWrite = syncBusy || geoBusy;

    const saveBtn = document.getElementById("btn-save-manual-coords");
    const clearBtn = document.getElementById("btn-clear-manual-coords");
    const retryBtn = document.getElementById("btn-single-geocode-retry");
    const previewBtn = document.getElementById("btn-custom-geocode-preview");
    const applyPreviewBtn = document.getElementById("btn-apply-preview-coords");
    const syncWarnEl = document.getElementById("drawer-sync-warning");

    const manualSaveTitle = syncBusy
      ? "데이터 수집이 진행 중이므로 완료 후 저장할 수 있습니다."
      : "입력된 좌표를 수동 좌표로 영구 고정합니다";
    const previewSaveTitle = syncBusy
      ? "데이터 수집이 진행 중이므로 완료 후 저장할 수 있습니다."
      : "이 좌표를 수동 좌표로 영구 고정합니다";

    if (syncWarnEl) {
      syncWarnEl.classList.toggle("hidden", !syncBusy);
    }
    if (saveBtn && !saveBtn.dataset.submitting) {
      saveBtn.disabled = blockWrite;
      saveBtn.title = manualSaveTitle;
      const saveLabel = saveBtn.querySelector("#save-manual-coords-label") || saveBtn;
      saveLabel.textContent = isDeleted
        ? "입력된 좌표로 수동 고정 (앱 배포 제외)"
        : "입력된 좌표로 수동 고정 (앱 즉시 반영)";
    }
    if (clearBtn && !clearBtn.dataset.submitting) {
      clearBtn.disabled = blockWrite;
    }
    if (retryBtn) retryBtn.disabled = !canRetry || blockWrite;
    if (previewBtn) previewBtn.disabled = !canRetry || geoBusy;
    if (applyPreviewBtn && !applyPreviewBtn.dataset.submitting) {
      applyPreviewBtn.disabled = blockWrite;
      applyPreviewBtn.title = previewSaveTitle;
      const applyLabel = applyPreviewBtn.querySelector("#apply-preview-coords-label") || applyPreviewBtn;
      applyLabel.textContent = isDeleted
        ? "이 좌표로 수동 고정 (앱 배포 제외)"
        : "이 좌표로 수동 고정 (앱 즉시 반영)";
    }
  }

  function buildTimelineDiffHtml(cur, prev) {
    if (!prev) return "";
    const fields = [
      { label: "상호명", oldVal: prev.name, newVal: cur.name },
      { label: "업종", oldVal: prev.categoryName, newVal: cur.categoryName },
      { label: "시·군", oldVal: prev.sigungu, newVal: cur.sigungu },
      { label: "주소", oldVal: prev.address, newVal: cur.address },
      { label: "전화번호", oldVal: prev.phone, newVal: cur.phone },
      { label: "지오코딩", oldVal: prev.geocodeStatus, newVal: cur.geocodeStatus },
    ];
    const fmtCoord = (item) =>
      item.latitude !== null && item.latitude !== undefined && item.longitude !== null && item.longitude !== undefined
        ? `${Number(item.latitude).toFixed(5)}, ${Number(item.longitude).toFixed(5)}`
        : "";
    const oldCoord = fmtCoord(prev);
    const newCoord = fmtCoord(cur);
    if (
      (prev.latitude !== undefined || cur.latitude !== undefined) &&
      oldCoord !== newCoord
    ) {
      fields.push({ label: "좌표", oldVal: oldCoord, newVal: newCoord });
    }
    const diffs = fields.filter(
      (f) =>
        f.oldVal !== undefined &&
        f.newVal !== undefined &&
        String(f.oldVal ?? "") !== String(f.newVal ?? "")
    );
    if (!diffs.length) return "";
    return `
      <div class="diff-list">
        ${diffs
          .map(
            (d) => `
            <div class="diff-item">
              <span class="diff-field">${esc(d.label)}:</span>
              <span class="diff-old">${esc(d.oldVal || "(없음)")}</span>
              <span class="diff-arrow">→</span>
              <span class="diff-new">${esc(d.newVal || "(없음)")}</span>
            </div>
          `
          )
          .join("")}
      </div>
    `;
  }

  function navigateDrawer(delta) {
    const total = state.drawerListIds.length;
    if (total <= 1 || state.drawerListIndex < 0) return;
    const nextIdx = state.drawerListIndex + delta;
    if (nextIdx < 0 || nextIdx >= total) return;
    if (!confirmDiscardIfDirty("다른 사용처로 이동")) return;
    const nextId = state.drawerListIds[nextIdx];
    openStoreDrawer(nextId, state.drawerListIds, { skipDirtyCheck: true });
    const activePanel = document.getElementById(`panel-${state.activeTab}`);
    if (activePanel) {
      const targetRow = Array.from(activePanel.querySelectorAll("tr[data-store-id]")).find(
        (tr) => tr.getAttribute("data-store-id") === nextId
      );
      targetRow?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }

  async function openStoreDrawer(storeId, listIds = null, { skipDirtyCheck = false } = {}) {
    if (!storeId) return;
    if (!skipDirtyCheck && storeId !== state.currentDrawerStoreId && !confirmDiscardIfDirty("다른 사용처로 이동")) {
      return;
    }
    const mySeq = ++drawerRequestSeq;
    const drawer = document.getElementById("store-drawer");
    const backdrop = document.getElementById("drawer-backdrop");
    const body = document.getElementById("drawer-body");

    if (Array.isArray(listIds) && listIds.length) {
      state.drawerListIds = listIds;
      state.drawerListIndex = listIds.indexOf(storeId);
    } else if (state.drawerListIds.includes(storeId)) {
      state.drawerListIndex = state.drawerListIds.indexOf(storeId);
    } else {
      state.drawerListIds = [storeId];
      state.drawerListIndex = 0;
    }
    state.currentDrawerStoreId = storeId;
    syncSelectedTableRow(storeId);
    updateDrawerNavUi();

    const wasOpen = drawer.classList.contains("open");
    drawer.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    backdrop.classList.add("open");
    backdrop.setAttribute("aria-hidden", "false");
    // 이미 상세가 표시된 상태(이전/다음 이동)에서는 내용을 비우지 않고 흐리게만 표시해 깜빡임을 없앤다.
    const keepContent = wasOpen && body.dataset.loaded === "1";
    if (keepContent) {
      body.classList.add("is-refreshing");
    } else {
      body.dataset.loaded = "0";
      document.getElementById("drawer-title").textContent = "불러오는 중...";
      document.getElementById("drawer-badges").innerHTML = "";
      document.getElementById("drawer-subtitle").textContent = storeId;
      body.innerHTML = `<div class="empty-state">상세 정보를 불러오는 중입니다...</div>`;
    }

    let data;
    try {
      const resp = await apiFetch(`/api/stores/${encodeURIComponent(storeId)}`);
      if (mySeq !== drawerRequestSeq) return;
      if (!resp.ok) {
        body.classList.remove("is-refreshing");
        body.dataset.loaded = "0";
        body.innerHTML = `<div class="alert alert-error">사용처 상세 정보를 찾을 수 없습니다.</div>`;
        return;
      }
      data = await resp.json();
    } catch (err) {
      if (err && err.message === "unauthorized") return;
      if (mySeq !== drawerRequestSeq) return;
      body.classList.remove("is-refreshing");
      body.dataset.loaded = "0";
      body.innerHTML = `<div class="alert alert-error">사용처 상세 정보를 불러오는 중 오류가 발생했습니다.</div>`;
      return;
    }
    if (mySeq !== drawerRequestSeq) return;
    state.currentDrawerStoreId = storeId;
    renderStoreDrawerContent(data);
  }

  function parseCoordinatePair(raw) {
    const cleaned = String(raw || "").trim();
    const match = cleaned.match(/^\s*(-?\d+(?:\.\d+)?)\s*[,/\s]+\s*(-?\d+(?:\.\d+)?)\s*$/);
    if (!match) return null;
    const lat = Number(match[1]);
    const lng = Number(match[2]);
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) return null;
    return { lat, lng };
  }

  async function refreshAfterStoreMutation({ resolvedStoreId = null } = {}) {
    await loadOverview().catch(() => {});
    if (state.activeTab === "failures") {
      const prevIdx = state.drawerListIndex;
      const prevList = state.drawerListIds.slice();
      const nextVisibleIds = await loadFailures();
      // 해결된 항목을 탐색 목록에서 제거하고 다음 미해소 항목 자동 이동 지원
      if (resolvedStoreId && state.currentDrawerStoreId === resolvedStoreId) {
        const remainingIds = prevList.filter((id) => id !== resolvedStoreId);
        if (state.drawerAutoNext) {
          const nextCandidate =
            remainingIds[Math.min(Math.max(0, prevIdx), remainingIds.length - 1)] ||
            (Array.isArray(nextVisibleIds) ? nextVisibleIds[0] : null);
          if (nextCandidate) {
            state.drawerListIds = remainingIds.includes(nextCandidate)
              ? remainingIds
              : (nextVisibleIds || [nextCandidate]);
            state.drawerListIndex = state.drawerListIds.indexOf(nextCandidate);
            await openStoreDrawer(nextCandidate, state.drawerListIds, { skipDirtyCheck: true });
            showToast("저장 후 다음 미해소 실패 항목으로 이동했습니다.");
            return;
          }
        }
        if (Array.isArray(nextVisibleIds) && nextVisibleIds.length) {
          if (nextVisibleIds.includes(resolvedStoreId)) {
            state.drawerListIds = nextVisibleIds;
            state.drawerListIndex = nextVisibleIds.indexOf(resolvedStoreId);
          } else {
            const keptList = nextVisibleIds.slice();
            const insertIdx = Math.min(Math.max(0, prevIdx), keptList.length);
            keptList.splice(insertIdx, 0, resolvedStoreId);
            state.drawerListIds = keptList;
            state.drawerListIndex = insertIdx;
          }
        } else {
          state.drawerListIds = [resolvedStoreId];
          state.drawerListIndex = 0;
        }
        updateDrawerNavUi();
      }
    } else if (state.activeTab === "stores" || state.activeTab === "runs") {
      const prevIdx = state.drawerListIndex;
      const prevList = state.drawerListIds.slice();
      if (state.activeTab === "stores") {
        await loadStores();
      } else {
        await loadSelectedRunChanges();
      }
      if (
        resolvedStoreId &&
        state.currentDrawerStoreId === resolvedStoreId &&
        state.drawerAutoNext &&
        prevList.length > 1
      ) {
        const nextIdx = prevIdx >= 0 ? prevIdx + 1 : -1;
        const nextCandidate = nextIdx >= 0 && nextIdx < prevList.length ? prevList[nextIdx] : null;
        if (nextCandidate) {
          await openStoreDrawer(nextCandidate, prevList, { skipDirtyCheck: true });
          showToast("저장 후 다음 사용처로 이동했습니다.");
        }
      }
    }
  }

  function renderStoreDrawerContent(data, { preserveScroll = false, coordMode = null } = {}) {
    const body = document.getElementById("drawer-body");
    const prevScrollTop = preserveScroll ? body.scrollTop : 0;
    const s = data.store;
    const timeline = data.timeline || [];
    const failure = s.geocodeStatus === "geocoded" ? null : data.latestGeocodeFailure;
    const manual = data.manualCoordinate || null;
    const canRetry = Boolean(state.overview?.canGeocodeRetry);
    const syncBusy = Boolean(state.overview?.sync?.syncInProgress);
    const isDeleted = s.status === "deleted";

    state.currentDrawerData = data;
    state.drawerPreviewPending = false;
    body.classList.remove("is-refreshing");
    body.dataset.loaded = "1";
    if (!preserveScroll) {
      body.scrollTop = 0;
    }
    document.getElementById("drawer-title").textContent = s.name;
    document.getElementById("drawer-subtitle").innerHTML =
      `<span class="meta-code-group">ID:` +
      `<button type="button" class="detail-code-copy-btn" id="btn-copy-id" aria-label="매장 ID 복사" title="클릭하여 매장 ID 복사">` +
      `<strong class="tabular-nums">${esc(s.id)}</strong>${COPY_HINT_ICON_SVG}` +
      `</button></span>` +
      `<span class="drawer-id-dot" aria-hidden="true">·</span>` +
      `<span class="meta-code-group">원본번호:` +
      `<button type="button" class="detail-code-copy-btn" id="btn-copy-seq" aria-label="원본번호 복사" title="클릭하여 원본번호 복사">` +
      `<strong class="tabular-nums">#${esc(s.sourceSeqNo)}</strong>${COPY_HINT_ICON_SVG}` +
      `</button></span>`;
    document.getElementById("drawer-badges").innerHTML = `
      ${isDeleted ? '<span class="badge badge-deleted">삭제</span>' : '<span class="badge badge-active">등록</span>'}
      <span class="badge badge-muted">${esc(s.categoryName)}</span>
      ${manual || s.isManualCoordinate ? '<span class="badge badge-manual">수동 좌표</span>' : ""}
    `;

    const coordsText =
      s.latitude !== null && s.longitude !== null
        ? `${Number(s.latitude).toFixed(6)}, ${Number(s.longitude).toFixed(6)}`
        : "없음";

    const failDetailHtml =
      s.geocodeStatus === "geocoded"
        ? ""
        : failure
        ? `
          <div class="kv-k">실패 사유</div>
          <div class="kv-v"><span class="badge badge-failed">${esc(failure.reasonLabel)}</span> (${esc(failure.reasonCode)})<div class="cell-sub">${esc(failure.reasonDetail)}</div></div>
          <div class="kv-k">시도 쿼리</div>
          <div class="kv-v">
            ${
              failure.attemptedQueries?.length
                ? `<ol class="query-list">${failure.attemptedQueries.map((q) => `<li><button type="button" class="query-fill-btn" data-fill-query="${esc(q)}" title="클릭하여 아래 검색창에 채우기">${esc(q)}</button></li>`).join("")}</ol><div class="drawer-hint">쿼리를 클릭하면 아래 커스텀 검색 입력창에 바로 채워집니다.</div>`
                : "-"
            }
          </div>
        `
        : s.geocodeFailReasonCode
        ? `
          <div class="kv-k">실패 사유</div>
          <div class="kv-v">${esc(s.geocodeFailReasonLabel || s.geocodeFailReasonCode)}<div class="cell-sub">${esc(s.geocodeFailReasonDetail || "")}</div></div>
        `
        : "";

    const manualBannerHtml = manual
      ? `
        <div class="drawer-manual-banner">
          <div class="drawer-manual-banner-text">
            <strong>수동 좌표 고정 중</strong> · 수정자 <strong>${esc(manual.updatedBy)}</strong> · ${esc(fmtDateTime(manual.updatedAt))}${manual.memo ? `<div class="cell-sub">메모: ${esc(manual.memo)}</div>` : ""}
          </div>
          <button type="button" class="btn btn-danger btn-sm" id="btn-clear-manual-coords" ${syncBusy ? "disabled" : ""} title="수동 좌표 고정을 해제하고 미확인 상태로 되돌립니다">
            ${BTN_ICON_UNPIN}<span id="clear-manual-coords-label">수동 고정 해제</span>
          </button>
        </div>
      `
      : "";

    const timelineHtml = timeline.length
      ? timeline
          .map(
            (t, idx) => `
            <div class="timeline-item">
              <div class="timeline-top">
                <div>${renderChangeBadge(t.changeType)} <strong>회차 #${t.runId}</strong> (${t.mode === "initial" ? "최초" : "정기"})</div>
                <span class="cell-mono">${esc(fmtDateTime(t.startedAt))}</span>
              </div>
              <div class="cell-sub">${esc(t.categoryName)} · ${esc(t.address || "-")}</div>
              ${buildTimelineDiffHtml(t, timeline[idx + 1] || null)}
            </div>
          `
          )
          .join("")
      : `<div class="muted-count">기록된 변동 타임라인이 없습니다.</div>`;

    const defaultLat = manual?.latitude ?? s.latitude ?? "";
    const defaultLng = manual?.longitude ?? s.longitude ?? "";
    const defaultMemo = manual?.memo || "";
    state.drawerInitialForm = {
      lat: String(defaultLat),
      lng: String(defaultLng),
      memo: String(defaultMemo),
    };
    const suggestedQuery = s.address || `${s.sigungu || ""} ${s.name || ""}`.trim();
    const saveBtnLabel = isDeleted
      ? "입력된 좌표로 수동 고정 (앱 배포 제외)"
      : "입력된 좌표로 수동 고정 (앱 즉시 반영)";
    const previewSaveBtnLabel = isDeleted
      ? "이 좌표로 수동 고정 (앱 배포 제외)"
      : "이 좌표로 수동 고정 (앱 즉시 반영)";
    const manualPinDetailHint =
      "수동 좌표로 고정하면 이후 정기·수동 수집이나 일괄 지오코딩이 실행되어도 덮어쓰지 않고 항상 이 좌표가 최우선으로 유지됩니다. 저장 즉시 앱 배포 데이터에 반영되며, 고정 후 상단에 표시되는 '수동 고정 해제' 버튼으로 언제든 해제할 수 있습니다.";
    const manualSaveTooltip = syncBusy
      ? "데이터 수집이 진행 중이므로 완료 후 저장할 수 있습니다."
      : "입력된 좌표를 수동 좌표로 영구 고정합니다";
    const defaultCoordMode =
      coordMode === "manual" || coordMode === "search"
        ? coordMode
        : canRetry
        ? "search"
        : "manual";

    body.innerHTML = `
      <div id="drawer-sync-warning" class="drawer-alert drawer-alert-warn${syncBusy ? "" : " hidden"}">
        데이터 수집이 진행 중입니다. 수집 완료 전까지 좌표 저장·해제·좌표 재변환을 할 수 없습니다. (<strong>좌표 검색</strong>만 사용 가능)
      </div>
      ${isDeleted ? `<div class="drawer-alert drawer-alert-muted">이 사용처는 <strong>삭제된 상태</strong>입니다. 앱 배포 데이터에서는 제외되므로 좌표 수정 내용은 이력 DB에만 저장됩니다.</div>` : ""}

      <div class="drawer-section">
        <h4>기본 정보</h4>
        <div class="kv-list">
          <div class="kv-k">시·군</div><div class="kv-v">${esc(s.sigungu)}</div>
          <div class="kv-k">주소</div><div class="kv-v">${esc(s.address || "-")}</div>
          <div class="kv-k">업종</div><div class="kv-v">${esc(s.categoryName)} (${esc(s.category)})</div>
          <div class="kv-k">원본 업종</div><div class="kv-v">${esc(s.rawCategory || "-")}</div>
          <div class="kv-k">전화번호</div><div class="kv-v">${s.phone ? `<button type="button" class="detail-code-copy-btn detail-code-copy-btn-kv" id="btn-copy-phone" aria-label="전화번호 복사" title="클릭하여 전화번호 복사"><span class="tabular-nums">${esc(s.phone)}</span>${COPY_HINT_ICON_SVG}</button>` : "-"}</div>
        </div>
      </div>

      <div class="drawer-section">
        <h4>지오코딩 상세</h4>
        <div class="kv-list">
          <div class="kv-k">상태</div><div class="kv-v">${renderGeocodeBadge(s, { badgeOnly: true })}</div>
          <div class="kv-k">좌표</div><div class="kv-v cell-mono">${esc(coordsText)}</div>
          <div class="kv-k">매칭 단계</div><div class="kv-v cell-mono">${esc(s.geocodeStage || "-")}</div>
          <div class="kv-k">매칭 쿼리</div><div class="kv-v">${esc(s.geocodeMatchedQuery || "-")}</div>
          ${failDetailHtml}
        </div>
      </div>

      <div class="drawer-section">
        <h4>외부 지도 & 빠른 복사</h4>
        <div class="toolbar wrap" style="margin-bottom:0;">
          ${buildMapLinks(s, { extended: true })}
          <span class="drawer-toolbar-divider" aria-hidden="true"></span>
          <button type="button" class="btn btn-ghost btn-sm" id="btn-copy-addr">${BTN_ICON_COPY}<span>주소 복사</span></button>
          ${s.latitude !== null && s.longitude !== null ? `<button type="button" class="btn btn-ghost btn-sm" id="btn-copy-coords">${BTN_ICON_COPY}<span>좌표 복사</span></button>` : ""}
        </div>
      </div>

      <div class="drawer-section">
        <div class="drawer-section-header">
          <h4>좌표 수정</h4>
          <button type="button" class="btn btn-ghost btn-sm" id="btn-single-geocode-retry" ${!canRetry || syncBusy ? "disabled" : ""} title="DB에 저장된 원본 주소·상호로 자동 좌표 변환(지오코딩 3단계)을 다시 실행합니다 (수동 고정 아님)">
            ${BTN_ICON_REFRESH}<span>원본 주소로 좌표 재변환</span>
          </button>
        </div>
        <div id="auto-retry-result" class="retry-result-box retry-result-box-top hidden"></div>
        ${manualBannerHtml}
        <div class="segmented coord-mode-tabs" id="coord-mode-tabs" role="tablist" aria-label="좌표 수정 방식">
          <button type="button" class="seg-btn${defaultCoordMode === "search" ? " active" : ""}" data-coord-mode="search" role="tab" aria-selected="${defaultCoordMode === "search" ? "true" : "false"}">${SEG_ICON_SEARCH}<span>주소·상호로 찾기</span></button>
          <button type="button" class="seg-btn${defaultCoordMode === "manual" ? " active" : ""}" data-coord-mode="manual" role="tab" aria-selected="${defaultCoordMode === "manual" ? "true" : "false"}">${SEG_ICON_CROSSHAIR}<span>위도·경도 직접 입력</span></button>
        </div>

        <div id="coord-panel-search" class="${defaultCoordMode === "search" ? "" : "hidden"}">
          <div class="drawer-hint">주소나 상호를 고쳐 검색한 뒤, 지도에서 위치를 확인하고 저장하세요.<br>${manualPinDetailHint}</div>
          <div class="custom-query-row">
            <input id="custom-geo-query" class="input" type="text" placeholder="수정할 주소 또는 상호 (예: ${esc(suggestedQuery)})" value="${esc(suggestedQuery)}" ${canRetry ? "" : "disabled"} />
            <button type="button" class="btn btn-secondary btn-sm" id="btn-custom-geocode-preview" ${canRetry ? "" : "disabled"} title="저장하지 않고 입력한 주소·상호의 좌표를 먼저 조회합니다">
              ${BTN_ICON_SEARCH}<span>좌표 검색</span>
            </button>
          </div>
          ${canRetry ? "" : `<div class="drawer-hint">현재 서버에 단건 지오코딩 공급자가 구성되어 있지 않습니다. '위도·경도 직접 입력' 탭을 이용해 주세요.</div>`}
          <div id="geocode-retry-result" class="retry-result-box hidden"></div>
        </div>

        <div id="coord-panel-manual" class="${defaultCoordMode === "manual" ? "" : "hidden"}">
          <div class="drawer-hint" style="margin-bottom:8px;">위도 칸에 <code>34.7604, 127.6622</code> 형식으로 붙여넣으면 자동 분리됩니다.<br>${manualPinDetailHint}</div>
          <form id="manual-coords-form">
            <div class="drawer-form-grid">
              <div class="drawer-field">
                <label for="manual-lat">위도 (Latitude)</label>
                <input id="manual-lat" class="input" type="text" inputmode="decimal" autocomplete="off" placeholder="예: 34.760400 또는 34.7604, 127.6622" value="${esc(defaultLat)}" />
              </div>
              <div class="drawer-field">
                <label for="manual-lng">경도 (Longitude)</label>
                <input id="manual-lng" class="input" type="text" inputmode="decimal" autocomplete="off" placeholder="예: 127.662200" value="${esc(defaultLng)}" />
              </div>
            </div>
            <div class="drawer-field">
              <label for="manual-memo">메모 (선택)</label>
              <input id="manual-memo" class="input" type="text" maxlength="300" placeholder="예: 카카오맵 확인 후 직접 지정" value="${esc(defaultMemo)}" />
            </div>
            <div class="drawer-form-actions">
              <button type="submit" class="btn btn-primary btn-sm" id="btn-save-manual-coords" ${syncBusy ? "disabled" : ""} title="${esc(manualSaveTooltip)}">${BTN_ICON_PIN}<span id="save-manual-coords-label">${saveBtnLabel}</span></button>
            </div>
          </form>
        </div>
      </div>

      <div class="drawer-section">
        <h4>생애주기 이력</h4>
        <div class="kv-list" style="margin-bottom:12px;">
          <div class="kv-k">최초 추가</div><div class="kv-v cell-mono">${esc(fmtDateTime(s.firstSeenAt))} (#${s.firstSeenRunId || "-"})</div>
          <div class="kv-k">최근 수정</div><div class="kv-v cell-mono">${s.lastUpdatedAt ? `${esc(fmtDateTime(s.lastUpdatedAt))} (#${s.lastUpdatedRunId || "-"})` : "-"}</div>
          <div class="kv-k">삭제 일시</div><div class="kv-v cell-mono">${s.deletedAt ? `${esc(fmtDateTime(s.deletedAt))} (#${s.deletedRunId || "-"})` : "-"}</div>
          <div class="kv-k">마지막 확인</div><div class="kv-v cell-mono">${esc(fmtDateTime(s.lastSeenAt))} (#${s.lastSeenRunId || "-"})</div>
        </div>
        <div class="timeline">${timelineHtml}</div>
      </div>
    `;

    document.getElementById("btn-copy-id")?.addEventListener("click", async () => {
      const ok = await copyText(s.id || "");
      showToast(ok ? "매장 ID를 클립보드에 복사했습니다." : "복사에 실패했습니다.", !ok);
    });
    document.getElementById("btn-copy-seq")?.addEventListener("click", async () => {
      const ok = await copyText(String(s.sourceSeqNo ?? ""));
      showToast(ok ? "원본번호를 클립보드에 복사했습니다." : "복사에 실패했습니다.", !ok);
    });
    document.getElementById("btn-copy-phone")?.addEventListener("click", async () => {
      const ok = await copyText(s.phone || "");
      showToast(ok ? "전화번호를 클립보드에 복사했습니다." : "복사에 실패했습니다.", !ok);
    });
    document.getElementById("btn-copy-addr")?.addEventListener("click", async () => {
      const ok = await copyText(s.address || "");
      showToast(ok ? "주소를 클립보드에 복사했습니다." : "복사에 실패했습니다.", !ok);
    });
    document.getElementById("btn-copy-coords")?.addEventListener("click", async () => {
      const ok = await copyText(coordsText);
      showToast(ok ? "좌표를 클립보드에 복사했습니다." : "복사에 실패했습니다.", !ok);
    });

    // 좌표 수정 탭 전환 헬퍼 (주소·상호로 찾기 / 위도·경도 직접 입력)
    const switchCoordMode = (mode) => {
      const searchPanel = document.getElementById("coord-panel-search");
      const manualPanel = document.getElementById("coord-panel-manual");
      body.querySelectorAll("#coord-mode-tabs .seg-btn").forEach((btn) => {
        const active = btn.getAttribute("data-coord-mode") === mode;
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-selected", active ? "true" : "false");
      });
      searchPanel?.classList.toggle("hidden", mode !== "search");
      manualPanel?.classList.toggle("hidden", mode !== "manual");
    };

    body.querySelectorAll("#coord-mode-tabs .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        switchCoordMode(btn.getAttribute("data-coord-mode") || "search");
      });
    });

    // 시도 쿼리 클릭 시 검색 탭으로 전환 후 입력창에 즉시 채우기 (접두사 stageX: 제거)
    body.querySelectorAll(".query-fill-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rawQuery = btn.getAttribute("data-fill-query") || "";
        const cleaned = rawQuery.replace(/^stage\d+[a-z_]*:/i, "").trim() || rawQuery;
        switchCoordMode("search");
        const input = document.getElementById("custom-geo-query");
        if (input && !input.disabled) {
          input.value = cleaned;
          input.focus();
          input.select();
          showToast("시도 쿼리를 검색 입력창에 채웠습니다.");
        }
      });
    });

    // 위도/경도 숫자·소수점·선행 부호만 허용 + "34.7604, 127.6622" 일괄 붙여넣기 자동 분리 + Dirty State 감지
    const latInput = document.getElementById("manual-lat");
    const lngInput = document.getElementById("manual-lng");
    const memoInput = document.getElementById("manual-memo");
    const sanitizeDecimalInput = (raw) => {
      const str = String(raw || "");
      let out = "";
      let hasDot = false;
      for (let i = 0; i < str.length; i++) {
        const ch = str[i];
        if (ch >= "0" && ch <= "9") {
          out += ch;
        } else if (ch === "." && !hasDot) {
          hasDot = true;
          out += ch;
        } else if (ch === "-" && out.length === 0) {
          out += ch;
        }
      }
      return out;
    };
    const autoSplitCoords = (val) => {
      const parsed = parseCoordinatePair(val);
      if (parsed) {
        latInput.value = parsed.lat.toFixed(6);
        lngInput.value = parsed.lng.toFixed(6);
        return true;
      }
      return false;
    };
    const applySanitizedCoord = (el, { allowPairSplit = false } = {}) => {
      if (!el) return;
      if (allowPairSplit && autoSplitCoords(el.value)) {
        return;
      }
      const cleaned = sanitizeDecimalInput(el.value);
      if (el.value !== cleaned) {
        const pos = el.selectionStart;
        const diff = el.value.length - cleaned.length;
        el.value = cleaned;
        if (typeof pos === "number") {
          const nextPos = Math.max(0, pos - diff);
          try {
            el.setSelectionRange(nextPos, nextPos);
          } catch (_e) {}
        }
      }
    };
    const insertSanitizedPaste = (el, text) => {
      const start = typeof el.selectionStart === "number" ? el.selectionStart : el.value.length;
      const end = typeof el.selectionEnd === "number" ? el.selectionEnd : el.value.length;
      const merged = el.value.slice(0, start) + text + el.value.slice(end);
      el.value = sanitizeDecimalInput(merged);
    };
    latInput?.addEventListener("paste", (e) => {
      const text = e.clipboardData?.getData("text") || "";
      e.preventDefault();
      if (autoSplitCoords(text)) {
        showToast("붙여넣은 위도·경도를 자동으로 분리했습니다.");
      } else {
        insertSanitizedPaste(latInput, text);
      }
      updateDrawerDirtyBadge();
    });
    lngInput?.addEventListener("paste", (e) => {
      const text = e.clipboardData?.getData("text") || "";
      e.preventDefault();
      insertSanitizedPaste(lngInput, text);
      updateDrawerDirtyBadge();
    });
    latInput?.addEventListener("change", () => {
      applySanitizedCoord(latInput, { allowPairSplit: true });
      updateDrawerDirtyBadge();
    });
    lngInput?.addEventListener("change", () => {
      applySanitizedCoord(lngInput);
      updateDrawerDirtyBadge();
    });
    latInput?.addEventListener("input", (e) => {
      if (!e.isComposing) applySanitizedCoord(latInput, { allowPairSplit: true });
      updateDrawerDirtyBadge();
    });
    latInput?.addEventListener("compositionend", () => {
      applySanitizedCoord(latInput, { allowPairSplit: true });
      updateDrawerDirtyBadge();
    });
    lngInput?.addEventListener("input", (e) => {
      if (!e.isComposing) applySanitizedCoord(lngInput);
      updateDrawerDirtyBadge();
    });
    lngInput?.addEventListener("compositionend", () => {
      applySanitizedCoord(lngInput);
      updateDrawerDirtyBadge();
    });
    memoInput?.addEventListener("input", () => {
      const previewMemo = document.getElementById("preview-memo");
      if (previewMemo && previewMemo.value !== memoInput.value) {
        previewMemo.value = memoInput.value;
      }
      updateDrawerDirtyBadge();
    });

    // 수동 좌표 고정 저장 공통 핸들러 (검색 결과 확정 / 직접 입력 저장 공용)
    const submitManualCoords = async (triggerBtn = null) => {
      if (state.drawerMutating) return;
      if (state.overview?.sync?.syncInProgress) {
        showToast("데이터 수집이 진행 중입니다. 수집 완료 후 다시 시도해 주세요.", true);
        return;
      }
      autoSplitCoords(latInput.value);
      const rawLat = latInput.value.trim();
      const rawLng = lngInput.value.trim();
      if (!rawLat || !rawLng) {
        showToast("위도와 경도를 모두 입력해 주세요.", true);
        return;
      }
      const lat = Number(rawLat);
      const lng = Number(rawLng);
      const previewMemo = document.getElementById("preview-memo");
      if (previewMemo && previewMemo.value.trim() && !memoInput.value.trim()) {
        memoInput.value = previewMemo.value;
      }
      const memo = memoInput.value.trim();
      if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
        showToast("위도와 경도를 올바른 숫자로 입력해 주세요.", true);
        return;
      }
      const targetStoreId = s.id;
      const myDrawerSeq = drawerRequestSeq;
      const myMutationToken = ++drawerMutationSeq;
      const activeBtn = triggerBtn || document.getElementById("btn-save-manual-coords");
      const activeLabel =
        activeBtn?.querySelector("#apply-preview-coords-label, #save-manual-coords-label") ||
        activeBtn;
      state.drawerMutating = true;
      if (activeBtn) {
        activeBtn.disabled = true;
        activeBtn.dataset.submitting = "1";
      }
      if (activeLabel) activeLabel.textContent = "저장 및 앱 반영 중...";
      syncDrawerMutationAvailability();
      try {
        const res = await apiJson(`/api/stores/${encodeURIComponent(targetStoreId)}/manual-coords`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ latitude: lat, longitude: lng, memo }),
        });
        const isSameDrawer =
          state.currentDrawerStoreId === targetStoreId && drawerRequestSeq === myDrawerSeq;
        if (isSameDrawer) {
          state.drawerPreviewPending = false;
          const activeMode =
            document.querySelector("#coord-mode-tabs .seg-btn.active")?.getAttribute("data-coord-mode") || null;
          if (res.detail) {
            renderStoreDrawerContent(res.detail, { preserveScroll: true, coordMode: activeMode });
          }
        }
        showToast(res.message || "수동 좌표를 저장했습니다.");
        await refreshAfterStoreMutation({ resolvedStoreId: isSameDrawer ? targetStoreId : null });
      } catch (err) {
        if (err && err.message === "unauthorized") return;
        showToast(err?.message || "수동 좌표 저장에 실패했습니다.", true);
        if (state.currentDrawerStoreId === targetStoreId && drawerRequestSeq === myDrawerSeq && activeBtn) {
          delete activeBtn.dataset.submitting;
        }
      } finally {
        if (myMutationToken === drawerMutationSeq) {
          state.drawerMutating = false;
          if (state.currentDrawerStoreId) {
            syncDrawerMutationAvailability();
          }
        }
      }
    };

    document.getElementById("manual-coords-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      await submitManualCoords(document.getElementById("btn-save-manual-coords"));
    });

    // 수동 좌표 고정 해제
    document.getElementById("btn-clear-manual-coords")?.addEventListener("click", async () => {
      if (state.drawerMutating) return;
      const confirmMsg = isDeleted
        ? "수동 좌표 고정을 해제하시겠습니까? 해제 시 미확인 상태로 돌아갑니다."
        : "수동 좌표 고정을 해제하시겠습니까? 해제 시 미확인 상태로 돌아가며 앱 배포 데이터가 즉시 갱신됩니다.";
      if (!window.confirm(confirmMsg)) {
        return;
      }
      const targetStoreId = s.id;
      const myDrawerSeq = drawerRequestSeq;
      const myMutationToken = ++drawerMutationSeq;
      const delBtn = document.getElementById("btn-clear-manual-coords");
      const delLabel = delBtn?.querySelector("#clear-manual-coords-label") || delBtn;
      state.drawerMutating = true;
      delBtn.disabled = true;
      delBtn.dataset.submitting = "1";
      if (delLabel) delLabel.textContent = "해제 중...";
      syncDrawerMutationAvailability();
      try {
        const res = await apiJson(`/api/stores/${encodeURIComponent(targetStoreId)}/manual-coords/delete`, {
          method: "POST",
        });
        const isSameDrawer =
          state.currentDrawerStoreId === targetStoreId && drawerRequestSeq === myDrawerSeq;
        if (isSameDrawer && res.detail) {
          const activeMode =
            document.querySelector("#coord-mode-tabs .seg-btn.active")?.getAttribute("data-coord-mode") || null;
          renderStoreDrawerContent(res.detail, { preserveScroll: true, coordMode: activeMode });
        }
        showToast(res.message || "수동 좌표 지정을 해제했습니다.");
        await refreshAfterStoreMutation();
      } catch (err) {
        if (err && err.message === "unauthorized") return;
        showToast(err?.message || "수동 좌표 해제에 실패했습니다.", true);
        if (state.currentDrawerStoreId === targetStoreId && drawerRequestSeq === myDrawerSeq) {
          delete delBtn.dataset.submitting;
          if (delLabel) delLabel.textContent = "수동 고정 해제";
        }
      } finally {
        if (myMutationToken === drawerMutationSeq) {
          state.drawerMutating = false;
          if (state.currentDrawerStoreId) {
            syncDrawerMutationAvailability();
          }
        }
      }
    });

    // 단건 지오코딩 재시도 / 주소·상호 좌표 검색 공통 핸들러
    const bindResultBoxClose = (boxEl) => {
      boxEl?.querySelector(".retry-result-close")?.addEventListener("click", () => {
        boxEl.className = boxEl.id === "auto-retry-result"
          ? "retry-result-box retry-result-box-top hidden"
          : "retry-result-box hidden";
        boxEl.innerHTML = "";
      });
    };

    const runSingleGeocode = async (customQuery, apply = true, allowOverwriteManual = false) => {
      if (state.drawerGeocodeRunning || state.drawerMutating) return;
      const targetStoreId = s.id;
      const myDrawerSeq = drawerRequestSeq;
      const myMutationToken = ++drawerMutationSeq;
      const isAutoRetry = Boolean(apply);
      const resBox = document.getElementById(isAutoRetry ? "auto-retry-result" : "geocode-retry-result");
      const boxBaseClass = isAutoRetry ? "retry-result-box retry-result-box-top" : "retry-result-box";
      state.drawerGeocodeRunning = true;
      state.drawerMutating = true;
      syncDrawerMutationAvailability();
      if (resBox) {
        resBox.className = boxBaseClass;
        resBox.textContent = customQuery
          ? `'${customQuery}' 쿼리로 좌표를 검색하는 중...`
          : "원본 주소로 자동 좌표 변환(3단계)을 실행하는 중...";
      }
      try {
        const res = await apiJson(`/api/stores/${encodeURIComponent(targetStoreId)}/geocode-retry`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            customQuery: customQuery || "",
            apply,
            allowOverwriteManual: Boolean(allowOverwriteManual),
          }),
        });
        const isSameDrawer =
          state.currentDrawerStoreId === targetStoreId && drawerRequestSeq === myDrawerSeq;
        if (res.matched && res.applied) {
          if (isSameDrawer) {
            state.drawerPreviewPending = false;
            if (res.detail) {
              const savedScrollTop = body.scrollTop;
              const activeMode =
                document.querySelector("#coord-mode-tabs .seg-btn.active")?.getAttribute("data-coord-mode") || null;
              renderStoreDrawerContent(res.detail, { preserveScroll: true, coordMode: activeMode });
              const nextBox = document.getElementById("auto-retry-result");
              if (nextBox) {
                nextBox.className = "retry-result-box retry-result-box-top is-success";
                nextBox.innerHTML = `
                  <div class="retry-result-header">
                    <div><strong>자동 변환 반영 완료</strong> · ${Number(res.latitude).toFixed(6)}, ${Number(res.longitude).toFixed(6)} (${esc(res.stage || "-")} / API ${fmtNum(res.apiCalls)}회)</div>
                    <button type="button" class="retry-result-close" aria-label="메시지 닫기" title="닫기">&times;</button>
                  </div>
                `;
                bindResultBoxClose(nextBox);
              }
              body.scrollTop = savedScrollTop;
            }
          }
          showToast(res.message || "좌표를 찾아 반영했습니다.");
          await refreshAfterStoreMutation({ resolvedStoreId: isSameDrawer ? targetStoreId : null });
        } else if (res.matched && !res.applied) {
          if (!isSameDrawer) return;
          // 검색 성공: 수동 입력란에 좌표를 채우고 지도 확인 + 저장 카드 제공
          if (latInput) latInput.value = Number(res.latitude).toFixed(6);
          if (lngInput) lngInput.value = Number(res.longitude).toFixed(6);
          state.drawerPreviewPending = true;
          updateDrawerDirtyBadge();
          const previewItem = {
            name: s.name,
            sigungu: s.sigungu,
            latitude: res.latitude,
            longitude: res.longitude,
          };
          const syncBusyNow = Boolean(state.overview?.sync?.syncInProgress);
          const previewSaveTooltip = syncBusyNow
            ? "데이터 수집이 진행 중이므로 완료 후 저장할 수 있습니다."
            : "이 좌표를 수동 좌표로 영구 고정합니다";
          if (resBox) {
            resBox.className = `${boxBaseClass} is-success`;
            resBox.innerHTML = `
              <strong>검색 결과 확인 (아직 미저장)</strong>
              <div class="cell-mono" style="margin:4px 0;">${Number(res.latitude).toFixed(6)}, ${Number(res.longitude).toFixed(6)} · ${esc(res.matchedQuery || customQuery)}</div>
              <div style="margin:6px 0;">${buildMapLinks(previewItem, { extended: true })}</div>
              <div class="drawer-field preview-memo-field">
                <label for="preview-memo">메모 (선택)</label>
                <input id="preview-memo" class="input" type="text" maxlength="300" placeholder="예: 카카오맵 확인 후 주소 수정 지정" value="${esc(memoInput?.value || "")}" />
              </div>
              <div class="drawer-form-actions">
                <button type="button" class="btn btn-primary btn-sm" id="btn-apply-preview-coords" ${syncBusyNow ? "disabled" : ""} title="${esc(previewSaveTooltip)}">
                  ${BTN_ICON_PIN}<span id="apply-preview-coords-label">${previewSaveBtnLabel}</span>
                </button>
              </div>
            `;
          }
          const previewMemoInput = document.getElementById("preview-memo");
          previewMemoInput?.addEventListener("input", () => {
            if (memoInput) memoInput.value = previewMemoInput.value;
            updateDrawerDirtyBadge();
          });
          document.getElementById("btn-apply-preview-coords")?.addEventListener("click", (ev) => {
            submitManualCoords(ev.currentTarget);
          });
          showToast("좌표를 찾았습니다. 지도에서 위치 확인 후 저장해 주세요.");
        } else {
          if (!isSameDrawer) return;
          if (resBox) {
            const tried = (res.attemptedQueries || []).length
              ? `<ol class="query-list">${res.attemptedQueries.map((q) => `<li>${esc(q)}</li>`).join("")}</ol>`
              : "";
            resBox.className = `${boxBaseClass} is-fail`;
            resBox.innerHTML = `
              <div class="retry-result-header">
                <div><strong>좌표를 찾지 못했습니다</strong></div>
                <button type="button" class="retry-result-close" aria-label="메시지 닫기" title="닫기">&times;</button>
              </div>
              <div class="cell-sub">${esc(res.reasonDetail || res.message || "")}</div>${tried}
            `;
            bindResultBoxClose(resBox);
          }
        }
      } catch (err) {
        if (err && err.message === "unauthorized") return;
        const msg = err?.message || "단건 지오코딩 요청 중 오류가 발생했습니다.";
        showToast(msg, true);
        if (state.currentDrawerStoreId === targetStoreId && drawerRequestSeq === myDrawerSeq) {
          if (resBox) {
            resBox.className = `${boxBaseClass} is-fail`;
            resBox.innerHTML = `
              <div class="retry-result-header">
                <div>${esc(msg)}</div>
                <button type="button" class="retry-result-close" aria-label="메시지 닫기" title="닫기">&times;</button>
              </div>
            `;
            bindResultBoxClose(resBox);
          }
        }
      } finally {
        if (myMutationToken === drawerMutationSeq) {
          state.drawerGeocodeRunning = false;
          state.drawerMutating = false;
          if (state.currentDrawerStoreId) {
            syncDrawerMutationAvailability();
          }
        }
      }
    };

    const confirmManualOverwrite = () => {
      if (!(manual || s.isManualCoordinate)) return true;
      return window.confirm(
        "현재 수동으로 고정된 좌표가 있습니다.\n원본 주소로 좌표 재변환을 실행하면 기존 수동 고정이 해제되고 새 자동 변환 좌표로 덮어써집니다. 계속하시겠습니까?"
      );
    };

    document.getElementById("btn-single-geocode-retry")?.addEventListener("click", () => {
      const hasManual = Boolean(manual || s.isManualCoordinate);
      if (hasManual && !confirmManualOverwrite()) return;
      runSingleGeocode("", true, hasManual);
    });
    document.getElementById("btn-custom-geocode-preview")?.addEventListener("click", () => {
      const qVal = document.getElementById("custom-geo-query")?.value.trim() || "";
      if (!qVal) {
        showToast("검색할 주소 또는 상호를 입력해 주세요.", true);
        return;
      }
      runSingleGeocode(qVal, false, false);
    });
    document.getElementById("custom-geo-query")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        document.getElementById("btn-custom-geocode-preview")?.click();
      }
    });
    syncDrawerMutationAvailability();
    if (preserveScroll) {
      body.scrollTop = prevScrollTop;
    }
  }

  function closeStoreDrawer({ force = false } = {}) {
    if (!force && !confirmDiscardIfDirty("닫기")) return;
    drawerRequestSeq++;
    drawerMutationSeq++;
    state.currentDrawerStoreId = null;
    state.currentDrawerData = null;
    state.drawerInitialForm = null;
    state.drawerPreviewPending = false;
    state.drawerGeocodeRunning = false;
    state.drawerMutating = false;
    state.drawerListIds = [];
    state.drawerListIndex = -1;
    syncSelectedTableRow(null);
    updateDrawerNavUi();
    const drawer = document.getElementById("store-drawer");
    const backdrop = document.getElementById("drawer-backdrop");
    drawer.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    backdrop.classList.remove("open");
    backdrop.setAttribute("aria-hidden", "true");
  }

  // ------------------------------------------------------------------
  // 탭 전환 & 이벤트 바인딩
  // ------------------------------------------------------------------
  function switchTab(tabName, options = {}) {
    if (!VALID_TABS.includes(tabName)) tabName = "runs";
    if (tabName !== "logs" && state.logFollow) {
      stopLogFollow();
    }
    state.activeTab = tabName;
    if (options.updateHash !== false) {
      syncUrlHash();
    }
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      const active = btn.getAttribute("data-tab") === tabName;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === `panel-${tabName}`);
    });
    updateFailuresBulkBar();

    if (tabName === "runs") loadRuns();
    else if (tabName === "stores") loadStores();
    else if (tabName === "failures") loadFailures();
    else if (tabName === "logs") loadLogFiles(options.preferredLogFile || null);
  }

  function bindEvents() {
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const targetTab = btn.getAttribute("data-tab");
        // 상단 '3. 지오코딩 실패' 탭을 직접 클릭하면 최신(최종) 회차 기준으로 자동 초기화
        if (targetTab === "failures") {
          state.failuresRunId = "";
          state.failuresPage = 1;
          document.getElementById("failures-filter-run").value = "";
        }
        switchTab(targetTab);
      });
    });

    document.getElementById("kpi-stores-card")?.addEventListener("click", () => {
      document.getElementById("stores-search").value = "";
      document.getElementById("stores-filter-status").value = "active";
      document.getElementById("stores-filter-sigungu").value = "";
      document.getElementById("stores-filter-category").value = "";
      document.getElementById("stores-filter-geocode").value = "";
      state.storesPage = 1;
      switchTab("stores");
    });

    document.getElementById("kpi-manual-badge")?.addEventListener("click", (e) => {
      e.stopPropagation();
      document.getElementById("stores-search").value = "";
      document.getElementById("stores-filter-status").value = "active";
      document.getElementById("stores-filter-sigungu").value = "";
      document.getElementById("stores-filter-category").value = "";
      document.getElementById("stores-filter-geocode").value = "manual";
      state.storesPage = 1;
      switchTab("stores");
    });

    document.getElementById("kpi-geo-card").addEventListener("click", () => {
      state.failuresRunId = "";
      state.failuresReason = "";
      state.failuresPage = 1;
      document.getElementById("failures-filter-run").value = "";
      document.getElementById("failures-filter-reason").value = "";
      switchTab("failures");
    });

    document.getElementById("server-status-pill").addEventListener("click", () => {
      if (state.overview?.serverStatus === "error") {
        const appName = state.overview?.buildMeta?.appName || "jeonnam-edumap-server";
        switchTab("logs", { preferredLogFile: `${appName}.error.log` });
      } else {
        switchTab("runs");
      }
    });

    document.getElementById("btn-refresh-all").addEventListener("click", () => {
      refreshDashboard({ manual: true }).catch(() => {});
    });

    // 자동 갱신 주기 드롭다운 메뉴
    const autoRefreshBtn = document.getElementById("auto-refresh-menu-btn");
    const autoRefreshMenu = document.getElementById("auto-refresh-menu");
    const refreshSplitGroup = document.getElementById("refresh-split-group");
    if (autoRefreshBtn && autoRefreshMenu) {
      autoRefreshBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleDropdownMenu(autoRefreshMenu, autoRefreshBtn, "autoRefresh");
        if (refreshSplitGroup) {
          refreshSplitGroup.classList.toggle("is-menu-open", !autoRefreshMenu.classList.contains("hidden"));
        }
      });
      autoRefreshMenu.querySelectorAll(".auto-refresh-option").forEach((opt) => {
        opt.addEventListener("click", () => {
          startAutoRefresh(opt.dataset.autoRefreshSec);
          closeAutoRefreshMenu();
          const sec = state.autoRefreshSec;
          showToast(sec > 0 ? `대시보드를 ${sec >= 60 ? `${sec / 60}분` : `${sec}초`}마다 자동 새로고침합니다.` : "자동 새로고침을 껐습니다.");
        });
      });
      document.querySelectorAll(".mobile-auto-refresh-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          startAutoRefresh(btn.dataset.autoRefreshSec);
          const sec = state.autoRefreshSec;
          showToast(sec > 0 ? `대시보드를 ${sec >= 60 ? `${sec / 60}분` : `${sec}초`}마다 자동 새로고침합니다.` : "자동 새로고침을 껐습니다.");
        });
      });
      const handleOutsideAutoRefresh = (e) => {
        if (!e.target.closest(".auto-refresh-menu-wrap")) {
          closeAutoRefreshMenu();
        }
      };
      document.addEventListener("click", handleOutsideAutoRefresh);
      document.addEventListener("pointerdown", handleOutsideAutoRefresh);
    }
    if (refreshSplitGroup) {
      refreshSplitGroup.addEventListener("mouseenter", updateAutoRefreshCountdownTooltip);
    }

    // 설정 드롭다운 메뉴
    const settingsBtn = document.getElementById("settings-menu-btn");
    const settingsMenu = document.getElementById("settings-menu");
    if (settingsBtn && settingsMenu) {
      settingsBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleDropdownMenu(settingsMenu, settingsBtn, "settings");
      });
      const handleOutsideSettings = (e) => {
        if (!e.target.closest(".settings-menu-wrap")) {
          closeSettingsMenu();
        }
      };
      document.addEventListener("click", handleOutsideSettings);
      document.addEventListener("pointerdown", handleOutsideSettings);
    }

    document.getElementById("btn-theme-toggle").addEventListener("click", () => {
      closeSettingsMenu();
      const cur = document.documentElement.getAttribute("data-theme") || "dark";
      applyTheme(cur === "light" ? "dark" : "light");
    });

    document.getElementById("btn-shortcut-help")?.addEventListener("click", () => {
      closeSettingsMenu();
      openShortcutModal(settingsBtn);
    });

    document.getElementById("menu-refresh-btn")?.addEventListener("click", () => {
      closeSettingsMenu();
      refreshDashboard({ manual: true }).catch(() => {});
    });

    document.getElementById("menu-logout-btn")?.addEventListener("click", () => {
      closeSettingsMenu();
      document.getElementById("btn-logout")?.click();
    });

    // 단축키 안내 모달 닫기 버튼 & 배경 클릭 닫기
    const shortcutModal = document.getElementById("shortcut-modal");
    document.querySelectorAll('[data-close-modal="shortcut-modal"]').forEach((btn) => {
      btn.addEventListener("click", closeShortcutModal);
    });
    if (shortcutModal) {
      let backdropDown = false;
      shortcutModal.addEventListener("pointerdown", (e) => {
        backdropDown = e.target === shortcutModal;
      });
      shortcutModal.addEventListener("click", (e) => {
        if (backdropDown && e.target === shortcutModal) {
          closeShortcutModal();
        }
        backdropDown = false;
      });
    }

    // 탭 복귀 시 자동 갱신 주기가 경과했으면 즉시 동기화
    document.addEventListener("visibilitychange", () => {
      if (
        state.autoRefreshSec > 0 &&
        canRunAutoRefresh() &&
        state.lastLoadedAt > 0 &&
        Date.now() - state.lastLoadedAt >= state.autoRefreshSec * 1000
      ) {
        state.nextAutoRefreshAt = Date.now() + state.autoRefreshSec * 1000;
        updateAutoRefreshCountdownTooltip();
        refreshDashboard({ manual: false }).catch(() => {});
      }
    });

    // WAI-ARIA tablist 좌/우 화살표 키보드 내비게이션
    document.querySelectorAll('[role="tablist"]').forEach((tablist) => {
      tablist.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
        const tabs = Array.from(tablist.querySelectorAll('[role="tab"]:not([disabled])'));
        if (tabs.length < 2) return;
        const curIdx = tabs.indexOf(document.activeElement);
        if (curIdx === -1) return;
        e.preventDefault();
        const nextIdx = e.key === "ArrowRight" ? (curIdx + 1) % tabs.length : (curIdx - 1 + tabs.length) % tabs.length;
        tabs[nextIdx].focus();
        tabs[nextIdx].click();
      });
    });

    document.getElementById("btn-trigger-sync").addEventListener("click", async () => {
      const btn = document.getElementById("btn-trigger-sync");
      if (btn.disabled) return;
      if (!window.confirm("지금 즉시 전체 데이터 수집을 백그라운드로 실행하시겠습니까?")) return;
      btn.disabled = true;
      try {
        const resp = await apiFetch("/api/sync/trigger", { method: "POST" });
        const data = await resp.json().catch(() => ({}));
        if (resp.ok) {
          state.wasSyncInProgress = true;
          showToast(data.message || "즉시 수집을 시작했습니다.");
          await loadOverview();
        } else {
          showToast(data.message || "수집 실행 요청에 실패했습니다.", true);
          btn.disabled = false;
        }
      } catch (err) {
        if (!err || err.message !== "unauthorized") {
          showToast("수집 실행 요청 중 통신 오류가 발생했습니다.", true);
        }
        btn.disabled = false;
      }
    });

    // 알림 테스트 발송
    document.getElementById("btn-test-notify")?.addEventListener("click", async () => {
      const btn = document.getElementById("btn-test-notify");
      const labelEl = document.getElementById("test-notify-label");
      if (btn.disabled) return;
      if (!window.confirm("텔레그램(notify-server)으로 테스트 알림을 발송하시겠습니까?")) return;
      btn.disabled = true;
      const origText = labelEl ? labelEl.textContent : btn.textContent;
      if (labelEl) labelEl.textContent = "발송 중...";
      else btn.textContent = "발송 중...";
      try {
        const res = await apiJson("/api/notify/test", { method: "POST" });
        showToast(res.message || "테스트 알림을 발송했습니다.");
      } catch (err) {
        if (err && err.message === "unauthorized") return;
        showToast(err?.message || "테스트 알림 발송에 실패했습니다.", true);
      } finally {
        if (labelEl) labelEl.textContent = origText;
        else btn.textContent = origText;
        btn.disabled = !state.overview?.canTestNotify;
      }
    });

    // 분포 현황 토글 & 모드 전환
    const toggleDist = () => {
      state.distExpanded = !state.distExpanded;
      try {
        localStorage.setItem(DIST_EXPANDED_STORAGE_KEY, state.distExpanded ? "1" : "0");
      } catch (_e) {}
      applyDistExpandUi();
    };
    const distToggleEl = document.getElementById("btn-toggle-distribution");
    distToggleEl?.addEventListener("click", toggleDist);
    distToggleEl?.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggleDist();
      }
    });
    document.querySelectorAll("#dist-mode-switch .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#dist-mode-switch .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.distMode = btn.getAttribute("data-dist-mode") || "sigungu";
        if (!state.distExpanded) {
          state.distExpanded = true;
          try {
            localStorage.setItem(DIST_EXPANDED_STORAGE_KEY, "1");
          } catch (_e) {}
        }
        renderDistribution();
      });
    });

    document.getElementById("btn-logout").addEventListener("click", async () => {
      stopLogFollow();
      stopAutoRefresh();
      clearTimeout(state.pollTimer);
      try {
        const resp = await apiFetch("/api/auth/logout", { method: "POST" });
        if (resp.ok) {
          window.location.href = "/login";
        } else {
          showToast("로그아웃 처리에 실패했습니다. 잠시 후 다시 시도하세요.", true);
          await loadOverview();
        }
      } catch (err) {
        if (err && err.message === "unauthorized") return;
        showToast("로그아웃 요청 중 통신 오류가 발생했습니다.", true);
      }
    });

    // URL 해시 변경 감지 (새로고침 및 직접 해시/쿼리 이동 동기화)
    window.addEventListener("hashchange", () => {
      const { tab: nextTab, params } = parseHashRoute();
      if (nextTab) {
        applyHashParamsToState(nextTab, params);
        switchTab(nextTab, { updateHash: false });
      }
    });

    // 화면 1 좌측 상태 필터
    document.querySelectorAll("#runs-status-filter .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#runs-status-filter .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.runsStatus = btn.getAttribute("data-status") || "";
        state.runsPage = 1;
        state.selectedRunId = null;
        loadRuns();
      });
    });

    // 화면 1 필터
    document.querySelectorAll("#run-change-filter .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#run-change-filter .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.runChangeType = btn.getAttribute("data-type") || "";
        state.runChangesPage = 1;
        loadSelectedRunChanges();
      });
    });
    document.getElementById("run-changes-search").addEventListener(
      "input",
      debounce((e) => {
        state.runChangeSearch = e.target.value.trim();
        state.runChangesPage = 1;
        loadSelectedRunChanges();
      }, 280)
    );

    // 화면 2 필터 & 정렬 & CSV 다운로드
    const storesSearchEl = document.getElementById("stores-search");
    let lastStoresSearch = storesSearchEl?.value.trim() || "";
    const reloadStores = () => {
      lastStoresSearch = storesSearchEl?.value.trim() || "";
      state.storesPage = 1;
      loadStores();
    };
    const debouncedReloadStores = debounce(reloadStores, 280);
    storesSearchEl.addEventListener("input", () => {
      updateResetButtonState("stores");
      debouncedReloadStores();
    });
    storesSearchEl.addEventListener("change", () => {
      updateResetButtonState("stores");
      if (storesSearchEl.value.trim() !== lastStoresSearch) {
        reloadStores();
      }
    });
    [
      "stores-filter-status",
      "stores-filter-sigungu",
      "stores-filter-category",
      "stores-filter-geocode",
      "stores-sort",
    ].forEach((id) => document.getElementById(id)?.addEventListener("change", reloadStores));
    document.getElementById("stores-filter-reset").addEventListener("click", () => {
      document.getElementById("stores-search").value = "";
      document.getElementById("stores-filter-status").value = "";
      document.getElementById("stores-filter-sigungu").value = "";
      document.getElementById("stores-filter-category").value = "";
      document.getElementById("stores-filter-geocode").value = "";
      const sortEl = document.getElementById("stores-sort");
      if (sortEl) sortEl.value = "recent";
      reloadStores();
    });
    document.getElementById("btn-export-stores-csv")?.addEventListener("click", () => {
      const qs = buildStoreQueryParams(false);
      downloadWithAuth(`/api/stores/export.csv?${qs.toString()}`, "edumap_stores.csv");
    });

    // 화면 3 필터 & CSV 다운로드
    const reloadFailures = () => {
      state.failuresRunId = document.getElementById("failures-filter-run").value;
      state.failuresReason = document.getElementById("failures-filter-reason").value;
      state.failuresSigungu = document.getElementById("failures-filter-sigungu").value;
      state.failuresSearch = document.getElementById("failures-search").value.trim();
      const exChk = document.getElementById("failures-exclude-online");
      if (state.failuresReason === REASON_ONLINE_URL && exChk) {
        exChk.checked = false;
      }
      state.failuresExcludeOnline = Boolean(exChk?.checked);
      state.failuresPage = 1;
      loadFailures();
    };
    ["failures-filter-run", "failures-filter-reason", "failures-filter-sigungu"].forEach((id) =>
      document.getElementById(id).addEventListener("change", reloadFailures)
    );
    document.getElementById("failures-exclude-online")?.addEventListener("change", () => {
      const exChk = document.getElementById("failures-exclude-online");
      if (exChk?.checked && document.getElementById("failures-filter-reason").value === REASON_ONLINE_URL) {
        document.getElementById("failures-filter-reason").value = "";
      }
      reloadFailures();
    });
    const debouncedReloadFailures = debounce(reloadFailures, 280);
    const failuresSearchEl = document.getElementById("failures-search");
    failuresSearchEl.addEventListener("input", () => {
      updateResetButtonState("failures");
      debouncedReloadFailures();
    });
    failuresSearchEl.addEventListener("change", () => {
      updateResetButtonState("failures");
      if (failuresSearchEl.value.trim() !== state.failuresSearch) {
        reloadFailures();
      }
    });
    document.getElementById("failures-filter-reset").addEventListener("click", () => {
      document.getElementById("failures-filter-run").value = "";
      document.getElementById("failures-filter-reason").value = "";
      document.getElementById("failures-filter-sigungu").value = "";
      document.getElementById("failures-search").value = "";
      const exChk = document.getElementById("failures-exclude-online");
      if (exChk) exChk.checked = false;
      reloadFailures();
    });
    document.getElementById("btn-failures-latest").addEventListener("click", () => {
      state.failuresRunId = "";
      state.failuresPage = 1;
      document.getElementById("failures-filter-run").value = "";
      loadFailures();
    });
    document.getElementById("btn-export-failures-csv").addEventListener("click", () => {
      const qs = buildFailureQueryParams(false);
      downloadWithAuth(`/api/geocode-failures/export.csv?${qs.toString()}`, "geocode_failures.csv");
    });
    const handleFailuresSelectAllChange = (e) => {
      if (state.failuresBulkRunning || state.failuresViewingPastRun) return;
      const checked = Boolean(e.target?.checked);
      document.querySelectorAll(".failure-row-check").forEach((chk) => {
        if (chk.disabled) return;
        chk.checked = checked;
        const sid = chk.getAttribute("data-store-id");
        if (!sid) return;
        if (checked) state.selectedFailureIds.add(sid);
        else state.selectedFailureIds.delete(sid);
      });
      updateFailuresBulkBar();
    };
    document.getElementById("failures-select-all")?.addEventListener("change", handleFailuresSelectAllChange);
    document.getElementById("failures-bulk-select-all")?.addEventListener("change", handleFailuresSelectAllChange);
    document.getElementById("btn-failures-bulk-trim")?.addEventListener("click", () => {
      if (state.failuresBulkRunning || state.failuresViewingPastRun) return;
      const keepIds = new Set(Array.from(state.selectedFailureIds).slice(0, 50));
      state.selectedFailureIds = keepIds;
      document.querySelectorAll(".failure-row-check").forEach((chk) => {
        const sid = chk.getAttribute("data-store-id");
        chk.checked = Boolean(sid && keepIds.has(sid));
      });
      updateFailuresBulkBar();
      showToast("상위 50건만 선택했습니다.");
    });
    document.getElementById("btn-failures-bulk-clear")?.addEventListener("click", () => {
      if (state.failuresBulkRunning) return;
      state.selectedFailureIds.clear();
      document.querySelectorAll(".failure-row-check").forEach((chk) => {
        chk.checked = false;
      });
      updateFailuresBulkBar();
    });
    document.getElementById("btn-failures-bulk-retry")?.addEventListener("click", () => {
      runFailuresBatchRetry(Array.from(state.selectedFailureIds));
    });

    // 화면 4 로그 뷰어
    document.getElementById("btn-reload-log-files").addEventListener("click", () => loadLogFiles(state.selectedLogFile));
    document.getElementById("btn-reload-log-content").addEventListener("click", () => loadLogContent());
    document.getElementById("log-lines-select").addEventListener("change", () => loadLogContent());
    document.getElementById("log-search").addEventListener("input", debounce(() => loadLogContent(), 280));
    document.querySelectorAll("#log-level-filter .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#log-level-filter .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.logLevel = btn.getAttribute("data-level") || "all";
        loadLogContent();
      });
    });
    document.getElementById("btn-log-follow")?.addEventListener("click", () => {
      if (state.logFollow) {
        stopLogFollow();
        showToast("로그 실시간 추적을 중지했습니다.");
      } else {
        startLogFollow();
        loadLogContent({ silent: true });
        showToast("로그 실시간 추적을 시작했습니다 (3초 간격).");
      }
    });
    document.getElementById("btn-log-wrap")?.addEventListener("click", () => {
      state.logWrap = !state.logWrap;
      try {
        localStorage.setItem(LOG_WRAP_KEY, state.logWrap ? "1" : "0");
      } catch (_e) {}
      applyLogWrapUi();
    });
    document.getElementById("btn-copy-log")?.addEventListener("click", async () => {
      if (!state.lastLogLines.length) return;
      const ok = await copyText(state.lastLogLines.join("\n"));
      showToast(ok ? `표시된 로그 ${fmtNum(state.lastLogLines.length)}줄을 클립보드에 복사했습니다.` : "복사에 실패했습니다.", !ok);
    });
    document.getElementById("btn-download-log").addEventListener("click", () => {
      if (!state.selectedLogFile) return;
      downloadWithAuth(
        `/api/logs/download?file=${encodeURIComponent(state.selectedLogFile)}`,
        state.selectedLogFile
      );
    });

    // 페이지당 출력 개수 상단 드롭다운 연동 (3개 목록 공통 동기화 + 모든 탭 페이지 초기화)
    document.querySelectorAll("select[data-page-size-select]").forEach((sel) => {
      sel.addEventListener("change", () => {
        const nextSize = Number(sel.value);
        if (!PAGE_SIZE_OPTIONS.includes(nextSize)) return;
        state.pageSize = nextSize;
        try {
          localStorage.setItem(PAGE_SIZE_STORAGE_KEY, String(nextSize));
        } catch (_e) {}
        syncPageSizeSelects();
        state.runChangesPage = 1;
        state.storesPage = 1;
        state.failuresPage = 1;
        const target = sel.getAttribute("data-page-size-select");
        if (target === "runs") {
          loadSelectedRunChanges();
        } else if (target === "stores") {
          loadStores();
        } else if (target === "failures") {
          loadFailures();
        }
      });
    });

    // 드로어 연속 탐색 & 닫기 & 저장 후 자동 다음
    const autoNextChk = document.getElementById("drawer-auto-next");
    if (autoNextChk) {
      autoNextChk.checked = state.drawerAutoNext;
      autoNextChk.addEventListener("change", () => {
        state.drawerAutoNext = Boolean(autoNextChk.checked);
        try {
          localStorage.setItem(DRAWER_AUTO_NEXT_KEY, state.drawerAutoNext ? "1" : "0");
        } catch (_e) {}
      });
    }
    document.getElementById("drawer-prev")?.addEventListener("click", () => navigateDrawer(-1));
    document.getElementById("drawer-next")?.addEventListener("click", () => navigateDrawer(1));
    document.getElementById("drawer-close").addEventListener("click", () => closeStoreDrawer());
    document.getElementById("drawer-backdrop").addEventListener("click", () => closeStoreDrawer());

    // 맨 위로 플로팅 버튼
    const scrollTopBtn = document.getElementById("btn-scroll-top");
    if (scrollTopBtn) {
      window.addEventListener(
        "scroll",
        () => {
          scrollTopBtn.classList.toggle("hidden", window.scrollY < 400);
        },
        { passive: true }
      );
      scrollTopBtn.addEventListener("click", () => {
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    }

    // 전역 키보드 단축키 (?, /, r, 1~4, d, t, Alt+←/→, Esc, 모달 Tab 트랩)
    document.addEventListener("keydown", (e) => {
      const modalOpen = isShortcutModalOpen();
      if (modalOpen && e.key === "Tab") {
        const modal = document.getElementById("shortcut-modal");
        const focusables = Array.from(
          modal.querySelectorAll('button:not([disabled]):not(.hidden), a[href], [tabindex]:not([tabindex="-1"]):not([disabled])')
        ).filter((el) => el.offsetParent !== null);
        if (focusables.length > 0) {
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (!modal.contains(document.activeElement)) {
            e.preventDefault();
            first.focus();
          } else if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
          } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
        return;
      }

      if (isImeComposing(e)) return;

      if (e.key === "Escape") {
        if (modalOpen) {
          closeShortcutModal();
          return;
        }
        const autoMenuEl = document.getElementById("auto-refresh-menu");
        if (autoMenuEl && !autoMenuEl.classList.contains("hidden")) {
          closeAutoRefreshMenu();
          document.getElementById("auto-refresh-menu-btn")?.focus();
          return;
        }
        const settingsMenuEl = document.getElementById("settings-menu");
        if (settingsMenuEl && !settingsMenuEl.classList.contains("hidden")) {
          closeSettingsMenu();
          document.getElementById("settings-menu-btn")?.focus();
          return;
        }
        if (state.currentDrawerStoreId) {
          closeStoreDrawer();
          return;
        }
        const activeEl = document.activeElement;
        if (activeEl && activeEl.tagName === "INPUT" && activeEl.type === "search") {
          activeEl.blur();
          return;
        }
        if (
          state.activeTab === "failures" &&
          state.selectedFailureIds.size > 0 &&
          !state.failuresBulkRunning
        ) {
          state.selectedFailureIds.clear();
          document.querySelectorAll(".failure-row-check").forEach((chk) => {
            chk.checked = false;
          });
          updateFailuresBulkBar();
        }
        return;
      }

      if (modalOpen) {
        if (e.key === "?" && !e.ctrlKey && !e.metaKey && !e.altKey) {
          e.preventDefault();
          closeShortcutModal();
        }
        return;
      }

      if (state.currentDrawerStoreId && e.altKey && !e.ctrlKey && !e.metaKey) {
        if (e.key === "ArrowLeft") {
          e.preventDefault();
          navigateDrawer(-1);
          return;
        }
        if (e.key === "ArrowRight") {
          e.preventDefault();
          navigateDrawer(1);
          return;
        }
      }

      const tag = (document.activeElement?.tagName || "").toUpperCase();
      const isEditable =
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        tag === "SELECT" ||
        Boolean(document.activeElement?.isContentEditable);
      if (isEditable || e.ctrlKey || e.metaKey || e.altKey) return;

      if (e.key === "?") {
        e.preventDefault();
        openShortcutModal();
        return;
      }

      if (state.currentDrawerStoreId) return;

      if (e.key === "/") {
        const searchIdMap = {
          runs: "run-changes-search",
          stores: "stores-search",
          failures: "failures-search",
          logs: "log-search",
        };
        const targetInput = document.getElementById(searchIdMap[state.activeTab] || "");
        if (targetInput) {
          e.preventDefault();
          targetInput.focus();
          targetInput.select();
        }
        return;
      }

      const lowerKey = e.key.toLowerCase();
      if (!e.repeat && !e.shiftKey && (lowerKey === "r" || e.code === "KeyR")) {
        e.preventDefault();
        refreshDashboard({ manual: true }).catch(() => {});
        return;
      }

      if (!e.repeat && !e.shiftKey && (lowerKey === "d" || e.code === "KeyD")) {
        e.preventDefault();
        document.getElementById("btn-toggle-distribution")?.click();
        return;
      }

      if (!e.repeat && !e.shiftKey && (lowerKey === "t" || e.code === "KeyT")) {
        e.preventDefault();
        const cur = document.documentElement.getAttribute("data-theme") || "dark";
        const next = cur === "light" ? "dark" : "light";
        applyTheme(next);
        showToast(next === "light" ? "라이트 모드로 전환했습니다." : "다크 모드로 전환했습니다.");
        return;
      }

      if (!e.repeat && !e.shiftKey && ["1", "2", "3", "4"].includes(e.key)) {
        const tabIdx = Number(e.key) - 1;
        const targetTab = VALID_TABS[tabIdx];
        if (targetTab && targetTab !== state.activeTab) {
          e.preventDefault();
          document.querySelector(`.tab-btn[data-tab="${targetTab}"]`)?.click();
        }
      }
    });
  }

  function applyLogWrapUi() {
    const box = document.getElementById("log-content-box");
    const btn = document.getElementById("btn-log-wrap");
    const label = document.getElementById("log-wrap-label");
    if (box) box.classList.toggle("nowrap", !state.logWrap);
    if (btn) {
      btn.setAttribute("aria-pressed", state.logWrap ? "true" : "false");
      btn.classList.toggle("btn-toggle-active", state.logWrap);
      btn.title = state.logWrap
        ? "현재 자동 줄바꿈 켜짐 (클릭하여 끄기)"
        : "현재 자동 줄바꿈 꺼짐 (클릭하여 켜기)";
      const nextText = state.logWrap ? "줄바꿈: 켜짐" : "줄바꿈: 꺼짐";
      if (label) label.textContent = nextText;
      else btn.textContent = nextText;
    }
  }

  // 초기화
  async function init() {
    applyTheme(document.documentElement.getAttribute("data-theme") || "dark");
    startAutoRefresh(state.autoRefreshSec);
    syncPageSizeSelects();
    applyDistExpandUi();
    applyLogWrapUi();
    updateResetButtonState("stores");
    updateResetButtonState("failures");
    bindEvents();
    try {
      await loadOverview();
      loadFailureRunOptions().catch(() => {});
      const { tab: hashTab, params } = parseHashRoute();
      const initialTab = hashTab || "runs";
      if (hashTab) {
        if (!filtersPopulated && (initialTab === "stores" || initialTab === "failures")) {
          pendingHashFilter = { tab: initialTab, params };
        }
        applyHashParamsToState(initialTab, params);
      }
      switchTab(initialTab, { updateHash: filtersPopulated || initialTab === "runs" || initialTab === "logs" });
    } catch (_err) {
      // 401은 apiFetch에서 /login 이동 처리됨
    }
  }

  init();
})();
