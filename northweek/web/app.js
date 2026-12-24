import { icon } from "./icons.js";
const $ = (s) => document.querySelector(s),
  dialog = $("#dialog");
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (ch) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        ch
      ],
  );
const days = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split(
  " ",
);
const pad = (n) => String(n).padStart(2, "0");
const iso = (d) => d.toISOString().slice(0, 10);
const plus = (s, n) => iso(new Date(Date.parse(s) + n * 86400000));
const index = (s) => (new Date(s).getUTCDay() + 6) % 7;
const monday = (s) => plus(s, -index(s));
const pretty = (d, opt = { month: "short", day: "numeric" }) =>
  new Date(d).toLocaleDateString("en-US", { ...opt, timeZone: "UTC" });
const minutes = (t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3));
const hour = (n) =>
  n === 24 ? "12 AM" : (n % 12 || 12) + (n < 12 ? " AM" : " PM");
const button = (
  action,
  ico = "",
  title = "",
  cls = "",
  id = "",
  label = title,
) =>
  `<button type="button" class="${cls}" data-act="${action}" data-id="${esc(id)}" aria-label="${esc(label)}" title="${esc(label)}">${ico ? icon(ico) : ""}${title}</button>`;
const link = (url, title) =>
  `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${title} ${icon("external")}</a>`;
let s,
  view = "calendar",
  mode = matchMedia("(max-width: 620px)").matches ? "agenda" : "week",
  filter = "Open",
  search = "",
  selected,
  today,
  now,
  preview = false,
  live,
  draft,
  toastId,
  plan = null;
