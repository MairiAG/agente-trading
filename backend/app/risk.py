"""Controles DETERMINISTAS. La propuesta del LLM nunca los sustituye ni puede modificarlos."""
from dataclasses import dataclass

ACTIONS = ("BUY", "HOLD_POSITION", "SELL", "STAY_CASH")


@dataclass
class Verdict:
    allowed: bool
    action: str          # acción final efectiva
    reason: str
    limit_hit: bool = False


def check(action, *, has_position, equity, day_start_equity, status, rc, position_value=0.0):
    """Devuelve el veredicto. Si no se permite, la acción final es la neutra (HOLD_POSITION/STAY_CASH)."""
    neutral = "HOLD_POSITION" if has_position else "STAY_CASH"
    if action not in ACTIONS:
        return Verdict(False, neutral, f"Acción no permitida: {action!r}")
    if action == "HOLD_POSITION" and not has_position:
        return Verdict(False, "STAY_CASH", "HOLD_POSITION sin posición abierta")
    if action == "STAY_CASH" and has_position:
        return Verdict(False, "HOLD_POSITION", "STAY_CASH con posición abierta (use SELL para cerrar)")
    if action == "SELL" and not has_position:
        return Verdict(False, neutral, "SELL sin posición (cortos prohibidos)")
    if status in ("STOPPED", "PAUSED_ERROR", "LIMIT_HIT", "PAUSED") and action in ("BUY", "SELL"):
        return Verdict(False, neutral, f"Nuevas órdenes bloqueadas: estado {status}")
    if action == "BUY":
        if day_start_equity > 0 and (day_start_equity - equity) / day_start_equity >= rc.max_daily_loss_pct:
            return Verdict(False, neutral, f"Pérdida diaria máxima alcanzada ({rc.max_daily_loss_pct:.1%})", limit_hit=True)
        if has_position and position_value / max(equity, 1e-9) >= rc.max_exposure_pct - 1e-9:
            return Verdict(False, neutral, f"Exposición máxima alcanzada ({rc.max_exposure_pct:.0%})")
    return Verdict(True, action, "ok")
