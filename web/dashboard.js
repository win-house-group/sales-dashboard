import {
  alertTotals, caseIsModified, caseIsNew, compare, diffStr, fmtDay, layoutLine,
  pct, periodsFor, repsIn, seriesFor, ymd,
} from "./logic.js";

const TW = ["一部", "二部", "三部", "管理層(台灣)", "MIS", "PM"];
const CN = ["深圳", "廈門", "上海", "成都", "北京", "香港", "管理層(大陸)"];
const UNIT_PILLS = ["一部", "二部", "三部", "深圳", "上海", "成都", "北京", "香港", "廈門", "管理層(台灣)", "管理層(大陸)", "MIS", "PM", "未對應"];
const SHORT = {
  "管理層(台灣)": "管理層",
  "管理層(大陸)": "陸管理",
};
const SCALES = [["week", "週"], ["month", "月"], ["quarter", "季"], ["year", "年"]];
const INK = "#1A1A1A";
const NEW = { k: "nw", t: "新增案件", en: "New Cases", unit: "筆" };
const TRACK = { k: "md", t: "舊案追蹤更新", en: "Tracked Updates", unit: "筆" };
const FRESH = { k: "nc", t: "新客戶", en: "New Customers", unit: "家" };
const CLOSED = { k: "cl", t: "結案", en: "Closed", unit: "筆" };

export function mountDashboard(root, data, session, onLogout) {
  const state = {
    yt: "cal",
    year: String(ymd(data.exportDay)[0]),
    scale: "week",
    dept: "all",
    rep: "all",
    ex: true,
    detail: null,
    tab: "a_overdue",
    q: "",
    page: 1,
    open: new Set(),
    expandAll: false,
  };
  const draw = () => {
    root.innerHTML = view(data, state, session);
    bind(root, data, state, draw, onLogout);
  };
  draw();
}

