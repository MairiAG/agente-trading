@echo off
REM Abre gateway, backend (modo REPLAY con Ollama real) y panel. Doble clic desde la carpeta agente-trading.
REM Claves de la demo: cambialas si quieres. Deben coincidir entre ventanas.
set GKEY=MiGateway2026Nueva
set AKEY=MiAgente2026Nueva
set ROOT=%~dp0

echo Cerrando procesos viejos en 8000 y 8001 ...
for %%P in (8000 8001) do for /f "tokens=5" %%I in ('netstat -ano ^| findstr ":%%P " ^| findstr LISTENING') do taskkill /F /PID %%I >nul 2>&1

start "1-GATEWAY" powershell -NoExit -Command "cd '%ROOT%gateway'; $env:GATEWAY_KEY='%GKEY%'; python -m uvicorn ollama_gateway:app --port 8001"
timeout /t 4 >nul
start "2-BACKEND-REPLAY" powershell -NoExit -Command "cd '%ROOT%'; $env:AGENT_API_KEY='%AKEY%'; $env:OLLAMA_GATEWAY_KEY='%GKEY%'; $env:MODEL_DIR='backend\model'; python scripts/demo_replay_server.py --data-dir backend/data --last 300 --every 3 --llm-symbols BTCUSDT"
timeout /t 4 >nul
start "3-PANEL" powershell -NoExit -Command "cd '%ROOT%frontend'; npm run dev"
timeout /t 6 >nul
start http://localhost:5173
echo Listo. En el panel pega la clave: %AKEY%  y presiona Iniciar.
