FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# usuário sem privilégios: o container não roda como root
RUN useradd --create-home appuser
# dependências primeiro: o Docker reaproveita esta camada se só o código mudar
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
USER appuser
CMD ["python", "-m", "app.main"]
