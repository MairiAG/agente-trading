"""Configuración. Los secretos solo viven en variables de entorno del servidor."""
import os
from dataclasses import dataclass, field


class ConfigError(RuntimeError):
    pass


def _f(name, default):
    return float(os.getenv(name, default))


@dataclass
class RiskConfig:
    max_exposure_pct: float = 0.95      # fracción máxima del patrimonio en el activo
    max_daily_loss_pct: float = 0.05    # pérdida diaria máxima (sobre patrimonio al inicio del día)
    max_data_age_hours: float = 48.0    # antigüedad máxima de la última vela cerrada (1d)
    min_notional: float = 5.0           # tamaño mínimo de orden en USDT (verificar exchangeInfo)
    step_size: float = 1e-6             # precisión de cantidad del par (verificar exchangeInfo)
    fee_rate: float = 0.0               # MEXC spot 0% maker/taker (supuesto documentado)
    slippage_bps: float = 0.0           # deslizamiento supuesto; 0 = ejecución a la apertura


@dataclass
class Settings:
    api_key: str = ""
    symbol: str = "BTCUSDT"
    symbols: tuple = ("BTCUSDT",)
    llm_symbols: tuple = ()                         # vacío = todos usan LLM
    interval: str = "1d"
    initial_capital: float = 50_000.0
    db_path: str = "data/agent.sqlite"
    model_dir: str = "model"
    mexc_base_url: str = "https://api.mexc.com"
    ollama_url: str = "http://127.0.0.1:8001"       # gateway autenticado, NO Ollama directo
    ollama_gateway_key: str = ""
    ollama_model: str = "llama3.2:3b"
    llm_timeout_s: float = 60.0
    poll_seconds: int = 300
    max_retries: int = 3
    backoff_base_s: float = 1.0
    delta: float = 0.0                              # se sobreescribe con model_meta.json
    risk: RiskConfig = field(default_factory=RiskConfig)


def load_settings() -> Settings:
    key = os.getenv("AGENT_API_KEY", "")
    if len(key) < 16:
        raise ConfigError("AGENT_API_KEY ausente o demasiado corta (mínimo 16 caracteres). "
                          "Defínela en backend/.env (ver .env.example).")
    r = RiskConfig(
        max_exposure_pct=_f("RISK_MAX_EXPOSURE_PCT", 0.95),
        max_daily_loss_pct=_f("RISK_MAX_DAILY_LOSS_PCT", 0.05),
        max_data_age_hours=_f("RISK_MAX_DATA_AGE_HOURS", 48),
        min_notional=_f("RISK_MIN_NOTIONAL", 5.0),
        step_size=_f("RISK_STEP_SIZE", 1e-6),
        fee_rate=_f("RISK_FEE_RATE", 0.0),
        slippage_bps=_f("RISK_SLIPPAGE_BPS", 0.0),
    )
    return Settings(
        api_key=key,
        symbol=os.getenv("SYMBOL", "BTCUSDT"),
        symbols=tuple(x.strip().upper() for x in os.getenv("SYMBOLS", os.getenv("SYMBOL", "BTCUSDT")).split(",") if x.strip()),
        llm_symbols=tuple(x.strip().upper() for x in os.getenv("LLM_SYMBOLS", "").split(",") if x.strip()),
        initial_capital=_f("INITIAL_CAPITAL", 50000),
        db_path=os.getenv("DB_PATH", "data/agent.sqlite"),
        model_dir=os.getenv("MODEL_DIR", "model"),
        mexc_base_url=os.getenv("MEXC_BASE_URL", "https://api.mexc.com"),
        ollama_url=os.getenv("OLLAMA_URL", "http://127.0.0.1:8001"),
        ollama_gateway_key=os.getenv("OLLAMA_GATEWAY_KEY", ""),
        ollama_model=os.getenv("OLLAMA_MODEL", "llama3.2:3b"),
        llm_timeout_s=_f("LLM_TIMEOUT_S", 60),
        poll_seconds=int(_f("POLL_SECONDS", 300)),
        risk=r,
    )
