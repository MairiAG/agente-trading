import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError, setKey, Status, Decision, EventRow, EquityRow, OrderRow, Candle, Results, Row, Asset, Summary } from "./api";
import { PriceChart, EquityChart, Bars, Legend } from "./charts";

const nf = (n: number | null | undefined, d = 2) => (n == null || Number.isNaN(n) ? "—" : n.toLocaleString("es-MX", { maximumFractionDigits: d, minimumFractionDigits: d }));
const day = (ms: number | null) => (ms == null ? "—" : new Date(ms).toISOString().slice(0, 10));
const pct = (n: number | null | undefined, d = 2) => (n == null || Number.isNaN(n) ? "—" : (n * 100).toFixed(d) + " %");
const num = (s: string | undefined) => (s == null || s === "" ? null : Number(s));

function maxDD(eq: number[]) { let peak = -Infinity, dd = 0; for (const v of eq) { peak = Math.max(peak, v); dd = Math.max(dd, (peak - v) / peak); } return dd; }

function Kpi({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: "good" | "bad" }) {
  return <div className="kpi"><div className="k">{label}</div><div className={`v ${tone ?? ""}`}>{value}</div>{sub && <div className="s">{sub}</div>}</div>;
}

function Step({ n, title, value, detail, state }: { n: string; title: string; value: string; detail?: string; state: "ok" | "bad" | "idle" }) {
  return <div className={`step ${state}`}><div className="stitle"><span className="dot" />{title}</div><div className="sval">{value}</div><div className="sdet">{detail}</div></div>;
}

