"use strict";

const app = document.querySelector("#app");
const dialog = document.querySelector("#editor");
const toast = document.querySelector("#toast");
const filters = { search: "", stage: "", status: "", capacity: "", mode: "", sort: "updated" };
const state = { clients: [], account: null, session: null, page: "dashboard", tab: "overview", more: false, otherAdmin: false };
const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2, minimumFractionDigits: 0 });
const money = paise => currency.format(paise / 100);
const dateLabel = date => date ? date.slice(0, 10).split("-").reverse().join("/") : "—";
const initials = name => name.split(/\s+/).slice(0, 2).map(word => word[0]).join("").toUpperCase();
const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[char]);
const icon = name => '<i data-lucide="' + name + '" aria-hidden="true"></i>';
const brand = '<div class="brand"><div class="logo">' + icon("sun") + '</div><div>DISUN<small>ENERGY</small></div></div>';
const repaint = () => window.lucide?.createIcons();
const button = (action, label, glyph, extra = "") => '<button type="button" class="btn ' + extra + '" data-act="' + action + '">' + (glyph ? icon(glyph) : "") + esc(label) + '</button>';
const iconButton = (action, label, glyph, extra = "") => '<button type="button" class="iconbtn ' + extra + '" data-act="' + action + '" aria-label="' + esc(label) + '" title="' + esc(label) + '">' + icon(glyph) + '</button>';
const badge = (label, color) => '<span class="badge ' + color + '">' + esc(label) + '</span>';
const statuses = ["Paid", "Partially Paid", "Unpaid", "No Contract"];
const stageColors = ["neutral", "amber", "mint", "violet", "blue", "mint", "violet", "blue", "amber", "blue", "mint", "violet", "blue", "mint", "mint", "violet", "mint", "amber", "rose"];
const totals = client => {
  const paid = client.payments.reduce((sum, entry) => sum + entry.amount, 0);
  const spent = client.expenses.reduce((sum, entry) => sum + entry.amount, 0);
  return { paid, spent, outstanding: Math.max(0, client.contract - paid), net: paid - spent };
};
const paymentStatus = (client, paid) => client.contract === 0 ? 3 : paid >= client.contract ? 0 : paid > 0 ? 1 : 2;
const stageBadge = stage => badge(stage, stageColors[state.session.stages.indexOf(stage)] || "neutral");
const current = () => state.clients.find(client => client.id === state.id);
const selected = (value, match) => String(value) === String(match) ? " selected" : "";
const options = (items, value) => items.map(item => {
  const [key, label] = Array.isArray(item) ? item : [item, item];
  return '<option value="' + esc(key) + '"' + selected(key, value) + '>' + esc(label) + '</option>';
}).join("");
const theme = () => document.documentElement.dataset.theme;
const themeButton = () => iconButton("theme", theme() === "dark" ? "Use light mode" : "Use dark mode", theme() === "dark" ? "sun" : "moon");
let toastTimer;
function notify(message) {
  toast.textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toast.textContent = ""; }, 4500);
}

async function api(path, method = "GET", payload) {
  const response = await fetch("/api" + path, { method, ...(payload === undefined ? {} : {
    headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)
  }) });
  const data = await response.json();
  if (response.status === 401 && path !== "/login") {
    state.account = null;
    state.clients = [];
    if (dialog.open) dialog.close();
    render();
  }
  if (!response.ok) throw new Error(data.error || "The request failed.");
  return data;
}

function loginView() {
  const accountInput = state.otherAdmin
    ? '<input class="text-input" name="username" autocomplete="username" required maxlength="64">'
    : '<input class="text-input" name="username" autocomplete="username" value="' + esc(state.session.default) + '" readonly>';
  return '<div class="login"><div class="login-theme">' + themeButton() + '</div><main class="login-card">' + brand +
    '<h1>Sign in</h1><p class="sub">Access the DISUN Energy client workspace.</p>' +
    (state.session.preview ? '<p class="sub">Preview workspace with fictional client records.</p>' : "") +
    '<form id="login-form"><label><span>Username</span>' + accountInput +
    '</label><label><span>Password</span><span class="password"><input class="text-input" id="password" type="password" name="password" required autocomplete="current-password" maxlength="256">' +
    iconButton("password", "Show password", "eye") + '</span></label><p class="error" role="alert"></p><button class="btn primary" type="submit">' + icon("log-in") +
    ' Sign in</button>' + button("other-admin", state.otherAdmin ? "Use default account" : "Use another approved account") + '</form></main></div>';
}

