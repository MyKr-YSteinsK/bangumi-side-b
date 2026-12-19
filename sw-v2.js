/* Unified Bangumi Side B service worker. */
"use strict";

const BSB_SHELL_REVISION = "e09ff5bb5cb97a186c4d600d28b7ab67826b5dff5fb51e769e3efb54b4cde452";
const CONTENT_CACHE = "bsb-content-v2";
const RUNTIME_CACHE = "bsb-runtime-v2";
const META_CACHE = "bsb-meta-v2";
const CONTENT_PATH = "__bsb_content__/";
const META_PATH = "__bsb_meta__/";
const SHELL_META = "shell.json";
const PENDING_SHELL_META = `shell-pending-${BSB_SHELL_REVISION}.json`;
const CONTENT_MAINTENANCE_LOCK_NAME = "bsb-pwa-content-maintenance";
const QUARTER_UPDATE_PARAM = "__bsb_update";
const QUARTER_APP_UPDATE_PARAM = "__bsb_app_update";
const OFFLINE_SCHEMA = 2;
const CORE_ASSET = /^assets\/(app|pwa)\.([a-f0-9]{64})\.(css|js)$/;
const CORE_NAMES = ["app.css", "app.js", "pwa.js"];
const HEX_64 = /^[a-f0-9]{64}$/;

function scopeUrl(relative = "") {
  return new URL(relative, self.registration.scope);
}

function contentRequest(hash) {
  return new Request(scopeUrl(`${CONTENT_PATH}${hash}`));
}

function metaRequest(name) {
  return new Request(scopeUrl(`${META_PATH}${name}`));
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
  await cache.put(
    metaRequest(name),
    new Response(JSON.stringify(value), {
      headers: { "Content-Type": "application/json; charset=utf-8" },
    }),
  );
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
  if (!value || typeof value !== "object") throw new Error("invalid resource");
  const relative = value.url;
  if (
    typeof relative !== "string"
    || relative.startsWith("/")
    || relative.includes("\\")
    || relative.includes("?")
    || relative.includes("#")
    || relative.split("/").some((part) => part === ".." || part === ".")
  ) {
    throw new Error("unsafe resource URL");
  }
  const url = scopeUrl(relative);
  if (url.origin !== self.location.origin || !url.href.startsWith(self.registration.scope)) {
    throw new Error("out-of-scope resource URL");
  }
  if (!HEX_64.test(value.content_hash)) throw new Error("invalid resource hash");
  if (!Number.isInteger(value.size_bytes) || value.size_bytes < 0) {
    throw new Error("invalid resource size");
  }
  return { url: relative, content_hash: value.content_hash, size_bytes: value.size_bytes };
}

function validateManifest(value, expectedQuarter = null) {
  if (
    !value || typeof value !== "object"
    || value.schema !== OFFLINE_SCHEMA || !Array.isArray(value.resources)
  ) {
    throw new Error("invalid manifest");
  }
  if (expectedQuarter === null) {
    if (value.revision !== BSB_SHELL_REVISION) {
      throw new Error("shell revision mismatch");
    }
  } else if (
    value.quarter !== expectedQuarter
    || typeof value.revision !== "string"
    || !value.revision
    || !HEX_64.test(value.data_revision || "")
  ) {
    throw new Error("quarter manifest mismatch");
  }
  const seen = new Set();
  const sizesByHash = new Map();
  const resources = value.resources.map((item) => {
    const resource = safeResource(item);
    if (seen.has(resource.url)) throw new Error("duplicate resource URL");
    const knownSize = sizesByHash.get(resource.content_hash);
    if (knownSize !== undefined && knownSize !== resource.size_bytes) {
      throw new Error("conflicting resource size");
    }
    sizesByHash.set(resource.content_hash, resource.size_bytes);
    seen.add(resource.url);
    return resource;
  });
  if (!coreResources({ resources })) throw new Error("invalid core asset manifest");
  return { ...value, resources };
}

async function sha256(buffer) {
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return [...new Uint8Array(digest)]
    .map((value) => value.toString(16).padStart(2, "0"))
    .join("");
}

async function verifiedResponse(response, resource) {
  if (!response || !response.ok) throw new Error(`resource unavailable: ${resource.url}`);
  const buffer = await response.clone().arrayBuffer();
  if (buffer.byteLength !== resource.size_bytes || await sha256(buffer) !== resource.content_hash) {
    throw new Error(`resource verification failed: ${resource.url}`);
  }
  return response.clone();
}