function Live({ st, decs, evs, eq, ords, candles, refresh, setMsg }: { st: Status; decs: Decision[]; evs: EventRow[]; eq: EquityRow[]; ords: OrderRow[]; candles: Candle[]; refresh: () => void; setMsg: (m: { kind: "ok" | "err"; text: string } | null) => void }) {
  const d = st.last_decision, pos = st.qty > 0;
  const e0 = eq[0]?.equity ?? st.equity, ret = st.equity / e0 - 1, bhRet = eq.length ? eq[eq.length - 1].price / eq[0].price - 1 : 0;
  const dd = eq.length ? maxDD(eq.map(r => r.equity)) : 0;
  const filled = ords.filter(o => o.status === "FILLED").length, rejected = decs.filter(x => x.risk_verdict !== "ok").length;
  const lastOrder = d ? ords.find(o => o.candle_time === d.candle_time) : undefined;
  const [exp, setExp] = useState(String(Math.round((st.risk.max_exposure_pct ?? 0.95) * 100)));
  const [loss, setLoss] = useState(String(Math.round((st.risk.max_daily_loss_pct ?? 0.05) * 100)));

  const act = async (path: string, label: string, confirmText?: string) => {
    if (confirmText && !window.confirm(confirmText)) return;
    try { const r = await api<{ error?: string; skipped?: boolean; duplicate?: boolean }>(path, "POST");
      setMsg(r.error ? { kind: "err", text: r.error } : { kind: "ok", text: `${label}: ${r.duplicate ? "vela ya procesada, sin duplicar" : r.skipped ? "omitido (el agente no está en RUNNING)" : "listo"}` }); }
    catch (err) { setMsg({ kind: "err", text: (err as Error).message }); }
    refresh();
  };
  const saveRisk = async () => {
    try { await api("/api/risk-config", "PUT", { max_exposure_pct: Number(exp) / 100, max_daily_loss_pct: Number(loss) / 100 }); setMsg({ kind: "ok", text: "Límites de riesgo actualizados" }); }
    catch (err) { setMsg({ kind: "err", text: (err as Error).message }); }
    refresh();
  };
  const riskOk = d ? d.risk_verdict === "ok" : true;

  return (<>
    <section className="controls">
      <button onClick={() => act(`/api/agent/start?symbol=${st.symbol}`, "Iniciar")}>▶ Iniciar</button>
      <button className="ghost" onClick={() => act(`/api/agent/pause?symbol=${st.symbol}`, "Pausar")}>⏸ Pausar</button>
      <button className="danger" onClick={() => act(`/api/agent/stop?symbol=${st.symbol}`, "Detener", "Detener bloquea nuevas órdenes pero NO liquida la posición. ¿Continuar?")}>⏹ Detener</button>
      <button className="ghost" onClick={() => act(`/api/agent/run-once?symbol=${st.symbol}`, "Ciclo manual")}>↻ Ejecutar ciclo</button>
      <button className="danger ghost" disabled={!pos} onClick={() => act(`/api/agent/liquidate?symbol=${st.symbol}`, "Liquidar", "Se venderá la posición Paper completa. ¿Confirmas?")}>Liquidar posición</button>
    </section>

    <section className="kpis">
      <Kpi label="Patrimonio" value={nf(st.equity)} sub="USDT" />
      <Kpi label="Rend. del agente" value={pct(ret)} tone={ret >= 0 ? "good" : "bad"} sub={`vs comprar y mantener ${pct(bhRet)}`} />
      <Kpi label="Máx. drawdown" value={pct(dd)} sub="caída desde un máximo" />
      <Kpi label="Win Rate" value={st.closed_trades ? pct(st.wins / st.closed_trades, 1) : "no definido"} sub={`${st.closed_trades} ops. cerradas`} />
      <Kpi label="Posición" value={pos ? nf(st.qty, 6) : "En efectivo"} sub={pos ? "BTC abierta" : `${nf(st.cash)} USDT`} />
    </section>

    <section className="card"><h3>Ruta de la última decisión</h3>
      <div className="pipe">
        <Step n="1" title="Datos" state={d ? "ok" : "idle"} value={d ? day(d.candle_time) : "—"} detail={st.source === "replay" ? "REPLAY histórico" : "MEXC (vela cerrada)"} />
        <Step n="2" title="Modelo" state={d ? "ok" : "idle"} value={d ? pct(d.forecast, 3) : "—"} detail={`rend. estimado t+1 · ${st.model_version}`} />
        <Step n="3" title={`LLM`} state={!d ? "idle" : d.llm_action === "INVALID" ? "bad" : "ok"} value={d?.llm_action ?? (d ? "regla" : "—")} detail={st.llm_model ?? "sin LLM"} />
        <Step n="4" title="Riesgo" state={!d ? "idle" : riskOk ? "ok" : "bad"} value={d ? (riskOk ? "aprobado" : "rechazado") : "—"} detail={d && !riskOk ? d.risk_verdict : "límites deterministas"} />
        <Step n="5" title="Paper" state={!d ? "idle" : lastOrder?.status === "REJECTED" ? "bad" : "ok"} value={d ? (lastOrder ? `${lastOrder.side} ${lastOrder.status}` : d.final_action) : "—"} detail={lastOrder ? `${nf(lastOrder.qty, 6)} @ ${nf(lastOrder.price)}` : "sin orden"} />
      </div>
      {d?.llm_reason && <p className="reason"><b>Motivo ({d.llm_action ?? "regla"}):</b> {d.llm_reason}</p>}
    </section>

    <section className="two">
      <div className="card"><h3>Precio {st.symbol} y operaciones</h3><PriceChart candles={candles} orders={ords} />
        <Legend items={[{ name: "Cierre", color: "var(--fg2)" }, { name: "Compra", color: "var(--good)" }, { name: "Venta", color: "var(--bad)" }]} /></div>
      <div className="card"><h3>Patrimonio vs comprar y mantener</h3><EquityChart rows={eq} />
        <Legend items={[{ name: "Agente", color: "var(--accent)" }, { name: "Comprar y mantener", color: "var(--fg2)", dashed: true }]} /></div>
    </section>

    <section className="two">
      <div className="card"><h3>Controles de riesgo</h3>
        <p className="muted">Los fija el backend; el LLM no puede modificarlos. Cambiarlos exige la API key.</p>
        <div className="form"><label>Exposición máx. (%)<input value={exp} onChange={e => setExp(e.target.value)} inputMode="numeric" /></label>
          <label>Pérdida diaria máx. (%)<input value={loss} onChange={e => setLoss(e.target.value)} inputMode="numeric" /></label><button onClick={saveRisk}>Aplicar</button></div>
        <table className="mini"><tbody>{Object.entries(st.risk).filter(([k]) => !k.startsWith("max_exposure") && !k.startsWith("max_daily")).map(([k, v]) => <tr key={k}><td>{k}</td><td>{String(v)}</td></tr>)}</tbody></table>
        <p className="muted">Decisiones rechazadas por riesgo (últimas 15): <b>{rejected}</b> · Órdenes ejecutadas: <b>{filled}</b></p></div>
      <div className="card"><h3>Decisiones recientes</h3><div className="tw"><table><thead><tr><th>Vela</th><th>Pron.</th><th>LLM</th><th>Final</th><th>Riesgo</th></tr></thead>
        <tbody>{decs.map((x: Decision) => <tr key={x.candle_time + x.mode}><td>{day(x.candle_time)}</td><td>{pct(x.forecast, 3)}</td><td>{x.llm_action ?? "regla"}</td><td>{x.final_action}</td><td className={x.risk_verdict === "ok" ? "" : "bad"} title={x.risk_verdict}>{x.risk_verdict === "ok" ? "ok" : "rechazo"}</td></tr>)}</tbody></table></div></div>
    </section>

    <section className="two">
      <div className="card"><h3>Órdenes Paper</h3><div className="tw"><table><thead><tr><th>Vela</th><th>Lado</th><th>Cant.</th><th>Precio</th><th>Estado</th></tr></thead>
        <tbody>{ords.map(o => <tr key={o.id}><td>{day(o.candle_time)}</td><td className={o.side === "BUY" ? "good" : "bad"}>{o.side}</td><td>{nf(o.qty, 6)}</td><td>{nf(o.price)}</td><td title={o.reason}>{o.status}</td></tr>)}</tbody></table></div></div>
      <div className="card"><h3>Bitácora de eventos y errores</h3><div className="tw"><table><thead><tr><th>Etapa</th><th>Error</th><th>Causa</th><th>Acción</th></tr></thead>
        <tbody>{evs.length === 0 ? <tr><td colSpan={4} className="muted">Sin eventos</td></tr> : evs.map(e => <tr key={e.id}><td>{e.stage}</td><td>{e.error}</td><td className="wrap">{e.cause}</td><td>{e.action}</td></tr>)}</tbody></table></div></div>
    </section>
  </>);
}


