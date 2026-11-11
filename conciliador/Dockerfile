FROM python:3.14-alpine

LABEL VERSION=1.0
LABEL DESCRIPCION="Conciliador de cartolas - Tesorería Feliz"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=America/Santiago

RUN apk add --no-cache tzdata && \
    adduser -h /home/conciliador -u 10200 --disabled-password conciliador

COPY requirements.txt /home/conciliador/requirements.txt
RUN pip install --no-cache-dir -r /home/conciliador/requirements.txt

COPY app /home/conciliador/app
COPY tests /home/conciliador/tests

WORKDIR /home/conciliador/app
USER conciliador

CMD ["python", "main.py"]