function view(data, s, session) {
  const yopts = yearOptionsSafe(s.yt, data);
  const yo = yopts.find((o) => String(o.year) === s.year) || yopts[yopts.length - 1];
  const ps = yo ? periodsFor(s.yt, yo.year, s.scale, data.firstDay, data.exportDay) : [];
  const present = new Set(data.pairs.map((p) => p[1]));
  if (present.size === 1 && s.dept === "all") s.dept = [...present][0];
  const units = deptUnits(s.dept, present);
  if (units && s.dept !== "all" && s.dept !== "tw" && s.dept !== "cn" && !present.has(s.dept)) s.dept = "all";
  const single = s.dept !== "all" && s.dept !== "tw" && s.dept !== "cn" && present.has(s.dept);
  const reps = single ? repsIn(data.pairs, [s.dept], s.ex) : [];
  const repSel = single && s.rep !== "all" && reps.includes(s.rep) ? s.rep : "";
  const flt = { units, rep: repSel, ex: s.ex };
  const ser = seriesFor(data, ps, flt);
  const detailIndex = s.detail == null ? Math.max(ps.length - 1, 0) : Math.min(s.detail, Math.max(ps.length - 1, 0));
  const period = ps[detailIndex];
  const exOf = new Map(data.pairs.map((p) => [p[0], p[2]]));
  const visible = (row) => (!units || units.includes(row.unit)) && (!repSel || row.owner === repSel) && (s.ex || !row.ex);
  const cases = data.cases.filter((row) => visible(row));
  const alerts = data.alerts.filter((row) => visible({ ...row, ex: exOf.get(row.owner) || "" }));
  const fresh = period ? data.newCustomers.filter((row) => visible({ ...row, ex: exOf.get(row.owner) || "" }) && row.createdDay >= period.start && row.createdDay <= period.end) : [];
  const newer = period ? cases.filter((row) => caseIsNew(row, period.start, period.end)) : [];
  const tracked = period ? cases.filter((row) => caseIsModified(row, period.start, period.end)) : [];
  const counts = alertTotals(data.al, data.pairs, flt);
  s._ps = ps;
  s._caseIds = [...newer, ...tracked].map((row) => row.id);
  return `
    <header class="top">
      <img src="brand/Win-House-Group-bk.png" alt="Win-House Group" width="186" height="32">
      <div class="top-side">
        <span>${esc(session.name)}・${esc(session.scopeLabel)}</span>
        <button type="button" class="btn btn-line" id="logout">登出</button>
      </div>
    </header>
    <main>
      <div class="head-row">
        <h1 class="wh-title">案件趨勢 <span class="en">Cases</span></h1>
        <p class="cadence">每週更新 · ${esc(data.exportLabel)}${data.exportTime ? " " + esc(data.exportTime) : ""}</p>
      </div>
      <section class="wh-card filters">
        <div class="ctl">
          <div class="grp"><span class="lab">財年</span><div class="seg" role="group" aria-label="財年">
            ${seg("yt", "cal", "一般 1–12月", s.yt)}${seg("yt", "fy", "日本財年 4–3月", s.yt)}
          </div></div>
          <div class="grp"><span class="lab">期間</span><div class="seg" role="group" aria-label="期間">
            ${SCALES.map(([v, l]) => seg("scale", v, l, s.scale)).join("")}
          </div></div>
          ${s.scale === "year" ? "" : `<label class="field year"><span>年度</span><select data-field="year">${yopts.map((o) => `<option value="${o.year}" ${String(o.year) === String(yo?.year) ? "selected" : ""}>${esc(o.label)}</option>`).join("")}</select></label>`}
          <button type="button" class="btn btn-line expand" id="expand-all" aria-pressed="${s.expandAll ? "true" : "false"}">全部展開／收合</button>
        </div>
        ${deptFilters(present, s.dept)}
        ${single ? `<div class="ctl rep-row"><label class="field"><span>業務</span><select data-field="rep"><option value="all" ${repSel ? "" : "selected"}>全部</option>${reps.map((name) => `<option value="${esc(name)}" ${name === repSel ? "selected" : ""}>${esc(name)}</option>`).join("")}</select></label><label class="switch"><input type="checkbox" id="ex" ${s.ex ? "checked" : ""}> 含離職／留停</label></div>` : `<div class="ctl"><label class="switch"><input type="checkbox" id="ex" ${s.ex ? "checked" : ""}> 含離職／留停</label></div>`}
      </section>
      <div class="pair">
        ${kpi(NEW, compare(ser.nw, ps, data.firstDay))}
        ${kpi(TRACK, compare(ser.md, ps, data.firstDay))}
      </div>
      <div class="pair">
        ${chartCard(NEW, ser.nw, ps)}
        ${chartCard(TRACK, ser.md, ps)}
      </div>
      <div class="pair lists">
        ${caseBlock(NEW, newer, "此期間沒有新增案件。", s.open)}
        ${caseBlock(TRACK, tracked, "此期間沒有舊案追蹤更新。", s.open)}
      </div>
      <div class="pair">
        ${kpi(FRESH, compare(ser.nc, ps, data.firstDay))}
        ${kpi(CLOSED, compare(ser.cl, ps, data.firstDay))}
      </div>
      <div class="pair">
        ${chartCard(FRESH, ser.nc, ps, fresh)}
        ${chartCard(CLOSED, ser.cl, ps)}
      </div>
      <section class="wh-card">
        <h2 class="wh-title">客戶追蹤 <span class="en">Follow-up</span></h2>
        <div class="three">${stat(counts[0], "A 級逾期", "Overdue")}${stat(counts[1], "3 個月提醒", "Reminder")}${stat(counts[2], "6 個月警告", "Warning")}</div>
        ${alertBlock(alerts, s)}
      </section>
      ${reassign(data.reassignment)}
    </main>`;
}

