# ======================================================================
# Stage 1 · webui-build：使用 Node.js 和 Vite 构建前端静态文件
# ======================================================================
FROM node:24-bookworm-slim AS webui-build

WORKDIR /build

# 复用依赖安装的构建缓存
RUN npm install --global pnpm@10.26.0
COPY webui/package.json webui/pnpm-lock.yaml webui/
RUN pnpm --dir webui install --frozen-lockfile

# 构建 webui 前端
COPY webui/ webui/
RUN pnpm --dir webui build

# ======================================================================
# Stage 2 · runtime：实际运行镜像，同时包含前端与后端
# ======================================================================
FROM python:3.14-slim-bookworm AS runtime

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.12.17 /uv /usr/local/bin/uv

# 复用依赖安装的构建缓存
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project --no-cache \
    && .venv/bin/playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*

# 安装 Manager 及其依赖
COPY README.md ./
COPY src/ src/
RUN uv sync --locked --no-dev --no-editable --no-cache

# 装配官方模板和项目脚本
COPY templates/ templates/
COPY scripts/ scripts/

# 从前端构建阶段复制静态产物
COPY --from=webui-build /build/webui/dist webui/dist/

# 禁用 Python 输出缓冲
ENV PYTHONUNBUFFERED=1

HEALTHCHECK --timeout=5s --start-period=45s \
    CMD ["/app/.venv/bin/python", "/app/scripts/healthcheck.py"]

CMD ["/app/.venv/bin/python", "-m", "kiribot"]
