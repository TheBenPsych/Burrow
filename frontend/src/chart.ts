// v0.42.0: charts in chat. The AI writes a ```chart block with a little JSON, and the reply shows a real chart:
//   {"type": "bar" | "line" | "pie" | "scatter", "title": "...", "x": "label under the bottom", "y": "label on the side",
//    "labels": ["Jan", "Feb"], "series": [{"name": "Sales", "values": [3, 5]}]}
// Scatter points are [x, y] pairs in "values". Drawn as plain SVG here, no extra libraries.

type Series = { name?: string; values: (number | [number, number])[] };
export type ChartSpec = { type?: string; title?: string; x?: string; y?: string; labels?: (string | number)[]; series?: Series[] };

const esc = (s: unknown) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));
const W = 640, H = 340, L = 56, R = 16, T = 34, B = 52;

function nice(max: number, min: number): { lo: number; hi: number; step: number } {
  if (max === min) { max += 1; min = Math.min(0, min - 1); }
  const raw = (max - min) / 5;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw;
  return { lo: Math.floor(min / step) * step, hi: Math.ceil(max / step) * step, step };
}

function fmt(n: number): string {
  const a = Math.abs(n);
  if (a >= 1e9) return (n / 1e9).toFixed(1).replace(/\.0$/, "") + "B";
  if (a >= 1e6) return (n / 1e6).toFixed(1).replace(/\.0$/, "") + "M";
  if (a >= 1e4) return (n / 1e3).toFixed(1).replace(/\.0$/, "") + "k";
  return Number.isInteger(n) ? String(n) : n.toFixed(Math.abs(n) < 1 ? 2 : 1);
}

const short = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

/** Parse the block. Returns null when it isn't a chart we can draw (the block then shows as plain code). */
export function parseChart(text: string): ChartSpec | null {
  try {
    const spec = JSON.parse(text) as ChartSpec;
    if (!spec || !Array.isArray(spec.series) || !spec.series.length) return null;
    const ok = spec.series.every((s) => Array.isArray(s.values) && s.values.length > 0 && s.values.length <= 500);
    return ok && spec.series.length <= 8 ? spec : null;
  } catch { return null; }
}

function legend(series: Series[]): string {
  if (series.length < 2) return "";
  let x = L;
  return series.map((s, i) => {
    const name = short(String(s.name || `Series ${i + 1}`), 22);
    const out = `<rect class="c${i % 8}" x="${x}" y="${H - 16}" width="10" height="10" rx="2"/><text class="ch-t" x="${x + 14}" y="${H - 7}">${esc(name)}</text>`;
    x += 24 + name.length * 7;
    return out;
  }).join("");
}

function axes(lo: number, hi: number, step: number, y: (v: number) => number, spec: ChartSpec): string {
  let g = "";
  for (let v = lo; v <= hi + step / 2; v += step) {
    g += `<line class="ch-grid" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text class="ch-t" text-anchor="end" x="${L - 6}" y="${y(v) + 4}">${esc(fmt(v))}</text>`;
  }
  if (spec.y) g += `<text class="ch-t" transform="translate(12 ${(T + H - B) / 2}) rotate(-90)" text-anchor="middle">${esc(short(spec.y, 40))}</text>`;
  if (spec.x) g += `<text class="ch-t" x="${(L + W - R) / 2}" y="${H - B + 38}" text-anchor="middle">${esc(short(spec.x, 60))}</text>`;
  return g;
}

