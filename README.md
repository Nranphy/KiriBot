<h1 align="center">KiriBot</h1>

<p align="center">
支持多平台接入与多实例管理的聊天机器人应用
</p>

<p align="center">
  <strong>简体中文</strong> ·
  <a href="README.en.md">English</a>
</p>

<p align="center">
  <a href="#功能">功能</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#配置">配置</a> ·
  <a href="#本地开发">本地开发</a> ·
  <a href="#参与贡献">参与贡献</a>
</p>

KiriBot 是一个可独立运行的聊天机器人应用，支持接入并管理不同机器人框架实例，可通过 Onebot11 与 Satori 协议接入不同的聊天平台。

## 功能

- **协议网关**：支持 OneBot v11 正向、反向 WebSocket 和 Satori 接入，统一转发平台事件与 API 调用。
- **实例管理**：独立启动、停止和重启机器人实例，配置自动启动及实例环境变量。
- **模板部署**：内置机器人实例模板，支持从预设模板或本地目录部署，查看准备过程与操作日志。
- **Web 控制台**：通过浏览器查看运行概览、管理实例、部署模板和管理权限。
- **管理入口**：提供 HTTP API 与 Bot 管理指令，并使用管理员 Token 或超级管理员权限验证身份。
- **一体化部署**：Docker 镜像包含 Manager、构建后的 WebUI 和官方模板，配置与实例使用命名卷保存。

## 快速开始

### 使用 Docker Compose

需要安装 Git、Docker 和 Docker Compose。以下命令在仓库根目录执行，宿主机无需安装 Python 或 Node.js。

```bash
git clone https://github.com/Nranphy/KiriBot.git
cd KiriBot

# 替换为你自己的管理员 Token
export KIRIBOT_ADMIN_TOKEN='replace-with-your-own-random-token'
# 设置程序启动环境变量
export KIRIBOT_HOST=0.0.0.0
export KIRIBOT_PORT=8000

docker compose up -d --build
```

打开 <http://localhost:8000>，使用上面设置的管理员 Token 登录。首次启动会自动创建缺失的配置文件和数据库；尚未配置协议连接时，可以先进入控制台。

镜像构建时使用 Vite 编译前端，运行时由 Python 服务返回静态文件。页面和 `/api/` 接口共用同一个端口，无需单独启动 Vite。

```bash
# 查看运行状态与日志
docker compose ps
docker compose logs -f manager

# 检查服务是否可响应，无需 Token
curl http://localhost:8000/api/health

# 停止服务，保留命名卷
docker compose down
```

健康接口返回 `{"status":"ok"}`，表示 HTTP 服务可响应，不代表外部协议端或所有实例都在线。

### 接入协议端并创建实例

以 OneBot v11 反向 WebSocket 为例，仓库提供了名为 `napcat` 的连接示例。首次配置时，可将它复制到容器的配置卷，然后重启服务：

```bash
docker compose cp config/gateway.example.json manager:/app/config/gateway.json
docker compose restart manager
```

此操作会覆盖现有 Gateway 配置；已有连接时，应先在现有配置中合并所需条目。

在外部协议端配置反向 WebSocket 地址：

```text
ws://<KiriBot 所在主机>:8000/api/gateway/external/napcat/onebot/v11/ws
```

地址中的主机必须能从协议端访问。如果协议端运行在另一个容器中，`localhost` 指向协议端容器自身。

连接建立后，在 WebUI 的“模板部署”中选择 NoneBot2 模板，填写实例 ID、名称和连接名 `napcat`，按需选择部署后启动。创建后可在“实例管理”中启停实例、调整环境变量和查看准备日志。

更多配置见 [Gateway 示例](config/gateway.example.json)、[实例示例](config/instances.example.json)和[模板部署说明](docs/architecture/templates.md)。手动修改 JSON 配置后，需要重启 Manager 重新加载。

### 数据与端口

Compose 使用 Docker 命名卷，不依赖固定的宿主机目录：

| 命名卷 | 容器目录 | 内容 |
| --- | --- | --- |
| `config` | `/app/config` | Gateway、实例、权限和模板配置 |
| `instances` | `/app/instances` | 实例代码、独立环境及实例自身的数据 |
| `data` | `/app/data` | Manager 数据库 |

`docker compose down` 保留这些卷；加上 `-v` 会删除卷及其中的数据。备份时应包含以上三个卷。操作日志默认位于 `/app/log`，未单独持久化；需要保留时，可将 `KIRIBOT_LOG_DIRECTORY` 设置为 `data/log`。

