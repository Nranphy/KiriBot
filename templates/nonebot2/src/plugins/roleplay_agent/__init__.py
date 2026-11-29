"""群聊角色 Agent 插件及其资源生命周期"""

import asyncio

from nonebot import get_driver
from openai import AsyncOpenAI

from config import get_instance_settings

from .agent import RoleplayAgent
from .config import RoleplayAgentSettings
from .prompt import load_prompt
from .trigger import register_trigger

driver = get_driver()
agent: RoleplayAgent | None = None


@driver.on_startup
async def start_agent() -> None:
    """校验配置与系统提示词，创建实例共享的异步客户端"""
    global agent
    instance = get_instance_settings()
    if instance.openai_api_key is None or instance.openai_model is None:
        raise RuntimeError("角色 Agent 需要 OpenAI 接入配置")
    plugin = RoleplayAgentSettings()
    prompt = await asyncio.to_thread(load_prompt, instance.data_dir)
    client = AsyncOpenAI(
        base_url=str(instance.openai_base_url),
        api_key=instance.openai_api_key.get_secret_value(),
        max_retries=0,
    )
    agent = RoleplayAgent(client, instance.openai_model, prompt, plugin.max_rounds)


@driver.on_shutdown
async def stop_agent() -> None:
    """关闭插件持有的模型服务连接"""
    global agent
    if agent is not None:
        await agent.client.close()
        agent = None


def get_agent() -> RoleplayAgent:
    """返回已启动的实例级 Agent"""
    if agent is None:
        raise RuntimeError("角色 Agent 尚未启动")
    return agent


register_trigger(get_agent)
