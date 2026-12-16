FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1
ENV APP_MODE=server

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

EXPOSE 5000

CMD ["sh", "-c", "if [ \"$APP_MODE\" = \"load-generator\" ]; then exec python app.py; else exec gunicorn --workers 2 --threads 4 --bind 0.0.0.0:5000 app:app; fi"]