/** The chart as an SVG string, or "" when it can't be drawn. */
export function chartSvg(spec: ChartSpec): string {
  const series = (spec.series || []).map((s) => ({ ...s, values: s.values }));
  const type = (spec.type || "bar").toLowerCase();
  const title = spec.title ? `<text class="ch-title" x="${W / 2}" y="20" text-anchor="middle">${esc(short(spec.title, 70))}</text>` : "";
  let body = "";
  if (type === "pie") {
    const vals = series[0].values.map((v) => Math.max(0, Number(v) || 0));
    const total = vals.reduce((a, b) => a + b, 0);
    if (!total) return "";
    const cx = W / 2 - 90, cy = (H + T) / 2 - 8, r = 120;
    let a0 = -Math.PI / 2;
    vals.forEach((v, i) => {
      const a1 = a0 + (v / total) * Math.PI * 2;
      const big = a1 - a0 > Math.PI ? 1 : 0;
      const p = (a: number) => `${(cx + r * Math.cos(a)).toFixed(1)} ${(cy + r * Math.sin(a)).toFixed(1)}`;
      body += vals.length === 1 ? `<circle class="c0" cx="${cx}" cy="${cy}" r="${r}"/>`
        : `<path class="c${i % 8}" d="M${cx} ${cy} L${p(a0)} A${r} ${r} 0 ${big} 1 ${p(a1)} Z"><title>${esc(spec.labels?.[i] ?? "")}: ${esc(fmt(v))}</title></path>`;
      a0 = a1;
    });
    vals.slice(0, 12).forEach((v, i) => {
      const yy = T + 14 + i * 22;
      body += `<rect class="c${i % 8}" x="${cx + r + 40}" y="${yy - 10}" width="12" height="12" rx="2"/>`
        + `<text class="ch-t" x="${cx + r + 58}" y="${yy}">${esc(short(String(spec.labels?.[i] ?? `Part ${i + 1}`), 26))} (${Math.round((v / total) * 100)}%)</text>`;
    });
    return wrap(title + body);
  }
  if (type === "scatter") {
    const pts = series.flatMap((s, si) => s.values.filter((v): v is [number, number] => Array.isArray(v)).map((p) => [Number(p[0]), Number(p[1]), si] as const)).filter((p) => isFinite(p[0]) && isFinite(p[1]));
    if (!pts.length) return "";
    const ys = nice(Math.max(...pts.map((p) => p[1])), Math.min(...pts.map((p) => p[1])));
    const xs = nice(Math.max(...pts.map((p) => p[0])), Math.min(...pts.map((p) => p[0])));
    const y = (v: number) => T + (H - B - T) * (1 - (v - ys.lo) / (ys.hi - ys.lo));
    const x = (v: number) => L + (W - R - L) * ((v - xs.lo) / (xs.hi - xs.lo));
    body += axes(ys.lo, ys.hi, ys.step, y, spec);
    for (let v = xs.lo; v <= xs.hi + xs.step / 2; v += xs.step) body += `<text class="ch-t" text-anchor="middle" x="${x(v)}" y="${H - B + 16}">${esc(fmt(v))}</text>`;
    body += pts.map((p) => `<circle class="c${p[2] % 8}" cx="${x(p[0]).toFixed(1)}" cy="${y(p[1]).toFixed(1)}" r="4"><title>${esc(fmt(p[0]))}, ${esc(fmt(p[1]))}</title></circle>`).join("");
    return wrap(title + body + legend(series));
  }
  const n = Math.max(...series.map((s) => s.values.length));
  const labels = Array.from({ length: n }, (_, i) => String(spec.labels?.[i] ?? i + 1));
  const all = series.flatMap((s) => s.values.map(Number)).filter(isFinite);
  if (!all.length) return "";
  const ys = nice(Math.max(...all), Math.min(0, ...all));
  const y = (v: number) => T + (H - B - T) * (1 - (v - ys.lo) / (ys.hi - ys.lo));
  body += axes(ys.lo, ys.hi, ys.step, y, spec);
  const slot = (W - R - L) / n;
  const every = Math.ceil(n / Math.max(1, Math.floor((W - L - R) / 60)));
  labels.forEach((lab, i) => {
    if (i % every === 0) body += `<text class="ch-t" text-anchor="middle" x="${L + slot * (i + 0.5)}" y="${H - B + 16}">${esc(short(lab, Math.max(4, Math.floor(slot * every / 7))))}</text>`;
  });
  if (type === "line" || type === "area") {
    series.forEach((s, si) => {
      const pts = s.values.map((v, i) => [L + slot * (i + 0.5), y(Number(v))] as const).filter((p) => isFinite(p[1]));
      body += `<polyline class="ch-line l${si % 8}" points="${pts.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ")}"/>`;
      if (pts.length <= 40) body += pts.map((p, i) => `<circle class="c${si % 8}" cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="3"><title>${esc(labels[i])}: ${esc(fmt(Number(s.values[i])))}</title></circle>`).join("");
    });
  } else {
    const bw = Math.max(2, (slot * 0.75) / series.length);
    series.forEach((s, si) => s.values.forEach((v, i) => {
      const val = Number(v);
      if (!isFinite(val)) return;
      const x0 = L + slot * i + slot * 0.125 + bw * si;
      const top = y(Math.max(0, val)), bot = y(Math.min(0, val));
      body += `<rect class="c${si % 8}" x="${x0.toFixed(1)}" y="${top.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, bot - top).toFixed(1)}" rx="2"><title>${esc(labels[i])}: ${esc(fmt(val))}</title></rect>`;
    }));
  }
  return wrap(title + body + legend(series));
}

const wrap = (inner: string) => `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" role="img">${inner}</svg>`;

/** The chart's numbers as CSV, for "Copy data". */
export function chartCsv(spec: ChartSpec): string {
  const series = spec.series || [];
  const q = (v: unknown) => { const s = String(v ?? ""); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  if ((spec.type || "").toLowerCase() === "scatter") {
    return ["series,x,y", ...series.flatMap((s, i) => s.values.filter((v): v is [number, number] => Array.isArray(v)).map((p) => [q(s.name || `Series ${i + 1}`), p[0], p[1]].join(",")))].join("\n");
  }
  const n = Math.max(...series.map((s) => s.values.length));
  const head = [q(spec.x || "label"), ...series.map((s, i) => q(s.name || `Series ${i + 1}`))].join(",");
  return [head, ...Array.from({ length: n }, (_, i) => [q(spec.labels?.[i] ?? i + 1), ...series.map((s) => q(s.values[i]))].join(","))].join("\n");
}