async function verifiedHashResponse(response, hash, size = null) {
  if (!response || !response.ok) throw new Error("versioned resource unavailable");
  const buffer = await response.clone().arrayBuffer();
  if ((size !== null && buffer.byteLength !== size) || await sha256(buffer) !== hash) {
    throw new Error("versioned resource verification failed");
  }
  return response.clone();
}

async function fetchJson(relative) {
  const response = await fetch(scopeUrl(relative), {
    cache: "no-store",
    credentials: "same-origin",
  });
  if (!response.ok) throw new Error(`metadata unavailable: ${relative}`);
  return response.json();
}

async function ensureContent(resource) {
  const cache = await caches.open(CONTENT_CACHE);
  const key = contentRequest(resource.content_hash);
  const existing = await cache.match(key);
  if (existing) {
    try {
      await verifiedResponse(existing.clone(), resource);
      return;
    } catch {
      await cache.delete(key);
    }
  }
  const response = await fetch(scopeUrl(resource.url), {
    cache: "no-store",
    credentials: "same-origin",
  });
  await cache.put(key, await verifiedResponse(response, resource));
}

async function installShell() {
  const manifest = validateManifest(await fetchJson("data/pwa-shell-v2.json"));
  await withContentReferenceLease(async () => {
    await Promise.all(manifest.resources.map(ensureContent));
    await writeMeta(PENDING_SHELL_META, manifest);
  });
}

async function activeQuarterMetadata() {
  const cache = await caches.open(META_CACHE);
  const keys = await cache.keys();
  const values = [];
  for (const key of keys) {
    const marker = `${META_PATH}quarters/`;
    if (!key.url.includes(marker)) continue;
    const response = await cache.match(key);
    if (!response) continue;
    try {
      values.push(await response.json());
    } catch {
      // Invalid metadata is ignored and cannot create an offline guarantee.
    }
  }
  return values;
}

async function referencedHashes(shell) {
  const hashes = new Set((shell?.resources || []).map((item) => item.content_hash));
  const meta = await caches.open(META_CACHE);
  for (const request of await meta.keys()) {
    if (!request.url.includes(`${META_PATH}shell-pending-`)) continue;
    const response = await meta.match(request);
    if (!response) continue;
    try {
      const pending = await response.json();
      for (const item of pending?.resources || []) {
        if (HEX_64.test(item?.content_hash)) hashes.add(item.content_hash);
      }
    } catch {
      // Invalid pending metadata does not retain unverifiable content.
    }
  }
  for (const quarter of await activeQuarterMetadata()) {
    for (const manifest of [quarter?.active, quarter?.staging]) {
      for (const item of manifest?.resources || []) {
        if (HEX_64.test(item?.content_hash)) hashes.add(item.content_hash);
      }
    }
  }
  return hashes;
}

async function garbageCollectUnlocked(shell) {
  const keep = await referencedHashes(shell);
  const cache = await caches.open(CONTENT_CACHE);
  for (const request of await cache.keys()) {
    const hash = request.url.slice(request.url.lastIndexOf("/") + 1);
    if (!keep.has(hash)) await cache.delete(request);
  }
}

async function garbageCollect(shell) {
  return withContentGcLock(() => garbageCollectUnlocked(shell));
}

async function activateShell() {
  const pending = await readMeta(PENDING_SHELL_META);
  if (!pending) throw new Error("pending shell metadata unavailable");
  const manifest = validateManifest(pending);
  const activate = async (collect) => {
    await Promise.all(manifest.resources.map(ensureContent));
    await writeMeta(SHELL_META, manifest);
    const meta = await caches.open(META_CACHE);
    for (const request of await meta.keys()) {
      if (request.url.includes(`${META_PATH}shell-pending-`)) await meta.delete(request);
    }
    if (collect) await garbageCollectUnlocked(manifest);
  };
  const collected = await withContentGcLock(() => activate(true));
  if (!collected) await activate(false);
  await self.clients.claim();
}

function physicalPath(requestUrl) {
  const url = new URL(requestUrl);
  const scope = new URL(self.registration.scope);
  return decodeURIComponent(url.pathname.slice(scope.pathname.length));
}

function resourceForPath(manifest, path) {
  return manifest?.resources?.find((item) => item.url === path) || null;
}

