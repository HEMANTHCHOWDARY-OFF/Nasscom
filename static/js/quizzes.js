/* Quizzes Module — Builder, Interactive Runner, Automated Grading & Explanations, History */
(function () {
  const {
    esc, toast, setBusy, get, post, formatDate,
    diffBadgeClass, statusBadgeClass, renderMaterialCheckboxes, selectedCheckboxValues,
  } = CadenceAPI;

  let materials = [];
  let quizzes = [];
  let attempts = [];
  let activeQuiz = null;
  let quizStartTime = 0;

  const tabs = document.querySelectorAll("[data-quiz-tab]");
  const builderPanel = document.getElementById("quizBuilderPanel");
  const activePanel = document.getElementById("quizActivePanel");
  const resultsPanel = document.getElementById("quizResultsPanel");
  const historyPanel = document.getElementById("quizHistoryPanel");
  const activeTabBtn = document.getElementById("activeQuizTabBtn");
  const resultsTabBtn = document.getElementById("resultsQuizTabBtn");
  const quizMatList = document.getElementById("quizMatList");
  const savedQuizzesList = document.getElementById("savedQuizzesList");
  const savedQuizCount = document.getElementById("savedQuizCount");
  const historyContainer = document.getElementById("quizHistoryContainer");

  function switchTab(name) {
    tabs.forEach((b) => b.classList.toggle("active", b.dataset.quizTab === name));
    builderPanel.hidden = name !== "builder";
    activePanel.hidden = name !== "active";
    resultsPanel.hidden = name !== "results";
    historyPanel.hidden = name !== "history";
  }

  tabs.forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.quizTab)));

  function formatTypeLabel(t) {
    if (t === "true_false") return "True / False";
    if (t === "short_answer") return "Short Answer";
    return "MCQ";
  }

  function renderSavedQuizzes() {
    savedQuizCount.textContent = String(quizzes.length);
    if (!quizzes.length) {
      savedQuizzesList.innerHTML = `<div class="empty-state" style="padding:28px 18px;">
        <h4>No quizzes generated yet</h4>
        <p>Configure question formats, count, and difficulty on the left to generate your first RAG-grounded assessment.</p>
      </div>`;
      return;
    }
    savedQuizzesList.innerHTML = quizzes
      .map(
        (q) => `
        <div class="preview-task" style="padding:13px 0; align-items:center;">
          <div style="min-width:0;">
            <div style="font-weight:600; font-size:.93rem;">${esc(q.title)}</div>
            <div class="text-xs muted" style="margin-top:3px;">
              ${q.question_count} questions · ${esc(formatDate(q.created_at))} · ${esc(q.llm_provider || "extractive")}
            </div>
            <div class="tag-row" style="margin-top:6px;">
              <span class="badge ${diffBadgeClass(q.difficulty)}">${esc(q.difficulty)}</span>
              ${(q.question_types || []).map((t) => `<span class="badge">${esc(formatTypeLabel(t))}</span>`).join("")}
            </div>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" data-start-quiz="${esc(q.id)}">Start</button>
        </div>`
      )
      .join("");

    savedQuizzesList.querySelectorAll("[data-start-quiz]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const found = quizzes.find((q) => q.id === btn.dataset.startQuiz);
        if (found) startQuiz(found);
      });
    });
  }

  function startQuiz(quiz) {
    activeQuiz = quiz;
    quizStartTime = Date.now();
    activeTabBtn.hidden = false;

    const questionsHtml = (quiz.questions || [])
      .map((q, idx) => {
        let inputHtml = "";
        if (q.type === "mcq" || q.type === "true_false") {
          inputHtml = `<div class="quiz-options">${(q.options || [])
            .map(
              (opt) => `
              <label class="quiz-option">
                <input type="radio" name="ans_${esc(q.id)}" value="${esc(opt)}" />
                <span>${esc(opt)}</span>
              </label>`
            )
            .join("")}</div>`;
        } else {
          inputHtml = `<textarea class="textarea" name="ans_${esc(q.id)}" placeholder="Write your concise answer here..." style="margin-top:12px; min-height:95px;"></textarea>`;
        }
        return `
          <div class="quiz-q-card">
            <div style="display:flex; justify-content:space-between; gap:8px; margin-bottom:10px; flex-wrap:wrap;">
              <span class="badge badge-sky">Q${idx + 1} · ${esc(formatTypeLabel(q.type))}</span>
              <div style="display:flex; gap:6px;">
                <span class="badge">${esc(q.topic)}</span>
                <span class="badge ${diffBadgeClass(q.difficulty)}">${esc(q.difficulty)}</span>
                <span class="badge">${q.points || 1} pt</span>
              </div>
            </div>
            <div style="font-size:1rem; font-weight:500; color:var(--ink-strong);">${esc(q.question)}</div>
            ${inputHtml}
          </div>`;
      })
      .join("");

    activePanel.innerHTML = `
      <form id="quizAttemptForm">
        <div class="card" style="margin-bottom:16px; display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap;">
          <div>
            <h3>${esc(quiz.title)}</h3>
            <div class="text-sm muted">${quiz.question_count} questions · Answer carefully to update your adaptive topic mastery.</div>
          </div>
          <span class="badge ${diffBadgeClass(quiz.difficulty)}">${esc(quiz.difficulty)}</span>
        </div>
        ${questionsHtml}
        <div style="display:flex; justify-content:flex-end; gap:10px; margin-top:10px;">
          <button type="button" id="cancelQuizBtn" class="btn btn-secondary">Back to Builder</button>
          <button type="submit" id="submitQuizBtn" class="btn btn-primary btn-lg">Submit &amp; Grade Quiz</button>
        </div>
      </form>`;

    switchTab("active");
    document.getElementById("cancelQuizBtn").addEventListener("click", () => switchTab("builder"));
    document.getElementById("quizAttemptForm").addEventListener("submit", submitActiveQuiz);
  }

  async function submitActiveQuiz(e) {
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
      const attempt = res.attempt;
      attempts.unshift(attempt);
      renderHistory();
      renderResults(attempt);
      toast(`Quiz graded: ${attempt.score_percent}%`, "success");
    } catch (err) {
      toast(err.message, "error");
      setBusy(btn, false);
    }
  }

  function renderResults(attempt) {
    resultsTabBtn.hidden = false;
    const weak = attempt.weak_topics || [];
    const strong = attempt.strong_topics || [];

    const itemsHtml = (attempt.responses || [])
      .map((r, idx) => {
        const stateCls = r.is_correct ? "correct" : r.score_ratio > 0 ? "partial" : "wrong";
        const stateLbl = r.is_correct ? "Correct" : r.score_ratio > 0 ? "Partial Credit" : "Needs Review";
        return `
          <div class="result-item ${stateCls}">
            <div style="display:flex; justify-content:space-between; gap:8px; margin-bottom:8px; flex-wrap:wrap;">
              <div>
                <strong>Q${idx + 1} · ${esc(formatTypeLabel(r.type))}</strong>
                <span class="badge" style="margin-left:6px;">${esc(r.topic)}</span>
              </div>
              <span class="badge ${r.is_correct ? "badge-mint" : r.score_ratio > 0 ? "badge-amber" : "badge-rose"}">
                ${stateLbl} (${r.earned_points}/${r.max_points} pts)
              </span>
            </div>
            <div style="font-weight:500; margin-bottom:10px;">${esc(r.question)}</div>
            <div class="text-sm" style="margin-bottom:4px;"><strong>Your answer:</strong> ${esc(r.student_answer || "(blank)")}</div>
            <div class="text-sm" style="margin-bottom:6px; color:var(--accent-mint-fg);"><strong>Correct / model answer:</strong> ${esc(r.correct_answer)}</div>
            <div class="text-sm muted"><strong>Feedback:</strong> ${esc(r.feedback)} ${esc(r.explanation)}</div>
          </div>`;
      })
      .join("");

    resultsPanel.innerHTML = `
      <div class="result-banner" style="margin-bottom:18px;">
        <div>
          <div class="text-xs muted" style="text-transform:uppercase; letter-spacing:.06em; font-weight:600;">${esc(attempt.quiz_title || "Assessment Result")}</div>
          <div class="result-score">${Math.round(attempt.score_percent)}%</div>
          <div class="text-sm muted">${attempt.earned_points} / ${attempt.total_points} points earned</div>
        </div>
        <div style="display:flex; flex-direction:column; gap:8px; align-items:flex-end;">
          <div class="tag-row">
            ${weak.map((t) => `<span class="badge badge-rose">Weak: ${esc(t)}</span>`).join("")}
            ${strong.map((t) => `<span class="badge badge-mint">Strong: ${esc(t)}</span>`).join("")}
          </div>
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            <a href="/schedule" class="btn btn-primary btn-sm">Adapt 7-Day Schedule →</a>
            <a href="/analytics" class="btn btn-secondary btn-sm">View Charts</a>
          </div>
        </div>
      </div>

      ${(attempt.topic_breakdown || []).length ? `
      <div class="card" style="margin-bottom:18px;">
        <h3 style="margin-bottom:12px;">Topic Breakdown</h3>
        <div style="display:flex; flex-direction:column; gap:10px;">
          ${attempt.topic_breakdown.map((tb) => `
            <div>
              <div style="display:flex; justify-content:space-between; font-size:.86rem; margin-bottom:4px;">
                <span><strong>${esc(tb.topic)}</strong> <span class="badge ${statusBadgeClass(tb.status)}">${esc(tb.status)}</span></span>
                <span>${Math.round(tb.score_percent)}%</span>
              </div>
              <div class="progress-track">
                <div class="progress-fill ${tb.status === 'strong' ? 'mint' : tb.status === 'weak' ? 'rose' : 'peach'}" style="width:${tb.score_percent}%;"></div>
              </div>
            </div>`).join("")}
        </div>
      </div>` : ""}

      <div>${itemsHtml}</div>`;

    switchTab("results");
  }

  function renderHistory() {
    if (!attempts.length) {
      historyContainer.innerHTML = `<p class="text-sm muted">No completed attempts yet. Start a quiz to build your history.</p>`;
      return;
    }
    historyContainer.innerHTML = `
      <table class="data-table">
        <thead>
          <tr><th>Quiz</th><th>Score</th><th>Points</th><th>Weak Topics</th><th>Date</th></tr>
        </thead>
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

  document.getElementById("quizGenForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const checkedTypes = Array.from(e.target.querySelectorAll('input[name="qtype"]:checked')).map((el) => el.value);
    if (!checkedTypes.length) {
      toast("Select at least one question format.", "error");
      return;
    }
    const btn = document.getElementById("quizGenBtn");
    setBusy(btn, true, "Generating quiz...");
    try {
      const res = await post("/api/quizzes/generate", {
        material_ids: selectedCheckboxValues(quizMatList),
        topic_focus: document.getElementById("quizTopic").value.trim(),
        difficulty: document.getElementById("quizDifficulty").value,
        question_count: Number(document.getElementById("quizCount").value),
        question_types: checkedTypes,
      });
      quizzes.unshift(res.quiz);
      renderSavedQuizzes();
      startQuiz(res.quiz);
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(btn, false);
    }
  });

  async function init() {
    try {
      const [matRes, qRes, aRes] = await Promise.all([
        get("/api/materials"),
        get("/api/quizzes"),
        get("/api/quizzes/attempts"),
      ]);
      materials = matRes.materials || [];
      quizzes = qRes.quizzes || [];
      attempts = aRes.attempts || [];
      renderMaterialCheckboxes(quizMatList, materials, "quiz_mat");
      renderSavedQuizzes();
      renderHistory();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  init();
})();
