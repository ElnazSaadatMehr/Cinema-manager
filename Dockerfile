FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Tehran
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core tzdata ca-certificates \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home cinema
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py catalog.py database.py localization.py management.py media_storage.py members.py orders.py payments.py postgres_backend.py ticket_pdf.py ./
COPY templates/ templates/
COPY static/ static/
USER cinema
CMD ["sh","-c","exec gunicorn --bind 0.0.0.0:${PORT:-10000} --workers 1 --threads 4 --timeout 90 app:app"]
