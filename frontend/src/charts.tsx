import { Candle, EquityRow, OrderRow } from "./api";

const day = (ms: number) => new Date(ms).toISOString().slice(0, 10);
const nf = (n: number, d = 0) => n.toLocaleString("es-MX", { maximumFractionDigits: d, minimumFractionDigits: d });
const W = 640, H = 190, L = 54, R = 12, T = 12, B = 24;

function scale(vals: number[]) {
  const lo = Math.min(...vals), hi = Math.max(...vals), pad = (hi - lo || 1) * 0.08;
  return { lo: lo - pad, hi: hi + pad };
}
function Grid({ lo, hi, fmt }: { lo: number; hi: number; fmt: (n: number) => string }) {
  const y = (v: number) => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
  return <>{[0, 1, 2, 3].map(i => { const v = lo + ((hi - lo) * i) / 3; return <g key={i}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="grid" /><text x={L - 6} y={y(v) + 4} textAnchor="end" className="axis">{fmt(v)}</text></g>; })}</>;
}

export function PriceChart({ candles, orders }: { candles: Candle[]; orders: OrderRow[] }) {
  if (candles.length < 2) return <p className="muted">Aún no hay velas guardadas. Presiona Iniciar.</p>;
  const { lo, hi } = scale(candles.map(c => c.close));
  const x = (i: number) => L + (i / (candles.length - 1)) * (W - L - R), y = (v: number) => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
  const idx = new Map(candles.map((c, i) => [c.open_time, i]));
  const pts = candles.map((c, i) => `${x(i)},${y(c.close)}`).join(" ");
  const marks = orders.filter(o => o.status === "FILLED" && idx.has(o.candle_time));
  return (<svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Precio de cierre con compras y ventas">
    <Grid lo={lo} hi={hi} fmt={v => nf(v)} />
    <polyline points={pts} fill="none" stroke="var(--fg2)" strokeWidth="1.6" />
    {marks.map(o => { const i = idx.get(o.candle_time)!; const buy = o.side === "BUY"; const cx = x(i), cy = y(candles[i].close);
      return <path key={o.id} d={buy ? `M${cx},${cy + 3} l-6,10 h12 z` : `M${cx},${cy - 3} l-6,-10 h12 z`} fill={buy ? "var(--good)" : "var(--bad)"}><title>{o.side} · {day(o.candle_time)} · {nf(o.price, 2)}</title></path>; })}
    <text x={L} y={H - 6} className="axis">{day(candles[0].open_time)}</text><text x={W - R} y={H - 6} textAnchor="end" className="axis">{day(candles[candles.length - 1].open_time)}</text>
  </svg>);
}

export function EquityChart({ rows }: { rows: EquityRow[] }) {
  if (rows.length < 2) return <p className="muted">Aún no hay suficientes puntos de patrimonio.</p>;
  const e0 = rows[0].equity, p0 = rows[0].price, bh = rows.map(r => (e0 * r.price) / p0), ag = rows.map(r => r.equity);
  const { lo, hi } = scale([...ag, ...bh]);
  const x = (i: number) => L + (i / (rows.length - 1)) * (W - L - R), y = (v: number) => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
  const line = (v: number[]) => v.map((q, i) => `${x(i)},${y(q)}`).join(" ");
  return (<svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Patrimonio del agente contra comprar y mantener">
    <Grid lo={lo} hi={hi} fmt={v => nf(v)} />
    <polyline points={line(bh)} fill="none" stroke="var(--fg2)" strokeWidth="1.6" strokeDasharray="5 4" />
    <polyline points={line(ag)} fill="none" stroke="var(--accent)" strokeWidth="2.4" />
    <circle cx={x(rows.length - 1)} cy={y(ag[ag.length - 1])} r="4" fill="var(--accent)" />
    <text x={L} y={H - 6} className="axis">{day(rows[0].candle_time)}</text><text x={W - R} y={H - 6} textAnchor="end" className="axis">{day(rows[rows.length - 1].candle_time)}</text>
  </svg>);
}

export function Bars({ groups, series, fmt }: { groups: { label: string; values: (number | null)[] }[]; series: { name: string; color: string }[]; fmt: (n: number) => string }) {
  const all = groups.flatMap(g => g.values).filter((v): v is number => v != null), lo = Math.min(0, ...all) * 1.25, hi = Math.max(0, ...all) * 1.15 || 1;
  const y = (v: number) => T + 8 + (H - T - B - 8) * (1 - (v - lo) / (hi - lo));
  const gw = (W - L - R) / groups.length, bw = Math.min(46, (gw - 24) / series.length);
  return (<svg viewBox={`0 0 ${W} ${H}`} role="img">
    <Grid lo={lo} hi={hi} fmt={fmt} />
    {groups.map((g, gi) => g.values.map((v, si) => { if (v == null) return null; const x0 = L + gi * gw + (gw - bw * series.length) / 2 + si * bw; const y0 = y(0), y1 = y(v);
      return <g key={gi + "-" + si}><rect x={x0 + 2} y={Math.min(y0, y1)} width={bw - 4} height={Math.abs(y0 - y1)} rx="3" fill={series[si].color} /><text x={x0 + bw / 2} y={(v >= 0 ? y1 - 4 : y1 + 12)} textAnchor="middle" className="axis">{fmt(v)}</text></g>; }))}
    {groups.map((g, gi) => <text key={g.label} x={L + gi * gw + gw / 2} y={H - 6} textAnchor="middle" className="axis">{g.label}</text>)}
  </svg>);
}

export function Legend({ items }: { items: { name: string; color: string; dashed?: boolean }[] }) {
  return <div className="lg">{items.map(i => <span key={i.name}><i style={{ background: i.dashed ? "transparent" : i.color, borderTop: i.dashed ? `2px dashed ${i.color}` : undefined }} />{i.name}</span>)}</div>;
}
