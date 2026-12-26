export function createCoach({
  api,
  button,
  esc,
  icon,
  link,
  modal,
  pretty,
  refresh,
  state,
  toast,
  today,
  editor,
  jump,
  taskForm,
  startToday,
}) {
  const $ = (q) => document.querySelector(q),
    dialog = $("#dialog");
  const b = (a, t, c = "outline", i = "", id = "") =>
    button("coach-" + a, i, t, c, id);
  const usage = () =>
    link("https://chatgpt.com/#settings/Usage", "Manage usage");
  const lab = {
    ask: ["Ask about my week", "What should I do first?"],
    lecture: ["Notes & flashcards", "Summarize a lecture and practise recall."],
    practice: ["Practice quiz", "Generate questions with worked answers."],
    mistakes: ["Mistake review", "Find the first wrong step in your attempt."],
    syllabus: ["Syllabus", "Extract deadlines, requirements and weights."],
    timetable: [
      "Other timetable",
      "Read a weekly schedule from another school.",
    ],
  };
  const displayMinutes = (n) =>
    n >= 60 ? `${Math.floor(n / 60)}h ${n % 60}m` : `${n} min`;
  const checkbox = (key, title, on, help = "", disabled = false) =>
    `<label class="coachOption"><input type="checkbox" id="c-${key}" ${on ? "checked" : ""} ${disabled ? "disabled" : ""}><span>${title}${help ? `<small>${help}</small>` : ""}</span></label>`;
  const badge = (ok, t) =>
    `<span class="coachTag ${ok ? "ready" : ""}">${esc(t)}</span>`;
  const active = () => state().ai?.active;
  let history = [],
    pending = null,
    courseDraft = "",
    pack,
    mode,
    lastResult,
    revision = 0;
  function reset() {
    history = [];
    courseDraft = "";
    pending = pack = lastResult = null;
    revision++;
  }
  function connect() {
    const s = state();
    modal(
      "Use your ChatGPT plan",
      `<div class="coachDialog">
 <p>Connect once to ask questions, turn notes into practice cards and review your week. No API key or extra software required for eligible accounts.</p>
 <div class="coachCallout"><strong>You decide what to share</strong><p>Review text before sending. Automatic checks stay off until you enable them. Your ChatGPT conversations stay private.</p></div>
 <p>Eligible requests use your ChatGPT plan or permitted credits. ${usage()}</p>
 ${b("authorize", "Continue with ChatGPT", "chatButton")}
 ${s.identity ? "" : button("login", "", "Sign in only", "outline", "chatgpt")}
 <small>This device has one shared local planner. Your schedule stays here when you sign out.</small></div>`,
    );
  }
  function welcome() {
    modal(
      "Your ChatGPT plan is connected",
      `<div class="coachDialog"><p>Eligible requests use your plan or available credits. You can review usage and limits in ChatGPT.</p>${usage()}<p>Automatic checks are off. Connect course updates and choose which features to turn on in Autopilot.</p>${b("got", "Got it", "primary")}</div>`,
    );
  }
  function setup() {
    const s = state(),
      connected = active();
    const steps = [
      [
        connected,
        "ChatGPT",
        connected ? "Plan connected" : "Optional AI access",
        connected ? "account" : "coach-connect",
      ],
      [
        !!s.term,
        "Timetable",
        s.term ? "Review classes" : "Upload your PDF",
        s.term ? "edit" : "import",
      ],
      [
        s.courseUpdates?.on,
        "Quercus",
        s.courseUpdates?.on
          ? "Course updates on"
          : s.canvas
            ? "Check permissions"
            : "Connect school",
        "settings",
      ],
      [
        s.coach.monitoring,
        "Autopilot",
        s.coach.monitoring ? "Review settings" : "Choose automation",
        "coach-config",
      ],
    ];
    return `<div class="coachSteps">${steps.map(([ok, title, caption, action], idx) => `<button type="button" data-act="${action}"><span class="${ok ? "ready" : ""}">${ok ? icon("check") : idx + 1}</span><span><b>${title}</b><small>${caption}</small></span></button>`).join("")}</div>`;
  }
  function intro() {
    if (
      localStorage.hideCoachIntro ||
      state().term ||
      Object.keys(state().tasks).length
    )
      return "";
    return `<section class="card starter"><div class="row between"><h3>Set up your week</h3>${button("coach-hide", "close", "", "square", "", "Hide setup")}</div>${setup()}</section>`;
  }
  function status() {
    const { ai, coach } = state();
    return `<section><div class="row wrap between"><b>Study assistant</b>${badge(active(), active() ? "Using ChatGPT plan" : "Local planner")}</div>
 <p>${ai.problem ? esc(ai.problem) : active() ? `${ai.model ? esc(ai.model) + " · " : ""}Automatic checks ${coach.monitoring ? "on" : "off"}. ${usage()}` : "Review study material with your own plan. Your calendar works offline."}</p>
 <div class="row wrap">${!active() || ai.problem ? b("connect", "Connect ChatGPT", "outline") : ""}${b("config", "Autopilot", "soft", "plan")}</div></section>`;
  }
  function dashboard() {
    const s = state();
    return `<div class="coachStack">
 <section class="card coachHero"><div class="row between wrap"><span class="coachEyebrow">${icon("plan")} ${esc(pretty(today(), { weekday: "long", month: "long", day: "numeric" }))}</span>${b("config", "Autopilot" + (s.coach.monitoring ? " on" : ""), "outline", "settings")}</div>
 <div id="coachToday" aria-live="polite"><h2>Your next step</h2><p>Checking this week’s study blocks…</p></div>
 ${s.coach.retimed && s.coach.settings.retime ? `<small>Plan adjusted ${esc(s.coach.retimed.replace("T", " "))}</small>` : ""}</section>
 ${!active() || !s.term || !s.courseUpdates?.on ? `<section class="card coachSection"><h3>Connect your tools</h3>${setup()}</section>` : ""}
 <section class="card coachSection"><div class="row wrap between"><h2>Study tools</h2>${badge(active(), active() ? "Using ChatGPT plan" : s.codex ? "Codex available" : "Preview locally")}</div>
 <div class="coachActions">${Object.entries(lab)
   .map(
     ([k, [t, sub]]) =>
       `<button type="button" data-act="coach-tool" data-id="${k}"><strong>${esc(t)} ${icon("right")}</strong><small>${esc(sub)}</small></button>`,
   )
   .join("")}</div>
 <div class="row between wrap">${b("library", "Saved decks", "outline", "list")}<span id="resumeDraft" ${lastResult ? "" : "hidden"}>${b("reopen", "Review last syllabus", "outline", "tasks")}</span>${active() ? usage() : b("connect", "Connect ChatGPT", "text")}</div></section>
 <section class="card coachSection"><div class="row between wrap"><h2>Progress this week</h2>${b("exam", "Exam plan", "soft", "calendar")}</div>
 <div id="coachStats"></div>
 <div class="row between wrap"><h3>Grade forecast</h3>${b("grades", "Edit grades", "outline", "edit")}</div><div id="coachGrades"></div></section></div>`;
  }
  function marksTable(g) {
    if (!g.courses.length)
      return "<p>Add your marks and assessment weights to see what you need next. Grades stay on this computer.</p>";
    const best = [...g.courses]
      .filter((r) => r.leverage > 0)
      .sort((a, b) => b.leverage - a.leverage)[0];
    return `<div class="coachNumbers">${[
      ["Projected GPA", g.projected],
      ["GPA goal", g.goal],
      ["At course targets", g.targets],
      ["Best possible", g.maximum],
    ]
      .map(
        ([name, v]) =>
          `<div><small>${name}</small><strong>${v.toFixed(2)}</strong></div>`,
      )
      .join("")}</div>
 ${g.maximum < g.goal ? '<p class="coachWarning">This goal exceeds the highest possible estimate. Check your weights.</p>' : ""}
 <div class="coachTable"><table><thead><tr><th>Course</th><th>Forecast</th><th>Target</th><th>Needed on rest</th><th>Outlook</th></tr></thead><tbody>${g.courses.map((r) => `<tr><th>${esc(r.course)}</th><td>${r.forecast}%</td><td>${r.target}%</td><td>${r.need == null ? "Graded" : r.need + "%"}</td><td>${badge(r.risk === "On track", r.risk)}</td></tr>`).join("")}</tbody></table></div>
 ${best ? `<p><b>${esc(best.course)}</b> has the most room for a weighted gain. Raising the remaining average by ${Math.min(10, 100 - best.expected).toFixed(1)} points would add ${((Math.min(10, 100 - best.expected) * best.gain) / 10).toFixed(1)} points to that course.</p>` : ""}
 <small>Scenario only · U of T scale, credit weighted. No official GPA or promotion decisions.</small>`;
  }
  async function hydrate() {
    const root = $("#coachToday");
    if (!root) return;
    let result;
    try {
      result = await api("coach");
    } catch {
      if (root.isConnected)
        root.innerHTML = `<p>Could not read this week. ${b("retry", "Try again", "text")}</p>`;
      return;
    }
    if (!root.isConnected) return;
    const s = state(),
      r = result,
      task = s.tasks[r.quick],
      estimate = r.picks.find((i) => i.id === r.quick);
    root.innerHTML = `<h2>${task ? esc(task.title) : "Choose a task for this week"}</h2>
 <p>${task ? `${esc(task.course)} · ${estimate.minutes ? displayMinutes(estimate.minutes) + " left" : "Estimate reached"} · ${esc(estimate.basis)}` : "Open the calendar and select a suggestion or add your own goal."}</p>
 ${r.gap ? `<p class="row">${icon("clock")} Open at ${r.gap.start} for ${r.gap.minutes} min</p>` : ""}
 <div class="row wrap">${task ? (s.focus.active ? b("jump", "Go to timer", "primary", "timer") : b("focus", "Start timer", "primary", "play", task.id)) + button("task", "tasks", "View task", "outline", task.id) : b("jump", "Pick a task", "primary", "tasks")}${b("askToday", "Ask about today", "soft", "plan")}</div>
 ${r.missing ? `<p class="coachWarning">${displayMinutes(r.missing)} still need a slot before deadlines. ${b("jump", "Review plan", "text")}</p>` : ""}
 ${
   r.picks.length > 1
     ? `<div class="coachNext">${r.picks
         .filter((x) => x.id !== r.quick && s.tasks[x.id])
         .slice(0, 3)
         .map(
           (x) =>
             `<button type="button" data-act="task" data-id="${esc(x.id)}">${esc(s.tasks[x.id].title)} ${x.risk ? " · Below target" : ""}<small>${displayMinutes(x.minutes)}</small></button>`,
         )
         .join("")}</div>`
     : ""
 }`;
    $("#coachStats").innerHTML = `<div class="coachNumbers">${[
      ["Today", displayMinutes(r.today)],
      ["This week", displayMinutes(r.week)],
      ["Last week", displayMinutes(r.previous)],
      ["Tasks done", r.done + " / " + r.total],
    ]
      .map(([n, v]) => `<div><small>${n}</small><strong>${v}</strong></div>`)
      .join("")}</div>
 <p>${r.peak == null ? "Start a focus timer to see your study habits." : `Most study time came from sessions starting around ${String(r.peak).padStart(2, "0")}:00. Median session · ${r.median} min.`}</p>`;
    $("#coachGrades").innerHTML = marksTable(r.grades);
  }
  function config() {
    const s = state(),
      c = s.coach,
      opts = c.settings,
      can = !!(
        active() &&
        !s.ai.problem &&
        s.courseUpdates?.on &&
        s.term &&
        s.courseUpdates.courseIds?.length
      );
    modal(
      "Autopilot",
      `<div class="coachDialog">
 <div class="row between wrap"><b>Course analysis</b>${badge(c.monitoring, c.monitoring ? "On" : "Off")}</div>
 ${checkbox("monitor", "Review Quercus updates with ChatGPT", c.monitoring, "Send short, cleaned excerpts and dates for matched classes over the next 14 days and recent announcements. Includes existing matches on first use. Never auto-cancel a class.", !can)}
 ${can ? `<label>Daily automatic request limit<input id="batchLimit" type="number" min="1" max="8" value="${opts.daily}"></label><small>Up to 8 sources per request. ${c.count} requests today. ${esc(c.last)} Only allow material you may share. ${usage()}</small>` : `<p>${active() && !s.ai.problem ? "Add your timetable and connect matching Canvas courses with course updates enabled." : "Connect your ChatGPT plan to enable automatic course analysis."}</p>${active() && !s.ai.problem ? button("settings", "settings", "Connections", "outline") : b("connect", "Connect ChatGPT", "outline")}`}
 <hr><b>Local schedule</b>
 ${checkbox("adaptive", "Use estimated effort", opts.adaptive, "Use previous focus sessions or task type for missing estimates. Prioritize exams and courses below target.")}
 ${checkbox("retime", "Adjust study blocks automatically", opts.retime, "Once you generate a plan, reschedule unfinished work this week. Fixed bookings, classes and past blocks stay put.")}
 <hr><b>Local reports · campus time</b>
 ${checkbox("morning", "Morning brief · 7 am", opts.morning)}
 ${checkbox("evening", "Evening review · 7 pm", opts.evening)}
 ${checkbox("weekly", "Weekly report · Sunday at 5 pm", opts.weekly)}
 ${checkbox("email", "Also email these reports to myself", opts.email, "Includes class codes, task names and weekly totals. " + (s.gmail || s.appleMail ? "" : "Connect Gmail or Apple Mail first."), !s.gmail && !s.appleMail)}
 <small>Keep the app running and the computer awake. Reports appear in Notifications.</small>
 <label>My study preferences<textarea id="studyPrefs" maxlength="500" rows="3" placeholder="Explain in Chinese. Use short examples.">${esc(opts.preferences)}</textarea></label><small>Stored locally. You can include these in a manual AI request.</small>
 ${b("save", "Save preferences", "primary", "check")}</div>`,
    );
  }
  async function save() {
    const opts = { ...state().coach.settings };
    for (const k of Object.keys(opts))
      if ($("#c-" + k)) opts[k] = $("#c-" + k).checked;
    opts.preferences = $("#studyPrefs").value;
    if ($("#batchLimit")) {
      if (!$("#batchLimit").value || !$("#batchLimit").reportValidity())
        return toast("Choose 1–8 automatic requests per day.");
      opts.daily = Number($("#batchLimit").value);
    }
    await api("coach/settings", opts);
    dialog.close();
    await refresh();
    toast("Autopilot preferences saved");
  }
  function gradeRow(row = {}) {
    return `<div class="coachGrade">${[
      ["course", "Course"],
      ["current", "Current %"],
      ["assessed", "Graded %"],
      ["expected", "Expected %"],
      ["target", "Target %"],
      ["credits", "Credits"],
    ]
      .map(
        ([k, t]) =>
          `<label>${t}<input name="${k}" required value="${esc(row[k] ?? (k === "credits" ? 1 : ""))}" ${k === "course" ? 'maxlength="100" list="coachCourses" placeholder="Course code"' : `type="number" min="${k === "credits" ? 0.01 : 0}" max="100" step="any"`}></label>`,
      )
      .join("")}${b("deleteRow", "Remove", "text", "close")}</div>`;
  }
  const courseList = () =>
    `<datalist id="coachCourses">${state()
      .courses.map((c) => `<option value="${esc(c.name)}"></option>`)
      .join("")}</datalist>`;
  async function grades() {
    const g = (await api("coach")).grades;
    modal(
      "Grade forecast",
      `<div class="coachDialog">${courseList()}<p>Enter your weighted average so far, the percentage of the course already graded, and your expected average on the rest. Credits weight your GPA.</p><label>Term GPA goal · U of T 4.0 scale<input id="coachGoal" required type="number" min="0" max="4" step=".01" value="${g.goal}"></label>
 <div id="marks">${g.courses.map(gradeRow).join("") || gradeRow()}</div>
 <div class="row wrap">${b("moreMarks", "Add course", "outline", "plus")}${b("forecast", "Calculate & save", "primary")}</div>
 <div id="gradeReport">${marksTable(g)}</div></div>`,
      true,
    );
  }
  async function calculate() {
    const inputs = [...dialog.querySelectorAll("input")];
    if (inputs.some((i) => !i.reportValidity())) return;
    const courses = Array.from(dialog.querySelectorAll(".coachGrade"), (r) =>
      Object.fromEntries(
        Array.from(r.querySelectorAll("input"), (i) => [
          i.name,
          i.type === "number" ? i.valueAsNumber : i.value.trim(),
        ]),
      ),
    );
    if (
      new Set(courses.map((c) => c.course.toLowerCase())).size !==
      courses.length
    )
      throw Error("Use each course code once.");
    const root = $("#gradeReport");
    const g = await api("coach/grades", {
      goal: $("#coachGoal").valueAsNumber,
      courses,
    });
    if (root.isConnected) {
      root.innerHTML = marksTable(g);
      root.scrollIntoView({ block: "nearest" });
    }
    await refresh();
  }
  function exam() {
    modal(
      "Exam plan",
      `<div class="coachDialog">${courseList()}<label>Course<input id="examCourse" maxlength="60" required list="coachCourses" placeholder="Course code"></label><label>Exam name<input id="examTitle" maxlength="120" required value="Final exam"></label>
 <label>Exam date<input id="examDay" type="date" min="${today()}" required></label>
 <div class="coachPair"><label>Start preparing<select id="examDays">${[7, 14, 30].map((n) => `<option value="${n}">${n} days before</option>`).join("")}</select></label><label>Minutes per task<input type="number" required min="15" max="180" value="45" id="examMinutes"></label></div>
 ${b("previewExam", "Preview review tasks", "primary", "calendar")}<div id="examResult" aria-live="polite"></div></div>`,
    );
  }
  let examPreview;
  async function prepare(apply) {
    if ([...dialog.querySelectorAll("input")].some((i) => !i.reportValidity()))
      return;
    const data = {
      course: $("#examCourse").value,
      title: $("#examTitle").value,
      day: $("#examDay").value,
      days: Number($("#examDays").value),
      minutes: Number($("#examMinutes").value),
    };
    const key = JSON.stringify(data),
      root = $("#examResult");
    if (apply && key !== examPreview)
      throw Error("Preview the changed plan first.");
    const results = await api("coach/exam", { ...data, apply });
    if (apply) {
      dialog.close();
      await refresh();
      return toast("Review tasks saved. Generate each week’s plan when ready.");
    }
    examPreview = key;
    root.innerHTML =
      results
        .map(
          (x) =>
            `<p>${esc(pretty(x.day))} · ${esc(x.title)} ${x.exists ? "(saved)" : ""}</p>`,
        )
        .join("") + b("applyExam", "Add review tasks", "primary", "plus");
    root.scrollIntoView({ block: "nearest" });
  }
  function tool(id, text = "") {
    mode = id;
    pending = null;
    modal(
      lab[id][0],
      `<div class="coachDialog" id="coachTool">
 ${id === "ask" && history.length ? history.map((item) => `<div class="coachMsg ${item.role}"><b>${item.role === "user" ? "You" : "Study assistant"}</b><p>${esc(item.text)}</p></div>`).join("") + b("forget", "Clear chat", "text") : ""}
 <p>${esc(lab[id][1])} ${id === "ask" ? "This chat keeps the last three exchanges in this tab." : "Paste an excerpt or select a text-based PDF."}</p>
 ${id !== "ask" ? '<label>Read PDF locally<input type="file" accept="application/pdf,.pdf" id="coachFile"></label><small id="readStatus">Up to 6 MB · review the extracted text below.</small>' : ""}
 <label>${id === "ask" ? "Your question" : "Material"}<textarea id="coachText" rows="${id === "ask" ? 3 : 7}" maxlength="16000" placeholder="${id === "ask" ? "I have an hour. What can I finish today?" : "Paste text you have permission to share."}">${esc(text)}</textarea></label>
 ${id === "ask" ? checkbox("context", "Include my week", true, "Up to 20 task names and due dates, class and booking times.") : ""}
 ${state().coach.settings.preferences ? checkbox("preferences", "Include my saved study preferences", false) : ""}
 <small>Check for personal details before sharing. ${active() ? "Using ChatGPT plan · " + usage() : state().codex ? "Using your local Codex login." : "You can copy the request without connecting an account."}</small>
 ${b("preview", "Preview request", "primary", "plan")}<div id="coachReview" aria-live="polite"></div></div>`,
    );
    const root = $("#coachTool");
    root.oninput = () => {
      pending = null;
      $("#coachReview").innerHTML = "";
    };
    if ($("#coachFile"))
      $("#coachFile").onchange = async (e) => {
        const file = e.target.files[0];
        if (!file) return;
        try {
          const result = await api("brief/pdf", file);
          if (!root.isConnected) return;
          pending = null;
          $("#coachReview").innerHTML = "";
          $("#coachText").value = result.text.slice(0, 16000);
          $("#readStatus").textContent =
            result.clipped || result.text.length > 16000
              ? "Showing the first part only. Paste another section if needed."
              : "Text ready. Check dates and remove private details.";
        } catch (e) {
          toast(e.message);
        }
      };
  }
  async function preview() {
    const data = {
      mode,
      text: $("#coachText").value,
      preferences: !!$("#c-preferences")?.checked,
      context: !!$("#c-context")?.checked,
      history: mode === "ask" ? history : [],
      via: active() ? "chatgpt" : "codex",
    };
    const root = $("#coachReview");
    const result = await api("coach/help", data);
    if (
      !root.isConnected ||
      data.text !== $("#coachText").value ||
      data.preferences !== !!$("#c-preferences")?.checked ||
      data.context !== !!$("#c-context")?.checked
    )
      return;
    pending = { ...data, review: result.review, send: true };
    root.innerHTML = `<strong>Review before sending</strong><pre class="briefPrompt">${esc(result.prompt)}</pre>
 <div class="row wrap">${active() || state().codex ? b("send", active() ? "Send to ChatGPT" : "Send to Codex", "primary", "plan") : b("connect", "Connect ChatGPT", "outline")}${b("copy", "Copy request", "outline")}</div><p role="status"></p>`;
    root.scrollIntoView({ block: "nearest" });
  }
  async function send() {
    const data = pending,
      root = $("#coachReview"),
      ticket = ++revision;
    if (!data) return;
    if (data.text !== $("#coachText").value) return preview();
    root.querySelector("p").textContent = "Preparing your answer…";
    let result;
    try {
      result = await api("coach/help", data);
    } finally {
      if (root.querySelector("p")) root.querySelector("p").textContent = "";
    }
    if (
      revision !== ticket ||
      pending !== data ||
      !root.isConnected ||
      !dialog.open
    )
      return;
    if (mode === "ask") {
      history = [
        ...history,
        { role: "user", text: data.text.slice(0, 3000) },
        { role: "assistant", text: result.summary.slice(0, 3000) },
      ].slice(-6);
      tool("ask");
      $("#coachText").scrollIntoView({ block: "nearest" });
      return;
    }
    if (mode === "timetable") {
      return editor({
        ...result,
        warnings: [
          "AI draft. Verify every date, section and meeting against the original.",
        ],
      });
    }
    if (mode === "syllabus") {
      lastResult = result;
      courseDraft = "";
      if ($("#resumeDraft")) $("#resumeDraft").hidden = false;
      return syllabusReview();
    }
    pack = { ...result, name: lab[mode][0], marked: [] };
    showDeck();
  }
  function syllabusReview() {
    const result = lastResult;
    if (!result) return tool("syllabus");
    modal(
      "Review syllabus",
      `<div class="coachDialog">${courseList()}<p class="coachAnswer">${esc(result.summary)}</p><small>Check dates and weights against the original. Choose a task to review. Return to this list from Study tools.</small><label>Course<input id="draftCourse" value="${esc(courseDraft)}" maxlength="60" list="coachCourses" placeholder="Course code"></label>${!result.events.length ? "<p>No verifiable assessments found. Try including the grading table and dates.</p>" : ""}${result.events.map((item, i) => `<div class="coachCallout"><b>${esc(item.name)}</b><p>${esc(item.due || "Verify date")} ${item.weight != null ? " · " + item.weight + "%" : ""}</p><q>${esc(item.quote)}</q>${b("event", "Review task", "text", "plus", i)}</div>`).join("")}</div>`,
    );
    $("#draftCourse").oninput = (e) => {
      courseDraft = e.target.value;
    };
  }
  async function library() {
    const decks = await api("coach/decks");
    modal(
      "Saved decks",
      `<div class="coachDialog"><p>Saved on this device. Open a deck to check your answers.</p>
 ${
   Object.entries(decks)
     .reverse()
     .map(
       ([key, x]) =>
         `<div class="row between wrap"><strong>${esc(x.name)}</strong>${b("deck", `${x.marked.length} / ${x.cards.length} learned`, "soft", "right", key)}</div>`,
     )
     .join("") || b("tool", "Create flashcards", "primary", "plan", "lecture")
 }</div>`,
    );
  }
  function showDeck() {
    const name = $("#deckName")?.value;
    if (name && pack && !pack.key) pack.name = name;
    modal(
      pack.key ? pack.name : "Review your study set",
      `<div class="coachDialog"><p class="coachAnswer">${esc(pack.summary)}</p>
 ${pack.key ? "" : `<label>Deck name<input id="deckName" maxlength="80" value="${esc(pack.name)}"></label>`}
 <div class="row wrap">${pack.key ? b("library", "All decks", "outline", "left") : b("store", "Save on this device", "primary", "check")}${pack.key ? b("drop", "Remove deck", "text", "trash") : ""}${badge(true, pack.marked.length + " / " + pack.cards.length + " learned")}</div>
 <small>Try to recall the answer before opening each card. Check AI suggestions against your material.</small>
 ${pack.cards.map((c, i) => `<details class="coachCard" id="recall${i}"><summary>${pack.marked.includes(i) ? "✓ " : ""}${esc(c.front)}</summary><p class="coachAnswer">${esc(c.back)}</p>${b("mark", pack.marked.includes(i) ? "Review again" : "Got it", "soft", "check", i)}</details>`).join("")}</div>`,
    );
  }
  function highlights(n) {
    if (n.stale || n.review) return "";
    const notes = state().coach.notes[n.id] || [];
    return !notes.length
      ? ""
      : `<div class="coachCallout"><b>AI suggestions · verify first</b>${notes.map((r, i) => `<p>${esc(r.detail)}</p><q>${esc(r.quote)}</q>${["prepare", "reading", "bring"].includes(r.field) ? b("pick", "Review as task", "text", "plus", n.id + "|" + i) : ""}`).join("")}</div>`;
  }
  function draft(title, course, due, weight) {
    taskForm();
    const f = $("#taskForm").elements;
    f.title.value = title.slice(0, 200);
    f.weight.value = weight ?? "";
    if (weight != null) f.weight.closest("details").open = true;
    f.course.value = course.slice(0, 60);
    $("#book").checked = false;
    $("#book").dispatchEvent(new Event("change", { bubbles: true }));
    if (due) {
      f.due.value = due + "T23:59";
      toast(
        "Check the date and change the suggested 11:59 pm deadline before saving.",
      );
    }
  }
  async function act(a, id, node) {
    switch (a) {
      case "connect":
        return connect();
      case "authorize":
        sessionStorage.aiLogin = "1";
        return location.assign((await api("login/chatgpt?plan=true", {})).url);
      case "got":
        await api("coach/welcome", {});
        dialog.close();
        return refresh();
      case "config":
        return config();
      case "save":
        return save();
      case "hide":
        localStorage.hideCoachIntro = "1";
        return refresh();
      case "retry":
        return hydrate();
      case "jump":
        return jump();
      case "grades":
        return grades();
      case "moreMarks":
        return $("#marks").insertAdjacentHTML("beforeend", gradeRow());
      case "deleteRow":
        return node.closest(".coachGrade").remove();
      case "forecast":
        return calculate();
      case "exam":
        return exam();
      case "previewExam":
        return prepare(false);
      case "applyExam":
        return prepare(true);
      case "reopen":
        return syllabusReview();
      case "focus":
        return startToday(id);
      case "askToday":
        return tool(
          "ask",
          "What should I do first today? Fit a short study session around my classes and deadlines.",
        );
      case "tool":
        return tool(id);
      case "forget":
        history = [];
        return tool("ask");
      case "preview":
        return preview();
      case "send":
        return send();
      case "copy":
        await navigator.clipboard.writeText($("#coachReview pre").textContent);
        return toast("Request copied");
      case "event": {
        const item = lastResult.events[Number(id)];
        courseDraft = $("#draftCourse").value;
        return draft(item.name, $("#draftCourse").value, item.due, item.weight);
      }
      case "pick": {
        const [key, i] = id.split("|"),
          n = state().courseUpdates?.markers.find(
            (n) => n.id === key && !n.stale && !n.review,
          );
        const tip = state().coach.notes[key]?.[Number(i)];
        if (!n || !tip) throw Error("Notice changed. Check the original.");
        return draft(tip.detail, n.course);
      }
      case "store": {
        if (!$("#deckName").value.trim()) return toast("Choose a deck name.");
        pack.name = $("#deckName").value.trim();
        const key = await api("coach/decks", {
          summary: pack.summary,
          cards: pack.cards,
          name: pack.name,
        });
        if (pack.marked.length)
          await api("coach/decks/" + key, { marked: pack.marked });
        pack.key = key;
        showDeck();
        return toast("Saved to this device");
      }
      case "mark": {
        const i = Number(id);
        const marked = pack.marked.includes(i)
          ? pack.marked.filter((n) => n !== i)
          : [...pack.marked, i];
        if (pack.key) await api("coach/decks/" + pack.key, { marked });
        pack.marked = marked;
        showDeck();
        $("#recall" + i)?.scrollIntoView({ block: "nearest" });
        return;
      }
      case "library":
        return library();
      case "drop":
        if (confirm("Remove this deck and its progress?")) {
          await api("coach/decks/" + pack.key, { delete: true });
          return library();
        }
        return;
      case "deck": {
        const all = await api("coach/decks");
        if (!all[id]) return library();
        pack = { ...all[id], key: id };
        return showDeck();
      }
    }
  }
  return {
    act,
    connect,
    reset,
    config,
    welcome,
    intro,
    status,
    dashboard,
    hydrate,
    highlights,
  };
}
