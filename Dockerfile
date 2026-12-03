# CityPulse public demo image: serves the Streamlit app from prepared artifacts (no raw data, no training).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CITYPULSE_EVENTS_DB=/tmp/citypulse/events.duckdb

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY config ./config
COPY src ./src
COPY app ./app
COPY .streamlit ./.streamlit
COPY artifacts ./artifacts
COPY data/sample ./data/sample

RUN useradd --create-home citypulse && mkdir -p /tmp/citypulse && chown -R citypulse /tmp/citypulse
USER citypulse

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')" || exit 1

CMD ["streamlit", "run", "app/app.py", "--server.port=8501", "--server.address=0.0.0.0"]
