FROM python:3.13-slim

WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/root/.venvs/disputedesk
ENV PATH="/root/.venvs/disputedesk/bin:$PATH"
ENV PYTHONDONTWRITEBYTECODE=1
ENV SITE_DATA_DIR=/app/mocksites/data

RUN pip install --no-cache-dir uv==0.9.26
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable
COPY data ./data
COPY mocksites ./mocksites

CMD ["sh", "-c", "exec uvicorn mocksites.app:create_app --factory --host 0.0.0.0 --port ${PORT}"]
