/* Native, offline state helpers shared by quarter and Archive views. */
(() => {
  "use strict";

  const colors = window.matchMedia("(prefers-color-scheme: dark)");
  const themeKey = "bsb-theme";
  const choices = document.querySelectorAll("[data-theme-choice]");
  function renderTheme(preference) {
    const dark = preference === "dark" || (preference === "system" && colors.matches);
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    document.documentElement.dataset.preference = preference;
    document.querySelector('meta[name="theme-color"]').content = dark ? "#10121b" : "#f8f9fc";
    for (const option of choices) {
      option.setAttribute("aria-pressed", String(option.dataset.themeChoice === preference));
    }
  }
  function readTheme() {
    let choice;
    try { choice = localStorage.getItem(themeKey); } catch { /* Storage is optional. */ }
    return choice === "light" || choice === "dark" ? choice : "system";
  }
  renderTheme(readTheme());
  colors.addEventListener("change", () => {
    if (document.documentElement.dataset.preference === "system") renderTheme("system");
  });
  window.addEventListener("storage", (event) => {
    if (!event.key || event.key === themeKey) renderTheme(readTheme());
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) renderTheme(readTheme());
  });
  for (const option of choices) {
    option.addEventListener("click", () => {
      const next = option.dataset.themeChoice;
      renderTheme(next);
      try { localStorage.setItem(themeKey, next); } catch { /* Retain this page's choice. */ }
    });
  }

  const PAGE_SIZE_KEY = "bsb-archive-page-size";
  const VIEW_MODE_KEY = "bsb-browse-view-mode";
  const PAGE_SIZES = Object.freeze([10, 20, 50]);
  const DEFAULT_PAGE_SIZE = 20;
  const VIEW_MODES = Object.freeze(["grid", "list"]);
  const SORTS = Object.freeze({
    "score-desc": "评分：高到低",
    "score-asc": "评分：低到高",
    "rating-count-desc": "评分人数：多到少",
    "rating-count-asc": "评分人数：少到多",
  });
  function normalize(value) {
    return String(value ?? "")
      .normalize("NFKC")
      .trim()
      .toLocaleLowerCase();
  }

  const escapeHtml = (value) => String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");

  function seasonLabel(quarter) {
    const key = String(quarter || "");
    const season = { "01": "冬", "04": "春", "07": "夏", "10": "秋" }[key.slice(-2)];
    return season ? `${key.slice(0, 4)} ${season}季` : key;
  }

  function formatRating(value) {
    if (value === null || value === undefined || value === "") return "—";
    const number = Number(value);
    return Number.isFinite(number) ? number.toFixed(1) : "—";
  }

  function hasEpisodeCount(value) {
    return typeof value === "number" && Number.isInteger(value) && value > 0;
  }

  function readPageSize(storage) {
    try {
      const value = Number((storage ?? window.localStorage).getItem(PAGE_SIZE_KEY));
      return PAGE_SIZES.includes(value) ? value : DEFAULT_PAGE_SIZE;
    } catch {
      return DEFAULT_PAGE_SIZE;
    }
  }

  function writePageSize(value, storage) {
    const size = PAGE_SIZES.includes(Number(value)) ? Number(value) : DEFAULT_PAGE_SIZE;
    try {
      (storage ?? window.localStorage).setItem(PAGE_SIZE_KEY, String(size));
    } catch {
      // Private browsing can reject localStorage; the in-memory state still works.
    }
    return size;
  }

  function readViewMode(storage) {
    try {
      const value = (storage ?? window.localStorage).getItem(VIEW_MODE_KEY);
      return VIEW_MODES.includes(value) ? value : "grid";
    } catch {
      return "grid";
    }
  }

  function writeViewMode(value, storage) {
    const mode = VIEW_MODES.includes(value) ? value : "grid";
    try {
      (storage ?? window.localStorage).setItem(VIEW_MODE_KEY, mode);
    } catch {
      // Private browsing can reject localStorage; the in-memory state still works.
    }
    return mode;
  }

  function createState(overrides = {}) {
    const state = {
      media: "tv",
      scope: { kind: "quarter", value: "" },
      query: "",
      filterOptionQuery: "",
      filters: { sources: [], tags: [], sections: [] },
      filterDraft: null,
      sort: "score-desc",
      page: 1,
      pageSize: readPageSize(),
      viewMode: readViewMode(),
      selectedSubjectId: null,
      selectedOccurrence: null,
      workspaceMode: "scope",
      listScrollTop: 0,
      ...overrides,
    };
    state.filters = {
      sources: [],
      tags: [],
      sections: [],
      ...(overrides.filters || {}),
    };
    state.pageSize = PAGE_SIZES.includes(Number(state.pageSize))
      ? Number(state.pageSize)
      : DEFAULT_PAGE_SIZE;
    state.sort = SORTS[state.sort] ? state.sort : "score-desc";
    state.media = state.media === "movie" ? "movie" : "tv";
    state.viewMode = VIEW_MODES.includes(state.viewMode) ? state.viewMode : "grid";
    return state;
  }

  function recordKey(record) {
    return [record.id ?? record.subject_id, record.quarter || "", record.appearance || record.appearance_kind || ""]
      .join("@");
  }

  function asRecord(value) {
    const record = { ...value };
    record.id = Number(record.id ?? record.subject_id);
    record.subject_id = record.id;
    record.media = String(record.media ?? record.media_format ?? "TV").toUpperCase();
    record.appearance = String(record.appearance ?? record.appearance_kind ?? "premiere");
    record.aliases = Array.isArray(record.aliases) ? record.aliases : [];
    record.allowed_tags = Array.isArray(record.allowed_tags) ? record.allowed_tags : [];
    record.search = normalize([
      record.preferred_title,
      record.original_title,
      ...record.aliases,
      record.id,
    ].join(" "));
    record.key = record.key || recordKey(record);
    return record;
  }

  function recordsFromQuarter(payload) {
    if (!payload || typeof payload !== "object") return [];
    const records = [];
    for (const [media, groups] of [["TV", payload.tv], ["MOVIE", payload.movie]]) {
      if (!groups || typeof groups !== "object") continue;
      for (const [appearance, values] of Object.entries(groups)) {
        if (!Array.isArray(values)) continue;
        for (const value of values) {
          records.push(asRecord({ ...value, id: value.subject_id, media, appearance, quarter: payload.quarter }));
        }
      }
    }
    return records;
  }

  // The start page and the archive only use quarters listed by this site.
  async function fetchArchiveIndex(url) {
    const response = await fetch(url, { credentials: "same-origin" });
    if (!response.ok) throw new Error("archive index unavailable");
    const value = await response.json();
    const { years, quarters, latest_quarter: latest } = value;
    const labels = new Set();
    const listedYears = new Set();
    if (!Array.isArray(quarters) || !Array.isArray(years)) throw new Error("invalid archive index");
    for (const item of quarters) {
      const label = item?.quarter;
      if (typeof label !== "string" || !/^\d{4}-(01|04|07|10)$/.test(label)
        || item.year !== Number(label.slice(0, 4)) || labels.has(label)) {
        throw new Error("invalid quarter entry");
      }
      labels.add(label);
      listedYears.add(item.year);
    }
    if (years.length !== listedYears.size || new Set(years).size !== years.length
      || !years.every((year) => listedYears.has(year))
      || (labels.size ? !labels.has(latest) : latest !== null)) {
      throw new Error("inconsistent archive index");
    }
    return value;
  }

  function recordsFromCatalog(payload) {
    if (!payload || !Array.isArray(payload.records)) return [];
    return payload.records.map((value) => asRecord(value));
  }

  function matchesFilters(record, filters) {
    const sources = filters.sources || [];
    const tags = filters.tags || [];
    const sections = filters.sections || [];
    if (sources.length && !sources.includes(record.source)) return false;
    if (tags.length && !tags.some((tag) => record.allowed_tags.includes(tag))) return false;
    if (sections.length && !sections.includes(record.appearance)) return false;
    return true;
  }

  function compareNullable(a, b, direction = 1) {
    const aMissing = a === null || a === undefined;
    const bMissing = b === null || b === undefined;
    if (aMissing || bMissing) {
      if (aMissing && bMissing) return 0;
      return aMissing ? 1 : -1;
    }
    if (a < b) return -1 * direction;
    if (a > b) return 1 * direction;
    return 0;
  }

  function compareRecords(left, right, sort) {
    const scoreDirection = sort === "score-asc" ? 1 : -1;
    if (sort === "score-desc" || sort === "score-asc") {
      const score = compareNullable(left.score ?? left.rating_score, right.score ?? right.rating_score, scoreDirection);
      if (score) return score;
    } else {
      const countDirection = sort === "rating-count-asc" ? 1 : -1;
      const count = compareNullable(left.rating_count, right.rating_count, countDirection);
      if (count) return count;
    }
    const ratingCount = compareNullable(left.rating_count, right.rating_count, -1);
    if (ratingCount) return ratingCount;
    const air = compareNullable(left.air_date, right.air_date, 1);
    if (air) return air;
    const id = Number(left.id) - Number(right.id);
    if (id) return id;
    return String(left.key).localeCompare(String(right.key));
  }

  function applyPipeline(records, state) {
    const media = state.media === "movie" ? "MOVIE" : "TV";
    let visible = records.filter((record) => record.media === media);
    const query = normalize(state.query);
    if (query) visible = visible.filter((record) => record.search.includes(query));
    visible = visible.filter((record) => matchesFilters(record, state.filters));
    visible = visible.map((record, index) => ({ record, index }));
    visible.sort((a, b) => compareRecords(a.record, b.record, state.sort) || a.index - b.index);
    const ordered = visible.map((item) => item.record);
    const pageCount = Math.max(1, Math.ceil(ordered.length / state.pageSize));
    const page = Math.min(Math.max(1, Number(state.page) || 1), pageCount);
    const start = (page - 1) * state.pageSize;
    return {
      all: ordered,
      pageRecords: ordered.slice(start, start + state.pageSize),
      page,
      pageCount,
      total: ordered.length,
    };
  }

  function reconcileChildren(parent, desiredNodes) {
    if (!parent) return;
    let index = 0;
    for (const node of desiredNodes) {
      const current = parent.children[index] || null;
      if (current !== node) parent.insertBefore(node, current);
      index += 1;
    }
    while (parent.children.length > desiredNodes.length) {
      parent.lastElementChild.remove();
    }
  }

  function safeViewport() {
    const style = getComputedStyle(document.documentElement);
    const inset = (edge) => Math.max(8, parseFloat(style.getPropertyValue(`--safe-area-${edge}`)) || 0);
    return {
      top: inset("top"), right: window.innerWidth - inset("right"),
      bottom: window.innerHeight - inset("bottom"), left: inset("left"),
    };
  }

  // A late settings section can push an anchor out of sight. Follow only
  // the current action, never an intentional scroll or a later interaction.
  let stopFollowing = null;

  function keepSettingsPosition(anchor, offset, move) {
    stopFollowing?.();
    const fragment = location.hash;
    const listeners = new AbortController();
    const documentTop = () => anchor.getBoundingClientRect().top + scrollY;
    let alignedY, alignedTop;
    const observer = new ResizeObserver(() => {
      if (!anchor.isConnected || location.hash !== fragment) return stop();
      const distance = offset();
      if (Math.abs(distance) > 1) move(distance);
      alignedY = scrollY;
      alignedTop = documentTop();
    });
    function stop() {
      observer.disconnect();
      listeners.abort();
      stopFollowing = null;
    }
    stopFollowing = stop;
    const options = { passive: true, signal: listeners.signal };
    for (const event of ["pointerdown", "touchstart", "wheel", "keydown", "pagehide"]) {
      window.addEventListener(event, stop, options);
    }
    window.addEventListener("hashchange", () => {
      if (location.hash !== fragment) stop();
    }, options);
    window.addEventListener("scroll", () => {
      // Scroll anchoring can fire before ResizeObserver. If the anchor also
      // moved in the document, allow the upcoming layout pass to finish.
      if (alignedY !== undefined && scrollY !== alignedY
          && Math.abs(documentTop() - alignedTop) <= 1 && Math.abs(offset()) > 1) stop();
    }, options);
    observer.observe(anchor);
    observer.observe(anchor.closest("[data-pwa-settings]"));
  }

  function anchorPopover(popover, anchor, close, {
    matchWidth = false, alignStart = false, gap = 6, onPlace, observe = [],
  } = {}) {
    function place(event) {
      const rect = anchor.getBoundingClientRect();
      const bounds = safeViewport();
      if (rect.bottom <= bounds.top || rect.top >= bounds.bottom || !rect.width) {
        close(popover.contains(document.activeElement));
        return false;
      }
      const above = rect.top - gap - bounds.top;
      const below = bounds.bottom - gap - rect.bottom;
      const available = bounds.right - bounds.left;
      if (matchWidth) popover.style.width = `${Math.min(available, rect.width)}px`;
      popover.style.setProperty("--popover-width", `${available}px`);
      const height = popover.scrollHeight + popover.offsetHeight - popover.clientHeight;
      const openBelow = below >= height || below >= above;
      const space = openBelow ? below : above;
      popover.style.maxHeight = `${Math.max(0, Math.floor(space))}px`;
      const width = popover.offsetWidth;
      const aligned = alignStart ? rect.left : rect.right - width;
      const left = Math.max(bounds.left, Math.min(aligned, bounds.right - width));
      const top = openBelow ? rect.bottom + gap : rect.top - gap - popover.offsetHeight;
      popover.style.left = `${Math.round(left)}px`;
      popover.style.top = `${Math.round(top)}px`;
      if (event?.type !== "scroll") onPlace?.();
      return true;
    }

    if (!place()) return;
    // Text scaling can resize the panel without moving its anchor. Reposition
    // outside the observer pass since placement also constrains panel height.
    let pending = 0;
    const observer = new ResizeObserver(() => {
      if (!pending) pending = requestAnimationFrame(() => {
        pending = 0;
        place();
      });
    });
    for (const element of [anchor, anchor.parentElement, popover, ...observe]) {
      observer.observe(element);
    }
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, { passive: true });
    return () => {
      observer.disconnect();
      cancelAnimationFrame(pending);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place);
      for (const name of ["left", "top", "width", "max-height", "--popover-width"]) {
        popover.style.removeProperty(name);
      }
    };
  }

  function releaseBrowsePrepaint(root, mode) {
    if (!root) return;
    if (VIEW_MODES.includes(mode)) root.dataset.viewMode = mode;
    document.documentElement.dataset.browseHydrated = "true";
    delete document.documentElement.dataset.browseViewMode;
  }

  function prefersReducedMotion() {
    return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
  }

  const MAX_RESULT_MOTION_NODES = 32;
  const MAX_RESULT_ENTRANCES = 12;
  const resultMotionGroups = new WeakMap();
  const activeResultAnimations = new WeakMap();

  async function browseCoverPath(root, original) {
    const rule = root?.dataset.coverPreviewRule || "";
    const source = /^covers\/([1-9][0-9]*)\.webp\?v=([0-9a-f]{64})$/.exec(original);
    if (!/^[0-9a-f]{64}$/.test(rule) || !source || !window.crypto?.subtle) return original;
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`${rule}\n${source[2]}`));
    const identity = [...new Uint8Array(digest)].map((value) => value.toString(16).padStart(2, "0")).join("");
    return `covers/previews/${identity}.webp`;
  }

  function bindBrowseCover(image, cover) {
    if (!image || !cover) return;
    const fallback = image.dataset.coverFallback;
    let usedFallback = false;
    const failed = () => {
      if (!image.complete || image.naturalWidth > 0) return;
      if (fallback && !usedFallback) {
        usedFallback = true;
        image.src = fallback;
        return;
      }
      image.removeEventListener("error", failed);
      cover.classList.add("subject-row__cover--missing");
      cover.setAttribute("aria-label", "缺少封面");
      cover.innerHTML = "<span>暂无封面</span>";
    };
    image.addEventListener("error", failed);
    if (image.complete && image.naturalWidth === 0) failed();
  }

  function resultHost(root) {
    if (root?.matches?.("[data-archive-app]")) return root;
    return root?.closest?.("[data-archive-app]")
      || document.querySelector("[data-archive-app]");
  }

  function setResultMotionGroups(root, groups) {
    const host = resultHost(root);
    if (!host) return;
    const normalized = (Array.isArray(groups) ? groups : [])
      .map((group) => (Array.isArray(group) ? group : [])
        .filter((node) => node?.matches?.("[data-record-key]")))
      .filter((group) => group.length > 0);
    resultMotionGroups.set(host, normalized);
  }

  function visibleResultNodes(root) {
    if (!root) return [];
    const viewportTop = -window.innerHeight;
    const viewportBottom = window.innerHeight * 2;
    const candidates = [];
    for (const group of resultMotionGroups.get(root) || []) {
      if (candidates.length >= MAX_RESULT_MOTION_NODES) break;
      if (group[0].closest("[data-list-section]")?.hidden) continue;

      let low = 0;
      let high = group.length;
      while (low < high) {
        const middle = low + Math.floor((high - low) / 2);
        if (group[middle].getBoundingClientRect().bottom < viewportTop) {
          low = middle + 1;
        } else {
          high = middle;
        }
      }

      for (let index = low; index < group.length; index += 1) {
        const node = group[index];
        const rect = node.getBoundingClientRect();
        if (rect.top > viewportBottom) break;
        if (node.hidden || rect.width <= 0 || rect.height <= 0
          || rect.bottom < viewportTop) continue;
        candidates.push(node);
        if (candidates.length >= MAX_RESULT_MOTION_NODES) break;
      }
    }
    return candidates;
  }

  function cancelResultMotion(root) {
    if (!root) return;
    const active = activeResultAnimations.get(root);
    if (!active) return;
    activeResultAnimations.delete(root);
    for (const animation of [...active]) {
      active.delete(animation);
      animation.cancel();
    }
  }

  function cancelActiveResultAnimations(root) {
    cancelResultMotion(resultHost(root));
  }

  function captureResultPositions(root) {
    return new Map(visibleResultNodes(root).map((node) => {
      const rect = node.getBoundingClientRect();
      return [node.dataset.recordKey, { left: rect.left, top: rect.top }];
    }));
  }

  function captureResultGeometry(root) {
    const host = resultHost(root);
    return new Map(visibleResultNodes(host).map((row) => {
      const elements = {
        outer: row,
        cover: row.querySelector(".subject-row__cover"),
        content: row.querySelector(".subject-row__content"),
        score: row.querySelector(".subject-row__score"),
      };
      const geometry = Object.fromEntries(
        Object.entries(elements)
          .filter(([, element]) => element)
          .map(([name, element]) => {
            const rect = element.getBoundingClientRect();
            return [name, {
              left: rect.left,
              top: rect.top,
              width: rect.width,
              height: rect.height,
            }];
          }),
      );
      return [row.dataset.recordKey, { elements, geometry }];
    }));
  }

  function animateResultNode(node, keyframes, duration) {
    if (typeof node?.animate !== "function") return null;
    const animation = node.animate(keyframes, {
      duration,
      easing: "cubic-bezier(.2, .7, .2, 1)",
      fill: "both",
    });
    const host = resultHost(node);
    if (host) {
      let active = activeResultAnimations.get(host);
      if (!active) {
        active = new Set();
        activeResultAnimations.set(host, active);
      }
      active.add(animation);
      const cleanup = () => {
        active.delete(animation);
        if (!active.size && activeResultAnimations.get(host) === active) {
          activeResultAnimations.delete(host);
        }
      };
      const finished = animation.finished;
      if (finished?.then) {
        finished.then(
          () => {
            cleanup();
            animation.cancel();
          },
          cleanup,
        );
      } else {
        cleanup();
      }
    }
    return animation;
  }

  function animateGeometry(
    element,
    before,
    after,
    { scale = false, duration = 230, force = false } = {},
  ) {
    if (!element || !before || !after) return null;
    const dx = before.left - after.left;
    const dy = before.top - after.top;
    const scaleX = after.width ? before.width / after.width : 1;
    const scaleY = after.height ? before.height / after.height : 1;
    const changed = Math.abs(dx) > 0.5
      || Math.abs(dy) > 0.5
      || (scale && (Math.abs(scaleX - 1) > 0.01 || Math.abs(scaleY - 1) > 0.01));
    if (!changed && !force) return null;
    if (scale) element.style.transformOrigin = "0 0";
    const animation = animateResultNode(
      element,
      [
        {
          transform: scale
            ? `translate(${dx}px, ${dy}px) scale(${scaleX}, ${scaleY})`
            : `translate(${dx}px, ${dy}px)`,
        },
        { transform: scale ? "translate(0, 0) scale(1, 1)" : "translate(0, 0)" },
      ],
      duration,
    );
    const clearTransformOrigin = () => element.style.removeProperty("transform-origin");
    animation?.finished?.then(clearTransformOrigin, clearTransformOrigin);
    return animation;
  }

  function animateViewModeMorph(root, before) {
    if (!root || prefersReducedMotion()) return;
    const after = captureResultGeometry(root);
    for (const [key, next] of after) {
      const previous = before.get(key)?.geometry;
      if (!previous) continue;
      animateGeometry(
        next.elements.outer,
        previous.outer,
        next.geometry.outer,
        { duration: 230, force: true },
      );
      animateGeometry(
        next.elements.cover,
        previous.cover,
        next.geometry.cover,
        { scale: true, duration: 240, force: true },
      );
      animateGeometry(
        next.elements.content,
        previous.content,
        next.geometry.content,
        { duration: 220, force: true },
      );
      animateGeometry(
        next.elements.score,
        previous.score,
        next.geometry.score,
        { duration: 220, force: true },
      );
    }
  }

  function animateCollectionChange(root, before) {
    if (!root || prefersReducedMotion()) return;
    const region = root.querySelector("[data-list-sections]");
    animateResultNode(
      region,
      [
        { opacity: 0.72, transform: "translateY(-4px)" },
        { opacity: 1, transform: "translateY(0)" },
      ],
      100,
    );
    playResultMotion(root, before, "media");
  }

  const QUARTER_MOTION_KEY = "bsb-quarter-motion";
  const MAX_QUARTER_ENTRANCES = 10;

  function quarterFromHref(link) {
    try {
      const url = new URL(link.href, window.location.href);
      if (url.origin !== window.location.origin) return null;
      const match = url.pathname.match(/\/(\d{4}-\d{2})\/index\.html$/);
      return match?.[1] || null;
    } catch {
      return null;
    }
  }

  function prepareQuarterDeparture(event) {
    const keyboardActivation = event.detail === 0 && event.button === -1;
    if (event.defaultPrevented || (event.button !== 0 && !keyboardActivation)
      || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest?.(
      'a[data-quarter-prev], a[data-quarter-next], a[data-quarter-option]',
    );
    const root = document.querySelector('[data-page="quarter"][data-archive-app]');
    if (!link || !root || link.hasAttribute("download")) return;
    const declaredTarget = link.getAttribute("target");
    const baseTarget = document.querySelector("base[target]")?.getAttribute("target");
    const target = (declaredTarget?.trim() || baseTarget?.trim() || "_self").toLowerCase();
    if (target !== "_self") return;
    const from = root.dataset.quarter;
    const to = quarterFromHref(link);
    if (!from || !to || from === to || prefersReducedMotion()) return;
    const direction = Number(to.replace("-", "")) >= Number(from.replace("-", ""))
      ? "next"
      : "prev";
    try {
      sessionStorage.setItem(QUARTER_MOTION_KEY, JSON.stringify({
        from,
        to,
        direction,
        timestamp: Date.now(),
      }));
    } catch {
      // Navigation remains available when sessionStorage is unavailable.
      return;
    }
  }

  function playQuarterArrival(root, initialRows = null) {
    let token;
    try {
      const stored = sessionStorage.getItem(QUARTER_MOTION_KEY);
      sessionStorage.removeItem(QUARTER_MOTION_KEY);
      token = JSON.parse(stored || "null");
    } catch {
      // A direct visit can still use the static rows when storage is blocked.
    }
    const tokenAge = Date.now() - Number(token?.timestamp);
    const switching = token && token.to === root?.dataset.quarter
      && Number.isFinite(tokenAge) && tokenAge >= 0 && tokenAge <= 10000;
    if (!switching && !initialRows) return false;
    if (prefersReducedMotion()) return true;
    if (initialRows) {
      // Static TV cards are already readable. renderRows replaces this small
      // initial group with the actual filtered groups when the data arrives.
      const first = initialRows.slice(0, MAX_QUARTER_ENTRANCES);
      setResultMotionGroups(root, [first.filter((row) => row.dataset.media === "tv")]);
    }
    const offset = switching
      ? `translateX(${token.direction === "next" ? 10 : -10}px)`
      : "translateY(6px)";
    visibleResultNodes(root).slice(0, MAX_QUARTER_ENTRANCES).forEach((row, index) => {
      animateResultNode(
        row,
        [{ transform: offset }, { transform: "translate(0, 0)" }],
        160 + index * 10,
      );
    });
    return true;
  }

  function playResultMotion(root, before, reason = "browse") {
    if (!root || prefersReducedMotion()) return;
    let entrances = 0;
    const duration = reason === "search" ? 110 : 200;
    for (const node of visibleResultNodes(root)) {
      const previous = before.get(node.dataset.recordKey);
      const next = node.getBoundingClientRect();
      if (previous) {
        const dx = previous.left - next.left;
        const dy = previous.top - next.top;
        if (Math.abs(dx) > 0.5 || Math.abs(dy) > 0.5) {
          animateResultNode(
            node,
            [
              { transform: `translate(${dx}px, ${dy}px)` },
              { transform: "translate(0, 0)" },
            ],
            duration,
          );
        }
      } else if (entrances < MAX_RESULT_ENTRANCES) {
        entrances += 1;
        animateResultNode(
          node,
          [
            { opacity: 0, transform: "translateY(8px)" },
            { opacity: 1, transform: "translateY(0)" },
          ],
          reason === "search" ? 110 : 180,
        );
      }
    }
  }

  function withResultMotion(reason, root, mutate) {
    if (typeof root === "function") {
      mutate = root;
      root = document.querySelector("[data-archive-app]");
    }
    if (typeof mutate !== "function") return undefined;
    const host = resultHost(root);
    cancelResultMotion(host);
    if (prefersReducedMotion()) return mutate();
    const before = reason === "view-mode"
      ? captureResultGeometry(host)
      : captureResultPositions(host);
    const result = mutate();
    if (reason === "view-mode") animateViewModeMorph(host, before);
    else if (reason === "media") animateCollectionChange(host, before);
    else playResultMotion(host, before, reason);
    return result;
  }

  document.addEventListener("click", prepareQuarterDeparture);

  // Kept as a small compatibility alias for older page-local callers.  It no
  // longer invokes the browser View Transition API or animates the page root.
  function withBrowseTransition(reason, mutate) {
    return withResultMotion(reason, document.querySelector("[data-archive-app]"), mutate);
  }

  function playEntranceStagger(root, limit = 10) {
    if (!root || prefersReducedMotion()) return;
    const count = Math.min(Math.max(Number(limit) || 10, 0), 10);
    [...root.querySelectorAll(".subject-row:not([hidden])")]
      .slice(0, count)
      .forEach((row, index) => {
        row.style.setProperty("--stagger-index", String(index));
        row.classList.add("is-entering");
        const animationTarget = row.querySelector(".subject-row__open") || row;
        animationTarget.addEventListener(
          "animationend",
          () => row.classList.remove("is-entering"),
          { once: true },
        );
      });
  }

  function scopeCounts(records) {
    return records.reduce((counts, record) => {
      const media = record.media === "MOVIE" ? "movie" : "tv";
      counts[media] += 1;
      counts[record.appearance === "continuing" ? "continuing" : "premiere"] += 1;
      return counts;
    }, { tv: 0, movie: 0, premiere: 0, continuing: 0 });
  }

  function selectedRecord(records, subjectId, occurrence = null) {
    if (subjectId === null || subjectId === undefined) return null;
    const candidates = records.filter((record) => Number(record.id) === Number(subjectId));
    if (occurrence) return candidates.find((record) => record.key === occurrence) || null;
    return candidates.find((record) => record.appearance === "premiere") || candidates[0] || null;
  }

  function appearanceLabel(value) {
    return value === "continuing" ? "续播" : "首播";
  }

  function sourceLabel(value, fallback = "来源未知") {
    return value && value !== "unknown" && value !== "来源未知" ? value : fallback;
  }

  function recordsForMedia(records, media) {
    const value = media === "movie" ? "MOVIE" : "TV";
    return records.filter((record) => record.media === value);
  }

  function availableFilterValues(records, media) {
    const local = recordsForMedia(records, media);
    const appearances = new Set(local.map((record) => record.appearance));
    return {
      sources: [...new Set(local.map((record) => record.source).filter(Boolean))].sort(),
      tags: [...new Set(local.flatMap((record) => record.allowed_tags))].sort(),
      sections: ["premiere", "continuing"].filter((value) => appearances.has(value)),
    };
  }

  function filterOptionMetadata(records, state) {
    const available = availableFilterValues(records, state.media);
    const groups = ["sources", "tags", "sections"];
    const metadata = {};
    for (const group of groups) {
      const filters = {
        sources: [...(state.filters?.sources || [])],
        tags: [...(state.filters?.tags || [])],
        sections: [...(state.filters?.sections || [])],
      };
      filters[group] = [];
      const query = normalize(state.query);
      const candidates = recordsForMedia(records, state.media).filter((record) => {
        if (query && !String(record.search || "").includes(query)) return false;
        return matchesFilters(record, filters);
      });
      const counts = new Map(available[group].map((value) => [value, 0]));
      candidates.forEach((record) => {
        const values = group === "tags"
          ? record.allowed_tags
          : [group === "sections" ? record.appearance : record.source];
        new Set(values).forEach((value) => {
          if (counts.has(value)) counts.set(value, counts.get(value) + 1);
        });
      });
      metadata[group] = available[group].map((value) => ({
        value,
        label: group === "sources"
          ? sourceLabel(value)
          : group === "sections"
            ? appearanceLabel(value)
            : value,
        count: counts.get(value) || 0,
        selected: (state.filters?.[group] || []).includes(value),
      }));
    }
    return metadata;
  }

  function normalizeFiltersForMedia(state, records) {
    const available = availableFilterValues(records, state.media);
    for (const group of ["sources", "tags", "sections"]) {
      state.filters[group] = state.filters[group].filter((value) => available[group].includes(value));
    }
  }

  // Match the first-paint phone layout in site.css in both orientations.
  const phoneLayout = window.matchMedia(
    "(width < 768px), (max-width: 960px) and (max-height: 500px) and (pointer: coarse)"
  );
  function beginFilterDraft(state) {
    state.filterDraft = phoneLayout.matches ? {
      query: state.query,
      filterOptionQuery: state.filterOptionQuery,
      filters: {
        sources: [...state.filters.sources],
        tags: [...state.filters.tags],
        sections: [...state.filters.sections],
      },
    } : null;
  }

  function commitFilterDraft(state, search) {
    if (!state.filterDraft) return false;
    Object.assign(state, state.filterDraft);
    state.filterDraft = null;
    if (search) search.value = state.query;
    state.page = 1;
    return true;
  }

  function filterItems({ query, filters }) {
    return [
      ...(query ? [{ label: `搜索：${query}`, type: "query" }] : []),
      ...filters.sources.map(value => ({ label: `来源：${sourceLabel(value)}`, type: "sources", value })),
      ...filters.tags.map(value => ({ label: `标签：${value}`, type: "tags", value })),
      ...filters.sections.map(value => ({ label: `分区：${appearanceLabel(value)}`, type: "sections", value })),
    ];
  }

  function filterChip(label, remove) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "active-filter";
    button.setAttribute("aria-description", "移除此条件");
    const text = document.createElement("span");
    text.textContent = label;
    const dismiss = document.createElement("span");
    dismiss.setAttribute("aria-hidden", "true");
    dismiss.textContent = " ×";
    button.append(text, dismiss);
    button.addEventListener("click", remove);
    return button;
  }

  function createResultFeedback(root, state, applyChange) {
    const search = root.querySelector("[data-search]");
    const strip = root.querySelector("[data-active-filters]");
    const empty = root.querySelector("[data-no-results]");
    const title = empty.querySelector("strong");
    const message = empty.querySelector("p");
    const edit = empty.querySelector("[data-edit-query]");
    const clear = empty.querySelector("[data-clear-all]");

    function apply() {
      search.value = state.query;
      state.page = 1;
      applyChange();
    }

    function chip(item) {
      const button = filterChip(item.label, event => {
        const index = Array.prototype.indexOf.call(strip.children, button);
        if (item.type === "query") state.query = "";
        else state.filters[item.type] = state.filters[item.type].filter(v => v !== item.value);
        apply();
        if (event.detail === 0) {
          (strip.children[index] || strip.lastElementChild || search).focus();
        }
      });
      button.dataset.activeFilterType = item.type;
      return button;
    }

    function renderChips() {
      const items = filterItems(state);
      strip.replaceChildren(...items.map(chip));
      strip.hidden = items.length === 0;
    }

    function updateQuery() {
      const current = strip.querySelector('[data-active-filter-type="query"]');
      if (!state.query) current?.remove();
      else {
        const label = `搜索：${state.query}`;
        if (current) current.firstElementChild.textContent = label;
        else strip.prepend(chip({ type: "query", label }));
        strip.scrollLeft = 0;
      }
      strip.hidden = !strip.childElementCount;
    }

    function showEmpty(show, noLocalData = false) {
      if (!show) {
        if (!empty.hidden) empty.hidden = true;
        return;
      }
      const query = Boolean(state.query);
      const filtered = Object.values(state.filters).some(values => values.length);
      const medium = state.media === "movie" ? "剧场版" : "电视动画";
      const heading = noLocalData ? "本机暂无可用季度" :
        query ? "没找到这部作品" : filtered ? "没有符合条件的作品" : `当前范围暂无${medium}`;
      const hint = noLocalData ? "联网后，可在离线设置中下载季度资料。" :
        query && filtered ? "试试缩短关键词，或移除上方的筛选条件。" :
        query ? "试试片名中的几个字、别名或作品 ID。" :
        filtered ? "可以移除上方的某个条件，或重新筛选。" :
        state.scope?.kind === "local" ? "可以切换作品类型，或下载其他季度。" :
        "可以切换作品类型，或换个时间范围。";
      const clearLabel = query && filtered ? "清除全部" : query ? "清除搜索" : "清除筛选";
      if (title.textContent !== heading) title.textContent = heading;
      if (message.textContent !== hint) message.textContent = hint;
      if (clear.textContent !== clearLabel) clear.textContent = clearLabel;
      const hideEdit = noLocalData || !query;
      const hideClear = noLocalData || !(query || filtered);
      if (edit.hidden !== hideEdit) edit.hidden = hideEdit;
      if (clear.hidden !== hideClear) clear.hidden = hideClear;
      if (empty.hidden) empty.hidden = false;
    }

    edit.addEventListener("click", () => {
      search.focus();
      search.select();
    });
    clear.addEventListener("click", event => {
      withResultMotion("clear-filter", root, () => {
        state.query = "";
        state.filterOptionQuery = "";
        state.filters = { sources: [], tags: [], sections: [] };
        apply();
      });
      if (event.detail === 0) search.focus();
    });
    return { renderChips, updateQuery, showEmpty };
  }

  function renderFilterEditor(config) {
    const { panel, state, records, search, onChange, onClose } = config;
    if (!panel || state.workspaceMode !== "filter") return;
    const edit = state.filterDraft || state;
    const panelState = state.filterDraft ? { ...state, ...edit } : state;
    const options = window.BsbArchive.filterOptionMetadata(records, panelState);
    const { total } = window.BsbArchive.applyPipeline(records, panelState);
    const label = state.filterDraft ? `显示 ${total} 部` : `返回结果 · ${total} 部`;
    const scrollTop = panel.querySelector(".filter-panel__body")?.scrollTop || 0;
    panel.innerHTML = `
      <div class="filter-panel__head">
        <h2>筛选</h2>
        ${state.filterDraft ? "" : '<span class="filter-panel__hint">即时生效</span>'}
        <button type="button" class="filter-workspace-clear" data-filter-workspace-clear aria-label="清除全部筛选">清空</button>
        <button type="button" class="filter-panel__close" data-filter-close aria-label="${state.filterDraft ? "取消并关闭筛选" : "关闭筛选"}">
          ${state.filterDraft ? "取消" : '<span aria-hidden="true">×</span>'}
        </button>
      </div>
      <div class="filter-panel__body">
        <div class="active-filter-strip filter-workspace-active" data-filter-workspace-active></div>
        <label class="filter-option-search">
          <span class="sr-only">搜索筛选选项</span>
          <input type="search" data-filter-option-search placeholder="搜索选项名称">
        </label>
        <p class="filter-option-message" role="status" hidden></p>
      </div>
      <div class="filter-panel__foot">
        <button type="button" class="filter-apply-mobile button button--ink" data-filter-workspace-summary></button>
      </div>`;
    const body = panel.querySelector(".filter-panel__body");

    function refresh(clearAll = false) {
      if (!state.filterDraft) {
        if (search) search.value = state.query;
        state.page = 1;
        onChange(clearAll);
      }
      renderFilterEditor(config);
    }

    const { filters } = edit;
    const activeValues = filterItems(edit);
    const active = panel.querySelector("[data-filter-workspace-active]");
    active.hidden = activeValues.length === 0;
    for (const item of activeValues) {
      const button = filterChip(item.label, () => {
        if (item.type === "query") edit.query = "";
        else filters[item.type] = filters[item.type].filter((value) => value !== item.value);
        refresh();
        const next = panel.querySelector("[data-filter-workspace-active] button")
          || panel.querySelector("[data-filter-close]");
        next?.focus();
      });
      active.append(button);
    }
    const clear = panel.querySelector("[data-filter-workspace-clear]");
    clear.disabled = activeValues.length === 0;
    clear.addEventListener("click", () => {
      edit.query = "";
      edit.filterOptionQuery = "";
      edit.filters = { sources: [], tags: [], sections: [] };
      refresh(true);
      panel.querySelector("[data-filter-close]")?.focus({ preventScroll: true });
    });

    const optionSearch = panel.querySelector("[data-filter-option-search]");
    optionSearch.value = edit.filterOptionQuery;
    const applyOptionQuery = () => {
      const optionQuery = normalize(edit.filterOptionQuery);
      // Keep a bottom-anchored sheet from moving the search field on each keystroke.
      // The CSS max-height still follows changes to the available viewport.
      if (!optionQuery || panel.hidden) panel.style.removeProperty("height");
      else if (!panel.style.height) panel.style.height = `${panel.offsetHeight}px`;
      let matched = false;
      let keptSelection = false;
      for (const section of body.querySelectorAll(".filter-group")) {
        let visible = false;
        for (const option of section.querySelectorAll("[data-filter-option]")) {
          const match = option.dataset.filterOption.includes(optionQuery);
          const checked = option.querySelector("input").checked;
          matched ||= match;
          keptSelection ||= checked;
          option.hidden = !match && !checked;
          visible ||= !option.hidden;
        }
        section.hidden = !visible;
      }
      const message = body.querySelector(".filter-option-message");
      message.hidden = !optionQuery || matched;
      message.textContent = message.hidden ? "" : keptSelection
        ? "没有匹配的选项，仍显示已选项。" : "没有匹配的选项，试试其他关键词。";
    };
    optionSearch.addEventListener("input", () => {
      edit.filterOptionQuery = optionSearch.value;
      applyOptionQuery();
    });
    for (const [group, values] of Object.entries(options)) {
      if (values.length <= 1) continue;
      const section = document.createElement("fieldset");
      section.className = "filter-group";
      const legend = document.createElement("legend");
      legend.textContent = group === "sources" ? "来源" : group === "tags" ? "标签" : "TV 分区";
      section.append(legend);
      for (const { value, label: shown, count, selected } of values) {
        const option = document.createElement("label");
        option.className = "filter-option";
        option.dataset.filterOption = normalize(shown);
        option.dataset.filterOptionCount = String(count);
        option.classList.toggle("is-selected", selected);
        const input = document.createElement("input");
        input.type = "checkbox";
        input.dataset.filterGroup = group;
        input.dataset.filterValue = value;
        input.checked = selected;
        input.setAttribute("aria-label", shown);
        input.addEventListener("change", () => {
          const top = option.getBoundingClientRect().top;
          filters[group] = input.checked
            ? [...filters[group], value]
            : filters[group].filter((item) => item !== value);
          refresh();
          const replacement = [...panel.querySelectorAll("[data-filter-group]")]
            .find((candidate) => candidate.dataset.filterGroup === group
              && candidate.dataset.filterValue === value);
          const row = replacement?.closest(".filter-option");
          if (row && !row.hidden) {
            // The selected strip can appear or disappear above the tapped row.
            const scroller = panel.querySelector(".filter-panel__body");
            scroller.scrollTop += row.getBoundingClientRect().top - top;
            replacement.focus({ preventScroll: true });
          } else {
            panel.querySelector("[data-filter-option-search]").focus();
          }
        });
        const countNode = document.createElement("span");
        countNode.className = "filter-option__count";
        countNode.textContent = String(count);
        option.append(input, document.createTextNode(shown), countNode);
        section.append(option);
      }
      body.append(section);
    }
    applyOptionQuery();
    body.scrollTop = scrollTop;
    const apply = panel.querySelector("[data-filter-workspace-summary]");
    apply.textContent = label;
    if (state.filterDraft) apply.setAttribute("aria-label", `${label}，应用筛选并返回结果`);
    apply.addEventListener("click", () => onClose(true));
    panel.querySelector("[data-filter-close]").addEventListener("click", () => onClose(false));
  }

  function paginationTokens(page, pageCount, compact = false) {
    const count = Math.max(1, Math.floor(Number(pageCount) || 1));
    const current = Math.min(Math.max(1, Math.floor(Number(page) || 1)), count);
    if (compact && count > 4) {
      if (current <= 2) return [1, 2, 3, "ellipsis", count];
      if (current >= count - 1) return [1, "ellipsis", count - 2, count - 1, count];
      return [1, "ellipsis", current, "ellipsis", count];
    }
    if (count <= 7) return Array.from({ length: count }, (_, index) => index + 1);
    if (current <= 4) return [1, 2, 3, 4, "ellipsis", count];
    if (current >= count - 3) {
      return [1, "ellipsis", count - 3, count - 2, count - 1, count];
    }
    return [1, "ellipsis", current - 1, current, current + 1, "ellipsis", count];
  }

  function createPager(root, selectPage, { continuousOnPhone = false } = {}) {
    const pager = root.querySelector("[data-pager]");
    const pane = root.querySelector(".master-pane");
    let signature = null;
    let last = null;
    const compact = window.matchMedia("(width < 480px), (768px <= width < 960px)");
    compact.addEventListener("change", () => renderPager(last));
    function renderPager(result) {
      if (!pager) return;
      const { page: current, pageCount } = result || {};
      last = { page: current, pageCount };
      const visible = pageCount > 1 && !(continuousOnPhone && phoneLayout.matches);
      const tokens = visible ? paginationTokens(current, pageCount, compact.matches) : [];
      const key = visible ? `${current}:${tokens.join(",")}` : "";
      if (key === signature) return;
      signature = key;
      pager.replaceChildren();
      pager.hidden = !visible;
      if (!visible) return;

      const addButton = (page, direction = "") => {
        const button = document.createElement("button");
        button.type = "button";
        if (direction) {
          const label = direction === "prev" ? "上一页" : "下一页";
          button.dataset.direction = direction;
          button.textContent = label;
          button.setAttribute("aria-label", label);
          button.disabled = page < 1 || page > pageCount;
        } else {
          button.textContent = String(page).padStart(2, "0");
          button.setAttribute("aria-label", `第 ${page} 页`);
          if (page === current) button.setAttribute("aria-current", "page");
        }
        button.addEventListener("click", (event) => {
          if (page === current) return;
          selectPage(page);
          pane?.scrollIntoView({ block: "start" });
          if (event.detail === 0) {
            pane?.querySelector(".subject-row:not([hidden]) [data-open-subject]")
              ?.focus({ preventScroll: true });
          }
        });
        pager.append(button);
      };
      addButton(current - 1, "prev");
      for (const token of tokens) {
        if (token !== "ellipsis") {
          addButton(token);
          continue;
        }
        const gap = document.createElement("span");
        gap.textContent = "…";
        gap.dataset.ellipsis = "true";
        gap.setAttribute("aria-hidden", "true");
        pager.append(gap);
      }
      addButton(current + 1, "next");
    }
    return renderPager;
  }

  const api = Object.freeze({
    PAGE_SIZES,
    VIEW_MODES,
    SORTS,
    PAGE_SIZE_KEY,
    VIEW_MODE_KEY,
    normalize,
    seasonLabel,
    formatRating,
    escapeHtml,
    hasEpisodeCount,
    readPageSize,
    writePageSize,
    readViewMode,
    writeViewMode,
    createState,
    recordKey,
    asRecord,
    recordsFromQuarter,
    recordsFromCatalog,
    fetchArchiveIndex,
    matchesFilters,
    compareRecords,
    applyPipeline,
    reconcileChildren,
    browseCoverPath,
    bindBrowseCover,
    anchorPopover,
    keepSettingsPosition,
    safeViewport,
    releaseBrowsePrepaint,
    prefersReducedMotion,
    withResultMotion,
    withBrowseTransition,
    setResultMotionGroups,
    captureResultGeometry,
    animateViewModeMorph,
    animateCollectionChange,
    cancelActiveResultAnimations,
    prepareQuarterDeparture,
    playQuarterArrival,
    playEntranceStagger,
    scopeCounts,
    selectedRecord,
    appearanceLabel,
    sourceLabel,
    recordsForMedia,
    availableFilterValues,
    filterOptionMetadata,
    phoneLayout,
    beginFilterDraft,
    commitFilterDraft,
    renderFilterEditor,
    createResultFeedback,
    normalizeFiltersForMedia,
    paginationTokens,
    createPager,
  });
  window.BsbArchive = api;
})();

