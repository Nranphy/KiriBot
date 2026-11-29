FROM python:3.14-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.12.17 /uv /usr/local/bin/uv
WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    KIRIBOT_HOST=0.0.0.0

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project --no-cache \
    && .venv/bin/playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*

COPY README.md ./
COPY src/ src/
RUN uv sync --locked --no-dev --no-editable --no-cache

EXPOSE 8000
HEALTHCHECK --timeout=5s --start-period=45s \
    CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:${KIRIBOT_PORT:-8000}/health', timeout=3).close()"
CMD ["/app/.venv/bin/python", "-m", "kiribot"]
