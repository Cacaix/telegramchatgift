"""Optional launcher for a dedicated Telegram bot. No renderer access or chat storage."""

import argparse
import json
import os
import time
import urllib.error
import urllib.request

from miniapp.server import public_origin, public_prefix


def launch(message, url, allowed):
    chat = message.get("chat", {})
    command = (message.get("text") or "").split(maxsplit=1)
    if (
        chat.get("type") != "private"
        or not command
        or command[0].split("@")[0] not in {"/start", "/app"}
        or (allowed and chat.get("id") not in allowed)
    ):
        return None
    return {
        "chat_id": chat["id"],
        "text": "Соберите диалог, добавьте подарки и сохраните постановочное видео.",
        "reply_markup": {"inline_keyboard": [[{"text": "Открыть студию", "web_app": {"url": url}}]]},
    }


def call(token, method, params):
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        json.dumps(params).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        payload = json.load(response)
    if not payload.get("ok"):
        raise ValueError
    return payload["result"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--menu-only", action="store_true", help="Only set the default menu button")
    args = parser.parse_args()
    token = os.environ.get("MINIAPP_BOT_TOKEN", "").strip()
    origin = public_origin(os.environ.get("MINIAPP_URL", "").strip())
    url = origin + public_prefix(os.getenv("MINIAPP_PATH", "")) + "/"
    if not token:
        parser.error("Provide MINIAPP_BOT_TOKEN")
    allowed = {int(x) for x in os.getenv("MINIAPP_USERS", "").split(",") if x.strip()}
    try:
        if not args.menu_only and call(token, "getWebhookInfo", {}).get("url"):
            raise SystemExit("Webhook in use. Use --menu-only with your existing bot.")
        call(
            token,
            "setChatMenuButton",
            {"menu_button": {"type": "web_app", "text": "Студия", "web_app": {"url": url}}},
        )
    except (OSError, ValueError):
        raise SystemExit(
            "Telegram rejected the request or is unavailable. Check your configuration."
        ) from None
    print("Menu configured.")
    if args.menu_only:
        return
    offset = 0
    while True:
        try:
            updates = call(
                token, "getUpdates", {"offset": offset, "timeout": 25, "allowed_updates": ["message"]}
            )
            for update in updates:
                offset = update["update_id"] + 1
                reply = launch(update.get("message", {}), url, allowed)
                if reply:
                    call(token, "sendMessage", reply)
        except urllib.error.HTTPError as error:
            if error.code in (401, 409):
                raise SystemExit("Check token and ensure that only one bot receives updates.") from None
            time.sleep(5)
        except (OSError, ValueError):
            time.sleep(5)


if __name__ == "__main__":
    main()
