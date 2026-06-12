FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app
COPY pyproject.toml requirements.txt README.md ./
COPY src ./src
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home lyra \
    && mkdir -p /app/data \
    && chown -R lyra:lyra /app/data
USER lyra

EXPOSE 8080
CMD exec uvicorn lyra_api.main:app --host 0.0.0.0 --port "$PORT" --app-dir src
