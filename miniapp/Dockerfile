FROM python:3.11-slim AS assets
COPY assets.py /build/assets.py
WORKDIR /build
RUN python assets.py

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STUDIO_API=http://api:8080 MINIAPP_BIND=0.0.0.0
WORKDIR /app
COPY __init__.py server.py bot.py miniapp/
COPY static/ miniapp/static/
COPY --from=assets /build/vendor/ miniapp/static/
USER 10001:10001
EXPOSE 8081
ENTRYPOINT ["python", "-m", "miniapp.server"]
