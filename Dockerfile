FROM node:26-alpine@sha256:5f34ae846dc28d3666d2929d94301a3cf79ca946c36f467525ee869dfb171e33 AS web
WORKDIR /build/web
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml* ./
RUN corepack enable && pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0 AS engine
WORKDIR /app
RUN pip install --no-cache-dir uv==0.12.5
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src/ src/
COPY --from=web /build/src/modelassay/static src/modelassay/static
RUN uv sync --locked --no-dev --no-editable

FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
RUN useradd --uid 10001 --create-home app && mkdir /data && chown app /data
COPY --from=engine /app/.venv /app/.venv
USER 10001
ENV MODELASSAY_DATA_DIR=/data
VOLUME /data
EXPOSE 4501
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4501/api/health', timeout=2)"]
CMD ["/app/.venv/bin/modelassay", "--host", "0.0.0.0", "--no-browser"]
