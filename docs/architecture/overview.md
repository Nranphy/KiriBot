# KiriBot 总体架构与目录结构

## 文档定位

本文说明 Manager、Gateway 与 Instance 的运行边界、通信方式，以及这些职责在仓库中的位置。产品定位与用户视角的整体架构图见[项目背景](project-overview.md#项目架构)。

## 运行架构

Manager 是常驻主应用，Controller、Gateway 和管理服务运行在同一进程内。Instance 在独立进程中运行，业务插件由 Instance 的机器人框架加载。普通用户通过聊天平台使用机器人，管理员通过 Bot 指令或 HTTP API 管理同一套应用。

| 路径 | 组件如何协作 |
| --- | --- |
| 用户消息与回复 | 外部协议端把平台事件交给 Gateway，Gateway 将事件转发给已连接的客户端。Instance 处理业务，并通过 Gateway 调用平台 API 发送回复。 |
| 管理操作 | 聊天中的管理指令经 Gateway 到达 Controller，HTTP 管理请求直接到达 Controller。两个入口调用相同的管理服务。Instance 停止后，管理员仍可通过 Manager 管理 Instance。 |

### 配置与数据归属

一套 KiriBot 使用同一份管理数据库。外部协议端、机器人账号和 Instance 的增加沿用这套用户记录与权限管理。Instance 自行维护插件业务及其数据，Manager 提供进程管理、协议接入、配置和通用能力。

| 位置 | 职责 |
| --- | --- |
| 根目录 `.env` 与进程环境变量 | 核心程序运行参数，包括配置文件位置、日志等级、管理员 Token、监听地址和端口。 |
| JSON 配置文件 | 用户可手动编辑的 Gateway、Instance 和权限配置。WebUI 配置操作通过 Manager 保存到对应文件。当前已提供 Instance 环境变量更新接口，完整配置管理见需求文档。 |
| 管理数据库 | 统一保存用户、群聊、数据库权限记录等业务数据，通过应用接口维护，通常无需手动编辑。 |
| `instances/<ID>/` | 本地 Instance 的代码、独立运行环境和自行维护的业务数据。 |

JSON 配置与数据库按数据职责划分。当前超级管理员和黑名单属于权限 JSON 配置，其他授权记录保存在数据库。

管理员 Token 可留空，KiriBot 仍可启动；此时管理 API 返回“尚未配置管理 Token”，WebUI 登录不可用。用户配置 Token 后可使用管理入口。

Instance 当前由 Manager 管理本机 `instances/` 下的目录，代码可从模板复制或由用户自行准备。官方模板列表、从模板部署与重新准备见[模板部署与准备](templates.md)。

### Gateway 与协议接入

外部协议端和 Instance 均连接 Manager 内的 Gateway。Controller 的 Bot 适配器也作为内部客户端接入。Gateway 用连接名区分外部通道，用客户端标识区分内部调用方，保留各协议的事件格式与请求语义。

| 协议 | 外部接入 | 内部通信 |
| --- | --- | --- |
| OneBot v11 | 支持 Universal WebSocket 正向与反向连接。 | Controller 或 Instance 连接内部 WebSocket。Gateway 转发事件，并将 Action 响应送回发起请求的客户端。 |
| Satori | Gateway 主动连接外部服务的事件流。 | 内部客户端订阅事件，并通过 Gateway 代理调用 Satori HTTP API。 |

Gateway 以连接名分别管理多个外部连接，同一协议可以配置多条连接。Instance 对接时应满足所接入连接的协议要求。受管 Instance 通过环境变量指定连接，不再声明顶层 `connection`；多协议连接需求见[对应需求](../requirements/0002-Instance多Gateway连接支持.md)。

外部连接配置需声明聊天平台，当前支持 QQ。Manager 启动时生成自身 Bot 专用令牌；每次 Instance 运行另行签发实例令牌，Gateway 与 internal 接口共用 `InternalAuthService` 验证身份。外部连接中断时，Gateway 关闭该通道对应的内部连接，由客户端适配器重连；离线期间的事件不会补发。

### 管理服务与 Instance

Manager 使用 `instances` 对象的键名作为 Instance ID 和工作目录名。例如，键名 `music` 对应 `instances/music/`。管理员可从模板部署 Instance，也可手动准备该目录并在 `config/instances.json` 登记 Instance、启动命令和环境变量。

Manager 在 Instance 服务首次构造时读取配置并完成 Pydantic 校验。每次启动，包括手动启动、重启和 `auto_start` 自动启动，都先执行 Instance 的准备脚本，成功后再执行启动命令。部署目录和环境变量占位符在启动该 Instance 时校验；仅 `gateway_url` 占位函数校验连接名和协议，不对实例做全局 Gateway 关联校验。单个 Instance 自动启动失败时记录原因并继续启动其他 Instance，手动启动失败时由管理入口返回错误。模版目录不会触发 Instance 初始化。

Gateway 从平台事件中提取用户和群聊信息，通过队列异步写入数据库，使存储故障不阻断消息转发。用户由内部 ID 标识，平台身份按平台名与平台用户 ID 关联。权限服务优先检查配置中的黑名单和超级管理员，再按群聊范围、有效期及权限优先级计算数据库授权。

Bot `/health` 命令公开可用，其他管理指令要求调用者的最终权限为 `SUPERADMIN`。HTTP 管理入口通过管理员 Bearer Token 鉴权；`GET /api/health` 是公开健康检查，仅返回服务状态。

## 目录结构

下表列出当前仓库的主要目录。新增文件时先确定由哪个进程使用，再按职责放入对应模块。

| 位置 | 存放内容 |
| --- | --- |
| `Dockerfile`、`docker-compose.yml` | Manager、WebUI 和官方模板的一体化镜像及部署配置。在 Node.js 阶段构建前端，再将产物复制到 Python 运行阶段；运行镜像包含 Git 和模板代码，排除本地依赖与敏感配置。仓库根目录运行 `docker compose up -d --build`，默认通过 `127.0.0.1:8000` 访问。配置、实例和数据分别使用 Docker 命名卷 `config`、`instances` 和 `data`，挂载到容器的 `/app/config`、`/app/instances` 和 `/app/data`；实际存储位置由 Docker 管理。 |
| `src/kiribot/` | Manager 应用包，`__main__.py` 为进程入口。仓库根目录的 `pyproject.toml` 和 `uv.lock` 管理其依赖。 |
| `config/` | Gateway、Instance 和模板列表的配置示例。Manager 的环境变量示例位于根目录 `.env.example`。 |
| `webui/` | React 管理控制台，使用 Less 管理样式。在该目录执行 `pnpm install --frozen-lockfile` 和 `pnpm dev`。开发服务器保留 `/api/` 前缀代理到 Manager（默认 `http://127.0.0.1:8000`，可通过 `KIRIBOT_MANAGER_URL` 修改）。生产构建在 Dockerfile 中直接执行 `pnpm --dir webui build`，Manager 提供 `dist/` 中的文件及同源 `/api/` 管理接口，不再提供旧的无前缀接口。 |
| `templates/nonebot2/` | NoneBot2 模版，维护源码、依赖和测试。 |
| `log/` | 模板部署与准备日志，可通过核心环境变量调整位置。 |
| `instances/` | 本机部署的 Instance 工作目录，由管理员准备并独立维护。 |
| `tests/manager/` | Manager 的管理入口、服务及协议通信测试。 |
| `docs/` | [文档导航](../README.md)；`standards/` 维护长期规范，`architecture/` 描述当前系统，`requirements/` 记录需求，`decisions/` 保存决策理由。 |

### 管理前端

前端位于 `webui/src/`。`main.jsx` 挂载 React 应用，`App.jsx` 按会话显示统一登录入口或工作台。`pages/LoginPage.jsx` 接收管理员 Token，连接成功后进入运行概览，通过左侧导航切换页面；断开连接后返回入口。`components/` 存放工作台布局、产品标识和公共按钮，`features/` 按实例和权限组织业务组件，`hooks/useManager.js` 管理会话与实例快照，`api.js` 封装 HTTP 请求。公共样式由 `console.less` 管理。

### Manager 模块归属

Manager 在 `src/kiribot/` 下先按层组织，各层内部再按业务领域拆分。管理请求通常由 Controller 调用 Service，再由 Service 调用 Client 访问数据库或子进程。

| 位置（相对应用包） | 职责与放置约定 |
| --- | --- |
| `controller/` | `app.py` 统一负责创建 Manager 应用、初始化 NoneBot 适配器及管理生命周期：按依赖顺序启动资源单例、逆序关闭，并管理未挂载的 NoneBot 应用生命周期。两个应用初始化后，`app.py` 中的 `mount_controllers()` 注册管理指令并挂载路由。`routes/health.py` 独立提供公开 HTTP 健康检查和无需管理员权限的 Bot `/health` 命令；`routes/admin/` 按领域组织受保护的 HTTP 管理接口、Bot 管理指令及对外请求响应模型。`routes/gateway/` 统一挂载协议端点。`dependencies/auth.py` 集中维护管理 API 认证、Instance 内部 API 身份与 Bot 权限依赖，函数文档字符串注明适用入口；`dependencies/database.py` 提供数据库会话依赖。 |
| `services/` | 按领域组织业务规则。`instances/` 负责 Instance 生命周期，`users/` 负责身份记录，`permissions/` 负责授权与有效权限计算。 |
| `services/gateway/` | 协调外部会话、内部订阅和传输。OneBot v11 与 Satori 的会话处理、协议路由和事件提取分别放在 `onebot11/`、`satori/` 中。 |
| `clients/` | 封装可供服务复用的底层访问。`database.py` 维护数据库连接和 ORM 模型，`process.py` 封装子进程操作。协议专用客户端随对应 Gateway 协议实现维护。 |
| `models/` | 按领域组织配置与内部业务模型，包括 Instance 状态、用户身份及权限类型。 |
| `infra/` | 维护应用运行所需的配置加载、日志和浏览器环境。 |

### 模版与 Instance 入口

官方模板专属文档在对应模板根部的 `docs/` 下维护，共通规范引用项目根目录文档。当前 NoneBot2 模板的应用入口、配置归属与插件结构见 [NoneBot2 模板](../../templates/nonebot2/docs/architecture/overview.md)。

### 浏览器运行环境

`check_playwright()`、`screenshot_html()` 和 `configure_logging()` 在函数内部通过 `get_settings()` 读取配置。浏览器检查与 HTML 截图默认使用 `KIRIBOT_PLAYWRIGHT_TIMEOUT`，默认 30 秒，配置值必须大于零且不超过 300 秒。`screenshot_html()` 可通过关键字参数 `timeout` 覆盖超时，单位为秒，必须大于零；未传入或传入 `None` 时读取配置。截图超时覆盖整个渲染流程。

Playwright Python 库随 Manager 依赖安装。Chromium Headless Shell 为可选组件，可通过 `uv run playwright install chromium --only-shell` 安装，Linux 还需准备浏览器系统依赖。Manager 启动时只检查当前版本浏览器文件是否存在，检查失败记录 WARN 并继续启动。HTML 渲染函数每次调用时重新检查，缺失时抛出包含安装命令的异常；安装完成后可直接重试。浏览器实际启动失败时，异常保留原始错误并提示检查系统依赖。

`screenshot_html` 支持通过关键字参数 `width`、`resolution` 覆盖默认截图宽度和渲染分辨率；未传入的参数分别读取 `KIRIBOT_PLAYWRIGHT_WIDTH`（默认 720 CSS 像素）和 `KIRIBOT_PLAYWRIGHT_RESOLUTION`（默认 300 DPI），均须大于零。分辨率通过 `resolution / 96` 设置设备像素倍率，页面无横向溢出时默认输出宽度为 2250 像素，不写入 PNG 打印 DPI 元数据。使用 `full_page=True` 截取整个可滚动页面。视口高度保持 720 CSS 像素，用于页面布局（例如 `vh` 单位），不限制长页面的截图高度。配置修改后重启 Manager 生效。

### 服务配置与生命周期

各服务通过缓存工厂提供进程内单例，服务间依赖由构造参数传入。Gateway、Instance 和权限服务各自管理 JSON 配置，在首次构造时创建缺失的父目录与默认文件，并使用 Pydantic 解析。上述三个服务的默认文件内容为 `{}`，采用独占创建以保留已有文件。空文件、空白内容、非法 JSON、Schema 不匹配和文件读写失败均报告路径与原因，并阻止 Manager 启动。

Gateway 在 NoneBot 初始化时提前创建，为 Bot 适配器提供连接配置。`manager_lifespan` 显式取得数据库、用户服务、用户记录服务、Gateway、Instance 和权限服务，确保配置解析完成，再依次调用内部认证、数据库、用户服务、权限服务、用户记录服务、Gateway 和 Instance 服务的启动方法，再启动模板服务，最后进入 Bot 生命周期。每次启动资源前登记关闭操作，退出或启动失败时通过 `AsyncExitStack` 逆序释放资源。权限与用户业务服务提供统一的异步 `start()`、`close()` 方法，目前为空实现。

配置格式在加载时校验，外部连接可达性和 Instance 部署条件在具体操作时校验。手动编辑配置文件后，通过重启 Manager 重新加载。已有的 Instance 环境变量更新接口同时保存文件并更新内存配置，下一次启动 Instance 时生效。

模板服务使用独立的 `config/template.json`，默认生成官方预设配置；启动阶段只检查结构，部署时检查来源目录。关闭 Manager 时先取消模板后台操作并清理准备进程，再关闭 Instance 服务。

### Session 与事务边界

数据库单例保存 Engine 和 Session 工厂。HTTP API 通过 `controller/dependencies/database.py` 的 `get_transaction_session()` 依赖获取事务 Session，使用 `TransactionSession` 注入。依赖内部调用 `transaction()`，正常结束时提交、异常时回滚，并关闭 Session；采用 `scope="function"`，确保发送响应前完成提交。接口函数不再重复开启事务。Bot 指令与用户记录后台任务使用数据库的 `transaction()` 创建并释放每次操作的 Session。

用户和权限服务方法显式接收 Session，内部相关调用复用同一 Session。下层方法可以 flush，但提交与回滚由调用入口负责，因此同一事务中的多个服务调用可以共同成功或回滚。Session 和事务状态不会保存到服务单例中。

## 容器构建与端口配置

Dockerfile 内完成前端构建，无需宿主机预装 Node.js。根目录 `scripts/` 保存健康检查脚本。运行镜像不预置 `.env`；配置读取优先级为进程环境变量、当前工作目录 `.env`、代码默认值。容器启动环境可覆盖 Dockerfile 的 `ENV`。Compose 未配置 `env_file`；Compose 读取宿主机 `.env` 用于变量解析，再通过 `environment` 声明向容器传入配置，并不将该文件复制到容器。

Compose 使用 `KIRIBOT_PORT` 同时设置容器监听端口及端口映射的两端，默认 8000；发布地址仍由 `KIRIBOT_PUBLISH_HOST` 控制。直接使用 `docker run` 时，映射目标端口必须与实际监听端口一致。前端以相对 `/api/` 路径请求当前页面所在地址，无需编译时配置端口。

Manager 的 `mount_controllers` 统一挂载路由：后端路由组位于 `/api`，包括管理接口、公开健康检查、`/api/gateway/` 和预留的 `/api/internal/`。前端路由定义在 `controller/routes/webui.py`，由 `create_webui_router` 创建并在 `mount_controllers` 中最后注册，通过普通 GET、HEAD 路由查找工作目录下 `webui/dist/` 中的文件，`/` 返回首页，文件不存在则 404，不把任意路径回退到首页，也不修改 `app.router.default`。`/api` 下的请求由后端路由组处理，404、405 和 WebSocket 行为不会进入前端路由。缺少构建产物不影响后端启动。

Docker 健康检查执行 `scripts/healthcheck.py`，仅从进程环境变量 `KIRIBOT_HOST` 和 `KIRIBOT_PORT` 读取地址与端口，未设置时分别使用 `127.0.0.1` 和 `8000`，不导入应用包或读取 `.env`，直接访问本机公开 `/api/health`，不经过 HTTP 代理，也不依赖管理员 Token。未配置 Token 时服务仍健康，但受保护的管理 API 返回 503。如果仅在容器内 `.env` 中修改监听地址或端口，还需将相同值传入容器环境供健康检查使用。

升级时，外部协议端连接地址须从 `/gateway/...` 改为 `/api/gateway/...`，手写管理 API 地址也须添加 `/api`。Manager 为 Bot 和 Instance 生成的网关地址已包含新前缀，既有实例中手写的固定 URL 需要自行调整。

NoneBot 应用仅用于生命周期管理，不挂载 `/api/manager`，也不直接暴露适配器自带的 HTTP 或反向 WebSocket 入口。Manager 的 Bot 作为内部客户端主动连接 `/api/gateway/internal/manager/...`；其中 `manager` 是客户端 ID，机器人命令经 Gateway 传入 NoneBot 处理。`create_app()` 先初始化 NoneBot；`manager_lifespan` 内部通过 `nonebot.get_asgi()` 获取已初始化的应用，显式启动和关闭其生命周期，确保这些连接正确建立及清理。

内部 Gateway 客户端标识使用 `instance:<ID>` 或 `manager`，凭据必须与对应身份匹配。实例自然退出、停止及启动失败会撤销凭据并关闭该运行的 Gateway 订阅。详见[实例环境变量与内部认证](instance-environment.md)。
