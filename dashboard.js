import {
  alertTotals, caseIsModified, caseIsNew, compare, diffStr, fmtDay, layoutLine, md2,
  pct, periodsFor, repsIn, seriesFor, unitLabel, UNIT_ORDER, ymd,
} from "./logic.js";

const METRICS = [
  { k: "nw", t: "新增案件", d: "建立日期落在該期間的案件。2025/5/16 一次性匯入不計。", unit: " 筆" },
  { k: "md", t: "修改案件", d: "上次修改落在該期間、且建立日早於期間起日。同一人同日 20 筆以上的批次修改已排除。", unit: " 筆" },
  { k: "nc", t: "新客戶", d: "客戶第一筆案件的建立日落在該期間。", unit: " 家" },
  { k: "cl", t: "結案", d: "階段為「7 專案結束」，且上次修改落在該期間。批次修改不算。", unit: " 筆" },
  { k: "act", t: "活躍業務", d: "該期間新增或修改過至少一筆案件的人數。批次修改不算。", unit: " 人" },
];
const SCALES = [["week", "週"], ["month", "月"], ["quarter", "季"], ["year", "年"]];
const RANK = ["#2D2A28", "#595550", "#8A857A", "#B5B0A4", "#D9D9D9"];
const INK = "#2D2A28";

export function mountDashboard(root, data, session, onLogout) {
  const state = { yt: "cal", year: String(ymd(data.exportDay)[0]), scale: "week", unit: "all", rep: "all", ex: true, detail: null, tab: "a_overdue", q: "", page: 1, open: null };
  const draw = () => { root.innerHTML = view(data, state, session); bind(root, data, state, draw, onLogout); };
  draw();
}