function deptFilters(present, current) {
  const regions = [];
  if (present.size > 1) regions.push(["all", "整體"]);
  const hasTw = TW.some((id) => present.has(id));
  const hasCn = CN.some((id) => present.has(id));
  if (hasTw && (hasCn || [...present].some((id) => !TW.includes(id)))) regions.push(["tw", "台灣"]);
  if (hasCn && (hasTw || [...present].some((id) => !CN.includes(id)))) regions.push(["cn", "大陸"]);
  const units = [...UNIT_PILLS.filter((id) => present.has(id)), ...[...present].filter((id) => !UNIT_PILLS.includes(id))];
  const regionSeg = regions.length ? `<div class="grp"><span class="lab">部門</span><div class="seg" role="group" aria-label="部門">${regions.map(([id, label]) => seg("dept", id, label, current)).join("")}</div></div>` : `<div class="grp"><span class="lab">部門</span></div>`;
  return `<div class="ctl">${regionSeg}</div><div class="ctl"><div class="seg wrap" role="group" aria-label="單位">${units.map((id) => seg("dept", id, SHORT[id] || id, current)).join("")}</div></div>`;
}

function deptUnits(dept, present) {
  if (dept === "all") return null;
  if (dept === "tw") return TW.filter((id) => present.has(id));
  if (dept === "cn") return CN.filter((id) => present.has(id));
  return present.has(dept) ? [dept] : null;
}

function yearOptionsSafe(yt, data) {
  const first = data.firstDay;
  const exp = data.exportDay;
  const out = [];
  const a = ymd(first)[0] - 1;
  const b = ymd(exp)[0];
  for (let y = a; y <= b; y++) {
    const sm = yt === "fy" ? 4 : 1;
    const start = Math.round(Date.UTC(y, sm - 1, 1) / 86400000);
    const end = Math.round(Date.UTC(y + 1, sm - 1, 1) / 86400000) - 1;
    if (end < first || start > exp) continue;
    const span = yt === "fy" ? `${y}/4–${y + 1}/3` : String(y);
    const label = yt === "fy" ? `FY${y}（${span}）` : String(y);
    out.push({ year: y, label });
  }
  return out;
}

function bind(root, data, s, draw, onLogout) {
  root.querySelector("#logout").onclick = onLogout;
  root.querySelectorAll("[data-set]").forEach((btn) => {
    btn.onclick = () => {
      s[btn.dataset.set] = btn.dataset.val;
      if (btn.dataset.set === "dept" && !isSingle(btn.dataset.val)) s.rep = "all";
      if (btn.dataset.set !== "detail") s.detail = null;
      draw();
    };
  });
  root.querySelectorAll("select[data-field]").forEach((el) => {
    el.onchange = () => {
      const field = el.dataset.field;
      if (field === "detail") s.detail = Number(el.value);
      else {
        s[field] = el.value;
        if (field !== "rep") s.detail = null;
      }
      draw();
    };
  });
  const ex = root.querySelector("#ex");
  if (ex) ex.onchange = () => { s.ex = ex.checked; s.detail = null; draw(); };
  const expand = root.querySelector("#expand-all");
  if (expand) expand.onclick = () => {
    if (s.expandAll) {
      s.expandAll = false;
      s.open = new Set();
    } else {
      s.expandAll = true;
      s.open = new Set(s._caseIds || []);
    }
    draw();
  };
  root.querySelectorAll("[data-case]").forEach((btn) => {
    btn.onclick = () => {
      const id = btn.dataset.case;
      if (s.open.has(id)) s.open.delete(id);
      else s.open.add(id);
      s.expandAll = s._caseIds.length > 0 && s._caseIds.every((item) => s.open.has(item));
      draw();
      root.querySelector(`[data-case="${CSS.escape(id)}"]`)?.scrollIntoView({ block: "nearest" });
    };
  });
  root.querySelectorAll("[data-tab]").forEach((btn) => { btn.onclick = () => { s.tab = btn.dataset.tab; s.page = 1; draw(); }; });
  const q = root.querySelector("#q");
  if (q) q.oninput = () => { s.q = q.value; s.page = 1; draw(); q.focus(); const pos = q.value.length; q.setSelectionRange(pos, pos); };
  root.querySelectorAll("[data-page]").forEach((btn) => { btn.onclick = () => { s.page = Number(btn.dataset.page); draw(); }; });
  root.querySelectorAll("[data-point]").forEach((node) => {
    node.onclick = () => { s.detail = Number(node.dataset.point); draw(); };
  });
}

