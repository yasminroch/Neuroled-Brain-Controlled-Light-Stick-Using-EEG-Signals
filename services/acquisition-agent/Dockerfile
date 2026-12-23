# Usado apenas no perfil "sim" do docker compose (simulador dentro do Docker).
# Com o headset real, rode o agente direto no seu computador (veja o README).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN useradd --create-home appuser
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
USER appuser
CMD ["python", "-m", "app.main"]
