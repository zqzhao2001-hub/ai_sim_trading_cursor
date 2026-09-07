import asyncio
from datetime import datetime

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from trader import AutoTrader
from config import PRICE_POLL_INTERVAL

app = FastAPI(title="AI 模拟交易系统")


class ConnectionManager:
    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)

    def disconnect(self, ws: WebSocket):
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, message: dict):
        dead = []
        for ws in self.active:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


manager = ConnectionManager()


async def on_trader_update(data: dict):
    await manager.broadcast(data)


trader = AutoTrader(on_update=on_trader_update)


async def price_ticker_loop():
    """独立的价格轮询，每 PRICE_POLL_INTERVAL 秒推送一次最新行情。"""
    while True:
        try:
            ticker_resp = await trader.okx.get_ticker(trader.trading_pair)
            pos_resp = await trader.okx.get_positions(trader.trading_pair)
            ticker = (ticker_resp.get("data") or [{}])[0]
            positions = pos_resp.get("data", [])
            await manager.broadcast({
                "type": "price_update",
                "data": {
                    "price": ticker.get("last", "N/A"),
                    "high24h": ticker.get("high24h", "N/A"),
                    "low24h": ticker.get("low24h", "N/A"),
                    "vol24h": ticker.get("vol24h", "N/A"),
                    "open24h": ticker.get("open24h", "N/A"),
                    "positions": positions,
                    "ts": datetime.now().isoformat(),
                },
            })
        except Exception:
            pass
        await asyncio.sleep(PRICE_POLL_INTERVAL)


@app.on_event("startup")
async def startup():
    asyncio.create_task(price_ticker_loop())


# ---- 页面 ----

@app.get("/")
async def root():
    return FileResponse("frontend/index.html")


# ---- REST API ----

@app.get("/api/status")
async def get_status():
    return {
        "running": trader.running,
        "pair": trader.trading_pair,
        "interval": trader.interval,
        "analysis_count": len(trader.analysis_history),
        "trade_count": len(trader.trade_history),
    }


@app.get("/api/history/analysis")
async def get_analysis_history():
    return {"data": list(reversed(trader.analysis_history[-50:]))}


@app.get("/api/history/trades")
async def get_trade_history():
    return {"data": list(reversed(trader.trade_history[-50:]))}


@app.get("/api/account")
async def get_account():
    try:
        balance = await trader.okx.get_balance()
        positions = await trader.okx.get_positions()
        config = await trader.okx.get_account_config()
        cfg_data = (config.get("data") or [{}])[0]
        return {
            "balance": balance,
            "positions": positions,
            "config": {
                "acctLv": cfg_data.get("acctLv", "?"),
                "posMode": cfg_data.get("posMode", "?"),
                "perm": cfg_data.get("perm", "?"),
                "label": cfg_data.get("label", ""),
            },
        }
    except Exception as e:
        return {"error": str(e)}


@app.post("/api/start")
async def start_trading():
    if not trader.running:
        asyncio.create_task(trader.start())
        return {"status": "started"}
    return {"status": "already_running"}


@app.post("/api/stop")
async def stop_trading():
    trader.stop()
    return {"status": "stopped"}


@app.post("/api/run-once")
async def run_once():
    result = await trader.run_cycle()
    return {"data": result}


# ---- WebSocket ----

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await manager.connect(ws)
    try:
        while True:
            data = await ws.receive_text()
            if data == "ping":
                await ws.send_json({"type": "pong"})
    except WebSocketDisconnect:
        manager.disconnect(ws)


# 静态文件（CSS / JS）
app.mount("/static", StaticFiles(directory="frontend"), name="static")
