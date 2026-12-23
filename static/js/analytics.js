/* Performance Analytics Dashboard — Chart.js visualizations harmonized to pastel SaaS palette */
(function () {
  const { esc, toast, get, formatDate, statusBadgeClass } = CadenceAPI;

  const charts = {};

  function destroyChart(key) {
    if (charts[key]) {
      charts[key].destroy();
      charts[key] = null;
    }
  }

  function showChartEmpty(canvasId, message) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || !canvas.parentElement) return;
    canvas.parentElement.innerHTML = `<div class="empty-state" style="height:100%; display:flex; flex-direction:column; align-items:center; justify-content:center; padding:18px;">
      <p style="margin:0;">${esc(message)}</p>
    </div>`;
  }

  async function loadAnalytics() {
    try {
      const data = await get("/api/analytics/overview");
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

        // 1. Score Trend Line Chart
        const trend = c.score_trend || [];
        if (!trend.length) {
          showChartEmpty("scoreTrendChart", "Complete a quiz to plot your score trajectory.");
        } else {
          destroyChart("trend");
          charts.trend = new Chart(document.getElementById("scoreTrendChart"), {
            type: "line",
            data: {
              labels: trend.map((p) => p.label),
              datasets: [
                {
                  label: "Score (%)",
                  data: trend.map((p) => p.score_percent),
                  borderColor: "#111315",
                  backgroundColor: "rgba(186, 233, 248, 0.42)",
                  fill: true,
                  tension: 0.36,
                  borderWidth: 2.2,
                  pointRadius: 4,
                  pointBackgroundColor: "#111315",
                },
              ],
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              plugins: { legend: { display: false } },
              scales: {
                y: { min: 0, max: 100, grid: { color: "rgba(17,19,21,0.06)" } },
                x: { grid: { display: false } },
              },
            },
          });
        }

        // 2. Topic Mastery Horizontal Bar
        const mastery = c.topic_mastery || [];
        if (!mastery.length) {
          showChartEmpty("topicMasteryChart", "Topic mastery appears after grading your first quiz.");
        } else {
          destroyChart("mastery");
          charts.mastery = new Chart(document.getElementById("topicMasteryChart"), {
            type: "bar",
            data: {
              labels: mastery.map((m) => m.topic),
              datasets: [
                {
                  label: "Average (%)",
                  data: mastery.map((m) => m.average_score),
                  backgroundColor: mastery.map((m) =>
                    m.status === "strong" ? "#9bd6b8" : m.status === "weak" ? "#eab0b8" : "#f5cdb4"
                  ),
                  borderColor: mastery.map((m) =>
                    m.status === "strong" ? "#46a076" : m.status === "weak" ? "#c96271" : "#df8d60"
                  ),
                  borderWidth: 1,
                  borderRadius: 8,
                },
              ],
            },
            options: {
              indexAxis: "y",
              responsive: true,
              maintainAspectRatio: false,
              plugins: { legend: { display: false } },
              scales: {
                x: { min: 0, max: 100, grid: { color: "rgba(17,19,21,0.06)" } },
                y: { grid: { display: false } },
              },
            },
          });
        }

        // 3. Question Format Accuracy
        const fmts = c.question_type_breakdown || [];
        const hasFmtData = fmts.some((f) => f.count > 0);
        if (!hasFmtData) {
          showChartEmpty("formatAccuracyChart", "Answer MCQ, True/False, or Short Answer items to compare accuracy.");
        } else {
          destroyChart("format");
          charts.format = new Chart(document.getElementById("formatAccuracyChart"), {
            type: "bar",
            data: {
              labels: fmts.map((f) => f.label),
              datasets: [
                {
                  label: "Accuracy (%)",
                  data: fmts.map((f) => f.accuracy),
                  backgroundColor: ["#bfe5f5", "#f7d7c4", "#cde8d9"],
                  borderColor: ["#5daed0", "#df8d60", "#46a076"],
                  borderWidth: 1,
                  borderRadius: 10,
                },
              ],
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              plugins: { legend: { display: false } },
              scales: {
                y: { min: 0, max: 100, grid: { color: "rgba(17,19,21,0.06)" } },
                x: { grid: { display: false } },
              },
            },
          });
        }

        // 4. Weekly Activity
        const weekly = c.weekly_activity || [];
        destroyChart("weekly");
        charts.weekly = new Chart(document.getElementById("weeklyActivityChart"), {
          type: "bar",
          data: {
            labels: weekly.map((w) => w.label),
            datasets: [
              {
                label: "Quizzes Completed",
                data: weekly.map((w) => w.quizzes),
                backgroundColor: "#bfe5f5",
                borderRadius: 6,
              },
              {
                label: "Schedule Tasks Done",
                data: weekly.map((w) => w.tasks_done),
                backgroundColor: "#f6d7c4",
                borderRadius: 6,
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
              y: { beginAtZero: true, ticks: { stepSize: 1 }, grid: { color: "rgba(17,19,21,0.06)" } },
              x: { grid: { display: false } },
            },
          },
        });

        // 5. Flashcard Mastery Doughnut
        const fs = c.flashcard_status || { new: 0, review: 0, mastered: 0 };
        if (fs.new + fs.review + fs.mastered === 0) {
          showChartEmpty("flashcardStatusChart", "Generate flashcards in Studio to track mastery.");
        } else {
          destroyChart("fcStatus");
          charts.fcStatus = new Chart(document.getElementById("flashcardStatusChart"), {
            type: "doughnut",
            data: {
              labels: ["New", "Needs Review", "Mastered"],
              datasets: [
                {
                  data: [fs.new, fs.review, fs.mastered],
                  backgroundColor: ["#d6eef8", "#f6d6c3", "#a8dcbf"],
                  borderColor: "#ffffff",
                  borderWidth: 2,
                },
              ],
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

      // Topic Table
      const topicWrap = document.getElementById("topicTableWrap");
      const masteryList = c.topic_mastery || [];
      if (!masteryList.length) {
        topicWrap.innerHTML = `<p class="text-sm muted">No topic scores recorded yet.</p>`;
      } else {
        topicWrap.innerHTML = `
          <table class="data-table">
            <thead><tr><th>Topic</th><th>Avg Score</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              ${masteryList
                .map(
                  (m) => `
                  <tr>
                    <td style="color:var(--ink-strong); font-weight:500;">${esc(m.topic)}</td>
                    <td>${Math.round(m.average_score)}%</td>
                    <td><span class="badge ${statusBadgeClass(m.status)}">${esc(m.status)}</span></td>
                    <td><a href="/quizzes?topic=${encodeURIComponent(m.topic)}" class="text-xs" style="font-weight:500; color:var(--ink-strong);">Practice →</a></td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>`;
      }

      // Quiz History Table
      const histWrap = document.getElementById("analyticsHistoryWrap");
      const attempts = data.recent_attempts || [];
      if (!attempts.length) {
        histWrap.innerHTML = `<p class="text-sm muted">No quiz attempts recorded yet.</p>`;
      } else {
        histWrap.innerHTML = `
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
    } catch (err) {
      toast(err.message, "error");
    }
  }

  loadAnalytics();
})();
