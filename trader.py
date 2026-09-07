import asyncio
import json
from datetime import datetime

from okx_client import OKXClient
from ai_analyzer import AIAnalyzer
from config import TRADING_PAIR, TRADING_INTERVAL, LEVERAGE, POSITION_SIZE


class AutoTrader:
    def __init__(self, on_update=None):
        self.okx = OKXClient()
        self.ai = AIAnalyzer()
        self.trading_pair = TRADING_PAIR
        self.interval = TRADING_INTERVAL
        self.running = False
        self.analysis_history: list[dict] = []
        self.trade_history: list[dict] = []
        self.on_update = on_update
        self.current_position: dict | None = None
        self.pos_mode = "net_mode"
        self.consecutive_same_signal = 0
        self.last_signal = ""

    async def _emit(self, msg: dict):
        if self.on_update:
            await self.on_update(msg)

    async def initialize(self):
        logs = []

        # 1) 设置账户模式为单币种保证金
        try:
            r = await self.okx.set_account_level("2")
            logs.append(f"设置账户模式: {r.get('msg', '')} code={r.get('code', '')}")
        except Exception as e:
            logs.append(f"设置账户模式异常: {e}")

        # 2) 查看当前账户配置，记住持仓模式
        try:
            cfg = await self.okx.get_account_config()
            cfg_data = (cfg.get("data") or [{}])[0]
            acct_lv = cfg_data.get("acctLv", "?")
            self.pos_mode = cfg_data.get("posMode", "net_mode")
            logs.append(f"账户等级={acct_lv}, 持仓模式={self.pos_mode}")
        except Exception as e:
            logs.append(f"获取账户配置失败: {e}")

        # 3) 设置杠杆（双向持仓需分别设置多空方向）
        try:
            if self.pos_mode == "long_short_mode":
                for ps in ("long", "short"):
                    r = await self.okx.set_leverage(
                        self.trading_pair, LEVERAGE, mgn_mode="cross", pos_side=ps,
                    )
                logs.append(f"杠杆已设为 {LEVERAGE}x (多/空)")
            else:
                r = await self.okx.set_leverage(self.trading_pair, LEVERAGE)
                logs.append(f"杠杆已设为 {LEVERAGE}x")
        except Exception as e:
            logs.append(f"设置杠杆异常: {e}")

        # 4) 检查余额
        try:
            bal = await self.okx.get_balance()
            bal_data = (bal.get("data") or [{}])[0]
            total_eq = bal_data.get("totalEq", "0")
            logs.append(f"账户总权益: {total_eq} USDT")
        except Exception as e:
            logs.append(f"查询余额异常: {e}")

        summary = " | ".join(logs)
        await self._emit({"type": "system", "data": {"msg": f"初始化完成: {summary}"}})
        return summary

    async def get_market_data(self) -> dict:
        ticker_resp, klines_1h, klines_15m, book_resp, pos_resp = await asyncio.gather(
            self.okx.get_ticker(self.trading_pair),
            self.okx.get_klines(self.trading_pair, "1H", "50"),
            self.okx.get_klines(self.trading_pair, "15m", "30"),
            self.okx.get_orderbook(self.trading_pair),
            self.okx.get_positions(self.trading_pair),
        )
        return {
            "ticker": (ticker_resp.get("data") or [{}])[0],
            "klines_1h": klines_1h.get("data", []),
            "klines_15m": klines_15m.get("data", []),
            "orderbook": (book_resp.get("data") or [{}])[0],
            "positions": pos_resp.get("data", []),
        }

    def _parse_positions(self, positions: list) -> list[dict]:
        """解析当前持仓信息，返回所有非零持仓。"""
        result = []
        for p in positions:
            pos = float(p.get("pos", "0"))
            if pos != 0:
                result.append({
                    "side": p.get("posSide", "net"),
                    "size": abs(pos),
                    "avgPx": p.get("avgPx", "0"),
                    "upl": p.get("upl", "0"),
                    "lever": p.get("lever", "0"),
                })
        return result

    async def execute_trade(self, action: dict, analysis: dict) -> dict | None:
        side = action.get("side", "none")
        if side == "none":
            return None

        size = action.get("size", POSITION_SIZE)
        try:
            size = str(max(1, int(float(size))))
        except (ValueError, TypeError):
            size = POSITION_SIZE

        # 双向持仓模式: buy+long=开多, sell+short=开空, sell+long=平多, buy+short=平空
        if self.pos_mode == "long_short_mode":
            pos_side = "long" if side == "buy" else "short"
            result = await self.okx.place_order(
                inst_id=self.trading_pair, side=side, sz=size,
                td_mode="cross", pos_side=pos_side,
            )
        else:
            result = await self.okx.place_order(
                inst_id=self.trading_pair, side=side, sz=size,
                td_mode="cross",
            )

        ok = result.get("code") == "0"
        err_msg = ""
        if not ok:
            err_detail = (result.get("data") or [{}])[0]
            err_msg = err_detail.get("sMsg", result.get("msg", "未知错误"))

        trade_record = {
            "timestamp": datetime.now().isoformat(),
            "pair": self.trading_pair,
            "side": side,
            "size": size,
            "signal": analysis.get("signal", "unknown"),
            "confidence": analysis.get("confidence", 0),
            "result": result,
            "success": ok,
            "error_msg": err_msg,
            "reasoning_summary": (analysis.get("reasoning") or "")[:200],
        }
        self.trade_history.append(trade_record)
        return trade_record

    def _should_trade(self, analysis: dict, positions: list[dict]) -> bool:
        """风控判断：是否应该执行本次交易。"""
        signal = analysis.get("signal", "hold")
        confidence = analysis.get("confidence", 0)

        if signal == "hold":
            return False

        if confidence < 65:
            return False

        # 检查是否已有同方向持仓（避免重复加仓）
        for pos in positions:
            if signal == "buy" and pos["side"] == "long" and pos["size"] > 0:
                return False
            if signal == "sell" and pos["side"] == "short" and pos["size"] > 0:
                return False

        # 连续同方向信号不超过3次才执行
        if signal == self.last_signal:
            self.consecutive_same_signal += 1
        else:
            self.consecutive_same_signal = 0
        self.last_signal = signal

        if self.consecutive_same_signal > 3:
            return False

        return True

    async def run_cycle(self) -> dict:
        now = datetime.now().isoformat()
        cycle = {"timestamp": now, "status": "fetching_data"}
        await self._emit({"type": "cycle_start", "data": cycle})

        # 1. 获取行情
        try:
            market_data = await self.get_market_data()
            ticker = market_data["ticker"]
            cycle["market_data"] = {
                "price": ticker.get("last", "N/A"),
                "high24h": ticker.get("high24h", "N/A"),
                "low24h": ticker.get("low24h", "N/A"),
                "vol24h": ticker.get("vol24h", "N/A"),
                "open24h": ticker.get("open24h", "N/A"),
            }
            positions_raw = market_data.get("positions", [])
            cycle["positions"] = positions_raw
            parsed_positions = self._parse_positions(positions_raw)
            cycle["status"] = "analyzing"
            await self._emit({"type": "market_data", "data": cycle})
        except Exception as e:
            cycle["status"] = "error"
            cycle["error"] = f"获取市场数据失败: {e}"
            await self._emit({"type": "error", "data": cycle})
            return cycle

        # 2. AI 流式分析
        try:
            stream_text = ""
            analysis = None
            async for token in self.ai.analyze_market_stream(market_data):
                if isinstance(token, dict) and "__final__" in token:
                    analysis = token["__final__"]
                else:
                    stream_text += token
                    await self._emit({
                        "type": "ai_stream",
                        "data": {"token": token, "full_text": stream_text},
                    })

            if analysis is None:
                analysis = self.ai._parse_response(stream_text)

            cycle["analysis"] = analysis
            cycle["status"] = "analyzed"
            await self._emit({"type": "analysis_done", "data": cycle})

            self.analysis_history.append({
                "timestamp": now,
                "price": cycle["market_data"]["price"],
                "analysis": analysis,
            })
        except Exception as e:
            cycle["status"] = "error"
            cycle["error"] = f"AI分析失败: {e}"
            await self._emit({"type": "error", "data": cycle})
            return cycle

        # 3. 风控 + 执行
        should = self._should_trade(analysis, parsed_positions)

        if should:
            try:
                trade = await self.execute_trade(
                    analysis.get("suggested_action", {}), analysis
                )
                cycle["trade"] = trade
                if trade and trade.get("success"):
                    cycle["status"] = "traded"
                    await self._emit({"type": "trade_executed", "data": cycle})
                else:
                    cycle["status"] = "trade_error"
                    cycle["error"] = f"下单失败: {trade.get('error_msg', '') if trade else '无结果'}"
                    await self._emit({"type": "error", "data": cycle})
            except Exception as e:
                cycle["status"] = "trade_error"
                cycle["error"] = f"交易执行异常: {e}"
                await self._emit({"type": "error", "data": cycle})
        else:
            reason = "观望"
            sig = analysis.get("signal", "hold")
            conf = analysis.get("confidence", 0)
            if sig == "hold":
                reason = "AI建议观望"
            elif conf < 65:
                reason = f"置信度不足({conf}%<65%)"
            elif any(p["size"] > 0 for p in parsed_positions):
                reason = "已有同方向持仓"
            elif self.consecutive_same_signal > 3:
                reason = "连续同方向信号过多"
            cycle["status"] = "hold"
            cycle["hold_reason"] = reason
            await self._emit({"type": "hold", "data": cycle})

        return cycle

    async def start(self):
        self.running = True
        await self.initialize()
        while self.running:
            try:
                await self.run_cycle()
            except Exception as e:
                await self._emit({"type": "error", "data": {"error": str(e)}})
            await asyncio.sleep(self.interval)

    def stop(self):
        self.running = False
