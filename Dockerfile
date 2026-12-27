# tools/build-api.py assembles a minimal context from the prepared Linux host.
FROM ubuntu:24.04 AS dependencies
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates openjdk-21-jre-headless python3-venv ffmpeg \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

FROM dependencies
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    STUDIO_HOST=/opt/telegram STUDIO_BIND=0.0.0.0 HOME=/tmp LANG=C.UTF-8
WORKDIR /app
COPY --chown=10001:10001 runtime/ /opt/telegram/
COPY --chown=10001:10001 classes/ /opt/telegram/.toolchain/studio-classes/
COPY docs/ docs/
COPY gift_importer/ gift_importer/
COPY studio/ studio/
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --start-period=90s --interval=10s --timeout=3s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/readyz', timeout=2).close()"]
ENTRYPOINT ["python", "-m", "studio.http"]
