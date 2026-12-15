FROM python:3.12-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LISTEN_PORT=5432 \
    HEALTH_PORT=9091

WORKDIR /relay
COPY cicada_db_relay.py /relay/cicada_db_relay.py
RUN chmod 0555 /relay && chmod 0444 /relay/cicada_db_relay.py && \
    adduser -D -H -u 10002 -s /sbin/nologin relayuser

USER relayuser

EXPOSE 5432

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9091/health')" || exit 1

CMD ["python3", "/relay/cicada_db_relay.py"]