function shell(content, title) {
  const nav = (page, label, glyph) => '<button type="button" class="' + (state.page === page || (state.page === "detail" && page === state.origin) ? "active" : "") +
    '" data-act="' + page + '" aria-label="' + label + '">' + icon(glyph) + '<span>' + label + '</span></button>';
  return '<div class="shell"><aside class="sidebar">' + brand + '<div class="nav-label">WORKSPACE</div><nav class="nav" aria-label="Workspace">' +
    nav("dashboard", "Dashboard", "layout-dashboard") + nav("archive", "Archive", "archive") +
    '</nav><div class="sidefoot"><div class="profile"><div class="avatar">' + esc(initials(state.account)) +
    '</div><div>' + esc(state.account) + '<small>Administrator</small></div></div><button class="signout" data-act="logout">' + icon("log-out") +
    ' Sign out</button></div></aside><div><header class="topbar"><div class="crumb"><span class="muted">Workspace</span><span>' + icon("chevron-right") +
    '</span><strong>' + esc(title) + '</strong></div><div class="tools">' + themeButton() +
    iconButton("logout", "Sign out", "log-out", "mobile-logout") + '<span class="avatar" title="' + esc(state.account) + '">' + esc(initials(state.account)) +
    '</span></div></header><main class="workspace">' + content + '</main></div></div>';
}

function metrics(clients) {
  const summary = clients.reduce((out, client) => {
    const amounts = totals(client);
    out.contract += client.contract;
    for (const key of ["paid", "outstanding", "spent", "net"]) out[key] += amounts[key];
    if (client.stage === "Project Completed") out.completed++;
    if (!client.archived && !["Project Completed", "On Hold", "Cancelled"].includes(client.stage)) out.active++;
    return out;
  }, { contract: 0, paid: 0, outstanding: 0, spent: 0, net: 0, completed: 0, active: 0 });
  const stats = [
    ["Total clients", clients.length, "users", "Includes archived clients"],
    ["Active projects", summary.active, "activity", "Currently underway"],
    ["Completed projects", summary.completed, "circle-check", "Projects closed"],
    ["Total contract value", money(summary.contract), "file-text", "Agreed project value"],
    ["Payments received", money(summary.paid), "wallet", "Collected to date"],
    ["Outstanding payments", money(summary.outstanding), "clock-3", "Remaining to collect"],
    ["Total expenses", money(summary.spent), "receipt", "Recorded project costs"],
    ["Net profit / loss", money(summary.net), "trending-up", "Payments less expenses"]
  ];
  return '<section class="overview" aria-label="Dashboard summary">' + stats.map(([label, value, glyph, note], index) =>
    '<article class="stat ' + (index === 7 ? "hero" : "") + '"><div class="stat-top"><span>' + esc(label) + '</span><span class="stat-icon">' +
    icon(glyph) + '</span></div><div class="stat-value">' + esc(value) + '</div><div class="stat-note">' + esc(note) + '</div></article>').join("") + '</section>';
}

function filteredClients() {
  const query = filters.search.trim().toLocaleLowerCase("en-IN");
  const archive = state.page === "archive";
  const rows = state.clients.filter(client => {
    if (client.archived !== archive || (filters.stage && filters.stage !== client.stage) || (filters.mode && filters.mode !== client.mode)) return false;
    if (filters.capacity && Number(filters.capacity) !== client.capacity) return false;
    if (filters.status && Number(filters.status) !== paymentStatus(client, totals(client).paid)) return false;
    return [client.name, client.place, client.phone, client.consumer].some(field => field.toLocaleLowerCase("en-IN").includes(query));
  });
  return rows.sort((a, b) => {
    if (filters.sort === "name") return a.name.localeCompare(b.name, "en-IN");
    if (filters.sort === "outstanding") return totals(b).outstanding - totals(a).outstanding;
    return b[filters.sort].localeCompare(a[filters.sort]);
  });
}