async function contentFor(resource) {
  if (!resource || !HEX_64.test(resource.content_hash)) return null;
  const cache = await caches.open(CONTENT_CACHE);
  const key = contentRequest(resource.content_hash);
  const response = await cache.match(key);
  if (!response) return null;
  try {
    return await verifiedResponse(response, resource);
  } catch {
    await cache.delete(key);
    return null;
  }
}

async function authorizedResource(path, hash) {
  if (!HEX_64.test(hash || "")) return null;
  const shell = await readMeta(SHELL_META);
  const shellResource = resourceForPath(shell, path);
  if (shellResource?.content_hash === hash) return shellResource;
  for (const quarter of await activeQuarterMetadata()) {
    const resource = resourceForPath(quarter?.active, path);
    if (resource?.content_hash === hash) return resource;
  }
  return null;
}

function quarterLabel(value) {
  return /^\d{4}-(?:01|04|07|10)$/.test(value || "") ? value : null;
}

function quarterLabelFromPageUrl(value) {
  const match = /^(\d{4}-(?:01|04|07|10))\/index\.html$/.exec(physicalPath(value));
  return match ? match[1] : null;
}

function quarterDataRevisionInHtml(value, quarter) {
  const main = value.match(/<main\b[^>]*>/i)?.[0] || "";
  if (!main.includes('data-page="quarter"') || !main.includes(`data-quarter="${quarter}"`)) {
    return null;
  }
  const dataUrl = /\bdata-data-url="([^"]+)"/.exec(main)?.[1];
  if (!dataUrl) return null;
  const parsed = new URL(dataUrl, scopeUrl(`${quarter}/index.html`));
  if (physicalPath(parsed.href) !== `data/quarters/${quarter}.json`) return null;
  if (!HEX_64.test(parsed.searchParams.get("v") || "")) return null;
  return parsed.searchParams.get("v");
}

function onlinePageRequest(quarter, pageHash) {
  return new Request(scopeUrl(`${quarter}/index.html?__bsb_online=${pageHash}`));
}

function clientPinMetaName(clientId) {
  return `quarter-clients/${clientId}.json`;
}

async function deleteMeta(name) {
  const cache = await caches.open(META_CACHE);
  await cache.delete(metaRequest(name));
}

async function quarterSnapshot(quarter) {
  const state = (await activeQuarterMetadata()).find((item) => item?.quarter === quarter);
  if (
    !state
    || state.status !== "COMPLETE"
    || state.staging !== null
    || !state.active
  ) return null;
  let manifest;
  try {
    manifest = validateManifest(state.active, quarter);
  } catch {
    return null;
  }
  const pageResource = resourceForPath(manifest, `${quarter}/index.html`);
  const dataResource = resourceForPath(manifest, `data/quarters/${quarter}.json`);
  if (
    !pageResource
    || !dataResource
    || manifest.data_revision !== dataResource.content_hash
  ) return null;
  const [page, data] = await Promise.all([
    contentFor(pageResource),
    contentFor(dataResource),
  ]);
  if (!page || !data) return null;
  const pageText = await page.clone().text();
  if (quarterDataRevisionInHtml(pageText, quarter) !== manifest.data_revision) return null;
  return {
    manifest,
    page,
    pageResource,
    dataResource,
    dataRevision: manifest.data_revision,
  };
}

async function fetchVerifiedResource(resource) {
  const response = await fetch(scopeUrl(resource.url), {
    cache: "no-store",
    credentials: "same-origin",
  });
  return verifiedResponse(response, resource);
}

function coreAssetIdentity(path) {
  const match = CORE_ASSET.exec(path);
  if (!match) return null;
  const name = `${match[1]}.${match[3]}`;
  return CORE_NAMES.includes(name) ? { name, hash: match[2] } : null;
}

function coreResources(manifest) {
  const resources = manifest.resources.filter((entry) => entry.url.startsWith("assets/"));
  if (resources.length !== CORE_NAMES.length || resources.some((entry, i) => {
    const identity = coreAssetIdentity(entry.url);
    return identity?.name !== CORE_NAMES[i] || identity.hash !== entry.content_hash;
  })) return null;
  return resources;
}

