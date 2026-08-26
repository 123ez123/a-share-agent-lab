"""FastAPI HTTP and WebSocket server for A-Share Agent Lab."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from ashare_agent.agents.flow import (
    MemoryReviewAgent, RiskReviewerAgent, TechnicalAnalystAgent, TraderAgent
)
from ashare_agent.agents.llm import LLMProvider, create_llm_provider
from ashare_agent.brokers.broker import PaperBrokerAdapter
from ashare_agent.datafeeds.provider import (
    BaostockProvider, DataIntegrityError, LocalSqliteStore, MockDataProvider,
    MARKET_DB, validate_bars,
)
from ashare_agent.events.bus import EventBus
from ashare_agent.replay.engine import ReplayEngine, ReplayEpisode
from ashare_agent.risk.gate import DeterministicRiskGate
from ashare_agent.schemas.models import (
    Account, ActionType, AgentState, DataSource, Order, OrderType, Position, Trade,
    TradeIntent, PRODUCTION_SOURCES,
)
from ashare_agent.storage.repository import TrainingRepository
from ashare_agent.strategy.manager import StrategyVersionManager

app = FastAPI(title="A-Share Agent Lab Trading Core API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global runtime services
store = LocalSqliteStore(MARKET_DB)          # 正式行情库（不含 Mock）
mock_data_provider = MockDataProvider(seed=42)
baostock_provider = BaostockProvider()
demo_store = LocalSqliteStore("data/demo_mock.db")  # 演示库，与正式库隔离

replay_engine = ReplayEngine(store, baostock_provider)  # 训练只从正式库读取
risk_gate = DeterministicRiskGate()
broker = PaperBrokerAdapter(risk_gate=risk_gate)
strategy_manager = StrategyVersionManager()
event_bus = EventBus()
repo = TrainingRepository()  # 训练样本持久化仓库

llm_provider: LLMProvider = create_llm_provider()  # 按 LLM_PROVIDER 环境变量选择
tech_agent = TechnicalAnalystAgent(llm_provider)
trader_agent = TraderAgent(llm_provider)
risk_agent = RiskReviewerAgent(llm_provider)
memory_agent = MemoryReviewAgent(llm_provider)

# 裸K价格行为 Agent（确定性，不用均线作为核心）
from ashare_agent.price_action.agent import PriceActionAgent
price_action_agent = PriceActionAgent()

current_episode: Optional[ReplayEpisode] = None
autoplay_task: Optional[asyncio.Task] = None


# Request schemas
class DownloadDataReq(BaseModel):
    symbols: List[str]
    start_date: str = "2020-01-01"
    end_date: str = "2023-12-31"
    use_baostock: bool = False


class StartReplayReq(BaseModel):
    symbol: Optional[str] = None
    seed: Optional[int] = None
    max_steps: int = 60
    dataset_split: str = "train"


class HumanDecisionReq(BaseModel):
    action: ActionType
    position_pct: float = 0.30
    reason: str = "用户手动判断"
    limit_price: Optional[float] = None
    # 价格行为决策详情（用户盲测训练）
    setup: Optional[str] = None
    support_zone: Optional[Dict[str, Any]] = None
    resistance_zone: Optional[Dict[str, Any]] = None
    invalidation_price: Optional[float] = None
    entry_price: Optional[float] = None
    stop_price: Optional[float] = None
    target_price: Optional[float] = None
    confidence: int = 50
    notes: Optional[str] = None
    drawings: Optional[List[Dict[str, Any]]] = None


class CandidateStrategyReq(BaseModel):
    name: str
    description: str
    rules: Dict[str, Any]


@app.on_event("startup")
async def startup_event():
    # 不得无条件生成或覆盖行情。
    # 正式库只读；演示数据仅写入 demo_mock.db，且只在显式演示模式下进行。
    # 复权未来泄漏修复前，已有验证结果标记为失效，禁止用于「迭代有效」结论。
    strategy_manager.invalidate_validations()
    # 初始化裸K价格行为交易系统 V0.1 为训练用 active，DEMO_BASELINE 降级
    strategy_manager.init_price_action_v0_1()
    pass


async def _emit_and_persist(
    episode_id: str,
    agent: str,
    state: AgentState,
    message: str,
    rule_ids: Optional[List[str]] = None,
    strategy_version: str = "V1.0",
    severity: str = "info",
    metrics: Optional[Dict[str, Any]] = None,
):
    """发出事件并持久化到 training_events 表。"""
    evt = await event_bus.emit(
        episode_id=episode_id, agent=agent, state=state, message=message,
        rule_ids=rule_ids or [], strategy_version=strategy_version,
        metrics=metrics or {}, severity=severity,
    )
    repo.save_event({
        "event_id": evt.event_id, "sequence": evt.sequence, "timestamp": evt.timestamp,
        "episode_id": evt.episode_id, "agent": evt.agent, "state": evt.state.value,
        "message": evt.message, "rule_ids": evt.rule_ids,
        "strategy_version": evt.strategy_version, "severity": evt.severity,
    })
    return evt


async def _price_action_decision(episode, active_strat, cur_pos, visible):
    """裸K价格行为决策流程：结构→关键位→信号→成交量→空间→风险→入场。"""
    # 用复权价 bars 做价格行为分析（跨时间比较避免除权跳变）
    pa_bars = episode.adjusted_bars

    await _emit_and_persist(
        episode_id=episode.episode_id,
        agent="technical",
        state=AgentState.TECHNICAL_ANALYSIS,
        message="读取K线 → 分析市场结构 → 构建关键位 → 检查价格行为",
        rule_ids=["PA00", "PA01"],
        strategy_version=active_strat.version_tag,
    )

    # 将 broker 的 Position 转换为价格行为的 PositionContext（持仓状态机）
    from ashare_agent.price_action.models import PositionContext
    if cur_pos and cur_pos.total_volume > 0:
        pa_state = "LONG_T1_LOCKED" if cur_pos.available_volume == 0 else "LONG_AVAILABLE"
    else:
        pa_state = "FLAT"
    pa_pos = PositionContext(
        state=pa_state,
        quantity=cur_pos.total_volume if cur_pos else 0,
        available_quantity=cur_pos.available_volume if cur_pos else 0,
        average_cost=cur_pos.avg_price if cur_pos and cur_pos.avg_price > 0 else None,
    )
    analysis = price_action_agent.analyze(pa_bars, pa_pos)

    await _emit_and_persist(
        episode_id=episode.episode_id,
        agent="trader",
        state=AgentState.GENERATING_INTENT,
        message=f"结构={analysis.market_structure.type} 信号={analysis.signal.type} 位置有效={analysis.signal.location_valid} 量能={analysis.volume_confirmation.status} 盈亏比={analysis.reward_risk_ratio}",
        rule_ids=analysis.method_rule_ids,
        strategy_version=active_strat.version_tag,
    )

    # 转换为 TradeIntent（BUY 需要 reason 和 rule_ids）
    action_map = {"BUY": ActionType.BUY, "SELL": ActionType.SELL, "HOLD": ActionType.HOLD, "WATCH": ActionType.WAIT}
    action = action_map.get(analysis.action, ActionType.WAIT)

    intent = TradeIntent(
        action=action,
        symbol="MASKED",
        position_pct=analysis.position_pct if action == ActionType.BUY else (1.0 if action == ActionType.SELL else 0.0),
        order_type=OrderType.MARKET,
        reason=analysis.reasons or ["WATCH 观望"],
        method_rule_ids=analysis.method_rule_ids or ["PA05"],
        confidence=analysis.confidence,
    )

    # 严格 Schema 校验
    try:
        TradeIntent.model_validate(intent.model_dump())
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"价格行为 Agent 生成的 TradeIntent 非法: {e}")

    # 撮合（下一根K线原始价）
    cur_raw = episode.current_raw_bar()
    next_raw = episode.peek_next_raw_bar()
    order, risk_res = broker.submit_intent(
        intent=intent, current_bar=cur_raw, next_bar=next_raw,
        step_index=episode.step_index, episode_id=episode.episode_id,
    )

    repo.save_decision({
        "episode_id": episode.episode_id,
        "bar_time": cur_raw.dt,
        "actor": "agent",
        "action": action.value,
        "position_pct": analysis.position_pct,
        "order_type": "MARKET",
        "confidence": analysis.confidence,
        "reasons": analysis.reasons,
        "rule_ids": analysis.method_rule_ids,
        "strategy_version": active_strat.version_tag,
        "model_name": "price-action-deterministic",
        "risk_passed": risk_res.passed,
        "risk_reason": risk_res.reason,
    })

    if not risk_res.passed:
        await _emit_and_persist(
            episode_id=episode.episode_id, agent="risk-gate", state=AgentState.RISK_REJECTED,
            message=f"硬风控否决: {risk_res.reason}", rule_ids=risk_res.rule_ids,
            strategy_version=active_strat.version_tag, severity="error",
        )
    else:
        state = AgentState.ORDER_FILLED if order and order.status.value == "FILLED" else AgentState.POSITION_MONITORING
        await _emit_and_persist(
            episode_id=episode.episode_id, agent="trader", state=state,
            message=f"价格行为决策已执行: {action.value}",
            rule_ids=analysis.method_rule_ids, strategy_version=active_strat.version_tag,
        )

    return {
        "intent": intent,
        "price_action_analysis": analysis.model_dump(),
        "risk_decision": risk_res,
        "order": order,
        "account": broker.get_account(),
        "positions": broker.get_positions(),
    }


async def _settle_episode(episode: ReplayEpisode):
    """结算训练局：更新账户/持仓指标，调用 MemoryReviewAgent，持久化复盘。"""
    active_strat = strategy_manager.get_active_strategy()
    rev = episode.reveal()
    account = broker.get_account()

    # 更新 episode 结算字段
    repo.finish_episode(
        episode_id=episode.episode_id,
        final_equity=account.total_equity,
        max_drawdown=account.max_drawdown,
        end_time=datetime.now().isoformat(),
    )

    await _emit_and_persist(
        episode_id=episode.episode_id, agent="system", state=AgentState.REFLECTING,
        message=f"本轮盲测结束！真实标的揭晓：{rev['symbol_name']} ({rev['symbol']})，区间：{rev['start_date']} 至 {rev['current_date']}",
        strategy_version=active_strat.version_tag, severity="success",
    )

    # 汇总本局决策（来自持久化仓库）
    decisions = repo.list_decisions(episode.episode_id)
    trades = [t.model_dump() for t in broker.get_trades()]
    positions = {k: v.model_dump() for k, v in broker.get_positions().items()}

    review_payload = {
        "episode_id": episode.episode_id,
        "summary": f"账户结算完成，最终权益 {account.total_equity:.2f}，收益 {account.pnl_ratio:.2f}%",
        "decisions": decisions,
        "trades": trades,
        "positions": positions,
        "final_equity": account.total_equity,
        "pnl_ratio": account.pnl_ratio,
        "max_drawdown": account.max_drawdown,
        "current_strategy": active_strat.version_tag,
    }

    try:
        review = await memory_agent.review_episode(review_payload, [], active_strat.rules)
        review_data = {
            "episode_id": episode.episode_id,
            "summary": review.get("review_summary", review.get("summary", "")),
            "good_decisions": review.get("good_decisions", []),
            "bad_decisions": review.get("bad_decisions", []),
            "missed_opportunities": review.get("missed_opportunities", []),
            "rule_violations": review.get("rule_violations", []),
            "error_categories": review.get("error_categories", review.get("key_mistakes", [])),
            "candidate_changes": review.get("candidate_changes", review.get("proposed_rule_changes", [])),
            "confidence": review.get("confidence", 0.5),
        }
        repo.save_review(review_data)

        # 若复盘提出候选建议，生成 candidate（不自动激活）
        candidate_changes = review_data["candidate_changes"]
        if candidate_changes:
            new_rules = {k: dict(v) if isinstance(v, dict) else v for k, v in active_strat.rules.items()}
            cand = strategy_manager.create_candidate(
                name=f"复盘候选_{episode.episode_id[:6]}",
                description="由 MemoryReviewAgent 基于本局复盘生成（未验证，需人工确认）",
                rules=new_rules,
                parent_version_tag=active_strat.version_tag,
            )
            await _emit_and_persist(
                episode_id=episode.episode_id, agent="memory-reviewer",
                state=AgentState.PROPOSING_ITERATION,
                message=f"复盘生成候选版本 {cand.version_tag}（未验证，等待用户批准）",
                strategy_version=cand.version_tag,
            )
    except Exception as e:  # noqa: BLE001
        await _emit_and_persist(
            episode_id=episode.episode_id, agent="memory-reviewer", state=AgentState.ERROR,
            message=f"复盘失败，已记录（不伪造复盘结果）: {e}", severity="error",
        )

    return rev


# WebSocket Endpoints
@app.websocket("/ws/training-events")
@app.websocket("/ws/market-events")
@app.websocket("/ws/agent-state")
@app.websocket("/ws/logs")
async def websocket_endpoint(websocket: WebSocket):
    await event_bus.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        event_bus.disconnect(websocket)


# REST Endpoints
@app.post("/api/data/download")
async def download_data(req: DownloadDataReq):
    """下载行情并写入对应库。demo 模式写入 demo_mock.db，正式模式写 market.db 且校验。"""
    if req.use_baostock:
        provider = baostock_provider
        target_store = store
    else:
        provider = mock_data_provider
        target_store = demo_store

    total_saved = 0
    total_violations = 0
    for sym in req.symbols:
        bars = provider.download_bars(sym, req.start_date, req.end_date)
        if bars:
            if not req.use_baostock:
                target_store.save_instruments(provider.list_instruments())
            saved, violations = target_store.save_bars(bars, validate=True)
            total_saved += saved
            total_violations += len(violations)

    if total_violations > 0 and req.use_baostock:
        risk_gate.trigger_data_integrity_lock()
        await _emit_and_persist(
            episode_id="", agent="datafeed", state=AgentState.ERROR,
            message=f"数据完整性校验失败：{total_violations} 根异常K线被拒绝，已锁定交易",
            severity="error",
        )

    return {
        "status": "success",
        "bars_saved": total_saved,
        "violations_rejected": total_violations,
        "target_db": "market.db" if req.use_baostock else "demo_mock.db",
    }


@app.get("/api/data/status")
async def get_data_status():
    symbols = store.list_saved_symbols(sources=PRODUCTION_SOURCES)
    insts = store.get_instruments()
    corrupt = store.corrupt_stats()
    return {
        "saved_symbols_count": len(symbols),
        "saved_symbols": symbols,
        "instruments": insts,
        "corrupt_bars": corrupt.get("corrupt_bars", 0),
        "data_integrity_locked": risk_gate.is_data_integrity_locked,
        "has_market_data": len(symbols) > 0,
    }


@app.post("/api/replay/start")
async def start_replay(req: StartReplayReq):
    global current_episode

    # 数据完整性锁定 / 无正式数据时拒绝开始
    if risk_gate.is_data_integrity_locked:
        raise HTTPException(status_code=409, detail="数据完整性锁定，行情异常，禁止开始训练")
    if not store.list_saved_symbols(sources=PRODUCTION_SOURCES):
        raise HTTPException(status_code=409, detail="尚未下载正式行情数据，禁止开始训练")

    current_episode = replay_engine.create_episode(
        symbol=req.symbol,
        seed=req.seed,
        max_steps=req.max_steps,
        dataset_split=req.dataset_split,
    )

    # Reset broker account for fresh episode
    broker.account = Account(initial_cash=100000.0, cash=100000.0, total_equity=100000.0, max_equity=100000.0)
    broker.positions.clear()
    broker.orders.clear()
    broker.trades.clear()
    risk_gate.reset_episode_state(current_episode.episode_id)

    active_strat = strategy_manager.get_active_strategy()

    # 持久化 episode
    repo.create_episode({
        "episode_id": current_episode.episode_id,
        "random_seed": req.seed,
        "masked_symbol": "MASKED",
        "real_symbol": current_episode.symbol,
        "real_symbol_name": current_episode.symbol_name,
        "start_time": datetime.now().isoformat(),
        "dataset_split": req.dataset_split,
        "data_version": "1",
        "strategy_version": active_strat.version_tag,
        "initial_cash": 100000.0,
        "status": "ACTIVE",
        "created_at": datetime.now().isoformat(),
    })

    await _emit_and_persist(
        episode_id=current_episode.episode_id,
        agent="system",
        state=AgentState.REPLAYING,
        message=f"盲测训练局已启动，历史K线预热完毕 ({current_episode.warmup_len}根)，真实标的与时间已脱敏隐藏",
        strategy_version=active_strat.version_tag,
    )

    return {
        "episode_id": current_episode.episode_id,
        "step_index": current_episode.step_index,
        "warmup_len": current_episode.warmup_len,
        "max_steps": current_episode.max_steps,
        "visible_bars": current_episode.current_visible_bars(),
        "is_finished": current_episode.is_finished,
    }


@app.get("/api/replay/current")
async def get_current_replay():
    if not current_episode:
        return {"active": False}
    return {
        "active": True,
        "episode_id": current_episode.episode_id,
        "step_index": current_episode.step_index,
        "visible_bars": current_episode.current_visible_bars(),
        "is_finished": current_episode.is_finished,
    }


@app.post("/api/replay/step")
async def step_replay(steps: int = 1):
    global current_episode
    if not current_episode:
        raise HTTPException(status_code=400, detail="No active replay episode.")

    new_bars = []
    finished = False
    for _ in range(steps):
        # T+1 daily settlement at step boundary
        broker.settle_t_plus_1()

        m_bar, is_fin = current_episode.step()
        if m_bar:
            new_bars.append(m_bar)
            broker.update_market_price(current_episode.symbol, current_episode.current_raw_bar())
        if is_fin:
            finished = True
            break

    if finished:
        await _settle_episode(current_episode)

    return {
        "step_index": current_episode.step_index,
        "is_finished": current_episode.is_finished,
        "new_bars": new_bars,
        "all_visible_bars": current_episode.current_visible_bars(),
        "revealed": current_episode.reveal() if current_episode.is_finished else None,
    }


@app.post("/api/replay/end")
async def end_replay():
    global current_episode
    if not current_episode:
        raise HTTPException(status_code=400, detail="No active replay episode.")

    current_episode.is_finished = True
    await _settle_episode(current_episode)
    return {"revealed": current_episode.reveal()}


@app.post("/api/decisions/human")
async def submit_human_decision(req: HumanDecisionReq):
    global current_episode
    if not current_episode:
        raise HTTPException(status_code=400, detail="No active episode.")

    cur_raw = current_episode.current_raw_bar()
    next_raw = current_episode.peek_next_raw_bar()
    active_strat = strategy_manager.get_active_strategy()

    # 严格 Schema 校验：TradeIntent 的 model_validator 会拒绝非法字段（返回 422）
    # 人工指令未提供限价时按市价单处理（下一根开盘价撮合）
    order_type = OrderType.LIMIT if req.limit_price else OrderType.MARKET
    try:
        intent = TradeIntent(
            action=req.action,
            symbol="MASKED",
            position_pct=req.position_pct,
            order_type=order_type,
            reason=[req.reason],
            method_rule_ids=["MANUAL"],
            limit_price=req.limit_price if req.limit_price else None,
        )
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"TradeIntent 校验失败: {e}")

    order, risk_res = broker.submit_intent(
        intent=intent,
        current_bar=cur_raw,
        next_bar=next_raw,
        step_index=current_episode.step_index,
        episode_id=current_episode.episode_id,
    )

    # 持久化决策（幂等），details 保存用户价格行为决策详情
    details = {
        "setup": req.setup,
        "support_zone": req.support_zone,
        "resistance_zone": req.resistance_zone,
        "invalidation_price": req.invalidation_price,
        "entry_price": req.entry_price,
        "stop_price": req.stop_price,
        "target_price": req.target_price,
        "notes": req.notes,
        "drawings": req.drawings,
        "visible_last_bar": cur_raw.dt,  # 用户提交时实际可见的最后一根K线
    }
    repo.save_decision({
        "episode_id": current_episode.episode_id,
        "bar_time": cur_raw.dt,
        "actor": "human",
        "action": req.action.value,
        "position_pct": req.position_pct,
        "order_type": intent.order_type.value,
        "limit_price": intent.limit_price,
        "confidence": req.confidence,
        "reasons": [req.reason],
        "rule_ids": ["MANUAL"],
        "strategy_version": active_strat.version_tag,
        "risk_passed": risk_res.passed,
        "risk_reason": risk_res.reason,
        "details": details,
    })

    # 用户提交后才返回 Agent 同时点判断（避免影响用户首次判断）
    agent_judgment = None
    if active_strat.name.startswith("PRICE_ACTION"):
        from ashare_agent.price_action.models import PositionContext
        pa_bars = current_episode.adjusted_bars
        pa_pos = PositionContext(state="FLAT")
        pa = price_action_agent.analyze(pa_bars, pa_pos)
        agent_judgment = {
            "action": pa.action,
            "market_structure": pa.market_structure.type,
            "signal": pa.signal.type,
            "primary_setup": pa.primary_setup,
            "support_zones": [{"lower": z.lower, "upper": z.upper} for z in pa.support_zones[:3]],
            "resistance_zones": [{"lower": z.lower, "upper": z.upper} for z in pa.resistance_zones[:3]],
            "stop_plan": pa.stop_plan,
            "target_plan": pa.target_plan,
            "reward_risk_ratio": pa.reward_risk_ratio,
            "method_rule_ids": pa.method_rule_ids,
            "reasons": pa.reasons,
        }

    if not risk_res.passed:
        await _emit_and_persist(
            episode_id=current_episode.episode_id,
            agent="risk-gate",
            state=AgentState.RISK_REJECTED,
            message=f"人工指令被硬风控拦截: {risk_res.reason}",
            rule_ids=risk_res.rule_ids,
            strategy_version=active_strat.version_tag,
            severity="warning"
        )
    else:
        state = AgentState.ORDER_FILLED if order and order.status.value == "FILLED" else AgentState.POSITION_MONITORING
        await _emit_and_persist(
            episode_id=current_episode.episode_id,
            agent="human",
            state=state,
            message=f"人工指令已执行: {req.action.value} (仓位 {req.position_pct*100:.0f}%)",
            strategy_version=active_strat.version_tag,
            severity="info"
        )

    return {
        "order": order,
        "risk_decision": risk_res,
        "account": broker.get_account(),
        "positions": broker.get_positions(),
        "agent_judgment": agent_judgment,
    }


@app.post("/api/decisions/agent")
async def trigger_agent_decision():
    global current_episode
    if not current_episode:
        raise HTTPException(status_code=400, detail="No active episode.")

    active_strat = strategy_manager.get_active_strategy()
    visible = current_episode.current_visible_bars()
    cur_pos = broker.get_positions().get(current_episode.symbol, Position(symbol="MASKED"))

    # 裸K价格行为系统分支（active 策略为 PRICE_ACTION_V0_1 时）
    if active_strat.name == "PRICE_ACTION_V0_1":
        return await _price_action_decision(current_episode, active_strat, cur_pos, visible)

    # 1. Technical Analysis
    await _emit_and_persist(
        episode_id=current_episode.episode_id,
        agent="technical",
        state=AgentState.TECHNICAL_ANALYSIS,
        message="正在检查近期K线形态、均线排列与成交量突破结构...",
        rule_ids=["MR01", "EN01"],
        strategy_version=active_strat.version_tag,
    )
    tech_res = await tech_agent.analyze(visible)

    # 2. Trader Agent Intent Generation
    await _emit_and_persist(
        episode_id=current_episode.episode_id,
        agent="trader",
        state=AgentState.GENERATING_INTENT,
        message=f"技术分析完成({tech_res.get('trend', 'SIDEWAYS')})，正在匹配交易方法规则生成TradeIntent...",
        rule_ids=tech_res.get("rule_ids", ["EN01"]),
        strategy_version=active_strat.version_tag,
    )
    intent, llm_resp = await trader_agent.decide(visible, tech_res, cur_pos, active_strat.rules)

    # 严格 Schema 校验：非法意图返回 422
    try:
        TradeIntent.model_validate(intent.model_dump())
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"Agent 生成的 TradeIntent 非法: {e}")

    # 3. Risk Review Agent
    await _emit_and_persist(
        episode_id=current_episode.episode_id,
        agent="risk-reviewer",
        state=AgentState.RISK_REVIEW,
        message=f"Trader提出{intent.action.value}意图(置信度{intent.confidence}%)，风控顾问复核中...",
        rule_ids=intent.method_rule_ids,
        strategy_version=active_strat.version_tag,
    )
    advisory_res = await risk_agent.review(intent, tech_res, cur_pos)

    # 4. Deterministic Risk Gate & Paper Broker Matching
    cur_raw = current_episode.current_raw_bar()
    next_raw = current_episode.peek_next_raw_bar()
    order, risk_res = broker.submit_intent(
        intent=intent,
        current_bar=cur_raw,
        next_bar=next_raw,
        step_index=current_episode.step_index,
        episode_id=current_episode.episode_id,
    )

    # 记录模型调用元数据
    repo.save_model_call({
        "provider": llm_resp.model_name,
        "model": llm_resp.model_name,
        "episode_id": current_episode.episode_id,
        "token_count": llm_resp.token_count,
        "duration_ms": llm_resp.duration_ms,
        "cost_estimate": llm_resp.cost_estimate,
        "status": "OK",
    })

    # 持久化决策（幂等）
    repo.save_decision({
        "episode_id": current_episode.episode_id,
        "bar_time": cur_raw.dt,
        "actor": "agent",
        "action": intent.action.value,
        "position_pct": intent.position_pct,
        "order_type": intent.order_type.value,
        "limit_price": intent.limit_price,
        "confidence": intent.confidence,
        "reasons": intent.reason,
        "rule_ids": intent.method_rule_ids,
        "strategy_version": active_strat.version_tag,
        "model_name": llm_resp.model_name,
        "risk_passed": risk_res.passed,
        "risk_reason": risk_res.reason,
    })

    if not risk_res.passed:
        await _emit_and_persist(
            episode_id=current_episode.episode_id,
            agent="risk-gate",
            state=AgentState.RISK_REJECTED,
            message=f"硬风控否决交易意图: {risk_res.reason}",
            rule_ids=risk_res.rule_ids,
            strategy_version=active_strat.version_tag,
            severity="error",
        )
    else:
        state = AgentState.ORDER_FILLED if order and order.status.value == "FILLED" else AgentState.POSITION_MONITORING
        await _emit_and_persist(
            episode_id=current_episode.episode_id,
            agent="trader",
            state=state,
            message=f"Agent交易意图已撮合成交: {intent.action.value} {order.volume if order else 0}股",
            rule_ids=intent.method_rule_ids,
            strategy_version=active_strat.version_tag,
            metrics={"token_count": llm_resp.token_count, "cost": llm_resp.cost_estimate},
            severity="info",
        )

    return {
        "intent": intent,
        "tech_analysis": tech_res,
        "advisory": advisory_res,
        "risk_decision": risk_res,
        "order": order,
        "llm_stats": {
            "token_count": llm_resp.token_count,
            "duration_ms": llm_resp.duration_ms,
            "cost_estimate": llm_resp.cost_estimate,
        },
        "account": broker.get_account(),
        "positions": broker.get_positions(),
    }


@app.get("/api/account")
async def get_account():
    return broker.get_account()


@app.get("/api/positions")
async def get_positions():
    return broker.get_positions()


@app.get("/api/orders")
async def get_orders():
    return broker.get_orders()


@app.get("/api/trades")
async def get_trades():
    return broker.get_trades()


@app.get("/api/logs")
async def get_logs(limit: int = 100):
    return event_bus.get_recent_events(limit=limit)


@app.get("/api/dashboard/summary")
async def get_dashboard_summary():
    act = broker.get_account()
    strat = strategy_manager.get_active_strategy()
    total_trades = len(broker.get_trades())

    # 训练轮数来自持久化 episodes 数据库（真实统计）
    training_rounds = repo.count_episodes()

    # 规则遵守率：从持久化 decisions 统计被风控拒绝的比例
    decisions = repo.list_decisions()
    rejected = len([d for d in decisions if not d.get("risk_passed", True)])
    rule_compliance = round((1 - rejected / len(decisions)) * 100, 1) if decisions else None

    return {
        "active_strategy": strat.version_tag,
        "strategy_name": strat.name,
        "llm_mode": type(llm_provider).__name__,
        "has_market_data": len(store.list_saved_symbols(sources=PRODUCTION_SOURCES)) > 0,
        "data_integrity_locked": risk_gate.is_data_integrity_locked,
        "total_equity": act.total_equity,
        "cash": act.cash,
        "market_value": act.market_value,
        "pnl": act.pnl,
        "pnl_ratio": act.pnl_ratio,
        "max_drawdown": act.max_drawdown * 100,
        "total_trades": total_trades,
        "training_rounds": training_rounds,
        "risk_reject_count": rejected,
        "rule_compliance_pct": rule_compliance,
        "ai_human_alignment_pct": None,  # 需真实标注样本后才可计算，不造假
    }


@app.get("/api/dashboard/iteration")
async def get_iteration_status():
    """只读：策略版本时间轴与验证状态，供底部指标区展示，不修改任何业务状态。"""
    versions = strategy_manager.list_versions()
    active = strategy_manager.get_active_strategy()

    timeline = []
    for v in sorted(versions, key=lambda x: x.created_at):
        item = {
            "version_tag": v.version_tag,
            "name": v.name,
            "status": v.status,
            "is_active": v.is_active,
            "parent_version_id": v.parent_version_id,
            "created_at": v.created_at,
            "validation_status": v.validation_status,
            "validation_note": v.validation_note,
        }
        vm = v.validation_metrics
        if vm:
            item["executable"] = vm.get("executable")
            item["status"] = vm.get("status")
            item["excess_return_pct"] = vm.get("excess_return_pct")
            item["max_drawdown_pct"] = vm.get("max_drawdown_pct")
            item["sharpe"] = vm.get("sharpe")
            item["win_rate_pct"] = vm.get("win_rate_pct")
            item["recommendation"] = vm.get("recommendation")
            item["explanation"] = vm.get("explanation")
        timeline.append(item)

    return {
        "active_version": active.version_tag,
        "timeline": timeline,
    }


@app.get("/api/strategies/versions")
async def get_strategy_versions():
    return strategy_manager.list_versions()


@app.get("/api/strategies/active")
async def get_active_strategy():
    return strategy_manager.get_active_strategy()


@app.post("/api/strategies/candidate")
async def create_candidate_strategy(req: CandidateStrategyReq):
    cand = strategy_manager.create_candidate(
        name=req.name,
        description=req.description,
        rules=req.rules,
    )
    await _emit_and_persist(
        episode_id="",
        agent="memory-reviewer",
        state=AgentState.PROPOSING_ITERATION,
        message=f"已生成候选策略版本: {cand.version_tag} ({cand.name})",
        strategy_version=cand.version_tag,
    )
    return cand


@app.post("/api/strategies/{version_id}/validate")
async def validate_strategy(version_id: str):
    await _emit_and_persist(
        episode_id="",
        agent="evaluator",
        state=AgentState.VALIDATING_CANDIDATE,
        message=f"正在对策略 {version_id} 运行真实样本外回测验证...",
    )
    # 从正式库加载行情用于真实回测
    symbols = store.list_saved_symbols(sources=PRODUCTION_SOURCES)
    if not symbols:
        report = strategy_manager.validate_candidate(version_id, [])
        return report
    # 用第一个 symbol 的完整行情作为回测数据（真实数据）
    bars = store.load_bars(symbols[0], sources=PRODUCTION_SOURCES)
    report = strategy_manager.validate_candidate(version_id, bars)
    return report


@app.post("/api/strategies/validate-active")
async def validate_active_strategy():
    """对当前 active 版本运行与候选相同条件的回测，用于对比。"""
    symbols = store.list_saved_symbols(sources=PRODUCTION_SOURCES)
    if not symbols:
        raise HTTPException(status_code=409, detail="无正式行情数据，无法回测")
    bars = store.load_bars(symbols[0], sources=PRODUCTION_SOURCES)
    return strategy_manager.validate_active(bars)


@app.get("/api/research/status")
async def get_research_status():
    """研究可信状态：数据完整性/复权模式/股票池/样本充足性。"""
    from ashare_agent.strategy.backtest import extract_executable_params
    symbols = store.list_saved_symbols(sources=PRODUCTION_SOURCES)
    corrupt = store.corrupt_stats()
    active = strategy_manager.get_active_strategy()
    # 有效股票数 = 有生产源数据的股票
    valid_symbols = [s for s in symbols if store.load_bars(s, sources=PRODUCTION_SOURCES)]
    decisions = repo.list_decisions()
    return {
        "data_integrity": corrupt.get("corrupt_bars", 0) == 0,
        "data_integrity_locked": risk_gate.is_data_integrity_locked,
        "adjustment_mode": "POINT_IN_TIME",
        "symbol_pool_count": len(symbols),
        "valid_symbol_count": len(valid_symbols),
        "corporate_action_unsupported_count": 0,  # 无复权因子时动态标记
        "active_validation_status": active.validation_status,
        "active_validation_note": active.validation_note,
        "total_decisions": len(decisions),
        "min_trades_threshold": 30,
        "walk_forward_windows": 0,
    }


@app.post("/api/strategies/{version_id}/walk-forward")
async def walk_forward_strategy(version_id: str):
    """对候选与 active 运行时间滚动 walk-forward 验证。"""
    from ashare_agent.strategy.backtest import extract_executable_params
    from ashare_agent.strategy.walkforward import run_walk_forward_multi, WalkForwardConfig

    target = next((v for v in strategy_manager.list_versions() if v.version_id == version_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="版本不存在")
    active = strategy_manager.get_active_strategy()

    cand_params = extract_executable_params(target.rules)
    act_params = extract_executable_params(active.rules)
    if cand_params is None or act_params is None:
        return {"status": "REQUIRES_HUMAN_LABELING", "reason": "策略不可执行，需人工标注"}

    symbols = store.list_saved_symbols(sources=PRODUCTION_SOURCES)
    if not symbols:
        raise HTTPException(status_code=409, detail="无正式行情数据")

    # 每只股票独立 walk-forward，禁止跨股票合并（避免价格跳变虚假收益）
    bars_by_symbol = [store.load_bars(s, sources=PRODUCTION_SOURCES) for s in symbols]
    cfg = WalkForwardConfig(train_len=300, val_len=60, step_len=60)
    report = run_walk_forward_multi(bars_by_symbol, cand_params, act_params, cfg)
    return report


@app.post("/api/strategies/{version_id}/approve")
async def approve_strategy(version_id: str):
    """第一次批准：只进入 USER_APPROVED_PENDING_VALIDATION，绝不修改 active。"""
    try:
        strat = strategy_manager.approve_version(version_id)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    await _emit_and_persist(
        episode_id="",
        agent="system",
        state=AgentState.VALIDATING_CANDIDATE,
        message=f"候选 {strat.version_tag} 已获用户首次批准，进入待验证状态（active 未改变）",
        strategy_version=strat.version_tag,
        severity="info",
    )
    return {"version_tag": strat.version_tag, "lifecycle_status": strat.lifecycle_status, "active_unchanged": True}


@app.post("/api/strategies/{version_id}/start-validation")
async def start_validation(version_id: str):
    try:
        strat = strategy_manager.start_validation(version_id)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {"version_tag": strat.version_tag, "lifecycle_status": strat.lifecycle_status}


@app.post("/api/strategies/{version_id}/complete-validation")
async def complete_validation(version_id: str, passed: bool = True):
    try:
        strat = strategy_manager.complete_validation(version_id, passed)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {"version_tag": strat.version_tag, "lifecycle_status": strat.lifecycle_status}


@app.post("/api/strategies/{version_id}/activate")
async def activate_strategy(version_id: str):
    """第二次明确激活：只有验证通过且满足门槛才能 ACTIVE_FOR_TRAINING。"""
    try:
        strat = strategy_manager.activate_for_training(version_id)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    await _emit_and_persist(
        episode_id="",
        agent="system",
        state=AgentState.ITERATION_ACCEPTED,
        message=f"候选 {strat.version_tag} 已激活用于训练（NOT_VALIDATED_FOR_LIVE_TRADING）",
        strategy_version=strat.version_tag,
        severity="success",
    )
    return {"version_tag": strat.version_tag, "lifecycle_status": strat.lifecycle_status}


@app.post("/api/strategies/{version_id}/reject")
async def reject_strategy(version_id: str, reason: str = "用户手动拒绝"):
    strat = strategy_manager.reject_version(version_id, reason)
    await _emit_and_persist(
        episode_id="",
        agent="system",
        state=AgentState.ITERATION_REJECTED,
        message=f"候选策略 {strat.version_tag} 已被用户否决，进入 REJECTED 终态（保留历史）",
        strategy_version=strat.version_tag,
        severity="warning",
    )
    return strat


@app.post("/api/system/emergency-stop")
async def emergency_stop(enable: bool = True):
    if enable:
        risk_gate.trigger_emergency_stop()
        await _emit_and_persist(
            episode_id="",
            agent="risk-gate",
            state=AgentState.EMERGENCY_STOP,
            message="【紧急停止】风控硬网关已全面熔断锁定，切断所有新开仓路径！",
            severity="error",
        )
    else:
        risk_gate.release_emergency_stop()
        await _emit_and_persist(
            episode_id="",
            agent="risk-gate",
            state=AgentState.IDLE,
            message="【紧急停止解除】风控硬网关恢复正常运行状态。",
            severity="info",
        )
    return {"emergency_stopped": risk_gate.is_emergency_stopped}


@app.get("/api/reviews")
async def list_reviews(episode_id: Optional[str] = None):
    """查询持久化的复盘记录。"""
    return repo.list_reviews(episode_id)


@app.get("/api/decisions/history")
async def list_decisions(episode_id: Optional[str] = None):
    """查询持久化的用户与 AI 决策历史。"""
    return repo.list_decisions(episode_id)


@app.get("/api/episodes")
async def list_episodes():
    """查询持久化的训练局。"""
    return repo.list_episodes()


@app.get("/api/episodes/{episode_id}")
async def get_episode_detail(episode_id: str):
    """Episode 详情：episode + decisions + reviews + drawings。"""
    ep = repo.get_episode(episode_id)
    if not ep:
        raise HTTPException(status_code=404, detail="Episode 不存在")
    decisions = repo.list_decisions(episode_id)
    reviews = repo.list_reviews(episode_id)
    drawings = repo.list_drawings(episode_id)
    return {
        "episode": ep,
        "decisions": decisions,
        "reviews": reviews,
        "drawings": drawings,
    }


# 参数确认页元数据（中文解释、合理范围、来源、影响）
PARAMETER_META = [
    {"key": "pinbar.min_rejection_wick_to_body", "name": "Pinbar 影线/实体比例", "unit": "倍", "min": 1.0, "max": 4.0, "source": "PROVISIONAL_ENGINEERING_DEFAULT", "desc": "看涨Pinbar下影线长度相对实体的最小倍数", "impact": "越大越严格，信号越少"},
    {"key": "key_level.zone_width_pct", "name": "关键位区域宽度", "unit": "%", "min": 0.005, "max": 0.05, "source": "PROVISIONAL_ENGINEERING_DEFAULT", "desc": "支撑/压力区域的价格宽度", "impact": "越宽区域越模糊"},
    {"key": "key_level.min_confirmed_reactions", "name": "关键位最少反应次数", "unit": "次", "min": 1, "max": 5, "source": "PROVISIONAL_ENGINEERING_DEFAULT", "desc": "确认关键位需要的历史反应次数", "impact": "越大关键位越可靠但越少"},
    {"key": "volume.breakout_vs_median_min", "name": "突破放量倍数", "unit": "倍", "min": 1.0, "max": 3.0, "source": "PROVISIONAL_ENGINEERING_DEFAULT", "desc": "突破成交量相对N日中位数的最小倍数", "impact": "越大突破确认越严格"},
    {"key": "profit_space.minimum_reward_risk", "name": "最低盈亏比", "unit": "倍", "min": 1.0, "max": 3.0, "source": "PROVISIONAL_ENGINEERING_DEFAULT", "desc": "入场的最低盈亏比要求", "impact": "越大越保守"},
    {"key": "stop.buffer_pct", "name": "止损缓冲", "unit": "%", "min": 0.001, "max": 0.02, "source": "PROVISIONAL_ENGINEERING_DEFAULT", "desc": "结构失效位置之外的价格缓冲", "impact": "越小越贴近结构失效位"},
    {"key": "risk.account_risk_per_trade", "name": "单笔账户风险", "unit": "%", "min": 0.001, "max": 0.02, "source": "PROVISIONAL_ENGINEERING_DEFAULT", "desc": "每笔交易允许的账户风险比例", "impact": "越大仓位越重"},
    {"key": "pyramiding.first_add_fraction_of_initial", "name": "首次加仓比例", "unit": "倍", "min": 0.1, "max": 1.0, "source": "PROVISIONAL_ENGINEERING_DEFAULT", "desc": "首次加仓相对初始仓位的比例", "impact": "越大加仓越重"},
]


@app.get("/api/parameters")
async def list_parameters():
    """返回参数元数据 + 当前策略版本信息。"""
    active = strategy_manager.get_active_strategy()
    return {
        "parameters": PARAMETER_META,
        "active_version": active.version_tag,
        "active_name": active.name,
        "validation_status": active.validation_status,
    }


class ParameterUpdateReq(BaseModel):
    parameters: Dict[str, Any]  # 修改后的参数 {key: value}
    reason: str = "用户修改参数"


@app.post("/api/parameters/candidate")
async def create_parameter_candidate(req: ParameterUpdateReq):
    """保存参数修改，生成新候选版本 + diff，不覆盖 active。"""
    active = strategy_manager.get_active_strategy()
    # 构建新规则（在 active 规则基础上，把参数写入对应规则）
    new_rules = {k: dict(v) if isinstance(v, dict) else v for k, v in active.rules.items()}
    # 参数映射到规则（简化：把参数作为一个 PARAMS 规则存入）
    new_rules["PARAMS"] = {"name": "用户确认参数", "source": "USER_CONFIRMED", "values": req.parameters}

    cand = strategy_manager.create_candidate(
        name=f"参数候选_{active.version_tag}",
        description=f"用户修改参数：{req.reason}",
        rules=new_rules,
        parent_version_tag=active.version_tag,
    )
    return {
        "candidate_version": cand.version_tag,
        "candidate_id": cand.version_id,
        "old_parameters": {p["key"]: p.get("current") for p in PARAMETER_META},
        "new_parameters": req.parameters,
        "status": "PENDING_USER_APPROVAL",
        "is_active": False,
    }


@app.get("/api/comparison/stats")
async def comparison_stats(episode_id: Optional[str] = None, setup: Optional[str] = None):
    """用户 vs Agent 对比统计（确定性聚合，一致率非准确率）。"""
    decisions = repo.list_decisions(episode_id)
    human = [d for d in decisions if d.get("actor") == "human"]
    agent = [d for d in decisions if d.get("actor") == "agent"]

    # 按 bar_time 配对用户和 Agent 决策
    agent_by_bar = {}
    for a in agent:
        agent_by_bar.setdefault(a.get("bar_time"), a)
    agent_by_bar.setdefault("latest", agent[-1] if agent else None)

    matched = 0
    action_agree = 0
    setup_agree = 0
    confusion = {}
    setup_agree_by_setup = {}
    compared = 0

    for h in human:
        a = agent_by_bar.get(h.get("bar_time")) or agent_by_bar.get("latest")
        if a is None:
            continue
        compared += 1
        ha = h.get("action")
        aa = a.get("action")
        key = f"{ha}/{aa}"
        confusion[key] = confusion.get(key, 0) + 1
        if ha == aa:
            action_agree += 1
        hd = h.get("details") or {}
        ad = a.get("details") or {}
        h_setup = hd.get("setup")
        a_setup = ad.get("setup")
        if h_setup and a_setup and h_setup == a_setup:
            setup_agree += 1
        if h_setup:
            k = f"{h_setup}"
            setup_agree_by_setup[k] = setup_agree_by_setup.get(k, 0) + (1 if h_setup == a_setup else 0)

    return {
        "human_sample_count": len(human),
        "agent_sample_count": len(agent),
        "compared_count": compared,
        "uncomparable_count": len(human) - compared,
        "action_agreement_rate": round(action_agree / compared * 100, 1) if compared else None,
        "setup_agreement_rate": round(setup_agree / compared * 100, 1) if compared else None,
        "confusion_matrix": confusion,
        "setup_agreement": setup_agree_by_setup,
        "note": "一致率非准确率，用户判断是训练标签",
    }


class DrawingReq(BaseModel):
    episode_id: str
    symbol: str = "MASKED"
    visible_bar_time: str
    drawing_type: str  # SUPPORT / RESISTANCE / ENTRY / STOP / TARGET
    price_lower: float
    price_upper: Optional[float] = None


@app.post("/api/drawings")
async def save_drawing(req: DrawingReq):
    """保存用户画线，校验可见时间不能超过当前 episode 的当前 cursor。"""
    if not current_episode or current_episode.episode_id != req.episode_id:
        raise HTTPException(status_code=400, detail="Episode 不存在或不是当前活跃 episode")
    # 可见时间校验：visible_bar_time 存可见的最后一根K线 step_index，不能超过当前 cursor
    try:
        visible_step = int(req.visible_bar_time)
    except (ValueError, TypeError):
        visible_step = 0
    if visible_step > current_episode.step_index:
        raise HTTPException(status_code=422, detail=f"画线可见位置 {visible_step} 超过当前可见 {current_episode.step_index}，禁止未来数据")

    upper = req.price_upper if req.price_upper is not None else req.price_lower
    repo.save_drawing({
        "episode_id": req.episode_id,
        "symbol": req.symbol,
        "visible_bar_time": req.visible_bar_time,
        "drawing_type": req.drawing_type,
        "price_lower": req.price_lower,
        "price_upper": upper,
    })
    return {"status": "saved", "drawing_type": req.drawing_type}


@app.get("/api/drawings")
async def list_drawings(episode_id: Optional[str] = None):
    return repo.list_drawings(episode_id)


@app.delete("/api/drawings/{drawing_id}")
async def delete_drawing(drawing_id: str):
    repo.delete_drawing(drawing_id)
    return {"status": "deleted"}


@app.post("/api/drawings/clear")
async def clear_drawings(episode_id: str):
    repo.clear_drawings(episode_id)
    return {"status": "cleared"}
