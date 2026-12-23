"use strict";
const capability = document.querySelector(
  'meta[name="clearproject-token"]',
).content;
const $ = (id) => document.getElementById(id);
const roleNames = {
  get source() { return tr("来源材料"); },
  get work() { return tr("可编辑实现"); },
  get output() { return tr("生成成果"); },
  get config() { return tr("项目配置"); },
  get temporary() { return tr("临时产物"); },
  get unmapped() { return tr("未登记"); },
};
const statusNames = {
  get planned() { return tr("待开始"); },
  get active() { return tr("进行中"); },
  get blocked() { return tr("待处理"); },
  get done() { return tr("已交付"); },
};
const actionNames = {
  get checkpoint() { return tr("保存当前状态"); },
  get configure() { return tr("更新地图"); },
  get progress() { return tr("记录进度"); },
  get link_codex() { return tr("接入助手"); },
  get link_agent() { return tr("接入助手"); },
  get review() { return tr("确认状态"); },
  get task() { return tr("创建任务"); },
  get update_task() { return tr("更新目标"); },
  get begin() { return tr("开始任务"); },
  get decision() { return tr("记录决定"); },
  get hold() { return tr("暂停编辑"); },
  get release() { return tr("恢复编辑"); },
  get issue() { return tr("处理待确认事项"); },
  get propose() { return tr("提出修改"); },
  get resolve() { return tr("处理提案"); },
  get verify() { return tr("业务验证"); },
  get handoff() { return tr("交付任务"); },
};
const sharedPages = new Set(["overview", "changes", "tasks", "files", "settings", "history"]);
const requestedPage = location.hash.slice(1);
let state = null,
  page = sharedPages.has(requestedPage) ? requestedPage : "overview",
  fileQuery = "",
  fileRole = "",
  changeBasis = null,
  historyData = [];
const modal = $("modal");
function E(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "class") n.className = v;
    else if (["checked", "disabled", "value", "open", "selected", "required"].includes(k)) n[k] = v;
    else n.setAttribute(k, v);
  }
  for (const child of children.flat(Infinity)) {
    if (child !== null && child !== undefined)
      n.append(
        child instanceof Node ? child : document.createTextNode(String(child)),
      );
  }
  return n;
}
function message(text, error = false) {
  $("notice").className = "notice" + (error ? " error" : "");
  $("notice").textContent = text;
}
function guarded(fn) {
  return async (event) => {
    if (event) event.preventDefault();
    try {
      await fn(event);
    } catch (error) {
      message(error.message, true);
      const box = modal.querySelector(".dialog-error");
      if (box) box.textContent = error.message;
    }
  };
}
function button(text, fn, kind = "", disabled = false) {
  return E(
    "button",
    { type: "button", class: kind, onclick: guarded(fn), disabled },
    text,
  );
}
function badge(text, kind = "") {
  return E("span", { class: "badge " + kind }, text);
}
function section(title, ...body) {
  return E("section", { class: "section" }, E("h2", {}, title), ...body);
}
function heading(title, subtitle, actions = []) {
  return E(
    "div",
    { class: "page-heading" },
    E(
      "div",
      {},
      E("h1", {}, title),
      E("p", { class: "subtle" }, subtitle),
    ),
    E("div", { class: "actions" }, actions),
  );
}
function lines(text) {
  return text
    .split("\n")
    .map((x) => x.trim())
    .filter(Boolean);
}
function when(value) {
  return value
    ? new Date(value).toLocaleString(document.documentElement.lang, { hour12: false })
    : tr("尚未确认");
}
function size(n) {
  return n < 1024
    ? n + " B"
    : n < 1048576
      ? (n / 1024).toFixed(1) + " KB"
      : (n / 1048576).toFixed(1) + " MB";
}
function table(headers, rows) {
  return E(
    "div",
    { class: "table-wrap" },
    E(
      "table",
      {},
      E(
        "thead",
        {},
        E(
          "tr",
          {},
          headers.map((x) => E("th", {}, x)),
        ),
      ),
      E(
        "tbody",
        {},
        rows.map((row) =>
          E(
            "tr",
            {},
            row.map((cell) => E("td", {}, cell)),
          ),
        ),
      ),
    ),
  );
}
async function get(path) {
  const response = await fetch(path, {
    headers: { "X-ClearProject-Token": capability },
    cache: "no-store",
  });
  const data = await response.json();
  if (!response.ok)
    throw Object.assign(new Error(uiError(data.error) || tr("读取失败")), {
      status: response.status,
    });
  return data;
}
async function load() {
  state = await get("/api/state");
  if (page === "history") historyData = await get("/api/history");
  $("connection").textContent = tr("本机");
  render();
}
async function post(action, data = {}, expected = state?.token) {
  const payload = { ...data };
  if (action !== "init" && !("expected" in payload))
    payload.expected = expected;
  const response = await fetch("/api/" + action, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-ClearProject-Token": capability,
    },
    body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok)
    throw Object.assign(new Error(uiError(result.error) || tr("操作失败")), {
      status: response.status,
    });
  await load();
  message(tr("已保存，项目状态已更新。"));
  return result;
}
function close() {
  modal.close();
}
function dialog(title, body, actions = []) {
  $("modal-content").replaceChildren(
    E(
      "div",
      { class: "dialog-head" },
      E("h2", { id: "modal-title" }, title),
      button(tr("关闭"), close, "quiet"),
    ),
    E(
      "div",
      { class: "dialog-body" },
      ...body,
      E("p", { class: "dialog-error", role: "alert" }),
    ),
    E("div", { class: "dialog-foot" }, ...actions),
  );
  if (!modal.open) modal.showModal();
}
function field(label, value = "", type = "input") {
  const input = E(type, type === "textarea" ? { rows: 4 } : { type: "text" });
  input.value = value;
  return {
    input,
    node: E("label", { class: "field" }, E("span", {}, label), input),
  };
}
function check(label, checked = false) {
  const input = E("input", { type: "checkbox", checked });
  return {
    input,
    node: E("label", { class: "check" }, input, E("span", {}, label)),
  };
}
function download(path) {
  return E(
    "a",
    {
      href:
        "/api/download?path=" +
        encodeURIComponent(path) +
        "&token=" +
        encodeURIComponent(capability),
      target: "_blank",
      rel: "noopener",
    },
    tr("打开 / 下载"),
  );
}
function pathLink(path) {
  const exact = state?.files?.find((x) => x.path === path);
  return button(
    path,
    () => {
      if (exact) return showFile(path);
      fileQuery = path.replace(/\/$/, "") + "/";
      page = "files";
      render();
    },
    "path-button",
  );
}
function navigate(value) {
  page = value;
  history.replaceState(null, "", sharedPages.has(value) && value !== "overview" ? "#" + value : location.pathname);
  window.scrollTo(0, 0);
  if (page === "history")
    return get("/api/history").then((data) => {
      historyData = data;
      render();
    });
  render();
}
window.addEventListener("hashchange", guarded(() => {
  const requested = location.hash.slice(1);
  if (state) return navigate(sharedPages.has(requested) ? requested : "overview");
}));
document.addEventListener("click", (event) => {
  const menu = document.querySelector(".nav-more[open]");
  if (menu && !menu.contains(event.target)) menu.open = false;
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") document.querySelector(".nav-more[open]")?.removeAttribute("open");
});
function render() {
  settingsDirty = false;
  applyLanguage();
  const primary = [
    ["overview", tr("项目概览")],
    ["changes", tr("最新改动")],
    ["history", tr("修改历史")],
  ];
  const secondary = [
    ["files", tr("项目文件")],
    ["tasks", tr("交接")],
    ["settings", tr("项目设置")],
  ];
  const navItem = ([key, label]) => {
    const item = button(label, () => navigate(key), key === page ? "selected" : "");
    if (key === page) item.setAttribute("aria-current", "page");
    return item;
  };
  const more = E("details", { class: "nav-more" },
    E("summary", {}, tr("项目工具")),
    E("div", {}, secondary.map(navItem), button(tr("助手接入"), connectAssistant),
      button(tr("助手协作规则"), showProtocol),
      button(tr("关于工作台"), () => dialog(tr("关于工作台"), [
        E("p", {}, document.querySelector(".workbench-about p").textContent),
        E("p", {class: "root"}, state.root),
      ], []))),
  );
  $("navigation").replaceChildren(...(state?.configured
    ? [...primary.map(navItem), more] : []));
  if (!state?.configured) {
    onboarding();
    return;
  }
  const views = { overview, files, changes, tasks, history: contentHistory, settings };
  $("content").replaceChildren(...views[page]().filter(Boolean));
}
function onboarding() {
  const rows = (state?.draft_entries || [])
    .slice(0, 8)
    .map((x) => E("li", {}, x.path));
  $("content").replaceChildren(
    E(
      "div",
      { class: "empty-hero" },
      E("h1", {}, tr("从现有项目开始协作")),
      E(
        "p",
        {},
        tr("保留你的文件结构，为人和 AI 建立共同的目标、编辑入口和修改记录。"),
      ),
      E("p", { class: "root" }, state?.root || ""),
      E("ul", {}, rows),
      E(
        "p",
        { class: "caption" },
        tr("接入只新增 .clearproject 管理目录；不会移动、重命名或删除你的文件。地图由你确认。"),
      ),
      button(tr("接入这个项目"), () => post("init"), "primary"),
    ),
  );
}
function expandable(label, ...content) {
  return E("details", { class: "expandable" },
    E("summary", {}, label),
    E("div", { class: "expanded-content" }, content),
  );
}
function changeRows(delta, ref = null) {
  return Object.entries({added: tr("新增"), modified: tr("修改"), deleted: tr("删除")})
    .flatMap(([key, label]) => delta[key].map((path) =>
      E("li", {}, E("span", { class: "change-kind" }, label),
        button(path, () => showFile(path, ref, true), "path-button"))));
}
function needsReview() {
  return !state.state.accepted || state.configuration_changed ||
    Object.values(state.report.changes).some((paths) => paths.length);
}
const expandedFolders = new Set();
let treeQuery = "";

