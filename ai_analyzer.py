import json

import httpx

from config import DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL

SYSTEM_PROMPT = """你是一个高胜率的加密货币永续合约交易分析师。你的核心目标是**避免亏损**，只在高确定性机会出手。

## 分析框架（必须逐步完成）

1. **多时间框架趋势判断**：
   - 1H级别趋势方向（根据K线高低点结构）
   - 15m级别趋势方向（短周期动量确认）
   - 两个周期是否共振？不共振则倾向 hold

2. **关键价位识别**：
   - 支撑位（最近2-3个明显低点）
   - 阻力位（最近2-3个明显高点）
   - 当前价相对支撑/阻力的位置

3. **K线形态与量价关系**：
   - 最近3-5根K线的形态（十字星、吞没、锤子等）
   - 成交量是否配合价格变动
   - 突破是否有量能支持

4. **盘口分析**：
   - 买卖压力对比
   - 大单分布

5. **持仓状态考虑**：
   - 如果已有持仓，评估是否应该平仓或加仓
   - 无持仓时才考虑新建仓位

## 交易纪律（严格遵守）

- **顺势交易**：只做大周期趋势方向的单子
- **等待回调**：不追涨追跌，在回调支撑/阻力位附近入场
- **量价确认**：没有成交量支持的突破不参与
- **高胜率优先**：宁可错过，不可做错。不确定就选 hold
- **置信度标准**：只有非常确定时给70+，一般确定给60-70，不确定给60以下（不会触发交易）

## 输出格式

返回严格JSON（不要markdown代码块包裹）：
{
    "market_analysis": "综合市场分析（趋势、形态、量价、关键位）",
    "signal": "buy 或 sell 或 hold",
    "confidence": 0到100的整数,
    "reasoning": "完整的决策推理链（逐步说明为什么选这个信号）",
    "risk_assessment": "风险等级(低/中/高)及说明",
    "suggested_action": {
        "side": "buy 或 sell 或 none",
        "size": "建议合约张数",
        "take_profit": "止盈价格",
        "stop_loss": "止损价格"
    }
}"""


class AIAnalyzer:
    def __init__(self):
        self.api_key = DEEPSEEK_API_KEY
        self.base_url = DEEPSEEK_BASE_URL
        self.model = DEEPSEEK_MODEL

    async def analyze_market(self, market_data: dict) -> dict:
        prompt = self._build_prompt(market_data)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "max_tokens": 2500,
        }

        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{self.base_url}/v1/chat/completions",
                headers=headers,
                json=body,
            )
            result = resp.json()

        content = result["choices"][0]["message"]["content"]
        return self._parse_response(content)

    async def analyze_market_stream(self, market_data: dict):
        """流式调用，逐步返回分析内容。"""
        prompt = self._build_prompt(market_data)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "max_tokens": 2500,
            "stream": True,
        }

        full_content = ""
        async with httpx.AsyncClient(timeout=120) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/v1/chat/completions",
                headers=headers,
                json=body,
            ) as resp:
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line[6:]
                    if data.strip() == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                        delta = chunk["choices"][0].get("delta", {})
                        token = delta.get("content", "")
                        if token:
                            full_content += token
                            yield token
                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue

        yield {"__final__": self._parse_response(full_content)}

    def _parse_response(self, content: str) -> dict:
        try:
            cleaned = content.strip()
            if "```json" in cleaned:
                cleaned = cleaned.split("```json")[1].split("```")[0]
            elif "```" in cleaned:
                cleaned = cleaned.split("```")[1].split("```")[0]
            return json.loads(cleaned.strip())
        except (json.JSONDecodeError, IndexError):
            return {
                "market_analysis": content,
                "signal": "hold",
                "confidence": 0,
                "reasoning": "AI返回格式异常，默认观望",
                "risk_assessment": "未知",
                "suggested_action": {
                    "side": "none",
                    "size": "0",
                    "take_profit": "0",
                    "stop_loss": "0",
                },
            }

    @staticmethod
    def _build_prompt(market_data: dict) -> str:
        ticker = market_data.get("ticker", {})
        klines_1h = market_data.get("klines_1h", market_data.get("klines", []))
        klines_15m = market_data.get("klines_15m", [])
        orderbook = market_data.get("orderbook", {})
        positions = market_data.get("positions", [])

        last = ticker.get("last", "N/A")
        open24h = ticker.get("open24h", "0")
        try:
            change_pct = round((float(last) - float(open24h)) / float(open24h) * 100, 2)
        except (ValueError, ZeroDivisionError):
            change_pct = "N/A"

        lines = [
            "请按照分析框架，逐步分析以下 BTC-USDT 永续合约数据：",
            "",
            "## 当前行情",
            f"- 最新价: {last}",
            f"- 24h开盘: {open24h}",
            f"- 24h最高: {ticker.get('high24h', 'N/A')}",
            f"- 24h最低: {ticker.get('low24h', 'N/A')}",
            f"- 24h成交量(币): {ticker.get('volCcy24h', 'N/A')}",
            f"- 24h成交量(张): {ticker.get('vol24h', 'N/A')}",
            f"- 24h涨跌幅: {change_pct}%",
            "",
            "## 1小时K线（最近25根，从新到旧）",
        ]

        for i, k in enumerate(klines_1h[:25]):
            if len(k) >= 6:
                lines.append(
                    f"  {i + 1}. 时间:{k[0]} 开:{k[1]} 高:{k[2]} 低:{k[3]} 收:{k[4]} 量:{k[5]}"
                )

        lines.append("")
        lines.append("## 15分钟K线（最近20根，从新到旧）")
        for i, k in enumerate(klines_15m[:20]):
            if len(k) >= 6:
                lines.append(
                    f"  {i + 1}. 时间:{k[0]} 开:{k[1]} 高:{k[2]} 低:{k[3]} 收:{k[4]} 量:{k[5]}"
                )

        bids = orderbook.get("bids", [])[:5]
        asks = orderbook.get("asks", [])[:5]
        lines += [
            "",
            "## 盘口（前5档）",
            f"- 买盘: {json.dumps(bids)}",
            f"- 卖盘: {json.dumps(asks)}",
            "",
            "## 当前持仓",
        ]

        if positions:
            for p in positions:
                pos_val = float(p.get("pos", "0"))
                if pos_val != 0:
                    lines.append(
                        f"- 方向:{p.get('posSide', 'net')} 数量:{p.get('pos', '0')} "
                        f"均价:{p.get('avgPx', 'N/A')} 未实现盈亏:{p.get('upl', '0')} "
                        f"杠杆:{p.get('lever', 'N/A')}x"
                    )
        if not positions or all(float(p.get("pos", "0")) == 0 for p in positions):
            lines.append("- 无持仓")

        lines.append("")
        lines.append("注意：请严格遵守交易纪律，不确定时务必选择 hold。止损止盈必须给出具体价格。")
        return "\n".join(lines)
