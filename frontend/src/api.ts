export type Decision = { candle_time: number; mode: string; forecast: number; llm_action: string | null; llm_reason: string | null; final_action: string; risk_verdict: string; latency_ms: number; source: string; model_version: string; features: string };
export type Status = { mode: string; status: string; symbol: string; cash: number; qty: number; equity: number; last_candle: number | null; last_decision: Decision | null;
  source: string; model_version: string; dev_model: boolean; risk: Record<string, number>; closed_trades: number; wins: number; llm_model: string | null };
export type EventRow = { id: number; ts: number; stage: string; error: string; cause: string; action: string; result: string };
export type EquityRow = { candle_time: number; equity: number; price: number };
export type OrderRow = { id: number; candle_time: number; side: string; qty: number; price: number; fee: number; status: string; reason: string };

let key = "";                                  // la clave vive solo en memoria de la pestaña
export const setKey = (k: string) => { key = k; };
export class ApiError extends Error { constructor(public status: number, msg: string) { super(msg); } }

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(path, { method, headers: { "X-API-Key": key, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  } catch { throw new ApiError(0, "Backend no disponible. ¿Está corriendo uvicorn en :8000?"); }
  if (r.status === 401) throw new ApiError(401, "API key incorrecta o ausente.");
  if (!r.ok) throw new ApiError(r.status, `Error ${r.status}: ${(await r.text()).slice(0, 200)}`);
  return r.json();
}

export type Candle = { open_time: number; open: number; high: number; low: number; close: number };
export type Row = Record<string, string>;
export type Results = { symbol?: string; experiments: Row[] | null; delta: { deltas_VA: Record<string, number>; delta: number } | null; timing: Record<string, string | number> | null;
  smi: string | null; evaluation: Row[] | null; model_meta: (Record<string, unknown> & { partitions?: Record<string, [string, string, number]>; config?: { neurons: number; lr: number }; device?: string; tf_version?: string; model_version?: string }) | null };

export type Asset = { symbol: string; status: string; equity: number; ret: number; qty: number; mode: string; closed_trades: number; wins: number; last_candle: number | null;
  model_version: string; last_action: string | null; forecast: number | null; risk_verdict: string | null };
export type SummaryRow = { symbol: string; trained: boolean; rmse_va_cero?: number; rmse_va_lineal?: number; rmse_va_mlp?: number; rmse_te_cero?: number; rmse_te_lineal?: number; rmse_te_mlp?: number;
  mlp_beats_zero_va?: boolean | null; mlp_beats_zero_te?: boolean | null; mlp_beats_linear_te?: boolean | null; delta?: number };
export type Summary = { assets: SummaryRow[]; evaluation: Row[] | null; problems: string[] };
