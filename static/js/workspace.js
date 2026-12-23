/* Unified Document-Scoped Workspace Controller
   Powers Summary, Flashcards, Quizzes, Schedule, and Analytics tabs + history */
(function () {
  const {
    esc, toast, setBusy, get, post, patch, del, formatDate,
    statusBadgeClass, diffBadgeClass,
  } = CadenceAPI;

  const root = document.getElementById("workspaceRoot");
  if (!root) return;
  const materialId = root.dataset.materialId;

  let summaries = [];
  let flashcards = [];
  let activeCardIndex = 0;
  let quizzes = [];
  let attempts = [];
  let activeQuiz = null;
  let quizStartTime = 0;
  let currentSchedule = null;
  let analyticsLoaded = false;
  const charts = {};

  // ---- Topbar Section Tabs ----
  const tabButtons = document.querySelectorAll("[data-ws-tab]");
  const panes = document.querySelectorAll("[data-ws-pane]");

  function activateTab(tabName) {
    tabButtons.forEach((b) => b.classList.toggle("active", b.dataset.wsTab === tabName));
    panes.forEach((p) => {
      const show = p.dataset.wsPane === tabName;
      p.hidden = !show;
      if (show) {
        p.classList.remove("ws-fade-in");
        void p.offsetWidth;
        p.classList.add("ws-fade-in");
      }
    });
    const url = new URL(window.location.href);
    url.searchParams.set("tab", tabName);
    window.history.replaceState({}, "", url.toString());

    if (tabName === "analytics" && !analyticsLoaded) {
      loadAnalytics();
    }
  }

  tabButtons.forEach((btn) => {
    btn.addEventListener("click", () => activateTab(btn.dataset.wsTab));
  });

  // Excerpts modal
  const excerptsModal = document.getElementById("excerptsModal");
  document.getElementById("viewExcerptsBtn").addEventListener("click", () => {
    excerptsModal.hidden = false;
  });
  document.getElementById("closeExcerptsModal").addEventListener("click", () => {
    excerptsModal.hidden = true;
  });
  excerptsModal.addEventListener("click", (e) => {
    if (e.target === excerptsModal) excerptsModal.hidden = true;
  });

  // =====================================================================
  // 1. SUMMARIES + HISTORY
  // =====================================================================
  const summariesList = document.getElementById("summariesList");
  const summaryCountBadge = document.getElementById("summaryCountBadge");

  function renderSummaries() {
    summaryCountBadge.textContent = String(summaries.length);
    if (!summaries.length) {
      summariesList.innerHTML = `<div class="empty-state">
        <h4>No summaries for this document yet</h4>
        <p>Click Generate Summary on the left to create structured notes, definitions, and exam takeaways.</p>
      </div>`;
      return;
    }

    summariesList.innerHTML = summaries
      .map(
        (s) => `
        <article class="card anim-rise">
          <div class="card-title-row" style="margin-bottom:8px;">
            <div>
              <h3 style="font-size:1.1rem;">${esc(s.title)}</h3>
              <div class="text-xs muted" style="margin-top:3px;">
                ${esc(formatDate(s.created_at))}${s.topic_focus ? ` · Focus: ${esc(s.topic_focus)}` : ""}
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
                  <strong>${esc(c.name)}</strong>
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
            <ul class="bullet-list">${s.fundamental_principles.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
          </div>` : ""}

          ${s.revision_points && s.revision_points.length ? `
          <div class="summary-section">
            <h4>Quick Revision Points</h4>
            <ul class="bullet-list">${s.revision_points.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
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

  document.getElementById("summaryForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("summaryGenBtn");
    setBusy(btn, true, "Generating...");
    try {
      const res = await post("/api/summaries/generate", {
        material_ids: [materialId],
        topic_focus: document.getElementById("summaryTopic").value.trim(),
      });
      summaries.unshift(res.summary);
      renderSummaries();
      toast("Summary generated.", "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(btn, false);
    }
  });

  // =====================================================================
  // 2. FLASHCARDS + HISTORY
  // =====================================================================
  const fcFilterDiff = document.getElementById("fcFilterDifficulty");
  const fcStageWrap = document.getElementById("fcStageWrap");
  const fcCounter = document.getElementById("fcCounter");
  const fcGrid = document.getElementById("fcGrid");

  function filteredFlashcards() {
    const d = fcFilterDiff.value;
    return d ? flashcards.filter((c) => c.difficulty === d) : flashcards;
  }

  function renderFlashcards() {
    const list = filteredFlashcards();
    if (activeCardIndex >= list.length) activeCardIndex = 0;
    fcCounter.textContent = list.length ? `${activeCardIndex + 1} / ${list.length}` : "0 / 0";

    if (!list.length) {
      fcStageWrap.innerHTML = `<div class="empty-state" style="padding:30px 18px;">
        <h4>No flashcards for this document yet</h4>
        <p>Generate a deck on the left to start active recall practice.</p>
      </div>`;
      fcGrid.innerHTML = "";
      return;
    }

    const card = list[activeCardIndex];
    fcStageWrap.innerHTML = `
      <div class="flashcard-stage" id="activeFlashcard" role="button" tabindex="0" aria-label="Click to flip card">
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
          <button type="button" class="btn btn-secondary btn-sm" id="fcPrevBtn">Previous</button>
          <button type="button" class="btn btn-secondary btn-sm" id="fcNextBtn">Next</button>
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
          toast(`Marked as ${btn.dataset.rate}.`, "success");
          activeCardIndex = (activeCardIndex + 1) % list.length;
          renderFlashcards();
          analyticsLoaded = false;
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

  document.getElementById("flashcardForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("flashcardGenBtn");
    setBusy(btn, true, "Generating...");
    try {
      const res = await post("/api/flashcards/generate", {
        material_ids: [materialId],
        topic_focus: document.getElementById("flashcardTopic").value.trim(),
        difficulty: document.getElementById("flashcardDifficulty").value,
        count: Number(document.getElementById("flashcardCount").value),
      });
      flashcards = [...(res.cards || []), ...flashcards];
      activeCardIndex = 0;
      renderFlashcards();
      analyticsLoaded = false;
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

  // =====================================================================
  // 3. QUIZZES + PREVIOUS HISTORY
  // =====================================================================
  const qViewBtns = document.querySelectorAll("[data-qview]");
  const quizBuilderView = document.getElementById("quizBuilderView");
  const quizActiveView = document.getElementById("quizActiveView");
  const quizResultsView = document.getElementById("quizResultsView");
  const activeQuizTabBtn = document.getElementById("activeQuizTabBtn");
  const resultsQuizTabBtn = document.getElementById("resultsQuizTabBtn");

  function switchQuizView(view) {
    qViewBtns.forEach((b) => b.classList.toggle("active", b.dataset.qview === view));
    quizBuilderView.hidden = view !== "builder";
    quizActiveView.hidden = view !== "active";
    quizResultsView.hidden = view !== "results";
  }

  qViewBtns.forEach((btn) => btn.addEventListener("click", () => switchQuizView(btn.dataset.qview)));

  function formatTypeLabel(t) {
    if (t === "true_false") return "True / False";
    if (t === "short_answer") return "Short Answer";
    return "MCQ";
  }

  function renderQuizHistory() {
    document.getElementById("attemptCountBadge").textContent = String(attempts.length);
    const wrap = document.getElementById("quizHistoryContainer");
    if (!attempts.length) {
      wrap.innerHTML = `<p class="text-sm muted">No previous quiz attempts for this document yet.</p>`;
    } else {
      wrap.innerHTML = `
        <table class="data-table">
          <thead><tr><th>Quiz</th><th>Score</th><th>Points</th><th>Weak Topics</th><th>Date</th></tr></thead>
          <tbody>
            ${attempts
              .map(
                (a) => `
                <tr>
                  <td style="color:var(--ink-strong); font-weight:500;">${esc(a.quiz_title || "Practice Quiz")}</td>
                  <td><span class="badge ${a.score_percent >= 82 ? "badge-mint" : a.score_percent < 65 ? "badge-rose" : "badge-amber"}">${Math.round(a.score_percent)}%</span></td>
                  <td>${a.earned_points}/${a.total_points}</td>
                  <td>${(a.weak_topics || []).length ? (a.weak_topics || []).map((t) => `<span class="badge badge-rose" style="margin-right:4px;">${esc(t)}</span>`).join("") : `<span class="muted">None</span>`}</td>
                  <td>${esc(formatDate(a.completed_at))}</td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>`;
    }

    document.getElementById("savedQuizCount").textContent = String(quizzes.length);
    const qList = document.getElementById("savedQuizzesList");
    if (!quizzes.length) {
      qList.innerHTML = `<p class="text-sm muted">Generate a quiz on the left to save it here for retakes.</p>`;
    } else {
      qList.innerHTML = quizzes
        .map(
          (q) => `
          <div class="preview-task" style="padding:12px 0;">
            <div>
              <div style="font-weight:600; font-size:.92rem;">${esc(q.title)}</div>
              <div class="text-xs muted" style="margin-top:2px;">${q.question_count} questions · ${esc(formatDate(q.created_at))}</div>
              <div class="tag-row" style="margin-top:6px;">
                <span class="badge ${diffBadgeClass(q.difficulty)}">${esc(q.difficulty)}</span>
                ${(q.question_types || []).map((t) => `<span class="badge">${esc(formatTypeLabel(t))}</span>`).join("")}
              </div>
            </div>
            <button type="button" class="btn btn-secondary btn-sm" data-retake="${esc(q.id)}">Start</button>
          </div>`
        )
        .join("");

      qList.querySelectorAll("[data-retake]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const found = quizzes.find((q) => q.id === btn.dataset.retake);
          if (found) startQuiz(found);
        });
      });
    }
  }

  function startQuiz(quiz) {
    activeQuiz = quiz;
    quizStartTime = Date.now();
    activeQuizTabBtn.hidden = false;
    const html = (quiz.questions || [])
      .map((q, idx) => {
        const input =
          q.type === "short_answer"
            ? `<textarea class="textarea" name="ans_${esc(q.id)}" placeholder="Write your concise answer..." style="margin-top:12px; min-height:95px;"></textarea>`
            : `<div class="quiz-options">${(q.options || [])
                .map(
                  (opt) => `
                  <label class="quiz-option">
                    <input type="radio" name="ans_${esc(q.id)}" value="${esc(opt)}" />
                    <span>${esc(opt)}</span>
                  </label>`
                )
                .join("")}</div>`;
        return `
          <div class="quiz-q-card">
            <div style="display:flex; justify-content:space-between; gap:8px; margin-bottom:10px; flex-wrap:wrap;">
              <span class="badge badge-sky">Q${idx + 1} · ${esc(formatTypeLabel(q.type))}</span>
              <div style="display:flex; gap:6px;">
                <span class="badge">${esc(q.topic)}</span>
                <span class="badge ${diffBadgeClass(q.difficulty)}">${esc(q.difficulty)}</span>
              </div>
            </div>
            <div style="font-size:1rem; font-weight:500; color:var(--ink-strong);">${esc(q.question)}</div>
            ${input}
          </div>`;
      })
      .join("");

    quizActiveView.innerHTML = `
      <form id="quizAttemptForm">
        <div class="card" style="margin-bottom:16px; display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap;">
          <div><h3>${esc(quiz.title)}</h3><div class="text-sm muted">${quiz.question_count} questions</div></div>
          <span class="badge ${diffBadgeClass(quiz.difficulty)}">${esc(quiz.difficulty)}</span>
        </div>
        ${html}
        <div style="display:flex; justify-content:flex-end; gap:10px;">
          <button type="button" id="cancelQuizBtn" class="btn btn-secondary">Back</button>
          <button type="submit" id="submitQuizBtn" class="btn btn-primary btn-lg">Submit &amp; Grade</button>
        </div>
      </form>`;

    switchQuizView("active");
    document.getElementById("cancelQuizBtn").addEventListener("click", () => switchQuizView("builder"));
    document.getElementById("quizAttemptForm").addEventListener("submit", submitQuiz);
  }

  async function submitQuiz(e) {
    e.preventDefault();
    if (!activeQuiz) return;
    const answers = {};
    for (const q of activeQuiz.questions || []) {
      if (q.type === "short_answer") {
        const el = e.target.querySelector(`[name="ans_${q.id}"]`);
        answers[q.id] = el ? el.value.trim() : "";
      } else {
        const checked = e.target.querySelector(`[name="ans_${q.id}"]:checked`);
        answers[q.id] = checked ? checked.value : "";
      }
    }
    const elapsed = Math.max(1, Math.round((Date.now() - quizStartTime) / 1000));
    const btn = document.getElementById("submitQuizBtn");
    setBusy(btn, true, "Grading...");
    try {
      const res = await post(`/api/quizzes/${encodeURIComponent(activeQuiz.id)}/submit`, {
        answers,
        duration_seconds: elapsed,
      });
      attempts.unshift(res.attempt);
      renderQuizHistory();
      renderQuizResults(res.attempt);
      analyticsLoaded = false;
      loadSchedule();
      toast(`Graded: ${res.attempt.score_percent}%`, "success");
    } catch (err) {
      toast(err.message, "error");
      setBusy(btn, false);
    }
  }

  function renderQuizResults(attempt) {
    resultsQuizTabBtn.hidden = false;
    const items = (attempt.responses || [])
      .map((r, i) => {
        const cls = r.is_correct ? "correct" : r.score_ratio > 0 ? "partial" : "wrong";
        const lbl = r.is_correct ? "Correct" : r.score_ratio > 0 ? "Partial Credit" : "Needs Review";
        return `
          <div class="result-item ${cls}">
            <div style="display:flex; justify-content:space-between; gap:8px; margin-bottom:8px; flex-wrap:wrap;">
              <div><strong>Q${i + 1} · ${esc(formatTypeLabel(r.type))}</strong> <span class="badge">${esc(r.topic)}</span></div>
              <span class="badge ${r.is_correct ? "badge-mint" : r.score_ratio > 0 ? "badge-amber" : "badge-rose"}">${lbl} (${r.earned_points}/${r.max_points})</span>
            </div>
            <div style="font-weight:500; margin-bottom:8px;">${esc(r.question)}</div>
            <div class="text-sm" style="margin-bottom:3px;"><strong>Your answer:</strong> ${esc(r.student_answer || "(blank)")}</div>
            <div class="text-sm" style="margin-bottom:6px; color:var(--accent-mint-fg);"><strong>Model answer:</strong> ${esc(r.correct_answer)}</div>
            <div class="text-sm muted">${esc(r.feedback)} ${esc(r.explanation)}</div>
          </div>`;
      })
      .join("");

    quizResultsView.innerHTML = `
      <div class="result-banner" style="margin-bottom:18px;">
        <div>
          <div class="text-xs muted" style="text-transform:uppercase; letter-spacing:.06em; font-weight:600;">${esc(attempt.quiz_title || "Quiz Result")}</div>
          <div class="result-score">${Math.round(attempt.score_percent)}%</div>
          <div class="text-sm muted">${attempt.earned_points} / ${attempt.total_points} points</div>
        </div>
        <div style="display:flex; flex-direction:column; gap:8px; align-items:flex-end;">
          <div class="tag-row">
            ${(attempt.weak_topics || []).map((t) => `<span class="badge badge-rose">Weak: ${esc(t)}</span>`).join("")}
            ${(attempt.strong_topics || []).map((t) => `<span class="badge badge-mint">Strong: ${esc(t)}</span>`).join("")}
          </div>
          <button type="button" id="goScheduleBtn" class="btn btn-primary btn-sm">Update 7-Day Plan</button>
        </div>
      </div>
      ${items}`;

    switchQuizView("results");
    document.getElementById("goScheduleBtn").addEventListener("click", () => activateTab("schedule"));
  }

  document.getElementById("quizGenForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const types = Array.from(e.target.querySelectorAll('input[name="qtype"]:checked')).map((el) => el.value);
    if (!types.length) {
      toast("Select at least one question format.", "error");
      return;
    }
    const btn = document.getElementById("quizGenBtn");
    setBusy(btn, true, "Generating...");
    try {
      const res = await post("/api/quizzes/generate", {
        material_ids: [materialId],
        topic_focus: document.getElementById("quizTopic").value.trim(),
        difficulty: document.getElementById("quizDifficulty").value,
        question_count: Number(document.getElementById("quizCount").value),
        question_types: types,
      });
      quizzes.unshift(res.quiz);
      renderQuizHistory();
      startQuiz(res.quiz);
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(btn, false);
    }
  });

  // =====================================================================
  // 4. SCHEDULE
  // =====================================================================
  const examInput = document.getElementById("examDateInput");
  const minutesInput = document.getElementById("dailyMinutesInput");
  const adaptBanner = document.getElementById("adaptationBanner");
  const schedSummary = document.getElementById("scheduleSummaryCard");
  const schedGrid = document.getElementById("scheduleGridWrap");

  function renderSchedule(schedule) {
    currentSchedule = schedule;
    if (!schedule) {
      schedSummary.hidden = true;
      adaptBanner.hidden = true;
      schedGrid.innerHTML = `<div class="empty-state">
        <h4>No study schedule yet</h4>
        <p>Set your daily minutes and an optional exam date above to build a focused seven-day plan.</p>
      </div>`;
      return;
    }
    if (schedule.exam_date) examInput.value = schedule.exam_date;
    if (schedule.daily_minutes) minutesInput.value = schedule.daily_minutes;
    adaptBanner.hidden = !schedule.needs_adaptation;
    schedSummary.hidden = false;

    const stats = schedule.stats || {};
    document.getElementById("schedTitle").textContent = schedule.title || "7-Day Study Plan";
    document.getElementById("schedRationale").textContent = schedule.rationale || "";
    document.getElementById("schedVersionBadge").textContent = `Plan v${schedule.version || 1}`;
    document.getElementById("schedProgressBadge").textContent = `${stats.completion_percent || 0}% complete`;
    document.getElementById("schedProgressBar").style.width = `${stats.completion_percent || 0}%`;

    const examBadge = document.getElementById("schedExamBadge");
    if (schedule.exam_date && stats.days_until_exam !== null && stats.days_until_exam !== undefined) {
      examBadge.hidden = false;
      examBadge.textContent = `${stats.days_until_exam}d until exam`;
    } else {
      examBadge.hidden = true;
    }
    document.getElementById("schedFocusTags").innerHTML = (schedule.focus_topics || [])
      .map((t) => `<span class="badge badge-sky">${esc(t)}</span>`)
      .join("");

    schedGrid.innerHTML = `<div class="schedule-grid">${(schedule.days || [])
      .map(
        (d) => `
        <article class="day-card">
          <div class="day-card-head">
            <div>
              <div class="text-xs muted">Day ${d.day_number} · ${esc(d.date_label)}</div>
              <h4 style="font-size:.96rem; margin-top:2px;">${esc(d.theme)}</h4>
            </div>
            <span class="badge">${d.total_minutes || 0}m</span>
          </div>
          <div style="display:flex; flex-direction:column; gap:8px;">
            ${(d.tasks || [])
              .map(
                (t) => `
                <div class="task-row ${t.completed ? "done" : ""}">
                  <input type="checkbox" ${t.completed ? "checked" : ""} data-task-toggle="${esc(t.id)}" />
                  <div style="min-width:0; flex:1;">
                    <div class="task-title">${esc(t.title)}</div>
                    ${t.instructions ? `<div class="task-desc">${esc(t.instructions)}</div>` : ""}
                    <div style="display:flex; gap:5px; flex-wrap:wrap; align-items:center;">
                      <span class="badge ${statusBadgeClass(t.priority)}">${esc(t.priority)}</span>
                      <span class="badge">${esc(t.activity_type)}</span>
                      <span class="text-xs muted">${t.duration_minutes}m</span>
                    </div>
                  </div>
                </div>`
              )
              .join("")}
          </div>
        </article>`
      )
      .join("")}</div>`;

    schedGrid.querySelectorAll("[data-task-toggle]").forEach((cb) => {
      cb.addEventListener("change", async () => {
        if (!currentSchedule) return;
        try {
          const res = await patch(
            `/api/schedule/${encodeURIComponent(currentSchedule.id)}/tasks/${encodeURIComponent(cb.dataset.taskToggle)}`,
            { completed: cb.checked }
          );
          renderSchedule(res.schedule);
          analyticsLoaded = false;
        } catch (err) {
          cb.checked = !cb.checked;
          toast(err.message, "error");
        }
      });
    });
  }

  async function generateSchedule(btn) {
    setBusy(btn, true, "Updating...");
    try {
      const res = await post("/api/schedule/generate", {
        exam_date: examInput.value || null,
        daily_minutes: Number(minutesInput.value || 90),
      });
      renderSchedule(res.schedule);
      analyticsLoaded = false;
      toast(`Study plan v${res.schedule.version} ready.`, "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(btn, false);
    }
  }

  document.getElementById("scheduleGenForm").addEventListener("submit", (e) => {
    e.preventDefault();
    generateSchedule(document.getElementById("scheduleGenBtn"));
  });
  document.getElementById("bannerAdaptBtn").addEventListener("click", (e) => {
    generateSchedule(e.currentTarget);
  });

  async function loadSchedule() {
    try {
      const res = await get("/api/schedule");
      renderSchedule(res.schedule);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // =====================================================================
  // 5. ANALYTICS (Chart.js)
  // =====================================================================
  function destroyChart(key) {
    if (charts[key]) {
      charts[key].destroy();
      charts[key] = null;
    }
  }

  function showChartEmpty(id, msg) {
    const canvas = document.getElementById(id);
    if (!canvas || !canvas.parentElement) return;
    canvas.hidden = true;
    let empty = canvas.parentElement.querySelector(".chart-empty-msg");
    if (!empty) {
      empty = document.createElement("div");
      empty.className = "empty-state chart-empty-msg";
      empty.style.cssText = "height:100%; display:flex; align-items:center; justify-content:center; padding:18px;";
      canvas.parentElement.appendChild(empty);
    }
    empty.hidden = false;
    empty.innerHTML = `<p style="margin:0;">${esc(msg)}</p>`;
  }

  function getChartCanvas(id) {
    const canvas = document.getElementById(id);
    if (!canvas) return null;
    canvas.hidden = false;
    const empty = canvas.parentElement && canvas.parentElement.querySelector(".chart-empty-msg");
    if (empty) empty.hidden = true;
    return canvas;
  }

  async function loadAnalytics() {
    try {
      const data = await get(`/api/analytics/overview?material_id=${encodeURIComponent(materialId)}`);
      const k = data.kpis || {};
      const c = data.charts || {};
      document.getElementById("anAvgScore").textContent = k.quiz_attempts_count ? `${k.average_score}%` : "—";
      document.getElementById("anAttemptsSub").textContent = `${k.quiz_attempts_count || 0} quizzes graded`;
      document.getElementById("anWeakCount").textContent = k.weak_topic_count ?? 0;
      document.getElementById("anStrongCount").textContent = k.strong_topic_count ?? 0;
      document.getElementById("anPlanPct").textContent = `${k.schedule_completion_percent ?? 0}%`;
      document.getElementById("anStreakSub").textContent = `${k.study_streak_days ?? 0}-day streak`;

      if (typeof Chart !== "undefined") {
        Chart.defaults.font.family = '"Inter", -apple-system, BlinkMacSystemFont, sans-serif';
        Chart.defaults.color = "#5e646e";

        const trend = c.score_trend || [];
        if (!trend.length) {
          destroyChart("trend");
          showChartEmpty("scoreTrendChart", "Complete a quiz to plot your score trend.");
        } else {
          destroyChart("trend");
          charts.trend = new Chart(getChartCanvas("scoreTrendChart"), {
            type: "line",
            data: {
              labels: trend.map((p) => p.label),
              datasets: [{
                label: "Score (%)",
                data: trend.map((p) => p.score_percent),
                borderColor: "#111315",
                backgroundColor: "rgba(186, 233, 248, 0.44)",
                fill: true,
                tension: 0.36,
                borderWidth: 2.2,
                pointRadius: 4,
                pointBackgroundColor: "#111315",
              }],
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              plugins: { legend: { display: false } },
              scales: { y: { min: 0, max: 100, grid: { color: "rgba(17,19,21,0.06)" } }, x: { grid: { display: false } } },
            },
          });
        }

        const mastery = c.topic_mastery || [];
        if (!mastery.length) {
          destroyChart("mastery");
          showChartEmpty("topicMasteryChart", "Topic mastery appears after your first graded quiz.");
        } else {
          destroyChart("mastery");
          charts.mastery = new Chart(getChartCanvas("topicMasteryChart"), {
            type: "bar",
            data: {
              labels: mastery.map((m) => m.topic),
              datasets: [{
                data: mastery.map((m) => m.average_score),
                backgroundColor: mastery.map((m) => m.status === "strong" ? "#9bd6b8" : m.status === "weak" ? "#eab0b8" : "#f5cdb4"),
                borderRadius: 8,
              }],
            },
            options: {
              indexAxis: "y",
              responsive: true,
              maintainAspectRatio: false,
              plugins: { legend: { display: false } },
              scales: { x: { min: 0, max: 100, grid: { color: "rgba(17,19,21,0.06)" } }, y: { grid: { display: false } } },
            },
          });
        }

        const fmts = c.question_type_breakdown || [];
        if (!fmts.some((f) => f.count > 0)) {
          destroyChart("format");
          showChartEmpty("formatAccuracyChart", "Answer quiz questions to compare format accuracy.");
        } else {
          destroyChart("format");
          charts.format = new Chart(getChartCanvas("formatAccuracyChart"), {
            type: "bar",
            data: {
              labels: fmts.map((f) => f.label),
              datasets: [{
                data: fmts.map((f) => f.accuracy),
                backgroundColor: ["#bfe5f5", "#f7d7c4", "#cde8d9"],
                borderRadius: 10,
              }],
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              plugins: { legend: { display: false } },
              scales: { y: { min: 0, max: 100, grid: { color: "rgba(17,19,21,0.06)" } }, x: { grid: { display: false } } },
            },
          });
        }

        const fs = c.flashcard_status || { new: 0, review: 0, mastered: 0 };
        if (fs.new + fs.review + fs.mastered === 0) {
          destroyChart("fcStatus");
          showChartEmpty("flashcardStatusChart", "Generate flashcards to track mastery here.");
        } else {
          destroyChart("fcStatus");
          charts.fcStatus = new Chart(getChartCanvas("flashcardStatusChart"), {
            type: "doughnut",
            data: {
              labels: ["New", "Needs Review", "Mastered"],
              datasets: [{
                data: [fs.new, fs.review, fs.mastered],
                backgroundColor: ["#d6eef8", "#f6d6c3", "#a8dcbf"],
                borderColor: "#ffffff",
                borderWidth: 2,
              }],
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              cutout: "66%",
              plugins: { legend: { position: "bottom" } },
            },
          });
        }
      }
      analyticsLoaded = true;
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // Initial load scoped to active document
  async function init() {
    try {
      const qs = `?material_id=${encodeURIComponent(materialId)}`;
      const [sumRes, fcRes, qRes, aRes, schedRes] = await Promise.all([
        get(`/api/summaries${qs}`),
        get(`/api/flashcards${qs}`),
        get(`/api/quizzes${qs}`),
        get(`/api/quizzes/attempts${qs}`),
        get("/api/schedule"),
      ]);
      summaries = sumRes.summaries || [];
      flashcards = fcRes.flashcards || [];
      quizzes = qRes.quizzes || [];
      attempts = aRes.attempts || [];
      renderSummaries();
      renderFlashcards();
      renderQuizHistory();
      renderSchedule(schedRes.schedule);
      if (root.dataset.initialTab === "analytics") {
        loadAnalytics();
      }
    } catch (err) {
      toast(err.message, "error");
    }
  }

  init();
})();
