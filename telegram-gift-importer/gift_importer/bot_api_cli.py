"""Protected local CLI; no token argument, no token-bearing logs."""
from __future__ import annotations
import argparse
import getpass
import json
import os
from pathlib import Path
import sys
import warnings

from .bot_api import BotGiftClient, TOKEN_ENV, save_recording
from .media import ImportFailure

class _RedactedArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # Even an accidental token on argv should never be echoed by argparse.
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid command arguments (details redacted). Use --help.\n")

def parser():
    p = _RedactedArgumentParser(description="Read official gift visuals for private staged rendering (no transactions).")
    p.add_argument("--prompt-token", action="store_true", help="Read token silently from a real terminal instead of environment.")
    commands = p.add_subparsers(dest="kind", required=True)
    for kind in ("regular","collectible"):
        q=commands.add_parser(kind)
        q.add_argument("--private-demo-only", action="store_true", required=True)
        q.add_argument("--output", type=Path, required=True, help="New directory; existing directory not overwritten.")
        if kind=="regular":
            q.add_argument("--id", required=True)
            q.add_argument("--title", required=True, help="Local display label; ordinary Gift has no name field.")
        else:
            q.add_argument("--name", required=True, help="Public unique gift name, without URL.")
    return p

def main(argv=None, *, transport=None, token=None):
    args=parser().parse_args(argv)
    try:
        if token is None:
            if args.prompt_token:
                if not sys.stdin.isatty():
                    raise ImportFailure("secure_token_terminal_required")
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    try:
                        token=getpass.getpass("Bot token (hidden): ")
                    except (getpass.GetPassWarning, EOFError):
                        raise ImportFailure("secure_token_terminal_required") from None
            else:
                token=os.environ.get(TOKEN_ENV,"")
        bot=BotGiftClient(token, private_demo_only=args.private_demo_only, transport=transport)
        payload, assets=(bot.regular(args.id,args.title) if args.kind=="regular" else bot.collectible(args.name))
        save_recording(args.output,payload,assets)
        # No file_id, slug, serial, name, token, or API response logged.
        print(json.dumps({"ok":True,"type":args.kind,"provenance":payload["provenance"],"asset_count":len(assets)}))
        return 0
    except ImportFailure as error:
        print(json.dumps({"ok":False,"error":error.code}),file=sys.stderr)
        return 1
    except Exception:
        print(json.dumps({"ok":False,"error":"bot_import_failed"}),file=sys.stderr)
        return 1

if __name__=="__main__":
    raise SystemExit(main())
