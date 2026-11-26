# Agente de trading Paper (proyecto final · DL para Finanzas)

Arquitectura (protocolo §14): `React+TS → backend FastAPI autenticado → modelo (NumPy) + LLM Ollama local (vía gateway con API key) → controles de riesgo → motor Paper → SQLite → panel`.
**Solo simulación.** MEXC se usa únicamente para datos públicos; no existe ninguna ruta de órdenes reales ni se usan claves de trading.

## Estructura
| Carpeta | Contenido |
|---|---|
| `backend/app` | `features.py` (contrato de variables, igual en entrenamiento y producción) · `model.py` · `mexc.py` · `llm.py` · `risk.py` · `paper.py` · `agent.py` (ciclo) · `db.py` · `main.py` (API) |
| `gateway/` | Gateway con API key delante de Ollama (Ollama no autentica por defecto) |
| `training/train_colab.py` | Entrenamiento MLP en **Colab T4** con evidencia (nvidia-smi, dispositivo, tiempos, experimentos.csv, bitácora) |
| `scripts/` | `fetch_mexc_csv.py`, `make_dev_model.py` (solo desarrollo), `evaluate.py` (LLM vs sin LLM vs B&H), `demo_replay_server.py` |
| `frontend/` | Panel React + TypeScript |
| `docs/` | `CHECKLIST_RUBRICA.md` (qué está hecho / pendiente) |

## 0. Multi-activo (16 activos: BTCUSDT + 15 más)
El agente opera **un activo = una cartera independiente** (50,000 USDT virtuales cada una) con **su propio modelo y escalador**, entrenados con los datos de ese activo (no se reutilizan pesos).
```bash
python scripts/fetch_all.py --target 16            # descarga candidatos de MEXC y conserva solo los de >=1,500 velas diarias (backend/data/assets.json)
# Colab T4:  !python training/train_all.py         # un modelo por activo en backend/model/<SYMBOL>/ y evidencia en training/out/<SYMBOL>/
python scripts/evaluate_all.py --last 297          # replay sin LLM por activo -> docs/evaluacion_multiactivo.csv
```
En vivo: `SYMBOLS=BTCUSDT,ETHUSDT,...` y `LLM_SYMBOLS=BTCUSDT,ETHUSDT` (vacío = LLM en todos). Replay de demo: `python scripts/demo_replay_server.py --last 300 --llm-symbols BTCUSDT`.
El panel tiene pestañas **Portafolio** (todas las carteras y controles masivos), **Agente** (un activo) y **Entrenamiento y resultados** (resumen por activo).

## 1. Datos y modelo (un activo)
```bash
python scripts/fetch_mexc_csv.py --symbol BTCUSDT --out backend/data/BTCUSDT_1d.csv   # ≥1,500 velas diarias; guarda .meta.json
```
**Modelo real (obligatorio para la rúbrica):** en Colab con GPU T4 (`Entorno > Cambiar tipo > T4`):
```bash
!pip -q install tensorflow numpy
!python training/train_colab.py --csv backend/data/BTCUSDT_1d.csv            # selección con VA
!python training/train_colab.py --csv backend/data/BTCUSDT_1d.csv --final    # abre TE UNA vez, config congelada
```
Descarga `backend/model/` y `training/out/` (guárdalos en Drive/GitHub antes de cerrar Colab). Si Colab no entrega T4, el script se detiene y registra el incidente.
Para ensayar sin T4: `python scripts/make_dev_model.py --csv backend/data/BTCUSDT_1d.csv` (marca `dev_only`; la UI lo advierte).

> Los notebooks de los capítulos usaron EUR/USD. Como el proyecto opera en MEXC, el modelo se **reentrena con el nuevo activo** y su propio TE independiente (§14); no se reutilizan pesos ni escalador.

## 2. Ejecutar
```bash
# Terminal 1: Ollama local (solo 127.0.0.1)
ollama pull llama3.2:3b && ollama serve
# Terminal 2: gateway autenticado
cd gateway && pip install fastapi uvicorn httpx && GATEWAY_KEY=<OLLAMA_GATEWAY_KEY> uvicorn ollama_gateway:app --port 8001
# Terminal 3: backend
cd backend && pip install -r requirements.txt && cp .env.example .env   # edita secretos
set -a; source .env; set +a; uvicorn app.main:create_app --factory --port 8000
# Terminal 4: UI
cd frontend && npm install && npm run dev        # http://localhost:5173  (pega AGENT_API_KEY en el login)
```
En la UI: **Iniciar** (ciclo cada `POLL_SECONDS`, idempotente por vela), **Pausar**, **Detener** (bloquea órdenes, NO liquida), **Liquidar posición** (acción explícita y separada).

## 3. Pruebas
```bash
cd backend && python -m pytest -q     # 27 pruebas: features sin fuga, Paper, riesgo, auth y los 9 errores
```
Los 9 errores del §15 tienen prueba automática en `tests/test_agent_errors.py`: API MEXC 429/sin respuesta · dato atrasado · Ollama detenido · JSON inválido · clave incorrecta · saldo insuficiente · evento duplicado · reinicio · detención.

## 4. Evaluación (§16)
```bash
python scripts/evaluate.py --csv backend/data/BTCUSDT_1d.csv --last 120 --llm --llm-key $OLLAMA_GATEWAY_KEY
```
Genera `docs/evaluacion.csv` (retorno neto, drawdown, Win Rate, operaciones, latencia, acciones rechazadas) para modelo sin LLM, agente con LLM y comprar-y-mantener, mismo periodo y costos. Es **replay**: etiquétalo así en el informe.

## Supuestos documentados
- Señal al cierre de t (vela diaria cerrada), ejecución Paper a la **apertura de t+1**; la vela en formación nunca se usa como dato.
- Costo 0.0 % (MEXC spot), deslizamiento 0 bps (configurables), mínimo de orden y paso de cantidad configurables: **verificar con `exchangeInfo` de MEXC** antes de la demo.
- Compra = hasta `max_exposure_pct` del patrimonio; venta = posición completa; sin cortos ni apalancamiento.
- El LLM recibe datos como DATOS (no instrucciones), solo propone; `risk.py` decide. No recibe claves.
- Las «herramientas» del LLM son lecturas deterministas que el backend ejecuta y le entrega como contexto (portafolio, indicadores, límites); el LLM no ejecuta funciones.
