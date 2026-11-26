"""Gateway autenticado delante de Ollama (que por defecto NO autentica).
Uso:  GATEWAY_KEY=<secreto> uvicorn ollama_gateway:app --port 8001
Ollama debe escuchar solo en 127.0.0.1:11434. Solo se reenvía POST /api/chat y GET /api/tags."""
import hmac
import os
import httpx
from fastapi import FastAPI, Header, HTTPException, Request, Response

KEY = os.getenv("GATEWAY_KEY", "")
UPSTREAM = os.getenv("OLLAMA_UPSTREAM", "http://127.0.0.1:11434")
if len(KEY) < 16:
    raise RuntimeError("GATEWAY_KEY ausente o demasiado corta (mínimo 16 caracteres).")
app = FastAPI(title="Ollama gateway")
ALLOWED = {("POST", "api/chat"), ("GET", "api/tags")}


@app.api_route("/{path:path}", methods=["GET", "POST"])
async def proxy(path: str, request: Request, x_api_key: str | None = Header(default=None)):
    if not x_api_key or not hmac.compare_digest(x_api_key.encode(), KEY.encode()):
        raise HTTPException(401, "API key ausente o incorrecta")
    if (request.method, path) not in ALLOWED:
        raise HTTPException(403, "Ruta no permitida")
    async with httpx.AsyncClient(timeout=120) as c:
        try:
            r = await c.request(request.method, f"{UPSTREAM}/{path}", content=await request.body(), headers={"Content-Type": "application/json"})
        except httpx.TransportError as e:
            raise HTTPException(502, f"Ollama no disponible: {e!r}")
    return Response(r.content, r.status_code, media_type="application/json")
