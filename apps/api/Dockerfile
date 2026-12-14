FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /srv/apps/api
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --frozen --no-dev
COPY tutor-spec /srv/tutor-spec
COPY apps/api ./
RUN useradd -m app && chown -R app /srv
USER app
EXPOSE 8000