// Keep the entry links usable even while the archive index is unavailable.
(() => {
  "use strict";
  const root = document.querySelector('[data-page="root"]');
  if (!root) return;
  const title = root.querySelector("[data-root-title]");
  const hint = root.querySelector("[data-root-hint]");
  const retry = root.querySelector("[data-root-retry]");
  let activeRequest = null;

  async function openLatest() {
    if (activeRequest) return;
    const request = window.BsbArchive.fetchArchiveIndex(root.dataset.archiveIndexUrl);
    activeRequest = request;
    if (!retry.hidden) {
      title.textContent = "正在打开最新季度…";
      hint.textContent = "也可以先浏览档案或管理离线资料。";
      title.focus({ preventScroll: true });
      retry.hidden = true;
    }
    try {
      const index = await request;
      if (activeRequest !== request) return;
      if (index.latest_quarter) {
        window.location.replace(`${index.latest_quarter}/index.html`);
        return;
      }
      title.textContent = "暂无可浏览的季度";
      hint.textContent = "档案中还没有季度记录，可以先查看离线设置。";
    } catch {
      if (activeRequest !== request) return;
      title.textContent = "暂时无法打开最新季度";
      hint.textContent = "请检查网络后重试，或从播出档案查看本机资料。";
    }
    activeRequest = null;
    retry.hidden = false;
  }

  root.querySelector("[data-entry-links]").addEventListener("click", (event) => {
    if (event.target.closest("a") && !event.defaultPrevented && event.button === 0
      && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) activeRequest = null;
  });
  retry.addEventListener("click", () => {
    retry.textContent = "重新加载";
    void openLatest();
  });
  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    // Back from a chosen link should stay on the entrance.
    activeRequest = null;
    title.textContent = "选择浏览入口";
    hint.textContent = "可以打开最新季度，也可以查看播出档案和离线设置。";
    retry.textContent = "打开最新季度";
    retry.hidden = false;
  });
  void openLatest();
})();

