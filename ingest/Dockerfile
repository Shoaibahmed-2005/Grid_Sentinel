FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml .
COPY ingest ./ingest
COPY db ./db
RUN pip install --no-cache-dir -e .
CMD ["python", "-m", "ingest.consumer"]
