// Review desk, administration and notification controls.
const isReady = (p) => p.status === "READY";
const closed = (p) => !!(p.collected || p.returned);
const needsReview = (p) =>
  !!(p.approval || (!closed(p) && !isReady(p)) || (p.issue && !p.resolution));
function controls(p) {
  const staff = state.user.role !== "student",
    admin = state.user.role === "admin";
  if (!staff) return "";
  let html = "";
  if (p.approval) {
    if (admin && p.approval === "PENDING")
      html += btn("review", "Review request", "flag", "primary", p.id);
    if (p.guard === state.user.id && p.approval === "APPROVED")
      html += btn("manual", "Confirm ID & handoff", "check", "primary", p.id);
  } else if (!admin && isReady(p) && (!p.friend || p.accepted)) {
    html += btn("override", "No phone", "users", "", p.id);
  }
  if (!admin && p.canClear)
    html += btn("release", "Clear for pickup", "check", "primary", p.id);
  if (admin && !isReady(p) && !closed(p) && (!p.issue || p.resolution)) {
    if (p.owner)
      html += btn("release", "Clear for pickup", "check", "primary", p.id);
    else html += btn("correct", "Assign student", "user-plus", "soft", p.id);
    html += btn("return", "Return to courier", "", "", p.id);
  }
  return html;
}
function context(p) {
  return (
    (p.approval
      ? `<p class="attention">Emergency pickup · ${esc(p.approval.toLowerCase())} · Until ${stamp(p.approval_until)}</p>`
      : "") +
    (p.status === "ESCALATED"
      ? '<p class="attention">Unclaimed for 48 hours. Pickup paused for admin review.</p>'
      : p.status === "HOLD"
        ? state.user.role === "security"
          ? p.canClear
            ? '<p class="attention">Check the recipient, label and any pickup restrictions before clearing.</p>'
            : '<p class="attention">On hold for administrator review.</p>'
          : '<p class="attention">Collection paused. Verify the recipient and resolve any open issue.</p>'
        : p.returned
          ? `<p>Returned to courier · ${stamp(p.returned)}</p>`
          : "")
  );
}
function adminBar() {
  return `<div class="actions staff">${btn("nav", "Review queue (" + state.parcels.filter(needsReview).length + ")", "flag", "primary", "Review")}${btn("audit", "Audit log", "history")}${btn("users", "Accounts", "users")}${btn("pointForm", "Manage desks", "map-pin")}</div>`;
}
const checkBox = (name, title, required = false) =>
  `<label class="check"><input type="checkbox" name="${name}" ${required ? "required" : ""}>${title}</label>`;
const reason = () =>
  input("Reason", "reason", "Add a short note for the audit log", 250);
