FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    HOME=/home/app \
    CLAUDE_CONFIG_DIR=/data/claude \
    DISABLE_AUTOUPDATER=1 \
    PATH="/home/app/.local/bin:${PATH}"

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1000 app && mkdir -p /data /app && chown app:app /data /app

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

USER app
# Claude Code CLI (native build). Auth comes from CLAUDE_CODE_OAUTH_TOKEN (claude setup-token) = your subscription.
RUN curl -fsSL https://claude.ai/install.sh | bash && claude --version

COPY --chown=app:app scripts ./scripts
RUN sh scripts/fetch_vendor.sh /app/public/vendor
COPY --chown=app:app app ./app
COPY --chown=app:app public/index.html public/styles.css public/app.js public/sw.js public/manifest.webmanifest ./public/
COPY --chown=app:app public/icons ./public/icons

USER root
COPY --chmod=755 scripts/entrypoint.sh /entrypoint.sh
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD curl -fs http://localhost:8080/healthz || exit 1
ENTRYPOINT ["/entrypoint.sh"]
CMD ["gunicorn", "-w", "1", "--threads", "8", "-b", "0.0.0.0:8080", "--timeout", "120", "app.server:app"]