const listHead = ["Client name", "Place", "Capacity", "Work stage", "Payment status", "Outstanding", "Last updated"];
function listRows(clients) {
  if (!clients.length) return '<tr><td colspan="8"><div class="empty">' + icon("folder-open") + '<strong>No clients found</strong><p>' +
    (state.clients.length && Object.values(filters).some((value, index) => index < 5 && value) ? "Try another search or filter." :
      (state.page === "archive" ? "Archived records will appear here." : "Add a client to get started.")) + '</p></div></td></tr>';
  return clients.map(client => {
    const { paid, outstanding } = totals(client);
    const status = paymentStatus(client, paid);
    const cells = [
      '<a class="client-name" href="#client-' + client.id + '"><span class="avatar client-avatar">' + esc(initials(client.name)) + '</span>' + esc(client.name) + '</a>',
      esc(client.place), esc(client.capacity / 1000) + " kW", stageBadge(client.stage), badge(statuses[status], ["mint", "amber", "rose", "neutral"][status]),
      '<span class="money">' + money(outstanding) + '</span>', dateLabel(client.updated)
    ];
    return '<tr data-client="' + client.id + '">' + cells.map((cell, index) => '<td data-label="' + listHead[index] + '">' + cell + '</td>').join("") +
      '<td aria-hidden="true">' + icon("chevron-right") + '</td></tr>';
  }).join("");
}

function listView() {
  const archive = state.page === "archive";
  const clients = state.clients.filter(client => client.archived === archive);
  const rows = filteredClients();
  const capacities = [...new Set(clients.map(client => client.capacity))].sort((a, b) => a - b);
  const select = (key, label, choices) => '<select class="picker" data-filter="' + key + '" aria-label="' + label + '">' + options(choices, filters[key]) + '</select>';
  const title = archive ? "Archived clients" : "Client dashboard";
  return '<div class="heading"><div><h1>' + title + '</h1><p class="sub">' +
    (archive ? "Review and restore archived client records." : "Track solar projects, client payments, and installation progress.") +
    '</p></div><div class="heading-actions"><a href="/api/export" class="btn">' + icon("download") + ' Export CSV</a>' +
    (archive ? "" : button("new-client", "Add client", "plus", "primary")) + '</div></div>' +
    (state.session.preview ? '<p class="demo">Preview workspace · Fictional client records</p>' : "") +
    (archive ? "" : metrics(state.clients)) +
    '<section class="panel" aria-label="Client directory"><div class="panel-head"><div><h2>' + (archive ? "Archive" : "Client directory") +
    ' <span class="count">' + clients.length + '</span></h2><p class="sub">' +
    (archive ? "Search previously archived projects." : "Find and manage your solar clients.") + '</p></div></div>' +
    '<div class="filters"><label class="search">' + icon("search") +
    '<input type="search" aria-label="Search by name, place, phone or consumer number" data-filter="search" placeholder="Search clients…" value="' + esc(filters.search) + '"></label><div class="filter-pair">' +
    select("stage", "Work stage", [["", "All stages"], ...state.session.stages]) +
    select("status", "Payment status", [["", "All payments"], ...statuses.map((status, index) => [index, status])]) +
    '</div>' + select("sort", "Sort clients", [["updated", "Last updated"], ["created", "Newest created"], ["name", "Name A–Z"], ["outstanding", "Highest outstanding"]]) +
    '<button type="button" class="iconbtn" aria-label="More filters" title="More filters" aria-expanded="' + state.more + '" data-act="more">' + icon("sliders-horizontal") + '</button>' +
    '<div class="toolbar-secondary"' + (state.more ? "" : " hidden") + '>' +
    select("capacity", "Plant capacity", [["", "All capacities"], ...capacities.map(capacity => [capacity, capacity / 1000 + " kW"])]) +
    select("mode", "Payment mode", [["", "All payment modes"], ...state.session.modes]) + button("reset", "Clear filters") + '</div></div>' +
    '<div class="table-scroll mobile-cards"><table><thead><tr>' + listHead.map(label => '<th scope="col">' + label + '</th>').join("") +
    '<th scope="col" aria-label="Open"></th></tr></thead><tbody id="list-rows">' + listRows(rows) +
    '</tbody></table></div><div class="table-foot"><span id="row-count">' + rows.length + ' of ' + clients.length + ' clients</span></div></section>' +
    (archive ? "" : '<button type="button" class="fab" data-act="new-client" aria-label="Add client">' + icon("plus") + '</button>');
}

