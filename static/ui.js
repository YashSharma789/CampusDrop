const $ = (s) => document.querySelector(s),
  modal = $("dialog"),
  main = $("main");
let cfg,
  state,
  page = "Overview",
  token = sessionStorage.keyCD,
  stream,
  timer,
  query = "",
  filter = "All",
  skew = 0,
  toastTimer;
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const icon = (name) =>
  `<svg aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" fill="none">${glyphs[name]}</svg>`;
const theme = () => document.documentElement.dataset.theme;
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
function enter(el, dy = 8) {
  if (!reduced.matches)
    el.animate(
      [
        { opacity: 0, transform: "translateY(" + dy + "px)" },
        { opacity: 1, transform: "translateY(0)" },
      ],
      { duration: 210, easing: "cubic-bezier(.2,.72,.25,1)" },
    );
}
let scanner;
function loadScanner() {
  return (scanner ??= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "/jsQR.js";
    script.onload = resolve;
    script.onerror = () => {
      scanner = null;
      reject(Error("Scanner unavailable. Enter the code instead."));
    };
    document.head.append(script);
  }));
}
const btn = (a, t, i = "", cls = "", id = "") =>
  `<button type="button" data-action="${a}" data-id="${esc(id)}" class="${cls}" aria-label="${esc(t || a)}">${i ? icon(i) : ""}${t}</button>`;
const stamp = (
  ts,
  format = {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  },
) => new Date(ts * 1000).toLocaleString("en-IN", format);
const now = () => Math.floor(Date.now() / 1000) + skew;
function ago(ts) {
  let m = Math.max(0, Math.floor((now() - ts) / 60));
  return m < 1
    ? "Just now"
    : m < 60
      ? m + " min ago"
      : m < 1440
        ? Math.floor(m / 60) + " hr ago"
        : stamp(ts);
}
function toast(s) {
  $("#toast").textContent = s;
  $("#toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("#toast").classList.remove("show"), 4200);
}
function stop() {
  stream?.getTracks().forEach((t) => t.stop());
  stream = null;
  clearInterval(timer);
}
function closeModal() {
  stop();
  modal.close();
  modal.innerHTML = "";
}
modal.oncancel = stop;
function show(title, html) {
  stop();
  modal.innerHTML = `<div class="row"><h2>${esc(title)}</h2>${btn("Close", "", "x", "plain")}</div>${html}<div role="alert"></div>`;

  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  modal.setAttribute("aria-label", title);
  enter(modal, 12);
  modal
    .querySelector("input:not([type=file],[type=checkbox])")
    ?.focus({ preventScroll: true });
}
function fail(e) {
  if (modal.open) $("dialog [role=alert]").textContent = e.message;
  else toast(e.message);
}
async function call(action, data = {}, key = token) {
  const r = await fetch(action == "label" ? "/label" : "/api/" + action, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: key || "" },
    body: JSON.stringify(data),
  });
  const j = await r.json();
  if (!r.ok) {
    if (r.status === 401 && action != "login" && key === token) {
      closeModal();
      signIn();
    }
    throw Object.assign(Error(j.detail || "Request failed."), {
      retry: Number(r.headers.get("Retry-After")),
    });
  }
  return j;
}
const accountList = () =>
  cfg.accounts
    .map(
      ([id, name, role]) =>
        `<button class="account" data-action="login" data-id="${id}"><b class="avatar">${initials(name)}</b><span>${esc(name)}<small>${esc(id)} · ${esc(role)}</small></span>${icon(id === state?.user.id ? "check" : "chevron-right")}</button>`,
    )
    .join("");
const initials = (name) =>
  esc(
    name
      .split(" ")
      .map((x) => x[0])
      .slice(0, 2)
      .join(""),
  );
const themeButton = () =>
  `<button class="plain" data-action="theme" aria-label="Switch to ${theme() === "dark" ? "Majestic Blue" : "Midnight Blue"} theme">${icon(theme() === "dark" ? "sun" : "moon")}</button>`;
const brand = `<div class="brand"><img src="icon.svg" alt="">Campus<span>Drop</span></div>`;
function watchLogin(form) {
  const id = form.elements.namedItem("id");
  const button = form.querySelector("button");
  const notice = form.querySelector("[role=status]");
  let timer;
  function update() {
    clearTimeout(timer);
    if (!form.isConnected) return;
    const key = "retry:" + id.value.trim().toUpperCase();
    const seconds = Math.ceil((Number(sessionStorage.getItem(key)) - Date.now()) / 1000);
    button.disabled = seconds > 0;
    if (seconds > 0) {
      const clock = Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
      notice.textContent = "Too many incorrect passwords. Try again in " + clock;
      timer = setTimeout(update, 500);
    } else {
      sessionStorage.removeItem(key);
      notice.textContent = "";
    }
  }
  id.oninput = update;
  form.updateTimer = update;
  update();
}
function signIn() {
  streamAbort?.abort();
  token = "";
  state = null;
  sessionStorage.removeItem("keyCD");
  lastView = "";
  $("header").innerHTML = "";
  document.body.classList.remove("signed");
  main.innerHTML = `<section class="login panel">${brand}<h2>Sign in</h2><p>${esc(cfg.university)}</p>${cfg.accounts.length ? accountList() : `<form data-form="login">${input("Campus ID", "id", "e.g. ST101", 30)}${input("Password", "password", "", 128, "password")}<div role="status"></div><button class="primary">Sign in</button></form>${btn("showSignUp", "Activate account or reset password", "user-plus", "wide soft")}<p>New here? Show your campus ID at the desk for an activation code.</p>`}</section>`;
  if (!cfg.accounts.length) watchLogin(main.querySelector("form"));
}
function signUp() {
  main.innerHTML = `<section class="login panel">${brand}<h2>Set your password</h2><p>Use the one-time code from your campus administrator. It expires in 15 minutes.</p>
 <form data-form="activate">${input("Campus ID", "id", "e.g. ST101", 30)}${input("Activation or reset code", "code", "Code from the desk", 64)}${input("New password", "password", "6–128 characters", 128, "password")}<button class="primary">Activate and sign in</button></form>${btn("showSignIn", "Back to sign in", "", "wide soft")}</section>`;
}
async function login(data) {
  const key = (await call("login", data)).token;
  token = sessionStorage.keyCD = key;
  page = "Overview";
  query = "";
  filter = "All";
  closeModal();
  await refresh();
  updates();
}
let requestSerial = 0,
  lastSignature;