function isSingle(dept) {
  return dept !== "all" && dept !== "tw" && dept !== "cn";
}

function seg(key, val, label, current) {
  const on = current === val;
  return `<button type="button" data-set="${key}" data-val="${esc(val)}" aria-pressed="${on ? "true" : "false"}">${esc(label)}</button>`;
}

function kpi(metric, cmp) {
  const cur = cmp.cur;
  const prev = cmp.prev;
  const tone = cur == null || prev == null || cur === prev ? "flat" : cur > prev ? "up" : "down";
  const arrow = tone === "up" ? "▲" : tone === "down" ? "▼" : "–";
  return `<article class="wh-card wh-stat"><p class="sc-title">${esc(metric.t)} <span class="en">${esc(metric.en)}</span></p><p class="sc-big">${cur ?? "–"}<small>${esc(metric.unit)}</small></p>${prev != null && cur != null ? `<span class="delta ${tone}">${arrow} ${diffStr(cur, prev)}（${pct(cur, prev)}）</span>` : ""}<p class="sc-sub">${cmp.curLabel ? esc(cmp.curLabel) + " 對 " + esc(cmp.prevLabel || "—") : ""}</p></article>`;
}

function chartCard(metric, values, ps, fresh) {
  return `<section class="wh-card chart-card"><h2 class="wh-title">${esc(metric.t)} <span class="en">${esc(metric.en)}</span></h2>${lineSvg(values, ps, metric.k)}${fresh ? newCustomers(fresh) : ""}</section>`;
}