// Metadata above these headings may arrive well after the browser follows a
// fragment. Keep that initial landing spot only until the reader takes over.
(() => {
  "use strict";
  const settings = document.querySelector("[data-pwa-settings]");
  if (!settings) return;

  function followHeading() {
    const fragment = location.hash;
    if (fragment !== "#settings-app-title" && fragment !== "#settings-changelog-title") return;
    const heading = settings.querySelector(fragment);
    if (!heading) return;
    window.BsbArchive.keepSettingsPosition(
      heading,
      () => heading.getBoundingClientRect().top - parseFloat(getComputedStyle(heading).scrollMarginTop),
      () => heading.scrollIntoView({ block: "start", behavior: "instant" }),
    );
  }

  // Back, forward and reload restore a reading position, even with a hash.
  const navigation = performance.getEntriesByType("navigation")[0];
  if (!navigation || navigation.type === "navigate") followHeading();
  for (const link of document.querySelectorAll('[data-mobile-menu] a[href*="#"]')) {
    link.addEventListener("click", event => {
      if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey
        || event.altKey || event.shiftKey) return;
      requestAnimationFrame(() => {
        if (location.hash === link.hash) followHeading();
      });
    });
  }
})();

/* Small native listbox primitive shared by archive controls and Settings. */
(() => {
  "use strict";

  let nextListboxId = 0;

  function normalizeOptions(options) {
    return (Array.isArray(options) ? options : []).map((option) => ({
      value: String(option?.value ?? ""),
      label: String(option?.label ?? option?.value ?? ""),
      disabled: Boolean(option?.disabled),
    }));
  }

  function create(root, config = {}) {
    if (!root) return null;
    const options = normalizeOptions(config.options);
    const label = String(config.label || root.getAttribute("aria-label") || "选择");
    const listboxId = root.id ? `${root.id}-listbox` : `bsb-listbox-${++nextListboxId}`;
    const triggerId = root.id ? `${root.id}-trigger` : `${listboxId}-trigger`;
    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "select-trigger";
    trigger.setAttribute("role", "combobox");
    trigger.id = triggerId;
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-expanded", "false");
    trigger.setAttribute("aria-label", label);
    trigger.setAttribute("aria-controls", listboxId);
    const listbox = document.createElement("div");
    listbox.className = "select-listbox";
    listbox.id = listboxId;
    listbox.hidden = true;
    listbox.setAttribute("role", "listbox");
    listbox.setAttribute("aria-labelledby", triggerId);
    root.classList.add("select-control");
    root.replaceChildren(trigger, listbox);

    let current = String(config.value ?? options.find((option) => !option.disabled)?.value ?? "");
    let activeIndex = Math.max(0, options.findIndex((option) => option.value === current));
    const dismissOutside = (event) => {
      if (listbox.hidden || root.contains(event.target) || event.target.control === trigger) return;
      if (event.type === "focusin" && event.target.contains(trigger)) return;
      close();
    };

    const enabledIndex = (start, direction) => {
      if (!options.length) return -1;
      let index = start;
      for (let attempts = 0; attempts < options.length; attempts += 1) {
        index = (index + direction + options.length) % options.length;
        if (!options[index].disabled) return index;
      }
      return -1;
    };

    const firstEnabledIndex = () => options.findIndex((option) => !option.disabled);

    function normalizeActiveIndex() {
      if (activeIndex < 0 || activeIndex >= options.length || options[activeIndex]?.disabled) {
        activeIndex = firstEnabledIndex();
      }
    }

    function syncActive() {
      const optionNodes = [...listbox.querySelectorAll('[role="option"]')];
      normalizeActiveIndex();
      optionNodes.forEach((node, index) => {
        node.classList.toggle("is-active", index === activeIndex);
      });
      const active = optionNodes[activeIndex];
      if (!listbox.hidden && active && !options[activeIndex]?.disabled) {
        trigger.setAttribute("aria-activedescendant", active.id);
        // A long list can move above its trigger when the viewport changes.
        // Keep only the list scrolled to its active option.
        const top = active.offsetTop;
        const bottom = top + active.offsetHeight;
        if (top < listbox.scrollTop) listbox.scrollTop = top;
        else if (bottom > listbox.scrollTop + listbox.clientHeight) {
          listbox.scrollTop = bottom - listbox.clientHeight;
        }
      } else {
        trigger.removeAttribute("aria-activedescendant");
      }
    }

    function render() {
      const selected = options.find((option) => option.value === current) || options[0];
      trigger.textContent = selected?.label || label;
      listbox.replaceChildren(...options.map((option, index) => {
        const node = document.createElement("button");
        node.type = "button";
        node.className = "select-option";
        node.tabIndex = -1;
        node.id = `${listboxId}-option-${index}`;
        node.setAttribute("role", "option");
        node.setAttribute("aria-selected", String(option.value === current));
        node.setAttribute("aria-disabled", String(option.disabled));
        node.disabled = option.disabled;
        node.textContent = option.label;
        node.addEventListener("click", () => select(option.value));
        return node;
      }));
      activeIndex = Math.max(0, options.findIndex((option) => option.value === current));
      normalizeActiveIndex();
      syncActive();
    }

    let releasePosition = null;
    function escape(event) {
      if (event.key !== "Escape" || event.defaultPrevented || event.isComposing) return;
      event.preventDefault();
      close({ restoreFocus: true });
    }

    function close({ restoreFocus = false } = {}) {
      if (listbox.hidden) return;
      document.removeEventListener("keydown", escape);
      releasePosition?.();
      releasePosition = null;
      listbox.hidden = true;
      trigger.setAttribute("aria-expanded", "false");
      trigger.removeAttribute("aria-activedescendant");
      if (restoreFocus) trigger.focus({ preventScroll: true });
    }

    function open() {
      if (!options.length) return;
      normalizeActiveIndex();
      if (!listbox.hidden) return;
      trigger.focus({ preventScroll: true });
      listbox.hidden = false;
      trigger.setAttribute("aria-expanded", "true");
      document.addEventListener("keydown", escape);
      activeIndex = Math.max(0, options.findIndex((option) => option.value === current));
      releasePosition = window.BsbArchive.anchorPopover(listbox, trigger, () => close(), {
        matchWidth: true, onPlace: syncActive, observe: config.observe,
      });
    }

    function select(value) {
      const option = options.find((candidate) => candidate.value === String(value));
      if (!option || option.disabled) return;
      const changed = current !== option.value;
      current = option.value;
      render();
      close({ restoreFocus: true });
      if (changed && typeof config.onChange === "function") config.onChange(current);
    }

    function moveTo(index) {
      if (!options.length) return;
      let next = Math.min(Math.max(index, 0), options.length - 1);
      if (options[next]?.disabled) next = enabledIndex(next, index < activeIndex ? -1 : 1);
      if (next >= 0) {
        activeIndex = next;
        syncActive();
      }
    }

    trigger.addEventListener("click", () => {
      if (listbox.hidden) open();
      else close({ restoreFocus: true });
    });
    trigger.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (listbox.hidden) open();
        moveTo(enabledIndex(activeIndex, event.key === "ArrowDown" ? 1 : -1));
      } else if (event.key === "Home" && !listbox.hidden) {
        event.preventDefault();
        moveTo(0);
      } else if (event.key === "End" && !listbox.hidden) {
        event.preventDefault();
        moveTo(options.length - 1);
      } else if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        if (listbox.hidden) open();
        else if (options[activeIndex]) select(options[activeIndex].value);
      } else if (event.key === "Tab") {
        close();
      }
    });
    document.addEventListener("pointerdown", dismissOutside, true);
    document.addEventListener("focusin", dismissOutside);
    render();

    return {
      getValue: () => current,
      setValue: (value, { notify = false } = {}) => {
        const previous = current;
        current = String(value ?? "");
        render();
        if (notify && previous !== current && typeof config.onChange === "function") config.onChange(current);
      },
      setOptions: (nextOptions, { value = current, notify = false } = {}) => {
        options.splice(0, options.length, ...normalizeOptions(nextOptions));
        current = String(value ?? options.find((option) => !option.disabled)?.value ?? "");
        activeIndex = Math.max(0, options.findIndex((option) => option.value === current));
        render();
        if (notify && typeof config.onChange === "function") config.onChange(current);
      },
      focus: () => trigger.focus(),
      trigger,
      listbox,
      close,
      destroy() {
        close();
        document.removeEventListener("pointerdown", dismissOutside, true);
        document.removeEventListener("focusin", dismissOutside);
      },
    };
  }

  window.BsbListbox = Object.freeze({ create });
})();

/* Lightweight static navigation controls shared by every generated page. */
(() => {
  "use strict";

  const menu = document.querySelector("[data-mobile-menu]");
  const menuToggle = document.querySelector("[data-mobile-menu-toggle]");
  if (menu && menuToggle) {
    let useNativePopover = typeof menu.showPopover === "function"
      && typeof menu.hidePopover === "function";
    let pointerToggleShouldClose = false;
    menu.dataset.menuMode = useNativePopover ? "popover" : "fallback";

    const isOpen = () => useNativePopover
      ? menu.matches(":popover-open")
      : menu.dataset.menuOpen === "true";
    const setOpenState = (open) => {
      menu.dataset.menuOpen = String(open);
      menuToggle.setAttribute("aria-expanded", String(open));
    };
    let releaseMenuPosition = null;
    const clearMenuPosition = () => {
      releaseMenuPosition?.();
      releaseMenuPosition = null;
    };
    const positionMenu = () => {
      if (!isOpen() || releaseMenuPosition) return;
      releaseMenuPosition = window.BsbArchive.anchorPopover(
        menu, menuToggle, () => closeMenu(), { gap: 8 },
      );
    };
    const closeCompetingSurfaces = () => {
      document.dispatchEvent(new Event("bsb-mobile-menu-open"));
      document.querySelectorAll('[data-filter-toggle][aria-expanded="true"]')
        .forEach((button) => button.click());
    };
    const closeMenu = (restoreFocus = false) => {
      if (useNativePopover && isOpen()) {
        try {
          menu.hidePopover();
        } catch {
          useNativePopover = false;
          menu.dataset.menuMode = "fallback";
        }
      }
      setOpenState(false);
      clearMenuPosition();
      if (restoreFocus && document.activeElement !== menuToggle) menuToggle.focus();
    };
    document.addEventListener("bsb-quarter-sheet-open", () => closeMenu());
    const openMenu = () => {
      closeCompetingSurfaces();
      if (useNativePopover) {
        try {
          menu.showPopover();
        } catch {
          useNativePopover = false;
          menu.dataset.menuMode = "fallback";
        }
      }
      setOpenState(true);
      positionMenu();
      menu.scrollTop = 0;
    };
    menu.addEventListener("toggle", (event) => {
      const open = useNativePopover ? isOpen() : event.newState === "open";
      setOpenState(open);
      if (open) positionMenu();
      else clearMenuPosition();
    });
    document.addEventListener("pointerdown", (event) => {
      pointerToggleShouldClose = event.isPrimary
        && event.button === 0
        && event.composedPath().includes(menuToggle)
        && isOpen();
    }, true);
    menuToggle.addEventListener("pointerdown", (event) => event.stopPropagation());
    menuToggle.addEventListener("click", (event) => {
      const pointerToggleClosed = event.detail > 0 && pointerToggleShouldClose;
      pointerToggleShouldClose = false;
      if (pointerToggleClosed || isOpen()) closeMenu(true);
      else openMenu();
    });
    menu.addEventListener("click", (event) => {
      if (event.target.closest("a[href]")) closeMenu();
    });
    const dismissMenu = (event) => {
      if (isOpen() && !menu.contains(event.target) && !menuToggle.contains(event.target)) {
        closeMenu();
      }
    };
    document.addEventListener("pointerdown", dismissMenu);
    document.addEventListener("focusin", dismissMenu);
    window.addEventListener("pagehide", () => closeMenu());
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && isOpen()) {
        event.preventDefault();
        closeMenu(true);
      }
    });
  }

  const quarterToggle = document.querySelector("[data-quarter-selector]");
  const quarterSheet = document.querySelector("[data-quarter-sheet]");
  if (quarterToggle && quarterSheet) {
    const { phoneLayout, anchorPopover } = window.BsbArchive;
    const current = quarterSheet.querySelector('[aria-current="page"]');
    const close = quarterSheet.querySelector("[data-quarter-sheet-close]");
    let releasePosition = null;

    // Keep the selected year in the sheet without scrolling the card list.
    function revealQuarter() {
      if (quarterSheet.hidden) return;
      const focused = document.activeElement;
      const link = quarterSheet.contains(focused) && focused.matches("a") ? focused : current;
      if (!link) return;
      const rect = link.getBoundingClientRect();
      const year = link.closest(".quarter-sheet__year").querySelector("strong").getBoundingClientRect();
      const top = close.parentElement.getBoundingClientRect().bottom;
      const bottom = quarterSheet.getBoundingClientRect().bottom
        - parseFloat(getComputedStyle(quarterSheet).paddingBottom);
      // Show the year with its quarter when both fit, even on a two-row layout.
      const first = Math.min(year.top, rect.top);
      const last = Math.max(year.bottom, rect.bottom);
      const fits = last - first <= bottom - top;
      const start = fits ? first : rect.top;
      const end = fits ? last : rect.bottom;
      if (start < top - 1 || end > bottom + 1) {
        quarterSheet.scrollTop += (start + end - top - bottom) / 2;
      }
    }
    const resize = new ResizeObserver(revealQuarter);

    function closeSheet(restoreFocus = false) {
      if (quarterSheet.hidden) return;
      quarterSheet.hidden = true;
      quarterToggle.setAttribute("aria-expanded", "false");
      resize.disconnect();
      releasePosition?.();
      releasePosition = null;
      if (restoreFocus) quarterToggle.focus();
    }

    function positionSheet() {
      if (quarterSheet.hidden) return;
      releasePosition?.();
      resize.disconnect();
      if (phoneLayout.matches) {
        releasePosition = null;
        resize.observe(quarterSheet);
        resize.observe(quarterSheet.querySelector(".quarter-sheet__years"));
        revealQuarter();
      } else {
        releasePosition = anchorPopover(quarterSheet, quarterToggle, closeSheet, {
          alignStart: true, onPlace: revealQuarter,
        });
      }
    }

    quarterToggle.addEventListener("click", () => {
      if (!quarterSheet.hidden) return closeSheet(true);
      document.dispatchEvent(new Event("bsb-quarter-sheet-open"));
      quarterToggle.setAttribute("aria-expanded", "true");
      quarterSheet.hidden = false;
      (current || close).focus({ preventScroll: true });
      positionSheet();
    });
    phoneLayout.addEventListener("change", positionSheet);
    close.addEventListener("click", () => closeSheet(true));
    document.addEventListener("bsb-mobile-menu-open", () => closeSheet());
    function dismissOutside(event) {
      if (quarterSheet.hidden || quarterSheet.contains(event.target)
        || quarterToggle.contains(event.target)) return;
      closeSheet();
    }
    document.addEventListener("pointerdown", dismissOutside, true);
    document.addEventListener("focusin", (event) => {
      if (quarterSheet.hidden) return;
      // On WebKit a tap on a button can focus its tabindex="-1" ancestor before click.
      if (event.target.contains(quarterToggle)) return;
      if (quarterSheet.contains(event.target)) revealQuarter();
      else dismissOutside(event);
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !quarterSheet.hidden) {
        event.preventDefault();
        closeSheet(true);
      }
    });
    window.addEventListener("pagehide", () => closeSheet());
  }
})();

/* Standalone-only detail edge navigation.  Normal Safari keeps ownership of
   its native history gesture; the app gesture is deliberately opt-in. */
