FROM python:3.12-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=9090

WORKDIR /agent
COPY cicada_module_agent.py /agent/cicada_module_agent.py
RUN chmod 0555 /agent && chmod 0444 /agent/cicada_module_agent.py

EXPOSE 9090

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9090/health')" || exit 1

CMD ["python3", "/agent/cicada_module_agent.py"]
