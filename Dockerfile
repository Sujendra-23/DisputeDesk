# DisputeDesk merchant app + agent (FastAPI, LangGraph, Playwright Chromium).
FROM python:3.13-slim

WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/root/.venvs/disputedesk
ENV PATH="/root/.venvs/disputedesk/bin:$PATH"
ENV PYTHONDONTWRITEBYTECODE=1

# socat forwards localhost ports to sibling containers (see docker/app-entrypoint.sh);
# libatomic1 is needed by the Playwright node driver on slim images.
RUN apt-get update && apt-get install -y --no-install-recommends socat libatomic1 \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv==0.9.26
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable
# Chromium and its system libraries, matching the locked Playwright version.
RUN playwright install --with-deps chromium
COPY docker/app-entrypoint.sh /usr/local/bin/app-entrypoint.sh

EXPOSE 8000
CMD ["app-entrypoint.sh"]
