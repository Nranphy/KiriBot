# Instance 环境变量

本文说明当前 Instance 环境变量的保存、解析和生效方式。

环境变量的名称、格式和用途由 Instance 自行定义，Manager 负责保存字符串映射、解析支持的占位符并传入子进程。NoneBot2 模板使用的变量名属于该模板的约定。核心程序的启动参数在根目录 `.env` 或进程环境中配置，Instance 的独立覆盖值保存在 JSON 的 `env` 中。

在 `config/instances.json` 的实例条目中设置 `env` 字符串映射。子进程继承 Manager 的进程环境，过滤掉 `KIRIBOT_ADMIN_TOKEN`，再应用实例配置。Windows 对变量名忽略大小写，重复键以后写入的值为准。省略 `env` 等同于空对象。

NoneBot2 模板直接读取 `GATEWAY_URL`、`GATEWAY_TOKEN`、`PORT` 等环境变量。已有实例升级时，请将实例配置中的变量名与新版模板对齐。

值可以是普通字符串（包括空字符串），也可以是占满整个值的占位符：

- `{{{env:NAME}}}` 读取过滤后的 Manager 环境。源变量缺失时解析失败。
- `{{{connection:onebot_v11,napcat,url}}}` 返回实例的 Gateway 地址，最后一个参数也可以是 `token`。连接名须与实例的 `connection` 一致。
- `{{{instance:manager_url}}}` 返回 Manager 地址。`{{{instance:port}}}` 和 `{{{instance:manager_token}}}` 使用同一次启动的端口和凭据。

升级已有实例时，将 [示例](../../config/instances.example.json) 中所需的五个变量复制到实例的 `env`，并替换连接名。Manager 根据这些显式配置注入运行参数。

管理员 API 使用 POST 和现有的管理员认证：

| 路径 | JSON 请求字段 | 响应 |
| --- | --- | --- |
| `/api/instances/env/get` | `instance_id` | 实例 ID 和原样保存的 `env` |
| `/api/instances/env/preview` | `instance_id`、`method`、字符串数组 `args` | 解析所得的 `value`。启动时生成的值返回 `null` 和状态 `generated_at_start` |
| `/api/instances/env/update` | `instance_id`、完整的 `env` | 保存后的实例 ID 和 `env` |

预览可直接使用未保存的参数。保存时省略的键会从该实例的配置中移除，下一次启动时恢复继承。传入空对象可清空覆盖。重启先停止实例再解析配置。

当前连接占位符只支持 Instance 的单个 OneBot v11 连接。通过环境变量接入多个 Gateway 连接的已确认需求见 [Instance 多 Gateway 连接支持](../requirements/0002-Instance多Gateway连接支持.md)。

模板部署和重新准备也使用同一环境构造逻辑，并分配本次操作的端口与 Instance Token。单独准备结束后 Token 失效。每次启动前都会准备，准备脚本与随后运行的常驻进程共用本次分配的端口和 Token，准备失败时撤销 Token。详见[模板部署与准备](templates.md)。
