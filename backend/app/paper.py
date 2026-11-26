"""Motor Paper propio. Sin apalancamiento, sin cortos, sin efectivo negativo. NUNCA envía órdenes reales."""
import math
from .errors import OrderRejected


def floor_step(x, step):
    return round(math.floor(round(x / step, 9)) * step, 12)


class PaperBroker:
    def __init__(self, cash, qty=0.0, cost_basis=0.0, fee_rate=0.0, step_size=1e-6, min_notional=5.0, slippage_bps=0.0):
        self.cash, self.qty, self.cost_basis = cash, qty, cost_basis
        self.fee, self.step, self.min_notional, self.slip = fee_rate, step_size, min_notional, slippage_bps / 1e4

    def equity(self, price): return self.cash + self.qty * price

    def buy(self, open_price, max_fraction):
        """Compra usando como máximo max_fraction del patrimonio; los costos entran en el cálculo."""
        px = open_price * (1 + self.slip)
        budget = min(self.cash, self.equity(open_price) * max_fraction - self.qty * open_price)
        if budget <= 0:
            raise OrderRejected("Sin presupuesto: exposición máxima alcanzada o efectivo agotado.")
        qty = floor_step(budget / (px * (1 + self.fee)), self.step)
        notional = qty * px
        if qty <= 0 or notional < self.min_notional:
            raise OrderRejected(f"Orden por debajo del mínimo: {notional:.4f} < {self.min_notional} USDT.")
        cost = notional * self.fee
        if notional + cost > self.cash + 1e-9:
            raise OrderRejected("Saldo insuficiente.")
        self.cash -= notional + cost
        self.cost_basis = (self.cost_basis * self.qty + notional + cost) / (self.qty + qty)
        self.qty += qty
        return {"side": "BUY", "qty": qty, "price": px, "fee": cost}

    def sell_all(self, open_price):
        if self.qty <= 0:
            raise OrderRejected("No hay posición que vender (ventas en corto prohibidas).")
        qty = self.qty                       # se vende la posición completa (ya es múltiplo del paso)
        px = open_price * (1 - self.slip)
        notional = qty * px
        if notional < self.min_notional:
            raise OrderRejected(f"Venta por debajo del mínimo: {notional:.4f} USDT.")
        cost = notional * self.fee
        self.cash += notional - cost
        self.qty = 0.0
        if self.qty == 0: self.cost_basis = 0.0
        return {"side": "SELL", "qty": qty, "price": px, "fee": cost}