function lineSvg(values, ps, key) {
  if (!values.length) return `<p class="muted">沒有可顯示的期間。</p>`;
  const hollowLast = ps.length > 0 && ps[ps.length - 1].partial;
  const hollowFirst = ps.length > 0 && ps[0].lead && key !== "md";
  const L = layoutLine(values, ps.map((p) => p.label), hollowLast, hollowFirst);
  const left = L.l || 72;
  const base = L.ticks[0]?.y ?? L.H - 48;
  const solid = hollowLast && L.pts.length > 1 ? L.pts.slice(0, -1) : L.pts;
  const area = solid.length ? `M ${solid[0].x.toFixed(1)} ${base} ` + solid.map((p) => `L ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ") + ` L ${solid.at(-1).x.toFixed(1)} ${base} Z` : "";
  const gid = "g" + key;
  const ticks = L.ticks.map((t) => `<line x1="${left}" x2="${L.W - 20}" y1="${t.y}" y2="${t.y}" stroke="#E5E5E5"/><text x="${left - 8}" y="${t.y + 6}" text-anchor="end" font-size="16" fill="#737373" font-family="Inter">${Math.round(t.v * 10) / 10}</text>`).join("");
  const xl = L.xl.map((x) => `<text x="${x.x}" y="${L.H - 16}" text-anchor="middle" font-size="16" fill="#737373" font-family="Inter">${esc(x.t)}</text>`).join("");
  const pts = L.pts.map((p, i) => `<g data-point="${i}" style="cursor:pointer"><circle cx="${p.x}" cy="${p.y}" r="14" fill="transparent"/><circle cx="${p.x}" cy="${p.y}" r="${p.hollow ? 4.5 : 4}" fill="${p.hollow ? "#fff" : INK}" stroke="${INK}" stroke-width="1.5"/><text x="${p.x}" y="${p.up ? p.y - 12 : p.y + 22}" text-anchor="middle" font-size="16" font-weight="700" fill="#1A1A1A" font-family="Inter, Noto Sans TC">${p.v}</text></g>`).join("");
  return `<div class="chart"><svg viewBox="0 0 ${L.W} ${L.H}" role="img"><defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${INK}" stop-opacity="0.28"/><stop offset="100%" stop-color="${INK}" stop-opacity="0.02"/></linearGradient></defs>${ticks}${xl}${area ? `<path d="${area}" fill="url(#${gid})"/>` : ""}${L.pts.length > 1 ? `<polyline points="${L.path}" fill="none" stroke="${INK}" stroke-width="2.5" stroke-linejoin="round"/>` : ""}${L.dash ? `<polyline points="${L.dash}" fill="none" stroke="${INK}" stroke-width="2" stroke-dasharray="5 4"/>` : ""}${pts}</svg></div>`;
}

function newCustomers(rows) {
  if (!rows.length) return "";
  return `<div class="wh-table-wrap"><table class="wh-table"><thead><tr>${["業務", "客戶", "等級", "首筆案件", "建立日期"].map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr><td>${esc(r.owner)}</td><td>${esc(r.customer)}</td><td>${esc(r.grade || "未分級")}</td><td>${esc(r.firstCase)}</td><td class="num">${fmtDay(r.createdDay)}</td></tr>`).join("")}</tbody></table></div>`;
}

function caseBlock(metric, rows, empty, open) {
  const ordered = [...rows].sort((a, b) => (b.modifiedDay || b.createdDay || 0) - (a.modifiedDay || a.createdDay || 0) || String(a.name).localeCompare(String(b.name), "zh-Hant"));
  const body = ordered.length ? `<div class="wh-table-wrap"><table class="wh-table cases"><thead><tr><th>案件名稱</th><th>客戶</th><th>業務</th><th>階段</th><th>上次修改</th></tr></thead><tbody>${ordered.map((row) => {
    const on = open.has(row.id);
    return `<tr class="${on ? "open" : ""}"><td><button type="button" class="case-name" data-case="${esc(row.id)}" aria-expanded="${on}">${esc(row.name)}</button></td><td>${esc(row.customer || "—")}</td><td>${esc(row.owner || "—")}</td><td>${esc(row.stage || "—")}</td><td class="num">${fmtDay(row.modifiedDay)}</td></tr>${on ? `<tr class="detail-row"><td colspan="5">${detail(row)}</td></tr>` : ""}`;
  }).join("")}</tbody></table></div>` : `<p class="muted">${esc(empty)}</p>`;
  return `<section class="wh-card"><div class="row-between"><h2 class="wh-title">${esc(metric.t)} <span class="en">${esc(metric.en)}</span></h2><span class="count">${ordered.length} 筆</span></div>${body}</section>`;
}

const DETAIL_FIELDS = [
  ["客戶", (row) => row.customer],
  ["聯絡人", (row) => row.contact],
  ["案件名稱", (row) => row.name],
  ["機種名稱 Model Name", (row) => row.modelName],
  ["終端客戶 End Customer", (row) => row.endCustomer],
  ["種類", (row) => row.kind],
  ["ODM/OEM", (row) => row.odmOem],
  ["需求特定值", (row) => row.requirement],
  ["應用產品 Application", (row) => row.application],
  ["IC品牌/料號", (row) => row.icPart],
  ["EVT Date", (row) => row.evtDate],
  ["DVT Date", (row) => row.dvtDate],
  ["PVT Date", (row) => row.pvtDate],
  ["MP Date", (row) => row.mpDate],
  ["進展", (row) => row.progress, true],
  ["產品料號備註", (row) => row.partNote],
  ["階段", (row) => row.stage],
  ["Close理由", (row) => row.closeReason],
  ["本案幣別", (row) => row.currency],
  ["數量單位", (row) => row.qtyUnit],
  ["月需求 (K set/Month)", (row) => row.monthlyDemand],
  ["下次追蹤日期提醒", (row) => (row.followDay ? fmtDay(row.followDay) : "")],
  ["Project Type", (row) => row.projectType],
  ["Sales", (row) => row.owner],
  ["主要購買品牌/供應商", (row) => row.mainBrand],
  ["建立日期", (row) => (row.createdDay ? fmtDay(row.createdDay) : "")],
  ["上次修改日期", (row) => (row.modifiedDay ? fmtDay(row.modifiedDay) : "")],
];

function detail(row) {
  const fields = DETAIL_FIELDS.flatMap(([label, read, prominent]) => {
    const text = String(read(row) || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();
    if (!text) return [];
    return `<div class="${prominent ? "progress-row" : ""}"><dt>${esc(label)}</dt><dd class="${prominent ? "progress" : ""}">${esc(text)}</dd></div>`;
  }).join("");
  const history = Array.isArray(row.stageHistory) ? row.stageHistory : [];
  const timeline = history.length
    ? `<ol class="timeline">${history.map((item) => `<li><time>${fmtDay(item.date)}</time><span>${esc(item.stage || "—")}</span></li>`).join("")}</ol>`
    : "";
  return `<div class="detail-panel"><dl class="spec">${fields}</dl>${timeline}</div>`;
}

function alertBlock(rows, s) {
  const tabs = [["a_overdue", "A 級逾期"], ["remind", "3 個月提醒"], ["warning", "6 個月警告"]];
  const q = s.q.trim().toLowerCase();
  const filtered = rows.filter((row) => row.kind === s.tab && (!q || `${row.customer} ${row.owner} ${row.lastCase}`.toLowerCase().includes(q)));
  const pages = Math.max(1, Math.ceil(filtered.length / 40));
  const page = Math.min(s.page, pages);
  const slice = filtered.slice((page - 1) * 40, page * 40);
  return `<div class="seg tabs" role="group">${tabs.map(([id, label]) => `<button type="button" data-tab="${id}" aria-pressed="${s.tab === id ? "true" : "false"}">${label} ${rows.filter((r) => r.kind === id).length}</button>`).join("")}</div>
    <input id="q" class="search" placeholder="搜尋客戶或業務" value="${esc(s.q)}">
    ${slice.length ? `<div class="wh-table-wrap"><table class="wh-table"><thead><tr>${["業務", "客戶", "等級", "最近案件", "建立日期", "距今"].map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${slice.map((r) => `<tr><td>${esc(r.owner)}</td><td>${esc(r.customer)}</td><td>${esc(r.grade || "未分級")}</td><td>${esc(r.lastCase)}</td><td class="num">${fmtDay(r.lastDay)}</td><td class="num">${r.days} 天</td></tr>`).join("")}</tbody></table></div>` : `<p class="muted">這個範圍沒有符合的客戶。</p>`}
    ${pages > 1 ? `<div class="pager"><span>第 ${page} / ${pages} 頁</span><button type="button" class="btn btn-line" data-page="${page - 1}" ${page <= 1 ? "disabled" : ""}>上一頁</button><button type="button" class="btn btn-line" data-page="${page + 1}" ${page >= pages ? "disabled" : ""}>下一頁</button></div>` : ""}`;
}

function reassign(data) {
  const owners = data.byOwner || [];
  const units = data.byUnit || [];
  const table = (title, headers, body) => body.length ? `<div class="wh-table-wrap"><h3>${title}</h3><table class="wh-table"><thead><tr>${headers.map((h, i) => `<th class="${i ? "num" : ""}">${h}</th>`).join("")}</tr></thead><tbody>${body.map((cells) => `<tr>${cells.map((c, i) => `<td class="${i ? "num" : ""}">${esc(String(c))}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : "";
  return `<section class="wh-card" id="reassign"><h2 class="wh-title">離職案件 <span class="en">Reassignment</span></h2>${owners.length + units.length ? "" : `<p class="muted">這個範圍沒有待分派的離職案件。</p>`}
    ${table("依原業務", ["原業務", "單位", "離職案件", "未結案", "已計入團隊", "尚待分派"], owners.map((r) => [r.owner, r.unit, r.total, r.open, r.assigned, r.pending]))}
    ${table("依建議單位", ["單位", "離職案件", "已計入團隊", "尚待分派"], units.map((r) => [r.unit, r.total, r.assigned, r.pending]))}</section>`;
}

function stat(value, label, en) {
  return `<div class="mini"><b>${Number(value).toLocaleString("zh-Hant")}</b><span>${esc(label)} <span class="en">${esc(en)}</span></span></div>`;
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
}