async function prepareOnlineQuarterPage(quarter, expectedRevision = null) {
  if (!quarterLabel(quarter)) return null;
  const manifest = validateManifest(
    await fetchJson(`data/offline-v2/${quarter}.json`),
    quarter,
  );
  if (expectedRevision && manifest.data_revision !== expectedRevision) return null;
  const pageResource = resourceForPath(manifest, `${quarter}/index.html`);
  const dataResource = resourceForPath(manifest, `data/quarters/${quarter}.json`);
  if (
    !pageResource
    || !dataResource
    || manifest.data_revision !== dataResource.content_hash
  ) return null;
  const criticalResources = coreResources(manifest);
  if (!criticalResources) return null;

  const [page, data, ...critical] = await Promise.all([
    fetchVerifiedResource(pageResource),
    fetchVerifiedResource(dataResource),
    ...criticalResources.map(fetchVerifiedResource),
  ]);
  const pageText = await page.clone().text();
  if (quarterDataRevisionInHtml(pageText, quarter) !== manifest.data_revision) return null;
  if (criticalResources.some(({ url }) => !pageText.includes(`"../${url}"`))) return null;

  const runtime = await caches.open(RUNTIME_CACHE);
  const cacheable = [
    [new Request(scopeUrl(`${dataResource.url}?v=${dataResource.content_hash}`)), data],
    ...criticalResources.map((resource, index) => [
      new Request(scopeUrl(resource.url)),
      critical[index],
    ]),
    [onlinePageRequest(quarter, pageResource.content_hash), page],
  ];
  for (const [request, response] of cacheable) {
    await runtime.put(request, response.clone());
    await trimRuntime(runtimeCategory(request)[0], runtimeCategory(request)[1]);
  }
  return {
    page,
    pageResource,
    dataRevision: manifest.data_revision,
  };
}

async function readQuarterClientPin(clientId, quarter) {
  if (!clientId) return null;
  const pin = await readMeta(clientPinMetaName(clientId));
  if (
    pin?.quarter !== quarter
    || !HEX_64.test(pin.data_revision || "")
    || !HEX_64.test(pin.page_hash || "")
    || !Number.isInteger(pin.page_size)
  ) return null;
  return pin;
}

async function writeQuarterClientPin(clientId, quarter, pageResource, dataRevision) {
  if (!clientId || !HEX_64.test(dataRevision || "")) return false;
  await writeMeta(clientPinMetaName(clientId), {
    quarter,
    data_revision: dataRevision,
    page_hash: pageResource.content_hash,
    page_size: pageResource.size_bytes,
  });
  return true;
}

async function transferQuarterClientPinRecord(sourceClientId, resultingClientId, pin) {
  if (
    !sourceClientId
    || !resultingClientId
    || sourceClientId === resultingClientId
    || !quarterLabel(pin?.quarter)
    || !HEX_64.test(pin?.data_revision || "")
    || !HEX_64.test(pin?.page_hash || "")
    || !Number.isInteger(pin?.page_size)
  ) return false;
  await writeMeta(clientPinMetaName(resultingClientId), pin);
  await deleteMeta(clientPinMetaName(sourceClientId));
  return true;
}

async function transferQuarterClientPin(
  sourceClientId,
  resultingClientId,
  quarter,
  pageResource,
  dataRevision,
) {
  const written = await writeQuarterClientPin(
    resultingClientId,
    quarter,
    pageResource,
    dataRevision,
  );
  if (written && sourceClientId && sourceClientId !== resultingClientId) {
    await deleteMeta(clientPinMetaName(sourceClientId));
  }
}

async function pinnedQuarterPage(clientId, resultingClientId, quarter) {
  const pin = await readQuarterClientPin(clientId, quarter);
  if (!pin) return null;
  const key = onlinePageRequest(quarter, pin.page_hash);
  const runtime = await caches.open(RUNTIME_CACHE);
  let response = await runtime.match(key);
  if (response) {
    try {
      response = await verifiedResponse(response, {
        url: `${quarter}/index.html`,
        content_hash: pin.page_hash,
        size_bytes: pin.page_size,
      });
      if (quarterDataRevisionInHtml(await response.clone().text(), quarter) !== pin.data_revision) {
        throw new Error("pinned page data revision mismatch");
      }
      await transferQuarterClientPin(clientId, resultingClientId, quarter, {
        content_hash: pin.page_hash,
        size_bytes: pin.page_size,
      }, pin.data_revision);
      return response;
    } catch {
      await runtime.delete(key);
    }
  }
  try {
    const candidate = await prepareOnlineQuarterPage(quarter, pin.data_revision);
    if (!candidate || candidate.pageResource.content_hash !== pin.page_hash) {
      throw new Error("pinned online page is no longer available");
    }
    await transferQuarterClientPin(
      clientId,
      resultingClientId,
      quarter,
      candidate.pageResource,
      candidate.dataRevision,
    );
    return candidate.page;
  } catch {
    return null;
  }
}

