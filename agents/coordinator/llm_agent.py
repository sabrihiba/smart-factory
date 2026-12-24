import asyncio
import logging
from collections.abc import Awaitable, Callable
from inspect import isawaitable
from math import isfinite
from typing import Any, Self

from langchain_core.messages import (
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import Runnable

from agents.coordinator.async_compat import run_sync
from agents.coordinator.llm_client import create_llm
from agents.coordinator.prompts import COORDINATOR_SYSTEM_PROMPT
from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from agents.coordinator.schemas import CoordinatorAnalysis
from shared.enums import Severity
from shared.schemas import AnomalyAlert, Decision

logger = logging.getLogger(__name__)

ModelInvoker = Callable[[Runnable, list[BaseMessage]], Awaitable[Any]]


async def _invoke_async(model: Runnable, messages: list[BaseMessage]) -> Any:
    return await model.ainvoke(messages)


async def _invoke_sync(model: Runnable, messages: list[BaseMessage]) -> Any:
    return await asyncio.to_thread(model.invoke, messages)


class LLMCoordinatorAgent:
    def __init__(
        self,
        llm=None,
        *,
        analysis_timeout: float = 120.0,
        max_concurrent_analyses: int = 4,
    ):
        if not isfinite(analysis_timeout) or analysis_timeout <= 0:
            raise ValueError("analysis_timeout must be finite and positive.")
        if (
            not isinstance(max_concurrent_analyses, int)
            or max_concurrent_analyses < 1
        ):
            raise ValueError("max_concurrent_analyses must be a positive integer.")

        self.name = "LLM Coordinator"
        self.objective = "Ensure safe production continuity."

        self.analysis_timeout = analysis_timeout
        self._analysis_slots = asyncio.Semaphore(max_concurrent_analyses)
        self._owns_llm = llm is None
        self.llm = llm if llm is not None else create_llm()

        self.structured_llm = self.llm.with_structured_output(CoordinatorAnalysis)

        self.fallback_agent = ReactiveCoordinatorAgent()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, exc_type, exc_value, traceback) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close a model created by this coordinator, on its async request loop."""
        if self._owns_llm:
            close = getattr(self.llm, "aclose", None)
            if close is not None:
                await close()

    def analyze_alert(self, alert: AnomalyAlert) -> CoordinatorAnalysis:
        """Keep the synchronous analysis entry point for existing callers."""
        return run_sync(self._analyze_alert_sync, alert)

    async def _analyze_alert_sync(self, alert: AnomalyAlert) -> CoordinatorAnalysis:
        return await self._analyze_alert(alert, _invoke_sync)

    async def aanalyze_alert(self, alert: AnomalyAlert) -> CoordinatorAnalysis:
        """Analyze an alert within the async queue and execution budget."""
        async with asyncio.timeout(self.analysis_timeout):
            async with self._analysis_slots:
                return await self._analyze_alert(alert, _invoke_async)

    async def _analyze_alert(
        self,
        alert: AnomalyAlert,
        invoke: ModelInvoker,
    ) -> CoordinatorAnalysis:

        messages = [
            SystemMessage(content=COORDINATOR_SYSTEM_PROMPT),
            HumanMessage(
                content=(
                    "Analyze the following industrial alert:\n"
                    + alert.model_dump_json(indent=2)
                )
            ),
        ]

        return await self._structured_analysis(messages, invoke)

    async def _structured_analysis(
        self,
        messages: list[BaseMessage],
        invoke: ModelInvoker,
    ) -> CoordinatorAnalysis:
        response = await invoke(self.structured_llm, messages)
        return CoordinatorAnalysis.model_validate(response)

    async def _collect_tool_results(
        self,
        model: Runnable,
        messages: list[BaseMessage],
        execute_tool: Callable[[dict], ToolMessage | Awaitable[ToolMessage]],
        max_tool_rounds: int,
        invoke: ModelInvoker,
    ) -> None:
        for _ in range(max_tool_rounds):
            response = await invoke(model, messages)
            messages.append(response)
            if not response.tool_calls:
                break
            for tool_call in response.tool_calls:
                result = execute_tool(tool_call)
                messages.append(await result if isawaitable(result) else result)

    def handle_alert(self, alert: AnomalyAlert) -> Decision:
        """Keep the synchronous coordinator interface for the existing graph."""
        return run_sync(self._handle_alert, alert, self._analyze_alert_sync)

    async def ahandle_alert(self, alert: AnomalyAlert) -> Decision:
        """Return a deterministic decision, enriched if async analysis succeeds."""
        return await self._handle_alert(alert, self.aanalyze_alert)

    async def _handle_alert(
        self,
        alert: AnomalyAlert,
        analyze: Callable[[AnomalyAlert], Awaitable[CoordinatorAnalysis]],
    ) -> Decision:

        decision = self.fallback_agent.handle_alert(alert)

        if alert.severity == Severity.NORMAL:
            return decision

        try:
            analysis = await analyze(alert)

            return self._build_safe_decision(
                decision,
                analysis,
            )

        except Exception as exc:
            logger.warning(
                "LLM analysis failed: %s",
                type(exc).__name__,
            )

            decision.explanation += (
                " LLM analysis unavailable. Deterministic fallback applied."
            )

            return decision

    def _build_safe_decision(
        self,
        decision: Decision,
        analysis: CoordinatorAnalysis,
    ) -> Decision:

        allowed_actions = {action.action_type for action in decision.actions}

        if analysis.recommended_action not in allowed_actions:
            decision.explanation += (
                " LLM recommendation rejected by the deterministic policy."
            )

            return decision

        decision.explanation += f" Unverified LLM advisory: {analysis.explanation}"

        return decision