function local(stamp = Date.now() / 1000) {
  const p = Object.fromEntries(
    new Intl.DateTimeFormat("en-CA", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      timeZone: s.zone,
      hourCycle: "h23",
    })
      .formatToParts(stamp * 1000)
      .map((v) => [v.type, v.value]),
  );
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;
}
function toast(msg) {
  (dialog.open ? dialog : document.body).append($("#toast"));
  clearTimeout(toastId);
  $("#toast").textContent = msg;
  $("#toast").classList.add("show");
  toastId = setTimeout(() => $("#toast").classList.remove("show"), 4800);
}
async function api(path, body, raw = false) {
  const opts = { headers: { "X-Northweek": "1" } };
  if (body !== undefined) {
    opts.method = "POST";
    opts.body = body instanceof Blob ? body : JSON.stringify(body);
    opts.headers["Content-Type"] =
      body instanceof Blob ? "application/octet-stream" : "application/json";
  }
  const res = await fetch("/api/" + path, opts);
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw Error(
      typeof err.detail === "string"
        ? err.detail
        : res.status === 413
          ? "Use a file smaller than 6 MB."
          : "Check all fields and dates, then try again.",
    );
  }
  return raw ? res.blob() : res.json();
}
function clock() {
  now = local();
  today = now.slice(0, 10);
}
function sample() {
  const start = monday(today);
  const meetings = [
    [0, "09:00", "10:30", 0, "LEC 01", "BA 210"],
    [0, "11:00", "12:00", 1, "TUT 02", "SF 103"],
    [0, "14:00", "16:00", 2, "LAB 01", "MC 252"],
    [1, "10:00", "11:30", 3, "LEC 03", "MS 210"],
    [1, "13:00", "14:00", 4, "SEM 01", "WB 115"],
    [1, "15:00", "16:00", 1, "LEC 01", "BA 210"],
    [2, "09:00", "10:30", 0, "LEC 01", "BA 210"],
    [2, "11:00", "12:30", 2, "LEC 02", "GB 303"],
    [2, "14:00", "15:30", 3, "PRA 02", "SF 119"],
    [3, "10:00", "11:30", 3, "LEC 03", "MS 210"],
    [3, "12:00", "13:00", 4, "SEM 01", "WB 115"],
    [3, "15:00", "16:00", 1, "LEC 01", "BA 210"],
    [4, "09:00", "10:30", 0, "LEC 01", "BA 210"],
    [4, "12:00", "14:00", 2, "LAB 01", "MC 252"],
    [5, "11:00", "12:30", 5, "Study group", "Library"],
  ];
  const codes = ["CSC108", "MAT135", "PHY131", "ECO101", "ENG140", "Review"];
  const tasks = {};
  [
    ["Problem set 4", 1, 0],
    ["Lab report", 2, 1],
    ["Python exercises", 0, 2],
    ["Read chapter 6", 3, 3],
    ["Essay outline", 4, 4],
  ].forEach(([title, c, d], i) => {
    tasks[i] = {
      id: String(i),
      title,
      course: codes[c],
      due: Math.floor(Date.parse(plus(today, d) + "T23:00:00Z") / 1000),
      done: false,
      source: "Sample",
    };
  });
  return {
    ...live,
    tasks,
    term: {
      name: "Sample timetable",
      start: plus(start, -28),
      end: plus(start, 84),
      skip: [],
      meetings: meetings.map(([day, start, end, c, section, room]) => ({
        day,
        start,
        end,
        code: codes[c],
        section,
        room,
        repeat: 1,
      })),
    },
  };
}
function leave() {
  if (preview) {
    preview = false;
    s = live;
    selected = today;
    render();
  }
}
async function refresh(force = true) {
  const data = await api("state");
  const changed =
    !live || data.revision !== live.revision || data.syncing !== live.syncing;
  live = data;
  if (!s) {
    s = live;
    clock();
    selected =
      s.term && (today < s.term.start || today > s.term.end)
        ? s.term.start
        : today;
    preview =
      !s.term &&
      !Object.keys(s.tasks).length &&
      !s.canvas &&
      !s.feed &&
      !sessionStorage.empty;
  }
  if (preview) {
    if (data.term || Object.keys(data.tasks).length || data.canvas || data.feed)
      preview = false;
    else if (s === live || !s.term) s = sample();
  }
  if (!preview) s = live;
  else s = { ...live, term: s.term, tasks: s.tasks };
  const prev = now;
  clock();
  if (prev && prev.slice(0, 10) !== today && selected === prev.slice(0, 10))
    selected = today;
  if (force || changed || prev !== now) {
    if (document.activeElement?.id !== "search" || force) render();
    notify();
  }
}
function notify() {
  if (
    !("Notification" in window) ||
    Notification.permission !== "granted" ||
    !localStorage.desktop
  )
    return;
  const items = live.alerts.filter(
    (a) => !a.read && a.at > Number(localStorage.desktop),
  );
  if (items.length) {
    const a = items[0];
    try {
      new Notification(
        items.length > 1 ? items.length + " study alerts" : a.kind,
        { body: a.course + " · " + a.title, tag: "northweek" },
      );
      localStorage.desktop = String(a.at);
    } catch {}
  }
}
// A semester of past feed items should not hide the next deadline.
function tasks() {
  const stamp = Date.now() / 1000;
  const priority = (t) =>
    !t.due ? [2, 0] : t.due < stamp ? [1, -t.due] : [0, t.due];
  return Object.values(s.tasks).sort((a, b) => {
    const x = priority(a),
      y = priority(b);
    return x[0] - y[0] || x[1] - y[1];
  });
}
const dueDay = (t) => (t.due ? local(t.due).slice(0, 10) : "");
const open = () => tasks().filter((t) => !t.done);
function hue(code) {
  let n = [...new Set((s.term?.meetings || []).map((m) => m.code))].indexOf(
    code,
  );
  if (n < 0) n = Array.from(code).reduce((a, c) => a + c.charCodeAt(0), 0);
  return "c" + (n % 7);
}
function classes(d) {
  const t = s.term;
  if (!t || d < t.start || d > t.end || t.skip.includes(d)) return [];
  const week =
    (Date.parse(monday(d)) - Date.parse(monday(t.start))) / 604800000;
  return t.meetings
    .map((m, i) => ({ ...m, i }))
    .filter(
      (m) =>
        m.day === index(d) && (m.repeat === 1 || m.repeat === 2 + (week % 2)),
    )
    .sort((a, b) => a.start.localeCompare(b.start));
}
function render() {
  const count = s.alerts.filter((a) => !a.read).length;
  $("#nav").innerHTML = [
    ["calendar", "Calendar"],
    ["tasks", "Tasks"],
    ["plan", "Study plan"],
  ]
    .map(([v, title]) => button(v, v, title, view === v ? "active" : ""))
    .join("");
  $("#tools").innerHTML =
    button(
      "sync",
      "sync",
      "",
      "square " + (s.syncing ? "spin" : ""),
      "",
      "Sync now",
    ) +
    button(
      "alerts",
      "bell",
      "",
      "square " + (count ? "unread" : ""),
      "",
      "Notifications",
    ) +
    button("settings", "settings", "", "square", "", "Settings");
  $("#banner").innerHTML =
    `${preview ? '<div class="demo">Sample week · Changes here are temporary. ' + button("blank", "", "Start empty", "text") + button("import", "", "Import my timetable", "text") + "</div>" : ""}${[
      s.error,
      s.mailError,
    ]
      .filter(Boolean)
      .map((e) => '<div class="error">' + esc(e) + "</div>")
      .join("")}`;
  const start = monday(selected),
    end = plus(start, 6),
    month = (d) => pretty(d, { month: "long" });
  const title =
    month(start) === month(end)
      ? month(start)
      : pretty(start, { month: "short" }) +
        " – " +
        pretty(end, { month: "short" });
  const weekNav = `<h1>${title} <span>${end.slice(0, 4)}</span></h1><div class="row pager">${button("prev", "left", "", "square", "", "Previous week")}${button("next", "right", "", "square", "", "Next week")}${button("today", "", "Today", "outline")}</div>`;
  $("#top").innerHTML =
    `<div class="row heading">${view === "calendar" ? weekNav : `<h1>${view === "tasks" ? "Tasks" : "Study plan"}</h1>`}</div><div class="row actions">${view === "calendar" ? `<div class="switch">${button("week", "grid", "Week", mode === "week" ? "on" : "")}${button("agenda", "list", "Agenda", mode === "agenda" ? "on" : "")}</div>${button("import", "upload", "Import", "outline")}` : ""}${button("addTask", "plus", "Add task", "primary")}</div>`;
  const content = $("#content");
  const scroll = $(".board")?.scrollLeft || 0,
    vertical = $(".board")?.scrollTop || 0;
  content.innerHTML =
    view === "calendar"
      ? calendar(start)
      : view === "tasks"
        ? taskPage()
        : study();
  if ($(".board")) {
    $(".board").scrollLeft = scroll;
    $(".board").scrollTop = vertical;
  }
  const pending = open(),
    list = pending.slice(0, 5);
  const day = classes(selected);
  $("#side").innerHTML =
    `<div class="card side"><div class="row between"><h2>${view === "calendar" ? "Upcoming tasks" : "Day outline"}</h2>${view === "calendar" ? button("tasks", "arrow", "", "square", "", "View all tasks") : button("calendar", "calendar", "", "square", "", "Calendar")}</div>
 ${view === "calendar" ? `<div class="sideList">${list.map((t) => taskRow(t, true)).join("") || '<p class="muted">All caught up. Add a task or connect your school in Settings.</p>'}</div>${button("tasks", "", "View all tasks" + (pending.length ? " (" + pending.length + ")" : ""), "wide soft")}` : `<p>${pretty(selected, { weekday: "long", month: "short", day: "numeric" })}</p>${day.map((m) => agendaItem(m)).join("") || '<p class="muted">No classes scheduled.</p>'}`}</div>`;
}
function lanes(events) {
  let group = [],
    end = 0;
  for (const e of events) {
    if (minutes(e.start) >= end) group = [];
    e.lane = 0;
    while (group.some((v) => v.lane === e.lane && v.end > e.start)) e.lane++;
    group.push(e);
    end = Math.max(end, minutes(e.end));
    const total = Math.max(...group.map((v) => v.lane)) + 1;
    group.forEach((v) => (v.columns = total));
  }
  return events;
}
function calendar(start) {
  const dates = days.map((_, i) => plus(start, i));
  const all = dates.map((d) => lanes(classes(d)));
  const due = dates.map((d) => open().filter((t) => dueDay(t) === d));
  if (!s.term && !tasks().length)
    return `<div class="card empty">${icon("calendar")}<h2>Build your first week</h2><p>Import an ACORN PDF, use a CSV, or add classes by hand.</p><div class="row">${button("import", "upload", "Import timetable", "primary")}${button("edit", "plus", "Add classes", "outline")}</div>${button("demo", "", "Explore sample week", "text")}</div>`;
  if (mode === "agenda")
    return (
      `<div class="card agenda">${dates.map((d, i) => `<section><h3 class="${d === today ? "violet" : ""}">${days[i]} · ${pretty(d)}</h3>${all[i].map(agendaItem).join("") + due[i].map((t) => taskRow(t)).join("") || '<p class="muted">No scheduled items</p>'}</section>`).join("")}</div>` +
      footer()
    );
  const first = Math.floor(
    Math.min(480, ...all.flat().map((m) => minutes(m.start))) / 60,
  );
  const last = Math.ceil(
    Math.max(1080, ...all.flat().map((m) => minutes(m.end))) / 60,
  );
  const hours = last - first;
  return `<div class="card board"><div class="grid" style="--hours:${hours}">
 <div class="corner">${icon("clock")}</div>${dates.map((d, i) => `<button class="day ${d === today ? "today" : ""} ${selected === d ? "picked" : ""}" data-act="day" data-id="${d}"><span>${days[i].slice(0, 3)}</span><strong>${Number(d.slice(-2))}</strong></button>`).join("")}
 <div class="dueLabel">Due</div>${dates.map((d, i) => `<div class="dueBox">${due[i].map((t) => `<button class="dueChip ${hue(t.course)}" data-act="task" data-id="${t.id}" title="${esc(t.title)}"><i></i>${esc(t.title)}</button>`).join("")}</div>`).join("")}
 <div class="axis">${Array.from({ length: hours }, (_, i) => `<span style="top:calc(var(--slot) * ${i})">${hour(first + i)}</span>`).join("")}</div>
 ${dates
   .map(
     (d, i) =>
       `<div class="track ${i > 4 ? "weekend" : ""} ${d === today ? "current" : ""}">${all[
         i
       ]
         .map((m) => {
           const h = minutes(m.end) - minutes(m.start);
           return `<button class="event ${hue(m.code)} ${h < 60 ? "small" : ""}" data-act="meeting" data-id="${m.i}" title="${esc(m.code + " · " + m.section + " · " + m.room + " · " + m.start + "–" + m.end)}" style="top:calc(${(minutes(m.start) - first * 60) / 60} * var(--slot) + 2px);height:calc(${h / 60} * var(--slot) - 4px);left:calc(${(100 * m.lane) / m.columns}% + 3px);width:calc(${100 / m.columns}% - 6px)"><b>${esc(m.code)}</b><span>${esc(m.section)}${m.repeat > 1 ? " · 2w" : ""}</span>${h >= 60 ? `<span>${esc(m.room)}</span>` : ""}</button>`;
         })
         .join(
           "",
         )}${d === today && minutes(now.slice(11)) >= first * 60 && minutes(now.slice(11)) < last * 60 ? `<div class="now" style="top:calc(${(minutes(now.slice(11)) - first * 60) / 60} * var(--slot))"></div>` : ""}</div>`,
   )
   .join("")}</div></div>${footer()}`;
}
function footer() {
  return `<div class="foot row between"><span>${esc(s.term?.name || "Calendar")} · ${esc(s.zone)}</span>${s.term && (selected < s.term.start || selected > s.term.end) ? button("termStart", "calendar", "Go to term", "text") : ""}<div class="row">${!preview ? button("edit", "edit", "Edit timetable", "text") + button("ics", "download", "Export .ics", "text") : ""}</div></div>`;
}
function agendaItem(m) {
  return `<button data-act="meeting" data-id="${m.i}" class="agendaItem ${hue(m.code)}"><b>${m.start} – ${m.end}</b> ${esc([m.code, m.section, m.room].join(" · "))}</button>`;
}
function taskRow(t, compact = false) {
  const d = dueDay(t),
    late = t.due && t.due < Date.now() / 1000 && !t.done;
  const label = !d
    ? "No date"
    : (d === today ? "Today" : d === plus(today, 1) ? "Tomorrow" : pretty(d)) +
      " · " +
      local(t.due).slice(-5);
  return `<div class="taskRow ${compact ? "compact" : ""} ${hue(t.course)} ${t.done ? "finished" : ""}"><button class="check" type="button" data-act="toggle" data-id="${t.id}" aria-label="${t.done ? "Reopen" : "Complete"} ${esc(t.title)}" ${t.submitted ? "disabled" : ""}>${t.done ? icon("check") : ""}</button><button type="button" data-act="task" data-id="${t.id}" class="taskMeta"><b>${esc(t.title)}</b><span><em>${esc(t.course)}</em><small class="${late || d === today ? "hot" : ""}">${late ? "Overdue · " : ""}${label}</small></span></button>${compact ? "" : `<small>${esc(t.source)}</small>`}</div>`;
}
function taskPage() {
  return `<div class="card pane"><div class="row between wrap"><div class="switch">${["Open", "Today", "Next 7 days", "Done"].map((f) => button("filter", "", f, f === filter ? "on" : "", f)).join("")}</div><input id="search" type="search" placeholder="Find a task or course" value="${esc(search)}" aria-label="Find task"></div><div id="results">${results()}</div></div>`;
}
function results() {
  return (
    tasks()
      .filter(
        (t) =>
          (t.title + " " + t.course)
            .toLowerCase()
            .includes(search.toLowerCase()) &&
          (filter === "Done"
            ? t.done
            : !t.done &&
              (filter === "Open" ||
                (filter === "Today" && dueDay(t) === today) ||
                (filter === "Next 7 days" &&
                  dueDay(t) >= today &&
                  dueDay(t) < plus(today, 7)))),
      )
      .map((t) => taskRow(t))
      .join("") || '<p class="muted">No matching tasks.</p>'
  );
}
function modal(title, html, wide = false) {
  document.body.append($("#toast"));
  dialog.className = wide ? "large" : "";
  dialog.innerHTML = `<div class="row between dialogHead"><h2>${esc(title)}</h2>${button("close", "close", "", "square", "", "Close")}</div><div class="dialogBody">${html}</div>`;
  if (!dialog.open) dialog.showModal();
}
function taskForm(t) {
  if (t && t.source !== "local") {
    modal(
      t.title,
      `<p>${esc(t.course)} · ${esc(t.source)}</p><p>${t.due ? local(t.due).replace("T", " ") + " · " + s.zone : "No deadline"}</p>${t.url ? link(t.url, "Open assignment") : ""}<p>${t.submitted ? "Submitted or graded in Canvas." : "Completion is local only."}</p>${t.submitted ? "" : button("toggle", "check", t.done ? "Reopen" : "Mark complete", "primary", t.id)}`,
    );
    return;
  }
  modal(
    t ? "Edit task" : "Add a task",
    `<form id="taskForm" data-id="${t?.id || ""}"><label>Task name<input name="title" required maxlength="200" autofocus placeholder="e.g. Finish problem set 3" value="${esc(t?.title)}"></label>
 <label>Course or category<input name="course" list="courses" maxlength="60" value="${esc(t?.course)}" placeholder="Personal"><datalist id="courses">${[...new Set(s.term?.meetings.map((m) => m.code) || [])].map((c) => `<option value="${esc(c)}">`).join("")}</datalist></label>
 <label>Due · ${s.zone} (optional)<input name="due" type="datetime-local" value="${t ? (t.due ? local(t.due) : "") : selected + "T23:59"}"></label>
 <div class="row between">${t ? button("delete", "trash", "Delete", "danger", t.id) : "<span></span>"}<button class="primary">Save task</button></div></form>`,
  );
}
function settings() {
  const zones = [
    "St_Johns",
    "Halifax",
    "Moncton",
    "Glace_Bay",
    "Goose_Bay",
    "Blanc-Sablon",
    "Toronto",
    "Iqaluit",
    "Winnipeg",
    "Regina",
    "Edmonton",
    "Dawson_Creek",
    "Vancouver",
    "Whitehorse",
    "Dawson",
    "Inuvik",
    "Rankin_Inlet",
    "Cambridge_Bay",
    "Swift_Current",
    "Creston",
    "Fort_Nelson",
    "Atikokan",
    "Resolute",
  ].map((x) => "America/" + x);
  const integration = (name, type, details) =>
    `<section><b>${name}</b><p>${details}</p>${s[type] ? button("disconnect", "", "Disconnect", "outline", type) : s[type === "gmail" ? "canGmail" : "canCanvas"] ? button("connect", "", "Connect " + name, "primary", type) : `<small>Add ${type === "gmail" ? "GOOGLE" : "CANVAS"}_CLIENT_ID and _CLIENT_SECRET to .env and restart. See README.</small>`}</section>`;
  modal(
    "Settings",
    `<div class="settings"><label>Campus time zone<select id="zone">${zones.map((z) => `<option ${z === s.zone ? "selected" : ""}>${z}</option>`).join("")}</select></label>
 ${integration("Quercus / Canvas", "canvas", esc(s.canvasHost) + " · " + (s.canvas ? "Connected via OAuth" : s.feed ? "Calendar feed active" : "Connect your school account or add a private calendar feed below.") + `<br>Checks every ${s.poll}s while running. ${s.lastSync ? "Last sync " + local(s.lastSync).replace("T", " ") : ""}`)}
 ${!s.canvas ? `<section><b>Private calendar feed</b><p>In Quercus, open Calendar → Calendar Feed. Paste your private .ics link below. Dated items only. Keep this link secret.</p>${s.customFeed ? button("removeFeed", "", "Remove feed", "outline") : `<form id="feedForm"><input type="password" name="url" required maxlength="4096" aria-label="Calendar link" autocomplete="off" placeholder="${esc(s.canvasHost)}/…ics"><button class="outline">Connect calendar feed</button></form>`}</section>` : ""}
 ${integration("Gmail", "gmail", s.gmail ? "Sending alerts to " + esc(s.gmail) : "Email new items, deadline changes and 72-hour reminders to yourself. No inbox access.")}
 <section><b>Desktop alerts</b><p>With this page open, show alerts on this device.</p>${button("desktop", "", "Notification" in window && Notification.permission === "granted" && localStorage.desktop ? "Turn off" : "Enable alerts", "outline")}</section>
 <section><b>ChatGPT via Codex</b><p>${s.codex ? "CLI found. Use codex login in your terminal to sign in with ChatGPT." : "Install @openai/codex and run codex login, or copy the prompt from Study plan."}</p></section>
 <section><b>Timetable & data</b><p>Local storage · one active term. Save a calendar snapshot before replacing your timetable.</p><div class="row wrap">${button("edit", "edit", "Edit classes", "outline")}${button("import", "upload", "Import", "outline")}${!preview ? button("ics", "download", "Export .ics", "outline") : ""}</div></section></div>`,
  );
}
function upload() {
  modal(
    "Import timetable",
    `<label class="drop">${icon("upload")}<strong>Select PDF or CSV</strong><span>ACORN weekly view or timetable CSV · 6 MB</span><input type="file" accept=".pdf,.csv" id="file"></label>
 <p>The file stays on this computer. Review meeting times and choose term dates before saving. One term per import.</p><div class="row between"><a href="/template.csv" download>CSV template</a>${button("edit", "plus", "Enter manually", "outline")}</div>`,
  );
}
function defaults(name) {
  const match = /(\d{4}) (Winter|Fall|Spring|Summer)/i.exec(name);
  const start = match
    ? match[1] +
      { winter: "-01-01", spring: "-05-01", summer: "-05-01", fall: "-09-01" }[
        match[2].toLowerCase()
      ]
    : monday(today);
  const end = match
    ? match[1] +
      { winter: "-04-30", spring: "-06-30", summer: "-08-31", fall: "-12-31" }[
        match[2].toLowerCase()
      ]
    : plus(start, 90);
  return { name: name || "My timetable", start, end, skip: [], meetings: [] };
}
const blankRow = () => ({
  code: "",
  section: "",
  room: "",
  start: "09:00",
  end: "10:00",
  day: index(selected),
  repeat: 1,
});
function meetingRow(m) {
  return `<div class="meetRow"><input required aria-label="Course" maxlength="40" value="${esc(m.code)}" name="code" placeholder="Course">
 <input aria-label="Section" maxlength="50" name="section" value="${esc(m.section)}" placeholder="Section">
 <select aria-label="Day" name="day">${days.map((d, i) => `<option value="${i}" ${i === m.day ? "selected" : ""}>${d.slice(0, 3)}</option>`).join("")}</select>
 <input aria-label="Starts" type="time" required name="start" value="${m.start}"><input aria-label="Ends" type="time" required name="end" value="${m.end}">
 <input aria-label="Room" maxlength="90" name="room" value="${esc(m.room)}" placeholder="Room">
 <select name="repeat" required aria-label="Weeks" class="${!m.repeat ? "choose" : ""}">${["Pick week", "Weekly", "Weeks 1, 3…", "Weeks 2, 4…"].map((r, i) => `<option value="${i || ""}" ${m.repeat === i ? "selected" : ""} ${!i ? "disabled" : ""}>${r}</option>`).join("")}</select>${button("remove", "close", "", "square", "", "Remove meeting")}</div>`;
}
function editor(data, focus) {
  draft = data || structuredClone(!preview && s.term ? s.term : defaults(""));
  if (!draft.meetings.length) draft.meetings.push(blankRow());
  modal(
    "Review timetable",
    `<form id="termForm"><div class="termFields">
 <label>Term<input name="name" maxlength="60" required value="${esc(draft.name)}"></label>
 <label>First day<input name="first" required type="date" value="${draft.start}"></label><label>Last day<input name="last" required type="date" value="${draft.end}"></label></div>
 <p>${data ? "Dates are estimates. Confirm against your faculty calendar. " : ""}Week 1 starts on the Monday of the first week. Skipped dates do not shift odd/even weeks.</p>
 <label>No classes on (comma-separated dates)<input name="skip" value="${esc(draft.skip.join(", "))}" placeholder="YYYY-MM-DD, YYYY-MM-DD"></label>
 ${draft.warnings?.map((w) => `<p class="error">${esc(w)}</p>`).join("") || ""}
 ${draft.meetings.some((m) => !m.repeat) ? '<p class="error">Alternating weeks detected. Choose the first lab week in the highlighted row.</p>' : ""}
 <div class="scrollRows"><div class="meetRow labels"><b>Course</b><b>Section</b><b>Day</b><b>Start</b><b>End</b><b>Room</b><b>Weeks</b></div><div id="rows">${draft.meetings.map(meetingRow).join("")}</div></div>
 <div class="row between wrap">${button("more", "plus", "Add class", "outline")}<span id="total">${draft.meetings.length} meetings</span><button class="primary">${data && live.term ? "Replace timetable" : "Save timetable"}</button></div></form>`,
    true,
  );
  if (focus != null) {
    const row = $$("#rows .meetRow")[focus];
    row.scrollIntoView({ block: "center" });
    row.querySelector("input").focus();
  }
}
const $$ = (q) => Array.from(document.querySelectorAll(q));
function alerts() {
  modal(
    "Notifications",
    `<div class="row between">${button("settings", "settings", "Settings", "text")}${button("read", "check", "Mark all read", "text")}</div>${s.alerts.map((a) => `<div class="notice"><b class="${a.read ? "" : "violet"}">${esc(a.kind)}</b><p>${esc(a.course)} · ${esc(a.title)}</p><small>${local(a.at).replace("T", " ")}${a.due ? " · Due " + local(a.due).replace("T", " ") : ""}</small></div>`).join("") || "<p>New items, date changes and 72-hour reminders appear here.</p>"}`,
  );
}
function study() {
  const items = open().slice(0, 20);
  return `<div class="card pane study"><h2>Plan the next seven days</h2><p>Balance your next 20 tasks with scheduled classes. Check the suggested times against your syllabus.</p>
 ${
   !items.length
     ? "<p>Add an open task to start planning.</p>"
     : `<label>Daily study budget<select id="budget">${[30, 60, 90, 120, 180, 240].map((n) => `<option value="${n}" ${n === 120 ? "selected" : ""}>${n} minutes</option>`).join("")}</select></label>
 <p>Generate through your local Codex CLI signed in with ChatGPT. Only numbered deadlines, class times, current time and study budget are sent in the prompt. Uses your account limits.</p>
 <div class="row wrap">${!preview && s.codex ? button("generate", "plan", "Generate plan", "primary") : ""}${button("copy", "external", "Copy prompt for ChatGPT", "outline")}</div>
 <p id="planStatus" role="status">${preview ? "Exit the sample week to use Codex." : !s.codex ? "Codex CLI not detected. Copy the prompt and paste it into ChatGPT." : ""}</p>
 ${plan ? `<h3>Suggested schedule</h3><pre>${esc(plan.plan)}</pre><h3>Task key at generation</h3><ol>${plan.titles.map((t) => `<li>${esc(t)}</li>`).join("")}</ol>` : ""}
 <h3>Current task key</h3>${items.map((t, i) => `<p><b>#${i + 1}</b> · ${esc(t.title)} · ${t.due ? local(t.due).replace("T", " ") : "No deadline"}</p>`).join("")}`
 }</div>`;
}
function promptText() {
  const busy = days.flatMap((_, i) => {
    let d = plus(today, i);
    return classes(d).map((m) => d + " " + m.start + "–" + m.end);
  });
  return `Create a realistic seven-day study plan starting ${now} with at most ${$("#budget").value} minutes per day. Use 25-minute blocks, avoid classes, prioritize deadlines and flag overdue or infeasible tasks. Classes: ${busy.join(", ")}. Task deadlines:\n${open()
    .slice(0, 20)
    .map((t, i) => "#" + (i + 1) + " " + (t.due ? local(t.due) : "unscheduled"))
    .join("\n")}`;
}
let target = Number(localStorage.target) || 0,
  remaining = 1500;
