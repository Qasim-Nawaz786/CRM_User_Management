const inflightReads = new Map();
let pendingCsrf = null;

function readCsrf() {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|; )__Host-westcrew_csrf=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : "";
}

function ensureCsrf() {
  const current = readCsrf();
  if (current) return Promise.resolve(current);
  if (!pendingCsrf) {
    pendingCsrf = fetch("/api/auth/csrf", { credentials: "include", cache: "no-store" })
      .then(async (response) => {
        const data = await response.json().catch(() => ({}));
        return data.csrf_token || readCsrf();
      })
      .finally(() => {
        pendingCsrf = null;
      });
  }
  return pendingCsrf;
}

export class ApiError extends Error {
  constructor(message, status, fields = {}, data = {}) {
    super(message);
    this.status = status;
    this.fields = fields;
    this.data = data;
  }
}

export async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const method = options.method || "GET";
  let body = options.body;
  if (body && !(body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(body);
  }
  if (method !== "GET" && method !== "HEAD") {
    const csrf = await ensureCsrf();
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  const key = method === "GET" && body == null ? path : "";
  if (options.fresh && key) inflightReads.delete(key);
  if (key && inflightReads.has(key)) return inflightReads.get(key);

  const promise = fetch(path, { method, headers, body, credentials: "include", cache: "no-store" }).then(async (response) => {
    const text = await response.text();
    let data = {};
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = { message: text };
      }
    }
    if (!response.ok) {
      throw new ApiError(data.message || "The request failed.", response.status, data.fields || {}, data);
    }
    return data;
  });
  if (key && !options.fresh) {
    inflightReads.set(key, promise);
    promise.finally(() => {
      if (inflightReads.get(key) === promise) inflightReads.delete(key);
    }).catch(() => {});
  }
  return promise;
}

export async function downloadFile(path) {
  const issued = await api(path);
  const target = String(issued.url);
  const sameOrigin = target.startsWith("/");
  const response = await fetch(target, {
    cache: "no-store",
    credentials: sameOrigin ? "include" : "omit",
  });
  if (!response.ok) throw new ApiError("The file could not be downloaded.", response.status);
  const blob = await response.blob();
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = issued.name || "download";
  link.click();
  URL.revokeObjectURL(link.href);
}