function view(data, s, session) {
  const yopts = yearOptionsSafe(s.yt, data);
  const yo = yopts.find((o) => String(o.year) === s.year) || yopts[yopts.length - 1];
  const ps = yo ? periodsFor(s.yt, yo.year, s.scale, data.firstDay, data.exportDay) : [];
  const unitsPresent = [...new Set(data.pairs.map((p) => p[1]))];
  const unitIds = [...UNIT_ORDER.filter((id) => unitsPresent.includes(id)), ...unitsPresent.filter((id) => !UNIT_ORDER.includes(id))];
  const reps = repsIn(data.pairs, s.unit === "all" ? null : [s.unit], s.ex);
  const repSel = s.rep !== "all" && reps.includes(s.rep) ? s.rep : "";
  const flt = { units: s.unit === "all" ? null : [s.unit], rep: repSel, ex: s.ex };
  const ser = seriesFor(data, ps, flt);
  const detailIndex = s.detail == null ? Math.max(ps.length - 1, 0) : Math.min(s.detail, Math.max(ps.length - 1, 0));
  const period = ps[detailIndex];
  const exOf = new Map(data.pairs.map((p) => [p[0], p[2]]));
  const visible = (row) => (s.unit === "all" || row.unit === s.unit) && (!repSel || row.owner === repSel) && (s.ex || !row.ex);
  const cases = data.cases.filter((row) => visible(row));
  const alerts = data.alerts.filter((row) => visible({ ...row, ex: exOf.get(row.owner) || "" }));
  const fresh = period ? data.newCustomers.filter((row) => visible({ ...row, ex: exOf.get(row.owner) || "" }) && row.createdDay >= period.start && row.createdDay <= period.end) : [];
  const newer = period ? cases.filter((row) => caseIsNew(row, period.start, period.end)) : [];
  const modified = period ? cases.filter((row) => caseIsModified(row, period.start, period.end)) : [];
  const counts = alertTotals(data.al, data.pairs, flt);
  const rank = rankUnits(data, period, s, repSel);
  const maxRank = rank[0]?.n || 1;
  s._ps = ps;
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
        <div><p class="wh-kicker">Cases</p><h1 class="wh-title">案件趨勢</h1></div>
        <p class="cadence">每週更新 · ${esc(data.exportLabel)}${data.exportTime ? " " + esc(data.exportTime) : ""}</p>
      </div>
      <p class="muted">你目前看到的是${esc(session.scopeLabel)}。不含金額與機率。</p>
      <section class="wh-card filters">
        <div class="pills">
          ${pill("yt", "cal", "西元年（1 月起算）", s.yt)}${pill("yt", "fy", "日本財年（4 月起算）", s.yt)}
          <span class="rule"></span>
          ${SCALES.map(([v, l]) => pill("scale", v, l, s.scale)).join("")}
        </div>
        <div class="grid4">
          ${select("year", "年度", s.scale === "year", (yo ? String(yo.year) : s.year), yopts.map((o) => [String(o.year), o.label]))}
          ${select("unit", "單位", false, s.unit, [["all", "我的範圍全部"], ...unitIds.map((id) => [id, unitLabel(id)])])}
          ${select("rep", "業務", false, repSel || "all", [["all", "全部業務"], ...reps.map((n) => [n, n])])}
          <label class="switch"><input type="checkbox" id="ex" ${s.ex ? "checked" : ""}> 含離職／留停</label>
        </div>
        <p class="muted">${s.yt === "fy" ? "日本財年自 4 月起，FY2026 為 2026/4–2027/3。季度 Q1 為 4–6 月。" : "西元年自 1 月起。季度 Q1 為 1–3 月。"}週以週一為起點。空心點是進行中的期間。點圖上的點可切換明細。${s.scale !== "year" && yo?.note ? " " + esc(yo.note) + "。" : ""}</p>
      </section>
      <p class="wh-kicker">01 · 現況</p>
      <div class="kpis">
        ${METRICS.filter((m) => m.k !== "act").map((m) => kpi(m, compare(ser[m.k], ps, data.firstDay))).join("")}
      </div>
      <p class="wh-kicker">02 · 趨勢</p>
      ${METRICS.map((m) => chartCard(m, ser[m.k], ps, data, m.k === "nc" ? fresh : null)).join("")}
      <p class="wh-kicker">03 · 排名</p>
      <section class="wh-card">
        <h2 class="wh-title">單位新增案件</h2>
        <p class="muted">${period ? esc(period.sub) + "，依新增案件數。" : "沒有可排名的期間。"}</p>
        <div class="ranks">${rank.length ? rank.map((row, i) => `<div class="rank"><span>${esc(unitLabel(row.unit))}</span><div class="track"><i style="width:${Math.max(4, row.n / maxRank * 100)}%;background:${RANK[Math.min(i, RANK.length - 1)]}"></i></div><b>${row.n}</b></div>`).join("") : `<p class="muted">此期間沒有新增案件。</p>`}</div>
      </section>
      <p class="wh-kicker">04 · 明細</p>
      <div class="split-head">
        <div><h2 class="wh-title">本期案件</h2><p class="muted">${period ? esc(period.sub) + (period.partial ? `，進行中，資料至 ${md2(data.exportDay)}` : "") : ""}</p></div>
        ${select("detail", "明細期間", false, String(detailIndex), ps.map((p, i) => [String(i), `${p.label}　${p.sub}`]))}
      </div>
      ${data.casesComplete ? "" : `<p class="wh-note">目前的案件明細來自 ${esc(data.exportLabel)} 週報裡列得出來的案件，不是每一週的完整清單。每週上傳完整案件後，各期間都能展開。</p>`}
      <div class="two">${caseBlock("新增案件", newer, "此期間沒有新增案件。", s.open)}${caseBlock("修改案件", modified, "此期間沒有修改案件（已排除批次修改）。", s.open)}</div>
      <section class="wh-card">
        <h2 class="wh-title">客戶追蹤</h2>
        <div class="three">${stat(counts[0], "A 級逾期", "超過 30 天")}${stat(counts[1], "提醒示警", "其他客戶超過 90 天")}${stat(counts[2], "警告名單", "其他客戶超過 180 天")}</div>
        ${data.snapDates.length < 2 ? `<p class="muted">客戶警示的歷史折線要等每週快照累積。下面是這次快照的名單。</p>` : ""}
        ${alertBlock(alerts, s)}
      </section>
      <p class="wh-kicker">05 · 下一步</p>
      ${reassign(data.reassignment)}
    </main>`;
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
    const span = yt === "fy" ? `${y}/4–${y + 1}/3` : `${y}/1–${y}/12`;
    const label = (yt === "fy" ? `FY${y}` : String(y)) + `（${span}）`;
    const note = [start < first ? `資料自 ${fmtDay(first)} 起` : "", end > exp ? `資料至 ${fmtDay(exp)}` : ""].filter(Boolean).join("，");
    out.push({ year: y, label, note });
  }
  return out;
}

function bind(root, data, s, draw, onLogout) {
  root.querySelector("#logout").onclick = onLogout;
  root.querySelectorAll("[data-set]").forEach((btn) => {
    btn.onclick = () => {
      s[btn.dataset.set] = btn.dataset.val;
      if (btn.dataset.set !== "detail") s.detail = null;
      draw();
    };
  });
  root.querySelectorAll("select[data-field]").forEach((el) => {
    el.onchange = () => {
      const field = el.dataset.field;
      if (field === "detail") s.detail = Number(el.value);
      else { s[field] = el.value; if (field !== "rep") s.detail = null; }
      draw();
    };
  });
  const ex = root.querySelector("#ex");
  if (ex) ex.onchange = () => { s.ex = ex.checked; s.detail = null; draw(); };
  root.querySelectorAll("[data-case]").forEach((btn) => {
    btn.onclick = () => { s.open = s.open === btn.dataset.case ? null : btn.dataset.case; draw(); const again = root.querySelector(`[data-case="${CSS.escape(btn.dataset.case)}"]`); again?.scrollIntoView({ block: "center" }); };
  });
  root.querySelectorAll("[data-tab]").forEach((btn) => { btn.onclick = () => { s.tab = btn.dataset.tab; s.page = 1; draw(); }; });
  const q = root.querySelector("#q");
  if (q) q.oninput = () => { s.q = q.value; s.page = 1; draw(); q.focus(); };
  root.querySelectorAll("[data-page]").forEach((btn) => { btn.onclick = () => { s.page = Number(btn.dataset.page); draw(); }; });
  root.querySelectorAll("[data-point]").forEach((node) => {
    node.onclick = () => { s.detail = Number(node.dataset.point); draw(); };
  });
}

function pill(key, val, label, current) {
  return `<button type="button" class="btn ${current === val ? "btn-dark" : "btn-line"}" data-set="${key}" data-val="${esc(val)}">${esc(label)}</button>`;
}
function select(field, label, disabled, value, options) {
  return `<label class="field"><span>${esc(label)}</span><select data-field="${field}" ${disabled ? "disabled" : ""}>${options.map(([v, l]) => `<option value="${esc(v)}" ${String(v) === String(value) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
}
function kpi(metric, cmp) {
  const cur = cmp.cur, prev = cmp.prev;
  const tone = cur == null || prev == null || cur === prev ? "flat" : cur > prev ? "up" : "down";
  const arrow = tone === "up" ? "▲" : tone === "down" ? "▼" : "–";
  return `<article class="wh-card wh-stat"><p class="sc-title">${esc(metric.t)}</p><p class="sc-big">${cur ?? "–"}<small>${esc(metric.unit.trim())}</small></p>${prev != null && cur != null ? `<span class="delta ${tone}">${arrow} ${diffStr(cur, prev)}（${pct(cur, prev)}）</span>` : ""}<p class="sc-sub">${cmp.curLabel ? esc(cmp.curLabel) + " 對 " + esc(cmp.prevLabel || "—") : "尚無完整期"}</p></article>`;
}
function chartCard(metric, values, ps, data, fresh) {
  return `<section class="wh-card"><h2 class="wh-title">${esc(metric.t)}</h2><p class="muted">${esc(metric.d)}</p>${lineSvg(values, ps, metric.k)}${comparison(values, ps, metric.unit, data)}${fresh ? newCustomers(fresh) : ""}</section>`;
}
function lineSvg(values, ps, key) {
  if (!values.length) return `<p class="muted">此條件沒有可顯示的期間。</p>`;
  const hollowLast = ps.length > 0 && ps[ps.length - 1].partial;
  const hollowFirst = ps.length > 0 && ps[0].lead && key !== "md";
  const L = layoutLine(values, ps.map((p) => p.label), hollowLast, hollowFirst);
  const base = L.ticks[0]?.y ?? L.H - 36;
  const solid = hollowLast && L.pts.length > 1 ? L.pts.slice(0, -1) : L.pts;
  const area = solid.length ? `M ${solid[0].x.toFixed(1)} ${base} ` + solid.map((p) => `L ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ") + ` L ${solid.at(-1).x.toFixed(1)} ${base} Z` : "";
  const gid = "g" + key;
  const ticks = L.ticks.map((t) => `<line x1="44" x2="${L.W - 18}" y1="${t.y}" y2="${t.y}" stroke="#E5E5E5"/><text x="36" y="${t.y + 4}" text-anchor="end" font-size="11" fill="#737373" font-family="Inter">${Math.round(t.v * 10) / 10}</text>`).join("");
  const xl = L.xl.map((x) => `<text x="${x.x}" y="${L.H - 16}" text-anchor="middle" font-size="11" fill="#737373" font-family="Inter">${esc(x.t)}</text>`).join("");
  const pts = L.pts.map((p, i) => `<g data-point="${i}" style="cursor:pointer"><circle cx="${p.x}" cy="${p.y}" r="12" fill="transparent"/><circle cx="${p.x}" cy="${p.y}" r="${p.hollow ? 3.5 : 3}" fill="${p.hollow ? "#fff" : INK}" stroke="${INK}" stroke-width="1.5"/><text x="${p.x}" y="${p.up ? p.y - 9 : p.y + 16}" text-anchor="middle" font-size="11" font-weight="600" fill="#1A1A1A" font-family="Inter, Noto Sans TC">${p.v}</text></g>`).join("");
  return `<div class="chart"><svg viewBox="0 0 ${L.W} ${L.H}" role="img"><defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${INK}" stop-opacity="0.28"/><stop offset="100%" stop-color="${INK}" stop-opacity="0.02"/></linearGradient></defs>${ticks}${xl}${area ? `<path d="${area}" fill="url(#${gid})"/>` : ""}${L.pts.length > 1 ? `<polyline points="${L.path}" fill="none" stroke="${INK}" stroke-width="2.5" stroke-linejoin="round"/>` : ""}${L.dash ? `<polyline points="${L.dash}" fill="none" stroke="${INK}" stroke-width="2" stroke-dasharray="5 4"/>` : ""}${pts}</svg></div>`;
}
function comparison(values, ps, unit, data) {
  const row = compare(values, ps, data.firstDay);
  if (row.cur == null) return "";
  const tone = row.prev == null || row.cur === row.prev ? "#737373" : row.cur > row.prev ? "#5D8722" : "#C9302C";
  const arrow = row.prev == null ? "" : row.cur > row.prev ? "▲ " : row.cur < row.prev ? "▼ " : "";
  return `<dl class="cmp"><div><dt>${esc(row.curLabel)}（最近完整期）</dt><dd>${row.cur}${esc(unit)}</dd></div>${row.prev != null ? `<div><dt>${esc(row.prevLabel)}（前一期）</dt><dd>${row.prev}${esc(unit)}</dd></div><div><dt>變化</dt><dd style="color:${tone}">${arrow}${diffStr(row.cur, row.prev)}（${pct(row.cur, row.prev)}）</dd></div>` : ""}${row.live != null ? `<div><dt>${esc(row.liveLabel)}（進行中，至 ${md2(data.exportDay)}）</dt><dd>${row.live}${esc(unit)}</dd></div>` : ""}${row.warn ? `<p class="warn">${esc(row.warn)}</p>` : ""}</dl>`;
}
function newCustomers(rows) {
  if (!rows.length) return `<p class="muted">此期間的明細裡沒有新客戶。</p>`;
  return `<div class="wh-table-wrap"><table class="wh-table"><thead><tr>${["單位", "業務", "客戶", "等級", "首筆案件", "建立日期", "案件數"].map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr><td>${esc(unitLabel(r.unit))}</td><td>${esc(r.owner)}</td><td>${esc(r.customer)}</td><td>${esc(r.grade || "未分級")}</td><td>${esc(r.firstCase)}</td><td class="num">${fmtDay(r.createdDay)}</td><td class="num">${r.caseCount}</td></tr>`).join("")}</tbody></table></div>`;
}
function caseBlock(title, rows, empty, open) {
  const groups = new Map();
  rows.forEach((row) => {
    if (!groups.has(row.unit)) groups.set(row.unit, new Map());
    const by = groups.get(row.unit);
    if (!by.has(row.owner)) by.set(row.owner, []);
    by.get(row.owner).push(row);
  });
  const units = [...groups.keys()].sort((a, b) => a.localeCompare(b, "zh-Hant"));
  const body = rows.length ? units.map((unit) => {
    const reps = [...groups.get(unit).keys()].sort((a, b) => a.localeCompare(b, "zh-Hant"));
    return `<h3>${esc(unitLabel(unit))}</h3>` + reps.map((rep) => {
      const list = groups.get(unit).get(rep);
      return `<p class="rep">${esc(rep)}・${list.length} 筆</p><div class="wh-table-wrap"><ul>${list.map((row) => {
        const on = open === row.id;
        return `<li><button type="button" data-case="${esc(row.id)}" aria-expanded="${on}"><b>${esc(row.name)}</b><span>${esc(row.stage || "階段未填")}</span></button>${on ? detail(row) : ""}</li>`;
      }).join("")}</ul></div>`;
    }).join("");
  }).join("") : `<p class="muted">${esc(empty)}</p>`;
  return `<section class="wh-card"><div class="row-between"><h2 class="wh-title">${esc(title)}</h2><span class="muted">${rows.length} 筆</span></div>${body}</section>`;
}
function detail(row) {
  const item = (k, v) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`;
  return `<dl class="detail">${item("客戶", row.customer || "—")}${item("客戶等級", row.grade || "未分級")}${item("階段", row.stage || "—")}${item("建立日期", fmtDay(row.createdDay))}${item("上次修改", fmtDay(row.modifiedDay))}${item("下次追蹤", fmtDay(row.followDay))}${item("下一步", row.nextStep || "—")}${item("負責人", row.owner || "—")}${item("單位", unitLabel(row.unit))}${item("原負責人", row.originalOwner || "—")}${row.suggestedOwner ? item("建議人選", row.suggestedOwner) : ""}</dl>`;
}
function alertBlock(rows, s) {
  const tabs = [["a_overdue", "A 級逾期"], ["remind", "提醒示警"], ["warning", "警告名單"]];
  const q = s.q.trim().toLowerCase();
  const filtered = rows.filter((row) => row.kind === s.tab && (!q || `${row.customer} ${row.owner} ${row.lastCase}`.toLowerCase().includes(q)));
  const pages = Math.max(1, Math.ceil(filtered.length / 40));
  const page = Math.min(s.page, pages);
  const slice = filtered.slice((page - 1) * 40, page * 40);
  const last = s.tab === "a_overdue" ? "未結案" : "案件數";
  return `<div class="pills">${tabs.map(([id, label]) => `<button type="button" class="btn ${s.tab === id ? "btn-dark" : "btn-line"}" data-tab="${id}">${label} ${rows.filter((r) => r.kind === id).length}</button>`).join("")}</div>
    <input id="q" class="search" placeholder="搜尋客戶、業務或案件" value="${esc(s.q)}">
    ${slice.length ? `<div class="wh-table-wrap"><table class="wh-table"><thead><tr>${["單位", "歸屬業務", "客戶", "等級", "最近新案", "建立日期", "距今", last].map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${slice.map((r) => `<tr><td>${esc(unitLabel(r.unit))}</td><td>${esc(r.owner)}</td><td>${esc(r.customer)}</td><td>${esc(r.grade || "未分級")}</td><td>${esc(r.lastCase)}</td><td class="num">${fmtDay(r.lastDay)}</td><td class="num">${r.days} 天</td><td class="num">${r.openCount ?? r.caseCount ?? "—"}</td></tr>`).join("")}</tbody></table></div>` : `<p class="muted">這個範圍沒有符合的客戶。</p>`}
    ${pages > 1 ? `<div class="pager"><span>第 ${page} / ${pages} 頁</span><button type="button" class="btn btn-line" data-page="${page - 1}" ${page <= 1 ? "disabled" : ""}>上一頁</button><button type="button" class="btn btn-line" data-page="${page + 1}" ${page >= pages ? "disabled" : ""}>下一頁</button></div>` : ""}`;
}
function reassign(data) {
  const owners = data.byOwner || [];
  const units = data.byUnit || [];
  const table = (title, headers, rows) => rows.length ? `<div class="wh-table-wrap"><h3>${title}</h3><table class="wh-table"><thead><tr>${headers.map((h, i) => `<th class="${i ? "num" : ""}">${h}</th>`).join("")}</tr></thead><tbody>${rows.map((cells) => `<tr>${cells.map((c, i) => `<td class="${i ? "num" : ""}">${esc(String(c))}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : "";
  return `<section class="wh-card" id="reassign"><h2 class="wh-title">離職與留停人員的案件</h2><p class="muted">下一步：先處理尚待分派的未結案。只列出你權限內的單位。</p>${owners.length + units.length ? "" : `<p class="muted">這個範圍沒有待分派的離職案件。</p>`}
    ${table("依原業務", ["原業務", "單位", "離職案件", "未結案", "已計入團隊", "僅有建議人選", "尚待分派", "待分派未結案"], owners.map((r) => [r.owner, unitLabel(r.unit), r.total, r.open, r.assigned, r.suggestedOnly, r.pending, r.pendingOpen]))}
    ${table("依建議單位", ["單位", "離職案件", "已計入團隊", "尚待分派", "待分派未結案"], units.map((r) => [unitLabel(r.unit), r.total, r.assigned, r.pending, r.pendingOpen]))}</section>`;
}
function stat(value, label, detail) {
  return `<div class="mini"><b>${Number(value).toLocaleString("zh-Hant")}</b><span>${esc(label)}</span><small>${esc(detail)}</small></div>`;
}
function rankUnits(data, period, s, repSel) {
  if (!period) return [];
  const totals = new Map();
  data.nw.forEach((entry) => {
    const pair = data.pairs[entry[1]];
    if (!pair) return;
    if (s.unit !== "all" && pair[1] !== s.unit) return;
    if (repSel && pair[0] !== repSel) return;
    if (!s.ex && pair[2]) return;
    if (entry[0] < period.start || entry[0] > period.end) return;
    totals.set(pair[1], (totals.get(pair[1]) || 0) + entry[2]);
  });
  return [...totals.entries()].map(([unit, n]) => ({ unit, n })).sort((a, b) => b.n - a.n).slice(0, 8);
}
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
}
