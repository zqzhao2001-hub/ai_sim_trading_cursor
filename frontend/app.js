/* ===== 全局状态 ===== */
let ws = null;
let isRunning = false;

/* ===== DOM 引用 ===== */
const $ = (id) => document.getElementById(id);

/* ===== WebSocket ===== */
function connectWS() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws`);

  ws.onopen = () => {
    $("ws-status").textContent = "已连接";
    $("ws-status").className = "badge badge-on";
    addLog("WebSocket 连接成功", "success");
  };

  ws.onclose = () => {
    $("ws-status").textContent = "已断开";
    $("ws-status").className = "badge badge-off";
    addLog("WebSocket 断开，3秒后重连…", "warn");
    setTimeout(connectWS, 3000);
  };

  ws.onerror = () => {
    addLog("WebSocket 错误", "error");
  };

  ws.onmessage = (evt) => {
    try {
      const msg = JSON.parse(evt.data);
      handleMessage(msg);
    } catch (e) {
      console.error("WS parse error", e);
    }
  };
}

/* ===== 消息处理 ===== */
function handleMessage(msg) {
  const { type, data } = msg;

  switch (type) {
    case "system":
      addLog(data.msg || "系统消息", "info");
      break;

    case "cycle_start":
      resetAnalysisUI();
      setStep("step-data", "active");
      $("ai-status").textContent = "获取行情中…";
      $("ai-status").className = "ai-status-badge active";
      addLog("开始新的分析周期", "info");
      break;

    case "market_data":
      setStep("step-data", "done");
      setStep("step-ai", "active");
      updateMarketStats(data.market_data);
      updatePositions(data.positions || []);
      $("ai-status").textContent = "AI 分析中…";
      addLog(`当前价格: ${data.market_data?.price || "--"}`, "info");
      showStreamArea();
      break;

    case "ai_stream":
      appendStream(data.token);
      break;

    case "analysis_done":
      setStep("step-ai", "done");
      setStep("step-trade", "active");
      showAnalysisResult(data.analysis);
      $("ai-status").textContent = "分析完成";
      $("ai-status").className = "ai-status-badge done";
      addLog(`信号: ${data.analysis?.signal} | 置信度: ${data.analysis?.confidence}%`, "info");
      refreshHistory();
      break;

    case "trade_executed":
      setStep("step-trade", "done");
      if (data.trade) {
        addTradeRow(data.trade);
        if (data.trade.success) {
          addLog(`交易成功: ${data.trade.side.toUpperCase()} ${data.trade.size} 张`, "success");
        } else {
          addLog(`下单失败: ${data.trade.error_msg || "未知错误"}`, "error");
        }
      }
      refreshHistory();
      break;

    case "hold":
      setStep("step-trade", "done");
      addLog(`未交易: ${data.hold_reason || "AI建议观望"}`, "warn");
      refreshHistory();
      break;

    case "error":
      const errStep = ["step-data", "step-ai", "step-trade"].find(
        (s) => $(s)?.classList.contains("active")
      );
      if (errStep) setStep(errStep, "error");
      addLog(data.error || "未知错误", "error");
      break;

    case "price_update":
      updateMarketStats(data);
      updatePositions(data.positions || []);
      break;

    case "pong":
      break;

    default:
      console.log("Unknown msg type:", type, data);
  }
}

/* ===== UI 操作 ===== */

function resetAnalysisUI() {
  $("progress-bar").style.display = "";
  $("ai-stream-wrap").style.display = "none";
  $("analysis-result").style.display = "none";
  $("ai-empty").style.display = "none";
  $("ai-stream").textContent = "";
  ["step-data", "step-ai", "step-trade"].forEach((s) => {
    $(s).className = "step";
  });
}

function setStep(id, state) {
  const el = $(id);
  if (!el) return;
  el.className = "step " + state;
}

function showStreamArea() {
  $("ai-stream-wrap").style.display = "";
  $("ai-stream").textContent = "";
}

function appendStream(token) {
  const el = $("ai-stream");
  el.textContent += token;
  el.scrollTop = el.scrollHeight;
}

function showAnalysisResult(analysis) {
  if (!analysis) return;
  $("analysis-result").style.display = "";

  const signal = (analysis.signal || "hold").toLowerCase();
  const sigEl = $("res-signal");
  sigEl.textContent = { buy: "做多 BUY", sell: "做空 SELL", hold: "观望 HOLD" }[signal] || signal;
  sigEl.className = "signal-badge " + signal;

  const conf = analysis.confidence || 0;
  $("res-confidence").textContent = conf + "%";
  $("res-confidence-bar").style.width = conf + "%";
  $("res-confidence-bar").style.background =
    conf >= 70 ? "var(--green)" : conf >= 40 ? "var(--amber)" : "var(--red)";

  $("res-market").textContent = analysis.market_analysis || "--";
  $("res-reasoning").textContent = analysis.reasoning || "--";
  $("res-risk").textContent = analysis.risk_assessment || "--";

  const action = analysis.suggested_action || {};
  $("res-action").innerHTML = [
    { label: "方向", val: action.side || "none" },
    { label: "数量", val: action.size || "0" },
    { label: "止盈", val: action.take_profit || "--" },
    { label: "止损", val: action.stop_loss || "--" },
  ]
    .map(
      (a) =>
        `<div class="action-item"><span class="label">${a.label}</span><span class="val">${a.val}</span></div>`
    )
    .join("");

  $("stat-analysis-count").textContent =
    parseInt($("stat-analysis-count").textContent || "0") + 1;
}

let lastPrice = null;

function updateMarketStats(md) {
  if (!md) return;
  const priceEl = $("stat-price");
  const newPrice = parseFloat(md.price);

  priceEl.textContent = formatPrice(md.price);

  if (lastPrice !== null && !isNaN(newPrice) && newPrice !== lastPrice) {
    priceEl.style.color = newPrice > lastPrice ? "var(--green)" : "var(--red)";
    priceEl.classList.add("flash");
    setTimeout(() => {
      priceEl.style.color = "";
      priceEl.classList.remove("flash");
    }, 600);
  }
  if (!isNaN(newPrice)) lastPrice = newPrice;

  $("stat-high").textContent = formatPrice(md.high24h);
  $("stat-low").textContent = formatPrice(md.low24h);
  $("stat-vol").textContent = formatVol(md.vol24h);

  if (md.price && md.open24h) {
    const pct = (((md.price - md.open24h) / md.open24h) * 100).toFixed(2);
    const chEl = $("stat-change");
    chEl.textContent = (pct >= 0 ? "+" : "") + pct + "%";
    chEl.className = "stat-change " + (pct >= 0 ? "up" : "down");
  }
}

function updatePositions(positions) {
  if (!positions || positions.length === 0) {
    $("stat-pos").textContent = "无";
    return;
  }
  const p = positions[0];
  const side = p.posSide === "long" ? "多" : p.posSide === "short" ? "空" : "净";
  const upl = parseFloat(p.upl || 0).toFixed(2);
  $("stat-pos").innerHTML =
    `<span style="color:${parseFloat(p.pos) > 0 ? "var(--green)" : "var(--red)"}">${side} ${p.pos}张</span>` +
    ` <span style="font-size:.8rem;color:${parseFloat(upl) >= 0 ? "var(--green)" : "var(--red)"}">(${upl})</span>`;
}

function addTradeRow(trade) {
  const tbody = $("trade-tbody");
  const empty = tbody.querySelector(".empty-row");
  if (empty) empty.remove();

  const tr = document.createElement("tr");
  tr.style.animation = "fadeIn .4s ease";

  const time = new Date(trade.timestamp).toLocaleTimeString("zh-CN");
  const sideClass = trade.side === "buy" ? "side-buy" : "side-sell";
  const sideText = trade.side === "buy" ? "买入/做多" : "卖出/做空";
  const ok = trade.success || trade.result?.code === "0";
  const errMsg = trade.error_msg || trade.result?.data?.[0]?.sMsg || "";

  tr.innerHTML = `
    <td>${time}</td>
    <td class="${sideClass}">${sideText}</td>
    <td>${trade.size}</td>
    <td>${trade.signal}</td>
    <td>${trade.confidence}%</td>
    <td class="${ok ? "status-ok" : "status-fail"}" title="${errMsg}">${ok ? "成功" : "失败"}</td>
  `;
  tbody.insertBefore(tr, tbody.firstChild);

  $("trade-count-badge").textContent =
    parseInt($("trade-count-badge").textContent || "0") + 1;
  $("stat-trade-count").textContent = $("trade-count-badge").textContent;
}

/* ===== 分析历史 ===== */
async function refreshHistory() {
  try {
    const resp = await fetch("/api/history/analysis");
    const json = await resp.json();
    const list = json.data || [];
    const wrap = $("analysis-history");

    if (list.length === 0) {
      wrap.innerHTML = '<div class="empty-state-sm">暂无历史记录</div>';
      return;
    }

    wrap.innerHTML = list
      .slice(0, 20)
      .map((item) => {
        const a = item.analysis || {};
        const signal = (a.signal || "hold").toLowerCase();
        const time = new Date(item.timestamp).toLocaleString("zh-CN");
        const summary = (a.market_analysis || "").slice(0, 120);
        return `
        <div class="hist-card">
          <div class="hist-card-top">
            <span class="hist-card-time">${time} | 价格: ${item.price}</span>
            <span class="hist-card-signal ${signal}">${signal.toUpperCase()} ${a.confidence || 0}%</span>
          </div>
          <div class="hist-card-body">${summary}</div>
        </div>`;
      })
      .join("");
  } catch (e) {
    console.error("refreshHistory error:", e);
  }
}

/* ===== 日志 ===== */
function addLog(msg, level = "info") {
  const area = $("log-area");
  const time = new Date().toLocaleTimeString("zh-CN");
  const div = document.createElement("div");
  div.className = "log-line " + level;
  div.innerHTML = `<span class="time">[${time}]</span><span class="msg">${msg}</span>`;
  area.appendChild(div);
  area.scrollTop = area.scrollHeight;

  if (area.children.length > 200) {
    area.removeChild(area.firstChild);
  }
}

function clearLog() {
  $("log-area").innerHTML = "";
}

/* ===== API 调用 ===== */
async function startTrading() {
  try {
    const resp = await fetch("/api/start", { method: "POST" });
    const json = await resp.json();
    isRunning = true;
    updateButtons();
    addLog("自动交易已启动", "success");
  } catch (e) {
    addLog("启动失败: " + e.message, "error");
  }
}

async function stopTrading() {
  try {
    const resp = await fetch("/api/stop", { method: "POST" });
    const json = await resp.json();
    isRunning = false;
    updateButtons();
    addLog("自动交易已停止", "warn");
  } catch (e) {
    addLog("停止失败: " + e.message, "error");
  }
}

async function runOnce() {
  addLog("手动触发单次分析…", "info");
  $("btn-once").disabled = true;
  try {
    const resp = await fetch("/api/run-once", { method: "POST" });
    const json = await resp.json();
  } catch (e) {
    addLog("单次分析失败: " + e.message, "error");
  } finally {
    $("btn-once").disabled = false;
  }
}

function updateButtons() {
  $("btn-start").disabled = isRunning;
  $("btn-stop").disabled = !isRunning;
  $("trading-status").textContent = isRunning ? "运行中" : "已停止";
  $("trading-status").style.color = isRunning ? "var(--green)" : "var(--text3)";
}

/* ===== 工具函数 ===== */
function formatPrice(v) {
  const n = parseFloat(v);
  return isNaN(n) ? "--" : n.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

function formatVol(v) {
  const n = parseFloat(v);
  if (isNaN(n)) return "--";
  if (n >= 1e6) return (n / 1e6).toFixed(2) + "M";
  if (n >= 1e3) return (n / 1e3).toFixed(1) + "K";
  return n.toFixed(0);
}

/* ===== 初始化 ===== */
async function init() {
  connectWS();

  try {
    const resp = await fetch("/api/status");
    const json = await resp.json();
    isRunning = json.running;
    updateButtons();
    $("stat-analysis-count").textContent = json.analysis_count || 0;
    $("stat-trade-count").textContent = json.trade_count || 0;
    $("trade-count-badge").textContent = json.trade_count || 0;
  } catch (e) {
    addLog("获取系统状态失败", "error");
  }

  refreshHistory();

  setInterval(() => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send("ping");
    }
  }, 30000);
}

init();