const short = (s: string) => s.replace(/USDT$/, "");

function Portfolio({ assets, select, refresh, setMsg }: { assets: Asset[]; select: (s: string) => void; refresh: () => void; setMsg: (m: { kind: "ok" | "err"; text: string } | null) => void }) {
  const total = assets.reduce((a, x) => a + x.equity, 0), running = assets.filter(x => x.status === "RUNNING").length, open = assets.filter(x => x.qty > 0).length;
  const paused = assets.filter(x => x.status === "PAUSED_ERROR" || x.status === "LIMIT_HIT").length;
  const avg = assets.length ? assets.reduce((a, x) => a + x.ret, 0) / assets.length : 0;
  const bulk = async (action: string, label: string, confirmText?: string) => {
    if (confirmText && !window.confirm(confirmText)) return;
    try { await api(`/api/agents/${action}`, "POST"); setMsg({ kind: "ok", text: `${label}: ${assets.length} activos` }); } catch (e) { setMsg({ kind: "err", text: (e as Error).message }); }
    refresh();
  };
  return (<>
    <section className="controls">
      <button onClick={() => bulk("start", "Iniciar todos")}>▶ Iniciar todos</button>
      <button className="ghost" onClick={() => bulk("pause", "Pausar todos")}>⏸ Pausar todos</button>
      <button className="danger" onClick={() => bulk("stop", "Detener todos", "Detener bloquea nuevas órdenes en TODOS los activos pero NO liquida posiciones. ¿Continuar?")}>⏹ Detener todos</button>
    </section>
    <section className="kpis">
      <Kpi label="Activos" value={String(assets.length)} sub={`${running} en RUNNING`} />
      <Kpi label="Patrimonio total" value={nf(total, 0)} sub="USDT virtuales (suma de carteras)" />
      <Kpi label="Rend. promedio" value={pct(avg)} tone={avg >= 0 ? "good" : "bad"} sub="promedio simple entre activos" />
      <Kpi label="Posiciones abiertas" value={String(open)} sub={`de ${assets.length} activos`} />
      <Kpi label="Con error o límite" value={String(paused)} tone={paused ? "bad" : undefined} sub="PAUSED_ERROR / LIMIT_HIT" />
    </section>
    <section className="card"><h3>Rendimiento por activo</h3>
      <Bars groups={assets.map(x => ({ label: short(x.symbol), values: [x.ret] }))} series={[{ name: "Rend.", color: "var(--accent)" }]} fmt={v => pct(v, 1)} /></section>
    <section className="card"><h3>Carteras (clic en una fila para abrir el activo)</h3><div className="tw"><table><thead><tr><th>Activo</th><th>Estado</th><th>Modo</th><th>Patrimonio</th><th>Rend.</th><th>Posición</th><th>Última acción</th><th>Pronóstico</th><th>Ops. cerradas</th><th>Win Rate</th></tr></thead><tbody>
      {assets.map(x => <tr key={x.symbol} className="click" onClick={() => select(x.symbol)}><td><b>{x.symbol}</b></td><td><span className={`pill s-${x.status}`}>{x.status}</span></td><td>{x.mode === "llm" ? "LLM" : "regla"}</td><td>{nf(x.equity)}</td>
        <td className={x.ret >= 0 ? "good" : "bad"}>{pct(x.ret)}</td><td>{x.qty > 0 ? "abierta" : "efectivo"}</td><td>{x.last_action ?? "—"}</td><td>{pct(x.forecast, 3)}</td><td>{x.closed_trades}</td><td>{x.closed_trades ? pct(x.wins / x.closed_trades, 0) : "n/d"}</td></tr>)}</tbody></table></div>
      <p className="muted">Cada activo tiene su propia cartera de capital virtual, su estado y su modelo entrenado con sus datos.</p></section>
  </>);
}

