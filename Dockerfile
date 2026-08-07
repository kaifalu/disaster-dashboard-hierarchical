FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=10000 \
    SERVER_NAME=0.0.0.0 \
    GRADIO_ANALYTICS_ENABLED=False \
    MAX_THREADS=20

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt

COPY app.py ./app.py
COPY dashboard ./dashboard
COPY data/processed/finance_processed.csv.gz ./data/processed/finance_processed.csv.gz
COPY data/processed/runtime_narratives.sqlite ./data/processed/runtime_narratives.sqlite
COPY data/processed/metadata.json ./data/processed/metadata.json
COPY data/processed/state.geojson ./data/processed/state.geojson
COPY data/processed/county.geojson ./data/processed/county.geojson
COPY data/processed/urban_area.geojson ./data/processed/urban_area.geojson

RUN mkdir -p /app/exports \
    && useradd --create-home --uid 10001 dashboard \
    && chown -R dashboard:dashboard /app

USER dashboard
EXPOSE 10000

HEALTHCHECK --interval=30s --timeout=10s --start-period=90s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','10000')+'/', timeout=8)" || exit 1

CMD ["python", "app.py"]