function detailPairs(pairs) {
  return '<dl class="details">' + pairs.map(([key, value]) => '<div><dt>' + esc(key) + '</dt><dd>' + esc(value || "—") + '</dd></div>').join("") + '</dl>';
}
function section(title, content) {
  return '<section class="panel"><div class="panel-head"><h2>' + title + '</h2></div>' + content + '</section>';
}
function entryList(client, type) {
  const label = type === "payments" ? "payments" : "expenses";
  const entries = client[type];
  const content = entries.length ? '<div class="table-scroll"><table><thead><tr><th>Description</th><th>Date</th><th>Amount</th><th>Actions</th></tr></thead><tbody>' +
    entries.map((entry, index) => '<tr><td>' + esc(entry.label) + '</td><td>' + dateLabel(entry.date) + '</td><td class="money">' + money(entry.amount) + '</td><td>' +
      '<button class="iconbtn" aria-label="Edit entry" data-act="edit-entry" data-index="' + index + '">' + icon("pencil") + '</button> ' +
      '<button class="iconbtn" aria-label="Remove entry" data-act="remove-entry" data-index="' + index + '">' + icon("trash-2") + '</button></td></tr>').join("") +
    '</tbody></table></div>' : '<div class="empty">No ' + label + ' recorded.</div>';
  return '<section class="panel"><div class="panel-head"><h2>' + (type === "payments" ? "Payments" : "Expenses") + '</h2>' + button("add-entry", "Add entry", "plus", "primary") + '</div>' + content + '</section>';
}
function documentList() {
  const docs = state.docs || [];
  const rows = docs.map(doc => '<tr><td><a href="/api/documents/' + doc.id + '">' + esc(doc.name) + '</a></td><td>' + Math.max(1, Math.round(doc.size / 1024)) +
    ' KB</td><td><button class="iconbtn" data-act="remove-doc" data-index="' + doc.id + '" aria-label="Remove document">' +
    icon("trash-2") + '</button></td></tr>').join("");
  return '<section class="panel"><div class="panel-head"><div><h2>Documents</h2><p class="sub">Upload files up to 3 MB each.</p></div>' +
    button("upload", "Upload document", "upload", "primary") + '</div>' +
    (docs.length ? '<div class="table-scroll"><table><thead><tr><th>Document</th><th>Size</th><th>Actions</th></tr></thead><tbody>' +
      rows + '</tbody></table></div>' : '<div class="empty">No documents uploaded.</div>') + '</section>';
}
function detailView() {
  const client = current();
  if (!client) return '<div class="empty"><p>Client record unavailable.</p><p><a href="#dashboard">Return to dashboard</a></p></div>';
  const amounts = totals(client);
  const stageIndex = state.session.stages.indexOf(client.stage);
  const progress = Math.round(Math.min(16, stageIndex) / 16 * 100);
  const paused = stageIndex > 16;
  let content;
  if (state.tab === "overview") {
    content = '<div class="detail-grid">' +
      section("Client information", detailPairs([["Place", client.place], ["Phone", client.phone], ["Consumer number", client.consumer],
        ["Email", client.email], ["Address", client.address], ["Last updated", dateLabel(client.updated)], ["Notes", client.notes]])) +
      section("Plant specifications", detailPairs([["Capacity", client.capacity / 1000 + " kW"], ["Panels", client.panel], ["Inverter", client.inverter]])) +
      section("Financial overview", detailPairs([["Contract value", money(client.contract)], ["Payment mode", client.mode], ["Received", money(amounts.paid)],
        ["Outstanding", money(amounts.outstanding)], ["Expenses", money(amounts.spent)], ["Net profit / loss", money(amounts.net)]])) + '</div>';
  } else if (state.tab === "documents") {
    content = documentList();
  } else {
    content = entryList(client, state.tab);
  }
  return '<a class="detail-link" href="#' + state.origin + '">' + icon("arrow-left") + (state.origin === "archive" ? "Back to archive" : "Back to dashboard") +
    '</a><div class="heading"><div><h1>' + esc(client.name) + '</h1><p class="sub">' + esc(client.place) + ' · ' + (client.capacity / 1000) +
    ' kW' + (client.archived ? ' · Archived' : '') + '</p></div><div class="heading-actions">' + button("toggle-archive", client.archived ? "Restore client" : "Archive client", "archive") +
    button("edit-client", "Edit client", "pencil", "primary") + '</div></div><section class="panel detail-summary"><div class="heading-actions">' +
    stageBadge(client.stage) + '</div><div class="progress-label"><span>Project progress</span><span>' + (paused ? esc(client.stage) : progress + "%") +
    '</span></div>' + (paused ? "" : '<progress class="progress" aria-label="Project progress" max="100" value="' + progress + '"></progress>') +
    '</section><nav class="tabs" aria-label="Client sections">' + ["overview", "documents", "payments", "expenses"].map(tab =>
      '<button data-act="tab" data-tab="' + tab + '"' + (state.tab === tab ? ' aria-current="page" class="selected"' : '') + '>' +
      tab[0].toUpperCase() + tab.slice(1) + '</button>').join("") + '</nav>' + content;
}

