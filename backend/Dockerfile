# Backend (FastAPI) image.
# Build from the project root, because the backend code lives in core/, api/, forecast/:
#   docker build -f backend/Dockerfile -t oods-backend .
# backend/Dockerfile.dockerignore makes sure ONLY the backend code is sent to the build.
FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
# Number of API worker processes, so many users can be served at the same time.
# uvicorn reads WEB_CONCURRENCY itself. Override in docker-compose.yml if needed.
ENV WEB_CONCURRENCY=4

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY core ./core
COPY api ./api
COPY forecast ./forecast
RUN mkdir -p /app/data

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
