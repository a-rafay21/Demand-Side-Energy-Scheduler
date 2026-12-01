# Frontend (Streamlit dashboard) image. Fully self-contained: build context is frontend/
#   docker build -t oods-frontend frontend
# It only talks to the backend over HTTP (API_URL), it has no backend code inside.
FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

ENV API_URL=http://localhost:8000
EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
