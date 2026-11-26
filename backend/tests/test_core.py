import numpy as np
import pytest
from app.features import feature_matrix, latest_features, N_FEATURES
from app.paper import PaperBroker
from app.errors import OrderRejected
from app.config import RiskConfig
from app import risk
from app.mexc import parse_klines, split_closed, check_freshness
from app.errors import DataError, StaleDataError
from conftest import make_candles, DAY


def test_features_no_future_leak():
    c = np.array([c["close"] for c in make_candles(80)])
    full = feature_matrix(c)
    for t in (25, 40, 79):                       # el vector en t no cambia si se borran los datos posteriores a t
        assert np.allclose(feature_matrix(c[: t + 1])[-1], full[t])


def test_features_definition():
    c = np.arange(100.0, 130.0)
    x = latest_features(c)
    assert x.shape == (N_FEATURES,)
    assert x[-2] == pytest.approx(c[-1] / c[-20:].mean() - 1)
    assert x[-1] == pytest.approx(np.std(c[-20:] / c[-21:-1] - 1, ddof=1))
    assert np.isnan(feature_matrix(c)[19]).all()          # primera fila válida: índice 20 (sin relleno hacia atrás)


def test_features_insufficient_window_and_invalid():
    with pytest.raises(ValueError, match="Ventana insuficiente"): latest_features([1.0] * 10)
    with pytest.raises(ValueError, match="no finitos"): feature_matrix([1.0, float("nan"), 2.0])
    with pytest.raises(ValueError): feature_matrix([1.0, -3.0])


def test_paper_buy_sell_costs_and_limits():
    b = PaperBroker(50_000, fee_rate=0.001, step_size=1e-6, min_notional=5)
    o = b.buy(100.0, 1.0)
    assert b.cash >= 0 and b.cash < 5 and o["fee"] > 0
    assert b.qty * 100 * 1.001 <= 50_000 + 1e-6
    with pytest.raises(OrderRejected): b.buy(100.0, 1.0)                  # sin presupuesto
    b.sell_all(100.0)
    assert b.qty == 0 and b.cash < 50_000                                 # dos cargos de comisión
    with pytest.raises(OrderRejected, match="corto"): b.sell_all(100.0)   # sin cortos


def test_paper_min_notional_and_insufficient():
    b = PaperBroker(3.0, min_notional=5)
    with pytest.raises(OrderRejected, match="mínimo"): b.buy(100.0, 1.0)


def test_risk_rules():
    rc = RiskConfig()
    kw = dict(equity=50_000, day_start_equity=50_000, status="RUNNING", rc=rc)
    assert not risk.check("SELL", has_position=False, **kw).allowed
    assert not risk.check("LIQUIDATE_ALL", has_position=True, **kw).allowed
    assert not risk.check("HOLD_POSITION", has_position=False, **kw).allowed
    assert risk.check("BUY", has_position=False, **kw).allowed
    v = risk.check("BUY", has_position=False, equity=47_000, day_start_equity=50_000, status="RUNNING", rc=rc)
    assert not v.allowed and v.limit_hit
    assert not risk.check("BUY", has_position=False, equity=50_000, day_start_equity=50_000, status="STOPPED", rc=rc).allowed


def test_klines_validation():
    ok = [[1, "1", "2", "0.5", "1.5", "10"], [2, "1", "2", "0.5", "1.5", "10"]]
    assert len(parse_klines(ok)) == 2
    with pytest.raises(DataError, match="vacía"): parse_klines([])
    with pytest.raises(DataError, match="duplicadas"): parse_klines(ok + [ok[0]])
    with pytest.raises(DataError, match="no finitos"): parse_klines([[1, "1", "2", "0.5", "-1", "10"]])
    with pytest.raises(DataError, match="malformada"): parse_klines([[1, "a"]])


def test_open_candle_not_used_and_freshness():
    c = parse_klines([[0, 1, 2, 1, 1, 1], [DAY, 1, 2, 1, 1, 1], [2 * DAY, 1, 2, 1, 1, 1]])
    closed, forming = split_closed(c, 2 * DAY + 1000)
    assert [x["open_time"] for x in closed] == [0, DAY] and forming["open_time"] == 2 * DAY   # la abierta no es definitiva
    with pytest.raises(StaleDataError): check_freshness(closed[-1], 10 * DAY, 48)