async function operations(a, p, id) {
  const confirmAdmin = () => input("Your current administrator password", "current", "", 128, "password");
  const identity = () =>
    lines([
      ["Owner", p.ownerName || "Unassigned"],
      ["Collector", p.friendName || p.ownerName],
      ["Campus ID", p.friend || p.owner],
      ["Shelf", p.shelf],
    ]);
  const idCheck = () =>
    checkBox(
      "checked",
      "I matched the physical campus ID with the authorized collector.",
      true,
    );
  switch (a) {
    case "override":
      show(
        "Request emergency pickup",
        info(p) +
          identity() +
          "<p>For a dead or missing phone. Keep the parcel at the desk until a separate admin approves. This request lasts up to 10 minutes.</p>" +
          form(
            a,
            input("Re-enter collector ID", "student") + reason() + idCheck(),
            "Send for approval",
            id,
          ),
      );
      break;
    case "review":
      show(
        "Review emergency pickup",
        info(p) +
          identity() +
          lines([
            ["Requested by", p.guard],
            ["Reason", p.reason],
            ["Valid until", stamp(p.approval_until)],
          ]) +
          form(
            "approve",
            checkBox(
              "reviewed",
              "I verified the identity check and reason.",
              true,
            ),
            "Approve request",
            id,
          ) +
          btn("reject", "Reject request", "", "wide", id),
      );
      $("dialog form").payload = { override_id: p.override_id };
      $("dialog [data-action=reject]").dataset.request = p.override_id;
      break;
    case "reject":
      return change(
        "reject",
        {
          id: p.id,
          override_id: +$("dialog [data-action=reject]").dataset.request,
        },
        "Request rejected",
      );
    case "manual":
      show(
        "Final identity check",
        info(p) +
          identity() +
          lines([["Reason", p.reason]]) +
          form(a, idCheck(), "Confirm handoff", id),
      );
      $("dialog form").payload = {
        override_id: p.override_id,
        student: p.nominee,
      };
      break;
    case "correct":
      show(
        "Assign recipient",
        info(p) +
          "<p>Previous authorizations will be cancelled. The parcel will stay on hold until cleared.</p>" +
          form(a, studentInput() + reason(), "Review recipient", id),
      );
      break;
    case "return":
    case "release":
      show(
        a === "release"
          ? "Clear for pickup · 48 hours"
          : "Return parcel to courier",
        info(p) +
          form(
            a,
            reason() +
              checkBox(
                "checked",
                a === "release"
                  ? "I checked the recipient and any courier or payment restrictions."
                  : "I confirmed the physical return to the courier.",
                true,
              ),
            a === "release" ? "Release hold" : "Record return",
            id,
          ),
      );
      break;
    case "users": {
      const result = await call("users");
      show(
        "Campus accounts",
        btn("create", "Add account", "user-plus", "primary wide") +
          result.users
            .map(
              (u) =>
                `<div class="line"><span class="grow">${esc(u.name)}<small>${esc(u.id)} · ${esc(u.role)}</small></span>${u.id === state.user.id ? "You" : (!cfg.accounts.length && u.enabled ? btn(u.role === "admin" ? "resetAdmin" : "resetCode", "Reset", "", "soft", u.id) : "") + btn(!cfg.accounts.length && u.role === "admin" ? (u.enabled ? "disableAdmin" : "enableAdmin") : "toggle", u.enabled ? "Disable" : "Enable", "", "", u.id)}</div>`,
            )
            .join(""),
      );
      break;
    }
    case "create":
      show(
        "New campus account",
        form(
          a,
          input("Name", "name") +
            input("Campus ID", "student") +
            select(
              "Role",
              "role",
              ["student", "security", "admin"].map((r) => [r, r]),
            ) +
            (cfg.accounts.length
              ? ""
              : `<label>Verified email (optional)<input type="email" maxlength="160" name="email"></label><div id="credential"></div>` +
                checkBox(
                  "checked",
                  "I verified the campus ID and assigned role",
                  true,
                )) +
            '<label>Verified phone (optional)<input name="phone" pattern="[0-9]{7,15}" inputmode="numeric"></label>',
          "Create account",
        ),
      );
      if (!cfg.accounts.length) {
        const role = $("dialog select[name=role]");
        role.onchange = () =>
          ($("#credential").innerHTML =
            role.value === "student"
              ? "<p>You’ll receive a code so the student can choose their own password.</p>"
              : role.value === "admin"
                ? "<p>Give the verified administrator the one-time code to set their own password.</p>" + confirmAdmin()
                : input(
                  "Staff password",
                  "password",
                  "12–128 characters",
                  128,
                  "password",
                ));
        role.onchange();
      }
      break;
    case "changePassword":
      show("Change password", form("change_password",
        confirmAdmin() +
        input("New password", "password", "12–128 characters", 128, "password") +
        input("Repeat new password", "repeat", "", 128, "password") +
        "<p>This signs you out on all devices.</p>", "Change password"));
      break;
    case "disableAdmin":
    case "enableAdmin": {
      const disable = a === "disableAdmin";
      show(disable ? "Disable administrator" : "Enable administrator",
        lines([["Campus ID", id]]) + form("toggle", confirmAdmin() +
          checkBox("confirmed", disable ? "Revoke access and sign out this administrator" :
            "Restore administrator access for this verified person", true), "Confirm"));
      $("dialog form").payload = { student: id, expected: disable ? 1 : 0 };
      break;
    }
    case "resetAdmin":
    case "resetCode":
      show(
        "Issue a new code",
        lines([["Campus ID", id]]) +
          form(
            "reset_code",
            (a === "resetAdmin" ? confirmAdmin() : "") + checkBox(
              "checked",
              "I verified this ID. Sign out the account and replace its password with a temporary code.",
              true,
            ),
            "Issue code",
          ),
      );
      $("dialog form").payload = { student: id };
      break;
    case "toggle":
      show(
        "Change access",
        lines([["Campus ID", id]]) +
          form(
            a,
            checkBox(
              "confirmed",
              "Change the sign-in access of this account",
              true,
            ),
            "Confirm access change",
          ),
      );
      $("dialog form").payload = { student: id };
      break;
    case "pointForm":
      show(
        "Collection desks",
        lines(Object.entries(cfg.points)) +
          form(
            "point",
            input("New or existing desk name", "point", "", 40) +
              input("Directions", "description", "", 90),
            "Save desk",
          ),
      );
      break;
    case "audit": {
      const { logs } = await call("audit", id ? { before: +id } : {});
      show(
        "Audit log",
        logs
          .map(
            (e) =>
              `<div class="auditEntry"><small>${stamp(e.ts)} · ${esc(e.actor)} · ${e.pid ? "#" + e.pid : "System"}</small><strong>${esc(e.action)}</strong><p>${esc(e.detail)}</p></div>`,
          )
          .join("") +
          (logs.length === 100
            ? btn("audit", "Older records", "", "wide", logs.at(-1).id)
            : "<p>End of log</p>"),
      );
      break;
    }
  }
}

let streamAbort,
  streaming = false;
async function updates() {
  streamAbort?.abort();
  const ctl = (streamAbort = new AbortController());
  const key = token;
  streaming = false;
  while (key && key === token && !ctl.signal.aborted) {
    try {
      const res = await fetch("/api/stream", {
        headers: { Authorization: key },
        signal: ctl.signal,
      });
      if (!res.ok) throw Error("Reconnecting");
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let tail = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done || key !== token) break;
        tail += value;
        const parts = tail.split("\n\n");
        tail = parts.pop();
        for (const msg of parts)
          if (msg.startsWith("data:")) {
            streaming = true;
            if (!document.hidden) await refresh(true);
          }
      }
    } catch (e) {
      if (ctl.signal.aborted) return;
    }
    if (ctl.signal.aborted) return;
    streaming = false;
    await new Promise((r) => setTimeout(r, 4000));
  }
}
