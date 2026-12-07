<h1 align="center">KiriBot</h1>

<p align="center">
A chatbot application with support for multiple chat platforms and instance management
</p>

<p align="center">
  <a href="README.md">简体中文</a> ·
  <strong>English</strong>
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#local-development">Local Development</a> ·
  <a href="#contributing">Contributing</a>
</p>

KiriBot is a standalone chatbot application that connects to and manages instances built with different bot frameworks. It supports connections to various chat platforms through the OneBot v11 and Satori protocols.

## Features

- **Protocol gateway**: Supports OneBot v11 forward and reverse WebSocket connections and Satori, forwarding platform events and API calls.
- **Instance management**: Start, stop, and restart bot instances independently, with configurable automatic startup and environment variables.
- **Template deployment**: Includes bot instance templates and supports deployment from presets or local directories, with preparation status and operation logs.
- **Web console**: View the service overview, manage instances, deploy templates, and manage permissions in your browser.
- **Management interfaces**: Provides HTTP APIs and bot commands, authenticated through an administrator token or superadmin permissions.
- **Integrated deployment**: The Docker image includes Manager, the built WebUI, and official templates. Configuration and instances are stored in named volumes.

## Quick Start

### Using Docker Compose

Install Git, Docker, and Docker Compose. Run the following commands from the repository root. Python and Node.js are not required on the host.

```bash
git clone https://github.com/Nranphy/KiriBot.git
cd KiriBot

# Replace this with your own administrator token
export KIRIBOT_ADMIN_TOKEN='replace-with-your-own-random-token'
# Set environment variables for application startup
export KIRIBOT_HOST=0.0.0.0
export KIRIBOT_PORT=8000

docker compose up -d --build
```

Open <http://localhost:8000> and sign in with the administrator token you configured above. Missing configuration files and the database are created automatically on first startup. You can access the console before configuring a protocol connection.

Vite compiles the frontend during the image build. At runtime, the Python service serves the static files. The UI and `/api/` endpoints share the same port; no separate Vite server is needed.

```bash
# View service status and logs
docker compose ps
docker compose logs -f manager

# Check HTTP responsiveness; no token is required
curl http://localhost:8000/api/health

# Stop the service while preserving named volumes
docker compose down
```

The health endpoint returns `{"status":"ok"}` to indicate that the HTTP service responds. It does not indicate whether the external protocol service or all instances are online.

### Connecting a Protocol Service and Creating an Instance

For a OneBot v11 reverse WebSocket connection, the repository includes an example connection named `napcat`. For initial setup, copy it into the container's configuration volume and restart the service:

```bash
docker compose cp config/gateway.example.json manager:/app/config/gateway.json
docker compose restart manager
```

This overwrites the existing Gateway configuration. If you already have connections configured, merge the required entries into your existing configuration first.

Configure the following reverse WebSocket URL in your external protocol service:

```text
ws://<KiriBot-host>:8000/api/gateway/external/napcat/onebot/v11/ws
```

The host must be reachable from the protocol service. If the protocol service runs in another container, `localhost` refers to that container itself.

Once connected, open “模板部署” (Template Deployment) in the WebUI, select the NoneBot2 template, and enter an instance ID, name, and the connection name `napcat`. Optionally enable startup after deployment. After creation, use “实例管理” (Instance Management) to start or stop the instance, adjust environment variables, and view preparation logs.

See the [Gateway example](config/gateway.example.json), [instance example](config/instances.example.json), and [template deployment documentation](docs/architecture/templates.md) for more configuration details. Restart Manager after manually editing JSON configuration files.

### Data and Ports

Compose uses Docker named volumes without fixed host directory paths:

| Named volume | Container directory | Contents |
| --- | --- | --- |
| `config` | `/app/config` | Gateway, instance, permission, and template configuration |
| `instances` | `/app/instances` | Instance code, isolated environments, and instance data |
| `data` | `/app/data` | Manager database |

`docker compose down` preserves these volumes. Adding `-v` deletes the volumes and their contents. Include all three volumes in backups. Operation logs default to `/app/log`, which is not separately persisted. To retain them, set `KIRIBOT_LOG_DIRECTORY` to `data/log`.

