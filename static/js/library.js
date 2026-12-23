/* Document-First Library Hub — Upload / Paste & Previously Uploaded Documents */
(function () {
  const { esc, toast, setBusy, get, post, postForm, del, formatDate } = CadenceAPI;

  let allMaterials = [];
  let selectedFile = null;

  const tabBtns = document.querySelectorAll("[data-upload-tab]");
  const fileForm = document.getElementById("fileUploadForm");
  const textForm = document.getElementById("textPasteForm");
  const dropzone = document.getElementById("dropzone");
  const fileInput = document.getElementById("fileInput");
  const dropTitle = document.getElementById("dropzoneTitle");
  const dropSub = document.getElementById("dropzoneSub");
  const grid = document.getElementById("documentsGrid");
  const countBadge = document.getElementById("libraryCountBadge");
  const filterInput = document.getElementById("materialFilterInput");

  tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      tabBtns.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const mode = btn.dataset.uploadTab;
      fileForm.hidden = mode !== "file";
      textForm.hidden = mode !== "text";
    });
  });

  function updateSelectedFile(file) {
    selectedFile = file || null;
    if (selectedFile) {
      const kb = Math.max(1, Math.round(selectedFile.size / 1024));
      dropTitle.textContent = selectedFile.name;
      dropSub.textContent = `${kb.toLocaleString()} KB ready — click Upload & Open`;
    } else {
      dropTitle.textContent = "Drop your document here, or click to browse";
      dropSub.textContent = "Opens your study workspace automatically once ready";
    }
  }

  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileInput.click();
    }
  });
  fileInput.addEventListener("change", () => updateSelectedFile(fileInput.files[0]));
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer.files && e.dataTransfer.files.length) {
      updateSelectedFile(e.dataTransfer.files[0]);
    }
  });

  function renderDocuments() {
    const q = (filterInput.value || "").trim().toLowerCase();
    const list = q
      ? allMaterials.filter((m) =>
          `${m.title} ${(m.topic_tags || []).join(" ")} ${m.source_type}`.toLowerCase().includes(q)
        )
      : allMaterials;

    countBadge.textContent = String(allMaterials.length);
    if (!list.length) {
      grid.innerHTML = `<div class="empty-state" style="grid-column:1 / -1;">
        <h4>${allMaterials.length ? "No matching documents" : "No documents uploaded yet"}</h4>
        <p>${allMaterials.length ? "Try a different search keyword." : "Upload a PDF, DOCX, TXT file, or paste notes above to start studying."}</p>
      </div>`;
      return;
    }

    grid.innerHTML = list
      .map(
        (m, idx) => `
        <article class="doc-card anim-rise" style="animation-delay:${Math.min(idx * 45, 270)}ms;" data-open-doc="${esc(m.id)}" tabindex="0" role="link" aria-label="Open ${esc(m.title)}">
          <div class="doc-card-top">
            <span class="badge ${m.source_type === 'pdf' ? 'badge-peach' : m.source_type === 'docx' ? 'badge-sky' : 'badge-mint'}">${esc((m.source_type || "txt").toUpperCase())}</span>
            <button type="button" class="doc-delete-btn" data-delete="${esc(m.id)}" title="Delete document" aria-label="Delete ${esc(m.title)}">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/></svg>
            </button>
          </div>
          <h4 class="doc-card-title">${esc(m.title)}</h4>
          <p class="doc-card-preview">${esc(m.content_preview || "")}</p>
          <div class="tag-row">
            ${(m.topic_tags || []).slice(0, 3).map((t) => `<span class="badge">${esc(t)}</span>`).join("")}
          </div>
          <div class="doc-card-foot">
            <span class="text-xs muted">${m.word_count.toLocaleString()} words · ${esc(formatDate(m.created_at))}</span>
            <span class="doc-open-cue">Open
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="7" y1="17" x2="17" y2="7"/><polyline points="7 7 17 7 17 17"/></svg>
            </span>
          </div>
        </article>`
      )
      .join("");

    grid.querySelectorAll("[data-open-doc]").forEach((card) => {
      const open = () => {
        window.location.href = `/study/${encodeURIComponent(card.dataset.openDoc)}`;
      };
      card.addEventListener("click", (e) => {
        if (e.target.closest("[data-delete]")) return;
        open();
      });
      card.addEventListener("keydown", (e) => {
        if ((e.key === "Enter" || e.key === " ") && !e.target.closest("[data-delete]")) {
          e.preventDefault();
          open();
        }
      });
    });

    grid.querySelectorAll("[data-delete]").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        if (!window.confirm("Delete this document and its associated study history?")) return;
        try {
          await del(`/api/materials/${encodeURIComponent(btn.dataset.delete)}`);
          allMaterials = allMaterials.filter((m) => m.id !== btn.dataset.delete);
          renderDocuments();
          toast("Document deleted.", "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  fileForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!selectedFile) {
      toast("Select a PDF, DOCX, or TXT file first.", "error");
      return;
    }
    const fd = new FormData();
    fd.append("file", selectedFile);
    fd.append("title", document.getElementById("fileTitle").value.trim());
    const btn = document.getElementById("uploadSubmitBtn");
    setBusy(btn, true, "Uploading...");
    try {
      const res = await postForm("/api/materials/upload", fd);
      window.location.href = `/study/${encodeURIComponent(res.material.id)}`;
    } catch (err) {
      toast(err.message, "error");
      setBusy(btn, false);
    }
  });

  textForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const title = document.getElementById("pasteTitle").value.trim();
    const text = document.getElementById("pasteText").value.trim();
    const btn = document.getElementById("pasteSubmitBtn");
    setBusy(btn, true, "Saving...");
    try {
      const res = await post("/api/materials/text", { title, text });
      window.location.href = `/study/${encodeURIComponent(res.material.id)}`;
    } catch (err) {
      toast(err.message, "error");
      setBusy(btn, false);
    }
  });

  filterInput.addEventListener("input", renderDocuments);

  async function init() {
    try {
      const data = await get("/api/materials");
      allMaterials = data.materials || [];
      renderDocuments();
    } catch (err) {
      grid.innerHTML = `<div class="empty-state" style="grid-column:1 / -1;">
        <h4>Could not load documents</h4>
        <p>${esc(err.message)}</p>
      </div>`;
      toast(err.message, "error");
    }
  }

  init();
})();
