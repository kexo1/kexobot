# ---- Builder Stage ----
FROM python:3.15.2-alpine AS builder

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

RUN apk add --no-cache \
    git \
    build-base \
    python3-dev \
    musl-dev \
    linux-headers \
    libffi-dev

WORKDIR /kexobot

ENV VIRTUAL_ENV=/opt/venv \
    UV_PYTHON_DOWNLOADS=never
RUN uv venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY pyproject.toml ./
RUN uv pip install --no-cache -r pyproject.toml

# ---- Runtime Stage ----
FROM python:3.15.2-alpine

RUN addgroup -g 1001 -S botuser && \
    adduser -S -D -H -u 1001 -s /sbin/nologin -G botuser botuser

WORKDIR /kexobot

COPY --from=builder /opt/venv /opt/venv
COPY . .

RUN chown -R botuser:botuser /kexobot
USER botuser

RUN mkdir -p /tmp/matplotlib && chown -R botuser:botuser /tmp/matplotlib

ENV PATH="/opt/venv/bin:$PATH"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/kexobot/src \
    PYTHONOPTIMIZE=1 \
    MPLCONFIGDIR=/tmp/matplotlib

CMD ["python", "-m", "app.main"]
