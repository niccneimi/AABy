FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY src ./src
RUN pip install --no-cache-dir --no-deps .
CMD ["uvicorn", "aaby.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
