FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 CAMPUS_MODE=campus
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng && rm -rf /var/lib/apt/lists/* && useradd --create-home campus
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY app.py storage.py schema.sql tasks.py routes.py manage.py ./
COPY static static
COPY licenses licenses
USER campus
EXPOSE 8000
CMD ["sh","-c","test -n \"$DATABASE_URL\" && exec python -m uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
