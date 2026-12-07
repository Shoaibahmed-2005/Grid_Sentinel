FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml .
COPY analytics ./analytics
COPY api ./api
COPY sim ./sim
COPY db ./db
RUN pip install --no-cache-dir -e .
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
