/* Studio Module — RAG Structured Summaries & Interactive Flip Flashcards */
(function () {
  const {
    esc, toast, setBusy, get, post, patch, del, formatDate,
    statusBadgeClass, diffBadgeClass, renderMaterialCheckboxes, selectedCheckboxValues,
  } = CadenceAPI;

  let materials = [];
  let summaries = [];
  let flashcards = [];
  let activeCardIndex = 0;

  const studioTabs = document.querySelectorAll("[data-studio-tab]");
  const summariesPanel = document.getElementById("summariesPanel");
  const flashcardsPanel = document.getElementById("flashcardsPanel");
  const summaryMatList = document.getElementById("summaryMatList");
  const flashcardMatList = document.getElementById("flashcardMatList");
  const summariesList = document.getElementById("summariesList");
  const fcFilterDiff = document.getElementById("fcFilterDifficulty");
  const fcStageWrap = document.getElementById("fcStageWrap");
  const fcCounter = document.getElementById("fcCounter");
  const fcGrid = document.getElementById("fcGrid");

  studioTabs.forEach((btn) => {
    btn.addEventListener("click", () => {
      studioTabs.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const tab = btn.dataset.studioTab;
      summariesPanel.hidden = tab !== "summaries";
      flashcardsPanel.hidden = tab !== "flashcards";
    });
  });

  function renderSummaries() {
    if (!summaries.length) {
      summariesList.innerHTML = `<div class="empty-state">
        <h4>No summaries generated yet</h4>
        <p>Select one or more study materials on the left to build structured revision notes with definitions, key concepts, and source citations.</p>
      </div>`;
      return;
    }

    summariesList.innerHTML = summaries
      .map(
        (s) => `
        <article class="card">
          <div class="card-title-row" style="margin-bottom:8px;">
            <div>
              <h3 style="font-size:1.12rem;">${esc(s.title)}</h3>
              <div class="text-xs muted" style="margin-top:3px;">
                ${esc(formatDate(s.created_at))} · Provider: <strong>${esc(s.llm_provider || "extractive")}</strong>
                ${s.topic_focus ? ` · Focus: ${esc(s.topic_focus)}` : ""}
              </div>
            </div>
            <button type="button" class="btn btn-ghost btn-sm" data-del-summary="${esc(s.id)}">Delete</button>
          </div>

          <p style="font-size:.92rem; color:var(--ink-secondary); line-height:1.6;">${esc(s.overview)}</p>

          ${s.key_concepts && s.key_concepts.length ? `
          <div class="summary-section">
            <h4>Key Concepts</h4>
            <div class="concept-grid">
              ${s.key_concepts.map((c) => `
                <div class="concept-item">
                  <strong>${esc(c.name)} ${c.source ? `<span class="badge badge-sky" style="margin-left:4px;">${esc(c.source)}</span>` : ""}</strong>
                  <span>${esc(c.explanation)}</span>
                </div>`).join("")}
            </div>
          </div>` : ""}

          ${s.definitions && s.definitions.length ? `
          <div class="summary-section">
            <h4>Definitions</h4>
            <div style="border-top:1px solid var(--border-subtle);">
              ${s.definitions.map((d) => `
                <div class="def-row">
                  <strong style="color:var(--ink-strong);">${esc(d.term)}</strong>
                  <span style="color:var(--ink-secondary);">${esc(d.definition)}</span>
                </div>`).join("")}
            </div>
          </div>` : ""}

          ${s.fundamental_principles && s.fundamental_principles.length ? `
          <div class="summary-section">
            <h4>Fundamental Principles</h4>
            <ul class="bullet-list">
              ${s.fundamental_principles.map((p) => `<li>${esc(p)}</li>`).join("")}
            </ul>
          </div>` : ""}

          ${s.revision_points && s.revision_points.length ? `
          <div class="summary-section">
            <h4>Quick Revision Points</h4>
            <ul class="bullet-list">
              ${s.revision_points.map((r) => `<li>${esc(r)}</li>`).join("")}
            </ul>
          </div>` : ""}

          ${s.source_chunks && s.source_chunks.length ? `
          <div class="summary-section">
            <h4>Grounded Sources</h4>
            <div class="tag-row">
              ${s.source_chunks.map((c) => `<span class="badge" title="${esc(c.snippet)}">${esc(c.ref)}: ${esc(c.material_title)}</span>`).join("")}
            </div>
          </div>` : ""}
        </article>`
      )
      .join("");

    summariesList.querySelectorAll("[data-del-summary]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await del(`/api/summaries/${encodeURIComponent(btn.dataset.delSummary)}`);
          summaries = summaries.filter((x) => x.id !== btn.dataset.delSummary);
          renderSummaries();
          toast("Summary removed.", "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  function filteredFlashcards() {
    const d = fcFilterDiff.value;
    return d ? flashcards.filter((c) => c.difficulty === d) : flashcards;
  }

  function renderFlashcards() {
    const list = filteredFlashcards();
    if (activeCardIndex >= list.length) activeCardIndex = 0;
    fcCounter.textContent = list.length ? `${activeCardIndex + 1} / ${list.length}` : "0 / 0";

    if (!list.length) {
      fcStageWrap.innerHTML = `<div class="empty-state" style="padding:32px 18px;">
        <h4>No flashcards to review</h4>
        <p>Generate a deck on the left or switch your difficulty filter.</p>
      </div>`;
      fcGrid.innerHTML = "";
      return;
    }

    const card = list[activeCardIndex];
    fcStageWrap.innerHTML = `
      <div class="flashcard-stage" id="activeFlashcard" role="button" tabindex="0" aria-label="Click to flip flashcard">
        <div class="flashcard-inner">
          <div class="flashcard-face">
            <div style="display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap;">
              <span class="badge">${esc(card.topic)}</span>
              <div style="display:flex; gap:6px;">
                <span class="badge ${diffBadgeClass(card.difficulty)}">${esc(card.difficulty)}</span>
                <span class="badge ${statusBadgeClass(card.mastery_status)}">${esc(card.mastery_status)}</span>
              </div>
            </div>
            <div class="flashcard-prompt">${esc(card.question)}</div>
            <div class="text-xs muted" style="text-align:center;">
              ${card.hint ? `Hint: ${esc(card.hint)} · ` : ""}Click card to reveal answer
            </div>
          </div>
          <div class="flashcard-face flashcard-back">
            <div style="display:flex; justify-content:space-between; gap:8px;">
              <span class="badge badge-mint">Answer</span>
              <span class="badge">${esc(card.topic)}</span>
            </div>
            <div class="flashcard-prompt" style="font-size:1.02rem; font-weight:400;">${esc(card.answer)}</div>
            <div class="text-xs muted" style="text-align:center;">Click card to flip back</div>
          </div>
        </div>
      </div>

      <div class="flashcard-controls">
        <div style="display:flex; gap:8px;">
          <button type="button" class="btn btn-secondary btn-sm" id="fcPrevBtn">← Previous</button>
          <button type="button" class="btn btn-secondary btn-sm" id="fcNextBtn">Next →</button>
        </div>
        <div style="display:flex; gap:8px; flex-wrap:wrap;">
          <button type="button" class="btn btn-secondary btn-sm" data-rate="review">Needs Review</button>
          <button type="button" class="btn btn-primary btn-sm" data-rate="mastered">Mark Mastered</button>
        </div>
      </div>`;

    const stage = document.getElementById("activeFlashcard");
    stage.addEventListener("click", () => stage.classList.toggle("flipped"));
    stage.addEventListener("keydown", (e) => {
      if (e.key === " " || e.key === "Enter") {
        e.preventDefault();
        stage.classList.toggle("flipped");
      }
    });

    document.getElementById("fcPrevBtn").addEventListener("click", () => {
      activeCardIndex = (activeCardIndex - 1 + list.length) % list.length;
      renderFlashcards();
    });
    document.getElementById("fcNextBtn").addEventListener("click", () => {
      activeCardIndex = (activeCardIndex + 1) % list.length;
      renderFlashcards();
    });
    fcStageWrap.querySelectorAll("[data-rate]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const res = await patch(`/api/flashcards/${encodeURIComponent(card.id)}/review`, { status: btn.dataset.rate });
          const idx = flashcards.findIndex((c) => c.id === card.id);
          if (idx >= 0) flashcards[idx] = res.flashcard;
          toast(`Card marked as ${btn.dataset.rate}.`, "success");
          activeCardIndex = (activeCardIndex + 1) % list.length;
          renderFlashcards();
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });

    fcGrid.innerHTML = list
      .map(
        (c, i) => `
        <article class="mini-flashcard">
          <div style="display:flex; justify-content:space-between; gap:6px; align-items:center;">
            <div style="display:flex; gap:5px; flex-wrap:wrap;">
              <span class="badge ${diffBadgeClass(c.difficulty)}">${esc(c.difficulty)}</span>
              <span class="badge ${statusBadgeClass(c.mastery_status)}">${esc(c.mastery_status)}</span>
            </div>
            <button type="button" class="btn btn-ghost btn-sm" style="padding:3px 8px;" data-del-fc="${esc(c.id)}">×</button>
          </div>
          <div style="font-weight:500; font-size:.88rem; cursor:pointer;" data-jump-fc="${i}">${esc(c.question)}</div>
          <div class="text-xs muted">${esc(c.topic)}</div>
        </article>`
      )
      .join("");

    fcGrid.querySelectorAll("[data-jump-fc]").forEach((el) => {
      el.addEventListener("click", () => {
        activeCardIndex = Number(el.dataset.jumpFc);
        renderFlashcards();
        fcStageWrap.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    });
    fcGrid.querySelectorAll("[data-del-fc]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await del(`/api/flashcards/${encodeURIComponent(btn.dataset.delFc)}`);
          flashcards = flashcards.filter((c) => c.id !== btn.dataset.delFc);
          renderFlashcards();
          toast("Flashcard deleted.", "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  document.getElementById("summaryForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("summaryGenBtn");
    setBusy(btn, true, "Generating...");
    try {
      const res = await post("/api/summaries/generate", {
        material_ids: selectedCheckboxValues(summaryMatList),
        topic_focus: document.getElementById("summaryTopic").value.trim(),
      });
      summaries.unshift(res.summary);
      renderSummaries();
      toast(res.summary.fallback_notice || "Structured summary generated.", res.summary.fallback_notice ? "info" : "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(btn, false);
    }
  });

  document.getElementById("flashcardForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("flashcardGenBtn");
    setBusy(btn, true, "Generating...");
    try {
      const res = await post("/api/flashcards/generate", {
        material_ids: selectedCheckboxValues(flashcardMatList),
        topic_focus: document.getElementById("flashcardTopic").value.trim(),
        difficulty: document.getElementById("flashcardDifficulty").value,
        count: Number(document.getElementById("flashcardCount").value),
      });
      flashcards = [...(res.cards || []), ...flashcards];
      activeCardIndex = 0;
      renderFlashcards();
      toast(`Created ${(res.cards || []).length} flashcards.`, "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(btn, false);
    }
  });

  fcFilterDiff.addEventListener("change", () => {
    activeCardIndex = 0;
    renderFlashcards();
  });

  async function init() {
    try {
      const [matRes, sumRes, fcRes] = await Promise.all([
        get("/api/materials"),
        get("/api/summaries"),
        get("/api/flashcards"),
      ]);
      materials = matRes.materials || [];
      summaries = sumRes.summaries || [];
      flashcards = fcRes.flashcards || [];
      renderMaterialCheckboxes(summaryMatList, materials, "sum_mat");
      renderMaterialCheckboxes(flashcardMatList, materials, "fc_mat");
      renderSummaries();
      renderFlashcards();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  init();
})();
