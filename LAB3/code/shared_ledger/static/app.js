/* The desktop view calls the same authenticated services used by the tests. */
"use strict";

const root = document.getElementById("root");
const modal = document.getElementById("modal");
const keypad = document.getElementById("keypad");
const labels = {
  draft: "草稿", pending: "待审核", approved: "已审核", rejected: "已驳回",
  withdrawn: "已撤回", voided: "已作废", member: "普通成员", reviewer: "审核员",
  admin: "管理员", income: "收入", expense: "支出", success: "成功",
};
const navigation = [
  ["home", "账本总览"], ["entries", "收支记录"], ["review", "审核与更正"],
  ["members", "成员与邀请"], ["stats", "查询统计"], ["budgets", "月度预算"],
  ["settlements", "共同结算"], ["plans", "存钱计划"], ["import", "自动记账"], ["logs", "操作日志"],
];
const state = {
  token: sessionStorage.getItem("ledger-token") || "", user: null, books: [],
  book: sessionStorage.getItem("ledger-book") || "", view: "home", work: null,
};
const pendingRequests = new Map();
let noticeTimer;

function el(tag, attributes = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(attributes)) {
    if (key.startsWith("on")) element.addEventListener(key.slice(2).toLowerCase(), value);
    else if (key === "class") element.className = value;
    else if (key === "text") element.textContent = value;
    else if (value !== null && value !== false) element.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child !== null && child !== undefined) element.append(child instanceof Node ? child : String(child));
  }
  return element;
}

function button(title, callback, style = "") {
  return el("button", {type: "button", class: style, onClick: () => safe(callback)}, title);
}

function cash(cents) {
  const value = (Math.abs(cents) / 100).toLocaleString("zh-CN", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  return `${cents < 0 ? "-" : ""}¥${value}`;
}

function toast(message, error = false) {
  const box = document.getElementById("notice");
  box.textContent = message;
  box.className = error ? "show error" : "show";
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { box.className = ""; }, 5500);
}

async function safe(callback) {
  try { await callback(); } catch (error) { toast(error.message, true); }
}

async function api(path, data) {
  let response;
  try {
    response = await fetch(path, {
      method: "POST", headers: {"Content-Type": "application/json", Authorization: `Bearer ${state.token}`},
      body: JSON.stringify(data),
    });
  } catch (_error) { throw new Error("连接中断。操作可能已完成，请保持原内容重试，系统会核对原请求。"); }
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401) { state.token = ""; sessionStorage.removeItem("ledger-token"); login(); }
    throw new Error(result.error || "操作未完成");
  }
  return result;
}

function query(name, payload = {}) {
  return api("/api/query", {name, payload: {book_id: state.book, ...payload}});
}

async function command(action, payload = {}) {
  const data = ["book.create", "invite.accept"].includes(action) ? {...payload} : {book_id: state.book, ...payload};
  const key = JSON.stringify({action, data});
  if (!pendingRequests.has(key)) pendingRequests.set(key, crypto.randomUUID());
  const result = await api("/api/command", {action, payload: data, request_id: pendingRequests.get(key)});
  pendingRequests.delete(key);
  return result;
}

function field(title, input) { return el("label", {}, title, input); }
function input(value = "", type = "text") { return el("input", {type, value}); }
function select(options, selected = "") {
  const box = el("select");
  for (const [value, title] of options) box.append(el("option", {value}, title));
  box.value = selected;
  return box;
}
function paragraph(value, style = "muted") { return el("p", {class: style}, value); }
function banner(value, style = "") { return el("div", {class: `banner ${style}`}, value); }
function actions(...items) { return el("div", {class: "actions"}, items); }
function row(...items) { return el("div", {class: "form-row"}, items); }
function status(value) { return el("span", {class: `pill ${value}`}, labels[value] || value); }
function panel(title, body, tools = null) {
  return el("section", {class: "panel"}, el("div", {class: "panel-header"}, el("h2", {}, title), tools), body);
}
function body(...items) { return el("div", {class: "panel-body"}, items); }
function empty(message = "当前没有记录") { return el("div", {class: "empty"}, message); }
function table(headings, records) {
  if (!records.length) return empty();
  const head = el("thead", {}, el("tr", {}, headings.map(title => el("th", {}, title))));
  const rows = records.map(values => el("tr", {}, values.map(value =>
    el("td", {class: value && value.nodeType ? "" : "wrap"}, value ?? "—"))));
  return el("div", {class: "table-wrap"}, el("table", {}, head, el("tbody", {}, rows)));
}

