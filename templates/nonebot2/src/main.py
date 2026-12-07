"""Instance 启动入口"""

import nonebot
from nonebot.adapters.onebot.v11 import Adapter

from config import InstanceSettings, get_instance_settings


def initialize_nonebot(settings: InstanceSettings) -> None:
    """初始化 NoneBot2，并注册 OneBot v11 Adapter"""
    nonebot.init(
        _env_file=(),
        driver='~fastapi+~httpx+~websockets',
        log_level=settings.log_level,
        command_start={'/'},
        host=settings.host,
        data_dir=settings.data_dir,
        port=settings.port,
        onebot_v11_ws_urls={settings.gateway_url},
        onebot_v11_access_token=settings.kiribot_instance_token,
    )
    nonebot.get_driver().register_adapter(Adapter)


def main() -> None:
    """初始化插件和 Adapter，并启动 Instance"""
    settings = get_instance_settings()
    initialize_nonebot(settings)
    nonebot.load_plugin("plugins.echo")
    if (
        settings.openai_model is not None
        and nonebot.load_plugin("plugins.roleplay_agent") is None
    ):
        raise RuntimeError("无法加载 roleplay_agent 插件")
    nonebot.run()


if __name__ == "__main__":
    main()
