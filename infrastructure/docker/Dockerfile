FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS base
COPY --from=uv /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 UV_PYTHON_DOWNLOADS=never PATH="/opt/axi/.venv/bin:$PATH"
ENV AXI_EMBED_DIR=/opt/axi/models/e5 LANGGRAPH_STRICT_MSGPACK=true
RUN apt-get update && apt-get install -y --no-install-recommends curl libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/axi
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY alembic.ini ./
COPY migrations migrations
COPY apps/api apps/api
COPY apps/worker apps/worker
COPY apps/__init__.py apps/
COPY packages packages
RUN python -m packages.knowledge.assets
COPY scripts scripts
RUN useradd -u 10001 -M axi
FROM base AS quality
RUN uv sync --locked --no-install-project
COPY tests tests
COPY examples examples
ENV PYTHONPYCACHEPREFIX=/tmp/axi-bytecode
USER 10001
FROM base AS runtime
USER 10001
CMD ["uvicorn","apps.api.axi.main:create_app","--factory","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"]