function render() {
  app.innerHTML = !state.account ? loginView() :
    state.page === "detail" ? shell(detailView(), "Client details") :
    shell(listView(), state.page === "archive" ? "Archive" : "Dashboard");
  repaint();
}

async function navigate() {
  if (!state.account) return;
  const hash = location.hash.slice(1);
  const match = /^client-(\d+)$/.exec(hash);
  if (match) {
    state.id = Number(match[1]);
    state.origin = current()?.archived ? "archive" : "dashboard";
    state.page = "detail";
    state.tab = "overview";
    state.docs = [];
  } else {
    state.page = hash === "archive" ? "archive" : "dashboard";
  }
  render();
  window.scrollTo(0, 0);
}
function updateList() {
  const rows = filteredClients();
  document.querySelector("#list-rows").innerHTML = listRows(rows);
  const total = state.clients.filter(client => client.archived === (state.page === "archive")).length;
  document.querySelector("#row-count").textContent = rows.length + " of " + total + " clients";
  repaint();
}
function switchTheme() {
  document.documentElement.dataset.theme = theme() === "dark" ? "light" : "dark";
  localStorage.setItem("disun-theme", theme());
  const previous = document.querySelector('[data-act="theme"]');
  previous.outerHTML = themeButton();
  repaint();
  document.querySelector('[data-act="theme"]').focus();
}

function input(label, name, value = "", attrs = "", type = "text") {
  return '<label><span>' + label + '</span><input class="text-input" type="' + type + '" name="' + name + '" value="' + esc(value) + '" ' + attrs + '></label>';
}
function selectField(label, key, choices, value) {
  return '<label><span>' + label + '</span><select class="text-input" name="' + key + '">' + options(choices, value) + '</select></label>';
}
function openModal(title, fields, submit, label) {
  dialog.innerHTML = '<form id="modal-form"><div class="modal-head"><h2 id="modal-title">' + title + '</h2>' + iconButton("close", "Close", "x") +
    '</div><div class="form-grid">' + fields + '</div><p class="error modal-message" role="alert"></p><div class="modal-foot">' +
    button("close", "Cancel") + '<button class="btn primary" type="submit">' + label + '</button></div></form>';
  dialog.setAttribute("aria-labelledby", "modal-title");
  dialog.querySelector("form").addEventListener("submit", event => {
    event.preventDefault();
    runForm(event.currentTarget, async data => {
      await submit(data);
      dialog.close();
      render();
    });
  });
  dialog.showModal();
  repaint();
}

