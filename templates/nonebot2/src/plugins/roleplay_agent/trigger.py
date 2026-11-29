"""OneBot v11 群聊唤醒入口"""

from collections.abc import Callable

from agents import AgentsException
from nonebot import logger, on_message
from nonebot.adapters.onebot.v11 import Bot, GroupMessageEvent, Message, MessageSegment
from nonebot.exception import AdapterException
from openai import OpenAIError

from .agent import RoleplayAgent


async def is_group_user(bot: Bot, event: GroupMessageEvent) -> bool:
    """唤醒来自其他用户的群消息"""
    return str(event.user_id) != bot.self_id


def register_trigger(get_agent: Callable[[], RoleplayAgent]) -> None:
    """注册先于业务命令运行的非阻断群聊触发器"""
    matcher = on_message(rule=is_group_user, priority=1, block=False)

    @matcher.handle()
    async def handle(bot: Bot, event: GroupMessageEvent) -> None:
        """绑定发送目标，将用户文字及非文字消息类型交给 Agent"""
        parts: list[str] = []
        mentioned = False
        for segment in event.original_message:
            if segment.type == "at":
                target = str(segment.data.get("qq"))
                if target == bot.self_id:
                    mentioned = True
                    parts.append("[@你]")
                else:
                    parts.append(f"[@{target}]")
            elif segment.type == "text":
                parts.append(str(segment.data["text"]))
            else:
                parts.append(f"[{segment.type}]")
        content = "".join(parts)
        sender = event.sender.card or event.sender.nickname or str(event.user_id)

        async def send(text: str) -> None:
            await bot.send_group_msg(
                group_id=event.group_id, message=Message(MessageSegment.text(text))
            )

        try:
            agent: RoleplayAgent = get_agent()
            await agent.handle(
                (bot.self_id, event.group_id),
                f"{sender}（{event.user_id}）：{content}",
                send,
                mentioned=mentioned,
            )
        except (
            AgentsException,
            OpenAIError,
            AdapterException,
            TimeoutError,
            ValueError,
        ) as exc:
            logger.warning(
                "群聊 Agent 运行失败，群号={}，异常类型={}",
                event.group_id,
                type(exc).__name__,
            )