(() => {
  "use strict";

  function isStandalone() {
    return window.navigator.standalone === true
      || window.matchMedia?.("(display-mode: standalone)").matches === true;
  }

  // The detail layer slides back independently of the mounted result list.
  // Its underlying position is always zero, even when animation is unavailable.
  function detailSlide(surface) {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
    let returning = null;

    function stop() {
      returning?.cancel();
      returning = null;
    }
    reduce.addEventListener("change", stop);

    function position() {
      return returning ? Math.max(0, surface.getBoundingClientRect().left) : 0;
    }

    function move(x) {
      surface.style.transform = `translateX(${x}px)`;
    }

    function release(animate = false) {
      stop();
      const transform = surface.style.transform;
      surface.style.removeProperty("transform");
      if (!animate || !transform || reduce.matches || typeof surface.animate !== "function") return;
      returning = surface.animate(
        [{ transform }, { transform: "translateX(0px)" }],
        { duration: 210, easing: "cubic-bezier(.26,.72,.34,1)" },
      );
      returning.onfinish = (event) => {
        if (returning === event.target) returning = null;
      };
    }

    return { position, stop, move, release };
  }

  function bindDetailGesture({ root, panel, surface, onComplete }) {
    const slide = detailSlide(surface);
    const slop = 8;
    let pointerId = null;
    let startX = 0;
    let startY = 0;
    let offset = 0;
    let dragged = false;
    let backgroundLock = null;

    function setState(value) {
      root.dataset.detailGesture = value;
      panel.dataset.detailGesture = value;
    }
    const lockBackground = () => {
      if (backgroundLock) return;
      backgroundLock = {
        scrollTop: window.scrollY,
        htmlOverflow: document.documentElement.style.overflow,
        bodyOverflow: document.body.style.overflow,
        bodyOverscroll: document.body.style.overscrollBehavior,
      };
      document.documentElement.style.overflow = "hidden";
      document.body.style.overflow = "hidden";
      document.body.style.overscrollBehavior = "none";
    };
    const unlockBackground = () => {
      if (!backgroundLock) return;
      const lock = backgroundLock;
      backgroundLock = null;
      document.documentElement.style.overflow = lock.htmlOverflow;
      document.body.style.overflow = lock.bodyOverflow;
      document.body.style.overscrollBehavior = lock.bodyOverscroll;
      if (window.scrollY !== lock.scrollTop) {
        window.scrollTo({ top: lock.scrollTop, behavior: "auto" });
      }
    };

    function finish(commit = false, animate = true) {
      const id = pointerId;
      pointerId = null;
      if (id !== null && panel.hasPointerCapture?.(id)) panel.releasePointerCapture(id);
      slide.release(!commit && animate);
      if (id === null) return;
      setState(commit ? "commit" : "cancel");
      if (commit) onComplete();
    }

    function interrupt() {
      finish(false, false);
    }

    function syncEdge() {
      const enabled = isStandalone() && !(window.visualViewport?.scale > 1);
      panel.toggleAttribute("data-edge-navigation", enabled);
      if (!enabled && pointerId !== null) interrupt();
    }

    function reset() {
      interrupt();
      dragged = false;
      syncEdge();
      setState("idle");
    }

    function onPointerDown(event) {
      if (!event.isPrimary || pointerId !== null) return;
      dragged = false;
      if (event.pointerType !== "touch" || !panel.hasAttribute("data-edge-navigation")
        || !window.BsbArchive.phoneLayout.matches || panel.hidden || panel.inert) return;
      const edge = 32 + (parseFloat(getComputedStyle(document.documentElement)
        .getPropertyValue("--safe-area-left")) || 0);
      // A second drag can pick up the moving edge at its visible position.
      offset = slide.position();
      if (event.clientX > edge + offset) return;
      if (offset) {
        slide.stop();
        slide.move(offset);
      }
      pointerId = event.pointerId;
      startX = event.clientX;
      startY = event.clientY;
      setState("possible-drag");
    }

    function onPointerMove(event) {
      if (event.pointerId !== pointerId) return;
      const dx = event.clientX - startX;
      const dy = Math.abs(event.clientY - startY);
      if (!dragged && Math.max(Math.abs(dx), dy) <= slop) return;
      if (dx <= dy) {
        finish();
        return;
      }
      if (!dragged) {
        dragged = true;
        setState("dragging");
        try {
          panel.setPointerCapture(event.pointerId);
        } catch {
          // Synthetic events and already released touches cannot be captured.
        }
      }
      slide.move(Math.min(window.innerWidth, Math.max(0, offset + dx - slop)));
      event.preventDefault();
    }

    function onPointerUp(event) {
      if (event.pointerId !== pointerId) return;
      const dx = event.clientX - startX;
      finish(dragged && dx > Math.abs(event.clientY - startY)
        && dx >= Math.max(100, window.innerWidth * 0.3));
    }

    panel.addEventListener("pointerdown", onPointerDown);
    panel.addEventListener("pointermove", onPointerMove, { passive: false });
    panel.addEventListener("pointerup", onPointerUp);
    panel.addEventListener("pointercancel", (event) => {
      if (event.pointerId === pointerId) finish();
    });
    panel.addEventListener("lostpointercapture", (event) => {
      // Transferring implicit capture from a child also bubbles through here.
      if (event.target === panel && event.pointerId === pointerId) finish();
    });
    panel.addEventListener("click", (event) => {
      // Some touch browsers still synthesize a click after a short drag.
      if (!dragged || !event.detail) return;
      dragged = false;
      event.preventDefault();
      event.stopPropagation();
    }, true);
    window.addEventListener("blur", interrupt);
    window.addEventListener("pagehide", interrupt);
    window.addEventListener("resize", interrupt);
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) interrupt();
    });
    window.visualViewport?.addEventListener("resize", syncEdge);
    reset();

    function refreshLock() {
      if (backgroundLock) backgroundLock.scrollTop = window.scrollY;
    }
    return { reset, interrupt, lockBackground, unlockBackground, refreshLock };
  }

  function createDetail(panel, closeDetail) {
    const { appearanceLabel, formatRating, hasEpisodeCount, sourceLabel, escapeHtml: esc } = window.BsbArchive;
    let body;
    let back;
    let context;
    let preview = null;

    // Preserve the same return button through loading, failure and retry.
    function show({ kind, quarter }, content) {
      closeLightbox();
      if (!body) {
        panel.innerHTML = `
          <div class="detail-head"><div class="detail-topbar" role="navigation" aria-label="详情导航">
            <button type="button" class="detail-close" data-detail-close aria-label="返回结果">
              <svg class="detail-close__icon" aria-hidden="true" width="22" height="22" viewBox="0 0 24 24"
                fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
                <path d="M15 4.5 7.5 12l7.5 7.5"/>
              </svg>
              <span class="detail-close__back">返回结果</span>
            </button>
            <p class="detail-topbar__context"></p>
          </div></div>
          <div class="detail-body"></div>`;
        back = panel.querySelector("[data-detail-close]");
        back.addEventListener("click", closeDetail);
        context = panel.querySelector(".detail-topbar__context");
        body = panel.querySelector(".detail-body");
      }
      panel.style.removeProperty("--poster-tint");
      context.textContent = kind;
      if (quarter) {
        const when = document.createElement("time");
        when.dateTime = quarter;
        when.textContent = window.BsbArchive.seasonLabel(quarter);
        context.append(" ", when);
      }
      body.innerHTML = content;
      panel.scrollTop = 0;
    }

    function labelFor(record) {
      const kind = record.media === "MOVIE" ? "剧场版 · 首映" : `TV · ${appearanceLabel(record.appearance)}`;
      return { kind, quarter: record.quarter };
    }

    function closeLightbox() {
      if (!preview) return;
      const { dialog, button, image } = preview;
      preview = null;
      dialog.close();
      button.append(image);
      dialog.remove();
    }

    function openLightbox(record, button, image) {
      if (preview) return;
      const dialog = document.createElement("dialog");
      dialog.className = "cover-lightbox";
      dialog.setAttribute("aria-label", `查看 ${record.preferred_title} 封面`);
      // Reuse the loaded original even with no-store responses or a lost connection.
      preview = { dialog, button, image };
      button.focus({ preventScroll: true });
      dialog.append(image);
      document.body.append(dialog);
      dialog.addEventListener("click", (event) => {
        if (event.target === dialog) closeLightbox();
      });
      dialog.addEventListener("close", () => {
        if (preview?.dialog === dialog) closeLightbox();
      }, { once: true });
      dialog.showModal();
    }

    function bindCover(record, cover, button) {
      // Each request owns only this record's button. A late response cannot
      // replace a different record's image or move its focus.
      const state = button.querySelector(".detail-cover-state");
      function load() {
        const image = new Image(180, 270);
        image.alt = record.preferred_title;
        button.setAttribute("aria-disabled", "true");
        button.setAttribute("aria-label", "封面加载中");
        button.dataset.coverState = "loading";
        state.textContent = "加载中";
        button.onclick = null;
        image.onerror = () => {
          button.disabled = false;
          button.removeAttribute("aria-disabled");
          button.dataset.coverState = "failed";
          button.setAttribute("aria-label", "重新加载封面");
          state.textContent = "封面未加载";
          button.onclick = load;
        };
        image.onload = () => {
          button.replaceChildren(image);
          button.disabled = false;
          button.removeAttribute("aria-disabled");
          button.dataset.coverState = "ready";
          button.setAttribute("aria-label", "查看封面");
          button.dataset.lightbox = "";
          button.onclick = () => openLightbox(record, button, image);
          // The build samples the original once. Older quarters keep the season color.
          const tint = record.cover_tint;
          if (panel.contains(button) && !panel.hidden
            && typeof tint === "string" && /^#[0-9a-f]{6}$/.test(tint)) {
            panel.style.setProperty("--poster-tint", tint);
          }
        };
        image.src = `../${cover}`;
      }
      load();
    }

    function detailList(title, values, className) {
      if (!values.length) return "";
      const items = values.map((value) => `<li>${esc(value)}</li>`).join("");
      return `<section class="detail-section"><h3>${title}</h3><ul class="${className}" role="list">${items}</ul></section>`;
    }

    function showRecord(record) {
      const cover = record.cover || record.cover_url;
      const placeholder = `
        <svg aria-hidden="true" width="28" height="28" viewBox="0 0 24 24" fill="none"
          stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
          <rect x="4" y="2" width="16" height="20" rx="3"/>
          <circle cx="10" cy="8" r="1.5"/>
          <path d="m4 17 4-4 3 3 5-6 4 4"/>
        </svg>`;
      const poster = cover
        ? `<button type="button" class="detail-cover-button" disabled>
            ${placeholder}<span class="detail-cover-state"></span>
            <span class="detail-cover-retry">重新加载</span>
          </button>`
        : `<div class="detail-cover--missing">${placeholder}暂无封面</div>`;
      const original = record.original_title && record.original_title !== record.preferred_title
        ? `<p class="detail-original">${esc(record.original_title)}</p>` : "";
      const rating = formatRating(record.score ?? record.rating_score);
      const count = record.rating_count == null ? "" : `<span>${esc(record.rating_count)} 人评分</span>`;
      const ratingLine = rating === "—"
        ? '<span>暂无评分</span>'
        : `<strong class="detail-score" aria-label="评分 ${rating}">${rating}</strong>${count}`;
      const facts = [
        record.air_date && [record.media === "MOVIE" ? "上映日" : "首播日", record.air_date],
        hasEpisodeCount(record.episode_count) && ["集数", `${record.episode_count} 话`],
        ["来源", sourceLabel(record.source, "未知")],
        record.end_date && ["结束日期", record.end_date],
        record.premiere_quarter && record.premiere_quarter !== record.quarter
          && ["首播季度", window.BsbArchive.seasonLabel(record.premiere_quarter)],
      ].filter(Boolean).map(([name, value]) => `<div><dt>${name}</dt><dd>${esc(value)}</dd></div>`).join("");
      const summary = record.display_summary || record.summary;
      const link = record.bangumi_url || ("https://" + "bgm.tv/subject/" + record.id);
      show(labelFor(record), `
        <div class="detail-hero">
          <div class="detail-titles">
            <h2>${esc(record.preferred_title)}</h2>
            ${original}
          </div>
          ${poster}
          <div class="detail-info">
            <div class="detail-rating">${ratingLine}</div>
            <dl class="detail-facts">${facts}</dl>
          </div>
        </div>
        ${summary ? `<section class="detail-section detail-summary"><h3>简介</h3><p>${esc(summary)}</p></section>` : ""}
        ${detailList("标签", record.allowed_tags, "detail-tags")}
        ${detailList("别名", record.aliases, "detail-aliases")}
        <p class="detail-footer"><span class="detail-id">条目 ${esc(record.id)}</span>
          <a class="text-link" href="${esc(link)}" target="_blank" rel="noreferrer">在 Bangumi 查看 ↗</a></p>`);
      if (cover) bindCover(record, cover, body.querySelector(".detail-cover-button"));
    }

    function showLoading(record) {
      show(labelFor(record), `<div class="detail-notice" role="status">
        <p class="detail-notice__title">${esc(record.preferred_title)}</p>
        <p class="loading-state">正在读取季度详情…</p></div>`);
    }

    function showError(record, retry) {
      const action = retry ? '<button type="button" class="button" data-detail-retry>重新加载</button>' : "";
      const hint = retry ? "请检查网络后重试，或返回结果继续浏览。" : "本机暂无这条记录的完整资料。";
      show(labelFor(record), `<section class="detail-notice">
        <h2>暂时无法加载详情</h2><p class="detail-notice__title">${esc(record.preferred_title)}</p>
        <p>${hint}</p>${action}</section>`);
      body.querySelector("[data-detail-retry]")?.addEventListener("click", () => {
        back.focus({ preventScroll: true });
        retry();
      }, { once: true });
    }

    function showMissing(occurrence, message) {
      show({ kind: occurrence }, `<section class="detail-notice"><h2>播出记录当前不可用</h2>
        <p>${esc(message)} 请返回结果查看其他播出记录。</p></section>`);
    }

    return { showRecord, showLoading, showError, showMissing, closeLightbox };
  }

  // Keep one Tab stop in the footer. The same button moves into reach on
  // a sustained reverse scroll, without changing the length of the page.
  function browseReturn(master, onTop) {
    const slot = document.querySelector("[data-browse-return]");
    if (!slot) return;
    const { phoneLayout } = window.BsbArchive;
    const results = master.querySelector("[data-list-sections]");
    const button = slot.querySelector("button");
    let listBottom = 0;
    let tabbing = false;
    let pivot = 0;
    let idle = 0;

    function reset() {
      pivot = Math.min(listBottom - window.innerHeight, window.scrollY);
      if (!slot.hasAttribute("data-floating")) return;
      clearTimeout(idle);
      slot.removeAttribute("data-floating");
    }
    function measure() {
      if (phoneLayout.matches) {
        const rect = results.getBoundingClientRect();
        slot.hidden = rect.height < window.innerHeight * 1.5;
        // Keep page links and the real footer clear of the shortcut.
        listBottom = rect.bottom + window.scrollY;
      } else {
        slot.hidden = true;
      }
      reset();
    }
    function tuckAway() {
      if (document.activeElement !== button && !button.matches(":active")) reset();
    }
    // The browser bar can change the height during a single swipe.
    function sample() {
      if (slot.hidden) return;
      const y = window.scrollY;
      if (y <= window.innerHeight || y + window.innerHeight >= listBottom || master.inert) return reset();
      if (slot.hasAttribute("data-floating")) {
        pivot = Math.min(pivot, y);
        if (y - pivot >= 16) return reset();
      } else {
        pivot = Math.max(pivot, y);
        if (pivot - y < 48) return;
        if (tabbing || document.activeElement?.matches("input")) return reset();
        pivot = y;
        slot.setAttribute("data-floating", "");
      }
      clearTimeout(idle);
      idle = setTimeout(tuckAway, 2800);
    }

    button.addEventListener("pointerdown", event => {
      // Chromium can blur the new focus target even on a disabled button.
      if (button.disabled) event.preventDefault();
    });
    button.addEventListener("click", event => {
      // Keep just this target in place through a rapid second tap.
      // Otherwise the newly exposed cover underneath opens immediately.
      if (event.detail) {
        button.style.top = button.getBoundingClientRect().top + "px";
        button.disabled = true;
        setTimeout(() => {
          button.disabled = false;
          button.style.removeProperty("top");
        }, 260);
      }
      reset();
      onTop();
    });
    window.addEventListener("pagehide", reset);
    phoneLayout.addEventListener("change", measure);
    // WebKit may scroll on Tab. A subsequent touch can leave the same
    // card focus-visible, so listen for intent instead of inspecting its ring.
    document.addEventListener("keydown", event => {
      if (event.key === "Tab") tabbing = true;
      if (event.key === "Escape") reset();
    });
    const resume = () => { tabbing = false; };
    document.addEventListener("pointerdown", resume, true);
    document.addEventListener("wheel", resume, { passive: true });
    for (const event of ["focusin", "click"]) {
      document.addEventListener(event, e => {
        if (!slot.contains(e.target)) reset();
      }, true);
    }
    const observer = new ResizeObserver(measure);
    observer.observe(master);
    observer.observe(results);
    return { sample, reset };
  }

  // A record survives a change in column count. A scroll offset alone does not.
  function trackPhonePosition(master, state, gesture) {
    const { phoneLayout } = window.BsbArchive;
    let width = window.innerWidth;
    let phone = phoneLayout.matches;
    let anchor = null;
    let pending = 0;
    const topButton = browseReturn(master, () => {
      cancelAnimationFrame(pending);
      pending = 0;
      anchor = null;
      master.closest("[data-archive-app]").focus({ preventScroll: true });
      window.scrollTo({ top: 0, behavior: "instant" });
    });

    function keep(row) {
      const rect = row?.getBoundingClientRect();
      anchor = window.scrollY > 0 && rect && rect.bottom > 0 && rect.top < window.innerHeight
        ? { row, top: rect.top, scroll: window.scrollY }
        : null;
    }

    function sample() {
      if (pending || !phone || width !== window.innerWidth || master.inert) return;
      topButton?.sample();
      if (window.scrollY <= 0) { anchor = null; return; }
      if (anchor && Math.abs(anchor.scroll - window.scrollY) < 1) return;
      if (window.scrollY + window.innerHeight >= document.scrollingElement.scrollHeight - 1) {
        anchor = { end: true, scroll: window.scrollY };
        return;
      }
      // Sample one column, not every row. The second point bridges grid gaps.
      const x = master.getBoundingClientRect().left + 16;
      const y = Math.min(110, window.innerHeight / 3);
      const at = (line) => document.elementFromPoint(x, line)?.closest("[data-record-key]");
      keep(at(y) || at(y + 24));
    }

    function place() {
      if (!anchor || state.workspaceMode === "filter") return;
      if (anchor.end) {
        window.scrollTo({ top: document.scrollingElement.scrollHeight, behavior: "instant" });
        anchor.scroll = window.scrollY;
        return;
      }
      if (!master.contains(anchor.row)) { anchor = null; return; }
      const rect = anchor.row.getBoundingClientRect();
      if (!rect.height) { anchor = null; return; }
      const top = Math.max(72 - rect.height, Math.min(anchor.top, window.innerHeight / 3));
      const delta = rect.top - top;
      if (Math.abs(delta) >= 1) window.scrollBy({ top: delta, behavior: "instant" });
      anchor.scroll = window.scrollY;
      if (state.workspaceMode === "detail") {
        state.listScrollTop = window.scrollY;
        gesture.refreshLock();
      }
    }

    function resize(event) {
      const reflow = width !== window.innerWidth || event.type === "change";
      width = window.innerWidth;
      if (!phone || !phoneLayout.matches) anchor = null;
      phone = phoneLayout.matches;
      if (!reflow || !anchor) return;
      settle(place);
    }

    // Both resize and history traversal may apply a later native scroll.
    // Its temporary offset must not replace the record that we just restored.
    function settle(apply) {
      cancelAnimationFrame(pending);
      apply();
      pending = requestAnimationFrame(() => {
        pending = 0;
        apply();
        topButton?.reset();
      });
    }

    window.addEventListener("scroll", sample, { passive: true });
    window.addEventListener("resize", resize);
    phoneLayout.addEventListener("change", resize);
    // WebKit may coalesce several resizes into the original viewport width.
    window.screen.orientation?.addEventListener("change", resize);
    return {
      restore() {
        if (!phoneLayout.matches || !state.listScrollTop) return;
        const target = state.listScrollTop;
        settle(() => {
          if (target !== window.scrollY) window.scrollTo({ top: target, behavior: "instant" });
        });
      },
      detail() { keep(master.querySelector("[data-record-key].is-selected")); },
      clear() { anchor = null; },
    };
  }

  // Both pages share the same workspace. Only its phone layout is modal.
  function createWorkspace(root, state, closeDetail, closeFilter, renderFilter) {
    const surface = root.querySelector("[data-workspace]");
    const master = root.querySelector(".master-pane");
    const toggle = root.querySelector("[data-filter-toggle]");
    const panels = {
      detail: surface.querySelector("[data-detail-panel]"),
      filter: surface.querySelector("[data-filter-panel]"),
      scope: surface.querySelector("[data-scope-panel]"),
    };
    const detail = createDetail(panels.detail, closeDetail);
    const gesture = bindDetailGesture({ root, panel: panels.detail, surface, onComplete: closeDetail });
    const { phoneLayout } = window.BsbArchive;
    const position = trackPhonePosition(master, state, gesture);
    let modal = null;
    const background = new Set();
    let dismissReturn = null;

    function returnToRecord(row) {
      dismissReturn?.();
      const trigger = row?.querySelector("[data-open-subject]");
      if (!trigger || !master.contains(trigger) || row.hidden || master.inert) return;
      trigger.focus({ preventScroll: true });
      // Keyboard users already have a persistent outline. A pointer return
      // needs a landmark, but must never scroll an offscreen record into view.
      if (document.activeElement !== trigger || trigger.matches(":focus-visible")) return;
      const rect = trigger.getBoundingClientRect();
      if (rect.bottom <= 0 || rect.top >= window.innerHeight) return;

      trigger.dataset.returned = "";
      const events = new AbortController();
      const timer = window.setTimeout(dismiss, 1200);
      function dismiss() {
        window.clearTimeout(timer);
        events.abort();
        delete trigger.dataset.returned;
        dismissReturn = null;
      }
      dismissReturn = dismiss;
      const options = { capture: true, signal: events.signal };
      trigger.addEventListener("blur", dismiss, options);
      root.addEventListener("click", dismiss, options);
      root.addEventListener("input", dismiss, options);
      window.addEventListener("pagehide", dismiss, options);
    }

    function isolateBackground() {
      // Only touch siblings along the workspace path. The card list remains
      // mounted during a swipe, and a nested native dialog stays independent.
      for (let child = surface; child !== document.body; child = child.parentElement) {
        for (const node of child.parentElement.children) {
          if (node === child || node === master || node.inert || node.matches("script, dialog")) continue;
          node.inert = true;
          background.add(node);
        }
      }
    }

    function syncModal(suppressFocus = false) {
      const panel = panels[state.workspaceMode];
      const next = phoneLayout.matches && panel !== panels.scope && !panel.inert ? panel : null;
      if (next === modal) return;
      if (modal) {
        modal.removeAttribute("role");
        modal.removeAttribute("aria-modal");
        modal.removeAttribute("aria-label");
        for (const node of background) node.inert = false;
        background.clear();
        gesture.interrupt();
        gesture.unlockBackground();
      }
      modal = next;
      // The archive loader independently owns the busy/unavailable state.
      master.inert = panels.detail.inert || Boolean(modal);
      if (!modal) return;
      if (modal === panels.detail) {
        state.listScrollTop = window.scrollY;
        position.detail();
      } else {
        position.clear();
      }
      if (modal === panels.filter && !state.filterDraft) {
        window.BsbArchive.beginFilterDraft(state);
        renderFilter();
      }
      isolateBackground();
      modal.setAttribute("role", "dialog");
      modal.setAttribute("aria-modal", "true");
      // Measure after the sheet hides the list. Its pre-open offset is stored separately.
      gesture.lockBackground();
      modal.setAttribute("aria-label", modal === panels.detail ? "作品详情" : "筛选资料");
      if (!suppressFocus) {
        modal.querySelector("[data-detail-close], [data-filter-close]")?.focus({ preventScroll: true });
      }
    }

    function renderVisibility(suppressFocus = false) {
      const mode = state.workspaceMode;
      if (mode !== "scope") dismissReturn?.();
      if (mode !== "detail") detail.closeLightbox();
      for (const [name, panel] of Object.entries(panels)) {
        const hidden = name !== mode;
        if (panel.hidden !== hidden) panel.hidden = hidden;
      }
      if (root.dataset.workspaceMode !== mode) root.dataset.workspaceMode = mode;
      const expanded = String(mode === "filter");
      if (toggle.getAttribute("aria-expanded") !== expanded) toggle.setAttribute("aria-expanded", expanded);
      syncModal(suppressFocus);
    }

    function setAvailable(available) {
      if (!available) {
        position.clear();
        dismissReturn?.();
        detail.closeLightbox();
      }
      panels.detail.inert = !available;
      panels.filter.inert = !available;
      master.inert = !available || Boolean(modal);
      if (!available) syncModal();
    }

    document.addEventListener("keydown", (event) => {
      if (!modal || event.isComposing || event.defaultPrevented || event.altKey || event.metaKey
        || event.ctrlKey || document.querySelector("dialog[open]")) return;
      if (event.key === "Escape") {
        event.preventDefault();
        if (modal === panels.detail) closeDetail();
        else closeFilter();
      } else if (event.key === "Tab") {
        // Re-read on Tab: a loading detail or an edited draft changes its controls.
        const stops = [...modal.querySelectorAll("button:enabled, input:enabled, a[href]")]
          .filter((node) => node.tabIndex >= 0 && node.getClientRects().length);
        if (!stops.length) return;
        const current = stops.indexOf(document.activeElement);
        const next = current < 0 ? (event.shiftKey ? stops.length - 1 : 0)
          : (current + (event.shiftKey ? -1 : 1) + stops.length) % stops.length;
        event.preventDefault();
        const target = stops[next];
        target.focus();
        // The checkbox may be in view while several lines of its label are clipped.
        const option = target.closest(".filter-option");
        if (option && option.offsetHeight <= option.closest(".filter-panel__body").clientHeight) {
          option.scrollIntoView({ block: "nearest", behavior: "instant" });
        }
      }
    });

    phoneLayout.addEventListener("change", () => syncModal());
    return {
      renderVisibility, setAvailable, returnToRecord, restoreListScroll: position.restore,
      resetGesture: gesture.reset,
      detail,
    };
  }

  window.BsbWorkspace = Object.freeze({ create: createWorkspace });
})();