async function refresh(poll = false) {
  if (!token) return;
  const serial = ++requestSerial;
  let key = token,
    next = await call("state");
  if (serial !== requestSerial || key !== token) return;
  skew = next.time - Math.floor(Date.now() / 1000);
  if (poll && modal.open) {
    const passId = $("#passClock")?.dataset.parcel;
    const current = next.parcels.find((p) => p.id == passId);
    if (
      passId &&
      (!current ||
        current.status !== "READY" ||
        current.collected ||
        (current.owner === next.user.id ? !!current.friend : !current.accepted))
    ) {
      closeModal();
      toast("Parcel status changed. Reopen your pass.");
    } else return;
  }
  if (poll && state?.events[0]?.id !== next.events[0]?.id)
    toast(next.events[0]?.msg || "Updated");
  const signature = JSON.stringify({ ...next, time: 0 });
  const same = poll && signature === lastSignature;
  lastSignature = signature;
  cfg.accounts = next.accounts;
  cfg.points = next.points;
  state = next;
  if (!same) render();
  else
    document.querySelectorAll("time[data-at]").forEach((el) => {
      const label = ago(+el.dataset.at);
      if (label !== el.textContent) el.textContent = label;
    });
}
const relative = (at) =>
  `<time data-at="${at}" title="${esc(stamp(at))}">${ago(at)}</time>`;
async function change(action, data, msg) {
  await call(action, data);
  closeModal();
  await refresh();
  toast(msg);
}
const mine = (p) => p.owner === state.user.id;
const active = () => state.parcels.filter((p) => !closed(p));
const own = () => active().filter(mine);
const eligible = () => own().filter((p) => isReady(p) && !p.friend);
const requests = () => active().filter((p) => !mine(p));
const count = (n) => (n ? `<b class="count">${n}</b>` : "");
const lines = (arr) =>
  arr
    .map(
      ([l, v]) =>
        `<div class="line"><small>${l}</small><strong>${esc(v)}</strong></div>`,
    )
    .join("");
