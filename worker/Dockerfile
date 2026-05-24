FROM python:3.12-slim

WORKDIR /app

COPY worker/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY worker /app/worker

ENV PYTHONPATH=/app
CMD ["python", "-m", "worker.app.main"]