function projectDirectory() {
  const search = E("input", {type: "search", placeholder: tr("搜索文件"),
    "aria-label": tr("搜索文件"), value: treeQuery});
  const listing = E("div", {class: "directory"});
  const purposes = new Map(state.config.entries.map((e) => [e.path, e.purpose]));
  const held = state.state.holds || [];

  function renderRows() {
    const q = treeQuery.trim().toLowerCase();
    const root = new Map();
    let matches = 0;
    const folders = new Map((state.mapped_directories || []).map((item) => [item.path, item]));
    for (const file of [...state.files, ...folders.values()]) {
      if (q && !file.path.toLowerCase().includes(q)) continue;
      if (q && ++matches > 100) break;
      let level = root;
      let path = "";
      for (const name of file.path.split("/")) {
        path = path ? path + "/" + name : name;
        if (!level.has(name)) level.set(name, {name, path, children: new Map()});
        level = level.get(name).children;
      }
    }
    function rows(level) {
      return Array.from(level.values()).sort((a, b) =>
        Number(!!b.children.size || folders.has(b.path)) - Number(!!a.children.size || folders.has(a.path)) ||
        a.name.localeCompare(b.name, undefined, {numeric: true})).map(({name, path, children}) => {
        const folder = children.size > 0 || folders.has(path);
        const busy = held.some((p) => p === path || path.startsWith(p + "/"));
        const purpose = busy ? tr("正在人工编辑") : purposes.get(path);
        const label = [
          E("span", {class: folder ? "folder-icon" : "file-icon", "aria-hidden": "true"}),
          E("span", {class: "tree-name"}, name),
          purpose ? E("span", {class: busy ? "tree-note held" : "tree-note"}, purpose) : null,
        ];
        const title = purpose ? path + " · " + purpose : path;
        if (!folder) return E("button", {class: "tree-file", type: "button", title,
          onclick: guarded(() => showFile(path, null, false, "", true))}, label);
        const subtree = E("div", {class: "subtree"});
        const node = E("details", {class: "tree-folder"}, E("summary", {title}, label), subtree);
        const populate = () => {
          if (node.open && !subtree.childElementCount) {
            if (children.size) subtree.append(...rows(children));
            else subtree.append(E("p", {class: "subtle"}, folders.get(path)?.ignored
              ? tr("此目录未纳入扫描。") : tr("没有可显示的文件。")));
          }
        };
        node.open = !!q || expandedFolders.has(path);
        populate();
        node.ontoggle = () => {
          populate();
          if (!q && node.isConnected) {
            if (node.open) expandedFolders.add(path);
            else expandedFolders.delete(path);
          }
        };
        return node;
      });
    }
    listing.replaceChildren(...rows(root));
    if (!root.size) listing.append(E("p", {class: "subtle"}, tr("没有匹配的文件。")));
    if (matches > 100) listing.append(E("p", {class: "subtle"}, tr("仅显示前 100 项，请缩小搜索范围。")));
  }
  search.oninput = () => { treeQuery = search.value; renderRows(); };
  renderRows();
  return E("section", {class: "home-tree"},
    E("div", {class: "home-line"}, E("h2", {}, tr("项目目录")), search), listing);
}

async function showProtocol() {
  const {text} = await get("/api/protocol");
  dialog(tr("助手协作规则"), [E("div", {class: "protocol-text"}, text || tr("未找到项目协作规则。"))], []);
}

