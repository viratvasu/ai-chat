FROM python:3.12-slim

WORKDIR /app

COPY chat_api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY chat_api /app/chat_api
COPY middleware /app/middleware

ENV PYTHONPATH=/app:/app/middleware
EXPOSE 8000

CMD ["uvicorn", "chat_api.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
