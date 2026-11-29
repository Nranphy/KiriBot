"""群聊 Agent 的发送工具"""

from collections.abc import Awaitable, Callable
from typing import Annotated

from agents import RunContextWrapper, function_tool
from pydantic import StringConstraints

type SendText = Callable[[str], Awaitable[None]]


@function_tool(failure_error_function=None)
async def send_message(
    ctx: RunContextWrapper[SendText],
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)],
) -> str:
    """向当前群发送一条纯文本消息。只有调用此工具才会在群里发言。"""
    await ctx.context(text)
    return "发送成功"
