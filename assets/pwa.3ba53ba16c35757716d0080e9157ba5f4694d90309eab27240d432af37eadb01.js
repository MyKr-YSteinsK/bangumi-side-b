/* Unified-site PWA registration, verified quarter downloads, and update state. */
(() => {
  "use strict";

  const scriptUrl = document.currentScript?.src || "";
  const siteRoot = new URL("../", scriptUrl || location.href);
  const CONTENT_CACHE = "bsb-content-v2";
  const RUNTIME_CACHE = "bsb-runtime-v2";
  const META_CACHE = "bsb-meta-v2";
  const CONTENT_PATH = "__bsb_content__/";
  const META_PATH = "__bsb_meta__/";
  const QUEUE_META = "queue.json";
  const QUEUE_LOCK_NAME = "bsb-offline-queue-runner";
  const QUEUE_MUTATION_LOCK_NAME = "bsb-offline-queue-mutation";
  const FALLBACK_QUEUE_LOCK_PREFIX = "locks/queue-mutation/";
  const FALLBACK_QUEUE_LOCK_TIMEOUT = 5000;
  const FALLBACK_QUEUE_LOCK_LEASE = 30000;
  const QUARTER_MUTATION_LOCK_PREFIX = "bsb-offline-quarter-";
  const CONTENT_MAINTENANCE_LOCK_NAME = "bsb-pwa-content-maintenance";
  const STATE_CHANNEL_NAME = "bsb-pwa-state-v2";
  const OFFLINE_SCHEMA = 2;
  const CORE_ASSET = /^assets\/(app|pwa)\.([a-f0-9]{64})\.(css|js)$/;
  const CORE_NAMES = ["app.css", "app.js", "pwa.js"];
  const HEX_64 = /^[a-f0-9]{64}$/;
  const QUARTER = /^\d{4}-(?:01|04|07|10)$/;
  const RETRY_DELAYS = Object.freeze([1000, 3000, 10000]);
  const MAX_CONCURRENT_RESOURCES = 3;
  const MAX_CONCURRENT_MANIFEST_CHECKS = 3;
  const AUTO_MAINTENANCE_SESSION_KEY = "bsb-offline-auto-maintenance-v2";
  const listeners = new Set();
  let queueRunner = null;
  let installPrompt = null;
  let updateRegistration = null;
  let refreshRequested = false;
  let appUpdateStatus = "";
  let quarterOnlineUpdate = null;
  let quarterUpdateBusy = false;
  let quarterUpdateStatus = "";
  let quarterFreshnessPromise = null;
  let queueMutation = Promise.resolve();
  let queueRetryTimer = null;
  let stateChannel = null;
  let capabilityState = "unsupported";
  let registrationPromise = null;
  let serviceWorkerRegistration = null;
  let registrationError = null;
  let autoMaintenancePromise = null;
  let autoMaintenanceNeedsOnlineRecovery = !navigator.onLine;
  let fallbackQueueLockSequence = 0;
  let activeFallbackQueueLock = null;
  const fallbackQueueLockPage = crypto.randomUUID?.()
    || [...crypto.getRandomValues(new Uint8Array(16))]
      .map((value) => value.toString(16).padStart(2, "0"))
      .join("");
  const quarterMutations = new Map();
  const watchedRegistrations = new WeakSet();
  const SETTINGS_AREAS = Object.freeze(["app", "storage", "quarter", "queue", "selector"]);
  try {
    if (typeof BroadcastChannel === "function") stateChannel = new BroadcastChannel(STATE_CHANNEL_NAME);
  } catch {
    stateChannel = null;
  }

  function supported() {
    return "serviceWorker" in navigator && "caches" in window && Boolean(crypto?.subtle);
  }

  if (supported()) capabilityState = "registering";

  function capabilityLabel() {
    return {
      unsupported: "unavailable",
      registering: "registering",
      ready: "ready",
      "upgrade-required": "refresh required",
      "registration-failed": "registration failed",
    }[capabilityState] || capabilityState;
  }

  function absolute(relative = "") {
    return new URL(relative, siteRoot);
  }

  function contentRequest(hash) {
    return new Request(absolute(`${CONTENT_PATH}${hash}`));
  }

  function metaRequest(name) {
    return new Request(absolute(`${META_PATH}${name}`));
  }

  function quarterMetaName(quarter) {
    return `quarters/${quarter}.json`;
  }

  function progressMetaName(quarter) {
    return `progress/${quarter}.json`;
  }

  async function readMeta(name) {
    const cache = await caches.open(META_CACHE);
    const response = await cache.match(metaRequest(name));
    if (!response) return null;
    try {
      return await response.json();
    } catch {
      return null;
    }
  }

  async function writeMeta(name, value) {
    const cache = await caches.open(META_CACHE);
    await assertFallbackQueueMutationLock(cache);
    await cache.put(
      metaRequest(name),
      new Response(JSON.stringify(value), {
        headers: { "Content-Type": "application/json; charset=utf-8" },
      }),
    );
    notify({ areas: metaAreas(name), name });
  }

  async function deleteMeta(name) {
    const cache = await caches.open(META_CACHE);
    await assertFallbackQueueMutationLock(cache);
    await cache.delete(metaRequest(name));
    notify({ areas: metaAreas(name), name });
  }

  function metaAreas(name) {
    if (name === QUEUE_META) return ["queue", "quarter"];
    if (name?.startsWith("progress/")) return ["queue", "quarter"];
    if (name?.startsWith("quarters/")) return ["quarter", "storage"];
    if (name?.startsWith("shell")) return ["app"];
    return [...SETTINGS_AREAS];
  }

  function normalizeNotify(value) {
    if (!value || typeof value !== "object") return { areas: [...SETTINGS_AREAS] };
    const areas = Array.isArray(value.areas)
      ? value.areas.filter((area) => SETTINGS_AREAS.includes(area))
      : [...SETTINGS_AREAS];
    return { ...value, areas: areas.length ? [...new Set(areas)] : [...SETTINGS_AREAS] };
  }

  function notify(eventOrBroadcast = true, broadcast = true) {
    const event = typeof eventOrBroadcast === "boolean"
      ? normalizeNotify(null)
      : normalizeNotify(eventOrBroadcast);
    if (typeof eventOrBroadcast === "boolean") broadcast = eventOrBroadcast;
    renderUpdateNotice();
    window.dispatchEvent(new CustomEvent("bsb:pwa-state", { detail: event }));
    for (const listener of listeners) listener(event);
    if (broadcast) stateChannel?.postMessage({ type: "state-changed", ...event });
  }

  function subscribe(listener) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }

  function contentLocksAvailable() {
    return typeof navigator.locks?.request === "function";
  }

  function withContentReferenceLease(callback) {
    if (!contentLocksAvailable()) return callback();
    let entered = false;
    return navigator.locks.request(
      CONTENT_MAINTENANCE_LOCK_NAME,
      { mode: "shared" },
      async () => {
        entered = true;
        return callback();
      },
    ).catch((error) => {
      if (entered) throw error;
      return callback();
    });
  }

  async function withContentGcLock(callback) {
    if (!contentLocksAvailable()) return false;
    let entered = false;
    try {
      return await navigator.locks.request(
        CONTENT_MAINTENANCE_LOCK_NAME,
        { mode: "exclusive" },
        async () => {
          entered = true;
          await callback();
          return true;
        },
      );
    } catch (error) {
      if (entered) throw error;
      return false;
    }
  }

  function safeResource(value) {
    if (!value || typeof value !== "object") throw new Error("资源记录无效");
    const relative = value.url;
    if (
      typeof relative !== "string"
      || !relative
      || relative.startsWith("/")
      || relative.includes("\\")
      || relative.includes("?")
      || relative.includes("#")
      || relative.split("/").some((part) => part === "." || part === "..")
    ) throw new Error("资源路径无效");
    const url = absolute(relative);
    if (url.origin !== location.origin || !url.href.startsWith(siteRoot.href)) {
      throw new Error("资源超出站点范围");
    }
    if (!HEX_64.test(value.content_hash)) throw new Error("资源哈希无效");
    if (!Number.isInteger(value.size_bytes) || value.size_bytes < 0) {
      throw new Error("资源大小无效");
    }
    return {
      url: relative,
      content_hash: value.content_hash,
      size_bytes: value.size_bytes,
    };
  }

  function validateQuarterManifest(value, expectedQuarter) {
    if (
      !value
      || typeof value !== "object"
      || value.schema !== OFFLINE_SCHEMA
      || value.quarter !== expectedQuarter
      || typeof value.revision !== "string"
      || !value.revision
      || !HEX_64.test(value.data_revision || "")
      || !Array.isArray(value.resources)
      || value.resources.length === 0
    ) throw new Error("季度清单无效");
    const seen = new Set();
    const sizesByHash = new Map();
    const resources = value.resources.map((item) => {
      const resource = safeResource(item);
      if (seen.has(resource.url)) throw new Error("季度清单含重复资源");
      const knownSize = sizesByHash.get(resource.content_hash);
      if (knownSize !== undefined && knownSize !== resource.size_bytes) {
        throw new Error("季度清单含冲突资源大小");
      }
      sizesByHash.set(resource.content_hash, resource.size_bytes);
      seen.add(resource.url);
      return resource;
    });
    const core = resources.filter(({ url }) => url.startsWith("assets/"));
    if (core.length !== CORE_NAMES.length || core.some((resource, index) => {
      const match = CORE_ASSET.exec(resource.url);
      return !match || `${match[1]}.${match[3]}` !== CORE_NAMES[index]
        || match[2] !== resource.content_hash;
    })) throw new Error("季度公共资源无效");
    const data = resources.find(({ url }) => url === `data/quarters/${expectedQuarter}.json`);
    if (!seen.has(`${expectedQuarter}/index.html`) || data?.content_hash !== value.data_revision) {
      throw new Error("季度页面或数据摘要缺失");
    }
    return {
      schema: OFFLINE_SCHEMA,
      quarter: expectedQuarter,
      revision: value.revision,
      data_revision: value.data_revision,
      resources,
    };
  }

  async function fetchQuarterManifest(quarter) {
    if (!QUARTER.test(quarter)) throw new Error("季度编号无效");
    const response = await fetch(absolute(`data/offline-v2/${quarter}.json`), {
      cache: "no-store",
      credentials: "same-origin",
    });
    if (!response.ok) throw new Error("季度清单不可用");
    return validateQuarterManifest(await response.json(), quarter);
  }

  async function sha256(buffer) {
    const digest = await crypto.subtle.digest("SHA-256", buffer);
    return [...new Uint8Array(digest)]
      .map((value) => value.toString(16).padStart(2, "0"))
      .join("");
  }

  async function verifiedResponse(response, resource) {
    if (!response || !response.ok) throw new Error("资源请求失败");
    const body = response.clone();
    const buffer = await body.arrayBuffer();
    if (buffer.byteLength !== resource.size_bytes) throw new Error("资源大小校验失败");
    if (await sha256(buffer) !== resource.content_hash) throw new Error("资源哈希校验失败");
    return response.clone();
  }

  async function existingContent(resource) {
    const cache = await caches.open(CONTENT_CACHE);
    const key = contentRequest(resource.content_hash);
    const response = await cache.match(key);
    if (!response) return false;
    try {
      await verifiedResponse(response, resource);
      return true;
    } catch {
      await withContentGcLock(async () => {
        await cache.delete(key);
      });
      return false;
    }
  }

  async function putContent(resource, response, generation = null) {
    return withContentReferenceLease(async () => {
      if (generation) await assertQueueGeneration(generation);
      const content = await caches.open(CONTENT_CACHE);
      await content.put(contentRequest(resource.content_hash), response);
    });
  }

  async function promoteRuntime(resource, generation = null) {
    const runtime = await caches.open(RUNTIME_CACHE);
    const candidates = [
      new Request(absolute(resource.url)),
      new Request(absolute(`${resource.url}?v=${resource.content_hash}`)),
    ];
    for (const request of candidates) {
      const response = await runtime.match(request);
      if (!response) continue;
      try {
        const verified = await verifiedResponse(response, resource);
        await putContent(resource, verified, generation);
        for (const candidate of candidates) await runtime.delete(candidate);
        return true;
      } catch (error) {
        if (error instanceof StaleQueueError) throw error;
        await runtime.delete(request);
      }
    }
    return false;
  }

  function delay(milliseconds) {
    return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
  }

  async function fetchVerified(resource, generation = null) {
    let lastError = null;
    for (let attempt = 0; attempt <= RETRY_DELAYS.length; attempt += 1) {
      if (generation) await assertQueueGeneration(generation);
      if (attempt > 0) {
        await delay(RETRY_DELAYS[attempt - 1]);
        if (generation) await assertQueueGeneration(generation);
      }
      try {
        const response = await fetch(absolute(resource.url), {
          cache: "no-store",
          credentials: "same-origin",
        });
        const verified = await verifiedResponse(response, resource);
        await putContent(resource, verified, generation);
        return;
      } catch (error) {
        if (error instanceof StaleQueueError) throw error;
        lastError = error;
      }
    }
    throw lastError || new Error("资源请求失败");
  }

  async function ensureResource(resource, generation = null) {
    if (await existingContent(resource)) return;
    if (await promoteRuntime(resource, generation)) return;
    await fetchVerified(resource, generation);
  }

  function initialQuarterState(quarter) {
    return {
      schema: 1,
      quarter,
      status: "NONE",
      active: null,
      staging: null,
      error: null,
    };
  }

  async function getQuarterState(quarter) {
    return await readMeta(quarterMetaName(quarter)) || initialQuarterState(quarter);
  }

  async function listQuarterStates() {
    if (!supported()) return [];
    const cache = await caches.open(META_CACHE);
    const values = [];
    for (const request of await cache.keys()) {
      if (!request.url.includes(`${META_PATH}quarters/`)) continue;
      const response = await cache.match(request);
      if (!response) continue;
      try {
        const value = await response.json();
        if (QUARTER.test(value?.quarter || "")) values.push(value);
      } catch {
        // Invalid records are not displayed as downloaded quarters.
      }
    }
    return values.sort((left, right) => right.quarter.localeCompare(left.quarter));
  }

  async function readActiveQuarterData(quarter) {
    if (!supported() || !QUARTER.test(quarter || "")) {
      throw new Error("本机离线资料不可用");
    }
    return withContentReferenceLease(async () => {
      const state = await getQuarterState(quarter);
      if (
        state.quarter !== quarter
        || !["COMPLETE", "UPDATE_AVAILABLE", "UPDATE_INCOMPLETE"].includes(state.status)
        || !state.active
        || (state.status === "COMPLETE"
          && state.staging !== null
          && state.staging !== undefined)
      ) throw new Error("季度没有可用的活动离线资料");

      const manifest = validateQuarterManifest(state.active, quarter);
      const resource = manifest.resources.find(
        (item) => item.url === `data/quarters/${quarter}.json`,
      );
      if (!resource || manifest.data_revision !== resource.content_hash) {
        throw new Error("季度数据与活动清单不一致");
      }

      const content = await caches.open(CONTENT_CACHE);
      const stored = await content.match(contentRequest(resource.content_hash));
      const verified = await verifiedResponse(stored, resource);
      const payload = await verified.json();
      if (
        !payload
        || typeof payload !== "object"
        || payload.quarter !== quarter
        || !Array.isArray(payload.tv?.premiere)
        || !Array.isArray(payload.tv?.continuing)
        || !Array.isArray(payload.movie?.premiere)
      ) throw new Error("季度数据结构无效");

      return {
        quarter,
        status: state.status,
        revision: manifest.revision,
        data_revision: manifest.data_revision,
        payload,
      };
    });
  }

  async function writeQuarterStateUnlocked(state) {
    await writeMeta(quarterMetaName(state.quarter), state);
  }

  async function deleteQuarterStateUnlocked(quarter) {
    await deleteMeta(quarterMetaName(quarter));
  }

  async function deleteQuarterProgressUnlocked(quarter) {
    await deleteMeta(progressMetaName(quarter));
  }

  function newGeneration() {
    if (typeof crypto?.randomUUID === "function") return crypto.randomUUID();
    return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }

  function emptyQueue() {
    return {
      schema: 2,
      generation: null,
      state: "idle",
      labels: [],
      current: null,
      succeeded: [],
      failed: [],
      errors: [],
    };
  }

  function queueList(values) {
    return normalizeQuarterLabels(Array.isArray(values) ? values : []);
  }

  function normalizeQueue(value) {
    if (!value || typeof value !== "object" || value.schema !== 2) {
      return emptyQueue();
    }
    const queue = emptyQueue();
    const labels = queueList(value.labels);
    const succeeded = queueList(value.succeeded);
    const failed = queueList(value.failed).filter((label) => !succeeded.includes(label));
    return {
      ...queue,
      generation: typeof value.generation === "string" && value.generation
        ? value.generation
        : null,
      state: [
        "idle",
        "downloading",
        "waiting-network",
        "waiting-service-worker",
        "paused",
        "cancelled",
      ].includes(value.state) ? value.state : "idle",
      labels,
      current: QUARTER.test(value.current || "") && labels.includes(value.current)
        ? value.current
        : null,
      succeeded: succeeded.filter((label) => labels.includes(label)),
      failed: failed.filter((label) => labels.includes(label)),
      errors: Array.isArray(value.errors)
        ? value.errors.filter((item) => item && typeof item === "object").slice(-50)
        : [],
    };
  }

  async function readQueue() {
    return normalizeQueue(await readMeta(QUEUE_META));
  }

  async function currentQueue() {
    const queue = await readQueue();
    if (!queue.current) return { ...queue, completed: [...queue.succeeded], progress: null };
    return {
      ...queue,
      completed: [...queue.succeeded],
      progress: await readMeta(progressMetaName(queue.current)),
    };
  }

  function enqueueQueueMutation(operationCallback) {
    const operation = queueMutation.then(async () => {
      const mutate = async () => operationCallback();
      if (typeof navigator.locks?.request !== "function") {
        return withFallbackQueueMutationLock(mutate);
      }
      let entered = false;
      try {
        return await navigator.locks.request(
          QUEUE_MUTATION_LOCK_NAME,
          { mode: "exclusive" },
          async () => {
            entered = true;
            return mutate();
          },
        );
      } catch (error) {
        if (entered) throw error;
        return mutate();
      }
    });
    queueMutation = operation.catch(() => {});
    return operation;
  }

  function fallbackQueueLockName(kind, token) {
    return `${FALLBACK_QUEUE_LOCK_PREFIX}${kind}/${token}.json`;
  }

  async function fallbackQueueLockKeys(cache, kind) {
    const prefix = absolute(`${META_PATH}${FALLBACK_QUEUE_LOCK_PREFIX}${kind}/`).href;
    return (await cache.keys()).filter((request) => request.url.startsWith(prefix));
  }

  async function fallbackQueueLockRecords(cache, kind) {
    const records = [];
    for (const request of await fallbackQueueLockKeys(cache, kind)) {
      const response = await cache.match(request);
      if (!response) continue;
      try {
        const value = await response.json();
        if (
          typeof value?.token === "string"
          && value.token
          && Number.isFinite(value?.expires_at)
        ) {
          if (value.expires_at <= Date.now()) await cache.delete(request);
          else records.push(value);
          continue;
        }
      } catch {
        // Fall through to the fail-closed error below.
      }
      throw new Error("离线队列锁记录无效");
    }
    return records;
  }

  async function fallbackQueueTickets(cache) {
    const tickets = await fallbackQueueLockRecords(cache, "tickets");
    if (tickets.some((value) => !Number.isInteger(value.ticket) || value.ticket <= 0)) {
      throw new Error("离线队列锁记录无效");
    }
    return tickets;
  }

  async function assertFallbackQueueMutationLock(cache) {
    if (!activeFallbackQueueLock) return;
    const response = await cache.match(activeFallbackQueueLock.ticketKey);
    if (!response) throw new Error("离线队列锁已失效");
    try {
      const value = await response.json();
      if (
        value?.token === activeFallbackQueueLock.token
        && Number.isFinite(value?.expires_at)
        && value.expires_at > Date.now()
      ) return;
    } catch {
      // Fall through to the stale-owner error below.
    }
    throw new Error("离线队列锁已失效");
  }

  async function withFallbackQueueMutationLock(callback) {
    const cache = await caches.open(META_CACHE);
    fallbackQueueLockSequence += 1;
    const token = `${fallbackQueueLockPage}-${fallbackQueueLockSequence}`;
    const choosing = metaRequest(fallbackQueueLockName("choosing", token));
    const ticketKey = metaRequest(fallbackQueueLockName("tickets", token));
    const deadline = Date.now() + FALLBACK_QUEUE_LOCK_TIMEOUT;
    const expiresAt = Date.now() + FALLBACK_QUEUE_LOCK_LEASE;
    let ticketWritten = false;
    await cache.put(choosing, new Response(JSON.stringify({ token, expires_at: expiresAt })));
    try {
      const currentTickets = await fallbackQueueTickets(cache);
      const ticket = currentTickets.reduce(
        (maximum, item) => Math.max(maximum, item.ticket),
        0,
      ) + 1;
      await cache.put(
        ticketKey,
        new Response(JSON.stringify({ ticket, token, expires_at: expiresAt }), {
          headers: { "Content-Type": "application/json; charset=utf-8" },
        }),
      );
      ticketWritten = true;
      await cache.delete(choosing);

      while (true) {
        const choosingRecords = await fallbackQueueLockRecords(cache, "choosing");
        if (!choosingRecords.length) {
          const tickets = await fallbackQueueTickets(cache);
          tickets.sort((left, right) => (
            left.ticket - right.ticket || left.token.localeCompare(right.token)
          ));
          if (tickets[0]?.token === token) {
            activeFallbackQueueLock = { token, ticketKey };
            try {
              return await callback();
            } finally {
              activeFallbackQueueLock = null;
            }
          }
        }
        if (Date.now() >= deadline) {
          throw new Error("无法安全串行化离线队列，请关闭其他页面后重试");
        }
        await delay(10);
      }
    } finally {
      await cache.delete(choosing);
      if (ticketWritten) await cache.delete(ticketKey);
    }
  }

  function updateQueue(mutator) {
    return enqueueQueueMutation(async () => {
      const current = await readQueue();
      // Returning the same queue means there is no state transition to
      // persist. Avoid a redundant cache write and a cross-tab refresh.
      const changed = mutator(current);
      if (changed === current) return current;
      const next = normalizeQueue(changed);
      await writeMeta(QUEUE_META, next);
      return next;
    });
  }

  function updateOwnedQueue(generation, mutator) {
    return updateQueue((current) => (
      current.generation === generation ? mutator(current) : current
    ));
  }

  function quarterMutationLockName(quarter) {
    return `${QUARTER_MUTATION_LOCK_PREFIX}${quarter}-mutation`;
  }

  function mergeQueueLabels(queue, labels) {
    const additions = queueList([...(queue.labels || []), ...labels]);
    const current = queue.current && additions.includes(queue.current) ? queue.current : null;
    const ordered = current
      ? [current, ...additions.filter((label) => label !== current)]
      : additions;
    const requeued = queueList(labels);
    return {
      ...queue,
      labels: ordered,
      failed: queue.failed.filter((label) => !requeued.includes(label)),
      errors: queue.errors.filter((item) => !requeued.includes(item?.quarter)),
    };
  }

  function canRunGuaranteedQueue() {
    return capabilityState === "ready" && Boolean(serviceWorkerRegistration?.active);
  }

  async function parkQueueForServiceWorker(generation = null) {
    return updateQueue((current) => (
      (!generation || current.generation === generation)
      && ["downloading", "waiting-network"].includes(current.state)
        ? { ...current, state: "waiting-service-worker" }
        : current
    ));
  }

  function shortError(error) {
    const text = error instanceof Error ? error.message : String(error || "下载失败");
    return text
      .replace(/https?:\/\/\S+/g, "资源")
      .replace(/[A-Za-z]:[\\/]\S+/g, "本地路径")
      .slice(0, 160);
  }

  async function waitUntilRunnable(generation) {
    while (true) {
      const queue = await readQueue();
      if (queue.generation !== generation || ["cancelled", "idle"].includes(queue.state)) {
        return false;
      }
      if (!canRunGuaranteedQueue()) {
        await parkQueueForServiceWorker(generation);
        return false;
      }
      if (queue.state === "downloading" && navigator.onLine) return true;
      await delay(150);
    }
  }

  class StaleQueueError extends Error {
    constructor() {
      super("queue generation is no longer owned");
      this.name = "StaleQueueError";
    }
  }

  function withQuarterMutation(quarter, callback) {
    // Every quarter transaction enters the quarter lock before the shared
    // queue lock. Callers must keep network and verification work outside it.
    const previous = quarterMutations.get(quarter) || Promise.resolve();
    const operation = previous.then(async () => withContentReferenceLease(async () => {
      const runWithQueueLock = () => enqueueQueueMutation(callback);
      const runWithQuarterLock = () => {
        if (typeof navigator.locks?.request !== "function") return runWithQueueLock();
        let quarterEntered = false;
        return navigator.locks.request(
          quarterMutationLockName(quarter),
          { mode: "exclusive" },
          async () => {
            quarterEntered = true;
            return runWithQueueLock();
          },
        ).catch((error) => {
          if (quarterEntered) throw error;
          return runWithQueueLock();
        });
      };
      return runWithQuarterLock();
    }));
    const tracked = operation.catch(() => {});
    quarterMutations.set(quarter, tracked);
    return operation.finally(() => {
      if (quarterMutations.get(quarter) === tracked) quarterMutations.delete(quarter);
    });
  }

  function updateOwnedQuarterDownloadState(quarter, generation, mutator) {
    return withQuarterMutation(quarter, async () => {
      const queue = await readQueue();
      if (queue.generation !== generation || queue.state === "cancelled") {
        throw new StaleQueueError();
      }
      const current = await getQuarterState(quarter);
      const progress = await readMeta(progressMetaName(quarter));
      const result = await mutator(current, progress);
      if (!result) return { state: current, progress };
      const latestQueue = await readQueue();
      if (latestQueue.generation !== generation || latestQueue.state === "cancelled") {
        throw new StaleQueueError();
      }
      const nextState = result.state || current;
      if (result.state) await writeQuarterStateUnlocked(nextState);
      if (Object.prototype.hasOwnProperty.call(result, "progress")) {
        if (result.progress === null) await deleteQuarterProgressUnlocked(quarter);
        else await writeMeta(progressMetaName(quarter), result.progress);
      }
      return {
        state: nextState,
        progress: Object.prototype.hasOwnProperty.call(result, "progress")
          ? result.progress
          : progress,
      };
    });
  }

  function updateQuarterDownloadState(quarter, generation, mutator) {
    return updateOwnedQuarterDownloadState(quarter, generation, mutator);
  }

  async function assertQueueGeneration(generation) {
    const queue = await readQueue();
    if (queue.generation !== generation || queue.state === "cancelled") {
      throw new StaleQueueError();
    }
    return queue;
  }

  function quarterProgress(quarter, resources, verified) {
    return {
      quarter,
      verified_resources: resources.filter((item) => verified.has(item.content_hash)).length,
      total_resources: resources.length,
      verified_bytes: resources
        .filter((item) => verified.has(item.content_hash))
        .reduce((total, item) => total + item.size_bytes, 0),
      total_bytes: resources.reduce((total, item) => total + item.size_bytes, 0),
    };
  }

  async function downloadResources(quarter, manifest, state, generation) {
    const resources = manifest.resources;
    const verified = new Set(state.staging?.verified_hashes || []);
    const inFlight = new Map();
    let cursor = 0;
    let failure = null;

    function ensureShared(resource) {
      const hash = resource.content_hash;
      if (!inFlight.has(hash)) {
        const operation = ensureResource(resource, generation).finally(() => inFlight.delete(hash));
        inFlight.set(hash, operation);
      }
      return inFlight.get(hash);
    }

    async function worker() {
      while (cursor < resources.length && !failure) {
        if (!await waitUntilRunnable(generation)) return;
        if (cursor >= resources.length || failure) return;
        const resourceIndex = cursor;
        cursor += 1;
        await assertQueueGeneration(generation);
        const resource = resources[resourceIndex];
        if (!resource) throw new Error("季度资源索引无效");
        if (verified.has(resource.content_hash)) continue;
        try {
          await ensureShared(resource);
          await assertQueueGeneration(generation);
          if (verified.has(resource.content_hash)) continue;
          // Claim the logical hash before the metadata transaction. A second
          // worker can reuse the completed fetch while the owner commits the
          // hash; a failed commit leaves the persisted closure incomplete and
          // forces the next resume to re-persist it.
          verified.add(resource.content_hash);
          const result = await updateQuarterDownloadState(
            quarter,
            generation,
            (current) => {
              if (!current.staging || current.staging.revision !== manifest.revision) {
                throw new StaleQueueError();
              }
              const nextVerified = new Set(current.staging.verified_hashes || []);
              nextVerified.add(resource.content_hash);
              return {
                state: {
                  ...current,
                  status: current.active ? "UPDATE_INCOMPLETE" : "INCOMPLETE",
                  staging: {
                    ...current.staging,
                    verified_hashes: [...nextVerified].sort(),
                  },
                  error: null,
                },
                progress: quarterProgress(quarter, resources, nextVerified),
              };
            },
          );
          for (const hash of result.state.staging?.verified_hashes || []) {
            verified.add(hash);
          }
        } catch (error) {
          failure = error;
        }
      }
    }

    await Promise.all(
      Array.from(
        { length: Math.min(MAX_CONCURRENT_RESOURCES, resources.length) },
        () => worker(),
      ),
    );
    await assertQueueGeneration(generation);
    if (failure) throw failure;
    if (!resources.every((item) => verified.has(item.content_hash))) {
      throw new Error("季度资源尚未完整校验");
    }
    return await getQuarterState(quarter);
  }

  async function verifyManifestContentClosure(manifest, generation) {
    const unique = new Map();
    for (const resource of manifest.resources) unique.set(resource.content_hash, resource);
    for (const resource of unique.values()) {
      await assertQueueGeneration(generation);
      let ready = await existingContent(resource);
      if (!ready) {
        await ensureResource(resource, generation);
        await assertQueueGeneration(generation);
        ready = await existingContent(resource);
      }
      if (!ready) {
        throw new Error("季度内容缓存未完整校验");
      }
    }
  }

  async function downloadQuarter(quarter, generation) {
    let manifest;
    try {
      await assertQueueGeneration(generation);
      manifest = await fetchQuarterManifest(quarter);
    } catch (error) {
      if (error instanceof StaleQueueError) throw error;
      await updateQuarterDownloadState(quarter, generation, (current) => ({
        state: {
          ...current,
          status: current.active ? "UPDATE_AVAILABLE" : "INCOMPLETE",
          error: shortError(error),
        },
        progress: null,
      }));
      throw error;
    }
    const prepared = await updateQuarterDownloadState(
      quarter,
      generation,
      (current) => {
        if (current.active?.revision === manifest.revision && !current.staging) {
          return {
            state: { ...current, status: "COMPLETE", error: null },
            progress: null,
          };
        }
        const verified = current.staging?.revision === manifest.revision
          ? new Set(current.staging.verified_hashes || [])
          : new Set();
        return {
          state: {
            ...current,
            status: current.active ? "UPDATE_INCOMPLETE" : "INCOMPLETE",
            staging: { ...manifest, verified_hashes: [...verified].sort() },
            error: null,
          },
          progress: quarterProgress(quarter, manifest.resources, verified),
        };
      },
    );
    let state = prepared.state;
    if (state.active?.revision === manifest.revision && !state.staging) return state;
    try {
      state = await downloadResources(quarter, manifest, state, generation);
      await assertQueueGeneration(generation);
      await verifyManifestContentClosure(manifest, generation);
      const promoted = await updateQuarterDownloadState(
        quarter,
        generation,
        (current) => {
          if (!current.staging || current.staging.revision !== manifest.revision) {
            throw new Error("季度下载状态已变更");
          }
          const verified = new Set(current.staging.verified_hashes || []);
          if (!manifest.resources.every((item) => verified.has(item.content_hash))) {
            throw new Error("季度资源尚未完整校验");
          }
          return {
            state: {
              ...current,
              status: "COMPLETE",
              active: manifest,
              staging: null,
              auto_maintenance: null,
              error: null,
            },
            progress: null,
          };
        },
      );
      state = promoted.state;
      await garbageCollect();
      return state;
    } catch (error) {
      if (error instanceof StaleQueueError) throw error;
      await updateQuarterDownloadState(quarter, generation, (current) => {
        const keepComplete = current.auto_maintenance === "package"
          && current.active?.data_revision === manifest.data_revision;
        return {
          state: {
            ...current,
            status: keepComplete ? "COMPLETE"
              : current.active ? "UPDATE_INCOMPLETE" : "INCOMPLETE",
            staging: keepComplete ? null : current.staging,
            auto_maintenance: keepComplete ? "package" : null,
            error: shortError(error),
          },
        };
      });
      throw error;
    }
  }

  async function ensureServiceWorkerReady() {
    if (!supported()) throw new Error("浏览器不支持离线下载");
    const registration = await getOrStartServiceWorkerRegistration();
    if (!registration || capabilityState !== "ready") {
      throw new Error("Service Worker 尚未就绪，无法保证离线下载");
    }
    return registration;
  }

  function normalizeQuarterLabels(labels) {
    return [...new Set(labels.filter((label) => QUARTER.test(label)))].sort().reverse();
  }

  async function markPackageMaintenance(labels) {
    for (const quarter of normalizeQuarterLabels(labels)) {
      await withQuarterMutation(quarter, async () => {
        const current = await getQuarterState(quarter);
        if (!current.active || current.staging) return;
        await writeQuarterStateUnlocked({
          ...current,
          auto_maintenance: "package",
        });
      });
    }
  }

  async function enqueue(labels, options = {}) {
    await ensureServiceWorkerReady();
    const normalized = normalizeQuarterLabels(labels);
    if (!normalized.length) return currentQueue();
    const packageMaintenance = normalizeQuarterLabels(options.packageMaintenance || []);
    if (packageMaintenance.length) await markPackageMaintenance(packageMaintenance);
    const queue = await updateQueue((current) => {
      if (
        current.generation
        && [
          "downloading",
          "waiting-network",
          "waiting-service-worker",
          "paused",
        ].includes(current.state)
      ) {
        const merged = mergeQueueLabels(current, normalized);
        return current.state === "waiting-service-worker"
          ? {
              ...merged,
              state: navigator.onLine ? "downloading" : "waiting-network",
            }
          : merged;
      }
      return {
        ...emptyQueue(),
        generation: newGeneration(),
        state: navigator.onLine ? "downloading" : "waiting-network",
        labels: normalized,
      };
    });
    runQueue();
    return queue;
  }

  async function processQueue() {
    const initial = await readQueue();
    const generation = initial.generation;
    if (!generation) return;
    while (true) {
      if (!canRunGuaranteedQueue()) {
        await parkQueueForServiceWorker(generation);
        return;
      }
      let queue = await readQueue();
      if (queue.generation !== generation || ["idle", "paused", "cancelled"].includes(queue.state)) return;
      if (queue.state === "waiting-service-worker") {
        queue = await updateOwnedQueue(generation, (current) => (
          current.state === "waiting-service-worker"
            ? {
                ...current,
                state: navigator.onLine ? "downloading" : "waiting-network",
              }
            : current
        ));
        if (queue.state !== "downloading" && queue.state !== "waiting-network") return;
      }
      if (!navigator.onLine) {
        if (queue.state !== "waiting-network") {
          queue = await updateOwnedQueue(generation, (current) => (
            current.state === "downloading"
              ? { ...current, state: "waiting-network" }
              : current
          ));
        }
        if (!await waitUntilRunnable(generation)) return;
        continue;
      }
      if (queue.state === "waiting-network") {
        queue = await updateOwnedQueue(generation, (current) => (
          current.state === "waiting-network" && navigator.onLine
            ? { ...current, state: "downloading" }
            : current
        ));
      }
      const remaining = queue.labels.filter(
        (label) => !queue.succeeded.includes(label) && !queue.failed.includes(label),
      );
      if (!remaining.length) {
        queue = await updateOwnedQueue(generation, (current) => (
          { ...current, state: "idle", current: null }
        ));
        return;
      }
      const quarter = remaining[0];
      queue = await updateOwnedQueue(generation, (current) => (
        current.state === "downloading"
        && current.labels.includes(quarter)
        && !current.succeeded.includes(quarter)
        && !current.failed.includes(quarter)
          ? { ...current, current: quarter }
          : current
      ));
      if (queue.generation !== generation) return;
      if (queue.state !== "downloading" || queue.current !== quarter) continue;
      try {
        await updateOwnedQuarterDownloadState(quarter, generation, () => ({
          progress: null,
        }));
      } catch (error) {
        if (error instanceof StaleQueueError) return;
        throw error;
      }
      try {
        await downloadQuarter(quarter, generation);
        queue = await updateOwnedQueue(generation, (current) => {
          if (current.state === "cancelled") return current;
          return {
            ...current,
            succeeded: [...new Set([...current.succeeded, quarter])],
            current: null,
            errors: current.errors.filter((item) => item?.quarter !== quarter),
          };
        });
        if (queue.generation !== generation || queue.state === "cancelled") return;
      } catch (error) {
        if (error instanceof StaleQueueError) return;
        queue = await updateOwnedQueue(generation, (current) => {
          if (["paused", "cancelled", "waiting-network", "waiting-service-worker"].includes(current.state)) {
            return current;
          }
          return {
            ...current,
            failed: [...new Set([...current.failed, quarter])],
            current: null,
            errors: [
              ...current.errors,
              { quarter, stage: "resource", summary: shortError(error) },
            ].slice(-50),
          };
        });
        if (
          queue.generation !== generation
          || ["paused", "cancelled", "waiting-network", "waiting-service-worker"].includes(queue.state)
        ) return;
      }
    }
  }

  function retryQueueLater() {
    if (queueRetryTimer !== null) return;
    queueRetryTimer = window.setTimeout(() => {
      queueRetryTimer = null;
      runQueue();
    }, 1000);
  }

  async function runQueueWithOwnership() {
    if (typeof navigator.locks?.request !== "function") {
      await processQueue();
      return;
    }
    let acquired = false;
    try {
      await navigator.locks.request(
        QUEUE_LOCK_NAME,
        { mode: "exclusive", ifAvailable: true },
        async (lock) => {
          if (!lock) return;
          acquired = true;
          await processQueue();
        },
      );
    } catch {
      // A browser with a partial Web Locks implementation remains safe via generations.
      await processQueue();
      return;
    }
    if (!acquired) retryQueueLater();
  }

  function runQueue() {
    if (!canRunGuaranteedQueue()) return parkQueueForServiceWorker();
    if (!queueRunner) {
      queueRunner = runQueueWithOwnership().finally(async () => {
        queueRunner = null;
        const queue = await readQueue();
        if (["downloading", "waiting-network"].includes(queue.state) && navigator.onLine) {
          retryQueueLater();
        }
      });
    }
    return queueRunner;
  }

  async function waitForQueueRunnerQuiescent() {
    if (typeof navigator.locks?.request === "function") {
      let entered = false;
      try {
        await navigator.locks.request(
          QUEUE_LOCK_NAME,
          { mode: "exclusive" },
          async () => {
            entered = true;
          },
        );
        return entered;
      } catch {
        return false;
      }
    }
    const runner = queueRunner;
    if (!runner) return false;
    try {
      await runner;
      return true;
    } catch {
      return false;
    }
  }

  stateChannel?.addEventListener("message", async (event) => {
    if (event.data?.type !== "state-changed") return;
    notify({ areas: event.data.areas, name: event.data.name, reason: "cross-tab" }, false);
    // A transient cache read failure already reaches the settings retry UI.
    // Never infer an empty queue or start work without a readable snapshot.
    const queue = await readQueue().catch(() => null);
    if (queue && ["downloading", "waiting-network"].includes(queue.state)) runQueue();
  });

  async function pauseQueue() {
    await updateQueue((queue) => (
      ["downloading", "waiting-network"].includes(queue.state)
        ? { ...queue, state: "paused" }
        : queue
    ));
  }

  async function resumeQueue() {
    if (!canRunGuaranteedQueue()) {
      return updateQueue((current) => (
        ["downloading", "waiting-network", "paused"].includes(current.state)
          ? { ...current, state: "waiting-service-worker" }
          : current
      ));
    }
    const queue = await updateQueue((current) => (
      ["paused", "waiting-network"].includes(current.state)
        ? {
            ...current,
            state: navigator.onLine ? "downloading" : "waiting-network",
          }
        : current.state === "cancelled"
          ? {
              ...current,
              generation: newGeneration(),
              state: navigator.onLine ? "downloading" : "waiting-network",
              failed: [],
              errors: [],
            }
        : current
    ));
    if (["downloading", "waiting-network"].includes(queue.state)) {
      runQueue();
    }
  }

  async function cancelQueue() {
    await updateQueue((queue) => ({
      ...queue,
      state: "cancelled",
      current: null,
    }));
  }

  async function referencedHashes() {
    const keep = new Set();
    const shell = await readMeta("shell.json");
    for (const item of shell?.resources || []) keep.add(item.content_hash);
    const meta = await caches.open(META_CACHE);
    for (const request of await meta.keys()) {
      if (!request.url.includes(`${META_PATH}shell-pending-`)) continue;
      const response = await meta.match(request);
      if (!response) continue;
      try {
        const pending = await response.json();
        for (const item of pending?.resources || []) {
          if (HEX_64.test(item?.content_hash)) keep.add(item.content_hash);
        }
      } catch {
        // Invalid pending metadata cannot establish an offline guarantee.
      }
    }
    for (const state of await listQuarterStates()) {
      for (const manifest of [state.active, state.staging]) {
        for (const item of manifest?.resources || []) keep.add(item.content_hash);
      }
    }
    return keep;
  }

  async function garbageCollect() {
    return withContentGcLock(async () => {
      const keep = await referencedHashes();
      const content = await caches.open(CONTENT_CACHE);
      for (const request of await content.keys()) {
        const hash = request.url.slice(request.url.lastIndexOf("/") + 1);
        if (!keep.has(hash)) await content.delete(request);
      }
    });
  }

  async function removeQuarter(quarter) {
    await withQuarterMutation(quarter, async () => {
      const current = await readQueue();
      if (current.current === quarter) {
        throw new Error("请先取消当前下载或更新，再移除季度");
      }
      const labels = current.labels.filter((label) => label !== quarter);
      if (current.labels.includes(quarter)) {
        await writeMeta(QUEUE_META, {
          ...current,
          labels,
          succeeded: current.succeeded.filter((label) => label !== quarter),
          failed: current.failed.filter((label) => label !== quarter),
          errors: current.errors.filter((item) => item?.quarter !== quarter),
          state: labels.length ? current.state : "idle",
          current: labels.length ? current.current : null,
        });
      }
      await deleteQuarterStateUnlocked(quarter);
      await deleteQuarterProgressUnlocked(quarter);
    });
    if (await waitForQueueRunnerQuiescent()) await garbageCollect();
  }

  async function detectUpdates() {
    const result = { dataUpdates: [], packageMaintenance: [], current: [] };
    Object.defineProperty(result, "hadError", {
      configurable: true,
      enumerable: false,
      value: false,
      writable: true,
    });
    if (!navigator.onLine) return result;
    const snapshots = (await listQuarterStates()).filter((snapshot) => snapshot.active);
    const classifications = new Map();
    let cursor = 0;
    const inspect = async () => {
      while (cursor < snapshots.length) {
        const snapshot = snapshots[cursor];
        cursor += 1;
        try {
          // Network I/O stays outside the quarter transaction. The snapshot is
          // only a compare-and-set guard for the short metadata write below.
          const current = await fetchQuarterManifest(snapshot.quarter);
          const classification = await withQuarterMutation(snapshot.quarter, async () => {
            const latest = await getQuarterState(snapshot.quarter);
            if (
              !latest.active
              || latest.active.revision !== snapshot.active.revision
              || latest.staging
            ) return null;
            if (latest.active.data_revision !== current.data_revision) {
              await writeQuarterStateUnlocked({ ...latest, status: "UPDATE_AVAILABLE" });
              return "DATA_UPDATE";
            }
            if (current.revision === latest.active.revision) return "NONE";
            return "PACKAGE_MAINTENANCE";
          });
          classifications.set(snapshot.quarter, classification);
        } catch {
          result.hadError = true;
          // Update detection is best effort and never damages active metadata.
        }
      }
    };
    await Promise.all(
      Array.from(
        { length: Math.min(MAX_CONCURRENT_MANIFEST_CHECKS, snapshots.length) },
        () => inspect(),
      ),
    );
    for (const snapshot of snapshots) {
      const classification = classifications.get(snapshot.quarter);
      if (classification === "DATA_UPDATE") result.dataUpdates.push(snapshot.quarter);
      if (classification === "PACKAGE_MAINTENANCE") {
        result.packageMaintenance.push(snapshot.quarter);
      }
      if (classification === "NONE") result.current.push(snapshot.quarter);
    }
    return result;
  }

  function autoMaintenanceWasChecked() {
    try {
      return sessionStorage.getItem(AUTO_MAINTENANCE_SESSION_KEY) === "complete";
    } catch {
      return false;
    }
  }

  function markAutoMaintenanceChecked() {
    try {
      sessionStorage.setItem(AUTO_MAINTENANCE_SESSION_KEY, "complete");
    } catch {
      // Session storage can be unavailable in private browsing.
    }
  }

  async function autoMaintainDownloadedQuarters({ force = false } = {}) {
    if (autoMaintenancePromise) return autoMaintenancePromise;
    autoMaintenancePromise = (async () => {
      if (!supported() || !navigator.onLine || !canRunGuaranteedQueue()) return null;
      if (!force && autoMaintenanceWasChecked()) return null;
      const result = await detectUpdates();
      if (result.hadError) return result;
      const labels = [...result.dataUpdates, ...result.packageMaintenance];
      if (labels.length) {
        await enqueue(labels, { packageMaintenance: result.packageMaintenance });
      }
      markAutoMaintenanceChecked();
      return result;
    })().catch(() => null).finally(() => {
      autoMaintenancePromise = null;
    });
    return autoMaintenancePromise;
  }

  async function restoreQueue() {
    if (!supported()) return;
    const ready = canRunGuaranteedQueue();
    const queue = await updateQueue((current) => (
      ["downloading", "waiting-network", "waiting-service-worker"].includes(current.state)
        ? {
            ...current,
            state: ready
              ? navigator.onLine ? "downloading" : "waiting-network"
              : "waiting-service-worker",
          }
        : current
    ));
    if (ready && (queue.state === "downloading" || queue.state === "waiting-network")) {
      if (navigator.onLine) runQueue();
    }
  }

  function watchRegistration(registration) {
    if (!registration || watchedRegistrations.has(registration)) return;
    watchedRegistrations.add(registration);
    const inspect = () => {
      if (registration.waiting && navigator.serviceWorker.controller) {
        updateRegistration = registration;
        document.documentElement.dataset.pwaUpdateAvailable = "true";
        notify({ areas: ["app"], reason: "app-update" });
      }
    };
    inspect();
    registration.addEventListener("updatefound", () => {
      registration.installing?.addEventListener("statechange", inspect);
    });
  }

  function waitForActiveRegistration(registration) {
    if (registration?.active) return Promise.resolve(registration);
    return new Promise((resolve, reject) => {
      let settled = false;
      const workers = new Map();
      const finish = (callback, value) => {
        if (settled) return;
        settled = true;
        registration.removeEventListener("updatefound", inspect);
        for (const [worker, handler] of workers) {
          worker.removeEventListener("statechange", handler);
        }
        callback(value);
      };
      const inspect = () => {
        if (registration.active) {
          finish(resolve, registration);
          return;
        }
        const installing = registration.installing;
        if (installing && !workers.has(installing)) {
          const handler = inspect;
          workers.set(installing, handler);
          installing.addEventListener("statechange", handler);
        }
        if (installing?.state === "redundant" || registration.waiting?.state === "redundant") {
          finish(reject, new Error("Service Worker became redundant before activation"));
        }
      };
      registration.addEventListener("updatefound", inspect);
      navigator.serviceWorker.ready.then((ready) => {
        if (ready?.active) finish(resolve, ready);
        else inspect();
      }).catch((error) => finish(reject, error));
      inspect();
    });
  }

  async function startServiceWorkerRegistration() {
    if (!supported()) {
      capabilityState = "unsupported";
      notify({ areas: ["app", "quarter", "queue", "selector"], reason: "capability" });
      return null;
    }
    capabilityState = "registering";
    registrationError = null;
    notify({ areas: ["app", "quarter", "queue", "selector"], reason: "capability" });
    try {
      const workerUrl = new URL("../sw-v2.js", scriptUrl);
      const scopeUrl = new URL("../", scriptUrl);
      const registration = await navigator.serviceWorker.register(workerUrl, {
        scope: scopeUrl.pathname,
      });
      serviceWorkerRegistration = registration;
      watchRegistration(registration);
      serviceWorkerRegistration = await waitForActiveRegistration(registration);
      if (!serviceWorkerRegistration.active) throw new Error("Service Worker inactive");
      if (serviceWorkerRegistration.active.scriptURL !== workerUrl.href) {
        capabilityState = "upgrade-required";
        notify({ areas: ["app", "quarter", "queue", "selector"], reason: "capability" });
        await parkQueueForServiceWorker();
        return serviceWorkerRegistration;
      }
      capabilityState = "ready";
      registrationError = null;
      notify({ areas: ["app", "quarter", "queue", "selector"], reason: "capability" });
      await restoreQueue();
      return serviceWorkerRegistration;
    } catch (error) {
      serviceWorkerRegistration = null;
      capabilityState = "registration-failed";
      registrationError = shortError(error);
      notify({ areas: ["app", "quarter", "queue", "selector"], reason: "capability" });
      try {
        await parkQueueForServiceWorker();
      } catch {
        // Queue recovery must not mask the registration failure.
      }
      throw error;
    }
  }

  function getOrStartServiceWorkerRegistration() {
    if (!supported()) {
      capabilityState = "unsupported";
      return Promise.resolve(null);
    }
    if (capabilityState === "ready" && serviceWorkerRegistration?.active) {
      return Promise.resolve(serviceWorkerRegistration);
    }
    if (registrationPromise && capabilityState !== "registration-failed") {
      return registrationPromise;
    }
    const attempt = startServiceWorkerRegistration();
    registrationPromise = attempt;
    attempt.catch(() => {
      if (registrationPromise === attempt) registrationPromise = null;
    });
    return attempt;
  }

  async function retryServiceWorkerRegistration() {
    if (!supported() || capabilityState === "registering") return false;
    if (capabilityState === "ready" && serviceWorkerRegistration?.active) return true;
    registrationPromise = null;
    try {
      await getOrStartServiceWorkerRegistration();
      return capabilityState === "ready" && Boolean(serviceWorkerRegistration?.active);
    } catch {
      return false;
    }
  }

  async function refreshApp() {
    const registration = updateRegistration || serviceWorkerRegistration
      || await navigator.serviceWorker.ready;
    if (refreshRequested || quarterUpdateBusy || !registration.waiting) return false;
    refreshRequested = true;
    appUpdateStatus = "正在启用新版应用…";
    renderUpdateNotice();
    try {
      registration.waiting.postMessage({ type: "SKIP_WAITING" });
      return true;
    } catch {
      refreshRequested = false;
      appUpdateStatus = "暂时无法启用新版应用，请重试。";
      renderUpdateNotice();
      return false;
    }
  }

  function quarterPageRoot() {
    const root = document.querySelector('[data-page="quarter"][data-quarter]');
    return root && QUARTER.test(root.dataset.quarter || "") ? root : null;
  }

  function quarterPageInfo() {
    const root = quarterPageRoot();
    if (!root?.dataset.dataUrl) return null;
    const pageUrl = new URL(location.href);
    const expectedPath = new URL(`${root.dataset.quarter}/index.html`, siteRoot).pathname;
    if (pageUrl.pathname !== expectedPath) return null;
    const dataUrl = new URL(root.dataset.dataUrl, pageUrl);
    const revision = dataUrl.searchParams.get("v");
    if (dataUrl.pathname !== new URL(`data/quarters/${root.dataset.quarter}.json`, siteRoot).pathname
      || !HEX_64.test(revision || "")) return null;
    return { quarter: root.dataset.quarter, revision, root };
  }

  function sendQuarterWorkerMessage(type, data = {}) {
    const controller = navigator.serviceWorker?.controller;
    if (!controller || typeof MessageChannel !== "function") return Promise.resolve(null);
    return new Promise((resolve) => {
      const channel = new MessageChannel();
      const timer = window.setTimeout(() => {
        channel.port1.close();
        resolve(null);
      }, 15000);
      channel.port1.onmessage = (event) => {
        window.clearTimeout(timer);
        channel.port1.close();
        resolve(event.data || null);
      };
      try {
        controller.postMessage({ type, ...data }, [channel.port2]);
      } catch {
        window.clearTimeout(timer);
        channel.port1.close();
        resolve(null);
      }
    });
  }

  async function checkQuarterFreshness() {
    if (quarterFreshnessPromise) return quarterFreshnessPromise;
    const page = quarterPageInfo();
    if (!page || !navigator.onLine) return null;
    quarterFreshnessPromise = (async () => {
      const response = await sendQuarterWorkerMessage("CHECK_QUARTER_FRESHNESS", {
        quarter: page.quarter,
        page_revision: page.revision,
      });
      if (!response?.ok || !response.result || quarterUpdateBusy) return null;
      if (response.result.data_revision !== quarterOnlineUpdate?.revision || !response.result.updated) {
        quarterUpdateStatus = "";
      }
      if (response.result.updated) {
        quarterOnlineUpdate = {
          quarter: page.quarter,
          revision: response.result.data_revision,
        };
      } else {
        quarterOnlineUpdate = null;
      }
      renderUpdateNotice();
      return response.result;
    })().catch(() => null).finally(() => {
      quarterFreshnessPromise = null;
    });
    return quarterFreshnessPromise;
  }

  async function refreshQuarterOnline() {
    if (!quarterOnlineUpdate || quarterUpdateBusy || refreshRequested) return false;
    const page = quarterPageInfo();
    if (!page || page.quarter !== quarterOnlineUpdate.quarter) return false;
    quarterUpdateBusy = true;
    quarterUpdateStatus = "正在验证线上季度内容…";
    renderUpdateNotice();
    await new Promise((resolve) => window.requestAnimationFrame(resolve));
    const url = new URL(location.href);
    url.searchParams.delete("__bsb_app_update");
    url.searchParams.set("__bsb_update", quarterOnlineUpdate.revision);
    try {
      window.location.assign(url.href);
      return true;
    } catch {
      quarterUpdateBusy = false;
      quarterUpdateStatus = "未能打开线上内容，请重试。";
      renderUpdateNotice();
      return false;
    }
  }

  function handleQuarterUpdateMarker() {
    const url = new URL(location.href);
    const requestedRevision = url.searchParams.get("__bsb_update");
    const appUpdateRequested = url.searchParams.get("__bsb_app_update") === "1";
    if (!requestedRevision && !appUpdateRequested) return;
    const page = quarterPageInfo();
    if (requestedRevision) {
      if (page?.revision === requestedRevision) {
        quarterOnlineUpdate = null;
        quarterUpdateStatus = "";
      } else if (HEX_64.test(requestedRevision)) {
        quarterOnlineUpdate = {
          quarter: page?.quarter || quarterPageRoot()?.dataset.quarter,
          revision: requestedRevision,
        };
        quarterUpdateStatus = "线上更新暂不可用，仍在显示已验证的季度内容。";
      }
    }
    renderUpdateNotice();
    url.searchParams.delete("__bsb_update");
    url.searchParams.delete("__bsb_app_update");
    window.history.replaceState(
      window.history.state,
      "",
      `${url.pathname}${url.search}${url.hash}`,
    );
  }

  function quarterPageLabel() {
    return quarterPageRoot()?.dataset.quarter || null;
  }

  async function promptInstall() {
    if (!installPrompt) return null;
    const prompt = installPrompt;
    installPrompt = null;
    await prompt.prompt();
    const result = await prompt.userChoice;
    notify({ areas: ["app"], reason: "install" });
    return result;
  }

  let archiveIndex = null;
  let indexStatus = "loading";
  let indexRequest = null;
  let persistenceResult = null;
  const settingsSelection = { kind: "current", year: "", from: "", to: "" };
  const sections = {
    app: ["app", renderAppSettings],
    storage: ["storage", renderStorageSettings],
    quarter: ["quarters", renderQuarterSettings],
    queue: ["queue", renderQueue],
    selector: ["selector", renderQueueSelector],
  };
  const settingsDirty = new Set();
  const settingsBusy = new Set();
  let settingsFrame = false;

  // A slow read can defer its own section only. Coalesce notifications while
  // it runs and never commit a result superseded by another read of that area.
  function renderSettings(areas = SETTINGS_AREAS) {
    for (const area of areas) settingsDirty.add(area);
    if (settingsFrame) return;
    settingsFrame = true;
    requestAnimationFrame(() => {
      settingsFrame = false;
      for (const area of settingsDirty) {
        if (!settingsBusy.has(area)) void refreshSection(area);
      }
    });
  }

  async function refreshSection(area) {
    settingsDirty.delete(area);
    settingsBusy.add(area);
    const [key, render] = sections[area];
    const container = document.querySelector(`[data-settings-${key}]`);
    try {
      if (container) await render(container);
    } catch {
      if (settingsDirty.has(area) || !container || container.querySelector("[data-settings-retry]")) return;
      if (area === "queue") {
        queueReadFailed = true;
        updateQuarterRows();
      }
      if (area === "quarter") {
        savedQuarterStates = null;
        leaveQuarterRows(container);
        openQuarterMenu?.close();
        document.querySelector("[data-more-quarters]").hidden = true;
      }
      container.innerHTML = `<div class="settings-feedback">
        <span role="status">这部分资料暂时无法读取。</span>
        <button class="button" type="button" data-settings-retry>重新读取</button></div>`;
      container.querySelector("[data-settings-retry]").onclick = () => renderSettings([area]);
    } finally {
      settingsBusy.delete(area);
      if (settingsDirty.has(area)) renderSettings([area]);
    }
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function formatBytes(value) {
    if (!Number.isFinite(value) || value < 0) return "—";
    if (value < 1024) return `${value} B`;
    if (value < 1024 ** 2) return `${(value / 1024).toFixed(1)} KiB`;
    if (value < 1024 ** 3) return `${(value / 1024 ** 2).toFixed(1)} MiB`;
    return `${(value / 1024 ** 3).toFixed(1)} GiB`;
  }

  function publicQuarterLabels() {
    if (!["ready", "loading"].includes(indexStatus)) return [];
    const labels = Array.isArray(archiveIndex?.quarters) ? archiveIndex.quarters
      .map((item) => item?.quarter)
      .filter((label) => QUARTER.test(label || ""))
      : [];
    return [...new Set(labels)].sort().reverse();
  }

  function years() {
    return [...new Set(publicQuarterLabels().map((label) => label.slice(0, 4)))]
      .sort()
      .reverse();
  }

  function selectedQueueLabels() {
    const labels = publicQuarterLabels();
    if (settingsSelection.kind === "current") {
      const latest = QUARTER.test(archiveIndex?.latest_quarter || "")
        && labels.includes(archiveIndex.latest_quarter)
        ? archiveIndex.latest_quarter
        : labels[0];
      return latest ? [latest] : [];
    }
    if (settingsSelection.kind === "year") {
      return labels.filter((label) => label.startsWith(`${settingsSelection.year}-`));
    }
    if (settingsSelection.kind === "range") {
      const from = Number(settingsSelection.from);
      const to = Number(settingsSelection.to);
      if (!Number.isInteger(from) || !Number.isInteger(to)) return [];
      const lower = Math.min(from, to);
      const upper = Math.max(from, to);
      return labels.filter((label) => {
        const year = Number(label.slice(0, 4));
        return year >= lower && year <= upper;
      });
    }
    return labels;
  }

  async function renderAppSettings(container) {
    if (!container) return;
    const hasSupport = supported();
    const controlled = Boolean(navigator.serviceWorker?.controller);
    const canInstall = Boolean(installPrompt);
    const service = {
      unsupported: "当前不可用", registering: "正在注册", ready: "已就绪",
      "upgrade-required": "需要刷新", "registration-failed": "注册失败",
    }[capabilityState];
    const retryHtml = capabilityState === "registration-failed"
      ? `<p class="settings-note">${escapeHtml(registrationError || "Service Worker registration failed")}</p><button type="button" class="button button--ink" data-retry-service-worker>重试离线能力</button>`
      : "";
    container.innerHTML = `
      <dl class="settings-facts">
        <div><dt>PWA</dt><dd>${hasSupport ? "浏览器支持" : "浏览器不支持"}</dd></div>
        <div><dt>Service Worker</dt><dd>${service}${controlled ? " · 已接管页面" : ""}</dd></div>
        <div><dt>应用更新</dt><dd>${updateRegistration?.waiting ? "有可用更新" : "暂无更新提示"}</dd></div>
      </dl>
      ${retryHtml}
      ${canInstall ? '<button type="button" class="button button--ink" data-install-app>安装应用</button>' : '<p class="settings-note">如浏览器支持，可从浏览器菜单选择“安装”或“添加到主屏幕”。</p>'}
    `;
    container.querySelector("[data-install-app]")?.addEventListener("click", async () => {
      await promptInstall();
      renderSettings(["app"]);
    });
    container.querySelector("[data-retry-service-worker]")?.addEventListener("click", async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      await retryServiceWorkerRegistration();
      renderSettings(["app"]);
    });
  }

  async function renderStorageSettings(container) {
    if (!container) return;
    let estimate = null;
    let failed = false;
    let persisted = "unsupported";
    try {
      estimate = await navigator.storage?.estimate?.();
    } catch {
      failed = true;
    }
    try {
      if (navigator.storage?.persisted) {
        persisted = await navigator.storage.persisted() ? "granted" : "not granted";
      }
    } catch {
      persisted = "unsupported";
    }
    if (settingsDirty.has("storage")) return;
    const estimateHtml = failed
      ? '<div class="settings-feedback"><span role="status">暂时无法估算存储空间。</span><button class="button" type="button" data-estimate-retry>重新估算</button></div>'
      : estimate
      ? `<dl class="settings-facts"><div><dt>已用空间</dt><dd>${formatBytes(estimate.usage)}</dd></div><div><dt>浏览器配额</dt><dd>${formatBytes(estimate.quota)}</dd></div></dl>`
      : '<p class="settings-note">浏览器未提供存储估算</p>';
    const persistenceLabel = {
      granted: "持久存储已获授权",
      "not granted": "持久存储未获授权",
      unsupported: "无法确认持久存储状态",
    }[persistenceResult || persisted];
    container.innerHTML = `${estimateHtml}<p class="settings-note">${persistenceLabel}</p>${navigator.storage?.persist ? '<button type="button" class="button" data-request-persistence>申请持久存储</button>' : ""}`;
    container.querySelector("[data-estimate-retry]")?.addEventListener("click", () => renderSettings(["storage"]));
    container.querySelector("[data-request-persistence]")?.addEventListener("click", async () => {
      try {
        persistenceResult = await navigator.storage.persist() ? "granted" : "not granted";
      } catch {
        persistenceResult = "unsupported";
      }
      renderSettings(["storage"]);
    });
  }

  function statusLabel(status) {
    return {
      NONE: "未下载",
      INCOMPLETE: "下载未完成",
      COMPLETE: "已下载",
      UPDATE_AVAILABLE: "有更新",
      UPDATE_INCOMPLETE: "更新未完成",
    }[status] || "未下载";
  }

  function quarterView(state) {
    if (state?.active && state?.staging) return { status: "UPDATE_INCOMPLETE" };
    if (!state?.active && state?.staging) return { status: "INCOMPLETE" };
    if (state?.active && state.status === "UPDATE_AVAILABLE") {
      return { status: "UPDATE_AVAILABLE" };
    }
    if (state?.active) return { status: "COMPLETE" };
    return { status: "NONE" };
  }

  function actionLabel(status) {
    return {
      NONE: "下载",
      INCOMPLETE: "继续",
      COMPLETE: "…",
      UPDATE_AVAILABLE: "更新",
      UPDATE_INCOMPLETE: "继续更新",
    }[status] || "下载";
  }

  function removeLabel(status) {
    return {
      INCOMPLETE: "移除未完成数据",
      UPDATE_AVAILABLE: "移除离线数据",
      UPDATE_INCOMPLETE: "移除离线数据",
    }[status] || "移除";
  }

  function removeConfirmation(quarter, status) {
    if (status === "INCOMPLETE") return `移除 ${quarter} 已下载但未完成的离线数据？`;
    if (status === "UPDATE_INCOMPLETE") {
      return `移除 ${quarter} 的离线数据？当前可用旧版本与未完成更新都会删除。`;
    }
    return `移除 ${quarter} 的离线缓存？`;
  }

  // A menu is bound to its original button. Moving focus elsewhere must not
  // return it to the trigger, or replace it when a later index adds siblings.
  let openQuarterMenu = null;

  function toggleQuarterMenu(button) {
    const same = openQuarterMenu?.button === button;
    openQuarterMenu?.close(same);
    if (same) return;
    const menu = button.parentElement.querySelector("[data-quarter-menu]");
    const events = new AbortController();
    const options = { signal: events.signal };
    let release;
    const close = (restore = false) => {
      events.abort();
      release?.();
      openQuarterMenu = null;
      button.setAttribute("aria-expanded", "false");
      if (menu.hasAttribute("popover") && menu.isConnected) menu.hidePopover();
      menu.hidden = true;
      if (restore && button.isConnected) button.focus({ preventScroll: true });
    };
    const outside = (event) => {
      // WebKit can focus the nearest tabindex="-1" ancestor between a tap
      // on a button and its click. Let the original control handle that click.
      if (event.type === "focusin" && event.target.contains(button)) return;
      if (!menu.contains(event.target) && !button.contains(event.target)) close();
    };
    document.addEventListener("pointerdown", outside, { ...options, capture: true });
    document.addEventListener("click", outside, { ...options, capture: true });
    document.addEventListener("focusin", outside, options);
    document.addEventListener("bsb-mobile-menu-open", () => close(), options);
    window.addEventListener("pagehide", () => close(), options);
    document.addEventListener("keydown", event => {
      if (event.key === "Escape") {
        event.preventDefault();
        close(true);
      }
    }, options);

    openQuarterMenu = { button, close };
    menu.hidden = false;
    if (typeof menu.showPopover === "function" && typeof menu.hidePopover === "function") {
      menu.setAttribute("popover", "manual");
      try { menu.showPopover(); } catch { menu.removeAttribute("popover"); }
    }
    button.setAttribute("aria-expanded", "true");
    menu.scrollTop = 0;
    release = window.BsbArchive.anchorPopover(menu, button, close, {
      observe: [button.closest(".offline-quarter-list"), button.closest("[data-pwa-settings]")],
    });
  }

  function createQuarterRow(quarter) {
    const row = document.createElement("article");
    const month = quarter.slice(-2);
    const start = Number(month);
    row.className = "offline-quarter season-" + month;
    row.dataset.offlineQuarter = quarter;
    row.tabIndex = -1;
    row.setAttribute("aria-labelledby", "season-title-" + quarter);
    row.innerHTML = `
      <a class="offline-quarter__info">
        <svg aria-hidden="true" width="20" height="20"><use href="#season-${month}"/></svg>
        <div class="offline-quarter__heading" id="season-title-${quarter}">
          <strong>${window.BsbArchive.seasonLabel(quarter)}</strong>
          <time datetime="${quarter}">${start}–${start + 2}月</time>
        </div>
        <div class="offline-quarter__state"><span data-quarter-state></span><span data-retained hidden></span></div>
      </a>
      <div class="offline-quarter__actions"></div>
      <small role="status" hidden></small>`;
    return row;
  }

  function quarterCommands(quarter, status, pending) {
    const described = `aria-describedby="season-title-${quarter}"`;
    if (pending) {
      return `<a class="button" href="#settings-queue-title" data-task-link ${described}>查看任务</a>`;
    }
    if (status === "COMPLETE") {
      return `<button type="button" class="button" data-quarter-action="…" aria-expanded="false"
                aria-label="${quarter} 更多操作…" aria-controls="local-menu-${quarter}">…</button>
        <div class="offline-quarter__menu" data-quarter-menu hidden id="local-menu-${quarter}"
          role="group" aria-labelledby="season-title-${quarter}">
          <a class="button" tabindex="0" href="../${quarter}/index.html">查看季度</a>
          <button type="button" class="button" data-quarter-check>检查更新</button>
          <button type="button" class="button" data-quarter-remove>移除离线资料</button>
        </div>`;
    }
    const remove = status !== "NONE"
      ? `<button type="button" class="button" data-quarter-remove ${described}>${removeLabel(status)}</button>`
      : "";
    return `<button type="button" class="button" data-quarter-action ${described}></button>${remove}`;
  }

  function leaveQuarterRows(container) {
    if (container.contains(document.activeElement)) {
      document.querySelector("#settings-offline-title").focus({ preventScroll: true });
    }
  }

  let displayedQueue = null;
  let pendingLabels = [];
  let savedQuarterStates = null;
  let queueReadFailed = false;

  function updateQuarterRows() {
    const list = document.querySelector(".offline-quarter-list");
    if (!list) return;
    const toggle = document.querySelector("[data-more-quarters]");
    const expanded = list.hasAttribute("data-expanded");
    let focusToggle = false;
    let extra = 0;
    for (const row of list.children) {
      const { offlineQuarter: quarter, status } = row.dataset;
      const task = taskLabel(quarter, displayedQueue);
      const earlier = row.older && status === "NONE" && !task;
      if (earlier) {
        extra += 1;
        if (!expanded && row.contains(document.activeElement)) focusToggle = true;
      }
      row.toggleAttribute("data-earlier", earlier);
      const note = row.querySelector("[data-quarter-state]");
      const text = task && queueReadFailed ? "任务状态待确认" : task || statusLabel(status);
      if (note.textContent !== text) note.textContent = text;

      const action = task ? "task" : status;
      if (row.command !== action) {
        const actions = row.querySelector(".offline-quarter__actions");
        if (actions.contains(document.activeElement)) row.focus({ preventScroll: true });
        if (openQuarterMenu && actions.contains(openQuarterMenu.button)) openQuarterMenu.close();
        actions.innerHTML = quarterCommands(quarter, status, task);
        row.command = action;
        row.toggleAttribute("data-pending", Boolean(task));
        quarterNotice(row, task ? "" : row.lastError);
      }
      const button = row.querySelector("[data-quarter-action]");
      if (button && status !== "COMPLETE") {
        const disabled = capabilityState !== "ready";
        const label = disabled ? "离线不可用" : actionLabel(status);
        if (button.dataset.quarterAction !== label) {
          button.textContent = label;
          button.dataset.quarterAction = label;
        }
        if (button.disabled !== disabled) button.disabled = disabled;
      }
    }
    if (!extra) leaveQuarterRows(toggle);
    toggle.hidden = !extra;
    if (focusToggle) toggle.focus();
    toggle.setAttribute("aria-expanded", String(expanded));
    const label = expanded ? "收起早期" : `早期 ${extra} 季`;
    if (toggle.textContent !== label) toggle.textContent = label;
  }

  async function renderQuarterSettings(container) {
    const states = await listQuarterStates();
    if (settingsDirty.has("quarter")) return;
    savedQuarterStates = new Map(states.map(state => [state.quarter, state]));
    renderQuarterList(container);
  }

  function renderQuarterList(container) {
    // A newly queued season has no saved metadata until its manifest arrives.
    // Keep it visible while the public index is unavailable, even offline.
    const catalog = publicQuarterLabels();
    const older = new Set(catalog.slice(5));
    const labels = [...new Set([...catalog, ...savedQuarterStates.keys(), ...pendingLabels])].sort().reverse();
    if (!labels.length) {
      leaveQuarterRows(container);
      openQuarterMenu?.close();
      document.querySelector("[data-more-quarters]").hidden = true;
      container.innerHTML = '<p class="settings-note">本机还没有保存的季度。</p>';
      return;
    }
    let list = container.querySelector(".offline-quarter-list");
    if (!list) {
      list = document.createElement("div");
      list.className = "offline-quarter-list";
      container.replaceChildren(list);
    }
    // Both lists are sorted. Never detach an unchanged row or its active menu.
    const wanted = new Set(labels);
    for (const row of [...list.children]) {
      if (wanted.has(row.dataset.offlineQuarter)) continue;
      leaveQuarterRows(row);
      if (openQuarterMenu && row.contains(openQuarterMenu.button)) openQuarterMenu.close();
      row.remove();
    }
    let cursor = list.firstElementChild;
    for (const quarter of labels) {
      const state = savedQuarterStates.get(quarter);
      let row = cursor;
      if (row?.dataset.offlineQuarter === quarter) {
        cursor = row.nextElementSibling;
      } else {
        row = createQuarterRow(quarter);
        list.insertBefore(row, cursor);
      }
      row.older = older.has(quarter);
      const { status } = quarterView(state);
      if (row.dataset.status !== status) {
        row.dataset.status = status;
        const retained = row.querySelector("[data-retained]");
        retained.hidden = !(state?.active && status !== "COMPLETE");
        retained.textContent = retained.hidden ? "" : "旧版已保留";
        const link = row.querySelector(".offline-quarter__info");
        if (state?.active) link.href = `../${quarter}/index.html`;
        else {
          if (link === document.activeElement) row.focus({ preventScroll: true });
          link.removeAttribute("href");
        }
      }
      const revision = state?.active?.revision;
      if (row.activeRevision !== revision || row.lastError !== (state?.error || "")) {
        row.activeRevision = revision;
        row.lastError = state?.error || "";
        quarterNotice(row, row.command === "task" ? "" : row.lastError);
      }
    }
    updateQuarterRows();
  }

  function quarterNotice(row, text) {
    const note = row.querySelector("small");
    if (note.textContent !== text) note.textContent = text;
    note.hidden = !text;
  }

  async function checkFromRow(row, button) {
    const quarter = row.dataset.offlineQuarter;
    const revision = row.activeRevision;
    openQuarterMenu?.close(true);
    button.disabled = true;
    quarterNotice(row, "正在检查更新…");
    let message = "未能检查，请稍后重试";
    try {
      const result = await detectUpdates();
      if (result.current.includes(quarter)) message = "已是最新";
      else if (result.dataUpdates.includes(quarter)) message = "有更新";
      else if (result.packageMaintenance.includes(quarter)) message = "资料未变，离线包有更新";
      else if (!navigator.onLine) message = "联网后可以检查更新";
    } catch {
      // The saved copy remains available even when the check fails.
    } finally {
      button.disabled = false;
      if (button.isConnected && row.activeRevision === revision) quarterNotice(row, message);
    }
  }

  function bindQuarterActions(root) {
    const container = root.querySelector("[data-settings-quarters]");
    root.querySelector("[data-more-quarters]").onclick = () => {
      container.querySelector(".offline-quarter-list")?.toggleAttribute("data-expanded");
      updateQuarterRows();
    };
    container.addEventListener("click", async event => {
      const control = event.target.closest("button, a");
      const row = control?.closest("[data-offline-quarter]");
      if (!row) return;
      const { offlineQuarter: quarter, status } = row.dataset;
      if (control.matches("a")) {
        openQuarterMenu?.close();
        return;
      }
      if (control.disabled) return;
      if (control.hasAttribute("data-quarter-check")) return checkFromRow(row, control);
      if (control.hasAttribute("data-quarter-action") && status === "COMPLETE") {
        return toggleQuarterMenu(control);
      }
      try {
        if (control.hasAttribute("data-quarter-remove")) {
          if (!window.confirm(removeConfirmation(quarter, status))) return;
          openQuarterMenu?.close(true);
          await removeQuarter(quarter);
        } else {
          await enqueue([quarter]);
        }
      } catch (error) {
        window.alert(shortError(error));
      }
      renderSettings(["quarter", "queue"]);
    });
  }

  const batchOptions = [
    { value: "current", label: "当前季度" },
    { value: "year", label: "指定年份" },
    { value: "range", label: "年份范围" },
    { value: "all", label: "全部季度" },
  ];
  let previewKey = "";
  let selectionNote = "";
  let batchRequest = null;

  function buildSelector(container, availableYears) {
    container.innerHTML = `<div class="queue-selector">
      <div class="queue-fields">
        <div class="queue-field"><label>范围</label><div data-queue-kind></div></div>
        <div class="queue-field" data-queue-year><label>年份</label><div data-queue-year-value></div></div>
        <div class="queue-range" data-queue-range>
          <div class="queue-field"><label>起始年份</label><div data-queue-from></div></div>
          <div class="queue-field"><label>结束年份</label><div data-queue-to></div></div>
        </div>
      </div>
      <div class="queue-preview" role="status" id="batch-preview">
        <strong></strong> <span class="sr-only">从新到旧</span><span data-batch-period></span>
      </div>
      <div class="queue-submit">
        <a href="#settings-queue-title" class="button button--ink" data-batch-receipt hidden>
          <span></span> <span>查看任务</span>
        </a>
        <button type="button" class="button button--ink" data-start-queue aria-describedby="batch-preview"></button>
      </div>
      <p class="settings-note" data-batch-status role="status" hidden></p>
    </div>`;
    const yearOptions = availableYears.map(value => ({ value, label: value }));
    container.controls = ["kind", "year", "from", "to"].map(key => {
      const field = key === "year" ? "year-value" : key;
      const node = container.querySelector(`[data-queue-${field}]`);
      const label = node.previousElementSibling;
      const control = window.BsbListbox.create(node, {
        label: label.textContent, options: key === "kind" ? batchOptions : yearOptions,
        value: settingsSelection[key],
        observe: [container.closest("[data-pwa-settings]")],
        onChange(value) {
          settingsSelection[key] = value;
          selectionNote = "";
          previewKey = "";
          if (!batchRequest?.pending) batchRequest = null;
          renderQueueSelector(container);
        },
      });
      // WebKit can activate the trigger again when an option inside its
      // label is removed. Associate just the trigger with the visible label.
      label.htmlFor = control.trigger.id;
      return control;
    });
    container.querySelector("[data-start-queue]").onclick = event => {
      if (event.currentTarget.getAttribute("aria-disabled") !== "true") submitBatch(container);
    };
  }

  function followBatchResult(container) {
    const button = container.querySelector("[data-start-queue]");
    const receipt = container.querySelector("[data-batch-receipt]");
    const hint = container.querySelector("[data-batch-status]");
    const start = button.getBoundingClientRect();
    const center = start.top + start.height / 2;
    window.BsbArchive.keepSettingsPosition(button, () => {
      const bounds = window.BsbArchive.safeViewport();
      const rect = (receipt.hidden ? button : receipt).getBoundingClientRect();
      const bottom = hint.hidden ? rect.bottom : hint.getBoundingClientRect().bottom;
      const available = bounds.bottom - 8 - (bottom - rect.top);
      return rect.top - Math.max(bounds.top + 8, Math.min(center - rect.height / 2, available));
    }, distance => scrollBy({ top: distance, behavior: "instant" }));
  }

  async function submitBatch(container) {
    if (batchRequest?.pending || indexStatus !== "ready"
        || !navigator.onLine || capabilityState !== "ready") return;
    const labels = selectedQueueLabels();
    // The index can finish refreshing between the last paint and this tap.
    if (!labels.length || previewKey !== labels.join()) {
      renderQueueSelector(container);
      return;
    }
    followBatchResult(container);
    const request = { key: previewKey, pending: true, error: "" };
    batchRequest = request;
    selectionNote = "";
    renderQueueSelector(container);
    try {
      await enqueue(labels);
    } catch (error) {
      request.error = shortError(error);
    } finally {
      request.pending = false;
      renderSettings(["selector", "queue", "quarter"]);
    }
  }

  function renderQueueSelector(container) {
    const start = container.querySelector("[data-start-queue]");
    if (indexStatus === "loading" && start) {
      start.disabled = true;
      return;
    }
    const availableYears = indexStatus === "ready" ? years() : [];
    const signature = availableYears.join();
    if (container.controls && container.dataset.years !== signature) {
      if (container.contains(document.activeElement)) {
        document.querySelector("#settings-selector-title").focus({ preventScroll: true });
      }
      for (const control of container.controls) control.destroy();
      container.controls = null;
    }
    if (!availableYears.length) {
      container.innerHTML = '<p class="settings-note">读取到可用季度后，可按年份或范围批量下载。</p>';
      return;
    }
    if (!container.controls) {
      const active = settingsSelection.kind === "range" ? ["from", "to"]
        : settingsSelection.kind === "year" ? ["year"] : [];
      if (active.some(key => !availableYears.includes(settingsSelection[key]))) {
        settingsSelection.kind = "current";
        selectionNote = "原年份已不在目录中。已切回当前季度，请核对后再加入。";
      }
      for (const key of ["year", "from", "to"]) {
        if (!availableYears.includes(settingsSelection[key])) {
          settingsSelection[key] = key === "from" ? availableYears.at(-1) : availableYears[0];
        }
      }
      container.dataset.years = signature;
      buildSelector(container, availableYears);
    }
    container.querySelector(".queue-fields").dataset.kind = settingsSelection.kind;
    container.querySelector("[data-queue-year]").hidden = settingsSelection.kind !== "year";
    container.querySelector("[data-queue-range]").hidden = settingsSelection.kind !== "range";

    updateBatchPreview(container, selectedQueueLabels());
  }

  function updateBatchPreview(container, labels) {
    const key = labels.join();
    if (previewKey && previewKey !== key) {
      selectionNote ||= "目录已更新，请核对所选季度。";
      if (!batchRequest?.pending) batchRequest = null;
    }
    previewKey = key;
    const season = window.BsbArchive.seasonLabel;
    const period = labels.length > 1
      ? `${season(labels[0])} → ${season(labels.at(-1))}`
      : season(labels[0]);
    const setLabel = (node, text) => {
      if (node.textContent !== text) node.textContent = text;
    };
    setLabel(container.querySelector(".queue-preview strong"), `${labels.length} 个季度`);
    setLabel(container.querySelector("[data-batch-period]"), period);
    container.querySelector(".queue-preview .sr-only").hidden = labels.length < 2;

    const button = container.querySelector("[data-start-queue]");
    const receipt = container.querySelector("[data-batch-receipt]");
    const hint = container.querySelector("[data-batch-status]");
    const submitted = batchRequest?.key === key && !batchRequest.pending && !batchRequest.error;
    const message = batchRequest?.key === key && batchRequest.error
      ? `未能加入队列，${batchRequest.error}` : selectionNote;
    hint.hidden = !message;
    setLabel(hint, message);
    const announce = submitted && receipt.hidden;
    receipt.hidden = !submitted;
    if (announce) {
      setLabel(receipt.firstElementChild, `已提交 ${labels.length} 个季度`);
      if (document.activeElement === button) receipt.focus({ preventScroll: true });
    }
    button.classList.toggle("button--ink", !submitted);
    setLabel(button, batchRequest?.pending ? "正在加入…" : submitted ? "再次加入" : "加入下载队列");
    button.disabled = !labels.length || !navigator.onLine || capabilityState !== "ready";
    button.setAttribute("aria-disabled", String(button.disabled || Boolean(batchRequest?.pending)));
  }

  function progressPercent(quarter, progress) {
    if (!quarter || progress?.quarter !== quarter) return null;
    const valid = (done, total) => Number.isSafeInteger(done) && Number.isSafeInteger(total)
      && done >= 0 && done <= total;
    const { verified_bytes: bytes, total_bytes: size, verified_resources: count, total_resources: total } = progress;
    if (!valid(count, total) || !valid(bytes, size) || !total) return null;
    return Math.floor(100 * (size ? bytes / size : count / total));
  }

  async function failureSummary(quarter) {
    const progress = await readMeta(progressMetaName(quarter)).catch(() => null);
    const percent = progressPercent(quarter, progress);
    const saved = percent === null ? "" : ` · 已保存 ${percent}%`;
    return `<p class="queue-failure"><strong>${escapeHtml(quarter)}</strong> 下载未完成${saved}</p>`;
  }

  async function renderQueue(container) {
    const queue = await currentQueue();
    if (settingsDirty.has("queue")) return;
    displayedQueue = queue;
    queueReadFailed = false;
    const pending = queue.labels.filter(quarter => taskLabel(quarter, queue));
    const changed = pending.join() !== pendingLabels.join();
    pendingLabels = pending;
    if (changed && savedQuarterStates) {
      renderQuarterList(document.querySelector("[data-settings-quarters]"));
    } else {
      updateQuarterRows();
    }
    const { progress, succeeded, failed, current, labels } = queue;
    const stateLabel = {
      idle: failed.length ? "本次下载已结束" : labels.length && labels.length === succeeded.length ? "已全部下载" : "暂无任务",
      downloading: "正在下载",
      paused: "已暂停",
      "waiting-network": "等待网络",
      "waiting-service-worker": "等待离线服务",
      cancelled: "已取消",
    }[queue.state];
    const percent = progressPercent(current, progress);
    const bar = percent === null ? "" : `
      <progress max="100" value="${percent}" aria-label="下载进度">${percent}%</progress>
      <p>${progress.verified_resources} / ${progress.total_resources} 个资源 · ${formatBytes(progress.verified_bytes)} / ${formatBytes(progress.total_bytes)}</p>`;
    // Cancellation can race the last verified save. Only the library knows
    // what is actually available after that save, not the queue's counter.
    const count = labels.length && queue.state !== "cancelled"
      ? `<span>完成 ${succeeded.length} / ${labels.length} 个季度${failed.length ? ` · ${failed.length} 个未完成` : ""}</span>`
      : "";
    let status = container.querySelector(".queue-status");
    if (!status) {
      container.innerHTML = `<div class="queue-status"><div data-queue-summary></div>
        <div class="queue-actions"></div><div data-queue-errors></div></div>`;
      status = container.firstElementChild;
    }
    status.toggleAttribute("data-empty", queue.state === "idle" && !current
      && !labels.length && !failed.length && !queue.errors.length);
    status.querySelector("[data-queue-summary]").innerHTML = `
      <div class="queue-progress" data-queue-progress>
        <div class="queue-progress__label">
          <strong>${current ? `${escapeHtml(current)} · ` : ""}${stateLabel}</strong>
          ${percent === null ? count : `<b>${percent}%</b>`}
        </div>
        ${bar}${percent !== null && labels.length > 1 ? count : ""}
      </div>`;
    // Failed quarters have separate saved progress. Do not borrow the live
    // percentage or reread the same failures on every resource notification.
    const failureKey = JSON.stringify([queue.generation, failed, queue.errors]);
    if (status.failureKey !== failureKey) {
      const summaries = await Promise.all(failed.slice(0, 3).map(failureSummary));
      if (settingsDirty.has("queue")) return;
      const details = queue.errors.length
        ? `<details class="queue-errors"><summary>查看错误详情（${queue.errors.length}）</summary><ul>${queue.errors.map((error) => `<li><strong>${escapeHtml(error.quarter)}</strong> · ${escapeHtml(error.stage)} · ${escapeHtml(error.summary)}</li>`).join("")}</ul></details>`
        : "";
      status.querySelector("[data-queue-errors]").innerHTML = summaries.join("") + details;
      status.failureKey = failureKey;
    }
    if (status.dataset.state === queue.state) return;
    status.dataset.state = queue.state;
    status.querySelector(".queue-actions").innerHTML = `
        ${["downloading", "waiting-network"].includes(queue.state) ? '<button type="button" class="button" data-queue-pause>暂停</button>' : ""}
        ${queue.state === "paused" ? '<button type="button" class="button button--ink" data-queue-resume>继续</button>' : ""}
        ${["downloading", "waiting-network", "waiting-service-worker", "paused"].includes(queue.state) ? '<button type="button" class="button" data-queue-cancel>取消</button>' : ""}
      `.trim();
    container.querySelector("[data-queue-pause]")?.addEventListener("click", pauseQueue);
    container.querySelector("[data-queue-resume]")?.addEventListener("click", resumeQueue);
    container.querySelector("[data-queue-cancel]")?.addEventListener("click", cancelQueue);
  }

  function initializeSettings() {
    const root = document.querySelector("[data-pwa-settings]");
    if (!root) return;
    bindQuarterActions(root);
    // Resource progress changes the queue display, not the saved manifest.
    // Quarter writes carry their own notification, including the final commit.
    subscribe(({ areas, name }) => renderSettings(
      typeof name === "string" && name.startsWith("progress/")
        ? areas.filter(area => area !== "quarter") : areas,
    ));
    root.querySelector("[data-index-retry]").onclick = () => {
      if (indexStatus === "failed") void loadArchiveIndex(root);
    };
    renderSettings();
    void loadArchiveIndex(root);
  }

  function setIndexStatus(root, status) {
    indexStatus = status;
    const notice = root.querySelector("[data-settings-index]");
    const hint = notice.querySelector('[role="status"]');
    const retry = notice.querySelector("[data-index-retry]");
    const message = {
      loading: "正在读取可下载的季度…",
      offline: "当前离线，联网后自动刷新可下载的季度。",
      empty: "暂无可下载的季度。",
      failed: "暂时无法读取可下载的季度。",
    }[status];
    notice.hidden = !message;
    hint.textContent = message || "";
    if (document.activeElement === retry && status === "loading") hint.focus({ preventScroll: true });
    retry.hidden = status !== "failed";
    renderSettings(["selector", "quarter"]);
  }

  async function loadArchiveIndex(root) {
    if (!root) return;
    if (!navigator.onLine) {
      indexRequest = null;
      setIndexStatus(root, "offline");
      return;
    }
    if (indexRequest) return;
    setIndexStatus(root, "loading");
    const request = window.BsbArchive.fetchArchiveIndex(root.dataset.archiveIndexUrl);
    indexRequest = request;
    try {
      const result = await request;
      if (indexRequest !== request) return;
      archiveIndex = result;
      setIndexStatus(root, result.quarters.length ? "ready" : "empty");
    } catch {
      if (indexRequest === request) setIndexStatus(root, "failed");
    } finally {
      if (indexRequest === request) indexRequest = null;
    }
  }

  const updateNotice = document.querySelector("[data-pwa-update-notice]");
  const updateDialog = updateNotice?.querySelector("[data-update-dialog]");
  const updateToggle = updateNotice?.querySelector("[data-update-toggle]");

  function bindUpdateNotice() {
    if (!updateDialog) return;
    updateToggle.onclick = () => {
      if (!updateDialog.open) updateDialog.showModal();
    };
    updateDialog.querySelector("[data-update-close]").onclick = () => updateDialog.close();
    updateDialog.addEventListener("close", () => {
      if (!updateNotice.hidden) updateToggle.focus({ preventScroll: true });
    });
    updateDialog.querySelector("[data-pwa-refresh]").onclick = refreshApp;
    updateDialog.querySelector("[data-quarter-refresh]").onclick = refreshQuarterOnline;
    window.addEventListener("pageshow", (event) => {
      if (!event.persisted) return;
      // Back can restore the exact document that initiated a quarter switch.
      if (quarterUpdateBusy) {
        quarterUpdateBusy = false;
        quarterUpdateStatus = "";
      }
      if (updateDialog.open) updateDialog.close();
      renderUpdateNotice();
    });
  }

  function renderUpdateNotice() {
    if (!updateDialog) return;
    const appAvailable = Boolean(updateRegistration?.waiting || refreshRequested);
    const quarterAvailable = Boolean(quarterOnlineUpdate || quarterUpdateStatus);
    updateDialog.querySelector("[data-pwa-app-update]").hidden = !appAvailable;
    updateDialog.querySelector("[data-quarter-online-update]").hidden = !quarterAvailable;
    updateNotice.hidden = !appAvailable && !quarterAvailable;
    if (updateNotice.hidden) {
      if (updateDialog.open) updateDialog.close();
      return;
    }
    const label = updateToggle.querySelector("[data-update-label]");
    const text = appAvailable && quarterAvailable ? "2 项更新" :
      appAvailable ? "应用更新" : quarterUpdateStatus && !quarterUpdateBusy ? "更新重试" : "季度更新";
    if (label.textContent !== text) label.textContent = text;
    const busy = refreshRequested || quarterUpdateBusy;
    updateDialog.querySelector("[data-pwa-refresh]").disabled = busy;
    updateDialog.querySelector("[data-quarter-refresh]").disabled = busy || !quarterOnlineUpdate;
    const status = updateDialog.querySelector("[data-quarter-update-status]");
    if (status.textContent !== quarterUpdateStatus) status.textContent = quarterUpdateStatus;
    const appStatus = updateDialog.querySelector("[data-app-update-status]");
    if (appStatus.textContent !== appUpdateStatus) appStatus.textContent = appUpdateStatus;
  }

  function taskLabel(quarter, queue) {
    if (!queue?.labels.includes(quarter)
        || queue.succeeded.includes(quarter) || queue.failed.includes(quarter)) return "";
    const current = queue.current === quarter;
    const phase = {
      downloading: current ? "下载中" : "已排队",
      paused: "已暂停",
      "waiting-network": "等待网络",
      "waiting-service-worker": "等待服务就绪",
    }[queue.state];
    if (!phase) return "";
    const percent = current ? progressPercent(quarter, queue.progress) : null;
    return percent === null ? phase : `${phase} · ${percent}%`;
  }

  function quarterMenuView(quarter, state, queue) {
    const task = taskLabel(quarter, queue);
    if (task) return { message: task, link: "查看下载任务" };

    const { status } = quarterView(state);
    const offline = !navigator.onLine && status !== "COMPLETE";
    return {
      message: statusLabel(status) + (offline ? " · 需联网" : ""),
      action: status,
      disabled: offline,
      link: ["INCOMPLETE", "UPDATE_AVAILABLE", "UPDATE_INCOMPLETE"].includes(status)
        ? "管理离线数据" : null,
    };
  }

  function bindQuarterOfflineControl() {
    const root = document.querySelector("[data-mobile-quarter-offline], [data-quarter-offline]");
    if (!root) return;
    const status = root.querySelector("[data-mobile-quarter-offline-status], [data-quarter-offline-status]");
    const actions = root.querySelector("[data-mobile-quarter-offline-actions], [data-quarter-offline-actions]");
    const quarter = root.dataset.quarter;
    const labels = {
      NONE: "下载当前季度",
      COMPLETE: "移除离线缓存",
      INCOMPLETE: "继续离线下载",
      UPDATE_AVAILABLE: "更新离线资料",
      UPDATE_INCOMPLETE: "继续更新",
    };
    let version = 0;
    let busy = false;

    async function activate(action) {
      if (busy) return;
      const remove = action === "COMPLETE";
      if (remove && !window.confirm(`移除 ${quarter} 的离线缓存？`)) return;
      busy = true;
      try {
        if (remove) await removeQuarter(quarter);
        else await enqueue([quarter]);
      } catch (error) {
        window.alert(shortError(error));
      } finally {
        busy = false;
        void refresh();
      }
    }

    function show({ message, action, disabled = false, link }) {
      if (status.textContent !== message) status.textContent = message;
      // Never turn a focused or pressed download button into a remove button.
      const previous = actions.querySelector("button");
      const more = actions.querySelector("a");
      if (previous && previous.dataset.action !== action) {
        if (document.activeElement === previous) status.focus({ preventScroll: true });
        previous.remove();
      }
      if (action) {
        let button = actions.querySelector("button");
        if (!button) {
          button = document.createElement("button");
          button.type = "button";
          button.dataset.action = action;
          button.textContent = labels[action];
          if (action === "NONE") button.setAttribute("aria-label", "下载当前季度供离线使用");
          if (status.id) button.setAttribute("aria-describedby", status.id);
          button.addEventListener("click", () => activate(action));
          actions.prepend(button);
        }
        if (disabled && document.activeElement === button) status.focus({ preventScroll: true });
        if (button.disabled !== disabled) button.disabled = disabled;
      }
      if (link) {
        const anchor = more || document.createElement("a");
        if (anchor.textContent !== link) anchor.textContent = link;
        if (!more) {
          anchor.href = "../settings/index.html";
          anchor.tabIndex = 0;
          actions.append(anchor);
        }
      } else if (more) {
        if (document.activeElement === more) status.focus({ preventScroll: true });
        more.remove();
      }
    }

    async function refresh() {
      const request = ++version;
      if (capabilityState !== "ready") {
        const message = {
          unsupported: "此浏览器不支持离线下载",
          "registration-failed": "离线下载启动失败",
          "upgrade-required": "刷新后可下载",
        }[capabilityState];
        show(message
          ? { message, link: "查看离线设置" }
          : { message: "准备中…" });
        return;
      }
      let view;
      try {
        const [state, queue] = await Promise.all([getQuarterState(quarter), currentQueue()]);
        view = quarterMenuView(quarter, state, queue);
      } catch {
        view = { message: "暂时无法读取", link: "查看离线设置" };
      }
      if (request === version) show(view);
    }

    subscribe(({ areas }) => {
      if (areas.includes("quarter") || areas.includes("queue")) void refresh();
    });
    void refresh();
  }

  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    installPrompt = event;
    notify({ areas: ["app"], reason: "install" });
  });

  window.addEventListener("online", async () => {
    const settings = document.querySelector("[data-pwa-settings]");
    void loadArchiveIndex(settings);
    const forceMaintenance = autoMaintenanceNeedsOnlineRecovery;
    autoMaintenanceNeedsOnlineRecovery = false;
    if (quarterPageLabel()) void checkQuarterFreshness();
    else void autoMaintainDownloadedQuarters({ force: forceMaintenance });
    const queue = await currentQueue();
    if (queue.state === "waiting-network") await resumeQueue();
    notify({ areas: ["app", "quarter", "queue", "selector"], reason: "online" });
  });
  window.addEventListener("offline", async () => {
    autoMaintenanceNeedsOnlineRecovery = true;
    void loadArchiveIndex(document.querySelector("[data-pwa-settings]"));
    await updateQueue((queue) => (
      queue.state === "downloading"
        ? { ...queue, state: "waiting-network" }
        : queue
    ));
    notify({ areas: ["app", "quarter", "queue", "selector"], reason: "offline" });
  });

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.addEventListener("controllerchange", () => {
      if (refreshRequested) {
        const quarter = quarterPageLabel();
        if (quarter) {
          const url = new URL(location.href);
          url.searchParams.delete("__bsb_update");
          url.searchParams.set("__bsb_app_update", "1");
          window.location.replace(url.href);
        } else {
          window.location.reload();
        }
      } else {
        if (capabilityState === "upgrade-required") {
          registrationPromise = null;
          void getOrStartServiceWorkerRegistration().catch(() => null);
        }
        notify({ areas: ["app"], reason: "controller-change" });
        void checkQuarterFreshness();
      }
    });
    window.addEventListener("load", async () => {
      handleQuarterUpdateMarker();
      // Registration already restores or parks the queue. A second mutation
      // can outlive this page and leak a rejected cache write on navigation.
      await getOrStartServiceWorkerRegistration().catch(() => null);
      if (quarterPageLabel()) void checkQuarterFreshness();
      else void autoMaintainDownloadedQuarters();
    });
  }

  window.BsbPwa = Object.freeze({
    CONTENT_CACHE,
    RUNTIME_CACHE,
    META_CACHE,
    RETRY_DELAYS,
    MAX_CONCURRENT_RESOURCES,
    MAX_CONCURRENT_MANIFEST_CHECKS,
    supported,
    capabilityState: () => capabilityState,
    capabilityLabel,
    validateQuarterManifest,
    fetchQuarterManifest,
    getQuarterState,
    readActiveQuarterData,
    __quarterProgress: quarterProgress,
    __updateQuarterDownloadState: updateQuarterDownloadState,
    listQuarterStates,
    currentQueue,
    enqueue,
    pauseQueue,
    resumeQueue,
    cancelQueue,
    removeQuarter,
    retryServiceWorkerRegistration,
    detectUpdates,
    autoMaintainDownloadedQuarters,
    garbageCollect,
    subscribe,
    refreshApp,
    installPrompt: () => installPrompt,
    promptInstall,
    updateAvailable: () => Boolean(updateRegistration?.waiting),
  });
  window.dispatchEvent(new Event("bsb-pwa-ready"));

  bindUpdateNotice();
  renderUpdateNotice();
  initializeSettings();
  bindQuarterOfflineControl();
})();
