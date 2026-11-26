"""Multi-activo: carteras, estados y eventos aislados por símbolo sobre una sola base."""
from fastapi.testclient import TestClient
from app.db import DB
from app.main import create_app
from conftest import make_agent, llm_transport, make_candles

H = {"X-API-Key": "s" * 20}


def two_agents():
    db = DB(":memory:")
    a, sa, _ = make_agent(db=db, transport=llm_transport("BUY"), symbol="BTCUSDT")
    b, sb, _ = make_agent(db=db, transport=llm_transport("BUY", symbol="ETHUSDT"), symbol="ETHUSDT", candles=make_candles(120, seed=7))
    return a, b, db


def test_portfolios_are_independent():
    a, b, db = two_agents()
    a.run_cycle()
    assert a.s["qty"] > 0 and b.s["qty"] == 0 and b.s["cash"] == 50_000
    b.run_cycle()
    assert db.q("SELECT COUNT(*) n FROM decisions WHERE symbol='BTCUSDT'")[0]["n"] == 1 and db.q("SELECT COUNT(*) n FROM decisions WHERE symbol='ETHUSDT'")[0]["n"] == 1
    assert a.s is not b.s and a.s["cash"] != b.s["cash"]


def test_one_asset_failure_does_not_pause_others():
    db = DB(":memory:")
    a, _, _ = make_agent(db=db, transport=llm_transport(fail="down"), symbol="BTCUSDT")
    b, _, _ = make_agent(db=db, transport=llm_transport("BUY", symbol="ETHUSDT"), symbol="ETHUSDT")
    ra, rb = a.run_cycle(), b.run_cycle()
    assert not ra["ok"] and a.s["status"] == "PAUSED_ERROR" and rb["ok"] and b.s["status"] == "RUNNING"
    ev = db.q("SELECT symbol FROM events WHERE error='LLMUnavailable'")
    assert ev and all(e["symbol"] == "BTCUSDT" for e in ev)


def test_api_symbol_routing_assets_and_bulk_controls():
    a, b, db = two_agents()
    cl = TestClient(create_app({"BTCUSDT": a, "ETHUSDT": b}, "s" * 20, start_loop=False))
    assert cl.post("/api/agent/run-once?symbol=ETHUSDT", headers=H).json()["ok"]
    rows = {r["symbol"]: r for r in cl.get("/api/assets", headers=H).json()}
    assert set(rows) == {"BTCUSDT", "ETHUSDT"} and rows["ETHUSDT"]["qty"] > 0 and rows["BTCUSDT"]["qty"] == 0
    assert len(cl.get("/api/decisions?symbol=ETHUSDT", headers=H).json()) == 1 and cl.get("/api/decisions?symbol=BTCUSDT", headers=H).json() == []
    assert cl.get("/api/status?symbol=DOGEUSDT", headers=H).status_code == 404
    assert cl.post("/api/agents/stop", headers=H).json()["agents"] == 2 and a.s["status"] == "STOPPED" and b.s["qty"] > 0   # detener no liquida
    assert cl.post("/api/agents/liquidar", headers=H).status_code == 404
    assert cl.post("/api/agents/start").status_code == 401
    assert cl.put("/api/risk-config", json={"max_exposure_pct": 0.5}, headers=H).status_code == 200 and a.rc.max_exposure_pct == b.rc.max_exposure_pct == 0.5


def test_results_summary_per_asset(tmp_path, monkeypatch):
    for sym, v in (("BTCUSDT", (0.02, 0.025)), ("ETHUSDT", (0.03, 0.02))):
        d = tmp_path / "training/out" / sym; d.mkdir(parents=True)
        rows = ["modelo,conjunto,semilla,RMSE", f"cero,VA,0,0.02", f"cero,TE,0,0.023", f"lineal,TE,0,0.024", f"mlp_mejor,VA,1,{v[0]}", f"mlp_final,TE,0,{v[1]}"]
        (d / "experimentos.csv").write_text("\n".join(rows))
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path))
    a, b, _ = two_agents()
    cl = TestClient(create_app({"BTCUSDT": a, "ETHUSDT": b}, "s" * 20, start_loop=False))
    j = {r["symbol"]: r for r in cl.get("/api/results/summary", headers=H).json()["assets"]}
    assert j["BTCUSDT"]["mlp_beats_zero_va"] is False and j["ETHUSDT"]["mlp_beats_zero_te"] is True and j["ETHUSDT"]["mlp_beats_zero_va"] is False
