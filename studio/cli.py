"""Composition root. Machine-readable output is UTF-8 NDJSON on stdout."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

from .adapters.catalog import LocalMedia
from .adapters.demo import demo_materials
from .adapters.import_cache import from_cache
from .adapters.jobs import Jobs
from .adapters.materials import read_material
from .adapters.native import NativeHost
from .adapters.results import Results
from .adapters.scene import read_scene
from .adapters.verify import OutputVerifier
from .errors import Problem, storage_error
from .media.application import Catalog
from .production.application import Production
from .staging.application import prepare


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Problem(
            "BAD_INPUT",
            "Проверьте параметры команды. Справка доступна с --help.",
            stage="read",
            field="/args",
        )


def parser():
    common = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    common.add_argument("--json", action="store_true", help="вывод JSON по одной записи на строку")
    common.add_argument("--workspace", type=Path, help="рабочая папка, по умолчанию .studio")
    common.add_argument("--host", type=Path, help="корень подготовленного нативного хоста Linux")
    root = Parser(
        prog="studio", parents=[common], description="Локальные постановочные ролики TelegramChat."
    )
    commands = root.add_subparsers(dest="command", required=True)

    def sub(name, help_text):
        return commands.add_parser(name, help=help_text, description=help_text, parents=[common])

    imp = sub("import", "Импортировать проверенную локальную версию ресурса.")
    imp.add_argument("--source", choices=["local", "demo", "cache"], required=True)
    imp.add_argument("--manifest", type=Path, help="манифест клавиатуры или подарка")
    imp.add_argument("--ref", help="точное имя версии, например gift@1")
    imp.add_argument(
        "--allow-public", action="store_true", help="явный допуск авторского материала к public-demo"
    )
    imp.add_argument(
        "--renderer-root", type=Path, help="каталог telegram-native-renderer-hd c демонстрационными данными"
    )
    sub("revoke", "Отозвать разрешение на новые выпуски.").add_argument("ref")
    for action, desc in [
        ("validate", "Проверить сцену и материалы."),
        ("plan", "Рассчитать план и его хеш."),
        ("render", "Выпустить проверенное видео."),
    ]:
        entry = sub(action, desc)
        entry.add_argument("scene", type=Path)
        if action == "render":
            entry.add_argument("--key", required=True, help="уникальный ключ запроса")
    sub("status", "Прочитать состояние задания и историю.").add_argument("job_id")
    sub("recover", "Сверить незавершённые задания после остановки.")
    sub("doctor", "Проверить нативный хост и кодировщик без выпуска.")
    return root


def emit(data, machine):
    kind = data["type"]
    if machine:
        if kind != "progress":
            print(json.dumps(data, ensure_ascii=False, separators=(",", ":")), flush=True)
        return
    if kind == "error":
        detail = " · ".join(
            str(x)
            for x in (
                data.get("jobId"),
                data["stage"],
                data["code"],
                data.get("eventId"),
                data.get("field"),
                data["message"],
            )
            if x and x != "/"
        )
        print(detail, file=sys.stderr, flush=True)
    elif kind == "valid":
        print(
            f"Сцена {data['sceneId']} · строк — {data['events']} · {data['durationMs']} мс · "
            f"{data['fps']} кадр/с · кадров — {data['frameCount']}"
        )
        print("Первые кадры строк — " + ", ".join(map(str, data["firstFrames"])))
        print("Проверка пройдена. SHA-256 плана", data["planDigest"])
    elif kind == "imported":
        print("Версии медиатеки — " + ", ".join(data["refs"]))
    elif kind == "revoked":
        print("Допуск отозван для", data["ref"])
    elif kind == "recovery":
        print("Сверено заданий —", len(data["jobs"]), *data["jobs"])
    elif kind in ("progress", "result", "status", "existing", "accepted"):
        label = {
            "Queued": "Задание принято",
            "Rendering": "Нативная отрисовка и кодирование",
            "Verifying": "Проверка видео и маркировки",
            "Failed": "Ошибка выпуска",
            "Completed": "Готово",
        }
        text = "Повтор запроса" if kind == "existing" else label[data["state"]]
        print(data["jobId"], data["state"], text, data.get("code", ""), flush=True)
        for path in data.get("paths", {}).values():
            print(path)
    else:
        print(json.dumps(data, indent=2, ensure_ascii=False), flush=True)


def import_material(args, media):
    if args.source == "demo":
        if args.manifest or args.ref or args.allow_public:
            raise Problem(
                "BAD_INPUT",
                "Демонстрационные версии используют фиксированные имена и допуски.",
                stage="assets",
            )
        renderer = args.renderer_root or (Path.cwd() / "telegram-native-renderer-hd")
        if not renderer.is_dir() and not args.renderer_root:
            renderer = Path(__file__).resolve().parents[1] / "telegram-native-renderer-hd"
        refs = [media.publish(item) for item in demo_materials(renderer)]
    else:
        if not args.manifest or args.renderer_root:
            raise Problem("BAD_INPUT", "Укажите --manifest для локального материала.", stage="assets")
        reader = from_cache if args.source == "cache" else read_material
        material = reader(args.manifest, args.ref, args.allow_public)
        refs = [media.publish(material)]
    return {"type": "imported", "refs": refs}


def dispatch(args, report):
    base = (
        getattr(args, "workspace", Path(os.environ.get("STUDIO_WORKSPACE", ".studio")))
        .expanduser()
        .resolve()
    )
    media = LocalMedia(base)
    if args.command == "import":
        return import_material(args, media)
    if args.command == "revoke":
        media.revoke(args.ref)
        return {"type": "revoked", "ref": args.ref}
    if args.command in ("validate", "plan", "render"):
        start = time.monotonic()
        prepared = prepare(read_scene(args.scene), Catalog(media))
        plan = prepared.plan.read()
        if args.command == "validate":
            return {
                "type": "valid",
                "sceneId": plan["sceneId"],
                "frameCount": plan["frameCount"],
                "fps": plan["output"]["fps"],
                "durationMs": plan["output"]["durationMs"],
                "events": len(plan["events"]),
                "firstFrames": [row["firstFrame"] for row in plan["events"]],
                "planDigest": prepared.plan.sha,
            }
        if args.command == "plan":
            return {"type": "plan", "planDigest": prepared.plan.sha, "plan": plan}
        elapsed = round((time.monotonic() - start) * 1000)
    root = getattr(args, "host", None)
    if not root and os.environ.get("STUDIO_HOST"):
        root = Path(os.environ["STUDIO_HOST"])
    host = NativeHost(root)
    if args.command == "doctor":
        return {"type": "environment", "versions": host.check(), "root": str(host.root)}
    service = Production(
        Jobs(base),
        Results(base),
        media,
        host,
        OutputVerifier(host),
        clock=time.monotonic,
        storage_exceptions=(OSError, sqlite3.Error),
    )
    if args.command == "status":
        return service.status(args.job_id)
    if args.command == "recover":
        return {"type": "recovery", "jobs": service.recover()}
    return service.render(prepared, args.key, report, elapsed)


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    machine = "--json" in argv
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        args = parser().parse_args(argv)
        data = dispatch(args, lambda message: emit(message, machine))
        emit(data, machine)
        return 4 if data["type"] == "existing" and data["state"] == "Failed" else 0
    except Problem as exc:
        emit(exc.public(), machine)
        return exc.exit_code
    except (OSError, sqlite3.Error):
        problem = storage_error()
        emit(problem.public(), machine)
        return problem.exit_code
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