function Summ({ s }: { s: Summary | null }) {
  if (!s) return null;
  const tr = s.assets.filter(x => x.trained);
  if (!tr.length) return null;
  const va = tr.filter(x => x.mlp_beats_zero_va).length, te = tr.filter(x => x.mlp_beats_zero_te).length, lin = tr.filter(x => x.mlp_beats_linear_te).length;
  const ev = (s.evaluation ?? []).filter(e => e.estrategia === "modelo_sin_LLM"), bh = new Map((s.evaluation ?? []).filter(e => e.estrategia === "comprar_y_mantener").map(e => [e.symbol, num(e.retorno_neto)]));
  const wins = ev.filter(e => (num(e.retorno_neto) ?? -9) > (bh.get(e.symbol) ?? 9)).length;
  return (<>
    <section className="verdict"><b>Resumen de {tr.length} activos entrenados:</b> el MLP tuvo menor RMSE que el pronóstico cero en <b>{va}</b> de {tr.length} activos en VA y en <b>{te}</b> de {tr.length} en TE; frente a la regresión lineal ganó en <b>{lin}</b> de {tr.length} (TE).
      {ev.length > 0 && <> En el replay, la estrategia del modelo superó a comprar y mantener en <b>{wins}</b> de {ev.length} activos.</>}</section>
    <section className="card"><h3>Todos los activos: ¿el MLP mejora al pronóstico cero?</h3><div className="tw"><table><thead><tr><th>Activo</th><th>RMSE VA cero</th><th>RMSE VA MLP</th><th>RMSE TE cero</th><th>RMSE TE lineal</th><th>RMSE TE MLP</th><th>MLP &lt; cero (VA)</th><th>MLP &lt; cero (TE)</th><th>δ</th></tr></thead><tbody>
      {s.assets.map(x => x.trained ? <tr key={x.symbol}><td><b>{x.symbol}</b></td><td>{nf(x.rmse_va_cero, 5)}</td><td>{nf(x.rmse_va_mlp, 5)}</td><td>{nf(x.rmse_te_cero, 5)}</td><td>{nf(x.rmse_te_lineal, 5)}</td><td>{nf(x.rmse_te_mlp, 5)}</td>
        <td className={x.mlp_beats_zero_va ? "good" : "bad"}>{x.mlp_beats_zero_va ? "sí" : "no"}</td><td className={x.mlp_beats_zero_te ? "good" : "bad"}>{x.mlp_beats_zero_te ? "sí" : "no"}</td><td>{x.delta ?? "—"}</td></tr>
        : <tr key={x.symbol}><td><b>{x.symbol}</b></td><td colSpan={8} className="muted">sin entrenamiento</td></tr>)}</tbody></table></div></section>
    {ev.length > 0 && <section className="card"><h3>Simulación en replay por activo</h3><div className="tw"><table><thead><tr><th>Activo</th><th>Modelo sin LLM</th><th>Máx. DD</th><th>Operaciones</th><th>Comprar y mantener</th><th>Diferencia</th></tr></thead><tbody>
      {ev.map(e => { const b = bh.get(e.symbol) ?? null, r = num(e.retorno_neto); return <tr key={e.symbol}><td><b>{e.symbol}</b></td><td className={(r ?? 0) >= 0 ? "good" : "bad"}>{pct(r)}</td><td>{pct(num(e.max_drawdown))}</td><td>{e.operaciones}</td><td>{pct(b)}</td><td>{r != null && b != null ? pct(r - b) : "—"}</td></tr>; })}</tbody></table></div>
      <p className="muted">Replay histórico, no conexión en vivo.</p></section>}
  </>);
}

