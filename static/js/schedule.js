/* Adaptive 7-Day Study Schedule Module */
(function () {
  const { esc, toast, setBusy, get, post, patch, statusBadgeClass } = CadenceAPI;

  let currentSchedule = null;

  const form = document.getElementById("scheduleGenForm");
  const examInput = document.getElementById("examDateInput");
  const minutesInput = document.getElementById("dailyMinutesInput");
  const genBtn = document.getElementById("scheduleGenBtn");
  const banner = document.getElementById("adaptationBanner");
  const bannerBtn = document.getElementById("bannerAdaptBtn");
  const summaryCard = document.getElementById("scheduleSummaryCard");
  const gridWrap = document.getElementById("scheduleGridWrap");

  function activityHref(task) {
    const topic = encodeURIComponent(task.topic || "");
    if (task.activity_type === "quiz") return `/quizzes?topic=${topic}`;
    if (task.activity_type === "flashcards") return `/studio?tab=flashcards&topic=${topic}`;
    if (task.activity_type === "summary") return `/studio?tab=summaries&topic=${topic}`;
    return `/materials`;
  }

  function renderSchedule(schedule) {
    currentSchedule = schedule;
    if (!schedule) {
      summaryCard.hidden = true;
      banner.hidden = true;
      gridWrap.innerHTML = `<div class="empty-state">
        <h4>No 7-day study schedule yet</h4>
        <p>Set your daily study minutes and an optional exam date above to generate an adaptive plan grounded in your materials and quiz performance.</p>
      </div>`;
      return;
    }

    if (schedule.exam_date) examInput.value = schedule.exam_date;
    if (schedule.daily_minutes) minutesInput.value = schedule.daily_minutes;

    banner.hidden = !schedule.needs_adaptation;
    summaryCard.hidden = false;

    const stats = schedule.stats || {};
    document.getElementById("schedTitle").textContent = schedule.title || "7-Day Adaptive Study Plan";
    document.getElementById("schedRationale").textContent = schedule.rationale || "";
    document.getElementById("schedVersionBadge").textContent = `Plan v${schedule.version || 1} · ${schedule.llm_provider || "adaptive"}`;
    document.getElementById("schedProgressBadge").textContent = `${stats.completion_percent || 0}% complete (${stats.completed_tasks || 0}/${stats.total_tasks || 0})`;
    document.getElementById("schedProgressBar").style.width = `${stats.completion_percent || 0}%`;

    const examBadge = document.getElementById("schedExamBadge");
    if (schedule.exam_date && stats.days_until_exam !== null && stats.days_until_exam !== undefined) {
      examBadge.hidden = false;
      examBadge.textContent = `${stats.days_until_exam}d until exam (${schedule.exam_date})`;
    } else {
      examBadge.hidden = true;
    }

    const focusTags = document.getElementById("schedFocusTags");
    focusTags.innerHTML = (schedule.focus_topics || [])
      .map((t) => `<span class="badge badge-sky">Focus: ${esc(t)}</span>`)
      .join("");

    const days = schedule.days || [];
    gridWrap.innerHTML = `<div class="schedule-grid">${days
      .map(
        (d) => `
        <article class="day-card">
          <div class="day-card-head">
            <div>
              <div class="text-xs muted">Day ${d.day_number} · ${esc(d.date_label)}</div>
              <h4 style="font-size:.98rem; margin-top:2px;">${esc(d.theme)}</h4>
            </div>
            <span class="badge">${d.total_minutes || 0}m</span>
          </div>
          <div style="display:flex; flex-direction:column; gap:8px;">
            ${(d.tasks || [])
              .map(
                (t) => `
                <div class="task-row ${t.completed ? "done" : ""}">
                  <input type="checkbox" ${t.completed ? "checked" : ""} data-task-toggle="${esc(t.id)}" aria-label="Mark ${esc(t.title)} complete" />
                  <div style="min-width:0; flex:1;">
                    <div class="task-title">${esc(t.title)}</div>
                    ${t.instructions ? `<div class="task-desc">${esc(t.instructions)}</div>` : ""}
                    <div style="display:flex; gap:5px; flex-wrap:wrap; align-items:center;">
                      <span class="badge ${statusBadgeClass(t.priority)}">${esc(t.priority)}</span>
                      <span class="badge">${esc(t.activity_type)}</span>
                      <span class="text-xs muted">${t.duration_minutes}m</span>
                      <a href="${esc(activityHref(t))}" class="text-xs" style="margin-left:auto; color:var(--ink-strong); font-weight:500;">Open →</a>
                    </div>
                  </div>
                </div>`
              )
              .join("")}
          </div>
        </article>`
      )
      .join("")}</div>`;

    gridWrap.querySelectorAll("[data-task-toggle]").forEach((cb) => {
      cb.addEventListener("change", async () => {
        if (!currentSchedule) return;
        try {
          const res = await patch(
            `/api/schedule/${encodeURIComponent(currentSchedule.id)}/tasks/${encodeURIComponent(cb.dataset.taskToggle)}`,
            { completed: cb.checked }
          );
          renderSchedule(res.schedule);
        } catch (err) {
          cb.checked = !cb.checked;
          toast(err.message, "error");
        }
      });
    });
  }

  async function generatePlan(triggerBtn) {
    setBusy(triggerBtn, true, "Adapting plan...");
    try {
      const res = await post("/api/schedule/generate", {
        exam_date: examInput.value || null,
        daily_minutes: Number(minutesInput.value || 90),
      });
      renderSchedule(res.schedule);
      toast(`7-day schedule v${res.schedule.version} ready.`, "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(triggerBtn, false);
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    generatePlan(genBtn);
  });
  bannerBtn.addEventListener("click", () => generatePlan(bannerBtn));

  async function init() {
    try {
      const res = await get("/api/schedule");
      renderSchedule(res.schedule);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  init();
})();