`KIRIBOT_PORT` controls both the container's listening port and the Compose port mapping. For example, set it to `9000`, run `docker compose up -d` again, and access `http://localhost:9000`. No frontend rebuild is needed.

Ports are published on `0.0.0.0` by default. To allow access only from the host, set `KIRIBOT_PUBLISH_HOST=127.0.0.1` before starting the service.

## Configuration

Manager reads settings in this order of precedence: process environment variables, `.env` in the current working directory, then defaults. See [.env.example](.env.example) for the complete example.

| Environment variable | Application default | Purpose |
| --- | --- | --- |
| `KIRIBOT_HOST` | `127.0.0.1` | Listening address; Compose defaults to `0.0.0.0` |
| `KIRIBOT_PORT` | `8000` | Service port |
| `KIRIBOT_ADMIN_TOKEN` | Empty | Token for the management API and WebUI |
| `KIRIBOT_GATEWAY_CONFIG_PATH` | `config/gateway.json` | Protocol connection configuration |
| `KIRIBOT_INSTANCES_CONFIG_PATH` | `config/instances.json` | Instance configuration |
| `KIRIBOT_PERMISSIONS_CONFIG_PATH` | `config/permissions.json` | Superadmin and blocklist configuration |
| `KIRIBOT_TEMPLATE_CONFIG_PATH` | `config/template.json` | Template catalog configuration |
| `KIRIBOT_DATABASE_URL` | `sqlite+aiosqlite:///data/kiribot.db` | Management database; currently supports SQLite |
| `KIRIBOT_LOG_LEVEL` | `INFO` | Console log level |
| `KIRIBOT_LOG_DIRECTORY` | `log` | Deployment and preparation log directory |
| `KIRIBOT_PLAYWRIGHT_TIMEOUT` | `30` | Browser environment check timeout in seconds |

Relative paths are resolved from Manager's working directory. With an empty token, the service can start, but management APIs return 503 and WebUI login is unavailable. The HTTP health endpoint and the bot `/health` command are public; other bot management commands require superadmin permissions.

The Docker image does not include your local `.env`. Compose reads the host's `.env` for variable resolution and passes settings through its `environment` declarations; it does not copy the file into the container. When using Compose, make sure `KIRIBOT_HOST=0.0.0.0` rather than retaining the local development example's `127.0.0.1`.

## Local Development

Install Python 3.14+, uv, Git, Node.js, and pnpm. The frontend uses `pnpm@10.26.0`. You can use Node.js 24 to match the Docker build.

### Starting the Backend

```bash
uv sync --locked
cp .env.example .env
```

Edit `.env` and replace `KIRIBOT_ADMIN_TOKEN` with your own token. Then start Manager from the repository root:

```bash
uv run python -m kiribot
```

The default address is `http://127.0.0.1:8000`. The backend can run independently without a frontend build.

For HTML rendering, install the Playwright browser. Linux also requires the corresponding system dependencies:

```bash
uv run playwright install chromium --only-shell
```

### Starting the Frontend

Open another terminal and run these commands from the repository root:

```bash
npm install --global pnpm@10.26.0
pnpm --dir webui install --frozen-lockfile
pnpm --dir webui dev
```

Open the development URL printed by Vite. The development server proxies `/api/` requests to `http://127.0.0.1:8000`. If the backend address changes, set the proxy target through an environment variable:

```bash
KIRIBOT_MANAGER_URL=http://127.0.0.1:9000 pnpm --dir webui dev
```

To serve static files as the Docker image does, run `pnpm --dir webui build`, then start or restart Manager and access the UI through the backend port.

### Validation

```bash
uv run pytest tests/manager
uv run ruff check src tests scripts
uv run pyright
pnpm --dir webui build
```

## Contributing

Issues, suggestions, and pull requests are welcome. When reporting a problem, include your deployment method, reproduction steps, and logs with sensitive information removed.

## License

Copyright (C) 2026 Nranphy and contributors.

KiriBot is licensed under the **GNU General Public License v3.0 only (GPL-3.0-only)**. See [LICENSE](LICENSE) for the full terms.

You may use, modify, and distribute this project, including for commercial purposes. When distributing this project or modified versions covered by the GPL, you must provide the corresponding source under GPL version 3, preserve existing copyright and license notices, and identify your changes. The software comes without any warranty, as detailed in the license.