(() => {
  "use strict";

  const archive = window.BsbArchive;
  if (!archive) return;
  const quarterRoot = document.querySelector('[data-page="quarter"][data-archive-app]');
  if (!quarterRoot) return;

  const state = archive.createState({
    scope: { kind: "quarter", value: quarterRoot.dataset.quarter || "" },
  });
  const rows = [...quarterRoot.querySelectorAll(".subject-row")];
  const rowByKey = new Map(rows.map((row) => [row.dataset.recordKey, row]));
  let records = rows.map(cardRecord);
  let recordByKey = new Map(records.map((record) => [record.key, record]));
  const sections = [...quarterRoot.querySelectorAll("[data-list-section]")];
  const scopePanel = quarterRoot.querySelector("[data-scope-panel]");
  const filterPanel = quarterRoot.querySelector("[data-filter-panel]");
  const search = quarterRoot.querySelector("[data-search]");
  const summary = quarterRoot.querySelector("[data-results-summary]");
  const feedback = archive.createResultFeedback(quarterRoot, state, () => {
    clearSelection(true);
    render();
  });
  const renderPager = archive.createPager(quarterRoot, (page) => {
    state.page = page;
    clearSelection(true);
    render();
  }, { continuousOnPhone: true });
  let phase = "idle";
  let pageSizeControl = null;
  let detailHistoryEntry = false;
  const workspace = window.BsbWorkspace.create(
    quarterRoot, state, () => closeDetail(state.selectedOccurrence),
    closeFilterAndRestoreFocus, renderFilterPanel,
  );
  let searchComposing = false;
  let pendingPopstateHashchange = null;

  const esc = archive.escapeHtml;

  function hashFor(record) {
    return `#bgm-${record.id}`;
  }

  function setHash(record, replace, detailEntry = false) {
    const url = new URL(window.location.href);
    url.hash = record ? hashFor(record) : "";
    const historyState = record && detailEntry
      ? { bsbDetailEntry: true, bsbDetailKey: record.key }
      : {};
    if (replace) window.history.replaceState(historyState, "", url);
    else window.history.pushState(historyState, "", url);
  }

  function pageSizeSelect() {
    const root = quarterRoot.querySelector("[data-page-size]");
    if (!root || !window.BsbListbox) return;
    const options = archive.PAGE_SIZES.map((size) => ({ value: String(size), label: String(size) }));
    if (!pageSizeControl) {
      pageSizeControl = window.BsbListbox.create(root, {
        label: "每页数量",
        options,
        value: String(state.pageSize),
        onChange: (value) => {
          state.pageSize = archive.writePageSize(value);
          state.page = 1;
          clearSelection(true);
          render();
          pageSizeSelect();
        },
      });
    } else {
      pageSizeControl.setValue(String(state.pageSize));
    }
  }

  function scopeText(result) {
    const counts = archive.scopeCounts(records);
    const filters = [];
    if (state.query) filters.push(`搜索“${state.query}”`);
    if (state.filters.sources.length) filters.push(`来源 ${state.filters.sources.length}`);
    if (state.filters.tags.length) filters.push(`标签 ${state.filters.tags.length}`);
    if (state.filters.sections.length) filters.push(`分区 ${state.filters.sections.length}`);
    return { counts, filters, result };
  }

  function renderScope(result) {
    if (!scopePanel) return;
    const info = scopeText(result);
    scopePanel.innerHTML = `<p class="workspace-panel__code">播出概览</p>
      <h2>${esc(state.scope.value)}</h2>

      <dl class="scope-facts"><div><dt>电视动画</dt><dd>${info.counts.tv}</dd></div>
      <div><dt>剧场版</dt><dd>${info.counts.movie}</dd></div>
      <div><dt>首播</dt><dd>${info.counts.premiere}</dd></div>
      <div><dt>续播</dt><dd>${info.counts.continuing}</dd></div></dl>
      <p class="workspace-panel__summary" data-scope-summary>${info.filters.length ? esc(info.filters.join(" · ")) : "当前没有额外筛选"}</p>`;
  }

  function renderScopeSummary(result) {
    const summaryNode = scopePanel?.querySelector("[data-scope-summary]");
    if (!summaryNode) return;
    const filters = [];
    if (state.query) filters.push(`搜索“${state.query}”`);
    if (state.filters.sources.length) filters.push(`来源 ${state.filters.sources.length}`);
    if (state.filters.tags.length) filters.push(`标签 ${state.filters.tags.length}`);
    if (state.filters.sections.length) filters.push(`分区 ${state.filters.sections.length}`);
    const text = filters.length ? filters.join(" · ") : "当前没有额外筛选";
    if (summaryNode.textContent !== text) summaryNode.textContent = text;
  }

  function updateRowSelection(recordKey, selected) {
    const row = rowByKey.get(recordKey);
    if (!row) return;
    if (row.classList.contains("is-selected") !== selected) {
      row.classList.toggle("is-selected", selected);
    }
    const button = row.querySelector("[data-open-subject]");
    const expanded = String(selected && !row.hidden);
    if (button?.getAttribute("aria-expanded") !== expanded) {
      button?.setAttribute("aria-expanded", expanded);
    }
  }

  function renderRows(result, { preserveUnmatchedOrder = false } = {}) {
    const visibleRecords = archive.phoneLayout.matches ? result.all : result.pageRecords;
    const visible = new Set(visibleRecords.map((record) => record.key));
    const position = new Map(result.all.map((record, index) => [record.key, index + 1]));
    for (const section of sections) {
      const media = section.dataset.listSection === "movie" ? "MOVIE" : "TV";
      const appearance = section.dataset.appearanceSection;
      const sectionRecords = records.filter((record) => (
        record.media === media
        && (appearance === "all" || record.appearance === appearance)
      ));
      const orderedKeys = new Set(result.all.filter((record) => (
        record.media === media
        && (appearance === "all" || record.appearance === appearance)
      )).map((record) => record.key));
      const list = section.querySelector("[data-list]");
      const remainder = preserveUnmatchedOrder
        ? [...(list?.children || [])]
          .map((row) => recordByKey.get(row.dataset.recordKey))
          .filter((record) => record && !orderedKeys.has(record.key))
        : sectionRecords.filter((record) => !orderedKeys.has(record.key));
      const orderedRecords = [
        ...result.all.filter((record) => (
          record.media === media
          && (appearance === "all" || record.appearance === appearance)
        )),
        ...remainder,
      ];
      archive.reconcileChildren(
        list,
        orderedRecords.map((record) => rowByKey.get(record.key)).filter(Boolean),
      );
    }
    for (const row of rows) {
      const record = recordByKey.get(row.dataset.recordKey);
      const show = record && visible.has(record.key);
      if (row.hidden === Boolean(show)) row.hidden = !show;
      const selected = Boolean(record && state.selectedOccurrence === record.key);
      if (row.classList.contains("is-selected") !== selected) {
        row.classList.toggle("is-selected", selected);
      }
      const button = row.querySelector("[data-open-subject]");
      const expanded = String(Boolean(show && selected));
      if (button?.getAttribute("aria-expanded") !== expanded) {
        button?.setAttribute("aria-expanded", expanded);
      }
      const sequence = row.querySelector(".subject-row__sequence");
      const number = String(position.get(record?.key) || 0).padStart(3, "0");
      if (sequence && sequence.textContent !== number) sequence.textContent = number;
    }
    for (const section of sections) {
      const media = section.dataset.listSection;
      const appearance = section.dataset.appearanceSection;
      const count = result.all.filter((record) =>
        (record.media === (media === "movie" ? "MOVIE" : "TV"))
        && (appearance === "all" || record.appearance === appearance)).length;
      const hidden = state.media !== media || count === 0;
      if (section.hidden !== hidden) section.hidden = hidden;
      const counter = section.querySelector("[data-section-count]");
      const countText = String(count).padStart(2, "0");
      if (counter && counter.textContent !== countText) counter.textContent = countText;
    }
    if (summary) {
      const total = records.filter(
        (record) => record.media === (state.media === "movie" ? "MOVIE" : "TV"),
      ).length;
      const text = archive.phoneLayout.matches
        ? `${result.total} / ${total} 部`
        : `${result.total} / ${total} 部 · 第 ${result.page} / ${result.pageCount} 页`;
      const label = phase === "loading" ? `${result.total} 部 · 正在读取详情…` : text;
      if (summary.textContent !== label) summary.textContent = label;
    }
    feedback.showEmpty(result.total === 0);
    archive.setResultMotionGroups(quarterRoot, sections.map((section) => {
      const media = section.dataset.listSection === "movie" ? "MOVIE" : "TV";
      const appearance = section.dataset.appearanceSection;
      return visibleRecords
        .filter((record) => record.media === media
          && (appearance === "all" || record.appearance === appearance))
        .map((record) => rowByKey.get(record.key))
        .filter(Boolean);
    }));
  }

  function render({ suppressFocus = false } = {}) {
    quarterRoot.dataset.viewMode = state.viewMode;
    const result = archive.applyPipeline(records, state);
    state.page = result.page;
    renderRows(result);
    renderScope(result);
    feedback.renderChips();
    renderPager(result);
    workspace.renderVisibility(suppressFocus);
    const sortButton = quarterRoot.querySelector("[data-sort-toggle]");
    if (sortButton) sortButton.textContent = archive.SORTS[state.sort];
    quarterRoot.querySelectorAll("[data-media-mode]").forEach((button) => {
      button.setAttribute("aria-selected", String(button.dataset.mediaMode === state.media));
    });
    quarterRoot.querySelectorAll("[data-view-mode]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.viewMode === state.viewMode));
    });
    const filterButton = quarterRoot.querySelector("[data-filter-toggle]");
    if (filterButton) {
      filterButton.querySelector("[data-filter-count]").textContent = filterCount() ? `(${filterCount()})` : "";
    }
    if (sortButton) sortButton.setAttribute("aria-expanded", String(quarterRoot.querySelector("[data-sort-popover]")?.hidden === false));
  }

  function renderSearchResults() {
    if (!search || state.query === search.value) return;
    const previousSelection = state.selectedOccurrence;
    state.query = search.value;
    state.page = 1;
    clearSelection(true);
    if (previousSelection) updateRowSelection(previousSelection, false);
    const result = archive.applyPipeline(records, state);
    state.page = result.page;
    renderRows(result, { preserveUnmatchedOrder: true });
    renderScopeSummary(result);
    feedback.updateQuery();
    renderPager(result);
    workspace.renderVisibility();
  }

  function filterCount() {
    return state.filters.sources.length + state.filters.tags.length + state.filters.sections.length;
  }

  function discardFilterDraft() {
    state.filterDraft = null;
  }

  function cancelMobileFilterForHistoryTraversal() {
    if (!archive.phoneLayout.matches || state.workspaceMode !== "filter") return false;
    discardFilterDraft();
    state.workspaceMode = "scope";
    workspace.renderVisibility();
    return true;
  }

  function clearSelection(removeHash = false) {
    detailHistoryEntry = false;
    state.selectedSubjectId = null;
    state.selectedOccurrence = null;
    state.workspaceMode = "scope";
    if (removeHash) setHash(null, true);
  }

  function closeFilter() {
    const result = archive.applyPipeline(records, state);
    const selected = archive.selectedRecord(records, state.selectedSubjectId, state.selectedOccurrence);
    if (selected && result.all.some((record) => record.key === selected.key)) {
      state.workspaceMode = "detail";
    } else {
      clearSelection(true);
    }
  }

  function closeFilterAndRestoreFocus(applyDraft = false) {
    archive.withResultMotion("filter", quarterRoot, () => {
      if (applyDraft && archive.commitFilterDraft(state, search)) {
        clearSelection(true);
      } else {
        discardFilterDraft();
        closeFilter();
      }
      render();
    });
    quarterRoot.querySelector("[data-filter-toggle]")?.focus({ preventScroll: true });
    workspace.restoreListScroll();
  }

  function selectRecord(record, { replace = false, writeHistory = true, suppressFocus = false } = {}) {
    if (!record) return;
    const hadSelection = state.selectedOccurrence !== null;
    const previousSelection = state.selectedOccurrence;
    const nextDetailHistoryEntry = hadSelection
      ? detailHistoryEntry
      : replace
        ? window.history.state?.bsbDetailEntry === true
        : true;
    state.selectedSubjectId = record.id;
    state.selectedOccurrence = record.key;
    state.workspaceMode = "detail";
    workspace.resetGesture();
    if (writeHistory) {
      if (hadSelection) setHash(record, true, nextDetailHistoryEntry);
      else setHash(record, replace, nextDetailHistoryEntry);
    }
    detailHistoryEntry = nextDetailHistoryEntry;
    showDetail(record);
    if (replace) {
      render({ suppressFocus });
    } else {
      if (previousSelection && previousSelection !== record.key) {
        updateRowSelection(previousSelection, false);
      }
      updateRowSelection(record.key, true);
      workspace.renderVisibility();
    }
  }

  function closeDetail(recordKey) {
    const currentHash = window.location.hash === hashFor({ id: state.selectedSubjectId });
    const previousSelection = state.selectedOccurrence;
    if (detailHistoryEntry && currentHash) {
      detailHistoryEntry = false;
      clearSelection(false);
      if (previousSelection) updateRowSelection(previousSelection, false);
      workspace.renderVisibility();
      workspace.returnToRecord(rowByKey.get(recordKey));
      workspace.restoreListScroll();
      window.history.back();
      return;
    }
    clearSelection(true);
    if (previousSelection) updateRowSelection(previousSelection, false);
    workspace.renderVisibility();
    workspace.returnToRecord(rowByKey.get(recordKey));
    workspace.restoreListScroll();
  }

  function openHash({ suppressFocusAndScroll = false, preserveHistory = false } = {}) {
    const match = window.location.hash.match(/^#bgm-(\d+)$/);
    if (!match || !records.length) {
      if (!match && state.selectedOccurrence !== null) {
        const previousKey = state.selectedOccurrence;
        clearSelection(false);
        updateRowSelection(previousKey, false);
        workspace.renderVisibility();
        if (!suppressFocusAndScroll) workspace.returnToRecord(rowByKey.get(previousKey));
      }
      if (!match && state.selectedOccurrence === null && !suppressFocusAndScroll) {
        workspace.restoreListScroll();
      }
      return;
    }
    const candidate = archive.selectedRecord(records, Number(match[1]));
    if (!candidate) {
      if (preserveHistory) {
        const previousKey = state.selectedOccurrence;
        clearSelection(false);
        if (previousKey) updateRowSelection(previousKey, false);
        workspace.renderVisibility();
      } else {
        setHash(null, true);
      }
      return;
    }
    state.media = candidate.media === "MOVIE" ? "movie" : "tv";
    archive.normalizeFiltersForMedia(state, records);
    const result = archive.applyPipeline(records, state);
    const index = result.all.findIndex((record) => record.key === candidate.key);
    if (index >= 0) state.page = Math.floor(index / state.pageSize) + 1;
    selectRecord(candidate, {
      replace: true, writeHistory: !preserveHistory, suppressFocus: suppressFocusAndScroll,
    });
  }

  function bindControls() {
    pageSizeSelect();
    let closeSortPopover = () => {};
    search?.addEventListener("compositionstart", () => { searchComposing = true; });
    search?.addEventListener("compositionend", () => {
      searchComposing = false;
      renderSearchResults();
    });
    search?.addEventListener("input", (event) => {
      if (searchComposing || event.isComposing) return;
      renderSearchResults();
    });
    quarterRoot.querySelectorAll("[data-media-mode]").forEach((button) => {
      button.addEventListener("click", () => {
        closeSortPopover();
        archive.withResultMotion("media", quarterRoot, () => {
          state.media = button.dataset.mediaMode === "movie" ? "movie" : "tv";
          discardFilterDraft();
          archive.normalizeFiltersForMedia(state, records);
          state.page = 1;
          clearSelection(true);
          renderFilterPanel();
          render();
        });
      });
    });
    quarterRoot.querySelectorAll("[data-view-mode]").forEach((button) => {
      button.addEventListener("click", () => {
        closeSortPopover();
        archive.withResultMotion("view-mode", quarterRoot, () => {
          state.viewMode = archive.writeViewMode(button.dataset.viewMode);
          quarterRoot.dataset.viewMode = state.viewMode;
          quarterRoot.querySelectorAll("[data-view-mode]").forEach((viewButton) => {
            viewButton.setAttribute(
              "aria-pressed",
              String(viewButton.dataset.viewMode === state.viewMode),
            );
          });
        });
      });
    });
    const sortButton = quarterRoot.querySelector("[data-sort-toggle]");
    const sortPopover = quarterRoot.querySelector("[data-sort-popover]");
    let releasePosition;
    closeSortPopover = (restoreFocus = false) => {
      if (!sortPopover || sortPopover.hidden) return;
      sortPopover.hidden = true;
      releasePosition?.();
      sortButton?.setAttribute("aria-expanded", "false");
      if (restoreFocus) sortButton?.focus();
    };
    const openSortPopover = (focusOption = false) => {
      if (!sortPopover) return;
      sortPopover.hidden = false;
      sortButton?.setAttribute("aria-expanded", "true");
      sortPopover.replaceChildren(...Object.entries(archive.SORTS).map(([value, label]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.setAttribute("role", "menuitemradio");
        button.textContent = label;
        button.setAttribute("aria-checked", String(state.sort === value));
        button.addEventListener("click", () => {
          archive.withResultMotion("sort", quarterRoot, () => {
            state.sort = value;
            state.page = 1;
            closeSortPopover(true);
            clearSelection(true);
            render();
          });
        });
        return button;
      }));
      releasePosition = archive.anchorPopover(sortPopover, sortButton, closeSortPopover);
      if (focusOption) sortPopover.querySelector('[aria-checked="true"]')?.focus();
    };
    sortPopover?.addEventListener("keydown", (event) => {
      const items = [...sortPopover.querySelectorAll('[role="menuitemradio"]')];
      if (!items.length) return;
      const currentIndex = Math.max(0, items.indexOf(document.activeElement));
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const offset = event.key === "ArrowDown" ? 1 : -1;
        items[(currentIndex + offset + items.length) % items.length].focus();
      } else if (event.key === "Home" || event.key === "End") {
        event.preventDefault();
        items[event.key === "Home" ? 0 : items.length - 1].focus();
      } else if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        document.activeElement?.click();
      } else if (event.key === "Escape") {
        event.preventDefault();
        closeSortPopover(true);
      }
    });
    sortButton?.addEventListener("click", (event) => {
      if (!sortPopover) return;
      if (sortPopover.hidden) openSortPopover(event.detail === 0);
      else closeSortPopover(true);
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && sortPopover && !sortPopover.hidden) {
        event.preventDefault();
        closeSortPopover(true);
      }
    });
    document.addEventListener("pointerdown", (event) => {
      if (sortPopover && !sortPopover.hidden && !sortPopover.contains(event.target) && event.target !== sortButton) {
        closeSortPopover();
      }
    });
    document.addEventListener("bsb-quarter-sheet-open", () => closeSortPopover());
    document.addEventListener("bsb-mobile-menu-open", () => closeSortPopover());
    window.addEventListener("scroll", () => closeSortPopover(), { passive: true });
    quarterRoot.querySelector("[data-filter-toggle]")?.addEventListener("click", () => {
      closeSortPopover();
      if (state.workspaceMode === "filter") {
        closeFilterAndRestoreFocus(false);
      } else {
        if (archive.phoneLayout.matches) state.listScrollTop = window.scrollY;
        archive.beginFilterDraft(state);
        state.workspaceMode = "filter";
      }
      renderFilterPanel();
      render();
    });
    rows.forEach((row) => row.querySelector("[data-open-subject]")?.addEventListener("click", () => {
      selectRecord(recordByKey.get(row.dataset.recordKey));
    }));
    archive.phoneLayout.addEventListener("change", () => render());
    window.addEventListener("popstate", () => {
      const filterClosed = cancelMobileFilterForHistoryTraversal();
      const pending = { url: window.location.href };
      pendingPopstateHashchange = pending;
      window.setTimeout(() => {
        if (pendingPopstateHashchange === pending) pendingPopstateHashchange = null;
      }, 0);
      openHash({
        suppressFocusAndScroll: filterClosed,
        preserveHistory: filterClosed,
      });
    });
    window.addEventListener("hashchange", (event) => {
      if (pendingPopstateHashchange?.url === event.newURL) {
        pendingPopstateHashchange = null;
        return;
      }
      pendingPopstateHashchange = null;
      openHash();
    });
  }

  function renderFilterPanel() {
    archive.renderFilterEditor({
      panel: filterPanel, state, records, search,
      onChange(clearAll) {
        if (clearAll) clearSelection(true);
        render();
      },
      onClose: closeFilterAndRestoreFocus,
    });
  }

  // The generated rows already contain the browse projection. Full facts,
  // cover URLs and descriptions always come from the versioned quarter file.
  function cardRecord(row) {
    const data = row.dataset;
    return {
      key: data.recordKey,
      id: Number(data.subjectId),
      quarter: data.quarter,
      media: data.media.toUpperCase(),
      appearance: data.appearance,
      preferred_title: row.querySelector(".subject-row__title").textContent,
      search: archive.normalize(data.searchText),
      source: data.source,
      allowed_tags: data.tags ? data.tags.split("|") : [],
      score: data.score ? Number(data.score) : null,
      rating_count: data.ratingCount ? Number(data.ratingCount) : null,
      air_date: data.airDate || null,
    };
  }

  function showDetail(record) {
    if (phase === "ready") workspace.detail.showRecord(record);
    else if (phase === "failed") workspace.detail.showError(record, load);
    else workspace.detail.showLoading(record);
  }

  const notice = document.createElement("div");
  notice.className = "quarter-notice";
  notice.hidden = true;
  notice.innerHTML = `<span role="status">暂时无法读取详情，可以继续浏览本季作品。</span>
    <button type="button" class="button" data-quarter-retry>重新加载</button>`;
  summary.after(notice);
  notice.querySelector("button").addEventListener("click", () => {
    search.focus({ preventScroll: true });
    void load();
  });

  let pendingLink = Boolean(window.location.hash);
  function presentQuarter() {
    notice.hidden = phase !== "failed";
    render();
    if (state.selectedOccurrence) {
      // Selection can change while the single shared request is in flight.
      showDetail(recordByKey.get(state.selectedOccurrence));
    } else if (pendingLink && state.workspaceMode === "scope") {
      openHash();
    }
    pendingLink = false;
  }

  function matchesPage(payload, next, byKey) {
    if (payload.quarter !== state.scope.value || next.length !== rows.length
      || next.length !== byKey.size || !Array.isArray(payload.tv?.premiere)
      || !Array.isArray(payload.tv?.continuing) || !Array.isArray(payload.movie?.premiere)) return false;
    return next.every((record) => {
      const row = rowByKey.get(record.key);
      return row && record.key === archive.recordKey(record)
        && record.media === row.dataset.media.toUpperCase()
        && typeof record.preferred_title === "string" && record.preferred_title.trim();
    });
  }

  async function load() {
    if (phase === "loading") return;
    const first = phase === "idle";
    phase = "loading";
    const placeholder = first ? window.setTimeout(presentQuarter, 180) : null;
    if (!first) presentQuarter();
    try {
      const response = await fetch(quarterRoot.dataset.dataUrl, { credentials: "same-origin" });
      if (!response.ok) throw new Error("data unavailable");
      const payload = await response.json();
      const next = archive.recordsFromQuarter(payload);
      const byKey = new Map(next.map((record) => [record.key, record]));
      if (!matchesPage(payload, next, byKey)) throw new Error("quarter does not match the page");
      records = next;
      recordByKey = byKey;
      phase = "ready";
    } catch {
      phase = "failed";
    }
    window.clearTimeout(placeholder);
    presentQuarter();
    if (phase === "ready") archive.releaseBrowsePrepaint(quarterRoot, state.viewMode);
  }

  // The saved first-paint style must not override a live grid switch while
  // the data request is pending. Hydration still signals a complete payload.
  quarterRoot.dataset.viewMode = state.viewMode;
  delete document.documentElement.dataset.browseViewMode;
  bindControls();
  rows.forEach((row) => {
    archive.bindBrowseCover(row.querySelector(".subject-row__cover img"), row.querySelector(".subject-row__cover"));
  });
  void load();
  archive.playQuarterArrival(quarterRoot, rows);
})();

