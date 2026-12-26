// Keep each card scoped to one timetable occurrence, including during slow requests.
const labels = {
  changes: "Changes & quizzes",
  topic: "In class",
  reading: "Reading",
  prepare: "Before class",
  bring: "Bring along",
};
const releases =
  "https://github.com/Daniel-Chen-The-Creator/Nortivation/releases/latest";

export function createAssistant({
  highlights = () => "",
  api,
  button,
  esc,
  icon,
  link,
  local,
  modal,
  pretty,
  refresh,
  state,
  toast,
}) {
  const btn = (act, text, style = "outline", ico = "", id = "") =>
    button("brief-" + act, ico, text, style, id);
  const dialog = document.querySelector("#dialog");
  let target,
    assisted,
    subscription = 0,
    pendingDraft;
  const input = (field) => dialog.querySelector('[data-note="' + field + '"]');

  function sourceRow(n) {
    return `<div class="briefSource"><span>${esc(n.text)}</span>${highlights(n)}<div class="row wrap">
      ${button("notice", "", "View " + esc(n.source.toLowerCase()), "text", n.id)}
      ${n.url ? link(n.url, "Original") : ""}</div></div>`;
  }
  function row(key, data) {
    const notes = data.sources.filter((n) => n.fields.includes(key));
    const personal = data.saved.notes?.[key];
    if (key === "changes" && !notes.length && !personal) return "";
    return `<section class="briefRow ${key === "changes" ? "briefWarning" : ""}">
        <h3>${labels[key]}</h3><div>
        ${notes.map(sourceRow).join("")}
        ${personal ? `<p class="briefPersonal">${esc(personal)}</p><small>${data.saved.assisted ? "Reviewed notes · AI assisted" : "Your notes"}</small>` : ""}
        ${!notes.length && !personal ? '<span class="briefEmpty">No details yet</span>' : ""}
        </div></section>`;
  }
  function material(data) {
    return `<details class="briefEditor"><summary>${icon("plan")} Add notes or analyze course material</summary>
      <p>Write your own notes below, or start with sources for this class. Files are read locally.</p>
      <div class="row wrap">
        ${data.sources.length ? btn("use", "Use class notices", "soft", "plus") : ""}
        ${data.syllabus ? btn("syllabus", "Get syllabus", "outline", "sync") : ""}
        ${btn("pdf", "Add PDF", "outline", "upload")}
        <input id="briefFile" type="file" accept="application/pdf,.pdf" hidden>
      </div>
      <p id="briefHint" role="status">Use a syllabus, weekly outline or reading list.</p>
      <label>Selected text<textarea id="materialText" rows="5" maxlength="12000" placeholder="Paste or edit the passages relevant to this class."></textarea></label>
      <small>Only include material you can share. Remove names, grades and private details.</small>
      <div class="row wrap">${btn("review", "Preview AI request", "soft", "plan")}${btn("clear", "Clear text", "text")}</div>
      <div id="aiReview" aria-live="polite"></div>
      <div class="row between wrap"><h3>Your notes · ${pretty(data.day)}</h3><small>Saved on this device</small></div>
      ${Object.entries(labels)
        .map(
          ([key, label]) =>
            `<label>${label}<textarea data-note="${key}" maxlength="1000" rows="2">${esc(data.saved.notes?.[key])}</textarea></label>`,
        )
        .join("")}
      <div class="row wrap">${btn("save", "Save notes", "primary", "check")}${data.saved.notes ? btn("delete", "Delete notes", "text") : ""}</div>
      </details>`;
  }
  async function open(day, index) {
    const request = ++subscription;
    const data = await api("brief", { day, index });
    if (request !== subscription) return;
    target = { day, index, key: data.key };
    assisted = !!data.saved.assisted;
    pendingDraft = null;
    const m = data.meeting;
    modal(
      m.code + (m.section ? " · " + m.section : ""),
      `<article class="briefCard" data-week="${data.week}">
      <div class="briefHeading"><div class="row between wrap"><span>Week ${data.week} · ${pretty(day, { weekday: "long", month: "short", day: "numeric" })}</span>
      <b>${esc(data.status)}</b></div>
      <h3>${m.start} – ${m.end} ${m.room ? " · " + esc(m.room) : ""}</h3>
      <span>${esc(state().zone)} · ${["", "Weekly", "Odd weeks", "Even weeks"][m.repeat]}</span></div>
      ${data.sources.some((n) => n.fields.includes("changes")) ? '<p class="verifyClass">Check the original before changing plans. Times and rooms above are from your timetable.</p>' : ""}
      ${Object.keys(labels)
        .map((k) => row(k, data))
        .join("")}
      <section class="briefRow"><h3>Due in 14 days</h3><div>
      ${data.deadlines.map((t) => button("task", "", `<strong>${esc(t.title)}</strong><span>${local(t.due).replace("T", " ")}</span>`, "briefDeadline", t.id, t.title)).join("") || '<span class="briefEmpty">No open deadlines found</span>'}
      </div></section>
      ${!data.sources.length ? `<small>${data.syllabus ? "No fresh notes matched this class. Check Quercus for changes." : "Add course material below or connect Canvas in Settings."}</small>` : ""}
      ${material(data)}
      <div class="row wrap">${state().courses.some((c) => c.name === m.code) ? button("goAssignment", "plus", "Add assignment", "primary", m.code) : ""}
      ${button("editOne", "edit", "Edit timetable", "outline", index)}${button("settings", "settings", "Settings", "text")}</div>
    </article>`,
    );
    const root = dialog.querySelector(".briefCard");
    root.querySelector("#briefFile").onchange = async (e) => {
      const file = e.target.files[0];
      e.target.value = "";
      if (!file) return;
      try {
        if (file.size > 6000000) throw Error("Choose a file up to 6 MB.");
        root.querySelector("#briefHint").textContent = "Reading PDF locally…";
        const result = await api("brief/pdf", file);
        if (root.isConnected) include(root, result, data.week);
      } catch (e) {
        root.querySelector("#briefHint").textContent = e.message;
      }
    };
    root.querySelector("#materialText").oninput = () => {
      root.querySelector("#aiReview").replaceChildren();
      pendingDraft = null;
    };
    root
      .querySelector('[data-act="brief-use"]')
      ?.addEventListener("click", () => {
        include(
          root,
          {
            text: data.sources.map((n) => n.source + " · " + n.text).join("\n"),
          },
          data.week,
        );
      });
  }
  function include(root, result, week) {
    const box = root.querySelector("#materialText");
    const parts = result.text.split(/(?=^\s*(?:week|wk)\s*#?\s*\d{1,2}\b)/im);
    const selection =
      result.selection ||
      parts
        .filter(
          (t) =>
            Number(t.match(/^\s*(?:week|wk)\s*#?\s*(\d{1,2})\b/i)?.[1]) ===
            week,
        )
        .join("\n");
    const text = [box.value, (selection || result.text).trim()]
      .filter(Boolean)
      .join("\n");
    box.value = text.slice(0, 12000);
    box.dispatchEvent(new Event("input"));
    root.querySelector("#briefHint").textContent =
      (selection
        ? "Week " + week + " selected. Verify the date and section."
        : "Review the text and keep only this class.") +
      (result.clipped || text.length > 12000 ? " Some text was cut off." : "");
    box.focus();
  }

  function updateSummary(u) {
    if (!u?.desktop) return "";
    const text = {
      idle: "Waiting to check",
      checking: "Checking…",
      downloading: "Verifying download…",
      installing: "Restarting…",
      current: "Up to date",
      error: u.error,
      available: "Update available · " + u.latest,
    };
    return `<section><b>Desktop updates · v${esc(u.current)}</b><p>${esc(text[u.status])}</p>
      <div class="row wrap">${btn("updates", u.status === "available" ? "View update" : "Check for updates", "outline", "sync")}${link(releases, "All releases")}</div>
      <small>Checks GitHub on startup and every 12 hours. Installation always needs your approval.</small></section>`;
  }
  function banner(u) {
    if (
      !u?.desktop ||
      !["available", "downloading", "installing"].includes(u.status)
    )
      return "";
    return `<div class="newVersion row wrap between"><b>${u.status === "available" ? "Nortivation " + esc(u.latest) + " is available" : "Updating Nortivation · Keep this app open"}</b>${btn("updates", "View details", "text", "right")}</div>`;
  }
  async function software(action, tag) {
    const u = action
      ? await api("software", {
          action,
          tag: tag || "",
          confirm: action === "install",
        })
      : await api("software");
    if (!u.desktop) return toast("Open the installed desktop app to update.");
    const working = ["checking", "downloading", "installing"].includes(
      u.status,
    );
    modal(
      "Desktop updates",
      `<div class="briefCard" id="upgradeState">
      ${working ? `<p role="status">${u.status === "checking" ? "Checking for releases…" : "Verifying the installer and restarting. Keep Nortivation open."}</p>` : updateSummary(u)}
      ${
        u.status === "available"
          ? `<pre class="briefPrompt">${esc(u.notes)}</pre>
        <strong>${esc(u.name)} · ${(u.size / 1000000).toFixed(1)} MB</strong>
        ${
          u.writable
            ? `<p>Save your work and pause the timer. The app will verify the download, back up your planner, test the new version and restart. These builds have no verified publisher certificate.</p>
        ${btn("install", "Install " + esc(u.latest) + " and restart", "primary", "download", u.latest)}`
            : "<p>Use All releases to install manually. This location does not support in-app installation.</p>"
        }`
          : ""
      }
      </div>`,
    );
    const root = dialog.querySelector("#upgradeState");
    if (!working) return;
    const start = Date.now();
    let disconnected = false;
    const watch = async () => {
      if (!root.isConnected || !dialog.open) return;
      if (Date.now() - start > 360000) {
        root.textContent =
          "Still waiting. Check the desktop window before trying again.";
        return;
      }
      try {
        const latest = await api("software");
        if (
          latest.current !== u.current ||
          (disconnected && latest.status !== "installing")
        )
          return location.reload();
        if (
          !["checking", "downloading", "installing"].includes(latest.status)
        ) {
          await refresh();
          if (root.isConnected && dialog.open) return software();
          return;
        }
      } catch {
        disconnected = true;
      }
      setTimeout(watch, 1200);
    };
    setTimeout(watch, 700);
  }

  async function act(action, id) {
    if (action === "updates") {
      const u = await api("software");
      return software(
        ["idle", "current", "error"].includes(u.status) ? "check" : null,
      );
    }
    if (action === "install") return software("install", id);
    const root = dialog.querySelector(".briefCard");
    if (!root || !target) return;
    const box = root.querySelector("#materialText"),
      review = root.querySelector("#aiReview");
    if (action === "pdf") return root.querySelector("#briefFile").click();
    if (action === "clear") {
      box.value = "";
      box.oninput();
      return;
    }
    if (action === "syllabus") {
      const result = await api("brief/syllabus", target);
      if (root.isConnected) include(root, result, Number(root.dataset.week));
      return;
    }
    if (action === "review") {
      const text = box.value.trim();
      if (text.length < 2) return toast("Add a course source first.");
      const result = await api("brief/preview", { ...target, text });
      if (!root.isConnected || text !== box.value.trim()) return;
      review.innerHTML = `<b>Review before sending</b><p>This request includes the class date, week and the edited text below. Nothing has been sent to AI yet.</p>
        <pre class="briefPrompt">${esc(result.prompt)}</pre>
        <p>${state().ai?.active ? "Send once using your ChatGPT plan." : state().codex ? "Send once through Codex using your ChatGPT login. Check the result before saving." : "Copy the request into ChatGPT, then paste the details into your notes. Connect a ChatGPT plan in Settings for direct analysis."}</p>
        <div class="row wrap">${state().ai?.active ? btn("sendDirect", "Send to ChatGPT", "primary", "plan") : state().codex ? btn("send", "Send to Codex", "primary", "plan") : ""}${btn("copy", "Copy request", "outline")}</div>`;
      review.scrollIntoView({ block: "nearest" });
      return;
    }
    if (action === "copy") {
      await navigator.clipboard.writeText(
        review.querySelector("pre").textContent,
      );
      return toast("Request copied");
    }
    if (action === "send" || action === "sendDirect") {
      const data = {
        ...target,
        text: box.value.trim(),
        consent: true,
        direct: action === "sendDirect",
      };
      const wait = document.createElement("p");
      wait.setAttribute("role", "status");
      wait.textContent = "Analyzing this class…";
      review.append(wait);
      let result;
      try {
        result = await api("brief/analyze", data);
      } finally {
        wait.remove();
      }
      if (!root.isConnected || data.text !== box.value.trim()) return;
      pendingDraft = result.items;
      review.innerHTML = `<b>AI draft · Check each quote</b>${pendingDraft.map((item) => `<div class="aiPoint"><b>${labels[item.field]}</b><p>${esc(item.detail)}</p><q>${esc(item.quote)}</q></div>`).join("")}
        ${btn("apply", "Append to notes", "soft", "plus")}<small>Review and save below. The timetable stays unchanged.</small>`;
      return;
    }
    if (action === "apply" && pendingDraft) {
      const values = Object.fromEntries(
        Object.keys(labels).map((k) => [k, input(k).value]),
      );
      for (const item of pendingDraft)
        values[item.field] = [values[item.field], item.detail]
          .filter(Boolean)
          .join("\n");
      if (Object.values(values).some((v) => v.length > 1000))
        return toast("Shorten the notes before appending.");
      for (const k of Object.keys(labels)) input(k).value = values[k];
      assisted = true;
      pendingDraft = null;
      review.replaceChildren();
      input("topic").focus();
      return;
    }
    if (["save", "delete"].includes(action)) {
      const notes = Object.fromEntries(
        Object.keys(labels).map((k) => [k, input(k).value.trim()]),
      );
      const erase = action === "delete" || !Object.values(notes).some(Boolean);
      if (erase && !confirm("Remove your saved notes for just this class?"))
        return;
      const current = target;
      await api("brief/save", {
        ...current,
        notes: erase ? {} : notes,
        assisted,
      });
      if (root.isConnected && dialog.open) {
        await open(current.day, current.index);
        toast(erase ? "Notes removed" : "Saved for this class");
      }
    }
  }
  return { open, act, banner, updateSummary };
}
