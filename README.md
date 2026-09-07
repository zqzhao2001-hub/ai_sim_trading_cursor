# AI 模拟交易系统

基于 OKX 模拟盘 + DeepSeek 大模型的自动合约交易系统。

## 功能

- **AI 市场分析**：DeepSeek 大模型实时分析 BTC-USDT 永续合约行情（K线、盘口、持仓）
- **自动交易执行**：根据 AI 分析信号和置信度自动下单
- **实时前端展示**：WebSocket 推送，流式展示 AI 推理过程
- **交易记录追踪**：完整的交易历史和分析历史

## 快速开始

### 1. 配置 API 密码短语

在 `config.py` 中设置你的 OKX API Passphrase（创建 API Key 时设定的密码短语）：

```python
OKX_PASSPHRASE = "你的密码短语"
```

### 2. 启动

```bash
./start.sh
```

或手动启动：

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### 3. 访问

打开浏览器访问 http://localhost:8000

## 项目结构

```
├── config.py          # 配置文件（API Key、交易参数）
├── okx_client.py      # OKX API 客户端（签名、行情、交易）
├── ai_analyzer.py     # DeepSeek AI 分析模块（流式输出）
├── trader.py          # 自动交易引擎
├── main.py            # FastAPI 后端（REST + WebSocket）
├── frontend/
│   ├── index.html     # 前端页面
│   ├── style.css      # 样式
│   └── app.js         # 前端逻辑
├── requirements.txt   # Python 依赖
└── start.sh           # 一键启动脚本
```

## 交易逻辑

1. 每个周期（默认 5 分钟）自动获取市场数据
2. 将行情数据发送给 DeepSeek 进行技术分析
3. AI 返回交易信号（buy/sell/hold）和置信度
4. 当信号为 buy/sell 且置信度 ≥ 60% 时自动执行交易
5. 全程通过 WebSocket 实时推送到前端展示

## 注意事项

- 本系统连接 OKX **模拟盘**，不涉及真实资金
- 请确保 API Key 已开启模拟盘权限
- 交易对默认为 BTC-USDT-SWAP（永续合约），可在 config.py 修改
