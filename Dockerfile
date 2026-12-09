# One image for the CLI and the API: the loader, the model and the GraphQL server.
# Build the virtualenv with uv, then copy only it into a slim runtime image (no compiler,
# no uv, no source tree).
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --extra api --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --extra api --no-editable

FROM python:3.12-slim
# LightGBM needs the OpenMP runtime.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 rift && install -d -o rift -g rift /models
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
WORKDIR /home/rift
USER rift
ENTRYPOINT ["rift-analytics"]
CMD ["--help"]
