import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, call

import httpx2 as httpx
import nonebot
import pytest
from nonebot.adapters.onebot.v11 import (
    Adapter,
    Bot,
    GroupMessageEvent,
    PrivateMessageEvent,
)
from nonebot.message import handle_event
from openai import AsyncOpenAI
from plugins import roleplay_agent
from plugins.roleplay_agent.agent import RoleplayAgent
from plugins.roleplay_agent.const import AGENTS_PROMPT, DEFAULT_SOUL
from plugins.roleplay_agent.prompt import load_prompt


def response(
    arguments: str | None = None, *, content: str = "__NO_REPLY__"
) -> httpx.Response:
    message: dict[str, object] = {"role": "assistant", "content": content}
    if arguments is not None:
        message["tool_calls"] = [
            {
                "id": "first",
                "type": "function",
                "function": {"name": "send_message", "arguments": arguments},
            }
        ]
    return httpx.Response(
        200,
        json={
            "id": "test",
            "model": "test",
            "created": 0,
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": message,
                    "finish_reason": "tool_calls" if arguments is not None else "stop",
                }
            ],
        },
    )


@pytest.mark.parametrize("final_text", ["__REPLY_COMPLETE__", "补充一句"])
def test_tool_reply_suppresses_final_text(final_text: str) -> None:
    requests: list[httpx.Request] = []
    send = AsyncMock()

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return response('{"text":" 你好 "}', content="内部文字")
        return response(content=final_text) if len(requests) == 2 else response()

    async def chat() -> None:
        async with AsyncOpenAI(
            api_key="test",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)),
        ) as client:
            agent = RoleplayAgent(client, "test", "角色", 4)
            await agent.handle(("bot", 1), "问题", send)
            await agent.handle(("bot", 2), "另一群", send)
            assert list(agent.sessions[("bot", 1)].history) == [
                {"role": "user", "content": "问题"},
                {"role": "assistant", "content": "你好"},
            ]

    asyncio.run(chat())
    send.assert_awaited_once_with("你好")
    first, second, third = (json.loads(request.content) for request in requests)
    assert first["tools"][0]["function"]["strict"] is True
    assert second["messages"][-2]["tool_calls"] == [
        {
            "type": "function",
            "id": "first",
            "function": {"name": "send_message", "arguments": '{"text":" 你好 "}'},
        }
    ]
    assert second["messages"][-1] == {
        "role": "tool",
        "tool_call_id": "first",
        "content": "发送成功",
    }
    assert third["messages"] == [
        {"role": "system", "content": "角色"},
        {"role": "user", "content": "另一群"},
    ]


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("刚才聊到哪儿了？", ["刚才聊到哪儿了？"]),
        (
            "第一行\n第二行\n\n\n\n另一条\r\n\r\n__REPLY_COMPLETE__",
            ["第一行\n第二行", "另一条"],
        ),
    ],
)
def test_final_text_is_sent_and_recorded(output: str, expected: list[str]) -> None:
    send = AsyncMock()

    async def chat() -> None:
        transport = httpx.MockTransport(lambda _: response(content=output))
        async with AsyncOpenAI(
            api_key="test", http_client=httpx.AsyncClient(transport=transport)
        ) as client:
            agent = RoleplayAgent(client, "test", "角色", 4)
            await agent.handle(("bot", 1), "问题", send)
            assert list(agent.sessions[("bot", 1)].history)[1:] == [
                {"role": "assistant", "content": text} for text in expected
            ]

    asyncio.run(chat())
    assert send.await_args_list == [call(text) for text in expected]