function ResultsTab({ r, summ }: { r: Results | null; summ: Summary | null }) {
  const ex = useMemo(() => ((r?.experiments ?? []) as Row[]).map((x: Row): Row & { cfg: unknown } => ({ ...x, cfg: (() => { try { return JSON.parse(x.config); } catch { return {}; } })() })), [r]);
  if (!r) return <p className="muted">Cargando resultados…</p>;
  if (!ex.length) return <div className="card"><p>No se encontraron los archivos de entrenamiento (<code>training/out/experimentos.csv</code>). Copia la carpeta <code>training/out</code> del entrenamiento en Colab al proyecto.</p></div>;
  const pick = (modelo: string, conj: string, key = "RMSE") => { const f = ex.filter(x => x.modelo === modelo && x.conjunto === conj).map(x => num(x[key])).filter((v): v is number => v != null); return f.length ? Math.min(...f) : null; };
  const names: [string, string, string][] = [["Cero", "cero", "cero"], ["Lineal", "lineal", "lineal"], ["MLP", "mlp_mejor", "mlp_final"]];
  const groups = names.map(([label, vaM, teM]) => ({ label, values: [pick(vaM, "VA"), pick(teM, "TE")] }));
  const cfgRows = ex.filter(x => x.modelo === "mlp" && x.semilla === "42");
  const over = ["16", "32", "64"].map((n, i) => ({ label: `${n} neuronas`, values: [num(cfgRows.filter(x => x.conjunto === "TR")[i]?.RMSE), num(cfgRows.filter(x => x.conjunto === "VA")[i]?.RMSE)] }));
  const seeds = ex.filter(x => x.modelo === "mlp_mejor").map(x => num(x.RMSE)).filter((v): v is number => v != null);
  const mean = seeds.length ? seeds.reduce((a, b) => a + b, 0) / seeds.length : null;
  const sd = seeds.length > 1 && mean != null ? Math.sqrt(seeds.reduce((a, b) => a + (b - mean) ** 2, 0) / (seeds.length - 1)) : null;
  const mlpSecs = ex.some(x => x.modelo.startsWith("mlp")) ? ex.filter(x => x.modelo.startsWith("mlp") && x.conjunto === "VA").reduce((a, x) => a + (num(x.tiempo_s) ?? 0), 0) : null;
  const smiGpu = r.smi?.match(/Tesla T4|NVIDIA [A-Za-z0-9 ]+?(?=\s{2,}|\|)/)?.[0] ?? "no detectada";
  const part = r.model_meta?.partitions;
  const vaC = groups[0].values[0], vaM = groups[2].values[0], teC = groups[0].values[1], teM = groups[2].values[1];
  const beats = vaM != null && vaC != null && vaM < vaC && teM != null && teC != null && teM < teC;
  const evalRows = r.evaluation ?? [];
  const evBars = [{ label: "Retorno neto", values: evalRows.map(e => num(e.retorno_neto)) }, { label: "Máx. drawdown", values: evalRows.map(e => num(e.max_drawdown)) }];
  const palette = ["var(--accent)", "var(--good)", "var(--fg2)"];

  return (<>
    <Summ s={summ} />
    <h2 className="sec">Detalle de {r.symbol ?? ""}</h2>
    <section className={`verdict ${beats ? "okv" : ""}`}><b>Conclusión sobre la pregunta de investigación:</b>{" "}
      {beats ? "el MLP redujo el error frente a la referencia de pronóstico cero en VA y TE." :
        <>el MLP <b>no redujo el error</b> frente al pronóstico cero (RMSE VA {nf(vaM, 4)} vs {nf(vaC, 4)}; TE {nf(teM, 4)} vs {nf(teC, 4)}). Los datos muestran sobreajuste: el error en TR baja con más neuronas mientras el de VA sube.</>}</section>
    <section className="kpis">
      <Kpi label="GPU de entrenamiento" value={smiGpu} sub={String(r.model_meta?.device ?? "")} tone="good" />
      <Kpi label="Modelo final" value={r.model_meta?.config ? `MLP ${r.model_meta.config.neurons}n` : "—"} sub={String(r.model_meta?.model_version ?? "")} />
      <Kpi label="Umbral δ (elegido en VA)" value={r.delta ? String(r.delta.delta) : "—"} sub="compra si pronóstico > δ y precio > SMA20" />
      <Kpi label="Tiempo de entrenamiento" value={mlpSecs != null ? `${nf(mlpSecs, 0)} s` : "—"} sub={`TensorFlow ${r.timing?.tf ?? ""}`} />
      <Kpi label="Semillas (mejor config.)" value={mean != null ? nf(mean, 4) : "—"} sub={sd != null ? `desv. est. ${nf(sd, 4)} · ${seeds.length} semillas` : ""} />
    </section>
    <section className="two">
      <div className="card"><h3>RMSE por modelo (menor es mejor)</h3><Bars groups={groups} series={[{ name: "VA", color: "var(--fg2)" }, { name: "TE", color: "var(--accent)" }]} fmt={v => nf(v, 4)} /><Legend items={[{ name: "VA", color: "var(--fg2)" }, { name: "TE", color: "var(--accent)" }]} /></div>
      <div className="card"><h3>Sobreajuste: RMSE vs neuronas</h3><Bars groups={over} series={[{ name: "TR", color: "var(--good)" }, { name: "VA", color: "var(--bad)" }]} fmt={v => nf(v, 4)} /><Legend items={[{ name: "TR", color: "var(--good)" }, { name: "VA", color: "var(--bad)" }]} /></div>
    </section>
    <section className="two">
      <div className="card"><h3>Partición temporal</h3><div className="tw"><table><thead><tr><th>Conjunto</th><th>Inicio</th><th>Fin</th><th>Ejemplos</th></tr></thead><tbody>
        {part ? Object.entries(part).map(([k, v]) => <tr key={k}><td>{k}</td><td>{v[0]}</td><td>{v[1]}</td><td>{nf(v[2], 0)}</td></tr>) : <tr><td colSpan={4} className="muted">Sin datos</td></tr>}</tbody></table></div>
        <p className="muted">División cronológica 70/15/15 por fecha objetivo. Escalador ajustado solo con TR.</p></div>
      <div className="card"><h3>Simulación en replay (mismo periodo y costos)</h3>
        {evalRows.length ? <><Bars groups={evBars} series={evalRows.map((e, i) => ({ name: e.estrategia, color: palette[i % 3] }))} fmt={v => pct(v, 1)} />
          <Legend items={evalRows.map((e, i) => ({ name: e.estrategia, color: palette[i % 3] }))} /></> : <p className="muted">Ejecuta scripts/evaluate.py para generar docs/evaluacion.csv.</p>}</div>
    </section>
    <section className="card"><h3>Todos los experimentos</h3><div className="tw"><table><thead><tr><th>Modelo</th><th>Conj.</th><th>Semilla</th><th>MAE</th><th>RMSE</th><th>Prec. dir.</th><th>Tiempo</th><th>Dispositivo</th></tr></thead><tbody>
      {ex.map((x, i) => <tr key={i}><td>{x.modelo}</td><td>{x.conjunto}</td><td>{x.semilla}</td><td>{nf(num(x.MAE), 5)}</td><td>{nf(num(x.RMSE), 5)}</td><td>{x.modelo === "cero" ? "no definida" : pct(num(x.dir_acc), 1)}</td><td>{x.tiempo_s}s</td><td>{x.dispositivo.replace("/physical_device:", "")}</td></tr>)}</tbody></table></div></section>
    {evalRows.length > 0 && <section className="card"><h3>Comparación de estrategias</h3><div className="tw"><table><thead><tr><th>Estrategia</th><th>Retorno neto</th><th>Máx. drawdown</th><th>Win Rate</th><th>Operaciones</th><th>Latencia media</th><th>Rechazadas</th></tr></thead><tbody>
      {evalRows.map((e: Row) => <tr key={e.estrategia}><td>{e.estrategia}</td><td>{pct(num(e.retorno_neto))}</td><td>{pct(num(e.max_drawdown))}</td><td>{isNaN(Number(e.win_rate)) ? "no definido" : pct(Number(e.win_rate), 1)}</td><td>{e.operaciones}</td><td>{nf(num(e.latencia_media_ms), 0)} ms</td><td>{e.acciones_rechazadas}</td></tr>)}</tbody></table></div>
      <p className="muted">Resultados de replay histórico, no de conexión en vivo. Costo según configuración (MEXC spot 0 %).</p></section>}
  </>);
}