`KIRIBOT_PORT` 同时控制容器监听端口和 Compose 映射端口。例如改为 `9000` 后，重新执行 `docker compose up -d`，通过 `http://localhost:9000` 访问即可，无需重新构建前端。

默认发布地址为 `0.0.0.0`。只允许本机访问时，在启动前设置 `KIRIBOT_PUBLISH_HOST=127.0.0.1`。

## 配置

Manager 按“进程环境变量 → 当前工作目录 `.env` → 默认值”的顺序读取配置。完整示例见 [.env.example](.env.example)。

| 环境变量 | 应用默认值 | 用途 |
| --- | --- | --- |
| `KIRIBOT_HOST` | `127.0.0.1` | 监听地址；Compose 默认设为 `0.0.0.0` |
| `KIRIBOT_PORT` | `8000` | 服务端口 |
| `KIRIBOT_ADMIN_TOKEN` | 空 | 管理 API 与 WebUI 使用的 Token |
| `KIRIBOT_GATEWAY_CONFIG_PATH` | `config/gateway.json` | 协议连接配置 |
| `KIRIBOT_INSTANCES_CONFIG_PATH` | `config/instances.json` | 实例配置 |
| `KIRIBOT_PERMISSIONS_CONFIG_PATH` | `config/permissions.json` | 超级管理员与黑名单配置 |
| `KIRIBOT_TEMPLATE_CONFIG_PATH` | `config/template.json` | 模板列表配置 |
| `KIRIBOT_DATABASE_URL` | `sqlite+aiosqlite:///data/kiribot.db` | 管理数据库，当前支持 SQLite |
| `KIRIBOT_LOG_LEVEL` | `INFO` | 控制台日志等级 |
| `KIRIBOT_LOG_DIRECTORY` | `log` | 部署与准备日志目录 |
| `KIRIBOT_PLAYWRIGHT_TIMEOUT` | `30` | 浏览器环境检查超时，单位秒 |

相对路径以 Manager 的工作目录为基准。Token 为空时服务仍可启动，但管理 API 返回 503，WebUI 无法登录。HTTP 健康接口和 Bot `/health` 命令公开可用，其他 Bot 管理指令需要超级管理员权限。

Docker 镜像不包含本地 `.env`。Compose 会读取宿主机 `.env` 参与变量解析，并通过 `environment` 声明向容器传入配置，不会将该文件复制到容器中。使用 Compose 时应确保 `KIRIBOT_HOST=0.0.0.0`；不要直接沿用本地开发示例中的 `127.0.0.1`。

## 本地开发

需要 Python 3.14+、uv、Git，以及 Node.js 和 pnpm。前端包管理器版本为 `pnpm@10.26.0`，可使用与 Docker 构建一致的 Node.js 24。

### 启动后端

```bash
uv sync --locked
cp .env.example .env
```

编辑 `.env`，将 `KIRIBOT_ADMIN_TOKEN` 替换为自己的 Token，再从仓库根目录启动：

```bash
uv run python -m kiribot
```

默认监听 `http://127.0.0.1:8000`。缺少前端构建产物时，后端仍可独立运行。

需要 HTML 渲染能力时，安装 Playwright 浏览器；Linux 还需准备对应系统依赖：

```bash
uv run playwright install chromium --only-shell
```

### 启动前端

另开一个终端，在仓库根目录执行：

```bash
npm install --global pnpm@10.26.0
pnpm --dir webui install --frozen-lockfile
pnpm --dir webui dev
```

打开 Vite 输出的开发地址。开发服务器将 `/api/` 请求代理到 `http://127.0.0.1:8000`。后端地址变化时，通过环境变量调整代理目标：

```bash
KIRIBOT_MANAGER_URL=http://127.0.0.1:9000 pnpm --dir webui dev
```

若要使用与镜像一致的静态文件服务方式，执行 `pnpm --dir webui build`，再启动或重启 Manager，通过后端端口访问页面。

### 验证

```bash
uv run pytest tests/manager
uv run ruff check src tests scripts
uv run pyright
pnpm --dir webui build
```

## 参与贡献

欢迎通过 Issue 报告问题或提出建议，也欢迎提交 Pull Request。报告问题时，请提供运行方式、复现步骤和脱敏后的日志。

## 许可证

Copyright (C) 2026 Nranphy and contributors.

KiriBot 采用 **GNU General Public License v3.0 only（GPL-3.0-only）**，完整条款见 [LICENSE](LICENSE)。

你可以使用、修改和分发本项目，包括商业用途。分发本项目或受 GPL 覆盖的修改版时，须按 GPL 第 3 版提供对应源码，保留原有版权和许可证声明，并注明修改。软件不提供任何担保，具体以许可证条款为准。
