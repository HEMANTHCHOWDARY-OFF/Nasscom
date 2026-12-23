/* Study Materials Module — File upload, paste notes, library management, chunk viewer */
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
  const container = document.getElementById("materialsContainer");
  const countBadge = document.getElementById("libraryCountBadge");
  const filterInput = document.getElementById("materialFilterInput");
  const modal = document.getElementById("materialModal");
  const modalTitle = document.getElementById("modalMatTitle");
  const modalMeta = document.getElementById("modalMatMeta");
  const modalBody = document.getElementById("modalMatBody");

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
      dropSub.textContent = `${kb.toLocaleString()} KB ready to upload & chunk`;
    } else {
      dropTitle.textContent = "Drop PDF, DOCX, or TXT here";
      dropSub.textContent = "or click to browse · PDF, DOCX, TXT supported";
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

  function renderMaterials() {
    const filter = (filterInput.value || "").trim().toLowerCase();
    const list = filter
      ? allMaterials.filter((m) => {
          const hay = `${m.title} ${(m.topic_tags || []).join(" ")} ${m.source_type}`.toLowerCase();
          return hay.includes(filter);
        })
      : allMaterials;

    countBadge.textContent = String(allMaterials.length);
    if (!list.length) {
      container.innerHTML = `<div class="empty-state">
        <h4>${allMaterials.length ? "No matching materials" : "Your study library is empty"}</h4>
        <p>${allMaterials.length ? "Try a different keyword or clear your filter." : "Upload a PDF, DOCX, or TXT file, or paste lecture notes to build your vector-indexed RAG library."}</p>
      </div>`;
      return;
    }

    container.innerHTML = list
      .map(
        (m) => `
        <article class="material-card" data-id="${esc(m.id)}">
          <div class="material-head">
            <div style="min-width:0;">
              <div class="material-title">${esc(m.title)}</div>
              <div class="material-meta">
                ${m.word_count.toLocaleString()} words · ${m.page_count} page${m.page_count === 1 ? "" : "s"} · ${esc(formatDate(m.created_at))}
              </div>
            </div>
            <span class="badge badge-sky">${esc((m.source_type || "txt").toUpperCase())}</span>
          </div>
          <p class="material-preview">${esc(m.content_preview || "")}</p>
          <div class="tag-row">
            ${(m.topic_tags || []).map((t) => `<span class="badge">${esc(t)}</span>`).join("")}
          </div>
          <div class="material-actions">
            <div style="display:flex; gap:8px; flex-wrap:wrap;">
              <button type="button" class="btn btn-secondary btn-sm" data-inspect="${esc(m.id)}">View Excerpts</button>
              <a href="/studio?topic=${encodeURIComponent((m.topic_tags && m.topic_tags[0]) || m.title)}" class="btn btn-ghost btn-sm">Summarize</a>
              <a href="/quizzes?topic=${encodeURIComponent((m.topic_tags && m.topic_tags[0]) || m.title)}" class="btn btn-ghost btn-sm">Quiz</a>
            </div>
            <button type="button" class="btn btn-danger btn-sm" data-delete="${esc(m.id)}">Delete</button>
          </div>
        </article>`
      )
      .join("");

    container.querySelectorAll("[data-inspect]").forEach((btn) => {
      btn.addEventListener("click", () => inspectMaterial(btn.dataset.inspect));
    });
    container.querySelectorAll("[data-delete]").forEach((btn) => {
      btn.addEventListener("click", () => deleteMaterial(btn.dataset.delete));
    });
  }

  async function loadMaterials() {
    try {
      const data = await get("/api/materials");
      allMaterials = data.materials || [];
      renderMaterials();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function inspectMaterial(id) {
    modal.hidden = false;
    modalTitle.textContent = "Loading...";
    modalMeta.textContent = "";
    modalBody.innerHTML = `<p class="text-sm muted">Fetching indexed chunks...</p>`;
    try {
      const res = await get(`/api/materials/${encodeURIComponent(id)}`);
      const mat = res.material;
      modalTitle.textContent = mat.title;
      modalMeta.textContent = `Material ID: ${mat.id} · ${mat.chunk_count} chunks · ${mat.embedding_provider} (${mat.embedding_dim}-d)`;
      const chunks = mat.chunks || [];
      modalBody.innerHTML = chunks
        .map(
          (ch) => `
          <div class="chunk-box">
            <div style="display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap;">
              <strong>Chunk #${ch.chunk_index + 1} · ${esc(ch.heading || "Section")}</strong>
              <span class="badge">~${ch.token_count} tokens</span>
            </div>
            <pre>${esc(ch.content)}</pre>
          </div>`
        )
        .join("");
    } catch (err) {
      modal.hidden = true;
      toast(err.message, "error");
    }
  }

  async function deleteMaterial(id) {
    if (!window.confirm("Delete this study material and all its indexed vector chunks?")) return;
    try {
      await del(`/api/materials/${encodeURIComponent(id)}`);
      allMaterials = allMaterials.filter((m) => m.id !== id);
      renderMaterials();
      toast("Material deleted.", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  fileForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!selectedFile) {
      toast("Choose a PDF, DOCX, or TXT file first.", "error");
      return;
    }
    const fd = new FormData();
    fd.append("file", selectedFile);
    fd.append("title", document.getElementById("fileTitle").value.trim());
    const btn = document.getElementById("uploadSubmitBtn");
    setBusy(btn, true, "Indexing...");
    try {
      const res = await postForm("/api/materials/upload", fd);
      allMaterials.unshift(res.material);
      renderMaterials();
      fileForm.reset();
      updateSelectedFile(null);
      toast(`Indexed "${res.material.title}" into ${res.material.chunk_count} chunks.`, "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(btn, false);
    }
  });

  textForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const title = document.getElementById("pasteTitle").value.trim();
    const text = document.getElementById("pasteText").value.trim();
    const btn = document.getElementById("pasteSubmitBtn");
    setBusy(btn, true, "Indexing...");
    try {
      const res = await post("/api/materials/text", { title, text });
      allMaterials.unshift(res.material);
      renderMaterials();
      textForm.reset();
      toast(`Indexed "${res.material.title}" into ${res.material.chunk_count} chunks.`, "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(btn, false);
    }
  });

  filterInput.addEventListener("input", renderMaterials);
  document.getElementById("closeMatModal").addEventListener("click", () => {
    modal.hidden = true;
  });
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.hidden = true;
  });

  loadMaterials();
})();