(() => {
  "use strict";

  const archive = window.BsbArchive;
  if (!archive) return;
  const root = document.querySelector('[data-page="archive"][data-archive-app]');
  if (!root) return;
  const DEFAULT_ARCHIVE_PAGE_SIZE = 20;
  const MAX_ARCHIVE_QUERY_LENGTH = 160;
  const MAX_ARCHIVE_FILTER_VALUE_LENGTH = 80;
  const MAX_ARCHIVE_FILTER_VALUES = 64;
  const MAX_ARCHIVE_SEARCH_LENGTH = 20000;
  const MAX_ARCHIVE_PAGE = 1000000;
  const ARCHIVE_HASH_PATTERN = /^#bgm-([1-9]\d{0,15})$/;
  const ARCHIVE_OCCURRENCE_PATTERN = /^\d{4}-(?:01|04|07|10)\.(?:premiere|continuing)$/;
  const ARCHIVE_FILTER_PARAMETERS = {
    sources: "source", tags: "tag", sections: "section",
  };

  const selectors = {
    quarter: root.querySelector("[data-archive-quarter-selector]"),
    year: root.querySelector("[data-archive-year-selector]"),
    range: root.querySelector("[data-archive-range-selector]"),
    local: root.querySelector("[data-archive-local-selector]"),
    localStatus: root.querySelector("[data-local-status]"),
    browser: root.querySelector("[data-archive-browser]"),
    list: root.querySelector("[data-list-sections]"),
    pending: root.querySelector("[data-archive-pending]"),
    recovery: root.querySelector("[data-archive-recovery]"),
    scopeLabel: root.querySelector("[data-archive-scope-label]"),
    search: root.querySelector("[data-search]"),
    summary: root.querySelector("[data-results-summary]"),
    noResults: root.querySelector("[data-no-results]"),
    activeFilters: root.querySelector("[data-active-filters]"),
    scopePanel: root.querySelector("[data-scope-panel]"),
    filterPanel: root.querySelector("[data-filter-panel]"),
    sortPopover: root.querySelector("[data-sort-popover]"),
  };
  const state = archive.createState({ scope: { kind: "year", value: "" } });
  const initialArchivePageSize = state.pageSize;
  let index = null;
  let records = [];
  const listSections = new Map();
  const rowByKey = new Map();
  const recordByKey = new Map();
  const eagerRowKeys = new Set();
  // state.scope is the requested scope. The loaded scope names the records
  // that actually belong to it, even while another scope is pending.
  const scopeLoad = { intent: 0, phase: "idle", loaded: null, retry: null };
  const detailByQuarter = new Map();
  let localCoverage = null;
  let localIssue = "";
  let indexPromise = null;
  let detailRequest = 0;
  let closeSortPopover = () => {};
  let yearControl = null;
  let pageSizeControl = null;
  let pageSizeUrlExplicit = false;
  let detailHistoryEntry = false;
  const workspace = window.BsbWorkspace.create(
    root, state, closeDetail,
    closeFilterAndRestoreFocus, renderFilterPanel,
  );
  let entrancePlayed = false;
  const feedback = archive.createResultFeedback(root, state, () => {
    clearSelection(false);
    render();
    writeArchiveUrl();
  });
  const renderPager = archive.createPager(root, (page) => {
    state.page = page;
    clearSelection(false);
    render();
    writeArchiveUrl();
  });
  let searchComposing = false;
  let pendingPopstateHashchange = null;
  let locationStateReady = false;

  const esc = archive.escapeHtml;

  function boundedArchiveText(value, limit) {
    return Array.from(String(value ?? "").replace(/[\u0000-\u001f\u007f]/g, ""))
      .slice(0, limit)
      .join("");
  }

  function singleUrlParameter(params, name) {
    const values = params.getAll(name);
    return values.length === 1 ? values[0] : null;
  }

  function occurrenceToken(record) {
    const quarter = String(record?.quarter || "");
    const appearance = String(record?.appearance || "");
    const token = `${quarter}.${appearance}`;
    return ARCHIVE_OCCURRENCE_PATTERN.test(token) ? token : "";
  }

  function validArchiveSort(sort) {
    return Object.prototype.hasOwnProperty.call(archive.SORTS, sort);
  }

  function validArchiveFilterValue(value) {
    return Array.from(value).length <= MAX_ARCHIVE_FILTER_VALUE_LENGTH
      && !/[\u0000-\u001f\u007f]/.test(value);
  }

  // The codecs take an explicit URL and applied values. History and selection
  // stay in the controller, and media availability is checked once data loads.
  function archiveUrlForState(url, applied, { pageSizeExplicit, subjectId, occurrence }) {
    const result = new URL(url);
    const params = new URLSearchParams();
    if (applied.scope.kind === "year" && /^\d{4}$/.test(String(applied.scope.value))) {
      params.set("year", String(applied.scope.value));
    } else if (applied.scope.kind === "range") {
      const range = applied.scope.value;
      if (/^\d{4}$/.test(String(range?.from)) && /^\d{4}$/.test(String(range?.to))) {
        params.set("from", String(range.from));
        params.set("to", String(range.to));
      }
    } else if (applied.scope.kind === "local") {
      params.set("local", "1");
    }

    const query = boundedArchiveText(applied.query, MAX_ARCHIVE_QUERY_LENGTH);
    if (query) params.set("q", query);
    if (applied.media === "movie") params.set("media", "movie");
    if (validArchiveSort(applied.sort) && applied.sort !== "score-desc") {
      params.set("sort", applied.sort);
    }
    let remainingFilterValues = MAX_ARCHIVE_FILTER_VALUES;
    for (const [group, parameter] of Object.entries(ARCHIVE_FILTER_PARAMETERS)) {
      const values = [...new Set(applied.filters[group] || [])]
        .filter((value) => String(value) && validArchiveFilterValue(String(value)))
        .sort()
        .slice(0, remainingFilterValues);
      values.forEach((value) => params.append(parameter, String(value)));
      remainingFilterValues -= values.length;
    }
    const page = Math.floor(Number(applied.page));
    if (Number.isFinite(page) && page > 1 && page <= MAX_ARCHIVE_PAGE) {
      params.set("page", String(page));
    }
    const pageSize = Number(applied.pageSize);
    if (archive.PAGE_SIZES.includes(pageSize)
      && (pageSize !== DEFAULT_ARCHIVE_PAGE_SIZE || pageSizeExplicit)) {
      params.set("size", String(pageSize));
    }

    if (occurrence && ARCHIVE_OCCURRENCE_PATTERN.test(occurrence)) {
      params.set("occ", occurrence);
    }
    result.search = params.toString();
    const selectedId = Number(subjectId);
    result.hash = Number.isSafeInteger(selectedId) && selectedId > 0
      ? `#bgm-${selectedId}`
      : "";
    return result.search.length <= MAX_ARCHIVE_SEARCH_LENGTH ? result : null;
  }

  function decodeArchiveAppliedState(url, preferredPageSize) {
    const params = url.searchParams;
    const withinLimit = url.search.length <= MAX_ARCHIVE_SEARCH_LENGTH;
    const only = (name) => withinLimit ? singleUrlParameter(params, name) : null;
    const sort = only("sort");
    const page = only("page");
    const size = only("size");
    const pageSizeExplicit = size !== null && archive.PAGE_SIZES.includes(Number(size));
    const pageSize = pageSizeExplicit
      ? Number(size)
      : withinLimit && params.has("size") ? DEFAULT_ARCHIVE_PAGE_SIZE : preferredPageSize;
    const filters = { sources: [], tags: [], sections: [] };
    if (withinLimit) {
      const entries = Object.entries(ARCHIVE_FILTER_PARAMETERS);
      const count = entries.reduce((total, [, name]) => total + params.getAll(name).length, 0);
      if (count <= MAX_ARCHIVE_FILTER_VALUES) {
        for (const [group, name] of entries) {
          filters[group] = [...new Set(params.getAll(name).filter(validArchiveFilterValue))].sort();
        }
      }
    }
    return {
      applied: {
        query: boundedArchiveText(only("q"), MAX_ARCHIVE_QUERY_LENGTH),
        media: only("media") === "movie" ? "movie" : "tv",
        sort: validArchiveSort(sort) ? sort : "score-desc",
        page: page && /^\d{1,7}$/.test(page) && Number(page) <= MAX_ARCHIVE_PAGE
          ? Number(page)
          : 1,
        pageSize,
        filters,
      },
      pageSizeExplicit,
    };
  }

  function decodeArchiveDetail(url) {
    const hash = url.hash.match(ARCHIVE_HASH_PATTERN);
    const token = url.search.length <= MAX_ARCHIVE_SEARCH_LENGTH
      ? singleUrlParameter(url.searchParams, "occ")
      : "";
    return {
      subjectId: hash ? Number(hash[1]) : null,
      occurrence: token && ARCHIVE_OCCURRENCE_PATTERN.test(token) ? token : "",
    };
  }

  function decodeArchiveScope(url, archiveIndex) {
    const params = url.searchParams;
    if (url.search.length <= MAX_ARCHIVE_SEARCH_LENGTH
      && singleUrlParameter(params, "local") === "1") return { kind: "local", value: "" };
    const year = singleUrlParameter(params, "year");
    if (/^\d{4}$/.test(year || "") && (!archiveIndex || archiveIndex.years.includes(Number(year)))) {
      return { kind: "year", value: year };
    }
    const from = singleUrlParameter(params, "from");
    const to = singleUrlParameter(params, "to");
    if (/^\d{4}$/.test(from || "") && /^\d{4}$/.test(to || "")) {
      return { kind: "range", value: normalRange(from, to) };
    }
    const years = archiveIndex?.years || [];
    const latest = String(archiveIndex?.latest_quarter || "").slice(0, 4)
      || (years.length ? String(Math.max(...years)) : "");
    return { kind: "year", value: latest };
  }

  function writeArchiveUrl({
    replace = false,
    record = null,
    hashId = null,
    occurrence = "",
    detailEntry = false,
  } = {}) {
    if (!locationStateReady) return false;
    const url = archiveUrlForState(window.location.href, state, {
      pageSizeExplicit: pageSizeUrlExplicit,
      subjectId: record ? record.id : hashId,
      occurrence: record ? occurrenceToken(record) : occurrence,
    });
    if (!url) return false;
    if (!replace && url.href === window.location.href) return false;
    const historyState = record && detailEntry
      ? { bsbDetailEntry: true, bsbDetailKey: record.key }
      : {};
    if (replace && url.href === window.location.href) {
      let sameHistoryState = false;
      try {
        sameHistoryState = JSON.stringify(window.history.state) === JSON.stringify(historyState);
      } catch {
        sameHistoryState = false;
      }
      if (sameHistoryState) return false;
    }
    if (replace) window.history.replaceState(historyState, "", url);
    else window.history.pushState(historyState, "", url);
    return true;
  }

  function setDetailHash(record, replace, detailEntry = false) {
    writeArchiveUrl({ replace, record, detailEntry });
  }

  function writeCurrentArchiveUrl({ replace = false } = {}) {
    const selected = state.selectedOccurrence
      ? recordByKey.get(state.selectedOccurrence)
      : null;
    const visible = selected
      && archive.applyPipeline(records, state).all.some((record) => record.key === selected.key);
    if (selected && !visible) {
      const workspaceMode = state.workspaceMode;
      clearSelection(false);
      state.workspaceMode = workspaceMode;
    }
    writeArchiveUrl({
      replace,
      record: visible ? selected : null,
      detailEntry: Boolean(visible && detailHistoryEntry),
    });
  }

  function readAppliedState(url) {
    const { applied, pageSizeExplicit } = decodeArchiveAppliedState(url, initialArchivePageSize);
    Object.assign(state, applied);
    pageSizeUrlExplicit = pageSizeExplicit;
    locationStateReady = true;
  }

  function restoreAppliedState(url) {
    clearSelection(false);
    readAppliedState(url);
    archive.normalizeFiltersForMedia(state, records);
    discardFilterDraft();
    if (selectors.search) selectors.search.value = state.query;
    pageSizeControl?.setValue(String(state.pageSize));
  }

  function scopeFromLocation() {
    return decodeArchiveScope(new URL(window.location.href), index);
  }

  function sameScope(left, right) {
    if (!left || !right || left.kind !== right.kind) return false;
    if (left.kind === "local") return true;
    if (left.kind === "range") {
      return left.value?.from === right.value.from && left.value?.to === right.value.to;
    }
    return String(left.value) === String(right.value);
  }

  function scopeLabel(kind, value) {
    if (kind === "local") return "LOCAL / 仅本机可用";
    if (kind === "year" && !value) return "YEAR";
    return kind === "range"
      ? `RANGE / ${value.from}—${value.to}`
      : `YEAR / ${value}`;
  }

  function beginScopeIntent(phase = "idle") {
    scopeLoad.retry = null;
    selectors.recovery.hidden = true;
    scopeLoad.phase = phase;
    return ++scopeLoad.intent;
  }

  function activeScopeMatchesRecords() {
    return scopeLoad.phase === "idle" && sameScope(scopeLoad.loaded, state.scope);
  }

  function updateScopeAvailability() {
    const pending = scopeLoad.phase === "pending";
    const failed = scopeLoad.phase === "failed";
    const loaded = activeScopeMatchesRecords() && !(state.scope.kind === "local" && localIssue);
    const busy = !failed && (pending || (!index && state.scope.kind !== "local"));
    const masterPane = root.querySelector(".master-pane");
    workspace.setAvailable(loaded);
    if (masterPane) masterPane.setAttribute("aria-busy", String(busy));
    root.querySelector(".archive-browser__toolbar").inert = !loaded;
    root.toggleAttribute("data-scope-failed", failed);
    root.setAttribute("aria-busy", String(busy));
    selectors.browser?.setAttribute("aria-busy", String(busy));
    if (selectors.scopeLabel) {
      selectors.scopeLabel.setAttribute("aria-busy", String(busy));
    }
    if (selectors.scopePanel) {
      selectors.scopePanel.setAttribute("aria-busy", String(busy));
    }
    if (selectors.pending) {
      selectors.pending.hidden = !busy || scopeLoad.loaded !== null;
    }
    if (pending) root.dataset.scopePending = "true";
    else delete root.dataset.scopePending;
  }

  function applyScope(kind, value) {
    state.scope = { kind, value };
    discardFilterDraft();
    clearSelection(false);
    if (kind !== "local") {
      localCoverage = null;
      localIssue = "";
    }
    setTab(kind);
    renderYearSelector();
    if (kind === "range") {
      const from = root.querySelector("[data-archive-from]");
      const to = root.querySelector("[data-archive-to]");
      if (from) from.value = String(value.from);
      if (to) to.value = String(value.to);
    }
    if (selectors.scopeLabel) selectors.scopeLabel.textContent = scopeLabel(kind, value);
  }

  async function restoreArchiveLocation(routeOptions = {}) {
    const intent = beginScopeIntent();
    let location = scopeFromLocation();
    if (location.kind !== "local" && !index) {
      scopeLoad.phase = "pending";
      selectors.summary.textContent = "正在读取档案索引…";
      updateScopeAvailability();
      try {
        await ensureArchiveIndex();
      } catch {
        if (intent === scopeLoad.intent) {
          applyScope(location.kind, location.value);
          showScopeFailure("暂时无法读取档案索引", () => restoreArchiveLocation(routeOptions));
        }
        return;
      }
      if (intent !== scopeLoad.intent) return;
      scopeLoad.phase = "idle";
      location = scopeFromLocation();
    }
    if (sameScope(scopeLoad.loaded, location)
      && (location.kind !== "local" || sameScope(state.scope, location))) {
      if (!sameScope(state.scope, location)) applyScope(location.kind, location.value);
      updateScopeAvailability();
      restoreLoadedArchiveLocation(routeOptions);
      return;
    }
    await setScope(location.kind, location.value, { ...routeOptions, push: false });
  }

  function restoreLoadedArchiveLocation(routeOptions = {}) {
    const url = new URL(window.location.href);
    const returnKey = !url.hash && !routeOptions.suppressFocusAndScroll
      ? state.selectedOccurrence
      : null;
    restoreAppliedState(url);
    renderFilterPanel();
    render();
    archive.releaseBrowsePrepaint(root, state.viewMode);
    if (!entrancePlayed && records.length) {
      entrancePlayed = true;
      archive.playEntranceStagger(root);
    }
    // Selection updates synchronously. Its detail request renders later and
    // has no say over the history entry this navigation belongs to.
    openHash(routeOptions);
    if (returnKey) workspace.returnToRecord(rowByKey.get(returnKey));
    if (!routeOptions.preserveHistory) {
      const detail = decodeArchiveDetail(new URL(window.location.href));
      const selected = recordByKey.get(state.selectedOccurrence);
      writeArchiveUrl({
        replace: true,
        record: selected,
        hashId: detail.subjectId,
        occurrence: detail.occurrence,
        detailEntry: Boolean(selected && window.history.state?.bsbDetailEntry),
      });
    }
  }

  function setTab(kind) {
    root.querySelectorAll("[data-scope-choice]").forEach((button) => {
      const selected = button.dataset.scopeChoice === kind;
      button.setAttribute("aria-selected", String(selected));
      button.tabIndex = selected ? 0 : -1;
    });
    for (const [name, node] of Object.entries(selectors)) {
      if (!["quarter", "year", "range", "local", "browser"].includes(name) || !node) continue;
      if (name === "browser") node.hidden = kind === "quarter";
      else node.hidden = name !== kind;
    }
  }

  async function chooseScopeTab(kind) {
    closeSortPopover();
    const selected = root.querySelector('[data-scope-choice][aria-selected="true"]');
    if (scopeLoad.retry && selected?.dataset.scopeChoice === kind) {
      retryScope();
      return;
    }
    setTab(kind);
    if (kind === "local") {
      void setScope("local", "");
      return;
    }
    const showRangePrompt = !index || scopeLoad.phase !== "idle";
    const intent = beginScopeIntent(index ? "idle" : "pending");
    if (kind === "quarter") state.scope = { kind, value: "" };
    if (!index) {
      if (kind === "quarter") selectors.quarter.textContent = "正在读取季度索引…";
      else selectors.summary.textContent = "正在读取档案索引…";
      updateScopeAvailability();
      try {
        await ensureArchiveIndex();
      } catch {
        if (intent !== scopeLoad.intent) return;
        if (kind === "quarter") selectors.quarter.replaceChildren();
        showScopeFailure("暂时无法读取档案索引", () => chooseScopeTab(kind));
        return;
      }
      if (intent !== scopeLoad.intent) return;
      scopeLoad.phase = "idle";
    }
    if (kind === "quarter") {
      updateScopeAvailability();
      return;
    }
    if (kind === "year") {
      const location = scopeFromLocation();
      const value = yearControl?.getValue()
        || (location.kind === "year"
          ? location.value
          : String(index.latest_quarter || "").slice(0, 4));
      void setScope("year", value);
      return;
    }

    showRangeSelector(showRangePrompt);
  }

  function showRangeSelector(showPrompt) {
    const location = scopeFromLocation();
    const currentYear = state.scope.kind === "year" && state.scope.value
      ? state.scope.value
      : location.kind === "year"
        ? location.value
        : String(index.latest_quarter || "").slice(0, 4);
    const initialRange = location.kind === "range" ? location.value : null;
    const from = root.querySelector("[data-archive-from]");
    const to = root.querySelector("[data-archive-to]");
    if (from && !from.value) from.value = String(initialRange?.from ?? currentYear);
    if (to && !to.value) to.value = String(initialRange?.to ?? currentYear);
    if (showPrompt && selectors.summary) {
      selectors.summary.textContent = "选择起止年份并显示范围目录。";
      if (selectors.scopePanel) {
        selectors.scopePanel.hidden = false;
        selectors.scopePanel.innerHTML = '<p class="workspace-panel__code">YEAR RANGE</p><p>选择起止年份并显示范围目录。</p>';
      }
    }
    updateScopeAvailability();
  }

  function bindScopeTabs() {
    selectors.recovery.querySelector("[data-archive-retry]").addEventListener("click", retryScope);
    const tabs = [...root.querySelectorAll("[data-scope-choice]")];
    const setTabStop = (target) => {
      for (const tab of tabs) tab.tabIndex = tab === target ? 0 : -1;
    };
    tabs.forEach((button, index) => {
      // Navigation only moves focus. Enter and Space use the native button
      // click, so exploring ranges never issues a request or writes history.
      button.addEventListener("keydown", (event) => {
        if (event.isComposing || event.altKey || event.ctrlKey || event.metaKey) return;
        let next;
        switch (event.key) {
          case "Home": next = 0; break;
          case "End": next = tabs.length - 1; break;
          case "ArrowLeft": next = (index + tabs.length - 1) % tabs.length; break;
          case "ArrowRight": next = (index + 1) % tabs.length; break;
          default: return;
        }
        event.preventDefault();
        setTabStop(tabs[next]);
        tabs[next].focus();
      });
      button.addEventListener("blur", (event) => {
        if (tabs.includes(event.relatedTarget)) return;
        const selected = tabs.find((tab) => tab.getAttribute("aria-selected") === "true");
        if (selected) setTabStop(selected);
      });
      button.addEventListener("click", () => chooseScopeTab(button.dataset.scopeChoice));
    });
    window.addEventListener("popstate", () => {
      const filterClosed = cancelMobileFilterForHistoryTraversal();
      const pending = { url: window.location.href };
      pendingPopstateHashchange = pending;
      window.setTimeout(() => {
        if (pendingPopstateHashchange === pending) pendingPopstateHashchange = null;
      }, 0);
      void restoreArchiveLocation({
        suppressFocusAndScroll: filterClosed,
        preserveHistory: filterClosed,
      });
    });
  }

  function renderQuarterSelector() {
    if (!selectors.quarter || !index) return;
    const entries = new Map((index.quarters || []).map((item) => [item.quarter, item]));
    const years = [...new Set((index.quarters || []).map((item) => Number(item.year)))].sort((a, b) => b - a);
    const grid = document.createElement("div");
    grid.className = "archive-quarter-grid";
    years.forEach((year, yearIndex) => {
      const row = document.createElement("div");
      row.className = `archive-year-row${yearIndex > 4 ? " is-older" : ""}`;
      const label = document.createElement("span");
      label.className = "archive-year-row__label";
      label.textContent = String(year);
      const slots = document.createElement("div");
      slots.className = "archive-quarter-slots";
      [1, 4, 7, 10].forEach((month) => {
        const quarter = `${year}-${String(month).padStart(2, "0")}`;
        const entry = entries.get(quarter);
        const link = document.createElement("a");
        link.className = `archive-quarter-slot${entry ? "" : " is-disabled"}`;
        link.textContent = String(month).padStart(2, "0");
        if (entry) {
          link.href = `../${quarter}/index.html`;
          link.dataset.quarter = quarter;
          link.title = `${quarter} · ${entry.count} 部`;
        } else {
          link.setAttribute("aria-disabled", "true");
          link.tabIndex = -1;
        }
        slots.append(link);
      });
      row.append(label, slots);
      grid.append(row);
    });
    selectors.quarter.replaceChildren(grid);
    if (!years.length) selectors.quarter.innerHTML = '<p class="empty-state">Archive 为空。</p>';
  }

  function renderYearSelector() {
    const selectRoot = root.querySelector("[data-archive-year-select]");
    if (!selectRoot || !index || !window.BsbListbox) return;
    const options = (index.years || []).slice().sort((a, b) => b - a)
      .map((year) => ({ value: String(year), label: String(year) }));
    const value = state.scope.kind === "year"
      ? String(state.scope.value)
      : String(index.latest_quarter || "").slice(0, 4);
    if (!yearControl) {
      yearControl = window.BsbListbox.create(selectRoot, {
        label: "年份",
        options,
        value,
        onChange: (next) => setScope("year", next),
      });
    } else {
      yearControl.setOptions(options, { value });
    }
  }

  function normalRange(from, to) {
    const values = [Number(from), Number(to)].filter((value) => Number.isFinite(value));
    if (!values.length) return null;
    return { from: Math.min(...values), to: Math.max(...values) };
  }

  async function loadCatalogs(years) {
    if (!years.length) return [];
    const responses = await Promise.all(years.map(async (year) => {
      const response = await fetch(`../data/catalog/${year}.json`, { credentials: "same-origin" });
      if (!response.ok) throw new Error("catalog unavailable");
      const catalog = await response.json();
      if (catalog?.year !== year || !Array.isArray(catalog.records)) throw new Error("invalid year catalog");
      return catalog;
    }));
    return responses.flatMap((payload) => archive.recordsFromCatalog(payload));
  }

  async function loadLocalSnapshotRecords() {
    let pwa = window.BsbPwa;
    if (!pwa) {
      pwa = await new Promise((resolve) => {
        const onReady = () => {
          clearTimeout(timeout);
          resolve(window.BsbPwa || null);
        };
        const timeout = setTimeout(() => {
          window.removeEventListener("bsb-pwa-ready", onReady);
          resolve(window.BsbPwa || null);
        }, 2000);
        window.addEventListener("bsb-pwa-ready", onReady, { once: true });
      });
    }
    if (
      !pwa
      || typeof pwa.supported !== "function"
      || !pwa.supported()
      || typeof pwa.readActiveQuarterData !== "function"
    ) return { records: [], issue: "此浏览器无法验证本机离线季度资料。", coverage: null };

    const states = await pwa.listQuarterStates();
    const incompleteQuarters = states
      .filter((item) => item.quarter && (
        item.status === "INCOMPLETE" || (!item.active && item.staging)
      ))
      .map((item) => item.quarter);
    const candidates = states.filter((item) => (
      ["COMPLETE", "UPDATE_AVAILABLE", "UPDATE_INCOMPLETE"].includes(item.status)
      && item.active
    ));
    if (!candidates.length) {
      const hasIncomplete = states.some((item) => item.staging || item.status === "INCOMPLETE");
      return {
        records: [],
        issue: hasIncomplete
          ? "本机只有未完成的下载，尚无可用于检索的完整活动版本。"
          : "尚无已下载且可验证的季度资料。请先在 Settings 下载季度。",
        coverage: null,
      };
    }

    const loaded = new Array(candidates.length);
    let cursor = 0;
    await Promise.all(Array.from({ length: Math.min(3, candidates.length) }, async () => {
      while (cursor < candidates.length) {
        const position = cursor;
        cursor += 1;
        const state = candidates[position];
        try {
          const snapshot = await pwa.readActiveQuarterData(state.quarter);
          const quarterRecords = archive.recordsFromQuarter(snapshot.payload);
          if (quarterRecords.some((record) => record.quarter !== snapshot.quarter)) {
            throw new Error("quarter identity mismatch");
          }
          loaded[position] = {
            quarter: snapshot.quarter,
            status: snapshot.status,
            records: quarterRecords,
          };
        } catch {
          loaded[position] = { quarter: state.quarter, error: true };
        }
      }
    }));

    const verified = loaded.filter((item) => item && !item.error);
    const skippedQuarters = loaded.filter((item) => item?.error).map((item) => item.quarter);
    if (!verified.length) {
      return {
        records: [],
        issue: "已下载的活动季度资料未能通过完整性校验，已全部跳过。",
        coverage: {
          verifiedQuarters: [],
          skippedQuarters,
          updateAvailableQuarters: [],
          updateIncompleteQuarters: [],
          incompleteQuarters,
        },
      };
    }

    const records = verified.flatMap((item) => item.records);
    return {
      records,
      issue: "",
      coverage: {
        verifiedQuarters: verified.map((item) => item.quarter),
        skippedQuarters,
        updateAvailableQuarters: verified
          .filter((item) => item.status === "UPDATE_AVAILABLE")
          .map((item) => item.quarter),
        updateIncompleteQuarters: verified
          .filter((item) => item.status === "UPDATE_INCOMPLETE")
          .map((item) => item.quarter),
        incompleteQuarters,
        appearanceCount: records.length,
        subjectCount: new Set(records.map((record) => record.id)).size,
      },
    };
  }

  async function ensureArchiveIndex() {
    if (index) return index;
    if (indexPromise) return indexPromise;
    const request = (async () => {
      index = await archive.fetchArchiveIndex(root.dataset.archiveIndexUrl);
      renderQuarterSelector();
      renderYearSelector();
      root.querySelectorAll("[data-archive-range-selector] input, [data-archive-range-selector] button")
        .forEach((control) => { control.disabled = false; });
      return index;
    })();
    indexPromise = request;
    try {
      return await request;
    } finally {
      if (indexPromise === request) indexPromise = null;
    }
  }

  function showScopeFailure(title, retry) {
    clearSelection(false);
    scopeLoad.phase = "failed";
    scopeLoad.retry = retry;
    setScopeRecords(null, { records: [] });
    clearListSections();
    selectors.noResults.hidden = true;
    selectors.activeFilters.hidden = true;
    renderPager(null);
    selectors.summary.textContent = "";
    selectors.scopePanel.replaceChildren();
    selectors.recovery.querySelector("[data-recovery-title]").textContent = title;
    selectors.recovery.hidden = false;
    updateScopeAvailability();
    workspace.renderVisibility();
  }

  function retryScope() {
    const retry = scopeLoad.retry;
    if (!retry || scopeLoad.phase !== "failed") return;
    scopeLoad.retry = null;
    root.querySelector('[data-scope-choice][aria-selected="true"]')?.focus({ preventScroll: true });
    void retry();
  }

  async function loadQuarterDetails(quarter) {
    const response = await fetch(`../data/quarters/${quarter}.json`, {
      credentials: "same-origin",
    });
    if (!response.ok) throw new Error("quarter detail unavailable");
    return archive.recordsFromQuarter(await response.json());
  }

  function yearsForScope(kind, value) {
    const available = (index?.years || []).map(Number);
    if (kind === "year") return available.includes(Number(value)) ? [Number(value)] : [];
    if (kind === "range") return available.filter((year) => year >= value.from && year <= value.to);
    return [];
  }

  function compactGridDate(value) {
    const text = String(value || "");
    return /^\d{4}-\d{2}-\d{2}$/.test(text) ? text.slice(2) : text;
  }

  function createRow(record, sequence) {
    const article = document.createElement("article");
    article.className = "subject-row";
    article.setAttribute("role", "listitem");
    article.dataset.subjectId = String(record.id);
    article.dataset.recordKey = record.key;
    article.dataset.media = record.media.toLowerCase();
    article.dataset.appearance = record.appearance;
    article.dataset.searchText = record.search;
    article.dataset.source = record.source || "";
    article.dataset.tags = record.allowed_tags.join("|");
    article.dataset.quarter = record.quarter || "";
    const ratingScore = record.score ?? record.rating_score;
    const scoreLabel = archive.formatRating(ratingScore);
    const votes = record.rating_count == null ? "" : `${record.rating_count} 人`;
    article.dataset.score = String(ratingScore ?? "");
    article.dataset.ratingCount = String(record.rating_count ?? "");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "subject-row__open";
    button.dataset.openSubject = "true";
    button.setAttribute("aria-label", `打开 ${record.preferred_title}`);
    button.setAttribute("aria-controls", "detail-panel");
    button.setAttribute("aria-expanded", "false");
    const number = document.createElement("span");
    number.className = "subject-row__sequence";
    number.setAttribute("aria-hidden", "true");
    number.textContent = String(sequence).padStart(3, "0");
    button.append(number);
    const cover = document.createElement("span");
    cover.className = "subject-row__cover";
    const coverPath = record.cover ? String(record.cover) : "";
    if (coverPath) {
      const image = document.createElement("img");
      image.width = 52;
      image.height = 74;
      image.loading = eagerRowKeys.has(record.key) ? "eager" : "lazy";
      image.decoding = "async";
      image.alt = "";
      archive.browseCoverPath(root, coverPath).catch(() => coverPath).then((preview) => {
        if (preview !== coverPath) image.dataset.coverFallback = `../${coverPath}`;
        image.src = `../${preview}`;
        archive.bindBrowseCover(image, cover);
      });
      cover.append(image);
    } else {
      cover.classList.add("subject-row__cover--missing");
      cover.innerHTML = "<span>暂无封面</span>";
    }
    button.append(cover);
    const content = document.createElement("span");
    content.className = "subject-row__content";
    const title = document.createElement("strong");
    title.className = "subject-row__title";
    title.textContent = record.preferred_title || "—";
    content.append(title);
    if (record.appearance === "continuing") {
      const badge = document.createElement("span");
      badge.className = "subject-row__appearance-badge";
      badge.dataset.appearanceBadge = "continuing";
      badge.textContent = "续播";
      content.append(badge);
    }
    const original = document.createElement("span");
    original.className = "subject-row__original";
    original.textContent = record.original_title || "";
    content.append(original);
    const metadata = document.createElement("span");
    metadata.className = "subject-row__meta";
    const facts = document.createElement("span");
    facts.className = "subject-row__facts";
    facts.textContent = [
      record.media === "MOVIE" ? "剧场版" : record.media,
      archive.hasEpisodeCount(record.episode_count) ? `${record.episode_count}话` : "",
      archive.sourceLabel(record.source),
    ].filter(Boolean).join(" · ");
    metadata.append(facts);
    const when = document.createElement("span");
    when.className = "subject-row__when";
    if (record.air_date) {
      const full = document.createElement("span");
      full.className = "subject-row__meta-full";
      full.textContent = record.air_date;
      const compact = document.createElement("span");
      compact.className = "subject-row__meta-grid";
      compact.setAttribute("aria-hidden", "true");
      compact.textContent = compactGridDate(record.air_date);
      when.append(full, compact);
    }
    const label = archive.seasonLabel(record.quarter);
    if (label) {
      const occurrence = document.createElement("span");
      occurrence.className = "subject-row__season";
      occurrence.textContent = label;
      when.append(occurrence);
    }
    if (when.childElementCount) metadata.append(when);
    const dateLabel = record.media === "MOVIE" ? "上映" : "首播";
    button.setAttribute("aria-description", [
      label, record.appearance === "continuing" ? "续播" : "",
      facts.textContent, record.air_date ? `${dateLabel} ${record.air_date}` : "",
      original.textContent && original.textContent !== title.textContent ? `原名 ${original.textContent}` : "",
      article.dataset.score ? `${scoreLabel} 分` : "",
      article.dataset.score && votes ? `${votes}评分` : "",
    ].filter(Boolean).join("，"));
    content.append(metadata);
    const tagList = document.createElement("span");
    tagList.className = "subject-row__tags";
    record.allowed_tags.slice(0, 2).forEach((tag) => {
      const span = document.createElement("span");
      span.className = "tag";
      span.textContent = tag;
      tagList.append(span);
    });
    content.append(tagList);
    button.append(content);
    const score = document.createElement("span");
    score.className = "subject-row__score";
    const scoreValue = document.createElement("b");
    scoreValue.textContent = scoreLabel;
    const count = document.createElement("small");
    if (votes) {
      const label = document.createElement("span");
      label.textContent = "评分";
      count.append(votes, label);
    }
    score.append(scoreValue, count);
    button.append(score);
    article.append(button);
    button.addEventListener("click", () => { void selectRecord(record); });
    return article;
  }

  function clearListSections() {
    selectors.list?.replaceChildren();
    listSections.clear();
  }

  function renderListSections(result) {
    if (!selectors.list) return;
    if (!listSections.size) {
      for (const [media, appearance, title] of [
        ["tv", "all", "电视节目"], ["movie", "premiere", "剧场版"],
      ]) {
        const section = document.createElement("section");
        section.className = "result-section";
        section.dataset.listSection = media;
        section.dataset.appearanceSection = appearance;
        const header = document.createElement("header");
        header.className = "result-section__header";
        const code = document.createElement("p");
        code.className = "result-section__code";
        code.textContent = `${media.toUpperCase()} / ${appearance.toUpperCase()}`;
        const heading = document.createElement("h2");
        heading.textContent = title;
        const counter = document.createElement("span");
        counter.dataset.sectionCount = "true";
        header.append(code, heading, counter);
        const list = document.createElement("div");
        list.className = "result-list";
        section.append(header, list);
        selectors.list.append(section);
        listSections.set(media, { section, list, counter });
      }
    }
    const offset = (result.page - 1) * state.pageSize;
    const motionGroups = [];
    for (const [media, { section, list, counter }] of listSections) {
      const active = state.media === media;
      const pageRows = [];
      if (active) {
        for (const [index, record] of result.pageRecords.entries()) {
          if (media === "movie" && record.appearance !== "premiere") continue;
          const rank = offset + index + 1;
          let row = rowByKey.get(record.key);
          if (!row) {
            row = createRow(record, rank);
            rowByKey.set(record.key, row);
          }
          updateRowSelection(record.key, record.key === state.selectedOccurrence);
          const sequence = row.querySelector(".subject-row__sequence");
          const number = String(rank).padStart(3, "0");
          if (sequence.textContent !== number) sequence.textContent = number;
          pageRows.push(row);
        }
      }
      archive.reconcileChildren(list, pageRows);
      motionGroups.push(pageRows);
      const count = active ? result.total : 0;
      if (section.hidden !== (count === 0)) section.hidden = count === 0;
      const countText = String(count).padStart(2, "0");
      if (counter.textContent !== countText) counter.textContent = countText;
    }
    archive.setResultMotionGroups(root, motionGroups);
  }

  function updateRowSelection(recordKey, selected) {
    const row = rowByKey.get(recordKey);
    if (!row) return;
    if (row.classList.contains("is-selected") !== selected) {
      row.classList.toggle("is-selected", selected);
    }
    const button = row.querySelector("[data-open-subject]");
    const expanded = String(selected);
    if (button?.getAttribute("aria-expanded") !== expanded) {
      button?.setAttribute("aria-expanded", expanded);
    }
  }

  function scopeCounts() {
    return archive.scopeCounts(records);
  }

  function localCoverageText() {
    if (localIssue) return localIssue;
    if (!localCoverage) return "选择“仅本机”后读取此设备已下载的季度资料。";
    const quarters = localCoverage.verifiedQuarters.join("、");
    const updateAvailable = localCoverage.updateAvailableQuarters?.length
      ? `；${localCoverage.updateAvailableQuarters.join("、")} 有新版本，使用已验证的本机版本`
      : "";
    const updateIncomplete = localCoverage.updateIncompleteQuarters?.length
      ? `；${localCoverage.updateIncompleteQuarters.join("、")} 更新未完成，使用仍可验证的旧版`
      : "";
    const skipped = localCoverage.skippedQuarters.length
      ? `；跳过未通过校验的 ${localCoverage.skippedQuarters.join("、")}`
      : "";
    const incomplete = localCoverage.incompleteQuarters?.length
      ? `；未完成且未纳入：${localCoverage.incompleteQuarters.join("、")}`
      : "";
    return `本机覆盖 ${localCoverage.verifiedQuarters.length} 个季度（${quarters}），${localCoverage.appearanceCount} 条播出记录 / ${localCoverage.subjectCount} 部作品${updateAvailable}${updateIncomplete}${skipped}${incomplete}。仅查询本机已验证资料。`;
  }

  function renderLocalStatus() {
    if (selectors.localStatus) selectors.localStatus.textContent = localCoverageText();
  }

  function renderScope(result) {
    if (!selectors.scopePanel) return;
    const counts = scopeCounts();
    if (state.scope.kind === "local") {
      const currentSubjects = new Set(result.all.map((record) => record.id)).size;
      const heading = localIssue ? "本机离线资料不可用" : "仅本机可用";
      const summary = localIssue
        ? localIssue
        : `当前结果 ${result.total} 条播出记录（${currentSubjects} 部作品）；覆盖 ${localCoverage.verifiedQuarters.length} 个季度。`;
      selectors.scopePanel.innerHTML = `<p class="workspace-panel__code">离线概览</p><h2>${heading}</h2>
        <p class="workspace-panel__lead">${esc(localCoverageText())}</p>
        <dl class="scope-facts"><div><dt>电视动画</dt><dd>${counts.tv}</dd></div><div><dt>剧场版</dt><dd>${counts.movie}</dd></div>
        <div><dt>首播</dt><dd>${counts.premiere}</dd></div><div><dt>续播</dt><dd>${counts.continuing}</dd></div></dl>
        <p class="workspace-panel__summary" data-scope-summary>${esc(summary)}</p>`;
      renderLocalStatus();
      return;
    }
    const label = state.scope.kind === "range"
      ? `${state.scope.value.from}—${state.scope.value.to}`
      : state.scope.value;
    selectors.scopePanel.innerHTML = `<p class="workspace-panel__code">播出概览</p><h2>${esc(label)}</h2>
      <p class="workspace-panel__lead">同一作品在不同季度的播出分别计入。</p>
      <dl class="scope-facts"><div><dt>电视动画</dt><dd>${counts.tv}</dd></div><div><dt>剧场版</dt><dd>${counts.movie}</dd></div>
      <div><dt>首播</dt><dd>${counts.premiere}</dd></div><div><dt>续播</dt><dd>${counts.continuing}</dd></div></dl>
      <p class="workspace-panel__summary" data-scope-summary>当前结果 ${result.total} / ${records.length} 条播出记录。</p>`;
  }

  function renderScopeSummary(result) {
    const summaryNode = selectors.scopePanel?.querySelector("[data-scope-summary]");
    if (!summaryNode) return;
    const text = state.scope.kind === "local"
      ? localIssue
        ? localIssue
        : `当前结果 ${result.total} 条播出记录（${new Set(result.all.map((record) => record.id)).size} 部作品）；覆盖 ${localCoverage?.verifiedQuarters.length || 0} 个季度。`
      : `当前结果 ${result.total} / ${records.length} 条播出记录。`;
    if (summaryNode.textContent !== text) summaryNode.textContent = text;
  }

  function clearSelection(removeHash = false) {
    detailHistoryEntry = false;
    detailRequest += 1;
    state.selectedSubjectId = null;
    state.selectedOccurrence = null;
    state.workspaceMode = "scope";
    if (removeHash) {
      setDetailHash(null, true);
    }
  }

  function closeFilter() {
    const result = archive.applyPipeline(records, state);
    const selected = archive.selectedRecord(records, state.selectedSubjectId, state.selectedOccurrence);
    if (selected && result.all.some((record) => record.key === selected.key)) {
      state.workspaceMode = "detail";
    } else {
      clearSelection(true);
    }
  }

  function renderRows(result) {
    renderListSections(result);
    if (selectors.summary) {
      const total = records.filter(
        (record) => record.media === (state.media === "movie" ? "MOVIE" : "TV"),
      ).length;
      const text = state.scope.kind === "local"
        ? localIssue
          ? localIssue
          : `当前结果 ${result.total} 条播出记录（${new Set(result.all.map((record) => record.id)).size} 部作品） · 本机覆盖 ${localCoverage?.verifiedQuarters.length || 0} 个季度`
        : `${result.total} / ${total} 条播出记录 · 第 ${result.page} / ${result.pageCount} 页`;
      if (selectors.summary.textContent !== text) selectors.summary.textContent = text;
    }
    feedback.showEmpty(
      !result.total && !localIssue,
      state.scope.kind === "local" && !localCoverage?.verifiedQuarters.length,
    );
    renderLocalStatus();
  }

  function render({ suppressFocus = false } = {}) {
    if (!activeScopeMatchesRecords()) return;
    root.dataset.viewMode = state.viewMode;
    const result = archive.applyPipeline(records, state);
    state.page = result.page;
    renderRows(result);
    renderScope(result);
    feedback.renderChips();
    renderPager(result);
    workspace.renderVisibility(suppressFocus);
    const sortButton = root.querySelector("[data-sort-toggle]");
    if (sortButton) sortButton.textContent = archive.SORTS[state.sort];
    root.querySelectorAll("[data-media-mode]").forEach((button) => {
      button.setAttribute("aria-selected", String(button.dataset.mediaMode === state.media));
    });
    root.querySelectorAll("[data-view-mode]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.viewMode === state.viewMode));
    });
    const filterButton = root.querySelector("[data-filter-toggle]");
    if (filterButton) {
      filterButton.querySelector("[data-filter-count]").textContent = filterCount() ? `(${filterCount()})` : "";
    }
    if (sortButton) sortButton.setAttribute("aria-expanded", String(selectors.sortPopover?.hidden === false));
  }

  function renderSearchResults() {
    if (!activeScopeMatchesRecords()
      || !selectors.search || state.query === selectors.search.value) return;
    const previousSelection = state.selectedOccurrence;
    state.query = boundedArchiveText(selectors.search.value, MAX_ARCHIVE_QUERY_LENGTH);
    if (selectors.search.value !== state.query) selectors.search.value = state.query;
    state.page = 1;
    clearSelection(false);
    if (previousSelection) updateRowSelection(previousSelection, false);
    const result = archive.applyPipeline(records, state);
    state.page = result.page;
    renderRows(result);
    renderScopeSummary(result);
    feedback.updateQuery();
    renderPager(result);
    workspace.renderVisibility();
    writeArchiveUrl({ replace: true });
  }

  function filterCount() {
    return state.filters.sources.length + state.filters.tags.length + state.filters.sections.length;
  }

  function discardFilterDraft() {
    state.filterDraft = null;
  }

  function cancelMobileFilterForHistoryTraversal() {
    if (!archive.phoneLayout.matches || state.workspaceMode !== "filter") return false;
    discardFilterDraft();
    state.workspaceMode = "scope";
    workspace.renderVisibility();
    return true;
  }

  function closeFilterAndRestoreFocus(applyDraft = false) {
    archive.withResultMotion("filter", root, () => {
      const committed = applyDraft && archive.commitFilterDraft(state, selectors.search);
      if (committed) {
        // closeFilter() can replace the old route to clear its detail hash.
        // Keep that history entry intact so Back restores the previous search.
        clearSelection(false);
      } else {
        discardFilterDraft();
        closeFilter();
      }
      render();
      if (committed) writeArchiveUrl();
    });
    root.querySelector("[data-filter-toggle]")?.focus({ preventScroll: true });
    workspace.restoreListScroll();
  }

  function selectRecord(record, { replace = false, writeHistory = true, suppressFocus = false } = {}) {
    if (
      !record
      || !activeScopeMatchesRecords()
      || !recordByKey.has(record.key)
    ) return;
    const request = ++detailRequest;
    const hadSelection = state.selectedOccurrence !== null;
    const previousSelection = state.selectedOccurrence;
    const nextDetailHistoryEntry = hadSelection
      ? detailHistoryEntry
      : replace
        ? window.history.state?.bsbDetailEntry === true
        : true;
    state.selectedSubjectId = record.id;
    state.selectedOccurrence = record.key;
    state.workspaceMode = "detail";
    workspace.resetGesture();
    if (writeHistory) {
      if (hadSelection) setDetailHash(record, true, nextDetailHistoryEntry);
      else setDetailHash(record, replace, nextDetailHistoryEntry);
    }
    detailHistoryEntry = nextDetailHistoryEntry;
    workspace.detail.showLoading(record);
    if (replace) {
      render({ suppressFocus });
    } else {
      if (previousSelection && previousSelection !== record.key) {
        updateRowSelection(previousSelection, false);
      }
      updateRowSelection(record.key, true);
      workspace.renderVisibility();
    }
    void populateSelectedDetail(record, request);
  }

  async function populateSelectedDetail(record, request, reload = false) {
    const isCurrent = () => request === detailRequest
      && state.selectedOccurrence === record.key && activeScopeMatchesRecords();
    try {
      let detail = recordByKey.get(record.key);
      if (state.scope.kind !== "local") {
        const cached = !reload && detailByQuarter.get(record.quarter);
        const quarterRecords = cached || await loadQuarterDetails(record.quarter);
        if (!isCurrent()) return;
        detail = quarterRecords.find((item) => item.key === record.key);
        // An incomplete response must not become a successful cached lookup.
        if (detail) detailByQuarter.set(record.quarter, quarterRecords);
      }
      if (!detail) throw new Error("quarter detail record unavailable");
      workspace.detail.showRecord(detail);
    } catch {
      if (!isCurrent()) return;
      const retry = () => {
        if (!isCurrent() || state.workspaceMode !== "detail") return;
        workspace.detail.showLoading(record);
        void populateSelectedDetail(record, ++detailRequest, true);
      };
      workspace.detail.showError(record, state.scope.kind === "local" ? null : retry);
    }
  }

  function closeDetail() {
    const goBack = detailHistoryEntry && window.location.hash === `#bgm-${state.selectedSubjectId}`;
    const previousSelection = state.selectedOccurrence;
    clearSelection(!goBack);
    if (previousSelection) updateRowSelection(previousSelection, false);
    workspace.renderVisibility();
    if (previousSelection) workspace.returnToRecord(rowByKey.get(previousSelection));
    else if (archive.phoneLayout.matches) selectors.search?.focus({ preventScroll: true });
    workspace.restoreListScroll();
    if (goBack) window.history.back();
  }

  function openHash({ suppressFocusAndScroll = false, preserveHistory = false } = {}) {
    if (!activeScopeMatchesRecords()) return;
    const { subjectId, occurrence } = decodeArchiveDetail(new URL(window.location.href));
    if (subjectId === null) {
      if (state.selectedSubjectId !== null) {
        const previousKey = state.selectedOccurrence;
        clearSelection(false);
        updateRowSelection(previousKey, false);
        workspace.renderVisibility();
        if (!suppressFocusAndScroll) workspace.returnToRecord(rowByKey.get(previousKey));
      }
      if (!suppressFocusAndScroll) workspace.restoreListScroll();
      return;
    }
    if (!records.length && !occurrence) return;
    const [requestedQuarter, requestedAppearance] = occurrence.split(".");
    const exactRecord = occurrence
      ? records.find((record) => Number(record.id) === subjectId
        && record.quarter === requestedQuarter
        && record.appearance === requestedAppearance)
      : null;
    if (occurrence && !exactRecord) {
      showUnavailableArchiveOccurrence(subjectId, occurrence, suppressFocusAndScroll);
      return;
    }
    const historyKey = state.scope.kind === "local"
      ? window.history.state?.bsbDetailKey
      : null;
    const historyRecord = historyKey ? recordByKey.get(historyKey) : null;
    const candidate = exactRecord || (historyRecord?.id === subjectId
      ? historyRecord
      : archive.selectedRecord(records, subjectId));
    if (!candidate) {
      if (preserveHistory) {
        const previousKey = state.selectedOccurrence;
        clearSelection(false);
        if (previousKey) updateRowSelection(previousKey, false);
        workspace.renderVisibility();
      } else {
        writeArchiveUrl({ replace: true });
      }
      return;
    }
    state.media = candidate.media === "MOVIE" ? "movie" : "tv";
    archive.normalizeFiltersForMedia(state, records);
    const result = archive.applyPipeline(records, state);
    const position = result.all.findIndex((record) => record.key === candidate.key);
    if (position >= 0) state.page = Math.floor(position / state.pageSize) + 1;
    selectRecord(candidate, {
      replace: true, writeHistory: !preserveHistory, suppressFocus: suppressFocusAndScroll,
    });
  }

  function showUnavailableArchiveOccurrence(subjectId, occurrence, suppressFocus) {
    const quarter = occurrence.slice(0, 7);
    const previousSelection = state.selectedOccurrence;
    clearSelection(false);
    if (previousSelection) updateRowSelection(previousSelection, false);
    state.selectedSubjectId = subjectId;
    state.workspaceMode = "detail";
    detailHistoryEntry = window.history.state?.bsbDetailEntry === true;
    const localMessage = state.scope.kind === "local"
      ? localIssue
        ? `${localIssue} 本机未能提供 ${quarter} 的已验证记录。`
        : `本机当前未覆盖 ${quarter}，此链接不会下载或补读该季度资料。`
      : `当前范围未包含 ${quarter} 的这条播出记录。`;
    if (state.scope.kind === "local" && localIssue) {
      const summary = selectors.scopePanel?.querySelector("[data-scope-summary]");
      if (summary) summary.textContent = `URL 请求 ${quarter} / ${occurrence.slice(8)}；${localMessage}`;
      state.selectedSubjectId = null;
      detailHistoryEntry = false;
      state.workspaceMode = "scope";
      workspace.renderVisibility();
      return;
    }
    workspace.detail.showMissing(quarter, localMessage);
    workspace.renderVisibility(suppressFocus);
  }

  function renderFilterPanel() {
    archive.renderFilterEditor({
      panel: selectors.filterPanel, state, records, search: selectors.search,
      onChange(clearAll) {
        if (clearAll) clearSelection(false);
        render();
        writeCurrentArchiveUrl();
      },
      onClose: closeFilterAndRestoreFocus,
    });
  }

  function bindControls() {
    const pageSize = root.querySelector("[data-page-size]");
    if (pageSize && window.BsbListbox) {
      pageSizeControl = window.BsbListbox.create(pageSize, {
        label: "每页数量",
        options: archive.PAGE_SIZES.map((size) => ({ value: String(size), label: String(size) })),
        value: String(state.pageSize),
        onChange: (value) => {
          state.pageSize = archive.writePageSize(value);
          pageSizeUrlExplicit = true;
          state.page = 1;
          clearSelection(false);
          render();
          pageSizeControl?.setValue(String(state.pageSize));
          writeArchiveUrl();
        },
      });
    }
    selectors.search?.addEventListener("compositionstart", () => { searchComposing = true; });
    selectors.search?.addEventListener("compositionend", () => {
      searchComposing = false;
      renderSearchResults();
    });
    selectors.search?.addEventListener("input", (event) => {
      if (searchComposing || event.isComposing) return;
      renderSearchResults();
    });
    root.querySelectorAll("[data-media-mode]").forEach((button) => button.addEventListener("click", () => {
      closeSortPopover();
      archive.withResultMotion("media", root, () => {
        state.media = button.dataset.mediaMode === "movie" ? "movie" : "tv";
        discardFilterDraft();
        archive.normalizeFiltersForMedia(state, records);
        state.page = 1;
        clearSelection(false);
        renderFilterPanel();
        render();
        writeArchiveUrl();
      });
    }));
    root.querySelectorAll("[data-view-mode]").forEach((button) => button.addEventListener("click", () => {
      closeSortPopover();
      archive.withResultMotion("view-mode", root, () => {
        state.viewMode = archive.writeViewMode(button.dataset.viewMode);
        root.dataset.viewMode = state.viewMode;
        root.querySelectorAll("[data-view-mode]").forEach((viewButton) => {
          viewButton.setAttribute(
            "aria-pressed",
            String(viewButton.dataset.viewMode === state.viewMode),
          );
        });
      });
    }));
    root.querySelector("[data-filter-toggle]")?.addEventListener("click", () => {
      closeSortPopover();
      if (state.workspaceMode === "filter") closeFilterAndRestoreFocus(false);
      else {
        if (archive.phoneLayout.matches) state.listScrollTop = window.scrollY;
        archive.beginFilterDraft(state);
        state.workspaceMode = "filter";
      }
      renderFilterPanel();
      render();
    });
    const sortButton = root.querySelector("[data-sort-toggle]");
    let releasePosition;
    closeSortPopover = (restoreFocus = false) => {
      if (!selectors.sortPopover || selectors.sortPopover.hidden) return;
      selectors.sortPopover.hidden = true;
      releasePosition?.();
      sortButton?.setAttribute("aria-expanded", "false");
      if (restoreFocus) sortButton?.focus();
    };
    const openSortPopover = (focusOption = false) => {
      if (!selectors.sortPopover) return;
      selectors.sortPopover.hidden = false;
      sortButton?.setAttribute("aria-expanded", "true");
      selectors.sortPopover.replaceChildren(...Object.entries(archive.SORTS).map(([value, label]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.setAttribute("role", "menuitemradio");
        button.textContent = label;
        button.setAttribute("aria-checked", String(value === state.sort));
        button.addEventListener("click", () => {
          archive.withResultMotion("sort", root, () => {
            state.sort = value;
            state.page = 1;
            closeSortPopover(true);
            clearSelection(false);
            render();
            writeArchiveUrl();
          });
        });
        return button;
      }));
      releasePosition = archive.anchorPopover(selectors.sortPopover, sortButton, closeSortPopover);
      if (focusOption) selectors.sortPopover.querySelector('[aria-checked="true"]')?.focus();
    };
    selectors.sortPopover?.addEventListener("keydown", (event) => {
      const items = [...selectors.sortPopover.querySelectorAll('[role="menuitemradio"]')];
      if (!items.length) return;
      const currentIndex = Math.max(0, items.indexOf(document.activeElement));
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const offset = event.key === "ArrowDown" ? 1 : -1;
        items[(currentIndex + offset + items.length) % items.length].focus();
      } else if (event.key === "Home" || event.key === "End") {
        event.preventDefault();
        items[event.key === "Home" ? 0 : items.length - 1].focus();
      } else if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        document.activeElement?.click();
      } else if (event.key === "Escape") {
        event.preventDefault();
        closeSortPopover(true);
      }
    });
    sortButton?.addEventListener("click", (event) => {
      if (!selectors.sortPopover) return;
      if (selectors.sortPopover.hidden) openSortPopover(event.detail === 0);
      else closeSortPopover(true);
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && selectors.sortPopover && !selectors.sortPopover.hidden) {
        event.preventDefault();
        closeSortPopover(true);
      }
    });
    document.addEventListener("pointerdown", (event) => {
      if (selectors.sortPopover && !selectors.sortPopover.hidden && !selectors.sortPopover.contains(event.target) && event.target !== sortButton) {
        closeSortPopover();
      }
    });
    document.addEventListener("bsb-quarter-sheet-open", () => closeSortPopover());
    document.addEventListener("bsb-mobile-menu-open", () => closeSortPopover());
    window.addEventListener("scroll", () => closeSortPopover(), { passive: true });
    root.querySelector("[data-range-apply]")?.addEventListener("click", () => {
      const range = normalRange(root.querySelector("[data-archive-from]")?.value, root.querySelector("[data-archive-to]")?.value);
      if (range) setScope("range", range);
    });
    root.querySelectorAll("[data-range-shortcut]").forEach((button) => button.addEventListener("click", () => {
      if (!index?.years?.length) return;
      const newest = Math.max(...index.years.map(Number));
      const value = button.dataset.rangeShortcut === "all" ? { from: Math.min(...index.years), to: newest } : { from: newest - Number(button.dataset.rangeShortcut) + 1, to: newest };
      root.querySelector("[data-archive-from]").value = String(value.from);
      root.querySelector("[data-archive-to]").value = String(value.to);
      setScope("range", value);
    }));
    window.addEventListener("hashchange", (event) => {
      if (pendingPopstateHashchange?.url === event.newURL) {
        pendingPopstateHashchange = null;
        return;
      }
      pendingPopstateHashchange = null;
      void openHash();
    });
    archive.phoneLayout.addEventListener("change", () => render());
  }

  function setScopeRecords(scope, { records: nextRecords, coverage = null, issue = "" }) {
    scopeLoad.loaded = scope;
    records = nextRecords;
    // Visited rows are reusable only within the same record snapshot. A fresh
    // catalog can carry different titles or covers for the same occurrence.
    rowByKey.clear();
    recordByKey.clear();
    eagerRowKeys.clear();
    const eagerLeft = { TV: 10, MOVIE: 10 };
    for (const record of records) {
      recordByKey.set(record.key, record);
      if (eagerLeft[record.media] > 0
        && (record.media !== "MOVIE" || record.appearance === "premiere")) {
        eagerRowKeys.add(record.key);
        eagerLeft[record.media] -= 1;
      }
    }
    localCoverage = coverage;
    localIssue = issue;
  }

  async function setScope(kind, value, { push = true, ...routeOptions } = {}) {
    if (kind !== "local" && !index) return;
    const normalized = kind === "local"
      ? ""
      : kind === "range"
        ? normalRange(value.from, value.to)
        : String(value);
    if (kind === "range" && !normalized) return;
    const scope = { kind, value: normalized };
    const intent = beginScopeIntent("pending");
    if (kind === "local") {
      // Local verification starts without rows from any online catalog.
      // Back must reload that catalog if its rows have been discarded.
      setScopeRecords(null, { records: [] });
      clearListSections();
    }
    applyScope(kind, normalized);
    if (push) {
      // A user can leave a failed initial URL before its first records arrive.
      // Keep the original history entry, including its exact detail link.
      if (!locationStateReady) readAppliedState(new URL(window.location.href));
      writeArchiveUrl();
    }
    updateScopeAvailability();
    workspace.renderVisibility();
    if (kind === "local") {
      if (selectors.summary) selectors.summary.textContent = "正在校验本机已下载的季度资料…";
      if (selectors.localStatus) selectors.localStatus.textContent = "正在校验本机已下载的季度资料…";
      if (selectors.scopePanel) {
        selectors.scopePanel.innerHTML = '<p class="workspace-panel__code">离线概览</p><h2>正在检查本机资料</h2><p class="loading-state">正在验证活动季度的数据完整性…</p>';
      }
    } else {
      if (selectors.summary) selectors.summary.textContent = "正在读取范围目录…";
      if (selectors.scopePanel) {
        const label = kind === "range" ? `${normalized.from}—${normalized.to}` : normalized;
        selectors.scopePanel.innerHTML = `<p class="workspace-panel__code">播出概览</p><h2>${esc(label)}</h2><p class="loading-state">正在读取范围目录…</p>`;
      }
    }

    let snapshot;
    try {
      snapshot = kind === "local"
        ? await loadLocalSnapshotRecords()
        : { records: await loadCatalogs(yearsForScope(kind, normalized)) };
    } catch {
      if (intent !== scopeLoad.intent) return;
      if (kind !== "local") {
        const label = kind === "range" ? `${normalized.from}—${normalized.to}` : normalized;
        showScopeFailure(`暂时无法读取 ${label} 年的档案`, () =>
          setScope(kind, normalized, { ...routeOptions, push: false }));
        return;
      }
      snapshot = {
        records: [],
        issue: "无法读取本机离线季度状态，未显示未经验证的资料。",
      };
    }
    if (intent !== scopeLoad.intent) return;
    setScopeRecords(scope, snapshot);
    scopeLoad.phase = "idle";
    updateScopeAvailability();
    restoreLoadedArchiveLocation(routeOptions);
  }

  root.dataset.viewMode = state.viewMode;
  bindScopeTabs();
  bindControls();
  void restoreArchiveLocation();
})();
