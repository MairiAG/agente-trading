# Estado frente a la rúbrica del proyecto final (§16)

Leyenda: ✅ implementado y probado aquí · 🟡 implementado, falta ejecutarlo con componentes reales · ⛔ pendiente (tuyo)

| Criterio | Estado | Detalle |
|---|---|---|
| Modelo y escalador versionados | 🟡 | `train_colab.py` exporta npz+meta (versión, contrato de variables). Paridad NumPy↔Keras verificada (3e-8). **Falta correrlo en T4 con datos reales de MEXC.** |
| Ollama realmente local | ⛔ | Cliente + gateway listos; falta instalar Ollama y registrar modelo/versión/hardware/tiempo, y una consulta de inferencia sin nube. |
| UI React+TS funcional | ✅ | Compila (`tsc` + vite). Muestra activo, fecha, pronóstico, indicadores, acción, motivo, riesgo, posición, patrimonio; iniciar/pausar/detener. |
| API privada y secretos | ✅ | `X-API-Key` en todas las rutas `/api` (incl. iniciar/detener/config), falla cerrado sin clave, `compare_digest`; gateway para Ollama; sin secretos en React. |
| Datos MEXC válidos y fechados | 🟡 | Validación completa (orden, duplicados, no finitos, vela abierta excluida, frescura). **Esta sesión no pudo llegar a api.mexc.com (red bloqueada): probado con transporte simulado.** |
| Simulador saldo/costos/precisión | ✅ | `paper.py` + pruebas. Mínimo de orden y paso: verificar valores reales de BTCUSDT. |
| Ciclo del agente | ✅/🟡 | Ciclo de 7 pasos, JSON validado, idempotencia. Falta evidencia de ≥20 ciclos con Ollama real y MEXC real (hay 25 ciclos en pruebas con LLM simulado). |
| Riesgo y control humano | ✅ | Exposición, pérdida diaria, antigüedad, estados; detener ≠ liquidar. |
| Nueve errores + persistencia | ✅ | Una prueba por escenario; SQLite; reinicio sin duplicados; bitácora (`events`). |
| Evaluación LLM vs sin LLM vs B&H | 🟡 | `scripts/evaluate.py` listo. **Sin cifras reales todavía**: corre con modelo T4 y `--llm`. |
| README / .env.example / demo | ✅/⛔ | Listos. La demo y evidencia completa dependen de lo pendiente arriba. |

**No declarar el agente «terminado»** hasta cerrar los ⛔/🟡 (el protocolo lo exige: un componente faltante se registra como pendiente).

## Plan para la demo de mañana (con lo que SÍ se puede mostrar hoy)
1. `pytest` en vivo (27 pasan) → prueba de los 9 errores.
2. UI contra backend real con `demo_replay_server.py` (etiquetar como REPLAY) o, si hay red, MEXC en vivo.
3. Mostrar `train_colab.py` corriendo en T4 + `nvidia-smi` si alcanza el tiempo.
