# 模板部署与准备

## 文档定位

本文说明当前模板配置、Instance 部署、准备与日志管理。需求及范围见[官方模板列表与 Instance 创建](../requirements/0003-官方模板列表与Instance创建.md)。

## 配置入口

Manager 使用 `config/template.json` 保存模板列表，可通过 `KIRIBOT_TEMPLATE_CONFIG_PATH` 修改位置。首次构造模板服务时创建缺失的配置，默认包含 NoneBot2 预设；初始化只校验配置结构。已有配置按文件内容加载，手动编辑后重启 Manager 生效。可参考[模板配置示例](../../config/template.example.json)。

`source` 按 `type` 区分结构。`preset` 使用 `template_name` 定位当前项目的 `templates/<名称>/`，`local` 使用 `path` 指定本地目录，相对路径从项目根目录解析。`git` 使用 `url`，当前部署会返回暂不支持。

`default_env` 是模板默认环境的字符串映射，省略时为空对象。模板可提供未补齐的占位符，例如 `{"GATEWAY_URL": "{{{gateway_url:onebot_v11,}}}"}`。列表返回时保留原文；空参数在预览和运行解析时明确报错，用户必须自行补齐连接名。通用代码不推断连接名。

`prepare.command` 是准备脚本的调用参数数组，默认省略；`prepare.timeout_seconds` 默认 600 秒。`run.command` 是必填启动命令。命令直接按参数数组执行，工作目录为 Instance 根目录。

## 部署与独立配置

部署请求指定模板、Instance ID、名称和自定义环境变量，可单独选择部署后启动和随 Manager 自动启动，两个选项默认均关闭。准备超时可在部署时覆盖。后端将通用 HOST、PORT 和 KIRIBOT_INSTANCE_TOKEN 默认值与模板的 `default_env` 合并，模板同名值优先。部署请求省略 env 或传入 null 时采用合并结果；显式提交 env（包括空对象）完整替代默认值，后续准备和启动不补回被删除项。WebUI 选择模板后只展示后端返回的环境供用户编辑，不生成协议地址或合并默认项。

Manager 检查来源目录、目标冲突与 Git 可用性，然后复制代码到 `instances/<ID>/`。复制排除所有 `.git` 文件与目录，保留其他文件；相对符号链接的目标必须位于来源目录内且存在，并且不会因 Git 元数据排除而失效。绝对符号链接、失效链接及指向来源目录外的链接会导致部署失败。

复制完成后，Manager 将准备入口、超时、启动命令和环境变量保存到 Instance JSON，`template_id` 记录模板来源。随后在 Instance 目录初始化 Git 仓库并执行准备脚本。当前创建独立 Git 仓库，初始提交由用户自行决定。

每次手动启动、重启和随 Manager 自动启动，都先执行 Instance 自己的准备脚本，成功后再创建常驻进程。准备失败时本次启动中止，修正后再次启动会重新准备。创建后修改模板只影响新部署的 Instance。

部署后选择立即启动时，由启动流程执行一次准备。选择仅部署时仍执行一次准备，之后每次启动再次执行。

复制失败时可能留下尚未登记的目录，操作日志记录失败原因。用户检查并处理该目录后可重新部署；已登记的 Instance 可通过重新准备恢复。配置保存失败会报告失败并保留目录供排查。

## 重新准备与环境

“重新准备”要求 Instance 已停止，读取 Instance 配置中的 `prepare` 和目录中的脚本。模板无需继续存在。用户可修改 Instance 的脚本和配置后重试；手动修改 JSON 后需要重启 Manager 加载。

准备和启动共用环境变量构造逻辑，继承 Manager 进程环境、过滤管理员 Token、应用 Instance 覆盖值并解析占位符。单独准备的 Token 在操作结束时撤销。启动前准备与随后运行的进程共用本次分配的端口和 Token，准备失败时撤销 Token，运行后在进程停止时撤销。环境变量规则见 [Instance 环境变量](instance-environment.md)。

准备超时只约束准备脚本，常驻启动进程保持原有生命周期管理。超时、取消或失败时清理准备进程；同一个 Instance 在部署或准备期间禁止启动及修改环境变量，其他 Instance 仍可操作。

## 管理入口与日志

所有接口均使用管理员 Bearer Token 和 POST 方法。部署及准备接口立即返回后台操作 ID，长任务通过轮询查询，避免请求等待完整安装过程。

| 路径 | 请求内容 | 结果 |
| --- | --- | --- |
| `/api/templates/list` | 空对象 | 按 ID 返回模板配置。 |
| `/api/templates/deploy` | `template_id`、`instance_id`、`name`，可选 `env`、`prepare_timeout_seconds`、`start`、`auto_start` | HTTP 202 和操作状态。 |
| `/api/instances/prepare` | `instance_id` | HTTP 202 和重新准备操作状态。 |
| `/api/instances/start/submit`、`/api/instances/restart/submit` | `instance_id` | HTTP 202，后台准备并启动或重启。 |
| `/api/templates/operations/status` | `operation_id` | 阶段、状态、错误及日志位置。 |
| `/api/templates/operations/log` | `operation_id` | 最近 64 KiB 日志文本。 |

WebUI 的“模板部署”页面加载模板并提交部署，“实例管理”提供后台启动、重启和重新准备入口。操作状态及日志显示在控制台中。同步 HTTP 启动和重启接口已删除，只保留带 `/submit` 的后台操作接口；Bot 直接调用 Instance Service。命令行可使用这些 HTTP API，管理员 Token 放入 Authorization 请求头。

日志默认存入项目根目录 `log/<操作ID>.log`，首行记录 Instance ID。`KIRIBOT_LOG_DIRECTORY` 可改变日志目录。准备和 Git 初始化命令显式传入实际签发的实例 Token 进行脱敏，不依赖用户选择的环境变量名；同时按名称包含 token、secret、password 或 key 的变量识别其他敏感值。脚本仍应避免输出编码或转换后的凭据。

后台操作状态保存在当前 Manager 进程内，重启后通过日志文件排查历史操作。Instance JSON 保存准备入口和超时，每次启动依据本次准备结果决定是否创建常驻进程。Bot 直接启动与自动启动的准备输出保存到 `log/<Instance ID>-<随机ID>.log`，错误信息包含日志位置。
