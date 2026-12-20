# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.11.23 AS uv-bin
FROM python:3.12-slim AS base
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

FROM base AS build
COPY --from=uv-bin /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
WORKDIR /opt/asesoria
COPY pyproject.toml uv.lock ./
COPY src/asesoria/ src/asesoria/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# Default image needs no index. Explicit opt-in copies only the prepared SQLite file.
ARG INCLUDE_RAG_INDEX=0
RUN --mount=type=bind,source=.,target=/context,ro \
    mkdir -p /build-index \
    && case "${INCLUDE_RAG_INDEX}" in \
        0) ;; \
        1) src=/context/var/rag.sqlite3; \
           test -f "$src" && test -s "$src" && test ! -L "$src" \
           && install -m 0444 "$src" /build-index/rag.sqlite3 ;; \
        *) exit 2 ;; \
    esac

FROM base AS runtime
COPY --from=uv-bin /uv /uvx /usr/local/bin/
WORKDIR /opt/asesoria
COPY --from=build /opt/asesoria/.venv/ .venv/
COPY --from=build /build-index/ index/
COPY config/logging.json config/logging.json
COPY data/evaluation.json data/sources.json data/
RUN groupadd --gid 10001 asesoria \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /var/lib/asesoria asesoria \
    && install -d -o 10001 -g 10001 -m 0700 \
        /var/lib/asesoria /var/cache/asesoria/uv /var/cache/asesoria/fastembed

ENV PATH="/opt/asesoria/.venv/bin:$PATH" \
    HOME=/var/lib/asesoria \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_CACHE_DIR=/var/cache/asesoria/uv \
    UV_PYTHON_DOWNLOADS=never \
    FASTEMBED_CACHE_PATH=/var/cache/asesoria/fastembed \
    ASESORIA_RAG_INDEX=/opt/asesoria/index/rag.sqlite3 \
    ASESORIA_STATE_DB=/var/lib/asesoria/paper.sqlite3 \
    ASESORIA_TRADE_ENABLED=false \
    ENABLE_SENSITIVE_DATA=false

USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "asesoria.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log", "--log-config", "config/logging.json"]
