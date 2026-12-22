const el = (id) => document.getElementById(id);
const node = (tag, text = "") => {
  const n = document.createElement(tag);
  n.textContent = text;
  return n;
};
const sample = () =>
  [
    ["Studio services agreement", "Clara Silva", "delivered"],
    ["Office lease renewal", "Daniel Park", "completed"],
    ["Mutual NDA", "Leo Costa", "sent"],
    ["Photography release", "Maya Chen", "completed"],
    ["Supplier agreement", "Rui Santos", "declined"],
    ["Consulting proposal", "Ana Lima", "sent"],
    ["Design license", "Maya Chen", "completed"],
  ].map(([title, name, status], i) => ({
    title,
    name,
    status,
    id: "DEMO-" + (1048 - i),
    email: name.split(" ")[0].toLowerCase() + "@example.com",
    updated: new Date(Date.now() - (i + 1) ** 2 * 3600000).toISOString(),
  }));
let rows = [],
  demo = false;
const statuses = [
  "sent",
  "delivered",
  "completed",
  "declined",
  "voided",
  "pending",
];
for (const s of statuses) el("filter").add(new Option(s, s));
function render() {
  const count = (...states) =>
    rows.filter((r) => states.includes(r.status)).length;
  el("metrics").replaceChildren(
    ...Object.entries({
      envelopes: rows.length,
      "awaiting signature": count("sent", "delivered"),
      completed: count("completed"),
      "needs review": count("pending", "declined", "voided"),
    }).map(([label, num]) => {
      const a = node("article", label);
      a.append(node("b", num));
      return a;
    }),
  );
  const list = el("list"),
    term = el("query").value.toLowerCase(),
    state = el("filter").value;
  const shown = rows.filter(
    (r) =>
      (!state || state === r.status) &&
      [r.title, r.name, r.email, r.id].join(" ").toLowerCase().includes(term),
  );
  const head = node("div");
  head.className = "row";
  for (const label of ["document", "signer", "status", "updated", ""])
    head.append(node("span", label));
  list.replaceChildren(head);
  for (const r of shown) {
    const row = node("button");
    row.className = "row";
    const title = node("span", r.title || "Unconfirmed upload"),
      who = node("span", r.name || "—"),
      badge = node("i", r.status);
    title.append(node("small", r.id));
    who.append(node("small", r.email));
    badge.className = r.status;
    row.append(
      title,
      who,
      badge,
      node(
        "span",
        new Date(r.updated).toLocaleDateString("en-GB", {
          day: "numeric",
          month: "short",
          year: "numeric",
        }),
      ),
      node("span", "↗"),
    );
    row.onclick = () => details(r);
    list.append(row);
  }
  if (!shown.length)
    list.append(
      node(
        "p",
        rows.length
          ? "No matches. Try another name or status."
          : "No envelopes yet.",
      ),
    );
  el("count").textContent = shown.length + " of " + rows.length + " records";
}
function openDialog(title, ...items) {
  el("heading").textContent = title;
  el("body").replaceChildren(...items);
  el("modal").showModal();
}
function details(r) {
  openDialog(
    r.title || "Unconfirmed upload",
    ...[
      r.id,
      r.name,
      r.email,
      "status · " + r.status,
      new Date(r.updated).toLocaleString("en-GB", {
        dateStyle: "medium",
        timeStyle: "short",
      }),
    ].map((t) => node("p", t)),
  );
  if (demo && ["sent", "delivered"].includes(r.status)) {
    for (const status of r.status === "sent"
      ? ["delivered", "completed", "declined", "voided"]
      : ["completed", "declined", "voided"]) {
      const button = node("button", "simulate · " + status);
      button.onclick = () => {
        r.status = status;
        r.updated = new Date().toISOString();
        rows = [r, ...rows.filter((x) => x !== r)];
        el("modal").close();
        clearFilters();
      };
      el("body").append(button);
    }
  }
}
function clearFilters() {
  el("query").value = "";
  el("filter").value = "";
  render();
}
el("create").onclick = () => {
  const form = node("form");
  for (const [name, label] of Object.entries({
    title: "Document title",
    name: "Signer name",
    email: "Signer email",
  })) {
    const field = node("label", label),
      input = node("input");
    input.name = name;
    input.required = true;
    input.maxLength = 100;
    input.type = name === "email" ? "email" : "text";
    input.pattern = name === "email" ? ".+@.+[.].+" : ".*[^ ].*";
    field.append(input);
    form.append(field);
  }
  form.append(
    node("p", "Use fictional details. Nothing is sent or saved."),
    node("button", "create simulation"),
  );
  form.onsubmit = (e) => {
    e.preventDefault();
    rows.unshift({
      ...Object.fromEntries(new FormData(form)),
      id: "DEMO-" + (1042 + rows.length),
      updated: new Date().toISOString(),
      status: "sent",
    });
    el("modal").close();
    clearFilters();
  };
  openDialog("new simulation", form);
};
el("reset").onclick = () => {
  rows = sample();
  clearFilters();
};
el("filter").onchange = el("query").oninput = render;
async function start() {
  try {
    const res = await fetch("./data.txt");
    if (!res.ok) throw Error();
    const data = await res.json();
    demo = data === null;
    rows = demo ? sample() : data;
    el("mode").textContent = demo ? "local demo" : "aws · read only";
    el("subtitle").textContent = demo
      ? "Simulated activity. No emails are sent."
      : "DynamoDB snapshot. Refresh to reload.";
    el("create").hidden = el("reset").hidden = !demo;
    render();
  } catch {
    el("mode").textContent = "unavailable";
    el("subtitle").textContent =
      "Could not load envelopes. Check the server and reload.";
    el("query").disabled = el("filter").disabled = true;
  }
}
start();