async function explicitQuarterUpdate(request, event, quarter, expectedRevision, appUpdate = false) {
  const snapshot = await quarterSnapshot(quarter);
  try {
    if (!appUpdate) {
      if (!snapshot || snapshot.dataRevision === expectedRevision) {
        throw new Error("quarter is no longer eligible for an online update");
      }
    }
    const candidate = await prepareOnlineQuarterPage(
      quarter,
      appUpdate ? null : expectedRevision,
    );
    if (!candidate) throw new Error("online quarter package changed");
    await transferQuarterClientPin(
      event.clientId,
      event.resultingClientId,
      quarter,
      candidate.pageResource,
      candidate.dataRevision,
    );
    return candidate.page;
  } catch {
    const pinned = await pinnedQuarterPage(
      event.clientId,
      event.resultingClientId,
      quarter,
    );
    if (pinned) return pinned;
    if (snapshot?.page) return snapshot.page;
    const canonical = new URL(`${quarter}/index.html`, self.registration.scope);
    return networkFirst(new Request(canonical.href));
  }
}

async function quarterFreshnessMessage(quarter, pageRevision) {
  if (!quarterLabel(quarter) || !HEX_64.test(pageRevision || "")) return null;
  const snapshot = await quarterSnapshot(quarter);
  if (!snapshot) return null;
  const manifest = validateManifest(
    await fetchJson(`data/offline-v2/${quarter}.json`),
    quarter,
  );
  const dataResource = resourceForPath(manifest, `data/quarters/${quarter}.json`);
  if (!dataResource || manifest.data_revision !== dataResource.content_hash) return null;
  await fetchVerifiedResource(dataResource);
  return manifest.data_revision === pageRevision
    ? { updated: false }
    : { updated: true, data_revision: manifest.data_revision };
}

async function putAuthorizedContent(path, resource, response) {
  return withContentReferenceLease(async () => {
    const current = await authorizedResource(path, resource.content_hash);
    if (!current) return false;
    const content = await caches.open(CONTENT_CACHE);
    await content.put(contentRequest(current.content_hash), response.clone());
    return true;
  });
}

async function guaranteedResponse(request) {
  const path = physicalPath(request.url);
  const url = new URL(request.url);
  if (url.searchParams.has("v")) {
    const resource = await authorizedResource(path, url.searchParams.get("v"));
    return resource ? contentFor(resource) : null;
  }
  const shell = await readMeta(SHELL_META);
  const shellResponse = await contentFor(resourceForPath(shell, path));
  if (shellResponse) return shellResponse;
  for (const quarter of await activeQuarterMetadata()) {
    const response = await contentFor(resourceForPath(quarter?.active, path));
    if (response) return response;
  }
  return null;
}

function runtimeCategory(request) {
  const path = physicalPath(request.url);
  if (request.mode === "navigate") return ["navigation", 40];
  if (path.endsWith(".json")) return ["json", 80];
  if (path.startsWith("covers/")) return ["cover", 160];
  return ["other", 40];
}

async function trimRuntime(category, limit) {
  const cache = await caches.open(RUNTIME_CACHE);
  const keys = (await cache.keys()).filter((request) => runtimeCategory(request)[0] === category);
  while (keys.length > limit) await cache.delete(keys.shift());
}

async function rememberRuntime(request, response) {
  if (!response || !response.ok) return;
  const [category, limit] = runtimeCategory(request);
  const cache = await caches.open(RUNTIME_CACHE);
  await cache.put(request, response.clone());
  await trimRuntime(category, limit);
}

