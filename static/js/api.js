/* Shared API client, CSRF handling, XSS escaping, and UI utilities */
window.CadenceAPI = (function () {
  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function esc(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function toast(message, type = "info") {
    const host = document.getElementById("toastContainer");
    if (!host) return;
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    host.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateY(8px)";
      el.style.transition = "all 180ms ease";
      setTimeout(() => el.remove(), 200);
    }, 3600);
  }

  function setBusy(btn, busy, label) {
    if (!btn) return;
    if (busy) {
      btn.dataset.origHtml = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = `<span class="spinner" aria-hidden="true"></span> ${esc(label || "Working...")}`;
    } else {
      btn.disabled = false;
      if (btn.dataset.origHtml) {
        btn.innerHTML = btn.dataset.origHtml;
      }
    }
  }

  function formatDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  }

  async function request(url, options = {}) {
    const opts = { ...options };
    const method = (opts.method || "GET").toUpperCase();
    opts.headers = { ...(opts.headers || {}) };
    if (method !== "GET" && method !== "HEAD") {
      opts.headers["X-CSRF-Token"] = getCsrfToken();
    }
    opts.credentials = "same-origin";

    const response = await fetch(url, opts);
    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }

    if (response.status === 401 && !url.startsWith("/api/auth/")) {
      window.location.href = "/login";
      throw new Error("Session expired. Please sign in again.");
    }

    if (!response.ok) {
      const msg = (data && data.error) || `Request failed (${response.status})`;
      throw new Error(msg);
    }
    return data || {};
  }

  function get(url) {
    return request(url, { method: "GET" });
  }

  function post(url, body) {
    return request(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
  }

  function postForm(url, formData) {
    return request(url, {
      method: "POST",
      body: formData,
    });
  }

  function patch(url, body) {
    return request(url, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
  }

  function del(url) {
    return request(url, { method: "DELETE" });
  }

  function statusBadgeClass(status) {
    if (status === "strong" || status === "mastered" || status === "low") return "badge-mint";
    if (status === "weak" || status === "high") return "badge-rose";
    if (status === "developing" || status === "review" || status === "medium") return "badge-amber";
    return "badge-sky";
  }

  function diffBadgeClass(diff) {
    if (diff === "easy") return "badge-mint";
    if (diff === "hard") return "badge-rose";
    return "badge-sky";
  }

  function renderMaterialCheckboxes(container, materials, name = "mat_id") {
    if (!container) return;
    if (!materials || materials.length === 0) {
      container.innerHTML = `<p class="text-xs muted">No materials uploaded yet. <a href="/materials" style="text-decoration:underline;">Add one first →</a></p>`;
      return;
    }
    container.innerHTML = materials
      .map(
        (m) => `
        <label class="mat-check">
          <input type="checkbox" name="${esc(name)}" value="${esc(m.id)}" />
          <span style="min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${esc(m.title)}</span>
          <span class="badge" style="margin-left:auto; flex-shrink:0;">${esc((m.source_type || "txt").toUpperCase())}</span>
        </label>`
      )
      .join("");
  }

  function selectedCheckboxValues(container) {
    if (!container) return [];
    return Array.from(container.querySelectorAll('input[type="checkbox"]:checked')).map((el) => el.value);
  }

  return {
    esc,
    toast,
    setBusy,
    formatDate,
    get,
    post,
    postForm,
    patch,
    del,
    statusBadgeClass,
    diffBadgeClass,
    renderMaterialCheckboxes,
    selectedCheckboxValues,
  };
})();
