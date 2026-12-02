const MS = 86400000;

export function toDay(y, m, d) {
  return Math.round(Date.UTC(y, m - 1, d) / MS);
}
export function ymd(day) {
  const t = new Date(day * MS);
  return [t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate()];
}
export function fmtDay(day) {
  if (day == null) return "—";
  const a = ymd(day);
  return `${a[0]}/${a[1]}/${a[2]}`;
}
export function md2(day) {
  const a = ymd(day);
  return `${a[1]}/${a[2]}`;
}
function weekdayOf(day) {
  return (((day + 3) % 7) + 7) % 7;
}
export function yearStartMonth(yt) {
  return yt === "fy" ? 4 : 1;
}
export function yearRange(yt, year) {
  const sm = yearStartMonth(yt);
  return [toDay(year, sm, 1), toDay(year + 1, sm, 1) - 1];
}
export function yearLabel(yt, year) {
  return yt === "fy" ? `FY${year}` : String(year);
}
export function yearOptions(yt, firstDay, exportDay) {
  const out = [];
  const a = ymd(firstDay)[0] - 1;
  const b = ymd(exportDay)[0];
  for (let y = a; y <= b; y++) {
    const r = yearRange(yt, y);
    if (r[1] < firstDay || r[0] > exportDay) continue;
    const parts = [];
    if (r[0] < firstDay) parts.push(`資料自 ${fmtDay(firstDay)} 起`);
    if (r[1] > exportDay) parts.push(`資料至 ${fmtDay(exportDay)}`);
    const span = yt === "fy" ? `${y}/4–${y + 1}/3` : `${y}/1–${y}/12`;
    out.push({ year: y, label: `${yearLabel(yt, y)}（${span}）`, note: parts.join("，") });
  }
  return out;
}
function mkPeriod(label, sub, start, end, exportDay, firstDay) {
  return { label, sub, start, end, partial: end > exportDay, lead: start < firstDay };
}
export function periodsFor(yt, year, scale, firstDay, exportDay) {
  const out = [];
  const yr = yearRange(yt, year);
  const sm = yearStartMonth(yt);
  if (scale === "week") {
    let d = yr[0];
    while (weekdayOf(d) !== 0) d++;
    for (; d <= yr[1]; d += 7) out.push(mkPeriod(md2(d), `${fmtDay(d)} – ${md2(d + 6)}`, d, d + 6, exportDay, firstDay));
  } else if (scale === "month" || scale === "quarter") {
    const step = scale === "month" ? 1 : 3;
    for (let k = 0; k < 12; k += step) {
      const mm = sm - 1 + k;
      const y0 = year + Math.floor(mm / 12);
      const m0 = (mm % 12) + 1;
      const mn = mm + step;
      const y1 = year + Math.floor(mn / 12);
      const m1 = (mn % 12) + 1;
      const s = toDay(y0, m0, 1);
      const e = toDay(y1, m1, 1) - 1;
      const lab = scale === "month" ? `${y0}/${m0}` : `${yearLabel(yt, year)} Q${k / 3 + 1}`;
      out.push(mkPeriod(lab, `${fmtDay(s)} – ${fmtDay(e)}`, s, e, exportDay, firstDay));
    }
  } else {
    const a = ymd(firstDay)[0] - 1;
    const b = ymd(exportDay)[0];
    for (let y = a; y <= b; y++) {
      const r = yearRange(yt, y);
      out.push(mkPeriod(yearLabel(yt, y), `${fmtDay(r[0])} – ${fmtDay(r[1])}`, r[0], r[1], exportDay, firstDay));
    }
  }
  return out.filter((p) => p.start <= exportDay && p.end >= firstDay);
}

