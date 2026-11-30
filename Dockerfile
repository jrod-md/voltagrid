FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt "amqtt>=0.11" "littlefs-python>=0.12"

COPY backend/ backend/
COPY herramientas/ herramientas/
COPY sql/ sql/
COPY web/ web/
COPY wokwi/logica.py wokwi/logica.py

CMD ["python", "-m", "backend.puente"]
