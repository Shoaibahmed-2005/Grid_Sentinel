FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml .
COPY analytics ./analytics
COPY api ./api
COPY sim ./sim
COPY worker ./worker
COPY db ./db
RUN pip install --no-cache-dir -e .
CMD ["python", "-m", "worker.scheduler"]
