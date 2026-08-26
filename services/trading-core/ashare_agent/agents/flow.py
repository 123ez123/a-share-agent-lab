"""Multi-agent decision flow inspired by tradingagents and customized for Chinese A-share rules."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional
from ashare_agent.agents.llm import LLMProvider, LLMResponse, MockLLMProvider
from ashare_agent.schemas.models import (
    ActionType, AgentState, MaskedBarData, OrderType, Position, TradeIntent
)


class TechnicalAnalystAgent:
    """Specialized in K-line structures, moving averages, volume confirmation, and trends."""

    def __init__(self, llm: LLMProvider):
        self.llm = llm

    async def analyze(self, visible_bars: List[MaskedBarData]) -> Dict[str, Any]:
        cur = visible_bars[-1]
        system_prompt = """你是一个专业的A股量化技术分析Agent。
请基于给定的已脱敏历史K线序列与技术指标，评估当前趋势、均线多空排列、成交量异动与突破结构。
只分析当前及历史数据，严禁推测未发生的行情。
输出格式必须为 JSON:
{
  "trend": "UP" | "DOWN" | "SIDEWAYS",
  "ma_structure": "BULLISH" | "BEARISH" | "NEUTRAL",
  "volume_analysis": "string",
  "key_levels": {"support": float, "resistance": float},
  "technical_score": int (0-100),
  "summary": "string",
  "rule_ids": ["EN01", "MR01"]
}"""
        user_prompt = json.dumps({
            "current_bar": cur.model_dump(),
            "recent_5_bars": [b.model_dump() for b in visible_bars[-5:]],
        }, ensure_ascii=False)

        resp = await self.llm.generate(system_prompt, user_prompt)
        if resp.parsed_json:
            return resp.parsed_json

        # Fallback deterministic analysis
        return {
            "trend": "UP" if cur.consecutive_up > 0 else "SIDEWAYS",
            "ma_structure": "BULLISH" if (cur.ma5 and cur.ma10 and cur.ma5 > cur.ma10) else "NEUTRAL",
            "volume_analysis": "成交量平稳，均线粘合",
            "key_levels": {"support": round(cur.close * 0.95, 2), "resistance": round(cur.close * 1.05, 2)},
            "technical_score": 65,
            "summary": f"MA5={cur.ma5}, MA10={cur.ma10}, 近期振幅={cur.amplitude}%",
            "rule_ids": ["MR01"]
        }


class TraderAgent:
    """Synthesizes technical analysis and user trading method rules to generate TradeIntent."""

    def __init__(self, llm: LLMProvider):
        self.llm = llm

    async def decide(
        self,
        visible_bars: List[MaskedBarData],
        tech_analysis: Dict[str, Any],
        current_position: Position,
        strategy_rules: Dict[str, Any],
    ) -> Tuple[TradeIntent, LLMResponse]:
        cur = visible_bars[-1]
        system_prompt = f"""你是一个受训的A股交易决策Agent。
你必须严格遵守用户的交易方法规则，结合技术分析生成结构化交易意图 TradeIntent。
当前生效交易规则体系：
{json.dumps(strategy_rules, ensure_ascii=False, indent=2)}