async function versionedResponse(request) {
  const url = new URL(request.url);
  const path = physicalPath(url.href);
  const asset = coreAssetIdentity(path);
  const expected = asset?.hash || url.searchParams.get("v");
  if (!asset && (
    !HEX_64.test(expected || "")
    || !path.match(/^(covers\/|data\/quarters\/\d{4}-(?:01|04|07|10)\.json$)/)
  )) return null;
  const authorized = await authorizedResource(path, expected);
  if (authorized) {
    const cached = await contentFor(authorized);
    if (cached) return cached;
  }
  const runtime = await caches.open(RUNTIME_CACHE);
  const runtimeCandidate = await runtime.match(request);
  if (runtimeCandidate) {
    try {
      const verified = await verifiedHashResponse(
        runtimeCandidate,
        expected,
        authorized?.size_bytes ?? null,
      );
      if (authorized) await putAuthorizedContent(path, authorized, verified);
      return verified;
    } catch {
      await runtime.delete(request);
    }
  }
  try {
    const response = await fetch(request);
    const verified = await verifiedHashResponse(
      response,
      expected,
      authorized?.size_bytes ?? null,
    );
    if (authorized) await putAuthorizedContent(path, authorized, verified);
    else await rememberRuntime(request, verified);
    return verified;
  } catch {
    return new Response("Versioned resource unavailable", {
      status: 503,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  }
}

async function settingsFallback() {
  const resource = resourceForPath(await readMeta(SHELL_META), "settings/index.html");
  const response = await contentFor(resource);
  if (response) return Response.redirect(scopeUrl("settings/index.html"), 302);
  return new Response("Offline archive unavailable", {
    status: 503,
    headers: { "Content-Type": "text/plain; charset=utf-8" },
  });
}

async function networkFirst(request) {
  try {
    const response = await fetch(request);
    if (response.ok) {
      await rememberRuntime(request, response);
      return response;
    }
    const guaranteed = await guaranteedResponse(request);
    if (guaranteed) return guaranteed;
    return response;
  } catch {
    const guaranteed = await guaranteedResponse(request);
    if (guaranteed) return guaranteed;
    const runtime = await (await caches.open(RUNTIME_CACHE)).match(request);
    if (runtime) return runtime;
    if (request.mode === "navigate") return settingsFallback();
    return new Response("Offline resource unavailable", { status: 503 });
  }
}

self.addEventListener("install", (event) => {
  event.waitUntil(installShell());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(activateShell());
});

self.addEventListener("message", (event) => {
  if (event.data?.type === "SKIP_WAITING" || event.data === "SKIP_WAITING") {
    self.skipWaiting();
    return;
  }
  if (event.data?.type !== "CHECK_QUARTER_FRESHNESS") return;
  const quarter = quarterLabel(event.data.quarter);
  const pageRevision = event.data.page_revision;
  const sourceQuarter = event.source?.url
    ? quarterLabelFromPageUrl(event.source.url)
    : null;
  const port = event.ports?.[0];
  if (!port || !quarter || sourceQuarter !== quarter) return;
  event.waitUntil((async () => {
    try {
      const result = await quarterFreshnessMessage(quarter, pageRevision);
      port.postMessage({ ok: Boolean(result), result });
    } catch {
      port.postMessage({ ok: false });
    }
  })());
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (
    request.method !== "GET"
    || url.origin !== self.location.origin
    || !url.href.startsWith(self.registration.scope)
  ) return;
  if (request.mode === "navigate") {
    event.respondWith((async () => {
      const quarter = quarterLabelFromPageUrl(request.url);
      const updateRevision = url.searchParams.get(QUARTER_UPDATE_PARAM);
      const appUpdate = url.searchParams.get(QUARTER_APP_UPDATE_PARAM);
      if (quarter && updateRevision && !appUpdate && HEX_64.test(updateRevision)) {
        return explicitQuarterUpdate(request, event, quarter, updateRevision);
      }
      if (quarter && appUpdate === "1" && !updateRevision) {
        return explicitQuarterUpdate(request, event, quarter, null, true);
      }

      if (event.clientId) {
        const previousPin = await readMeta(clientPinMetaName(event.clientId));
        if (previousPin && !quarter) {
          const previousQuarter = quarterLabel(previousPin.quarter);
          const validPin = previousQuarter
            ? await readQuarterClientPin(event.clientId, previousQuarter)
            : null;
          if (validPin) {
            await transferQuarterClientPinRecord(
              event.clientId,
              event.resultingClientId,
              validPin,
            );
          } else {
            await deleteMeta(clientPinMetaName(event.clientId));
          }
        } else if (previousPin && previousPin.quarter !== quarter) {
          await deleteMeta(clientPinMetaName(event.clientId));
        }
      }
      if (quarter && url.search === "") {
        const pinned = await pinnedQuarterPage(
          event.clientId,
          event.resultingClientId,
          quarter,
        );
        if (pinned) return pinned;
        const snapshot = await quarterSnapshot(quarter);
        if (snapshot) {
          await deleteMeta(clientPinMetaName(event.clientId));
          return snapshot.page;
        }
      }
      return networkFirst(request);
    })());
    return;
  }
  const versioned = versionedResponse(request);
  event.respondWith(versioned.then((response) => response || networkFirst(request)));
});