function overview() {
  const task = state.state.task;
  const progress = state.current_progress;
  const phase = {working: tr("正在进行"), ready: tr("本轮已完成"), blocked: tr("需要处理")};
  const status = task?.status === "done" ? statusNames.done
    : progress?.phase === "ready" && progress.files_changed ? tr("完成后有新修改")
    : progress ? phase[progress.phase] : task ? statusNames[task.status] : "";
  const agreement = state.agreement || {};
  const protectedPaths = [...new Set([...state.config.protected,
    ...state.config.entries.filter((e) => e.role === "source").map((e) => e.path)])];
  const criteria = task?.criteria || [];
  const list = (items) => E("ul", {class: "agreement-list"}, items.map((item) =>
    E("li", {}, item.length > (isEnglish() ? 125 : 55)
      ? E("details", {class: "long-point"}, E("summary", {}, E("span", {}, item)))
      : item)));
  const goal = agreement.goal?.[0]?.text;
  const sections = [["plan", tr("实施方案")], ["boundary", tr("项目边界")], ["acceptance", tr("验收标准")]]
    .flatMap(([key, title]) => {
      const items = (agreement[key] || []).map((d) => d.text);
      if (!items.length) return [];
      return [E("h3", {}, title), list(items.slice(0, 3)),
        items.length > 3 ? expandable(tr("查看其余条目"), list(items.slice(3))) : null];
    });
  const open = (state.state.issues || []).filter((x) => x.status === "open");
  return [
    E("header", {class: "home-title"},
      E("div", {class: "project-name"}, E("h1", {title: state.root}, state.config.name),
        status ? badge(status, progress?.phase === "ready" && !progress.files_changed ? "good" : "") : null),
      task ? E("details", {class: "last-progress"},
        E("summary", {}, E("span", {}, tr("本轮任务") + " · " + task.title)),
        E("div", {}, E("p", {}, task.goal),
          criteria.length ? list(criteria) : null,
          progress ? E("p", {}, progress.summary) : null,
          progress?.checks ? E("p", {}, tr("验证 · ") + progress.checks) : null,
          progress?.next_step ? E("p", {}, tr("下一步 · ") + progress.next_step) : null,
          progress ? E("time", {}, when(progress.at)) : null,
          open.length ? expandable(tr("待确认问题"), list(open.map((x) => x.text))) : null,
          state.state.holds?.length ? E("p", {class: "held"}, tr("正在人工编辑") + " · " + state.state.holds.join(", ")) : null)) : null),
    E("div", {class: "project-home"},
      E("section", {class: "agreement"},
        E("div", {class: "home-line"}, E("h2", {}, tr("项目协议"))),
        goal ? E("p", {class: "goal"}, goal) : null,
        sections,
        !goal && !sections.length ? E("p", {class: "subtle"}, tr("尚未记录项目协议。确认方案后，助手会在这里保存长期约定。")) : null,
        protectedPaths.length ? expandable(tr("受保护的文件"), list(protectedPaths)) : null,
        !state.config.reviewed || !state.state.accepted ?
          button(tr("查看项目设置"), () => navigate("settings"), "text-action") : null),
      projectDirectory()),
  ];
}
function events() {
  if (!state.state.events.length)
    return E("p", { class: "empty" }, tr("尚无协作记录。"));
  const rows = state.state.events
    .slice(-10)
    .reverse()
    .map((e) =>
      E(
        "div",
        { class: "event" },
        E("time", {}, when(e.at)),
        E(
          "div",
          {},
          badge(actionNames[e.action] || e.action),
          E("span", {}, e.note),
        ),
      ),
    );
  return E("div", {}, rows);
}
function files() {
  const search = E("input", {
    placeholder: tr("搜索路径，例如 report.md 或 data/"),
    value: fileQuery,
    oninput: (e) => {
      fileQuery = e.target.value;
      drawRows();
    },
    "aria-label": tr("搜索文件"),
  });
  const filter = E(
    "select",
    {
      "aria-label": tr("按职责筛选"),
      onchange: (e) => {
        fileRole = e.target.value;
        drawRows();
      },
    },
    E("option", { value: "" }, tr("全部职责")),
    Object.entries(roleNames).map(([key, label]) =>
      E("option", { value: key }, label),
    ),
  );
  filter.value = fileRole;
  const listing = E("div");
  function drawRows() {
    const selected = state.files.filter(
      (f) =>
        f.path.toLowerCase().includes(fileQuery.toLowerCase()) &&
        (!fileRole || f.role === fileRole),
    );
    listing.replaceChildren(
      table(
        [tr("文件"), tr("职责"), tr("大小"), tr("操作")],
        selected.map((f) => [
          pathLink(f.path),
          badge(roleNames[f.role]),
          size(f.size),
          E(
            "div",
            { class: "actions" },
            button(tr("查看"), () => showFile(f.path), "small"),
            download(f.path),
          ),
        ]),
      ),
    );
    if (!selected.length)
      listing.append(E("p", { class: "empty" }, tr("没有匹配的文件。")));
  }
  drawRows();
  return [
    heading(
      tr("项目文件"),
      state.config.name,
      [button(tr("编辑项目设置"), () => navigate("settings"))],
    ),
    section(
      tr("项目文件"),
      E("div", { class: "toolbar" }, search, filter),
      listing,
    ),
  ];
}
function diffPreview(diff) {
  return E("pre", { class: "diff proposal-diff" },
    diff
      ? diff.split("\n").slice(2).filter((line) => !line.startsWith("@@"))
          .map((line) => E("span", {
            class: line.startsWith("+") ? "diff-add" : line.startsWith("-") ? "diff-remove" : "",
          }, line + "\n"))
      : tr("没有文本差异。"));
}
async function showFile(path, ref = null, preferDiff = false, comparisonLabel = "", preview = false) {
  const data = await get(
    "/api/file?path=" +
      encodeURIComponent(path) +
      (ref ? "&ref=" + encodeURIComponent(ref) : ""),
  );
  const expected = data.token;
  const body = comparisonLabel ? [
    E("p", { class: "subtle file-location" }, path),
    E("p", { class: "subtle" }, isEnglish() ? "Compare with " + comparisonLabel : "对照" + comparisonLabel + "查看这个文件。"),
  ] : [];
  if (preview && data.current !== null) {
    body.push(E("pre", {class: "current-preview"}, data.deleted ? tr("文件已删除") : data.current));
  } else if (data.current !== null) {
    const compare = E("div", { class: "text-panels" },
      E("div", {}, E("h3", {}, comparisonLabel || (ref ? tr("历史内容") : tr("上次确认"))),
        E("pre", {}, data.previous === null ? tr("未保存文本内容") : data.previous)),
      E("div", {}, E("h3", {}, tr("当前文件")),
        E("pre", {}, data.deleted ? tr("文件已删除") : data.current)),
    );
    if (preferDiff || ref) {
      if (data.diff) body.push(E("div", { class: "diff-legend" },
        E("span", { class: "diff-add" }, tr("＋ 新增的内容")),
        E("span", { class: "diff-remove" }, tr("− 删除的内容"))));
      body.push(data.diff === null ? E("p", {}, tr("缺少可比较的历史文本，可以查看已保存的内容。"))
        : diffPreview(data.diff), expandable(tr("查看修改前后的全文"), compare));
    }
    else body.push(compare, expandable(tr("查看改动的行"), diffPreview(data.diff)));
  } else {
    if (/\.(png|jpe?g|gif|webp)$/i.test(path))
      body.push(
        E("img", {
          class: "preview-image",
          src:
            "/api/download?path=" +
            encodeURIComponent(path) +
            "&token=" +
            encodeURIComponent(capability),
          alt: path,
        }),
      );
    body.push(
      E(
        "p",
        {},
        tr("此文件只做变化检测。请打开文件核对内容，系统没有进行内容级比较。"),
      ),
    );
  }
  const actions = data.deleted ? [] : [download(path)];
  if (!preview && data.current !== null && !comparisonLabel)
    actions.push(
      button(
        tr("提出文本修改"),
        () => editDialog(path, data.current || "", expected, data.hash),
        "primary",
      ),
    );
  if (ref && !comparisonLabel)
    actions.push(
      button(tr("恢复此历史为提案"), async () => {
        const reason = prompt(tr("请说明恢复理由。恢复会先创建提案，不直接覆盖。"));
        if (reason) {
          await post("restore", { path, ref, reason }, expected);
          close();
          await navigate("changes");
        }
      }),
    );
  dialog(comparisonLabel ? path.split("/").pop() : path, body, actions);
}
function editDialog(path, content, expected, sourceHash) {
  const text = field(tr("修改内容"), content, "textarea");
  text.input.classList.add("code-editor");
  const reason = field(tr("修改理由"));
  dialog(
    tr("编辑 ") + path,
    [
      E(
        "p",
        { class: "caption" },
        tr("提案会出现在「最新改动」。采用后才会更新文件。"),
      ),
      text.node,
      reason.node,
    ],
    [
      button(
        tr("保存为提案"),
        async () => {
          await post(
            "propose",
            {
              path,
              content: text.input.value,
              reason: reason.input.value,
              actor: "human",
              based_on_current: true,
              source_hash: sourceHash,
            },
            expected,
          );
          close();
          await navigate("changes");
        },
        "primary",
      ),
    ],
  );
}
function changes() {
  const task = state.state.task;
  const progress = state.current_progress;
  const recent = Object.values(state.report.changes).some((paths) => paths.length);
  const sinceTask = task?.start && Object.values(state.task_changes).some((paths) => paths.length);
  const compareTask = sinceTask && (changeBasis === "task" || !recent);
  const comparisonLabel = compareTask ? tr("任务开始时") : tr("上次确认时");
  const delta = compareTask ? state.task_changes : state.report.changes;
  const ref = compareTask ? task.start : null;
  const files = Object.entries({added: tr("已新增"), modified: tr("已修改"), deleted: tr("已删除")})
    .flatMap(([key, label]) => delta[key].map((path) => {
      const parts = path.split("/");
      const name = parts.pop();
      return E("li", {},
        E("span", { class: "change-tag " + key }, label),
        E("div", { class: "change-file" },
          E("strong", {}, name),
          parts.length ? E("span", { class: "caption" }, parts.join("/")) : null),
        E("button", {
          type: "button", class: "small change-open",
          "aria-label": isEnglish() ? "View changes to " + path : "查看 " + path + " 的变化",
          onclick: guarded(() => showFile(path, ref, true, comparisonLabel)),
        }, tr("看变化")),
      );
    }));
  const chooseBasis = (key, label, selected) => E("button", {
    type: "button", class: "small", "aria-pressed": String(selected),
    onclick: guarded(() => {
      changeBasis = key;
      render();
      $(key + "-comparison")?.focus();
    }), id: key + "-comparison",
  }, label);
  const pending = state.pending;
  const proposals = pending.length ? expandable((isEnglish() ? `Proposals (${pending.length})` : `有人建议修改（${pending.length}）`),
    pending.map((p) =>
      E("div", { class: "list-row" },
        E("div", {},
          E("h3", {}, p.path), E("p", {}, p.reason),
          p.goal_changed ? badge(tr("目标已更新"), "warn")
            : p.requires_merge || p.overlap || p.file_changed ? badge(tr("需要合并"), "warn") : null,
        ),
        button(tr("看改动"), () => proposalDialog(p.id), "small"),
      )),
  ) : null;
  return [
    heading(tr("最新改动"), state.config.name, [
      button(tr("查看每轮修改"), () => navigate("history")),
      button(tr("保存当前状态"), checkpointDialog),
    ]),
    progress?.phase === "ready" && !progress.files_changed
      ? section(tr("本轮完成了什么"), E("p", { class: "change-summary" }, progress.summary))
      : task ? E("p", { class: "subtle" }, tr("当前任务 · ") + task.title) : null,
    section(files.length ? (isEnglish() ? `${files.length} file${files.length === 1 ? "" : "s"} changed` : `${files.length} 个文件有变化`) : tr("暂无文件变化"),
      recent && sinceTask ? E("div", { class: "comparison-control", role: "group", "aria-label": tr("选择对照时间") },
        chooseBasis("recent", tr("自上次确认"), !compareTask),
        chooseBasis("task", tr("自任务开始"), compareTask)) : null,
      files.length ? E("p", { class: "subtle" }, isEnglish() ? "Compared with: " + comparisonLabel : "与" + comparisonLabel + "的文件相比。") : null,
      files.length ? E("ul", { class: "change-files" }, files) : null,
      state.configuration_changed ? E("p", { class: "subtle" }, tr("项目设置也有更新。")) : null,
      !state.state.accepted ? E("p", { class: "subtle" }, tr("还没有可供对照的历史版本。")) : null,
    ),
    files.length ? E("p", { class: "change-help" }, tr("想撤回其中一处？在原助手会话里说清文件、要撤的内容，以及要保留的手动修改。")) : null,
    proposals,
    expandable(tr("历史版本与项目检查"),
      E("div", { class: "actions" },
        button(tr("查看历史版本"), () => navigate("history"), "small"),
        pending.length ? null : button(tr("把当前文件存为对照版本"), reviewDialog, "small"),
        button(tr("提出文件修改"), newProposalDialog, "small")),
      E("h3", {}, tr("项目规则检查")), findings(),
    ),
  ];
}
function findings() {
  return state.report.findings.length
    ? E(
        "div",
        {},
        state.report.findings.map((f) =>
          E(
            "div",
            { class: "finding " + (f.level === "error" ? "error" : "") },
            E("strong", {}, f.code + " · " + (f.path || tr("项目"))),
            E("p", {}, tr(f.message)),
          ),
        ),
      )
    : E("p", {}, badge(tr("未发现已定义规则下的问题"), "good"));
}
function newProposalDialog() {
  const path = field(tr("目标路径（须在项目地图覆盖范围内）"));
  const content = field(tr("完整 UTF-8 文本"), "", "textarea");
  const reason = field(tr("新增或修改的用途"));
  const expected = state.token;
  dialog(
    tr("提出文本修改"),
    [path.node, content.node, reason.node],
    [
      button(
        tr("保存提案"),
        async () => {
          await post(
            "propose",
            {
              path: path.input.value,
              content: content.input.value,
              reason: reason.input.value,
              actor: "human",
            },
            expected,
          );
          close();
          await navigate("changes");
        },
        "primary",
      ),
    ],
  );
}
async function proposalDialog(id) {
  const p = await get("/api/proposal?id=" + id);
  const needsMerge = p.requires_merge || p.overlap || p.file_changed;
  const editable = !p.goal_changed && p.current !== null;
  const auth = p.protected
    ? check(tr("我明确授权修改受保护内容"))
    : null;
  const submit = async (choice, content) => {
    await post("resolve", {
      proposal_id: id,
      choice,
      note: {
        keep: tr("保留当前内容，不采用提案"),
        apply: tr("查看差异后采用提案"),
        merge: tr("对照双方修改后确认合并内容"),
      }[choice],
      ...(content !== undefined ? { content } : {}),
      allow_protected: auth?.input.checked || false,
    }, p.token);
    close();
  };

  const compare = E("div", { class: "text-panels three" },
    E("div", {}, E("h3", {}, tr("提案依据")), E("pre", {}, p.original)),
    E("div", {}, E("h3", {}, tr("当前文件")), E("pre", {}, p.current)),
    E("div", {}, E("h3", {}, tr("AI 提案")), E("pre", {}, p.content)),
  );
  const diff = diffPreview(p.diff);

  const summary = [
    E("p", {}, p.reason),
    p.goal_changed
      ? E("p", {}, tr("目标或要求已更新。保留当前内容后，让助手根据新要求重提。"))
      : needsMerge
        ? E("p", {}, tr("文件与提案依据已不同。请先对照两边的内容再合并。"))
        : null,
    diff,
  ];
  const keep = button(tr("保留当前内容"), () => submit("keep"));
  const openMerge = () => {
    const merged = field(tr("合并后的内容"), p.current || "", "textarea");
    merged.input.classList.add("code-editor");
    dialog(tr("合并 ") + p.path, [
      compare,
      merged.node,
      auth?.node,
    ], [
      keep,
      button(tr("确认合并"), () => submit("merge", merged.input.value), "primary"),
    ]);
  };
  dialog(tr("审阅 ") + p.path, [
    ...summary,
    auth?.node,
    E("details", {}, E("summary", {}, tr("展开完整对照")), compare),
  ], [
    keep,
    editable && needsMerge ? button(tr("打开合并"), openMerge, "primary") : null,
    editable && !needsMerge ? button(tr("采用提案"), () => submit("apply"), "primary") : null,
  ].filter(Boolean));
}
function reviewDialog() {
  const expected = state.token;
  const note = field(tr("本次确认了什么"));
  const warnings = check(tr("我已阅读上述检查提示并确认处理方式"));
  const protectedChange = state.report.findings.some(
    (x) => x.code === "PROTECTED_CHANGE",
  );
  const auth = check(tr("我明确确认这些受保护内容的变化已获授权"));
  dialog(
    tr("确认双方继续使用的状态"),
    [
      E(
        "p",
        {},
        tr("请先查看文件差异。确认会保存小型文本的内容历史，并把当前内容设为共同基准。"),
      ),
      E("ul", { class: "change-list" }, changeRows(state.report.changes, false)),
      findings(),
      note.node,
      ...(state.report.findings.length ? [warnings.node] : []),
      ...(protectedChange ? [auth.node] : []),
    ],
    [
      button(
        tr("确认已审阅内容"),
        async () => {
          await post(
            "review",
            {
              note: note.input.value,
              actor: "human",
              acknowledge: warnings.input.checked,
              allow_protected: auth.input.checked,
            },
            expected,
          );
          close();
        },
        "primary",
      ),
    ],
  );
}
function tasks() {
  const t = state.state.task;
  const open = (state.state.issues || []).filter((x) => x.status === "open");
  const controls = t
    ? E(
        "div",
        { class: "actions" },
        button(tr("修改共同目标"), () => taskDialog(true), "", t.status === "done"),
        button(
          tr("开始 / 恢复任务"),
          () => post("begin", { actor: "human" }),
          "primary",
          !["planned", "blocked"].includes(t.status),
        ),
      )
    : null;
  const current = section(
    tr("当前任务"),
    t
      ? E(
          "div",
          {},
          badge(statusNames[t.status]),
          E("h3", { class: "task-title" }, t.title),
          E("p", { class: "task-goal" }, t.goal),
          E(
            "ol",
            { class: "task-criteria" },
            t.criteria.map((x) => E("li", {}, x)),
          ),
          controls,
        )
      : E("div", { class: "empty" }, tr("创建一个任务，让双方使用同一份目标。")),
  );
  const issues = open.map((x) =>
    E(
      "div",
      { class: "list-row" },
      E(
        "div",
        {},
        E("p", {}, x.text),
        E("p", { class: "caption" }, when(x.at)),
      ),
      button(tr("记录处理决定"), () => resolveIssueDialog(x.id), "small"),
    ),
  );
  const active = state.active_decisions ?? state.state.decisions;
  const previous = new Map(state.state.decisions.map((d) => [d.id, d]));
  const decisions = active.slice().reverse().map((x) => {
    const history = [];
    const seen = new Set([x.id]);
    let prior = previous.get(x.supersedes);
    while (prior && !seen.has(prior.id)) {
      seen.add(prior.id);
      history.push(E("p", {}, when(prior.at), " · ", prior.text));
      prior = previous.get(prior.supersedes);
    }
    return E("div", { class: "list-row decision-row" },
      E("div", {}, E("p", {}, x.text), E("time", {}, when(x.at)),
        history.length ? expandable(tr("已替代的决定"), history) : null),
      button(tr("更新决定"), () => decisionDialog(x), "small text-action"));
  });
  const receipts = state.state.handoffs
    .slice(-3)
    .reverse()
    .map((x) => {
      const detail = E(
        "details",
        {},
        E("summary", {}, tr("查看累计修改")),
        E("ul", { class: "change-list" }, changeRows(x.changes, false)),
      );
      return E(
        "div",
        { class: "list-row" },
        E(
          "div",
          {},
          badge(statusNames[x.status], x.status === "done" ? "good" : "warn"),
          E("h3", {}, x.task.title),
          E("p", {}, x.note),
          E("p", { class: "caption" }, x.todos.join(tr("；"))),
          detail,
        ),
      );
    });
  const blocker = state.pending.length ? tr("先处理待决定的提案。")
    : needsReview() ? tr("正式交接前，请保存一次当前状态作为交接依据。")
    : open.length ? tr("先处理尚未解决的问题。")
    : t?.status === "active" && state.config.verify.length &&
      !(state.verification_current && state.state.verification?.passed) ? tr("运行已登记的检查后，就能核对并交付。") : "";
  return [
    heading(tr("交接"), t?.title || tr("在这里准备下一位组员接手所需的信息。"),
      [!t || t.status === "done" ? button(tr("新建任务"), () => taskDialog(false), "primary") : null]),
    receipts.length && t?.status === "done" ? section(tr("最近交付"), receipts) : null,
    section(tr("检查与交付"),
      blocker ? E("p", {}, blocker) : null,
      state.pending.length || needsReview()
        ? button(tr("查看最新改动"), () => navigate("changes"), "small")
        : null,
      verificationView(),
      E("div", { class: "actions" },
        state.config.verify.length ? button(tr("运行已审核验证"), verifyDialog) : null,
        t?.status === "active" ? button(tr("核对并交付"), deliverDialog, "primary") : null,
      ),
    ),
    state.state.holds?.length ? section(tr("正在人工编辑"), state.state.holds.map((path) =>
      E("p", {}, path))) : null,
    section(tr("当前决定"), decisions, button(tr("添加决定"), () => decisionDialog(), "small")),
    expandable(tr("任务详情与讨论") + (open.length ? (isEnglish() ? ` (${open.length} open)` : `（${open.length} 个待确认问题）`) : ""),
      current,
      section(tr("待确认问题"), issues, button(tr("提出待确认问题"), issueDialog, "small")),
      expandable(tr("最近操作"), events()),
    ),
    receipts.length && t?.status !== "done" ? expandable(tr("最近交付"), receipts) : null,
  ];
}