async function runForm(form, submit) {
  const error = form.querySelector(".error");
  const save = form.querySelector('button[type="submit"]');
  save.disabled = true;
  error.textContent = "";
  try {
    await submit(new FormData(form));
  } catch (issue) {
    error.textContent = issue.message;
  } finally {
    save.disabled = false;
  }
}

function storeClient(client) {
  const index = state.clients.findIndex(item => item.id === client.id);
  if (index >= 0) state.clients[index] = client;
  else state.clients.unshift(client);
}
async function saveClient(data) {
  const saved = await api(data.id ? "/clients/" + data.id : "/clients", data.id ? "PUT" : "POST", data);
  storeClient(saved);
  return saved;
}
function editClient(client) {
  const c = client || {};
  const fields = input("Client name", "name", c.name, "required maxlength=180") +
    input("Place", "place", c.place, "required maxlength=180") +
    input("Phone", "phone", c.phone, "maxlength=180", "tel") + input("Consumer number", "consumer", c.consumer, "maxlength=180") +
    input("Email", "email", c.email, "maxlength=180", "email") + input("Address", "address", c.address, "maxlength=4000") +
    input("Plant capacity (kW)", "capacity", c.capacity === undefined ? "" : c.capacity / 1000, 'min="0" max="10000" step="0.001"', "number") +
    input("Contract value (₹)", "contract", c.contract === undefined ? "" : c.contract / 100, 'min="0" max="100000000000" step="0.01"', "number") +
    selectField("Work stage", "stage", state.session.stages, c.stage || state.session.stages[0]) +
    selectField("Payment mode", "mode", state.session.modes, c.mode || "Bank Transfer") +
    input("Panel specifications", "panel", c.panel, "maxlength=180") + input("Inverter specifications", "inverter", c.inverter, "maxlength=180") +
    '<label class="wide"><span>Notes</span><textarea class="text-input" name="notes" rows="3" maxlength="4000">' + esc(c.notes) + '</textarea></label>';
  openModal(client ? "Edit client" : "Add client", fields, async data => {
    const change = { ...c, ...Object.fromEntries(data) };
    change.capacity = Math.round(Number(change.capacity) * 1000);
    change.contract = Math.round(Number(change.contract) * 100);
    const saved = await saveClient(change);
    if (!client) location.hash = "client-" + saved.id;
    notify(client ? "Client updated." : "Client added.");
  }, "Save client");
}

const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
function editEntry(client, index) {
  const type = state.tab;
  const entry = client[type][index] || {};
  openModal(index === undefined ? "Add entry" : "Edit entry",
    input("Description", "label", entry.label, "required maxlength=180") +
    input("Amount (₹)", "amount", entry.amount === undefined ? "" : entry.amount / 100,
      'required min="0.01" max="100000000000" step="0.01"', "number") +
    input("Date", "date", entry.date || today(), "required", "date"),
    async data => {
      const list = [...client[type]];
      const item = { label: data.get("label"), amount: Math.round(Number(data.get("amount")) * 100), date: data.get("date") };
      if (index === undefined) list.push(item);
      else list[index] = item;
      await saveClient({ ...client, [type]: list });
      notify("Entry saved.");
    }, "Save entry");
}

function confirmChange(title, explanation, action, label) {
  openModal(title, '<p class="note wide">' + esc(explanation) + '</p>', action, label);
}
async function refreshDocs(id) {
  const docs = await api("/clients/" + id + "/documents");
  if (id === state.id) state.docs = docs;
}
function uploadDocument(client) {
  openModal("Upload document", '<label class="wide"><span>File (up to 3 MB)</span><input type="file" name="file" class="text-input" required></label>',
    async data => {
      const file = data.get("file");
      if (!file.size || file.size > 3 * 1024 * 1024) throw new Error("Select a file of up to 3 MB.");
      const encoded = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result).split(",")[1]);
        reader.onerror = () => reject(new Error("The file could not be read."));
        reader.readAsDataURL(file);
      });
      await api("/clients/" + client.id + "/documents", "POST", {name:file.name, data:encoded});
      await refreshDocs(client.id);
      storeClient(await api("/clients/" + client.id));
      notify("Document uploaded.");
    }, "Upload");
}