export default function App() {
  const [authed, setAuthed] = useState(false);
  const [keyIn, setKeyIn] = useState("");
  const [tab, setTab] = useState<"port" | "live" | "res">("port");
  const [symbol, setSymbol] = useState("");
  const [assets, setAssets] = useState<Asset[]>([]);
  const [st, setSt] = useState<Status | null>(null);
  const [decs, setDecs] = useState<Decision[]>([]);
  const [evs, setEvs] = useState<EventRow[]>([]);
  const [eq, setEq] = useState<EquityRow[]>([]);
  const [ords, setOrds] = useState<OrderRow[]>([]);
  const [candles, setCandles] = useState<Candle[]>([]);
  const [res, setRes] = useState<Results | null>(null);
  const [summ, setSumm] = useState<Summary | null>(null);
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const refresh = useCallback(async () => {
    try {
      const list = await api<Asset[]>("/api/assets");
      setAssets(list);
      const sym = symbol || list[0]?.symbol || "";
      if (!symbol && sym) setSymbol(sym);
      const q = sym ? `symbol=${sym}&` : "";
      const [s, d, e, eqs, o, c] = await Promise.all([api<Status>(`/api/status?${q}`), api<Decision[]>(`/api/decisions?${q}limit=15`), api<EventRow[]>(`/api/events?${q}limit=12`), api<EquityRow[]>(`/api/equity?${q}`), api<OrderRow[]>(`/api/orders?${q}limit=60`), api<Candle[]>(`/api/candles?${q}limit=400`)]);
      setSt(s); setDecs(d); setEvs(e); setEq(eqs); setOrds(o); setCandles(c); setAuthed(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setAuthed(false);
      setMsg({ kind: "err", text: (err as Error).message });
    }
  }, [symbol]);
  useEffect(() => { if (!authed) return; const t = setInterval(refresh, 4000); return () => clearInterval(t); }, [authed, refresh]);
  useEffect(() => { if (authed) refresh(); }, [symbol]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (authed && symbol) { setRes(null); api<Results>(`/api/results?symbol=${symbol}`).then(setRes).catch(() => undefined); } }, [authed, symbol]);
  useEffect(() => { if (authed && !summ) api<Summary>("/api/results/summary").then(setSumm).catch(() => undefined); }, [authed, summ]);

  const select = (s: string) => { setSymbol(s); setTab("live"); };

  if (!authed) return (
    <main className="login"><h1>Agente Trading</h1><p className="muted">Ingresa la API key del backend. Solo se guarda en la memoria de esta pestaña.</p>
      <form onSubmit={e => { e.preventDefault(); setKey(keyIn); refresh(); }}>
        <input type="password" value={keyIn} onChange={e => setKeyIn(e.target.value)} placeholder="AGENT_API_KEY" autoFocus /><button type="submit">Entrar</button></form>
      {msg && <p className="bad">{msg.text}</p>}</main>);

  return (
    <main>
      <header><div><h1>Agente Trading <span className="tag">PAPER · sin órdenes reales</span></h1>
        <p className="muted">{assets.length} activos · velas 1d · {st?.source === "replay" ? "datos en REPLAY histórico" : "datos MEXC en vivo"}</p></div>
        <div className="hright">{assets.length > 1 && tab !== "port" && <label className="sel">Activo <select value={symbol} onChange={e => setSymbol(e.target.value)}>{assets.map(x => <option key={x.symbol} value={x.symbol}>{x.symbol}</option>)}</select></label>}
          {tab !== "port" && <span className={`badge s-${st?.status}`}>{st?.status}</span>}</div></header>
      {st?.dev_model && <div className="warn">⚠ Modelo de DESARROLLO ({st.model_version}). No es el modelo profundo entrenado en T4.</div>}
      {msg && <div className={`box ${msg.kind === "err" ? "bad" : "good"}`}>{msg.text}</div>}
      <nav className="tabs"><button className={tab === "port" ? "on" : ""} onClick={() => setTab("port")}>Portafolio</button><button className={tab === "live" ? "on" : ""} onClick={() => setTab("live")}>Agente · {symbol ? symbol.replace(/USDT$/, "") : "—"}</button><button className={tab === "res" ? "on" : ""} onClick={() => setTab("res")}>Entrenamiento y resultados</button></nav>
      {tab === "port" && <Portfolio assets={assets} select={select} refresh={refresh} setMsg={setMsg} />}
      {st && tab === "live" && <Live st={st} decs={decs} evs={evs} eq={eq} ords={ords} candles={candles} refresh={refresh} setMsg={setMsg} />}
      {tab === "res" && <ResultsTab r={res} summ={summ} />}
    </main>);
}