输出格式必须是严格的 JSON 对象：
{{
  "action": "BUY" | "SELL" | "HOLD" | "WAIT",
  "symbol": "MASKED",
  "position_pct": float (0.0 到 1.0),
  "order_type": "LIMIT",
  "limit_price": float or null,
  "stop_loss": float or null,
  "confidence": int (0 到 100),
  "reason": ["理由1", "理由2"],
  "method_rule_ids": ["EN01", "PS01"]
}}"""
        user_prompt = json.dumps({
            "current_bar": cur.model_dump(),
            "position": current_position.model_dump(),
            "tech_analysis": tech_analysis,
        }, ensure_ascii=False)

        resp = await self.llm.generate(system_prompt, user_prompt)
        pj = resp.parsed_json or {}

        action_str = pj.get("action", "HOLD").upper()
        action = ActionType(action_str) if action_str in ActionType.__members__ else ActionType.HOLD

        intent = TradeIntent(
            action=action,
            symbol="MASKED",
            position_pct=float(pj.get("position_pct", 0.0)),
            order_type=OrderType.LIMIT,
            limit_price=pj.get("limit_price", cur.close),
            stop_loss=pj.get("stop_loss", round(cur.close * 0.93, 2)),
            confidence=int(pj.get("confidence", 50)),
            reason=pj.get("reason", [pj.get("summary", "执行方法规则")]),
            method_rule_ids=pj.get("method_rule_ids", ["MR01"]),
        )
        return intent, resp


class RiskReviewerAgent:
    """Advisory agent for cross-checking trade intent against strategy rules prior to hard gate."""

    def __init__(self, llm: LLMProvider):
        self.llm = llm

    async def review(
        self,
        intent: TradeIntent,
        tech_analysis: Dict[str, Any],
        current_position: Position,
    ) -> Dict[str, Any]:
        system_prompt = """你是一个独立的A股交易风控顾问Agent。
检查交易决策是否符合风险准则，是否存在过度追高或非理性开仓。
输出 JSON:
{
  "advisory_pass": bool,
  "risk_warning": "string",
  "suggested_action": "BUY" | "SELL" | "HOLD" | "WAIT",
  "rule_ids": ["RK01"]
}"""
        user_prompt = json.dumps({
            "intent": intent.model_dump(),
            "tech_analysis": tech_analysis,
            "position": current_position.model_dump(),
        }, ensure_ascii=False)

        resp = await self.llm.generate(system_prompt, user_prompt)
        if resp.parsed_json:
            return resp.parsed_json

        return {
            "advisory_pass": True,
            "risk_warning": "常规仓位与波动监控",
            "suggested_action": intent.action.value,
            "rule_ids": ["RK01"]
        }


class MemoryReviewAgent:
    """Reviews completed replay episodes to identify mistake patterns and suggest candidate improvements."""

    def __init__(self, llm: LLMProvider):
        self.llm = llm

    async def review_episode(
        self,
        episode_summary: Dict[str, Any],
        trade_logs: List[Dict[str, Any]],
        current_rules: Dict[str, Any],
    ) -> Dict[str, Any]:
        system_prompt = """你是一个资深的A股交易复盘与策略进化Agent。
请分析本轮盲测交易历史、用户决策与AI决策的差异、盈亏原因，并提出候选规则迭代建议。
严禁直接修改当前生效规则，只输出提议 candidate_rule_changes。
输出 JSON 格式:
{
  "review_summary": "string",
  "key_mistakes": ["错误类型1", "错误类型2"],
  "human_vs_ai_insight": "string",
  "candidate_version": "V1.1",
  "proposed_rule_changes": [
    {
      "rule_id": "EN03",
      "action": "MODIFY" | "ADD" | "REMOVE",
      "description": "修改入场放量确认阈值",
      "reason": "减少假突破造成的止损亏损"
    }
  ],
  "expected_sharpe_improvement": float
}"""
        user_prompt = json.dumps({
            "summary": episode_summary,
            "trades": trade_logs,
            "current_rules": current_rules
        }, ensure_ascii=False)

        resp = await self.llm.generate(system_prompt, user_prompt)
        if resp.parsed_json:
            return resp.parsed_json

        return {
            "review_summary": "本轮训练完成，整体收益与基准保持一致，建议优化放量突破入场条件",
            "key_mistakes": ["震荡市追高入场"],
            "human_vs_ai_insight": "用户在回调阶段更为果断，AI需提高过滤低胜率震荡形态的能力",
            "candidate_version": "V1.1",
            "proposed_rule_changes": [
                {
                    "rule_id": "EN03",
                    "action": "MODIFY",
                    "description": "入场要求成交量需大于5日均量1.5倍",
                    "reason": "降低假突破风险"
                }
            ],
            "expected_sharpe_improvement": 0.15
        }
