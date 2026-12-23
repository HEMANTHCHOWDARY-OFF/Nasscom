/* Overview Dashboard — Clean metrics, 4-module bento links, topic & schedule snapshot */
(function () {
  const { esc, toast, get, statusBadgeClass } = CadenceAPI;

  async function loadOverview() {
    try {
      const data = await get("/api/analytics/overview");
      const k = data.kpis || {};

      document.getElementById("kpiMaterials").textContent = k.material_count ?? 0;
      document.getElementById("kpiMaterialsSub").textContent =
        k.material_count === 1 ? "1 document uploaded" : `${k.material_count ?? 0} documents uploaded`;

      document.getElementById("kpiAvgScore").textContent = k.quiz_attempts_count ? `${k.average_score}%` : "—";
      document.getElementById("kpiAttempts").textContent =
        k.quiz_attempts_count ? `${k.quiz_attempts_count} quiz attempt${k.quiz_attempts_count === 1 ? "" : "s"}` : "No quizzes taken yet";

      document.getElementById("kpiMastered").textContent = k.flashcards_mastered ?? 0;
      document.getElementById("kpiFlashcards").textContent = `${k.flashcard_count ?? 0} total flashcards`;

      document.getElementById("kpiWeakTopics").textContent = k.weak_topic_count ?? 0;
      document.getElementById("kpiPlanSub").textContent = `${Math.round(k.schedule_completion_percent ?? 0)}% plan complete`;

      // Bento module live summaries
      document.getElementById("bentoMaterialsMeta").textContent =
        k.material_count ? `${k.material_count} document${k.material_count === 1 ? "" : "s"} ready` : "Upload your first file";
      document.getElementById("bentoStudioMeta").textContent =
        `${k.summary_count ?? 0} summaries · ${k.flashcard_count ?? 0} cards`;
      document.getElementById("bentoQuizzesMeta").textContent =
        k.quiz_attempts_count ? `${k.quiz_attempts_count} attempt${k.quiz_attempts_count === 1 ? "" : "s"} · ${k.average_score}% avg` : "Start your first assessment";
      document.getElementById("bentoScheduleMeta").textContent =
        k.schedule_completion_percent > 0 ? `${Math.round(k.schedule_completion_percent)}% complete this week` : "Build your weekly plan";

      // Topics spotlight
      const topicsBox = document.getElementById("topicsSpotlight");
      const weak = data.weak_topics || [];
      const strong = data.strong_topics || [];
      if (!weak.length && !strong.length) {
        topicsBox.innerHTML = `<div class="inline-empty">
          <p>Take your first practice quiz to uncover strong topics and areas needing extra review.</p>
          <a href="/quizzes" class="btn btn-secondary btn-sm">Start Quiz</a>
        </div>`;
      } else {
        let html = "";
        if (weak.length) {
          html += `<div class="spotlight-label">Needs focus</div>`;
          html += `<div class="tag-row" style="margin-bottom:14px;">${weak
            .map(
              (t) => `<a href="/quizzes?topic=${encodeURIComponent(t.topic)}" class="badge badge-rose">${esc(t.topic)} · ${Math.round(t.average_score)}%</a>`
            )
            .join("")}</div>`;
        }
        if (strong.length) {
          html += `<div class="spotlight-label">Strong mastery</div>`;
          html += `<div class="tag-row">${strong
            .map((t) => `<span class="badge badge-mint">${esc(t.topic)} · ${Math.round(t.average_score)}%</span>`)
            .join("")}</div>`;
        }
        topicsBox.innerHTML = html;
      }

      // Next scheduled task
      const nextBox = document.getElementById("nextTaskCard");
      const nt = data.next_task;
      if (!nt) {
        nextBox.innerHTML = `<div class="inline-empty">
          <p>No active plan yet. Generate a seven-day schedule tailored to your materials and exam date.</p>
          <a href="/schedule" class="btn btn-secondary btn-sm">Create Schedule</a>
        </div>`;
      } else {
        nextBox.innerHTML = `
          <div class="next-task-box">
            <div style="display:flex; justify-content:space-between; gap:8px; margin-bottom:10px; flex-wrap:wrap;">
              <span class="badge ${statusBadgeClass(nt.priority)}">${esc(nt.priority)} priority</span>
              <span class="text-xs muted">${esc(nt.date_label)} · ${nt.duration_minutes} min</span>
            </div>
            <div style="font-weight:600; font-size:.96rem; margin-bottom:4px; color:var(--ink-strong);">${esc(nt.title)}</div>
            <div class="text-sm muted">${esc(nt.instructions || `Topic: ${nt.topic}`)}</div>
            <div style="margin-top:14px; display:flex; gap:8px; flex-wrap:wrap;">
              <a href="/${nt.activity_type === 'quiz' ? 'quizzes' : 'studio'}?topic=${encodeURIComponent(nt.topic || '')}" class="btn btn-primary btn-sm">Start Session</a>
              <a href="/schedule" class="btn btn-secondary btn-sm">View Full Week</a>
            </div>
          </div>`;
      }
    } catch (err) {
      toast(err.message, "error");
    }
  }

  loadOverview();
})();
