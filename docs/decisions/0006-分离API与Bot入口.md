# 分离 API 与 Bot 入口

状态：已接受
记录日期：2026-12-07

## 背景

原 Controller 路由模块同时声明 HTTP 接口和 Bot matcher，导入 API 时会注册指令，迫使应用工厂提前初始化 NoneBot。两种入口的依赖也集中在同一目录。

## 决策

- `controller/api/` 导出 HTTP/WebSocket router，`controller/bot/` 通过模块导入注册 matcher。两者分别维护自己的 dependencies，调用共同的业务服务，不相互导入入口代码。
- `controller/app.py` 保留 `create_app()`、`initialize_nonebot()` 和 `manager_lifespan()`。应用工厂依次配置日志、创建 FastAPI、挂载路由。
- lifespan 先检查工具、启动服务并登记清理，再初始化 NoneBot、注册适配器、导入 matcher，并通过 AsyncExitStack 管理 NoneBot 生命周期。
- WebUI 放在同级 `controller/webui.py`，独立挂载，不归入 `/api`。
- 一个进程只运行一套 Manager 的一次完整生命周期。暂不调整端口就绪和连接重试机制。

## 备选方案

保留混合入口模块并在创建应用时初始化 NoneBot，可以维持原行为，但无法解除 API 导入对 Bot 初始化的依赖，未采用。

## 后果

API 路由可以在未初始化 NoneBot 时组装。Bot 测试需要进入应用生命周期或显式准备框架，不能再假定调用 `create_app()` 就注册了 matcher。模块导入具有进程缓存，不将再次导入作为生产环境重启机制。NoneBot 生命周期进入失败时的部分资源清理由框架实现负责，AsyncExitStack 仅在成功进入后登记其退出操作。

当前实现见[总体架构](../architecture/overview.md)。既有 API 前缀和 WebUI 路由规则继续遵循[决策 0004](0004-统一API前缀与前端路由挂载.md)。
