FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS web
WORKDIR /build/web
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml* ./
RUN corepack enable && pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a AS engine
WORKDIR /app
RUN pip install --no-cache-dir uv==0.12.5
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src/ src/
COPY --from=web /build/src/modelassay/static src/modelassay/static
RUN uv sync --locked --no-dev --no-editable

FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a
RUN useradd --uid 10001 --create-home app && mkdir /data && chown app /data
COPY --from=engine /app/.venv /app/.venv
USER 10001
ENV MODELASSAY_DATA_DIR=/data
VOLUME /data
EXPOSE 4501
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4501/api/health', timeout=2)"]
CMD ["/app/.venv/bin/modelassay", "--host", "0.0.0.0", "--no-browser"]
