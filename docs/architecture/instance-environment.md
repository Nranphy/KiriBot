# Instance 环境变量

本文说明实例独立环境、占位符插值、预览与内部认证。设计理由见[实例环境插值与内部认证](../decisions/0005-实例环境插值与内部认证.md)。

## 配置与创建默认值

Instance 是独立进程运行单元，配置不包含 Gateway 关联字段。`config/instances.json` 的 `env` 保存字符串映射，变量名和用途由实例程序定义。Manager 读取一次继承环境，过滤 `KIRIBOT_ADMIN_TOKEN`，解析并覆盖实例配置。Windows 对名称忽略大小写，重复项以后写入的值为准。省略实例配置的 `env` 等同于空对象。

从模板创建时，后端将以下通用默认值与模板清单的 `default_env` 合并，模板同名值优先。部署请求省略 `env` 或传入 `null` 时使用合并结果；显式提交完整 `env`（包括 `{}`）则直接采用，不补回默认字段。WebUI 选择模板后从服务端取得初始值供用户编辑，没有连接名输入或模板专用填充逻辑。

```json
{
  "HOST": "127.0.0.1",
  "PORT": "{{{port}}}",
  "KIRIBOT_INSTANCE_TOKEN": "{{{instance_token}}}"
}
```

这些变量与用户添加的其他变量没有特殊区别，可以删除、改名或改值。准备和启动时不再合并默认值。配置文件保存原始表达式，解析结果与动态凭据不写回文件。新版 NoneBot2 模板读取 `GATEWAY_URL`、`KIRIBOT_INSTANCE_TOKEN`、`HOST` 和 `PORT`；使用其他变量名时由实例程序自行读取。

## 插值语法

字符串支持零个、一个或多个 `{{{函数:参数,...}}}` 块，可与普通文本混排。无参数函数写作 `{{{port}}}`。块内函数名和参数两端空白被忽略，块外文本原样保留。不支持嵌套、参数引号、逗号转义或任意表达式；未知函数、错误参数和未配对边界会报告变量名与字符位置，不附带原始环境值。替换结果不会再次解析。

| 函数 | 运行结果 | 预览 |
| --- | --- | --- |
| `{{{port}}}` | 本次运行分配的可用端口 | 启动时生成 |
| `{{{instance_id}}}` | 当前实例 ID | 实际值 |
| `{{{instance_token}}}` | 本次运行的实例 Token | 启动时生成，敏感 |
| `{{{manager_url}}}` | Manager HTTP 基础地址 | 实际值 |
| `{{{env:NAME}}}` | 过滤后的继承环境快照中的值 | 敏感，不返回原值 |
| `{{{gateway_url:onebot_v11,napcat}}}` | 内部 OneBot WebSocket 地址 | 实际值 |
| `{{{gateway_url:satori,chronocat}}}` | 内部 Satori 事件 WebSocket 地址 | 实际值 |

`gateway_url` 只接收协议和连接名，直接返回内部地址；认证凭据统一通过 `instance_token` 获取。只有该函数校验连接名存在、协议匹配，不要求连接在线。保存、预览和启动共享此校验；没有引用连接的实例不需要 Gateway 连接配置。Gateway 接入时仍检查身份、路由和外部连接状态。

例如同一变量插入多个地址，或者多个变量共用一个端口：

```json
{
  "INTERNAL_GATEWAY_URLS": "[\"{{{gateway_url:onebot_v11,napcat-1}}}\",\"{{{gateway_url:onebot_v11,napcat-2}}}\"]",
  "PORT": "{{{port}}}",
  "SELF_PORT": "{{{port}}}",
  "SELF_ID": "{{{instance_id}}}"
}
```

插值只负责字符串替换，外层 JSON、数组或其他格式由用户维护。`env` 函数不引用同一份实例配置里其他变量，因此不存在变量间依赖顺序和递归求值。

## 启动上下文与资源

`services/instances/placeholders.py` 集中维护扫描器、结构化片段、只读上下文、函数抽象与实现、求值缓存。所有函数继承 `PlaceholderFunction`，提供 `validate`、`resolve`、`preview`。函数对象不保留实例状态。

每次操作复制继承环境与连接参数快照。上下文仅保存原始 `manager_host` 和 `manager_port`，Manager HTTP 地址与 Gateway WebSocket 地址由对应函数生成；生成时统一处理通配监听地址和 IPv6 主机格式，不保存派生的 Manager URL，也不通过替换 HTTP URL 来构造 WebSocket URL。启动先编译并校验整份环境，只有引用 `port` 时才分配一次端口，再用同一运行上下文解析所有变量。端口探测与实例真正绑定之间存在操作系统资源竞争，不能保证端口持续保留。

同一次准备及启动共用端口、Token、快照与缓存。重复调用按规范化的函数名和参数缓存；返回同一资源的函数从上下文读取，不自行分配。重启签发新 Token，端口重新分配但可能数值相同。单独准备创建独立运行上下文，结束后撤销凭据。

## 内部认证

`InternalAuthService` 管理 Manager 和 Instance 两类身份。主程序每次运行生成 Manager 专用 Token，仅供自身 Bot 连接 Gateway。Bot 在进程内直接调用 Service，不使用 internal HTTP；Bot 管理指令的用户权限检查保留。

实例 Token 每次启动签发，OneBot Bearer、Satori IDENTIFY、Satori HTTP 代理和 internal HTTP 共用认证服务。认证返回实例 ID 与运行 ID。internal HTTP 只接受实例身份。Gateway 内部客户端名称使用 `instance:<实例ID>`；Manager 使用 `manager`，URL 中客户端名称必须与认证身份一致。

停止、自然退出、准备失败或启动失败时撤销凭据并关闭对应运行的 Gateway 订阅。旧 Token 不能建立新连接或访问接口，重启后的身份独立。修改环境变量为普通字符串只改变传入子进程的值，不会改变服务端认可的 Token。实例 ID 可以使用 manager、internal，实例客户端名称带有 instance: 前缀，不会与 Manager 身份或路由混淆。

## 管理 API 与迁移

以下 API 均使用 POST 和管理员认证：

| 路径 | 请求 | 响应 |
| --- | --- | --- |
| `/api/templates/list` | 无 | 模板列表，每个模板的 `default_env` 已由后端合并预设值 |
| `/api/instances/env/get` | `instance_id` | 原始 env |
| `/api/instances/env/preview` | `instance_id`、完整字符串 `value` | 有序 `parts`，每项包含 `value`、`status`、`sensitive` |
| `/api/instances/env/update` | `instance_id`、完整 `env` | 保存后的原始 env |

预览不生成端口或有效 Token。动态片段返回 `value: null`、`status: generated_at_start`；敏感预览不返回实际值。保存时省略的键被移除，下次启动恢复继承环境；空对象清空所有实例覆盖。重启先停止旧实例再解析新环境。

旧配置需要删除顶层 `connection`，将 `instance:port`、`instance:manager_url`、`instance:manager_token` 分别改为 `port`、`manager_url`、`instance_token`；将 `connection:协议,连接名,url` 改为 `gateway_url:协议,连接名`，移除 `connection:...,token` 用法。升级官方模板时将旧的 `GATEWAY_TOKEN`/`MANAGER_TOKEN` 配置统一为 `KIRIBOT_INSTANCE_TOKEN`。已有实例代码不会随模板更新自动改写，需要同步更新其配置读取方式。手写 Gateway URL 需要使用新的 `instance:<ID>` 客户端标识。
