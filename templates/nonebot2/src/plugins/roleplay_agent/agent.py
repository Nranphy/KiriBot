"""群聊历史与 Agent Loop"""

import asyncio
from collections import deque
from dataclasses import dataclass, field

from agents import (
    Agent,
    ModelResponse,
    OpenAIChatCompletionsModel,
    RunConfig,
    RunContextWrapper,
    RunHooks,
    Runner,
    ToolExecutionConfig,
    TResponseInputItem,
)
from nonebot import logger
from openai import AsyncOpenAI

from .tools import SendText, send_message

NORMAL_TRIGGER_INTERVAL = 5.0


@dataclass
class ModelOutputLog(RunHooks[SendText]):
    """在每轮模型返回后记录文本和工具请求，便于排查群聊响应"""

    group: tuple[str, int]
    turn: int = 0

    async def on_llm_end(
        self,
        context: RunContextWrapper[SendText],
        agent: Agent[SendText],
        response: ModelResponse,
    ) -> None:
        self.turn += 1
        prefix = f"角色 Agent 模型输出 机器人={self.group[0]} 群={self.group[1]} 轮次={self.turn}"
        if not response.output:
            logger.debug("{} 空响应", prefix)
        for item in response.output:
            if item.type == "function_call":
                logger.debug("{} 工具={} 参数={}", prefix, item.name, item.arguments)
            elif item.type == "message":
                for part in item.content:
                    if part.type == "output_text":
                        logger.debug("{} 文本={!r}", prefix, part.text)
                    elif part.type == "refusal":
                        logger.debug("{} 拒绝={!r}", prefix, part.refusal)


@dataclass
class GroupSession:
    """按顺序处理同群消息，仅保存实际发生的对话"""

    history: deque[TResponseInputItem] = field(default_factory=lambda: deque(maxlen=50))
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    next_normal_trigger: float = 0.0
    normal_pending: bool = False


class RoleplayAgent:
    """维护各群独立的对话并限制并行模型任务数"""

    def __init__(
        self, client: AsyncOpenAI, model: str, prompt: str, max_rounds: int
    ) -> None:
        self.client = client
        self.agent = Agent[SendText](
            name="roleplay_agent",
            instructions=prompt,
            model=OpenAIChatCompletionsModel(model=model, openai_client=client),
            tools=[send_message],
        )
        self.run_config = RunConfig(
            tracing_disabled=True,
            tool_execution=ToolExecutionConfig(max_function_tool_concurrency=1),
        )
        self.max_rounds = max_rounds
        self.sessions: dict[tuple[str, int], GroupSession] = {}
        self.capacity = asyncio.Semaphore(8)

    async def handle(
        self,
        group: tuple[str, int],
        content: str,
        send: SendText,
        *,
        mentioned: bool = False,
    ) -> None:
        """立即缓存消息，合并待处理的普通触发，每次直接提及独立触发"""
        session = self.sessions.setdefault(group, GroupSession())
        session.history.append({"role": "user", "content": content})

        if not mentioned and session.normal_pending:
            return
        owns_pending = not mentioned
        if owns_pending:
            session.normal_pending = True
        clock = asyncio.get_running_loop().time
        try:
            while True:
                async with session.lock:
                    delay = session.next_normal_trigger - clock()
                    if mentioned or delay <= 0:
                        async with self.capacity, asyncio.timeout(60):
                            if owns_pending:
                                session.normal_pending = False
                                owns_pending = False
                            try:
                                await self.run(group, session, send)
                            finally:
                                session.next_normal_trigger = (
                                    clock() + NORMAL_TRIGGER_INTERVAL
                                )
                        return
                # 等待时释放群锁，让直接提及先执行；醒来后重新核对冷却期限。
                logger.debug("群={} 普通触发等待冷却，剩余 {:.2f} 秒", group[1], delay)
                await asyncio.sleep(delay)
        finally:
            if owns_pending:
                session.normal_pending = False

    async def run(
        self, group: tuple[str, int], session: GroupSession, send: SendText
    ) -> None:
        """运行 Agent，仅在本轮未发言时使用最终正文兜底"""
        sent = False

        async def send_and_record(text: str) -> None:
            nonlocal sent
            await send(text)
            sent = True
            session.history.append({"role": "assistant", "content": text})

        result = await Runner.run(
            self.agent,
            input=list(session.history),
            context=send_and_record,
            hooks=ModelOutputLog(group),
            max_turns=self.max_rounds,
            run_config=self.run_config,
        )
        if sent:
            return
        output = result.final_output
        if isinstance(output, str):
            for paragraph in output.replace("\r\n", "\n").split("\n\n"):
                if paragraph.strip() not in {"", "__NO_REPLY__", "__REPLY_COMPLETE__"}:
                    await send_and_record(paragraph.strip("\n"))
