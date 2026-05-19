FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server.py .
COPY static/ ./static/

ENV OLLAMA_HOST=http://ollama:11434
ENV OLLAMA_MODEL=llama3.2

EXPOSE 8000

CMD ["gunicorn", "server:app", \
     "-k", "uvicorn.workers.UvicornWorker", \
     "--workers", "2", \
     "--bind", "0.0.0.0:8000", \
     "--timeout", "180", \
     "--keepalive", "5", \
     "--access-logfile", "-"]