function moneyInput(value = "") {
  const box = input(value);
  box.className = "money";
  box.readOnly = true;
  box.inputMode = "none";
  box.placeholder = "点击使用金额键盘";
  box.setAttribute("aria-label", "金额，使用自定义数字键盘");
  box.addEventListener("click", () => openKeypad(box));
  box.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") { event.preventDefault(); openKeypad(box); }
  });
  return box;
}

function openKeypad(target) {
  keypad.replaceChildren();
  let value = target.value;
  const display = el("div", {class: "keypad-display"}, value || "0");
  const error = el("div", {class: "form-error"});
  const pad = el("div", {class: "keypad-grid"});
  function update(key) {
    let candidate = key === "⌫" ? value.slice(0, -1) : (key === "清空" ? "" : value + key);
    if (candidate === ".") candidate = "0.";
    if (candidate.startsWith("0") && candidate.length > 1 && candidate[1] !== ".") candidate = candidate.slice(1);
    if (!/^\d{0,5}(\.\d{0,2})?$/.test(candidate) || Number(candidate) > 20000) {
      error.textContent = "请输入 0 至 20000，最多两位小数";
      return;
    }
    value = candidate;
    display.textContent = value || "0";
    error.textContent = "";
  }
  for (const key of ["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "⌫"]) {
    pad.append(button(key, () => update(key)));
  }
  pad.append(button("清空", () => update("清空")), button("确定", () => {
    target.value = value.endsWith(".") ? value.slice(0, -1) : value;
    keypad.close();
  }, "primary"));
  keypad.append(el("h2", {}, "输入金额"), display, error, pad);
  keypad.showModal();
}

function dialog(title, content, submit, submitTitle = "确认") {
  modal.replaceChildren();
  const form = el("form", {class: "form-grid"});
  const error = el("div", {class: "form-error", role: "alert"});
  const confirm = el("button", {type: "submit", class: "primary"}, submitTitle);
  form.append(content, error, el("div", {class: "dialog-footer"},
    button("取消", () => modal.close()), confirm));
  form.addEventListener("submit", async event => {
    event.preventDefault(); confirm.disabled = true; error.textContent = "";
    try {
      await submit(); modal.close(); await refresh();
    } catch (failure) { error.textContent = failure.message; }
    finally { confirm.disabled = false; }
  });
  modal.append(el("div", {class: "dialog-head"}, el("h2", {id: "dialog-title"}, title),
    button("×", () => modal.close())), form);
  modal.showModal();
}

function readDialog(title, content) {
  modal.replaceChildren(el("div", {class: "dialog-head"}, el("h2", {id: "dialog-title"}, title),
    button("×", () => modal.close())), content);
  modal.showModal();
}

function login(register = false) {
  const username = input(); username.autocomplete = "username";
  const password = input("", "password"); password.autocomplete = register ? "new-password" : "current-password";
  const display = input();
  const error = el("div", {class: "form-error", role: "alert"});
  const submit = el("button", {type: "submit", class: "primary"}, register ? "创建账号" : "登录");
  const form = el("form", {class: "form-grid"}, field("用户名", username),
    register ? field("显示名称", display) : null, field("密码", password), error, submit);
  form.addEventListener("submit", async event => {
    event.preventDefault(); submit.disabled = true;
    try {
      if (register) await api("/api/register", {username: username.value, password: password.value, display_name: display.value});
      const session = await api("/api/login", {username: username.value, password: password.value});
      state.token = session.token;
      sessionStorage.setItem("ledger-token", session.token);
      await refresh();
    } catch (failure) { error.textContent = failure.message; }
    finally { submit.disabled = false; }
  });
  root.replaceChildren(el("div", {class: "login"},
    el("section", {class: "login-story"}, el("div", {class: "brand"}, "共记"),
      el("h1", {}, "一起花的钱，", el("br"), "一起记清楚。"),
      paragraph("每笔收支有归属，每次更正有记录。为一起出发的人，留下一本明白账。")),
    el("div", {class: "login-form"}, el("section", {}, el("h2", {}, register ? "建立你的账号" : "欢迎回来"),
      paragraph("多人共享记账系统"), form, el("div", {class: "login-foot"},
        register ? "已经有账号？ " : "第一次使用？ ", button(register ? "返回登录" : "注册账号", () => login(!register), "text"))))));
}

async function refresh() {
  if (!state.token) { login(); return; }
  state.user = await query("me");
  const invitation = new URL(location.href).searchParams.get("invite");
  if (invitation) {
    try {
      const joined = await command("invite.accept", {token: invitation});
      state.book = joined.book_id; toast("已加入账本，你现在是普通成员");
    } catch (error) { toast(error.message, true); }
    history.replaceState(null, "", "/");
  }
  state.books = await query("books");
  if (!state.books.some(book => book.id === state.book)) state.book = state.books[0]?.id || "";
  sessionStorage.setItem("ledger-book", state.book);
  state.work = state.book ? await query("workbench") : null;
  renderShell();
  await renderView();
}

function renderShell() {
  const selector = select(state.books.map(book => [book.id, book.name]), state.book);
  selector.className = "book-select";
  selector.setAttribute("aria-label", "当前账本");
  selector.addEventListener("change", () => safe(async () => { state.book = selector.value; await refresh(); }));
  const nav = el("nav", {class: "nav", "aria-label": "功能模块"}, navigation.map(([key, title]) =>
    button(title, async () => { state.view = key; renderShell(); await renderView(); }, state.view === key ? "active" : "")));
  const sidebar = el("aside", {class: "sidebar"}, el("div", {class: "brand"}, "共记"),
    el("div", {class: "brand-note"}, "多人共享记账"), nav, el("div", {class: "profile"},
      paragraph(state.user.display_name), paragraph((state.work?.roles || []).map(role => labels[role]).join(" · ")),
      button("退出登录", async () => {
        await api("/api/logout", {}); state.token = ""; state.book = "";
        sessionStorage.removeItem("ledger-token"); login();
      }, "text")));
  root.replaceChildren(el("div", {class: "shell"}, sidebar, el("main", {class: "main"},
    el("header", {class: "topbar"}, selector, el("div", {class: "top-actions"},
      button("加入账本", joinBook), button("＋ 创建账本", createBook), button("刷新", refresh))),
    el("div", {id: "content", class: "content"}))));
}

async function renderView() {
  const page = document.getElementById("content");
  const title = navigation.find(([key]) => key === state.view)?.[1] || "账本总览";
  page.replaceChildren(el("div", {class: "heading"}, el("div", {}, el("h1", {}, title),
    paragraph(state.books.find(book => book.id === state.book)?.name || "创建或加入一本账本，开始记录共同收支"))));
  if (!state.work) { page.append(empty("你还没有账本，可使用上方入口创建或加入")); return; }
  const views = {home, entries: entryList, review: reviewView, members: membersView, stats: statsView,
    budgets: budgetsView, settlements: settlementsView, plans: plansView, import: importView, logs: logsView};
  await views[state.view](page);
}

function createBook() {
  const name = input();
  dialog("创建账本", field("账本名称", name), async () => {
    const result = await command("book.create", {name: name.value}); state.book = result.book_id;
    toast("账本已创建，你是该账本的管理员");
  }, "创建账本");
}

function joinBook() {
  const link = input();
  dialog("加入账本", field("粘贴邀请链接或令牌", link), async () => {
    const result = await command("invite.accept", {token: link.value}); state.book = result.book_id;
    toast("已加入账本");
  }, "加入");
}

function metrics(balance) {
  return el("div", {class: "cards"}, [["当前账面余额", balance.balance_cents, "hero"],
    ["已审核收入", balance.income_cents, ""], ["已审核支出", balance.expense_cents, ""]].map(([title, cents, style]) =>
    el("div", {class: `card ${style}`}, paragraph(title),
      el("div", {class: `metric ${cents < 0 ? "negative" : ""}`}, cash(cents)))));
}

function home(page) {
  page.append(metrics(state.work.balance));
  const latest = state.work.entries.items.slice(0, 7);
  const side = panel("本月预算", body(state.work.budgets.length ? state.work.budgets.slice(0, 2).map(item =>
    el("div", {}, paragraph(item.month), el("h2", {}, `${cash(item.used_cents)} / ${cash(item.cents)}`),
      progress(item.cents ? item.used_cents / item.cents : 1))) : paragraph("尚未设置月度预算"),
    paragraph("只有已审核记录计入余额，待审核支出仍需审核员处理。")));
  page.append(el("div", {class: "split"}, panel("最近收支", recordsTable(latest),
    button("＋ 记一笔", () => entryEditor(), "primary")), side));
  if (state.work.balance.balance_cents < 0) page.append(banner("余额因合法更正为负，系统将保留实际账面结果。新的普通支出需要余额充足。", "warning"));
}

function recordsTable(items) {
  return table(["发生日期", "类别 / 备注", "归属", "金额", "状态", ""], items.map(item => [
    item.occurred_on || "未填写", el("div", {}, el("div", {}, item.category_name || "未分类"),
      el("span", {class: "muted"}, item.note || "")), item.owner_name || "未填写",
    el("span", {class: `amount ${item.kind === "income" ? "positive" : ""}`},
      `${item.kind === "income" ? "+" : "−"}${cash(item.cents || 0)}`), status(item.state),
    button("查看", () => entryDetail(item.id), "small"),
  ]));
}

async function entryList(page) {
  const filters = el("form", {class: "filters"});
  const category = select([["", "全部类别"], ...state.work.categories.map(item => [item.id, `${labels[item.kind]} · ${item.name}`])]);
  const owner = select([["", "全部成员"], ...state.work.members.map(item => [item.id, item.display_name])]);
  const entryState = select([["", "全部状态"], ...Object.entries(labels).filter(([key]) =>
    ["draft", "pending", "approved", "rejected", "withdrawn", "voided"].includes(key))]);
  const start = input("", "date"), end = input("", "date"), minimum = moneyInput(), maximum = moneyInput();
  const results = el("div");
  let offset = 0;
  async function load() {
    const result = await query("entries", {category_id: category.value, owner_id: owner.value,
      state: entryState.value, start: start.value, end: end.value, minimum: minimum.value,
      maximum: maximum.value, offset, limit: 25});
    const previous = button("上一页", async () => { offset -= 25; await load(); }, "small"); previous.disabled = offset === 0;
    const next = button("下一页", async () => { offset += 25; await load(); }, "small"); next.disabled = offset + 25 >= result.total;
    results.replaceChildren(recordsTable(result.items), el("div", {class: "pagination"},
      paragraph(`共 ${result.total} 条`), previous, next));
  }
  filters.append(field("类别", category), field("归属成员", owner), field("状态", entryState),
    field("发生日期起", start), field("发生日期止", end), field("金额下限", minimum), field("金额上限", maximum),
    actions(el("button", {type: "submit", class: "primary"}, "查询"), button("重置", async () => {
      filters.reset(); offset = 0; await load();
    }), button("＋ 新增收支", () => entryEditor())));
  filters.addEventListener("submit", event => { event.preventDefault(); offset = 0; safe(load); });
  page.append(panel("收支明细", el("div", {}, filters, results)));
  await load();
}

function memberChoices(selected = [], historical = false) {
  const controls = state.work.members.filter(item => item.active || historical).map(item => {
    const box = el("input", {type: "checkbox", value: item.id, checked: selected.includes(item.id)});
    return {id: item.id, box, label: el("label", {}, box, item.display_name + (item.active ? "" : "（已退出）"))};
  });
  return {node: el("div", {class: "checks"}, controls.map(item => item.label)),
    value: () => controls.filter(item => item.box.checked).map(item => item.id)};
}

function entryFields(current = null, lockedKind = null) {
  const direction = select([["expense", "支出"], ["income", "收入"]], lockedKind || current?.kind || "expense");
  if (lockedKind) direction.disabled = true;
  const cents = current?.cents;
  const value = moneyInput(cents === undefined || cents === null ? "" : (cents / 100).toFixed(2));
  const categories = select([]);
  const owner = select(state.work.members.filter(item => item.active || item.id === current?.owner_id)
    .map(item => [item.id, item.display_name]), current?.owner_id || state.work.member_id);
  const date = input(current?.occurred_on || new Date().toLocaleDateString("en-CA"), "date");
  const note = el("textarea", {maxlength: "500"}, current?.note || "");
  const participants = memberChoices(current?.participants || state.work.members.filter(item => item.active).map(item => item.id), Boolean(current));
  const participationField = field("支出参与成员", participants.node);
  function updateCategories() {
    const available = state.work.categories.filter(item => item.kind === direction.value && (item.active || item.id === current?.category_id));
    categories.replaceChildren(...available.map(item => el("option", {value: item.id}, item.name)));
    if (available.some(item => item.id === current?.category_id)) categories.value = current.category_id;
    participationField.hidden = direction.value === "income";
  }
  direction.addEventListener("change", updateCategories); updateCategories();
  return {
    node: el("div", {class: "form-grid"}, row(field("收支方向", direction), field("金额（元）", value)),
      row(field("类别", categories), field("归属成员", owner)), field("发生日期", date), participationField, field("备注", note)),
    value: () => ({kind: direction.value, amount: value.value, category_id: categories.value,
      owner_id: owner.value, occurred_on: date.value, note: note.value,
      participants: direction.value === "expense" ? participants.value() : []}),
  };
}

function entryEditor(record = null) {
  const current = record?.revisions?.at(-1);
  const fields = entryFields(current ? {...current, kind: record.kind} : null, record?.kind);
  dialog(record ? "编辑记录" : "新增收支", fields.node, async () => {
    await command(record ? "entry.edit" : "entry.create", {entry_id: record?.id,
      version: record?.lock_version, ...fields.value()});
    toast("草稿已保存，提交后等待其他审核员审核");
  }, "保存草稿");
}

async function entryDetail(entryId) {
  const record = await query("detail", {entry_id: entryId});
  const revision = record.revisions.at(-1);
  const data = el("dl", {class: "detail-grid"});
  const owner = state.work.members.find(item => item.id === revision.owner_id)?.display_name || "未填写";
  const reviewer = state.work.roles.includes("reviewer");
  for (const [name, value] of [["状态", labels[record.state]], ["归属", owner],
    ["当前金额", revision.cents === null ? "未填写" : cash(revision.cents)], ["发生日期", revision.occurred_on || "未填写"],
    ["修订 / 锁版本", `${record.revision} / ${record.lock_version}`], ["备注", revision.note || "—"]]) {
    data.append(el("dt", {}, name), el("dd", {}, value));
  }
  const tools = actions();
  const mine = record.creator_id === state.work.member_id;
  const versionPayload = {entry_id: record.id, version: record.lock_version};
  async function perform(action, extra = {}) {
    await command(action, {...versionPayload, ...extra}); modal.close(); await refresh(); toast("操作已完成");
  }
  if (mine && ["draft", "withdrawn", "rejected"].includes(record.state)) {
    tools.append(button("编辑", () => entryEditor(record)), button("提交审核", () => perform("entry.submit"), "primary"));
  }
  if (mine && record.state === "pending") tools.append(button("撤回", () => perform("entry.withdraw")));
  if (!mine && reviewer && record.state === "pending") {
    tools.append(button("审核通过", () => perform("entry.review", {decision: "approve"}), "primary"),
      button("驳回", () => reasonDialog("驳回记录", "审核理由", reason => perform("entry.review", {decision: "reject", reason}))));
  }
  const settled = state.work.settlements.some(item => item.versions.some(version =>
    version.snapshot.entries.some(entry => entry.entry_id === record.id)));
  if (record.state === "approved") {
    if (!settled && mine) tools.append(button("申请更正 / 作废", () => correctionDialog(record)));
    if (settled && state.work.roles.includes("admin")) tools.append(button("发放单次授权", () => grantDialog(record)));
    const grant = record.grants.find(item => !item.used_at && item.grantee_id === state.work.member_id && item.revision === record.revision);
    if (grant) tools.append(button("使用授权更正", () => settledDialog(record, grant), "primary"));
  }
  const revisions = record.revisions.map(item => el("div", {class: "list-row"},
    el("strong", {}, `修订 V${item.number} · ${item.cents === null ? "未填金额" : cash(item.cents)}`),
    paragraph(item.reason), paragraph(new Date(item.created_at).toLocaleString("zh-CN"))));
  readDialog("收支详情", el("div", {}, data, tools, el("h3", {class: "settings-note"}, "修订历史"),
    el("div", {class: "list"}, revisions), record.reviews.length ? el("h3", {}, "审核记录") : null,
    record.reviews.map(item => paragraph(`${item.decision === "approve" ? "通过" : "驳回"} · ${item.reason || "无附言"}`))));
}

function reasonDialog(title, label, callback) {
  const reason = el("textarea", {maxlength: "500"});
  dialog(title, field(label, reason), () => callback(reason.value));
}

function correctionDialog(record) {
  const operation = select([["correct", "更正"], ["void", "作废"]]);
  const fields = entryFields({...record.revisions.at(-1), kind: record.kind}, record.kind);
  const reason = el("textarea", {maxlength: "500"});
  operation.addEventListener("change", () => { fields.node.hidden = operation.value === "void"; });
  dialog("申请更正或作废", el("div", {class: "form-grid"}, field("操作", operation), fields.node,
    field("原因", reason), banner("申请经其他审核员批准前，原记录继续参与余额计算。")), async () => {
    await command("correction.request", {entry_id: record.id, version: record.lock_version,
      operation: operation.value, reason: reason.value, ...fields.value()}); toast("申请已提交");
  }, "提交申请");
}

function grantDialog(record) {
  const members = state.work.members.filter(item => item.active && item.id !== state.work.member_id);
  const recipient = select(members.map(item => [item.id, item.display_name]));
  dialog("发放单次更正授权", el("div", {class: "form-grid"}, field("被授权成员", recipient),
    banner(`授权绑定当前修订 V${record.revision}。本版更正开放金额，成功一次后失效。`)), async () => {
    await command("grant.create", {entry_id: record.id, version: record.lock_version, grantee_id: recipient.value});
    toast("授权已发放");
  }, "发放授权");
}

function settledDialog(record, grant) {
  const value = moneyInput((record.revisions.at(-1).cents / 100).toFixed(2));
  const reason = el("textarea", {maxlength: "500"});
  dialog("更正已结算记录", el("div", {class: "form-grid"}, field("更正后金额（元）", value), field("更正原因", reason),
    banner("余额、统计和相关结算会一起更新，系统保留原版本。更正后余额可以为负。", "warning")), async () => {
    const result = await command("grant.use", {entry_id: record.id, version: record.lock_version,
      grant_id: grant.id, amount: value.value, reason: reason.value});
    toast(`更正完成，当前余额 ${cash(result.balance_cents)}，授权已使用`);
  }, "提交单次更正");
}

async function reviewView(page) {
  const pending = await query("entries", {state: "pending", limit: 200});
  page.append(panel("待审核收支", recordsTable(pending.items)));
  const applications = state.work.applications.filter(item => item.status === "pending");
  page.append(panel("更正与作废申请", applications.length ? table(["原记录", "操作", "原因", ""], applications.map(item => [
    item.entry_id.slice(0, 10), item.operation === "void" ? "作废" : "更正", item.reason,
    state.work.roles.includes("reviewer") && item.applicant_id !== state.work.member_id ? actions(
      button("批准", async () => { await command("correction.review", {application_id: item.id, decision: "approve"}); await refresh(); }, "small"),
      button("驳回", () => reasonDialog("驳回更正申请", "理由", async reason => {
        await command("correction.review", {application_id: item.id, decision: "reject", reason});
      }), "small")) : "等待其他审核员处理",
  ])) : empty("没有待处理的更正申请")));
  const grants = state.work.grants.filter(item => !item.used_at && item.grantee_id === state.work.member_id);
  page.append(panel("我的单次更正授权", grants.length ? table(["记录", "绑定修订", ""], grants.map(item => [
    item.entry_id.slice(0, 10), `V${item.revision}`, button("打开记录", () => entryDetail(item.entry_id), "small"),
  ])) : empty("暂无未使用授权")));
}

function membersView(page) {
  const admin = state.work.roles.includes("admin");
  page.append(panel("账本成员", table(["成员", "角色", "状态", ""], state.work.members.map(item => [
    item.display_name, item.roles.map(role => labels[role]).join(" · "), item.active ? "有效" : "已退出，保留历史",
    admin && item.active ? button("设置角色", () => rolesDialog(item), "small") : "—",
  ])), actions(admin ? button("生成邀请", inviteDialog, "primary") : null, button("退出账本", leaveDialog, "danger"))));
  page.append(panel("收支类别", table(["名称", "方向", "状态", ""], state.work.categories.map(item => [
    item.name, labels[item.kind], item.active ? "启用" : "停用", admin ? button("编辑", () => categoryDialog(item), "small") : "—",
  ])), admin ? button("新增类别", () => categoryDialog()) : null));
}

function rolesDialog(member) {
  const checks = ["reviewer", "admin"].map(role => ({role,
    box: el("input", {type: "checkbox", checked: member.roles.includes(role)})}));
  dialog(`设置 ${member.display_name} 的角色`, el("div", {class: "checks"}, checks.map(item =>
    el("label", {}, item.box, labels[item.role]))), async () => {
    await command("member.roles", {member_id: member.id,
      roles: ["member", ...checks.filter(item => item.box.checked).map(item => item.role)]});
  }, "保存角色");
}

async function inviteDialog() {
  const invite = await command("invite.create");
  const link = `${location.origin}/?invite=${encodeURIComponent(invite.token)}`;
  const value = input(link); value.readOnly = true;
  readDialog("邀请链接已生成", el("div", {class: "form-grid"},
    banner("此链接只能让一人成功加入。可复制到微信或 QQ；本地版接收者须访问同一本机服务。"),
    field("单次邀请链接", value), button("复制链接", async () => {
      await navigator.clipboard.writeText(link); toast("链接已复制");
    }, "primary")));
}

async function leaveDialog() {
  const preview = await query("exit_preview");
  if (!preview.can_exit) { readDialog("暂时无法退出", banner(preview.reason, "warning")); return; }
  const selected = select(preview.candidates.map(item => [item.member_id, `${item.name} · 净额 ${cash(item.net_cents)}`]));
  const choice = preview.needs_successor ? field(preview.candidates.length > 1 ? "从并列最高者中选定接任人" : "自动接任人", selected) : null;
  dialog("确认退出账本", el("div", {class: "form-grid"}, choice,
    banner("退出后将收回当前访问权限，历史收支和分摊继续保留。", "warning")), async () => {
    await command("member.leave", {successor_id: preview.needs_successor ? selected.value : null});
    state.book = ""; toast("已退出账本");
  }, "退出并移交");
}

function categoryDialog(category = null) {
  const name = input(category?.name || "");
  const kind = select([["expense", "支出"], ["income", "收入"]], category?.kind || "expense"); kind.disabled = Boolean(category);
  const active = el("input", {type: "checkbox", checked: category ? Boolean(category.active) : true});
  dialog(category ? "编辑类别" : "新增类别", el("div", {class: "form-grid"}, field("名称", name),
    field("方向", kind), el("label", {class: "checks"}, active, "启用此类别")), async () => {
    await command("category.save", {category_id: category?.id, name: name.value, kind: kind.value, active: active.checked});
  });
}

async function statsView(page) {
  const start = input("", "date"), end = input("", "date");
  const result = el("div");
  async function load() {
    const stats = await query("statistics", {start: start.value, end: end.value});
    result.replaceChildren(metrics(stats), ...[["按类别", stats.categories], ["按归属成员", stats.members]].map(([title, items]) =>
      panel(title, table(["分组", "有效收入", "有效支出"], items.map(item => [item.name, cash(item.income_cents), cash(item.expense_cents)])))));
  }
  const form = el("form", {class: "filters"}, field("开始日期", start), field("结束日期", end),
    actions(el("button", {type: "submit", class: "primary"}, "计算统计")));
  form.addEventListener("submit", event => { event.preventDefault(); safe(load); });
  page.append(panel("统计范围", form), result); await load();
}

function progress(ratio) {
  const bar = el("progress", {max: "100", value: Math.min(100, Math.max(0, ratio * 100)), class: "full"});
  bar.setAttribute("aria-label", "当前进度"); return bar;
}

function budgetsView(page) {
  const cards = state.work.budgets.map(item => panel(item.month,
    body(el("div", {class: "metric"}, `${cash(item.used_cents)} / ${cash(item.cents)}`),
      progress(item.cents ? item.used_cents / item.cents : 1), paragraph(`剩余额度 ${cash(item.remaining_cents)}`),
      item.warning !== "normal" ? banner(item.warning === "near" ? "使用已达 80%，接近预算" : "已达到或超过预算", "warning") : null)));
  page.append(banner("预算按月固定，创建后不能修改、删除或同月重建。提醒只提示用量，普通支出仍按共同余额审核。"));
  if (state.work.roles.includes("admin")) page.append(actions(button("设置新月份预算", () => {
    const period = input(new Date().toLocaleDateString("en-CA").slice(0, 7), "month"), value = moneyInput();
    dialog("设置月度预算", el("div", {class: "form-grid"}, field("月份", period), field("预算额度", value),
      banner("请核对月份和额度，创建后固定。", "warning")), async () => {
      await command("budget.create", {month: period.value, amount: value.value}); toast("预算已设置");
    }, "确认创建");
  }, "primary")));
  page.append(...cards, !cards.length ? empty("尚未设置预算") : null);
}

function settlementsView(page) {
  page.append(banner("按参与成员均分，尾差按成员编号顺序分配到分。结算保存账务快照，资金转账需另行处理。"));
  if (state.work.roles.includes("admin")) page.append(actions(button("创建结算快照", () => {
    const name = input("共同经费结算");
    dialog("创建结算", field("结算名称", name), async () => {
      await command("settlement.create", {name: name.value}); toast("结算快照已创建");
    });
  }, "primary")));
  if (!state.work.settlements.length) page.append(empty("还没有结算快照"));
  for (const settlement of state.work.settlements) {
    const versions = select(settlement.versions.map(item => [String(item.version), `V${item.version} · ${item.reason}`]), String(settlement.version));
    const content = el("div");
    function load() {
      const snapshot = settlement.versions.find(item => item.version === Number(versions.value)).snapshot;
      content.replaceChildren(body(paragraph(`收入 ${cash(snapshot.income_cents)} · 支出 ${cash(snapshot.expense_cents)} · 余额 ${cash(snapshot.balance_cents)}`)),
        table(["成员", "归属收入", "实际支出", "应分摊", "净存钱额度"], snapshot.members.map(item => [
          item.name, cash(item.income_cents), cash(item.paid_cents), cash(item.share_cents), cash(item.net_cents),
        ])));
    }
    versions.addEventListener("change", load); load();
    page.append(panel(settlement.name, content, versions));
  }
}

function plansView(page) {
  page.append(banner("本版按计划日期范围内的已审核收入累计进度，支出不扣减，收入更正会重算。真实存入资金接口待接入。"));
  if (state.work.roles.includes("admin")) page.append(actions(button("创建存钱计划", () => {
    const name = input(), value = moneyInput(), start = input(new Date().toLocaleDateString("en-CA"), "date"), end = input("", "date");
    dialog("共同存钱计划", el("div", {class: "form-grid"}, field("计划名称", name), field("目标金额", value),
      row(field("开始日期", start), field("截止日期", end))), async () => {
      await command("plan.create", {name: name.value, amount: value.value, start_on: start.value, due_on: end.value});
    }, "创建计划");
  }, "primary")));
  page.append(...state.work.plans.map(item => panel(item.name, body(
    el("div", {class: "metric"}, `${cash(item.progress_cents)} / ${cash(item.cents)}`), progress(item.percent / 100),
    paragraph(`${item.start_on} 至 ${item.due_on} · ${item.percent}%`),
    item.overdue ? banner("已到期，目标尚未达成", "warning") : null,
    item.completed ? banner("已达到目标") : null))), !state.work.plans.length ? empty("尚未创建计划") : null);
}

function importView(page) {
  const source = input("个人账单CSV");
  const file = el("input", {type: "file", accept: ".csv,text/csv"});
  const content = el("textarea", {class: "csv-example", "aria-label": "CSV 内容"});
  const consent = el("input", {type: "checkbox"});
  const result = el("div");
  file.addEventListener("change", () => safe(async () => {
    if (file.files[0]) { if (file.files[0].size > 500000) throw new Error("文件不能超过 500 KB"); content.value = await file.files[0].text(); }
  }));
  const payload = () => ({source: source.value, csv: content.value, consent: consent.checked});
  const form = el("div", {class: "form-grid"}, field("来源名称", source), field("选择 CSV 文件", file),
    field("CSV 内容", content), el("label", {class: "checks"}, consent, "我有权导入此账单，并同意按字段映射生成草稿"),
    actions(button("填入示例", () => {
      content.value = "source_id,kind,amount,category,date,note\n" +
        `bus-001,expense,35.00,交通,${new Date().toLocaleDateString("en-CA")},机场巴士\n` +
        `bad-001,expense,20001.00,交通,${new Date().toLocaleDateString("en-CA")},超限记录`;
    }), button("预览校验", async () => {
      const preview = await query("import_preview", payload());
      result.replaceChildren(table(["行号", "来源编号", "校验结果"], preview.items.map(item => [
        item.line, item.source_id, item.status === "valid" ? "可导入" : item.error,
      ])));
    }), button("导入有效记录", async () => {
      const imported = await command("import.commit", payload());
      toast(`已导入 ${imported.imported} 条草稿，跳过 ${imported.skipped} 条。仍需提交审核。`); await refresh();
    }, "primary")));
  page.append(banner("CSV 表头为 source_id,kind,amount,category,date,note。kind 使用 income 或 expense。归属为当前成员，支出默认全体参与。来源名称与来源编号一起去重。"),
    panel("CSV 辅助自动记账", body(form)), result);
}

async function logsView(page) {
  if (!state.work.roles.some(role => ["admin", "reviewer"].includes(role))) {
    page.append(banner("当前版本由管理员和审核员查询操作日志。", "warning")); return;
  }
  const action = input(), on = input("", "date"), outcome = select([["", "全部结果"], ["success", "成功"], ["rejected", "被拒绝"]]);
  const result = el("div");
  async function load() {
    const logs = await query("logs", {action: action.value, on: on.value, outcome: outcome.value});
    result.replaceChildren(table(["时间", "操作者", "操作", "结果", ""], logs.items.map(item => [
      new Date(item.created_at).toLocaleString("zh-CN"), item.display_name, item.action,
      item.outcome === "success" ? "成功" : "拒绝", button("详情", () => readDialog("操作日志详情",
        el("pre", {}, JSON.stringify(item.details, null, 2))), "small"),
    ])));
  }
  const form = el("form", {class: "filters"}, field("操作名（如 grant.use）", action), field("日期（UTC）", on),
    field("结果", outcome), actions(el("button", {type: "submit", class: "primary"}, "查询日志")));
  form.addEventListener("submit", event => { event.preventDefault(); safe(load); });
  page.append(panel("关键操作记录", el("div", {}, form, result))); await load();
}

safe(refresh);
