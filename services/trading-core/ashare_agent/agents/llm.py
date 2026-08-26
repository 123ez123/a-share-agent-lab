"""LLM Provider abstraction supporting Anthropic, OpenAI/DeepSeek-compatible APIs, and deterministic MockLLM."""
from __future__ import annotations

import json
import os
import re
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
import httpx
from pydantic import BaseModel


class LLMResponse(BaseModel):
    content: str
    parsed_json: Optional[Dict[str, Any]] = None
    token_count: int = 0
    duration_ms: int = 0
    model_name: str = "mock-llm"
    cost_estimate: float = 0.0


class LLMProvider(ABC):
    """Abstract LLM Provider."""

    @abstractmethod
    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        pass


class MockLLMProvider(LLMProvider):
    """Deterministic Mock LLM for offline testing and zero-cost local training."""

    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        # Check system prompt context to provide tailored structured response
        if "技术分析" in system_prompt or "trend" in system_prompt:
            data = {
                "trend": "UP",
                "ma_structure": "BULLISH",
                "volume_analysis": "放量阳线站上5日均线",
                "key_levels": {"support": 10.0, "resistance": 11.2},
                "technical_score": 75,
                "summary": "均线多头共振，形成突破走势",
                "rule_ids": ["EN01", "MR01"]
            }
            return LLMResponse(
                content=json.dumps(data, ensure_ascii=False, indent=2),
                parsed_json=data,
                token_count=120,
                duration_ms=30,
                model_name="mock-tech-v1",
                cost_estimate=0.0
            )

        # Default Trader / Decision agent mock
        action = "HOLD"
        position_pct = 0.0
        reasons = ["当前无明显放量突破信号，保持观察"]
        rule_ids = ["MR01", "PA01"]

        try:
            if "dist_high_20" in user_prompt:
                if "ma5" in user_prompt and "ma10" in user_prompt:
                    if "consecutive_up" in user_prompt and '"consecutive_up": 2' in user_prompt:
                        action = "BUY"
                        position_pct = 0.30
                        reasons = ["放量突破近期整理区间", "MA5上穿MA10形成多头共振"]
                        rule_ids = ["EN03", "RK02"]
                    elif "consecutive_down" in user_prompt and ('"consecutive_down": 3' in user_prompt or '"consecutive_down": 2' in user_prompt):
                        action = "SELL"
                        position_pct = 1.0
                        reasons = ["跌破关键支撑位", "触发主动防守离场条件"]
                        rule_ids = ["EX01", "RK01"]
        except Exception:
            pass

        data = {
            "action": action,
            "symbol": "MASKED",
            "position_pct": position_pct,
            "order_type": "LIMIT",
            "confidence": 78 if action != "HOLD" else 60,
            "reason": reasons,
            "method_rule_ids": rule_ids
        }

        return LLMResponse(
            content=json.dumps(data, ensure_ascii=False, indent=2),
            parsed_json=data,
            token_count=180,
            duration_ms=45,
            model_name="mock-trader-v1",
            cost_estimate=0.0
        )


class OpenAICompatibleProvider(LLMProvider):
    """OpenAI, DeepSeek, or any standard compatible LLM endpoint."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout: float = 30.0,
    ):
        self.base_url = base_url or os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
        self.api_key = api_key or os.getenv("LLM_API_KEY", "")
        self.model = model or os.getenv("LLM_MODEL", "deepseek-chat")
        self.timeout = timeout

    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        if not self.api_key:
            mock = MockLLMProvider()
            return await mock.generate(system_prompt, user_prompt)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }

        url = f"{self.base_url.rstrip('/')}/chat/completions"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            res_json = resp.json()

            content = res_json["choices"][0]["message"]["content"]
            usage = res_json.get("usage", {})
            tokens = usage.get("total_tokens", 0)

            parsed = None
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError:
                match = re.search(r"\{.*\}", content, re.DOTALL)
                if match:
                    parsed = json.loads(match.group(0))

            return LLMResponse(
                content=content,
                parsed_json=parsed,
                token_count=tokens,
                duration_ms=int(resp.elapsed.total_seconds() * 1000),
                model_name=self.model,
                cost_estimate=round(tokens * 0.000002, 5),
            )


class AnthropicProvider(LLMProvider):
    """Anthropic Messages API provider. Key 从环境变量读取，绝不写日志。"""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout: float = 30.0,
        max_retries: int = 2,
    ):
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY", "")
        self.model = model or os.getenv("LLM_MODEL", "claude-sonnet-5")
        self.timeout = timeout
        self.max_retries = max_retries

    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        if not self.api_key:
            raise RuntimeError("Anthropic 已配置但缺少 ANTHROPIC_API_KEY，请在 .env 中设置（不会回退 Mock）")

        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": self.model,
            "max_tokens": 1024,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }

        last_err: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    resp = await client.post(
                        "https://api.anthropic.com/v1/messages", headers=headers, json=payload
                    )
                    resp.raise_for_status()
                    res_json = resp.json()
                    content = "".join(b.get("text", "") for b in res_json.get("content", []))
                    parsed = None
                    try:
                        parsed = json.loads(content)
                    except json.JSONDecodeError:
                        m = re.search(r"\{.*\}", content, re.DOTALL)
                        if m:
                            parsed = json.loads(m.group(0))
                    tokens = res_json.get("usage", {}).get("output_tokens", 0)
                    return LLMResponse(
                        content=content, parsed_json=parsed, token_count=tokens,
                        duration_ms=int(resp.elapsed.total_seconds() * 1000),
                        model_name=self.model, cost_estimate=round(tokens * 0.000015, 6),
                    )
            except Exception as e:  # noqa: BLE001
                last_err = e
                if attempt < self.max_retries:
                    continue
        raise RuntimeError(f"Anthropic 请求失败（重试 {self.max_retries} 次）: {last_err}")


def create_llm_provider(settings: Optional[Dict[str, Any]] = None) -> LLMProvider:
    """LLMProvider 工厂：按 LLM_PROVIDER 环境变量选择 provider。

    - mock: MockLLMProvider
    - anthropic: AnthropicProvider（缺 Key 时启动诊断明确报错）
    - openai_compatible: OpenAICompatibleProvider
    默认 mock（无 Key 也能运行）。
    """
    env = dict(os.environ)
    if settings:
        for k, v in settings.items():
            if v is not None:
                env[k] = v

    provider = (env.get("LLM_PROVIDER") or "mock").lower()
    base_url = env.get("LLM_BASE_URL")
    api_key = env.get("LLM_API_KEY") or env.get("ANTHROPIC_API_KEY")
    model = env.get("LLM_MODEL")
    timeout = float(env.get("LLM_TIMEOUT", "30") or "30")
    max_retries = int(env.get("LLM_MAX_RETRIES", "2") or "2")

    if provider == "mock":
        return MockLLMProvider()
    if provider == "anthropic":
        return AnthropicProvider(api_key=api_key, model=model, timeout=timeout, max_retries=max_retries)
    if provider in ("openai", "openai_compatible", "deepseek"):
        return OpenAICompatibleProvider(base_url=base_url, api_key=api_key, model=model, timeout=timeout)
    raise ValueError(f"未知的 LLM_PROVIDER: {provider}（支持 mock / anthropic / openai_compatible）")