function pairFlags(pairs, f) {
  return pairs.map((p) => (!f.units || f.units.includes(p[1])) && (!f.rep || p[0] === f.rep) && (f.ex || p[2] === ""));
}
function pidx(ps, day) {
  for (let i = 0; i < ps.length; i++) if (day >= ps[i].start && day <= ps[i].end) return i;
  return -1;
}
export function seriesFor(data, ps, f) {
  const ok = pairFlags(data.pairs, f);
  const z = () => ps.map(() => 0);
  const s = { nw: z(), md: z(), nc: z(), cl: z(), act: z() };
  const act = ps.map(() => ({}));
  data.nw.forEach((e) => {
    if (!ok[e[1]]) return;
    const i = pidx(ps, e[0]);
    if (i >= 0) {
      s.nw[i] += e[2];
      act[i][data.pairs[e[1]][0]] = 1;
    }
  });
  data.nc.forEach((e) => {
    if (!ok[e[1]]) return;
    const i = pidx(ps, e[0]);
    if (i >= 0) s.nc[i] += e[2];
  });
  data.cl.forEach((e) => {
    if (!ok[e[1]]) return;
    const i = pidx(ps, e[0]);
    if (i >= 0) s.cl[i] += e[2];
  });
  data.md.forEach((e) => {
    if (!ok[e[2]]) return;
    const i = pidx(ps, e[0]);
    if (i >= 0 && e[1] < ps[i].start) {
      s.md[i] += e[3];
      act[i][data.pairs[e[2]][0]] = 1;
    }
  });
  s.act = act.map((o) => Object.keys(o).length);
  return s;
}
export function compare(vals, ps, firstDay) {
  const r = { cur: null, prev: null, curLabel: "", prevLabel: "", live: null, liveLabel: "", warn: "" };
  let n = vals.length - 1;
  if (n < 0) return r;
  if (ps[n].partial) {
    r.live = vals[n];
    r.liveLabel = ps[n].label;
    n--;
  }
  if (n >= 0) {
    r.cur = vals[n];
    r.curLabel = ps[n].label;
    if (ps[n].lead) r.warn = `此期間資料不完整（資料自 ${fmtDay(firstDay)} 起），比較僅供參考。`;
  }
  if (n >= 1) {
    r.prev = vals[n - 1];
    r.prevLabel = ps[n - 1].label;
  }
  return r;
}
export function pct(cur, prev) {
  if (cur === null || prev === null) return "–";
  if (prev === 0) return cur === 0 ? "0%" : "—（上期為 0）";
  const p = Math.round(((cur - prev) / prev) * 1000) / 10;
  return (p > 0 ? "+" : "") + p + "%";
}
export function diffStr(cur, prev) {
  if (cur === null || prev === null) return "–";
  const d = cur - prev;
  return (d > 0 ? "+" : "") + d;
}
export function repsIn(pairs, units, ex) {
  const seen = new Set();
  pairs.forEach((p) => {
    if ((!units || units.includes(p[1])) && (ex || p[2] === "")) seen.add(p[0]);
  });
  return [...seen].sort((a, b) => a.localeCompare(b, "zh-Hant"));
}
export function alertTotals(al, pairs, f) {
  const ok = pairFlags(pairs, f);
  const rows = [];
  al.forEach((e) => {
    if (!ok[e[1]]) return;
    const r = (rows[e[0]] ??= [0, 0, 0, 0]);
    r[0] += e[2];
    r[1] += e[3];
    r[2] += e[4];
    r[3] += e[5];
  });
  return rows[rows.length - 1] ?? [0, 0, 0, 0];
}
function niceMax(v) {
  const q = v / 4;
  if (q <= 1) return 4;
  const p = Math.pow(10, Math.floor(Math.log10(q)));
  for (const n of [1, 2, 3, 5, 10]) if (n * p >= q) return 4 * n * p;
  return 40 * p;
}
export function layoutLine(vals, labels, hollowLast, hollowFirst, W = 1200, H = 360) {
  const l = 72, r = 20, t = 36, b = 48;
  const n = vals.length;
  let mx = 0;
  vals.forEach((v) => { if (v > mx) mx = v; });
  const top = niceMax(mx);
  const iw = W - l - r;
  const ih = H - t - b;
  const step = n > 1 ? iw / (n - 1) : iw;
  const dense = step < 48;
  const pts = vals.map((v, i) => ({
    x: n > 1 ? l + i * step : l + iw / 2,
    y: t + ih - (v / top) * ih,
    v,
    up: dense ? i % 2 === 0 : true,
    hollow: (hollowLast && i === n - 1) || (hollowFirst && i === 0),
  }));
  const solid = pts.slice(0, hollowLast && n > 1 ? n - 1 : n).map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
  const dash = hollowLast && n > 1 ? `${pts[n - 2].x.toFixed(1)},${pts[n - 2].y.toFixed(1)} ${pts[n - 1].x.toFixed(1)},${pts[n - 1].y.toFixed(1)}` : "";
  const ticks = [];
  for (let i = 0; i <= 4; i++) ticks.push({ y: t + ih - (i / 4) * ih, v: (top * i) / 4 });
  const maxChars = labels.reduce((a, s) => (s.length > a ? s.length : a), 1);
  const every = Math.max(1, Math.ceil((maxChars * 10 + 12) / Math.max(step, 1)));
  const xl = [];
  for (let i = 0; i < n; i += every) xl.push({ x: pts[i].x, t: labels[i] });
  return { pts, path: solid, dash, ticks, xl, W, H, l, b };
}

export function caseIsNew(c, start, end) {
  if (c.importExcluded || c.batchEdit || c.createdDay == null) return false;
  return c.createdDay >= start && c.createdDay <= end;
}
export function caseIsModified(c, start, end) {
  if (c.batchEdit || c.modifiedDay == null) return false;
  if (c.modifiedDay < start || c.modifiedDay > end) return false;
  if (c.createdDay == null) return c.modifiedListed;
  return c.createdDay < start;
}

export const UNIT_ORDER = ["一部", "二部", "三部", "管理層(台灣)", "MIS", "PM", "深圳", "廈門", "上海", "成都", "北京", "香港", "管理層(大陸)", "未對應"];
const UNIT_LABELS = {
  一部: "台灣一部", 二部: "台灣二部", 三部: "台灣三部", "管理層(台灣)": "管理層（台灣）", MIS: "MIS", PM: "PM",
  深圳: "深圳", 廈門: "廈門", 上海: "上海", 成都: "成都", 北京: "北京", 香港: "香港", "管理層(大陸)": "管理層（大陸）", 未對應: "未對應",
};
export function unitLabel(unit) {
  return UNIT_LABELS[unit] || unit;
}
export const SCOPE_LABELS = {
  company: "全公司", tw: "台灣", cn: "中國", tw1: "台灣一部", tw2: "台灣二部", tw3: "台灣三部",
  sz: "深圳", xm: "廈門", sh: "上海", cd: "成都", bj: "北京", hk: "香港", shcd: "上海、成都",
  pm: "PM", twm: "管理層（台灣）", cnm: "管理層（大陸）", mis: "MIS",
};