function taskDialog(edit) {
  const t = edit ? state.state.task : null;
  const title = field(tr("任务标题"), t?.title || "");
  const goal = field(tr("共同目标"), t?.goal || "", "textarea");
  const criteria = field(
    tr("完成标准（每行一条）"),
    (t?.criteria || []).join("\n"),
    "textarea",
  );
  const expected = state.token;
  dialog(
    edit ? tr("修改当前任务目标") : tr("新建共同任务"),
    [title.node, goal.node, criteria.node],
    [
      button(
        tr("保存任务"),
        async () => {
          await post(
            edit ? "update-task" : "task",
            {
              title: title.input.value,
              goal: goal.input.value,
              criteria: lines(criteria.input.value),
              ...(edit ? {} : { actor: "human" }),
            },
            expected,
          );
          close();
        },
        "primary",
      ),
    ],
  );
}
function decisionDialog(prior) {
  const text = field(tr("已经确定的选择、理由或补充说明"), prior?.text || "", "textarea");
  const expected = state.token;
  dialog(
    prior ? tr("更新决定") : tr("记录共同决定"),
    [text.node],
    [
      button(
        tr("保存决定"),
        async () => {
          await post(
            "decision",
            { text: text.input.value, actor: "human", ...(prior ? { supersedes: prior.id } : {}) },
            expected,
          );
          close();
        },
        "primary",
      ),
    ],
  );
}
function issueDialog() {
  const text = field(tr("需要双方确认的问题"), "", "textarea");
  const expected = state.token;
  dialog(
    tr("提出待确认事项"),
    [text.node],
    [
      button(
        tr("保存问题"),
        async () => {
          await post("issue", { text: text.input.value }, expected);
          close();
        },
        "primary",
      ),
    ],
  );
}
function resolveIssueDialog(id) {
  const resolution = field(tr("最终选择与理由"), "", "textarea");
  const expected = state.token;
  dialog(
    tr("确认处理决定"),
    [resolution.node],
    [
      button(
        tr("标记已解决"),
        async () => {
          await post(
            "issue",
            { issue_id: id, resolution: resolution.input.value },
            expected,
          );
          close();
        },
        "primary",
      ),
    ],
  );
}
function verificationView() {
  const v = state.state.verification;
  if (!v)
    return E(
      "p",
      { class: "caption" },
      state.config.verify.length
        ? tr("尚未运行项目验证。")
        : tr("尚未配置自动验证，可在交付时记录人工核验。"),
    );
  return E(
    "div",
    {},
    badge(
      state.verification_current
        ? v.passed
          ? tr("当前内容验证通过")
          : tr("验证失败")
        : tr("验证已过期，文件或配置发生变化"),
      state.verification_current && v.passed ? "good" : "warn",
    ),
    (v.results || []).map((x) =>
      E(
        "details",
        { open: !x.passed },
        E(
          "summary",
          {},
          x.command.join(" ") + " · " + (x.passed ? tr("通过") : tr("失败")),
        ),
        E(
          "pre",
          { class: "verification-output" },
          (x.error || "") + "\n" + x.output,
        ),
      ),
    ),
  );
}
function verifyDialog() {
  const expected = state.token;
  const allow = check(tr("我已审核以下命令，允许以当前用户权限在本项目中执行"));
  dialog(
    tr("运行项目业务验证"),
    [
      E(
        "p",
        {},
        tr("程序只执行项目地图中已登记的命令，不接收网页临时输入的命令。最长每条 120 秒。"),
      ),
      E("pre", {}, JSON.stringify(state.config.verify, null, 2)),
      allow.node,
    ],
    [
      button(
        tr("执行验证"),
        async () => {
          if (!allow.input.checked) throw new Error(tr("请先审核并勾选允许执行"));
          message(tr("正在运行验证，请等待完成…"));
          await post("verify", { allow_exec: true }, expected);
          close();
          await navigate("tasks");
        },
        "primary",
      ),
    ],
  );
}
function deliverDialog() {
  const expected = state.token;
  const t = state.state.task;
  const note = field(tr("本次完成内容和修改原因"), "", "textarea");
  const todos = field(tr("下一步或待办（每行一条）"), "", "textarea");
  const criteria = t.criteria.map((x) => check(x));
  const manual = field(
    tr("人工核验方法与实际结果（未配置自动验证时必填）"),
    "",
    "textarea",
  );
  const warnings = check(tr("我已复核规则警告及实际成果"));
  const send = async (status) => {
    await post(
      "deliver",
      {
        status,
        note: note.input.value,
        todos: lines(todos.input.value),
        completed_criteria: criteria.flatMap((x, i) =>
          x.input.checked ? [i] : [],
        ),
        manual_verification: manual.input.value,
        acknowledge: warnings.input.checked,
      },
      expected,
    );
    close();
  };
  dialog(
    tr("核对并交付"),
    [
      note.node,
      E(
        "fieldset",
        {},
        E("legend", {}, tr("逐项核对完成标准")),
        criteria.map((x) => x.node),
      ),
      verificationView(),
      ...(!state.config.verify.length ? [manual.node] : []),
      todos.node,
      warnings.node,
      E(
        "p",
        { class: "caption" },
        tr("未审阅变化、未解决事项、失败或过期验证不能标记完成；可保留待处理状态并说明下一步。"),
      ),
    ],
    [
      button(tr("保留待处理"), () => send("blocked")),
      button(tr("标记完成并交付"), () => send("done"), "primary"),
    ],
  );
}
function checkpointDialog() {
  const expected = state.token;
  const note = field(tr("这次保存了什么"), tr("人工修改后的状态"));
  dialog(tr("保存当前状态"), [
    E("p", {}, tr("留下这一版，方便以后对比。")),
    note.node,
  ], [button(tr("保存当前状态"), async () => {
    await post("checkpoint", {note: note.input.value, actor: "human"}, expected);
    close();
    await navigate("history");
  }, "primary")]);
}
async function showRoundFile(path, ref) {
  const data = await get("/api/file?path=" + encodeURIComponent(path)
    + "&to=" + ref.id + (ref.parent ? "&ref=" + ref.parent : ""));
  dialog(path, [
    E("p", {class: "subtle"}, tr("与上一次保存比较")),
    data.diff === null
      ? E("p", {}, tr("此文件未保存完整文本，只能检测字节变化。请使用原文件或其他备份核对。"))
      : diffPreview(data.diff),
    expandable(tr("查看当时的文件全文"), E("div", {class: "text-panels"},
      E("div", {}, E("h3", {}, tr("上一个保存节点")),
        E("pre", {}, data.previous === null ? tr("未保存文本") : data.previous)),
      E("div", {}, E("h3", {}, tr("本次保存")),
        E("pre", {}, data.deleted ? tr("当时已删除") : data.current === null ? tr("未保存文本") : data.current)))),
  ], []);
}
function contentHistory() {
  const rounds = historyData.filter((ref) => ref.kind === "round");
  const number = new Map([...rounds].reverse().map((ref, i) => [ref.id, i + 1]));
  return [
    heading(tr("修改历史"), state.config.name, [
      button(tr("保存当前状态"), checkpointDialog),
    ]),
    E("section", {class: "section history-list", "aria-label": tr("保存记录")}, historyData.length ? historyData.map((ref) => {
      const kind = ref.kind === "round" ? (isEnglish() ? "Round " + number.get(ref.id) : "第 " + number.get(ref.id) + " 轮")
        : ref.kind === "manual" ? tr("手动保存") : tr("早期记录");
      const delta = ref.changes;
      const paths = delta ? [...delta.added, ...delta.modified, ...delta.deleted] : Object.keys(ref.files);
      const operation = (path) => delta?.deleted.includes(path) ? tr("已删除")
        : delta?.added.includes(path) ? tr("已新增") : tr("已修改");
      const task = ref.task;
      return E("details", {class: "history-entry"},
        E("summary", {},
          E("span", {class: "history-kind"}, kind),
          E("span", {class: "history-note", title: ref.note}, ref.note),
          E("time", {class: "history-time", dateTime: ref.at, title: when(ref.at)},
            new Date(ref.at).toLocaleString(document.documentElement.lang, {month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false}))),
        expandable(tr("详情"), E("p", {}, ref.note),
          task ? E("p", {}, tr("目标 · ") + task.goal) : null,
          E("p", {}, tr("验证 · ") + (ref.checks || tr("未记录"))),
          E("p", {class: "caption"}, tr("记录来源 · ") + ref.actor)) ,
        paths.length ? table([tr("文件"), tr("变化"), tr("操作")], paths.map((path) => {
          const info = ref.files[path];
          return [path, (delta ? operation(path) + " · " : "")
            + (info ? info.text_available ? tr("文本") : tr("仅指纹") : tr("本次已删除")),
            E("div", {class: "actions"},
              ref.kind ? button(tr("看变化"), () => showRoundFile(path, ref), "small") : null,
              info || state.files.some((file) => file.path === path)
                ? button(tr("对比现在"), () => showFile(path, ref.id, true, tr("保存于 ") + when(ref.at)), "small") : null)];
        })) : E("p", {class: "empty"}, tr("文件没有变化。")),
        delta ? expandable(tr("全部文件"), table([tr("文件"), tr("内容"), tr("操作")],
          Object.entries(ref.files).map(([path, info]) => [path,
            info.text_available ? tr("文本") : tr("仅指纹"),
            button(tr("查看当时内容"), () => showRoundFile(path, ref), "small")]))) : null,
      );
    }) : E("p", {class: "empty"}, tr("还没有记录。完成一轮后会自动保存。"))),
    expandable(tr("保存范围"), E("p", {}, tr("每轮登记完成后自动保存，也可手动保存。保存不代表接受结果。文本去重留存；二进制和超过 1 MB 的文件仅记录变化。"))),
  ];
}
function settings() {
  const expected = state.token;
  const c = state.config;
  const name = field(tr("项目名称"), c.name);
  const entries = E("div");
  const editors = [];
  function addEntry(
    value = { path: "", role: "work", purpose: "", derived_from: [] },
  ) {
    const path = field(tr("项目内相对路径"), value.path);
    const purpose = field(tr("用途"), value.purpose);
    const select = E(
      "select",
      { "aria-label": tr("文件职责") },
      Object.entries(roleNames)
        .filter(([k]) => k !== "unmapped")
        .map(([key, label]) => E("option", { value: key }, label)),
    );
    select.value = value.role;
    const sources = field(
      tr("生成依据（每行一个相对路径；生成成果需填写）"),
      (value.derived_from || []).join("\n"),
      "textarea",
    );
    const row = E("div", { class: "entry-editor" });
    const generation = field(
      tr("生成方法（说明文字，不会自动执行）"),
      value.generation || "",
    );
    const item = {
      row,
      path,
      purpose,
      select,
      sources,
      generation,
      original: value,
      removed: false,
    };
    editors.push(item);
    row.append(
      E(
        "div",
        { class: "entry-row" },
        path.node,
        E("label", { class: "field" }, E("span", {}, tr("职责")), select),
        purpose.node,
        button(
          tr("移除登记"),
          () => {
            item.removed = true;
            settingsDirty = true;
            row.remove();
          },
          "small",
        ),
      ),
      sources.node,
      generation.node,
    );
    entries.append(row);
  }
  c.entries.forEach(addEntry);
  const protectedPaths = field(
    tr("保护路径（每行一个；保护提示不等同于操作系统禁止写入）"),
    c.protected.join("\n"),
    "textarea",
  );
  const ignored = field(
    tr("忽略规则（每行一个；忽略后不会扫描该目录）"),
    c.ignore.join("\n"),
    "textarea",
  );
  const verify = field(
    tr("已审核的验证命令（JSON 参数数组，禁止填写 shell 拼接命令）"),
    JSON.stringify(c.verify, null, 2),
    "textarea",
  );
  const reviewed = check(
    tr("我已核对各入口用途、来源关系、保护范围和验证命令"),
    c.reviewed,
  );
  return [
    heading(
      tr("项目设置"),
      tr("登记重要文件、来源和核验方式。"),
    ),
    section(
      tr("项目地图"),
      name.node,
      entries,
      button(tr("添加入口"), () => { settingsDirty = true; addEntry(); }),
      protectedPaths.node,
      E(
        "details",
        {},
        E("summary", {}, tr("忽略与验证设置")),
        ignored.node,
        verify.node,
      ),
      reviewed.node,
      button(tr("助手接入与共享"), connectAssistant, "quiet"),
      button(
        tr("保存设置"),
        async () => {
          const config = {
            ...c,
            name: name.input.value,
            reviewed: reviewed.input.checked,
            protected: lines(protectedPaths.input.value),
            ignore: lines(ignored.input.value),
            verify: JSON.parse(verify.input.value),
            entries: editors
              .filter((x) => !x.removed)
              .map((x) => ({
                ...x.original,
                path: x.path.input.value.trim(),
                role: x.select.value,
                purpose: x.purpose.input.value.trim(),
                generation: x.generation.input.value.trim(),
                derived_from: [],
                ...(lines(x.sources.input.value).length
                  ? { derived_from: lines(x.sources.input.value) }
                  : {}),
              })),
          };
          await post("configure", { config }, expected);
        },
        "primary",
      ),
    ),
  ];
}
function copyable(label, text) {
  const area = E("textarea", { readonly: "", rows: "7", "aria-label": label, value: text });
  const feedback = E("span", { class: "caption", role: "status" });
  return [
    area,
    button(tr("复制"), async () => {
      try {
        await navigator.clipboard.writeText(text);
        feedback.textContent = tr("已复制。");
      } catch {
        area.focus();
        area.select();
        feedback.textContent = tr("内容已选中，请用系统快捷键复制。");
      }
    }),
    feedback,
  ];
}
async function connectAssistant() {
  const entries = [
    ["agents", tr("Cursor 或支持 AGENTS.md 的助手")],
    ["codex", "Codex"],
    ["claude", "Claude Code"],
    ["gemini", "Gemini CLI"],
  ];
  const expected = state.token;
  const select = E("select", { "aria-label": tr("选择助手") },
    entries.map(([key, label]) => E("option", { value: key }, label)),
  );
  const info = E("p", { class: "caption" });
  const submit = button(tr("接入此项目"), async () => {
    await post("link-agent", { assistant: select.value }, expected);
    close();
    message(tr("项目入口已写入。在同一目录重新打开助手会话一次。"));
  }, "primary");
  const refresh = () => {
    const entry = state.assistants[select.value];
    info.textContent = entry.file + (entry.ready
      ? tr(" 已就绪。用助手打开同一目录即可接续。")
      : tr(" 将加入项目接续入口，原有内容保留。")) + (select.value === "gemini"
      ? tr(" Gemini CLI 需要已经可用的企业许可或 API 访问。") : "");
    submit.disabled = entry.ready;
  };
  select.onchange = refresh;
  refresh();
  dialog(tr("助手接入与共享"), [
    E("p", {}, tr("选择助手并接入一次。目标、提案和交接在同一个项目中共享。")),
    select,
    info,
    E("details", {},
      E("summary", {}, tr("其他助手或临时共享")),
      button(tr("查看本机接续指令"), async () => {
        const { prompt } = await get("/api/connect");
        dialog(tr("本机助手指令"), copyable(tr("本机助手接续指令"), prompt));
      }),
      button(tr("预览共享上下文"), async () => {
        const context = await get("/api/context");
        dialog(tr("预览共享上下文"), [
          E("p", {}, tr("内容可能包含文件路径和文字差异，请先核对再分享。")),
          ...copyable(tr("共享上下文"), JSON.stringify(context, null, 2)),
        ]);
      }),
    ),
  ], [submit]);
}
$("refresh").onclick = guarded(async () => {
  await load();
  message("");
});
let settingsDirty = false;
$("content").addEventListener("input", () => {
  if (page === "settings") settingsDirty = true;
});
function switchLanguage() {
  if (modal.open || settingsDirty) return;
  if (applyLanguage() && state) {
    $("connection").textContent = tr("本机");
    message("");
    render();
  }
}
let syncing = false;
async function syncLanguage() {
  if (syncing || document.hidden) return;
  syncing = true;
  try {
    const info = await get("/api/language");
    if (!preferenceKey) readPreference(info.project);
    conversationLanguage = info.language;
    switchLanguage();
  } finally {
    syncing = false;
  }
}
picker.onchange = () => {
  savePreference();
  if (settingsDirty) {
    message(isEnglish() ? "Language will change after you save or leave settings." : "保存或离开设置页后切换语言。");
    return;
  }
  switchLanguage();
};
modal.addEventListener("close", switchLanguage);
const pollLanguage = () => syncLanguage().catch(() => {}); // state refresh reports connection errors
window.addEventListener("languagechange", switchLanguage);
document.addEventListener("visibilitychange", pollLanguage);
setInterval(pollLanguage, 3000);
applyLanguage();
$("connection").textContent = tr("连接中");
$("content").textContent = tr("正在读取项目，请稍候…");
pollLanguage().then(load).catch((error) => {
  message(error.message, true);
  $("connection").textContent = tr("连接失败");
});
// Never replace an open editor with background refreshes. Explicit saves use its original token.
setInterval(() => {
  if (!modal.open && !document.hidden && page === "overview" && !document.querySelector(".nav-more[open], .expandable[open], .long-point[open], .last-progress[open], .home-tree input:focus"))
    get("/api/state").then((fresh) => {
      if (modal.open || page !== "overview" || document.querySelector(".nav-more[open], .expandable[open], .long-point[open], .last-progress[open], .home-tree input:focus")) return;
      $("connection").textContent = tr("本机");
      if (fresh.token !== state?.token || fresh.configured !== state?.configured) {
        state = fresh;
        render();
      }
    }).catch((error) => {
      message(tr("连接中断：") + error.message, true);
    });
}, 15000);
