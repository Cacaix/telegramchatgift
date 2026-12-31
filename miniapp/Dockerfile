FROM python:3.11-slim AS assets
COPY miniapp/assets.py /build/assets.py
WORKDIR /build
RUN python assets.py

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STUDIO_API=http://api:8080 MINIAPP_BIND=0.0.0.0
WORKDIR /app
RUN pip install --no-cache-dir --only-binary=:all: pillow==13.0.0
COPY miniapp/__init__.py miniapp/server.py miniapp/bot.py miniapp/telegram_gifts.py miniapp/exports.py miniapp/avatars.py miniapp/
COPY miniapp/static/ miniapp/static/
COPY telegram-gift-importer/gift_importer/bot_api.py telegram-gift-importer/gift_importer/model.py telegram-gift-importer/gift_importer/media.py gift_importer/
COPY studio/avatar.py studio/errors.py studio/gift_transport.py studio/render_stream.py studio/video.py studio/wire.py studio/
COPY studio/resources/regular-gifts.json studio/resources/emoji.json studio/resources/gift-actions.json studio/resources/Unicode-LICENSE.txt studio/resources/
COPY --from=assets /build/vendor/ miniapp/static/
RUN install -d -o 10001 -g 10001 -m 0700 /var/lib/telegramchat-avatars
USER 10001:10001
EXPOSE 8081
ENTRYPOINT ["python", "-m", "miniapp.server"]