const empty = (s) => `<div class="empty">${icon("package-open")}${s}</div>`;
function log(events) {
  return (
    events
      .map(
        (e) =>
          `<div class="event"><b class="square ${e.msg.includes("arrived") ? "arrival" : e.msg.includes("collected") ? "success" : "other"}">${icon(e.msg.includes("arrived") ? "package" : e.msg.includes("collected") ? "circle-check" : "users")}</b><div>${esc(e.msg)}<small>${relative(e.ts)}${state.user.role == "admin" ? " · " + esc(e.actor) + " · #" + e.pid : ""}</small></div></div>`,
      )
      .join("") || empty("No activity yet")
  );
}
function locationRow(l) {
  const wait = state.queues[l];
  const symbol =
    {
      "Main Gate": "landmark",
      "North Gate": "building-2",
      "Hostel Block": "warehouse",
    }[l] || "map-pin";
  return `<button class="location" data-action="point" data-id="${esc(l)}"><span class="placeIcon">${icon(symbol)}</span><span class="grow"><strong>${esc(l)}</strong><small>${esc(cfg.points[l])}</small></span><b class="${wait ? "busy" : ""}">${wait ? wait + " waiting" : "No queue"}</b>${icon("chevron-right")}</button>`;
}
function side() {
  const places = [
    ...new Set([...active().map((p) => p.point), ...Object.keys(cfg.points)]),
  ];
  return `<aside><section class="panel places"><div class="row"><h3>Pickup points</h3>${btn("points", "View all", "", "link")}</div>
 ${places.slice(0, 3).map(locationRow).join("")}</section>
 <section class="panel timeline"><div class="row"><h3>Recent activity</h3>${btn("activity", "View all", "", "link")}</div>${log(state.events.slice(0, 4))}</section></aside>`;
}
function hero() {
  const n = own().filter(isReady).length,
    ready = eligible().length;
  return `<section class="hero"><div><div class="eyebrow"><i></i> Pickup summary</div><h1>${n ? `<em>${n} parcel${n === 1 ? "" : "s"}</em> ${ready === n ? "ready for pickup" : "awaiting pickup"}` : own().length ? "Pickup pending review" : "You’re all caught up"}</h1>
 <p>${!n ? (own().length ? "See parcel details for the current hold." : "New deliveries will appear here when they arrive.") : ready ? "Bring your campus ID and pickup QR to the desk." : "Track your requests or revoke access in Friend pickups."}</p>
 <div class="actions">${ready ? btn("choosePass", "View pickup QR", "qr-code", "highlight") + btn("chooseInvite", "Authorize friend", "user-plus", "ghost") : n ? btn("nav", "Friend pickups", "users", "highlight", "Friend pickups") : btn("points", "Pickup points", "map-pin", "highlight")}</div></div><img class="art" src="/art.svg" alt="" fetchpriority="high"></section>`;
}
function carrier(p) {
  const c = p.carrier.toLowerCase();
  return c === "amazon"
    ? '<b class="logo amazon">a<svg viewBox="0 0 36 10"><path d="M2 1Q17 12 32 2l-3 0m3 0-1 4" fill="none" stroke="#ffac24" stroke-width="2.2" stroke-linecap="round"/></svg></b>'
    : c === "flipkart"
      ? '<b class="logo flip">f</b>'
      : `<b class="logo">${esc(p.carrier[0])}</b>`;
}
function card(p) {
  const id = p.id,
    s = state.user.role == "student",
    own = mine(p);
  const status = p.returned
    ? "Returned"
    : p.status === "HOLD"
      ? "On hold"
      : p.status === "ESCALATED"
        ? "Escalated"
        : p.collected
          ? "Collected"
          : p.friend
            ? p.accepted
              ? "Authorized"
              : "Requested"
            : "Ready";
  const tag = `<span class="tag ${p.collected ? "done" : p.friend || !isReady(p) ? "pending" : ""}">${status}</span>`;
  let actions = controls(p);
  if (s && isReady(p)) {
    if (!p.friend || (!own && p.accepted))
      actions += btn("pass", "Show QR", "qr-code", "passButton", id);
    if (own)
      actions += p.friend
        ? btn("revoke", "Revoke", "user-minus", "", id)
        : btn("invite", "Authorize friend", "user-plus", "", id);
    else
      actions +=
        (p.accepted ? "" : btn("accept", "Accept", "check", "primary", id)) +
        btn("decline", p.accepted ? "Withdraw" : "Decline", "", "", id);
  }
  if (!s && state.user.role == "admin" && p.issue && !p.resolution)
    actions += btn("resolve", "Resolve issue", "flag", "soft", id);
  return `<article class="panel" data-parcel="${id}" data-desk="${p.collected ? "" : esc(p.point)}"><div class="top">${carrier(p)}<div class="grow"><h3>${esc(p.carrier)}</h3><small><span class="tracking">${esc(p.tracking || "Parcel #" + id)}</span>${s ? "" : " · " + esc(p.ownerName || "Unassigned") + " (" + esc(p.owner || "Review") + ")"}</small></div>${tag}</div>
 <div class="meta"><span>${icon("map-pin")}${esc(p.point)}${s ? "" : " · " + esc(p.shelf)}</span><span>${icon("clock-3")}${relative(p.collected || p.arrived)}</span></div>
 ${p.collected ? `<p>Collected by ${esc(p.collectorName)} · ${stamp(p.collected)}</p>` : p.friend ? `<p>${own ? "Pickup by " + esc(p.friendName) : "For " + esc(p.ownerName)} · Expires ${stamp(p.expires)}</p>` : ""}
 ${context(p)}
 ${p.position ? `<p>Queue #${p.position} · ${p.position === 1 ? "Next at the desk" : "About " + (p.position - 1) * 2 + " min wait"} · Check-in expires ${stamp(p.queued + 1800)}</p>` : ""}
 ${p.slot && !p.collected ? `<p>Reserved for ${stamp(p.slot)}</p>` : ""}${p.issue ? "<p>Issue " + (p.resolution ? "resolved" : "open") + "</p>" : ""}
 <div class="actions">${actions}${btn("details", "Details", "chevron-right", "link more", id)}</div></article>`;
}
function list(initial = false) {
  let a = state.parcels,
    student = state.user.role == "student";
  if (page == "History") a = a.filter(closed);
  else if (page === "Review") a = a.filter(needsReview);
  else if (page == "Friend pickups") a = active().filter((p) => p.friend);
  else if (page == "Issues") a = a.filter((p) => p.issue);
  else a = student ? own() : active();
  if (!student && page == "Overview")
    a.sort((x, y) => (x.queued || Infinity) - (y.queued || Infinity));
  if (filter !== "All")
    a = a.filter((p) =>
      filter == "Ready" ? isReady(p) && !p.friend : !!p.friend,
    );
  a = a.filter((p) =>
    [p.carrier, p.tracking, p.ownerName, p.owner, p.point, p.shelf]
      .join(" ")
      .toLowerCase()
      .includes(query.toLowerCase()),
  );
  $("#result").textContent = a.length;
  $("#clear").hidden = !query;
  $("#list").innerHTML =
    a.map(card).join("") ||
    empty(
      query || filter !== "All"
        ? "No matches. Try a different search or filter."
        : page == "Friend pickups"
          ? "No active friend requests"
          : "No parcels here yet",
    );
  motion.sync(initial);
}
function selectFilter() {
  return `<div class="filter">${icon("sliders-horizontal")}<select id="filter" aria-label="Filter by status">${["All", "Ready", "Delegated"].map((f) => `<option ${filter === f ? "selected" : ""} value="${f}">${f === "All" ? "All statuses" : f}</option>`).join("")}</select></div>`;
}
let lastView = "";
function render() {
  const key = state.user.id + page;
  const newView = lastView !== key;
  lastView = key;

  const u = state.user,
    s = u.role == "student",
    sec = u.role == "security",
    inbox = requests().filter((p) => !p.accepted).length;
  const nav = [
    ["Overview", "layout-dashboard"],
    ...(s
      ? [["Friend pickups", "users", inbox]]
      : sec
        ? []
        : [
            [
              "Issues",
              "flag",
              state.parcels.filter((p) => p.issue && !p.resolution).length,
            ],
          ]),
    ["History", "history"],
  ];
  document.body.classList.add("signed");
  const home = page === "Overview";
  const title = home
    ? s
      ? "Overview"
      : sec
        ? "Security desk"
        : "Admin overview"
    : page;
  const user = `<button class="plain user" data-action="account" aria-label="Account menu"><b class="avatar">${initials(u.name)}</b><span class="grow">${esc(u.name)}<small>${cfg.accounts.length ? "Switch demo role" : esc(u.id)}</small></span>${icon("chevrons-up-down")}</button>`;
  const alerts = btn(
    "activity",
    "",
    "bell",
    "plain " + (state.events.some((e) => e.id > u.seen) ? "unread" : ""),
  );
  $("header").innerHTML =
    `<div class="wrap"><div class="identity">${brand}</div>
  <small class="sectionLabel">Workspace</small>
  <nav>${nav.map(([n, i, c]) => `<button aria-current="${page === n ? "page" : "false"}" class="${page === n ? "selected" : ""}" data-action="nav" data-id="${n}">${icon(i)}${n}${count(c)}</button>`).join("")}</nav>
  <div class="tools"><small class="sectionLabel">Campus</small>${btn("points", "Pickup points", "map-pin")}${btn("activity", "Activity", "clock-3")}</div>
  <div class="foot">${btn("guide", "Pickup guide", "circle-help")}</div></div>`;
  const a = active(),
    done = state.parcels.filter((p) => p.collected);
  const metrics = [
    ["Awaiting pickup", a.length],
    ["With friends", a.filter((p) => p.friend).length],
    ["Over 24 hours", a.filter((p) => now() - p.arrived > 86400).length],
    ["Collected", done.length],
  ];
  const focus = document.activeElement?.id === "search",
    pos = focus ? $("#search").selectionStart : 0;
  main.innerHTML = `<div class="row intro"><div><small class="portal">${cfg.university === "CampusDrop" ? "" : esc(cfg.university) + " · "}${s ? "Student" : sec ? "Security" : "Admin"} portal</small><h2>${esc(title)}</h2></div><div class="profile"><span>${icon("calendar-days")}${stamp(now(), { weekday: "short", day: "numeric", month: "short", year: "numeric" })}</span>${themeButton()}${alerts}${user}</div></div>
 ${s && home ? hero() : ""}
 ${!s && home ? `<div class="metrics">${metrics.map(([t, n]) => `<section class="panel"><small>${t}</small><h2>${n}</h2></section>`).join("")}</div>` : ""}
 ${u.role === "admin" ? adminBar() : ""}
 ${sec ? `<div class="actions staff">${btn("register", "Register parcel", "plus", "primary")}${btn("scan", "Verify pickup", "scan-line", "soft")}${btn("deskExpected", "Expected parcels (" + state.expected.length + ")", "calendar-days", "soft")}</div>` : ""}
 ${s && home ? incomingPanel() : ""}
 ${s && home && requests().length ? btn("nav", "Friend pickups (" + requests().length + ")", "inbox", "soft notice", "Friend pickups") : ""}
 ${s && home && own().some((p) => now() - p.arrived > 86400) ? "<p>Reminder · You have parcels waiting for over 24 hours.</p>" : ""}
 <div class="columns"><div class="grow"><div class="row heading"><h2>${home ? (s ? "My parcels" : "Parcel register") : page == "History" ? "Closed parcels" : page == "Issues" ? "Reported issues" : page === "Review" ? "Needs attention" : "Incoming & sent"} <span id="result"></span></h2><div class="actions"><div class="find">${icon("search")}<input id="search" placeholder="Search…" aria-label="Search parcels" value="${esc(query)}"><button id="clear" class="plain" aria-label="Clear search" data-action="clear">${icon("x")}</button></div>${home ? selectFilter() : ""}</div></div>
 <div id="list"></div></div>${side()}</div>`;
  if (newView) {
    enter(main);
    if ($(".hero")) $(".hero").classList.add("arrive");
  }
  const sel = $("#filter");
  if (sel)
    sel.onchange = () => {
      filter = sel.value;
      list();
      enter($("#list"), 4);
    };
  $("#search").oninput = (e) => {
    query = e.target.value;
    list();
  };
  if (focus) {
    $("#search").focus();
    $("#search").setSelectionRange(pos, pos);
  }
  list(newView);
}
const input = (title, name, placeholder = "", max = 50, type = "text") =>
  `<label>${title}<input name="${name}" type="${type}" maxlength="${max}" placeholder="${placeholder}" required></label>`;
const select = (title, name, values) =>
  `<label>${title}<select name="${name}">${values.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join("")}</select></label>`;
const form = (a, html, t, id = "") =>
  `<form data-form="${a}" data-id="${id}">${html}<button class="primary">${t}</button></form>`;
const info = (p) =>
  lines([
    ["Parcel", p.carrier + " · " + (p.tracking || "#" + p.id)],
    ["Pickup point", p.point],
    ["Arrived", stamp(p.arrived)],
  ]);
const studentInput = () =>
  input(
    "Student ID",
    "student",
    cfg.accounts.length ? "e.g. ST102" : "Campus registration number",
  );
const file = (label, kind) =>
  `<label class="file">${icon("image-up")}${label}<input type="file" accept="image/*" data-kind="${kind}"></label>`;
function invite(p) {
  show(
    "Authorize friend",
    info(p) +
      `<p>Your own pass pauses immediately. Only this friend can collect after accepting. You can revoke before handoff.</p>` +
      (cfg.accounts.length
        ? `<div class="suggestions">${cfg.accounts
            .filter(
              ([id, , role]) => role === "student" && id !== state.user.id,
            )
            .map(([id, name]) =>
              btn("chooseStudent", esc(name), "user-plus", "", id),
            )
            .join("")}</div>`
        : "") +
      form(
        "invite",
        studentInput() +
          select(
            "Valid from now",
            "minutes",
            [15, 30, 60, 120].map((v) => [v, v + " minutes"]),
          ),
        "Review request",
        p.id,
      ),
  );
}
async function pass(p) {
  let result = await call("pass", { id: p.id });
  show(
    "Pickup pass",
    `<div class="center"><p>Show this pass and your campus ID to security. Opening a new pass replaces this one.</p><img class="qr" alt="Single-use pickup QR" src="data:image/svg+xml;base64,${result.qr}"><h2>${result.code}</h2><p id="passClock" data-parcel="${p.id}"></p></div>` +
      info(p) +
      lines([["Collector", state.user.name + " · " + state.user.id]]) +
      btn("copy", "Copy code", "copy", "soft wide", result.code),
  );
  function tick() {
    const t = result.valid - now();
    if (t <= 0) {
      show(
        "Pass expired",
        btn("pass", "Request fresh pass", "refresh-cw", "primary wide", p.id),
      );
      return;
    }
    $("#passClock").style.setProperty("--left", Math.min(1, t / 300));
    $("#passClock").classList.toggle("urgent", t < 30);
    $("#passClock").textContent =
      "Single use · " +
      Math.floor(t / 60) +
      ":" +
      String(t % 60).padStart(2, "0") +
      " remaining";
  }
  timer = setInterval(tick, 1000);
  tick();
}
function queue(p) {
  const n = state.queues[p.point];
  return isReady(p) &&
    ((mine(p) && !p.friend) ||
      (!mine(p) && p.accepted && state.user.role === "student"))
    ? btn(
        p.queued ? "leave" : "join",
        p.queued
          ? "Leave queue (#" + p.position + ")"
          : "Join queue · " + n + " waiting",
        "users",
        "wide",
        p.id,
      ) +
        "<small>Check in at the desk for 30 minutes. Estimated 2 min per parcel.</small>"
    : "";
}
function details(p) {
  const owner = mine(p),
    student = state.user.role == "student";
  show(
    "Parcel details",
    info(p) +
      lines([
        [
          "Recipient",
          p.owner ? p.ownerName + " · " + p.owner : "Pending assignment",
        ],
        ["State", p.status],
        ...(isReady(p) ? [["Review deadline", stamp(p.deadline)]] : []),
        ...(p.method ? [["Method", p.method]] : []),
        ["Location", cfg.points[p.point]],
        ...(!student ? [["Shelf", p.shelf]] : []),
        ...(p.collected
          ? [
              ["Collected by", p.collectorName + " · " + p.collector],
              ["Collected", stamp(p.collected)],
            ]
          : p.friend
            ? [
                ["Friend", p.friendName],
                ["Until", stamp(p.expires)],
              ]
            : []),
        ...(p.slot ? [["Reserved", stamp(p.slot)]] : []),
        ...(p.issue
          ? [
              ["Issue", p.issue],
              ["Resolution", p.resolution || "Pending"],
            ]
          : []),
      ]) +
      (!student && !closed(p) && state.user.role === "admin"
        ? btn("correct", "Correct recipient", "user-plus", "wide", p.id)
        : "") +
      queue(p) +
      (owner && isReady(p)
        ? btn("book", "Reserve pickup time", "calendar", "soft wide", p.id)
        : "") +
      ((owner || !student) && (!p.issue || p.resolution)
        ? btn("report", "Report an issue", "flag", "wide", p.id)
        : "") +
      "<h3>Activity</h3>" +
      log(state.events.filter((e) => e.pid == p.id)),
  );
}
function book(p) {
  let slots = [];
  for (
    let t = (Math.floor(now() / 900) + 1) * 900;
    t <= now() + 86400 && t < p.deadline;
    t += 900
  ) {
    let n = state.busy.find((b) => b.point == p.point && b.slot == t)?.n || 0;
    if (n < 5) slots.push([t, stamp(t) + " · " + (5 - n) + " places left"]);
  }
  if (p.slot) slots.unshift([0, "Cancel current reservation"]);
  show(
    "Reserve pickup time",
    info(p) +
      "<p>Optional 15-minute slots. Five reservations per desk per slot. Walk-ins are welcome.</p>" +
      form("book", select("Next 24 hours", "slot", slots), "Save", p.id),
  );
}
function incomingRows(items, desk = false) {
  return items
    .map((e) => {
      const date = e.eta
        ? new Date(e.eta + "T12:00:00").toLocaleDateString("en-IN", {
            day: "numeric",
            month: "short",
            year: "numeric",
          })
        : "Date unknown";
      return `<div class="incomingRow"><div><strong>${esc(e.carrier)}</strong>
    ${desk ? `<p>${esc(e.name)} · ${esc(e.owner)}</p>` : ""}
    <small>${esc(date)} · ${esc(e.tracking || "No tracking ID")}</small></div>
    <div class="actions">${desk ? btn("receiveExpected", "Receive", "", "soft", e.ref) : btn("editExpected", "Edit", "", "soft", e.ref) + btn("cancelExpected", "Cancel", "", "", e.ref)}</div></div>`;
    })
    .join("");
}
function incomingPanel() {
  return `<section class="panel incoming"><div class="row heading"><div><h2>Expected parcels ${count(state.expected.length)}</h2>
  <small>${state.expected.length ? "Waiting for security to confirm arrival." : "Expecting a delivery? Let the gate know."}</small></div>
  ${btn("addExpected", "Add expected parcel", "plus", "primary")}</div>${incomingRows(state.expected)}</section>`;
}
function expectedAction(a, id) {
  const e = state.expected.find((x) => x.ref === id);
  if (a === "deskExpected") {
    show(
      "Expected parcels",
      '<p>Check the recipient and tracking ID on the physical label before receiving a parcel.</p><label>Find a delivery<input type="search" id="findExpected" placeholder="Student, store or tracking ID"></label><div id="incomingResults"></div>',
    );
    const search = $("#findExpected");
    search.oninput = () => {
      const q = search.value.trim().toLowerCase();
      $("#incomingResults").innerHTML =
        incomingRows(
          state.expected.filter((x) =>
            [x.owner, x.name, x.tracking, x.carrier]
              .join(" ")
              .toLowerCase()
              .includes(q),
          ),
          true,
        ) || "<p>No matching deliveries.</p>";
    };
    search.oninput();
    return;
  }
  if (a === "receiveExpected") return register(e);
  if (a === "cancelExpected") {
    show(
      "Cancel expected parcel?",
      `<p>Remove the notice for ${esc(e.carrier)}? Your order with the seller stays active.</p>` +
        form("cancel_expected", "", "Remove notice"),
    );
    $("dialog form").payload = { ref: id };
    return;
  }
  show(
    e ? "Edit expected parcel" : "Add expected parcel",
    "<p>Security will confirm when your parcel reaches campus. Leave unknown details blank.</p>" +
      form(
        "expect",
        input(
          "Store or courier",
          "carrier",
          "Amazon, Flipkart, Blue Dart…",
          30,
        ) +
          '<label>Tracking ID (optional)<input name="tracking" maxlength="50" placeholder="From your shipping label"></label><label>Expected arrival (optional)<input name="eta" type="date"></label>',
        e ? "Save changes" : "Add parcel",
      ),
  );
  if (e) {
    const f = $("dialog form");
    for (const key of ["carrier", "tracking", "eta"])
      f.elements[key].value = e[key] || "";
    f.payload = { ref: id };
  }
}
function register(expected) {
  show(
    expected ? "Receive expected parcel" : "Register parcel",
    (expected
      ? lines([
          ["Expected by", expected.name + " · " + expected.owner],
          ["Tracking", expected.tracking || "Check physical label"],
        ])
      : "") +
      (cfg.ocr && !expected
        ? file("Read delivery label", "ocr") + '<small id="ocr"></small>'
        : "") +
      form(
        "register",
        '<label>Student ID or verified phone<input name="student" maxlength="40" placeholder="ST101"></label>' +
          (expected
            ? checkBox(
                "labelChecked",
                "I checked the physical label against this student and tracking ID",
                true,
              )
            : checkBox(
                "unknown",
                "Unknown recipient · hold for admin assignment",
              )) +
          checkBox("hold", "Hold for verification or payment clearance") +
          input("Courier", "carrier", "e.g. Amazon", 30) +
          input("Tracking ID", "tracking", "Letters, digits and hyphens") +
          select(
            "Pickup point",
            "point",
            Object.keys(cfg.points).map((l) => [l, l]),
          ) +
          input("Shelf", "shelf", "e.g. A-03", 15),
        "Review parcel",
      ),
  );
  if (expected) {
    const f = $("dialog form");
    f.payload = { ref: expected.ref };
    f.elements.student.value = expected.owner;
    f.elements.student.readOnly = true;
    f.elements.carrier.value = expected.carrier;
    f.elements.tracking.value = expected.tracking || "";
  }
}
function scan() {
  show(
    "Verify pickup",
    `<video playsinline muted hidden></video><div class="actions">${btn("camera", "Scan QR", "camera", "soft")}${file("Upload QR", "qr")}</div><p>Or enter the 12-character code on the pickup pass.</p>` +
      form(
        "verify",
        input("Pass code", "code", "Enter code", 12),
        "Verify pass",
      ),
  );
}
async function verify(code) {
  stop();
  let v = await call("verify", { code });
  show(
    "Check campus ID",
    '<span class="tag">' +
      (v.delegated ? "Friend pickup" : "Personal pickup") +
      "</span>" +
      lines([
        ["Collector", v.name],
        ["Campus ID", v.student],
        ["Parcel", v.carrier + " · " + v.tracking],
        ["Pickup point", v.point],
        ["Shelf", v.shelf],
      ]) +
      form(
        "collect",
        '<label class="check"><input required type="checkbox" name="checked">I checked the physical campus ID and matched the parcel.</label>',
        "Confirm handoff",
        v.id,
      ),
  );
  $("dialog form").payload = { id: v.id, student: v.student, code };
}
function draw(src, w, h) {
  let c = document.createElement("canvas"),
    scale = Math.min(1, 1500 / Math.max(w, h));
  c.width = w * scale;
  c.height = h * scale;
  c.getContext("2d").drawImage(src, 0, 0, c.width, c.height);
  return c;
}
function decode(c) {
  let im = c.getContext("2d").getImageData(0, 0, c.width, c.height);
  return jsQR(im.data, im.width, im.height)?.data;
}
async function camera() {
  stop();
  let video = $("video");
  await loadScanner();
  if (!video?.isConnected) return;
  if (!navigator.mediaDevices)
    throw Error("Use localhost or HTTPS for camera access, or upload a QR.");
  let media = await navigator.mediaDevices.getUserMedia({
    video: { facingMode: { ideal: "environment" } },
  });
  if (!video.isConnected || !modal.open) {
    media.getTracks().forEach((t) => t.stop());
    return;
  }
  stream = media;
  video.srcObject = stream;
  video.hidden = false;
  await video.play();
  timer = setInterval(() => {
    if (!video.videoWidth) return;
    const code = decode(draw(video, video.videoWidth, video.videoHeight));
    if (code) {
      video.hidden = true;
      verify(code).catch(fail);
    }
  }, 240);
}
document.onchange = async (e) => {
  let f = e.target.files?.[0];
  if (!f) return;
  try {
    let img = await createImageBitmap(f),
      c = draw(img, img.width, img.height);
    img.close();
    if (e.target.dataset.kind == "qr") {
      await loadScanner();
      if (!e.target.isConnected) return;
      let code = decode(c);
      if (!code) throw Error("No QR detected. Try the pass code.");
      await verify(code);
    } else {
      $("#ocr").textContent = "Reading…";
      let { text } = await call("label", {
        image: c.toDataURL("image/jpeg", 0.84).split(",")[1],
      });
      if (!e.target.isConnected) return;
      $("#ocr").textContent =
        "Check the extracted text before saving · " + text;
      let form = $("dialog form").elements;
      form.tracking.value =
        text.match(/(?:AWB|tracking(?: ID)?)\s*[:#-]?\s*([\w-]{4,})/i)?.[1] ||
        "";
      form.student.value = text.match(/\bST\d{3,}\b/i)?.[0] || "";
      form.carrier.value =
        text.match(/Amazon|Flipkart|Myntra|Blue Dart|Delhivery/i)?.[0] || "";
    }
  } catch (err) {
    fail(err);
  } finally {
    e.target.value = "";
  }
};
async function action(a, id) {
  const p = state?.parcels.find((p) => p.id == id);
  if (a.endsWith("Expected")) return expectedAction(a, id);
  switch (a) {
    case "showSignUp":
      return signUp();
    case "showSignIn":
      return signIn();
    case "Close":
      return closeModal();
    case "account":
      return show(
        cfg.accounts.length ? "Switch demo role" : "Your account",
        accountList() +
          (!cfg.accounts.length && state.user.role === "admin"
            ? btn("changePassword", "Change password", "", "wide soft") : "") +
          btn("logout", "Sign out", "log-out", "wide"),
      );
    case "logout":
      await call("logout");
      closeModal();
      return signIn();
    case "login":
      return login({ id });
    case "nav":
      page = id;
      filter = "All";
      query = "";
      render();
      scrollTo(0, 0);
      return;
    case "theme": {
      const t = theme() === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = t;
      localStorage.setItem("cd-theme", t);
      const b = $("[data-action=theme]");
      b.outerHTML = themeButton();
      $("[data-action=theme]").focus({ preventScroll: true });
      return;
    }
    case "clear":
      $("#search").value = query = "";
      list();
      $("#search").focus();
      return;
    case "guide":
      return show(
        "Pickup guide",
        `<h3>Collect your parcel</h3><p>Open Show QR on the parcel. Take your campus ID and current pass to the listed desk. The pass expires after five minutes.</p><h3>Send a friend</h3><p>Choose Authorize friend and confirm their student ID. Your own pass is suspended. Your friend accepts under Friend pickups, then shows their pass and campus ID. You can revoke before collection.</p><h3>Plan a visit</h3><p>Open a parcel to reserve a time, join a queue at the desk or report an issue. Check History for proof of collection.</p>` +
          btn("points", "Check pickup points", "map-pin", "primary wide"),
      );
    case "points":
      return show(
        "Pickup points",

        Object.keys(cfg.points).map(locationRow).join("") +
          "<p>Select a desk to see its queue and parcels.</p>",
      );
    case "point": {
      const n = state.queues[id],
        parcels = active().filter((x) => x.point === id);
      return show(
        id,
        lines([
          ["Location", cfg.points[id]],
          ["Waiting", n + " parcels"],
          ["Estimated wait", n ? n * 2 + " min" : "No queue"],
        ]) +
          "<p>Allow about two minutes per parcel. Bring your campus ID and pickup pass.</p>" +
          (parcels.length
            ? "<h3>Awaiting pickup</h3>" +
              parcels
                .map((x) =>
                  btn(
                    "details",
                    esc(x.carrier + " · " + (x.tracking || "#" + x.id)),
                    "package",
                    "wide",
                    x.id,
                  ),
                )
                .join("")
            : ""),
      );
    }
    case "activity":
      show("Activity", log(state.events));
      await call("seen");
      await refresh();
      return;
    case "chooseInvite":
    case "choosePass": {
      const next = a == "chooseInvite" ? "invite" : "pass";
      if (eligible().length == 1) return action(next, eligible()[0].id);
      return show(
        "Choose a parcel",
        eligible()
          .map((p) =>
            btn(
              next,
              esc(p.carrier + " · " + p.tracking),
              "package",
              "wide",
              p.id,
            ),
          )
          .join(""),
      );
    }
    case "join":
    case "leave":
      return change(
        a,
        { id: p.id },
        a === "join" ? "Checked in for 30 minutes" : "Left queue",
      );
    case "chooseStudent": {
      const field = $("dialog input[name=student]");
      field.value = id;
      modal
        .querySelectorAll(".suggestions button")
        .forEach((b) =>
          b.setAttribute("aria-pressed", String(b.dataset.id === id)),
        );
      field.oninput = () =>
        modal
          .querySelectorAll(".suggestions button")
          .forEach((b) =>
            b.setAttribute(
              "aria-pressed",
              String(b.dataset.id === field.value.toUpperCase()),
            ),
          );
      return;
    }
    case "edit": {
      const payload = $("dialog form").payload;
      if (payload.id) invite(state.parcels.find((x) => x.id === payload.id));
      else register(state.expected.find((e) => e.ref === payload.ref));
      for (const [key, value] of Object.entries(payload)) {
        const field = $("dialog form").elements.namedItem(key);
        if (field) {
          if (field.type === "checkbox") field.checked = !!value;
          else field.value = value;
        }
      }
      return;
    }
    case "invite":
      return invite(p);
    case "pass":
      return pass(p);
    case "details":
      return details(p);
    case "book":
      return book(p);
    case "report":
    case "resolve": {
      let resolve = a == "resolve";
      return show(
        resolve ? "Resolve issue" : "Report an issue",
        info(p) +
          (resolve ? lines([["Issue", p.issue]]) : "") +
          form(
            a,
            input(
              resolve ? "Resolution" : "What happened?",
              resolve ? "resolution" : "issue",
              "",
              300,
            ),
            resolve ? "Resolve" : "Send report",
            id,
          ),
      );
    }
    case "accept":
    case "decline":
    case "revoke":
      show(
        a == "accept"
          ? "Accept pickup?"
          : a == "revoke"
            ? "Revoke authorization?"
            : "Decline pickup?",
        info(p) +
          lines([
            ["Owner", p.ownerName],
            ["Friend", p.friendName],
            ["Expires", stamp(p.expires)],
          ]) +
          form(a, "", "Confirm " + a, id),
      );
      $("dialog form").payload = { delegation: p.delegation };
      return;
    case "register":
      return register();
    case "scan":
      return scan();
    case "camera":
      return camera();
    default:
      return operations(a, p, id);
    case "copy":
      await navigator.clipboard.writeText(id);
      if ($("dialog [data-action=copy]"))
        $("dialog [data-action=copy]").innerHTML =
          icon("check") + "Code copied";
      return;
  }
}
document.addEventListener("keydown", (e) => {
  if (
    e.key === "/" &&
    !modal.open &&
    !e.ctrlKey &&
    !e.metaKey &&
    !["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName) &&
    $("#search")
  ) {
    e.preventDefault();
    $("#search").focus();
  }
  if (e.key === "Escape" && e.target.id === "search") action("clear");
});
document.onclick = (e) => {
  const card = e.target.closest("[data-parcel]");
  if (card && !e.target.closest("button") && !window.getSelection().toString())
    return action("details", card.dataset.parcel).catch(fail);

  let b = e.target.closest("[data-action]");
  if (!b) return;
  b.disabled = true;
  action(b.dataset.action, b.dataset.id)
    .catch(fail)
    .finally(() => (b.disabled = false));
};
document.onsubmit = async (e) => {
  e.preventDefault();
  let f = e.target,
    a = f.dataset.form,
    d = { ...Object.fromEntries(new FormData(f)), ...f.payload },
    b = f.querySelector("button");
  if (b.disabled) return;
  b.disabled = true;
  try {
    if (f.dataset.id) d.id = +f.dataset.id;
    if (a === "change_password") {
      if (d.password !== d.repeat) throw Error("New passwords do not match.");
      await call(a, { current: d.current, password: d.password });
      closeModal();
      signIn();
      return toast("Password changed. Sign in again.");
    }
    if (a === "login") {
      try {
        return await login(d);
      } catch (error) {
        if (error.retry > 0) {
          sessionStorage.setItem("retry:" + d.id.trim().toUpperCase(), Date.now() + error.retry * 1000);
        } else {
          f.querySelector("[role=status]").textContent = error.message;
        }
        f.elements.namedItem("password").value = "";
        return;
      }
    }
    if (a === "activate") {
      token = sessionStorage.keyCD = (await call("activate", d)).token;
      page = "Overview";
      query = "";
      filter = "All";
      await refresh();
      updates();
      return toast("Password set");
    }
    if ((a === "create" || a === "reset_code") && !cfg.accounts.length) {
      d.checked = d.checked === "on";
      const res = await call(a, d);
      closeModal();
      await refresh();
      if (!res.code) return toast("Account created");
      return show(
        "One-time code",
        lines([["Campus ID", res.student]]) +
          `<label>Give only to the verified ID holder<input readonly value="${esc(res.code)}" onclick="this.select()"></label><p>Valid for 15 minutes. This code is shown only once. Choose Activate account on the sign-in page.</p>` +
          btn("Close", "Done", "", "primary wide"),
      );
    }
    if (a == "verify") return await verify(d.code.trim());
    if (d.checked) d.checked = d.checked === "on";
    if (a === "register") {
      d.labelChecked = d.labelChecked === "on";
      d.unknown = d.unknown === "on";
      d.hold = d.hold === "on";
    }
    if (a === "correct") {
      const owner = await call("lookup", { student: d.student });
      show(
        "Confirm assignment",
        lines([
          ["Recipient", owner.name + " · " + owner.id],
          ["Reason", d.reason],
        ]) + form("savecorrect", "", "Confirm and hold"),
      );
      $("dialog form").payload = { ...d, student: owner.id };
      return;
    }
    if (a == "register" || a == "invite") {
      let student = d.unknown
        ? { id: "", name: "Unassigned" }
        : await call("lookup", { student: d.student });
      d.student = student.id;
      if (!f.isConnected) return;
      if (a == "invite" && student.id === state.user.id)
        throw Error("Choose a different student.");
      if (d.minutes) d.minutes = +d.minutes;
      show(
        "Confirm " + (a == "invite" ? "friend" : "registration"),
        lines([
          ["Student", student.name + " · " + student.id],
          ...(a == "invite"
            ? [["Duration", d.minutes + " minutes"]]
            : [
                ["Courier", d.carrier],
                ["Tracking ID", d.tracking],
                ["Desk", d.point + " · " + d.shelf],
                ["Status", d.hold || d.unknown ? "On hold" : "Ready"],
              ]),
        ]) +
          form(
            "save" + a,
            "",
            a == "invite" ? "Send request" : "Register parcel",
          ) +
          btn("edit", "Edit details", "", "wide"),
      );
      $("dialog form").payload = d;
      return;
    }
    if (a == "book") d.slot = +d.slot;
    await change(
      a.replace(/^save/, ""),
      d,
      {
        saveinvite: "Pickup request sent",
        expect: d.ref ? "Expected parcel updated" : "Expected parcel added",
        cancel_expected: "Notice removed",
        saveregister: "Parcel registered",
        collect: "Handoff confirmed",
        manual: "Handoff confirmed",
        override: "Request sent to administrator",
        approve: "Approved for this guard",
        release: "Cleared for pickup",
        return: "Return recorded",
        savecorrect: "Assigned and held for review",
        create: "Account created",
        toggle: "Access updated",
        point: "Desk saved",
        revoke: "Authorization revoked",
        accept: "Pickup accepted",
        decline: "Pickup declined",
        book: "Reservation updated",
        report: "Issue sent to admin",
        resolve: "Issue resolved",
      }[a],
    );
  } catch (err) {
    fail(err);
  } finally {
    b.disabled = false;
    if (a === "login" && f.isConnected && f.updateTimer) {
      if (sessionStorage.getItem("retry:" + d.id.trim().toUpperCase())) f.updateTimer();
    }
  }
};
async function start() {
  cfg = await (await fetch("/api/config")).json();
  if (token) {
    await refresh();
    updates();
  } else if (cfg.accounts.length) await login({ id: "ST101" });
  else signIn();
}
start().catch(fail);
let polls = 0;
setInterval(() => {
  if (token && !document.hidden && (!streaming || ++polls % 3 === 0))
    refresh(true).catch(fail);
}, 4000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && token) refresh(true).catch(fail);
});