document.addEventListener("input", event => {
  const field = event.target.dataset.filter;
  if (!field) return;
  filters[field] = event.target.value;
  updateList();
});
document.addEventListener("submit", event => {
  if (event.target.id !== "login-form") return;
  event.preventDefault();
  runForm(event.target, async form => {
    const result = await api("/login", "POST", Object.fromEntries(form));
    state.clients = await api("/clients");
    state.account = result.username;
    await navigate();
  });
});
window.addEventListener("hashchange", navigate);
document.addEventListener("click", async event => {
  const control = event.target.closest("[data-act]");
  if (!control) {
    const row = event.target.closest("tr[data-client]");
    if (row && !event.target.closest("a")) location.hash = "client-" + row.dataset.client;
    return;
  }
  const action = control.dataset.act;
  const client = current();
  const index = Number(control.dataset.index);
  try {
    if (action === "theme") switchTheme();
    else if (action === "password") {
      const field = document.querySelector("#password");
      field.type = field.type === "password" ? "text" : "password";
      const label = field.type === "password" ? "Show password" : "Hide password";
      control.setAttribute("aria-label", label);
      control.title = label;
      control.innerHTML = icon(field.type === "password" ? "eye" : "eye-off");
      repaint();
    } else if (action === "other-admin") {
      state.otherAdmin = !state.otherAdmin;
      render();
      document.querySelector(state.otherAdmin ? '[name="username"]' : "#password").focus();
    } else if (action === "logout") {
      await api("/logout", "POST", {});
      state.account = null;
      state.clients = [];
      history.replaceState(null, "", "/");
      render();
    } else if (["dashboard", "archive"].includes(action)) {
      if (state.page !== action) {
        Object.assign(filters, {search:"", stage:"", status:"", capacity:"", mode:"", sort:"updated"});
        location.hash = action;
      }
    } else if (action === "more") {
      state.more = !state.more;
      control.setAttribute("aria-expanded", state.more);
      document.querySelector(".toolbar-secondary").hidden = !state.more;
    } else if (action === "reset") {
      Object.assign(filters, {search:"", stage:"", status:"", capacity:"", mode:"", sort:"updated"});
      render();
    } else if (action === "new-client") editClient();
    else if (action === "edit-client") editClient(client);
    else if (action === "close") dialog.close();
    else if (action === "toggle-archive") {
      const verb = client.archived ? "Restore" : "Archive";
      confirmChange(verb + " client", verb + " " + client.name + "?", async () => {
        await saveClient({...client, archived:!client.archived});
        state.origin = client.archived ? "dashboard" : "archive";
        notify(client.archived ? "Client restored." : "Client archived.");
      }, verb);
    } else if (action === "tab") {
      if (control.dataset.tab === "documents") await refreshDocs(client.id);
      if (state.page === "detail" && state.id === client.id) {
        state.tab = control.dataset.tab;
        render();
        document.querySelector(".tabs .selected")?.focus();
      }
    } else if (action === "add-entry") editEntry(client);
    else if (action === "edit-entry") editEntry(client, index);
    else if (action === "remove-entry") {
      const type = state.tab;
      confirmChange("Remove entry", "Remove this transaction from the client record?", async () => {
        await saveClient({...client, [type]:client[type].filter((_, entryIndex) => entryIndex !== index)});
        notify("Entry removed.");
      }, "Remove entry");
    } else if (action === "upload") uploadDocument(client);
    else if (action === "remove-doc") {
      confirmChange("Remove document", "Permanently remove this file from the client record?", async () => {
        await api("/documents/" + index, "DELETE", {});
        await refreshDocs(client.id);
        storeClient(await api("/clients/" + client.id));
        notify("Document removed.");
      }, "Remove document");
    }
  } catch (error) {
    notify(error.message);
  }
});

async function start() {
  const preference = localStorage.getItem("disun-theme");
  document.documentElement.dataset.theme = preference || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  try {
    state.session = await api("/session");
    state.account = state.session.username;
    if (state.account) {
      state.clients = await api("/clients");
      await navigate();
    } else render();
  } catch (error) {
    app.innerHTML = '<p class="loading" role="alert">' + esc(error.message) + ' Reload the page to try again.</p>';
  }
}
start();
