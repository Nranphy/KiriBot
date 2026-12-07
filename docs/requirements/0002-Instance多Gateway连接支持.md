# Instance 多 Gateway 连接支持

状态：实现中

## 文档定位

本文记录 Gateway 与 Instance 连接关系的已确认需求。当前环境变量实现见 [Instance 环境变量](../architecture/instance-environment.md)。

## 已确认要求

- 一套 KiriBot 可以同时接入多个协议端，包括 OneBot v11、Satori，以及同一协议的多个连接和账号。
- 用户通过 Instance 环境变量控制其接入的 Gateway 连接。变量名称、格式和读取方式由 Instance 定义。
- Instance 根据自己的框架和适配器能力接入连接，并满足所接入连接的协议要求。
- 产品层面不设置 Instance 接入账号的数量上限，实际能力取决于 Instance 实现、协议端与运行资源。
- Gateway 将某个来源的事件分发给已接入该来源的 Instance。多个 Instance 接入同一来源时均可收到事件并处理。
- 协议连接与机器人账号分别表达接入通道和平台身份，一个协议连接可能承载多个账号。
- 用户可通过调整连接环境变量和 Instance 自身配置维护账号与机器人功能的关联。
- 所有受管 Instance 部署在 Manager 本地目录，统一使用 KiriBot 的管理面数据。

## 当前差距

Gateway 已按连接名管理多个外部连接。Instance 已移除顶层 `connection` 字段，环境字符串可以包含多个占位块，按参数引用多条 OneBot v11 或 Satori 事件连接。仅在解析 gateway_url 占位符时校验连接名和协议。Gateway 与 internal HTTP 已统一使用实例运行身份。当前 NoneBot2 模板也只注册 OneBot v11 Adapter。

参数插值与内部身份基础已实现；同一个真实 Instance 同时接入多协议的端到端验收尚未完成，因此本需求不标记为已完成。

## 验收条件

- 一套 KiriBot 可同时配置并连接 OneBot v11 与 Satori 协议端。
- 多条 OneBot v11 连接可独立工作，事件保持正确的来源信息。
- 支持相应协议的同一个本地 Instance 可通过环境变量接入多个 Gateway 连接。
- 多个 Instance 接入同一来源时，各自都能收到该来源事件。
- Instance 发出的平台 API 调用经对应来源转发，响应返回发起方。
- 用户自定义环境变量名与框架选择不会被 Manager 固定为官方模板的约定。

## 已确定的配置调整

顶层 `connection` 已移除，已有配置需删除该字段，连接通过环境变量指定。

## 待确定事项

Satori 除事件 WebSocket URL 外，是否增加框架所需的 API 基址等便捷属性。
连接环境修改在下次实例启动生效，端口和 Token 在同一次准备及启动中保持一致。

## 本次实现验证

Manager 测试覆盖多块插值、多连接参数、启动资源幂等性、统一内部认证、实例退出撤销以及 OneBot/Satori 身份匹配。模板仍由自身适配器能力决定实际连接数量和协议支持。