def test_extra_group_id_is_ignored() -> None:
    send = AsyncMock()

    async def chat() -> None:
        replies = iter([response('{"text":"你好","group_id":2}'), response()])
        transport = httpx.MockTransport(lambda _: next(replies))
        async with AsyncOpenAI(
            api_key="test", http_client=httpx.AsyncClient(transport=transport)
        ) as client:
            agent = RoleplayAgent(client, "test", "角色", 4)
            await agent.handle(("bot", 1), "问题", send)
            assert agent.sessions[("bot", 1)].history[-1] == {
                "role": "assistant",
                "content": "你好",
            }

    asyncio.run(chat())
    send.assert_awaited_once_with("你好")


def test_group_cooldown_and_latest_history() -> None:
    requests: list[tuple[float, list[dict[str, str]]]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(
            (asyncio.get_running_loop().time(), json.loads(request.content)["messages"])
        )
        return response()

    async def chat() -> None:
        send = AsyncMock()
        async with AsyncOpenAI(
            api_key="test",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)),
        ) as client:
            agent = RoleplayAgent(client, "test", "角色", 4)
            group = ("bot", 1)
            await agent.handle(group, "首条", send)
            pending = asyncio.create_task(agent.handle(group, "等待冷却", send))
            await asyncio.sleep(0)
            for i in range(105):
                await agent.handle(group, str(i), send)
            assert len(requests) == 1
            # 连续两次直接提及均可在普通消息的冷却期间运行。
            await agent.handle(group, "第一次提及", send, mentioned=True)
            await asyncio.sleep(0.25)
            await agent.handle(group, "第二次提及", send, mentioned=True)
            assert len(requests) == 3
            await agent.handle(group, "最新消息", send)
            await pending
            assert len(requests) == 4
            assert requests[-1][0] - requests[-2][0] >= 4.9
            assert [m["content"] for m in requests[-1][1]] == [
                "角色",
                *(str(i) for i in range(58, 105)),
                "第一次提及",
                "第二次提及",
                "最新消息",
            ]

    asyncio.run(chat())


def test_group_trigger_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = Bot(Adapter(nonebot.get_driver()), "42")
    agent = AsyncMock()
    monkeypatch.setattr(roleplay_agent, "agent", agent)
    base = {
        "time": 1,
        "self_id": 42,
        "post_type": "message",
        "message_id": 1,
        "user_id": 7,
        "message": "你好",
        "raw_message": "你好",
        "font": 0,
        "sender": {"nickname": "用户"},
        "sub_type": "normal",
    }
    group = dict(base, message_type="group", group_id=123)

    async def dispatch() -> None:
        await handle_event(
            bot,
            PrivateMessageEvent.model_validate(
                dict(base, message_type="private", sub_type="friend")
            ),
        )
        await handle_event(
            bot, GroupMessageEvent.model_validate(dict(group, user_id=42))
        )
        await handle_event(bot, GroupMessageEvent.model_validate(group))
        for target in ("123", "all", "42"):
            message = [{"type": "at", "data": {"qq": target}}]
            await handle_event(
                bot, GroupMessageEvent.model_validate(dict(group, message=message))
            )

    asyncio.run(dispatch())
    calls = agent.handle.await_args_list
    assert [call.kwargs["mentioned"] for call in calls] == [False, False, False, True]
    assert calls[0].args[:2] == (("42", 123), "用户（7）：你好")
    assert calls[-1].args[1] == "用户（7）：[@你]"


def test_load_prompt(tmp_path: Path) -> None:
    assert load_prompt(tmp_path).endswith(f"\n{DEFAULT_SOUL}\n</SOUL.md>")
    path = tmp_path / "roleplay_agent" / "SOUL.md"
    path.parent.mkdir()
    path.write_text("你是小桐。\n说话简短。\n", encoding="utf-8-sig")
    assert load_prompt(tmp_path) == (
        '<AGENTS.md description="系统提示词">\n'
        f"{AGENTS_PROMPT}\n</AGENTS.md>\n"
        '<SOUL.md description="灵魂提示词，你应该尽可能遵守这里的人格特点进行回复。">\n'
        "你是小桐。\n说话简短。\n</SOUL.md>"
    )