function timer() {
  if (target) {
    remaining = Math.max(0, Math.ceil((target - Date.now()) / 1000));
    if (!remaining) {
      target = 0;
      delete localStorage.target;
      toast("Focus session complete. Take a break.");
      remaining = 1500;
    }
  }
  const text = pad(Math.floor(remaining / 60)) + ":" + pad(remaining % 60);
  if (
    $("#digits") &&
    Boolean(target) === $("#timer").classList.contains("running")
  ) {
    $("#digits").textContent = text;
    return;
  }
  $("#timer").className = target ? "running" : "";
  $("#timer").innerHTML =
    `<b class="row">${icon("timer")} Focus timer</b><div id="digits">${text}</div><div class="row">${button("play", target ? "pause" : "play", target ? "Pause" : "Start", "timerBtn")}${button("reset", "reset", "", "square", "", "Reset timer")}</div>`;
}
async function act(b) {
  const { act: a, id } = b.dataset,
    t = s.tasks[id];
  if (["calendar", "tasks", "plan"].includes(a)) {
    view = a;
    render();
    return;
  }
  if (a === "close") return dialog.close();
  if (a === "settings") return settings();
  if (a === "alerts") return alerts();
  if (a === "read") {
    await api("read", {});
    await refresh();
    return alerts();
  }
  if (a === "blank") {
    sessionStorage.empty = "1";
    leave();
    return;
  }
  if (a === "demo") {
    preview = true;
    s = sample();
    view = "calendar";
    selected = today;
    render();
    return;
  }
  if (a === "import") return upload();
  if (a === "edit") return editor();
  if (a === "more") {
    $("#rows").insertAdjacentHTML("beforeend", meetingRow(blankRow()));
    $("#rows").lastElementChild.querySelector("input").focus();
  }
  if (a === "remove") b.closest(".meetRow").remove();
  if (a === "more" || a === "remove") {
    $("#total").textContent = $("#rows").children.length + " meetings";
    return;
  }
  if (a === "addTask") {
    leave();
    return taskForm();
  }
  if (a === "task") return taskForm(t);
  if (a === "meeting") {
    const m = s.term.meetings[id];
    return modal(
      m.code,
      `<h3>${esc(m.section)}</h3><p>${days[m.day]} · ${m.start} – ${m.end}</p><p>${esc(m.room)} · ${["", "Weekly", "Weeks 1, 3…", "Weeks 2, 4…"][m.repeat]}</p>${preview ? "" : button("editOne", "edit", "Edit timetable", "outline", id)}`,
    );
  }
  if (a === "editOne") return editor(null, Number(id));
  if (a === "day") {
    selected = id;
    modal(
      pretty(id, { weekday: "long", month: "long", day: "numeric" }),
      `<h3>Classes</h3>${classes(id).map(agendaItem).join("") || "<p>No classes scheduled</p>"}<h3>Due</h3>${
        open()
          .filter((t) => dueDay(t) === id)
          .map((t) => taskRow(t))
          .join("") || "<p>No deadlines</p>"
      }${button("addTask", "plus", "Add task", "primary")}`,
    );
  }
  if (a === "filter") filter = id;
  if (a === "week" || a === "agenda") mode = a;
  if (a === "prev" || a === "next")
    selected = plus(selected, a === "prev" ? -7 : 7);
  if (a === "today") selected = today;
  if (a === "termStart") selected = s.term.start;
  if (a === "play" || a === "reset") {
    target = target || a === "reset" ? 0 : Date.now() + remaining * 1000;
    localStorage.target = String(target);
    if (a === "reset") remaining = 1500;
    return timer();
  }
  if (a === "toggle" || a === "delete") {
    if (a === "delete" && !confirm("Delete this personal task?")) return;
    if (preview) t.done = !t.done;
    else {
      await api(
        "tasks/" +
          id +
          "/" +
          (a === "delete" ? "delete" : t.done ? "open" : "done"),
        {},
      );
      await refresh();
    }
    dialog.close();
  }
  if (a === "sync") {
    if (!s.canvas && !s.feed) return settings();
    b.classList.add("spin");
    await api("sync", {});
    await refresh();
    toast(s.error || "Sync checked");
    return;
  }
  if (a === "desktop") {
    if (!("Notification" in window))
      return toast("Desktop alerts are unavailable in this browser.");
    if (localStorage.desktop && Notification.permission === "granted")
      delete localStorage.desktop;
    else if ((await Notification.requestPermission()) === "granted")
      localStorage.desktop = String(Date.now() / 1000);
    else throw Error("Allow notifications in your browser settings.");
    return settings();
  }
  if (a === "removeFeed") {
    if (
      !confirm(
        "Remove this private feed and its synced tasks? If configured, the .env feed will resume.",
      )
    )
      return;
    await api("feed", { url: "" });
    await refresh();
    return settings();
  }
  if (a === "connect") {
    location.href = (await api("connect/" + id, {})).url;
    return;
  }
  if (a === "disconnect") {
    if (
      !confirm(
        id === "canvas"
          ? "Remove synced tasks and disconnect Canvas? A configured calendar feed will resume."
          : "Stop Gmail alerts and forget the local token?",
      )
    )
      return;
    await api("disconnect/" + id, {});
    await refresh();
    return settings();
  }
  if (a === "ics") {
    const url = URL.createObjectURL(await api("export", undefined, true));
    const l = document.createElement("a");
    l.download = "northweek.ics";
    l.href = url;
    l.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    return;
  }
  if (a === "copy") {
    await navigator.clipboard.writeText(promptText());
    return modal(
      "Prompt copied",
      `<p>Paste the numbered schedule in a new ChatGPT conversation. Match task numbers to the key on this page.</p>${link("https://chatgpt.com/", "Open ChatGPT")}`,
    );
  }
  if (a === "generate") {
    $("#planStatus").textContent = "Building your plan…";
    try {
      plan = await api("plan", { minutes: Number($("#budget").value) });
    } finally {
      if ($("#planStatus")) $("#planStatus").textContent = "";
    }
  }
  render();
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]");
  if (!b || b.disabled) return;
  b.disabled = true;
  try {
    await act(b);
  } catch (err) {
    b.classList.remove("spin");
    toast(err.message);
  } finally {
    b.disabled = false;
  }
});
document.addEventListener("input", (e) => {
  if (e.target.id === "search") {
    search = e.target.value;
    $("#results").innerHTML = results();
  }
});
document.addEventListener("change", async (e) => {
  const el = e.target;
  try {
    if (el.id === "zone") {
      await api("zone", { zone: el.value });
      if (preview) s.zone = el.value;
      await refresh();
      toast("Time zone saved");
    }
    if (el.name === "repeat") el.classList.remove("choose");
    if (el.id === "file" && el.files[0]) {
      const f = el.files[0];
      el.value = "";
      if (f.size > 6000000) throw Error("Choose a file under 6 MB.");
      el.disabled = true;
      try {
        const data = await api(
          "preview/" + (f.name.toLowerCase().endsWith(".pdf") ? "pdf" : "csv"),
          f,
        );
        if (el.isConnected && dialog.open)
          editor({
            ...defaults(data.name),
            meetings: data.meetings,
            warnings: data.warnings,
          });
      } finally {
        el.disabled = false;
      }
    }
  } catch (err) {
    toast(err.message);
  }
});
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target,
    fields = Object.fromEntries(new FormData(f));
  const b = e.submitter;
  if (b) b.disabled = true;
  try {
    if (f.id === "feedForm") {
      await api("feed", { url: fields.url });
      dialog.close();
      await refresh();
      toast("Feed saved. Checking for calendar items…");
      return;
    }
    if (f.id === "termForm") {
      const meetings = $$("#rows .meetRow").map((row) =>
        Object.fromEntries(
          Array.from(row.querySelectorAll("input,select")).map((el) => [
            el.name,
            el.tagName === "SELECT" ? Number(el.value) : el.value.trim(),
          ]),
        ),
      );
      const { name, first: start, last: end } = fields;
      const skip = fields.skip
        .split(",")
        .map((d) => d.trim())
        .filter(Boolean);
      if (meetings.some((m) => m.end <= m.start))
        throw Error("End time must be later than start time.");
      if (!meetings.length && !confirm("Clear all meetings?")) return;
      if (
        live.term &&
        draft.warnings &&
        !confirm("Replace the current timetable? Tasks will stay.")
      )
        return;
      await api("term", { name, start, end, skip, meetings });
      selected = today >= start && today <= end ? today : start;
      view = "calendar";
      preview = false;
    } else {
      fields.due = fields.due || null;
      await api("tasks" + (f.dataset.id ? "/" + f.dataset.id : ""), fields);
      filter = "Open";
      search = "";
    }
    plan = null;
    dialog.close();
    await refresh();
    toast("Saved locally");
  } catch (err) {
    toast(err.message);
  } finally {
    if (b) b.disabled = false;
  }
});
dialog.addEventListener("close", () => document.body.append($("#toast")));
timer();
setInterval(timer, 250);
refresh()
  .then(() => {
    if (location.hash) {
      toast(
        location.hash === "#connected"
          ? "Account connected"
          : "Connection failed. Check OAuth settings and retry.",
      );
      history.replaceState(null, "", "/");
    }
  })
  .catch(() => toast("Start your local Northweek server and reload."));
setInterval(
  () =>
    refresh(false).catch(() =>
      toast("Local server unavailable. Reconnecting…"),
    ),
  15000,
);
