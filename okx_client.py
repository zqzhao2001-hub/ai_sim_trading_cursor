import hmac
import hashlib
import base64
import json
from datetime import datetime, timezone

import httpx

from config import OKX_API_KEY, OKX_SECRET_KEY, OKX_PASSPHRASE, OKX_BASE_URL, OKX_SIMULATED


class OKXClient:
    def __init__(self):
        self.api_key = OKX_API_KEY
        self.secret_key = OKX_SECRET_KEY
        self.passphrase = OKX_PASSPHRASE
        self.base_url = OKX_BASE_URL
        self.simulated = OKX_SIMULATED

    def _get_timestamp(self):
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + \
               f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z"

    def _sign(self, timestamp, method, request_path, body=""):
        message = timestamp + method.upper() + request_path + body
        mac = hmac.new(
            self.secret_key.encode("utf-8"),
            message.encode("utf-8"),
            hashlib.sha256,
        )
        return base64.b64encode(mac.digest()).decode("utf-8")

    def _get_headers(self, method, request_path, body=""):
        timestamp = self._get_timestamp()
        sign = self._sign(timestamp, method, request_path, body)
        headers = {
            "OK-ACCESS-KEY": self.api_key,
            "OK-ACCESS-SIGN": sign,
            "OK-ACCESS-TIMESTAMP": timestamp,
            "OK-ACCESS-PASSPHRASE": self.passphrase,
            "Content-Type": "application/json",
        }
        if self.simulated:
            headers["x-simulated-trading"] = "1"
        return headers

    async def _request(self, method, path, params=None, body=None):
        url = self.base_url + path
        body_str = json.dumps(body) if body else ""
        sign_path = path

        if method == "GET" and params:
            query = "&".join(f"{k}={v}" for k, v in params.items())
            sign_path = f"{path}?{query}"
            url = f"{url}?{query}"

        headers = self._get_headers(
            method, sign_path, body_str if method == "POST" else ""
        )

        async with httpx.AsyncClient(timeout=30) as client:
            if method == "GET":
                resp = await client.get(url, headers=headers)
            else:
                resp = await client.post(url, headers=headers, content=body_str)
            return resp.json()

    # ---- 行情接口（无需鉴权但统一带上） ----

    async def get_ticker(self, inst_id):
        return await self._request("GET", "/api/v5/market/ticker", {"instId": inst_id})

    async def get_klines(self, inst_id, bar="1H", limit="50"):
        return await self._request(
            "GET", "/api/v5/market/candles",
            {"instId": inst_id, "bar": bar, "limit": limit},
        )

    async def get_orderbook(self, inst_id, sz="5"):
        return await self._request(
            "GET", "/api/v5/market/books", {"instId": inst_id, "sz": sz}
        )

    # ---- 账户接口 ----

    async def get_balance(self):
        return await self._request("GET", "/api/v5/account/balance")

    async def get_positions(self, inst_id=None):
        params = {}
        if inst_id:
            params["instId"] = inst_id
        return await self._request("GET", "/api/v5/account/positions", params or None)

    # ---- 交易接口 ----

    async def place_order(self, inst_id, side, sz, ord_type="market",
                          td_mode="cross", pos_side=None):
        body = {
            "instId": inst_id,
            "tdMode": td_mode,
            "side": side,
            "ordType": ord_type,
            "sz": str(sz),
        }
        if pos_side:
            body["posSide"] = pos_side
        return await self._request("POST", "/api/v5/trade/order", body=body)

    async def close_position(self, inst_id, td_mode="cross", pos_side=None):
        body = {
            "instId": inst_id,
            "mgnMode": td_mode,
        }
        if pos_side:
            body["posSide"] = pos_side
        return await self._request("POST", "/api/v5/trade/close-position", body=body)

    async def get_order_history(self, inst_type="SWAP", limit="20"):
        return await self._request(
            "GET", "/api/v5/trade/orders-history-archive",
            {"instType": inst_type, "limit": limit},
        )

    async def set_leverage(self, inst_id, lever, mgn_mode="cross", pos_side=None):
        body = {
            "instId": inst_id,
            "lever": str(lever),
            "mgnMode": mgn_mode,
        }
        if pos_side:
            body["posSide"] = pos_side
        return await self._request("POST", "/api/v5/account/set-leverage", body=body)

    async def set_position_mode(self, pos_mode="net_mode"):
        """pos_mode: net_mode / long_short_mode"""
        body = {"posMode": pos_mode}
        return await self._request("POST", "/api/v5/account/set-position-mode", body=body)

    async def set_account_level(self, acct_lv="2"):
        """acct_lv: 1=简单 2=单币种保证金 3=跨币种保证金 4=组合保证金"""
        body = {"acctLv": str(acct_lv)}
        return await self._request("POST", "/api/v5/account/set-account-level", body=body)

    async def get_account_config(self):
        return await self._request("GET", "/api/v5/account/config")
