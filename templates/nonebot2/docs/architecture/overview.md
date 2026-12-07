# NoneBot2 模板

## 文档定位

本文维护 KiriBot 官方 NoneBot2 模板的当前结构、配置归属与插件入口。模板专属文档见[模板文档导航](../README.md)，项目共通规则见[开发规范](../../../../docs/standards/development.md)。Manager 注入环境变量的方式见 [Instance 环境变量](../../../../docs/architecture/instance-environment.md)。

## 应用结构与配置

NoneBot2 模版的应用代码位于 `templates/nonebot2/src/`。`main.py` 是 Instance 的启动入口，负责使用实例配置初始化 NoneBot2、注册 OneBot v11 适配器并加载业务插件。业务插件位于 `plugins/`，模版测试位于 `templates/nonebot2/tests/`，其中 `plugins/` 存放业务插件测试及其 NoneBot 初始化配置。

`config.py` 中的 `InstanceSettings` 统一管理 Gateway 连接、运行参数、数据目录和可选的 OpenAI 接入配置。启动入口与插件共享同一份实例配置，角色插件专属参数由插件自己的 `config.py` 维护。`plugins/roleplay_agent/` 分别处理群聊触发、Agent Loop 和消息发送工具。插件启动时将代码内置的群聊规则和 Instance 数据目录下 `roleplay_agent/SOUL.md` 的角色设定依次封装为 `AGENTS.md` 和 `SOUL.md` 两个块，拼成一条系统提示词。缺少 `SOUL.md` 时使用插件内置的默认人设“雾子 Kirico”。数据目录默认位于实例根目录下的 `data/`。

## 准备脚本

`scripts/prepare.py` 在当前 Instance 根目录执行 `uv sync --locked`。官方模板配置在部署时将该脚本与代码一并复制，初次和后续准备均调用 Instance 内的脚本。部署规则见[模板部署与准备](../../../../docs/architecture/templates.md)。

## 连接与内部身份

模板读取 `GATEWAY_URL` 作为 OneBot v11 地址，使用 `KIRIBOT_INSTANCE_TOKEN` 作为 Adapter 凭据；不再读取 `GATEWAY_TOKEN`。Manager 创建默认环境提供 HOST、PORT、KIRIBOT_INSTANCE_TOKEN，Gateway 地址需要在模板清单的 default_env 或创建时的 env 中配置，用户可在通用 env 编辑器中修改。旧实例升级模板代码时需同步迁移环境变量，实例副本不会自动随模板更新。
