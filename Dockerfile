FROM python:3.12-slim

LABEL org.opencontainers.image.title="Sibox" \
      org.opencontainers.image.description="Unified cloud GPU/TPU & SSH workstation for Google Colab, AutoDL, and local AI coding agents" \
      org.opencontainers.image.source="https://github.com/manifoldor/sibox" \
      org.opencontainers.image.licenses="MIT"

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    openssh-client \
    rsync \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.6 /uv /uvx /usr/local/bin/

WORKDIR /app

COPY pyproject.toml uv.lock README.md LICENSE sibox.sh ./
COPY core ./core
COPY providers ./providers
COPY studio ./studio
COPY mcp_server ./mcp_server
COPY profiles ./profiles
COPY bin ./bin

RUN uv sync --frozen --no-dev \
    && chmod +x /app/sibox.sh /app/bin/sibox-mcp /app/profiles/*/*.sh \
    && useradd --create-home --shell /bin/bash sibox \
    && mkdir -p /data/state /data/artifacts /data/logs \
    && chown -R sibox:sibox /app /data

USER sibox

ENV SIBOX_DATA_DIR=/data/state \
    SIBOX_ARTIFACTS_DIR=/data/artifacts \
    SIBOX_LOGS_DIR=/data/logs \
    SIBOX_SECRET_BACKEND=file \
    PYTHONUNBUFFERED=1

VOLUME ["/data"]
EXPOSE 7870

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://127.0.0.1:7870/api/health >/dev/null || exit 1

CMD ["uv", "run", "--no-sync", "uvicorn", "studio.server:app", "--host", "0.0.0.0", "--port", "7870"]
