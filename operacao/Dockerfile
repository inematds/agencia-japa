FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir fastapi==0.129.0 uvicorn==0.40.0 jinja2==3.1.6 python-multipart==0.0.22 \
 && useradd -u 10001 -M -s /usr/sbin/nologin japa
WORKDIR /app
COPY VERSION ./
COPY trafego ./trafego
COPY painel ./painel
COPY simulador ./simulador
COPY ia ./ia
COPY exemplos ./exemplos
COPY testes ./testes
USER 10001
