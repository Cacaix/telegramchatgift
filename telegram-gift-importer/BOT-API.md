# Official Telegram Bot API adapter (V8.1)

This new read-only path supports **Bot API 10.4+** (the November 9, 2026
release introduced getUniqueGift; verified against the current 10.5
documentation on December 26, 2026). It uses the official hosted HTTPS
endpoint, not a marketplace, web scrape, mirror, or MTProto user session.

- [getUniqueGift](https://core.telegram.org/bots/api#getuniquegift):
  returns a UniqueGift with base_name, name, model, symbol and backdrop.
  Only visual attributes are projected. Its returned unique name is matched
  to the requested public name, then discarded along with the unique number,
  publisher information and the rest of the response.
- [getAvailableGifts](https://core.telegram.org/bots/api#getavailablegifts):
  returns Gifts.gifts[]. Match the caller's gift ID exactly, then use its
  sticker and star_count. The API does not provide an ordinary Gift title;
  the display title must be supplied by the caller.
- [getFile](https://core.telegram.org/bots/api#getfile):
  obtains a File from the selected visual Sticker.file_id. Validate stable
  file_unique_id and size if provided, accept only bounded safe relative
  paths, and download the bytes from the same official service.
- [UniqueGiftBackdropColors](https://core.telegram.org/bots/api#uniquegiftbackdropcolors):
  symbol_color maps directly to native renderer pattern_color.

No getUpdates, getMe, profiles, chat history, ownership lists, sending gifts,
messages, payments, upgrading, transferring, burning, or other write
operations. The request transport denies other Bot API routes, nonofficial
origins and redirects (including same-origin redirects), uses verified TLS,
bounds JSON and binary responses, and emits sanitized status/error codes.
The API token is never accepted as a command-line argument, shown in error
messages, included in logs, written in manifests, or put in source archives.
Do not enable HTTP debugging or browser proxy URL logging with a Bot token.
A Bot token grants broad capabilities outside this importer; use a dedicated
authorized bot, keep the token out of chat/source/shell history, and revoke or
rotate it after use if it was exposed. This importer does not change the bot
or revoke a token on your behalf.

## Run locally

Use Python 3.11+. The Bot API module and vector validators use the standard
library; the original importer also offers optional raster/MTProto paths.
Start in the source directory. Use a hidden local terminal prompt (preferred):

```sh
mkdir -p output
python -m gift_importer.bot_api_cli --prompt-token collectible \
  --name PlushPepe-900 --output output/collectible --private-demo-only
python -m gift_importer.bot_api_cli --prompt-token regular \
  --id 5170145012310081615 --title "Love Heart" \
  --output output/regular --private-demo-only
```

On Windows use PowerShell with commands on one line. The caller can alternatively
inject TELEGRAM_BOT_TOKEN through a secure environment/secret manager, and
omit --prompt-token. Never store your token in a committed .env or shell
history. The prompt requires a real terminal and refuses an echo fallback.

Both commands expect a **new output directory** (its parent must exist). An
existing directory is not overwritten. The caller-provided private-demo
attestation is explicit; public access and a valid token do NOT grant
commercial reproduction rights. The earlier grant-checked local and MTProto
adapters remain separate; this new Bot API path is only for the requested
private technical demonstration. Before external advertising distribution,
confirm the applicable rights and Telegram terms.

## Native V8.1 integration

Each directory has regular.json or collectible.json, animation.tgs and its
validated, byte-for-byte decompressed animation.json; collectible also has
pattern.tgs and pattern.json. Choose that manifest in the renderer's
official Bot API provenance mode. Its contents include:

- schema:1; provenance: telegram-bot-api-readonly; demo_only:true,
  private_demo_only:true; commercial_rights_claimed:false.
- Persistent staged display label: STAGED DEMO — NOT AN ACTUAL TRANSACTION.
- title plus ordinary stars, or model_name/pattern_name and four true RGB
  values in backdrop. No real serial, user/owner/publisher identifier, real
  receipt or financial event is retained.
- Source evidence naming only official method names/documentation, live
  authenticated acquisition and selected visual metadata. The
  catalog_asset_url field is an official API documentation link, **not** the
  actual token-bearing media URL.
- For each visual role: original TGS bytes, SHA-256 and length, decoded
  Lottie SHA-256 and length, dimensions, fps and in/out points.
  Existing bounded vector-only decoder rejects malformed gzip/JSON, external
  assets, expressions, unsupported layers, cycles and invalid timelines.
  Currently native animated TGS only; other sticker formats are rejected
  explicitly, not silently replaced or falsely claimed as real.

HTTP/authentication/rate-limit failures are surfaced safely; no redirect,
mirror, or account workaround. The adapter does not retry or fall back.
If an injected offline transport is used, it is always tagged
synthetic-fixture and test_only:true; it cannot claim official live provenance
through the standard API. The renderer must reject synthetic fixtures in the
official-only mode.

## Tests

```sh
python -m unittest discover -s tests -p test_bot_api.py -v
python -m unittest discover -s tests -v
```

The Bot API tests use exact documented JSON structures with self-authored
fictional Lottie artwork and a fake transport. They exercise success cases,
privacy projection, strict response size/identity/path/hash handling,
deny-by-default HTTP methods and origins, 403/429-style redacted errors,
redirect refusal, invalid metadata rejection, private staged-file output,
CLI secret handling and non-overwriting behavior. There are also prior tests
for the original generic visual importer; its optional MTProto tests need
Telethon==1.45.0.

See LIVE-VERIFICATION.json for the one authorized official test's sanitized
actual acquisition timing and hash evidence. No real asset bytes, token,
token-bearing URL, file IDs, API raw replies, real owner or user data are
included in this source-only distribution. The native renderer independently
checks the raw source TGS hashes and gzip-decoded bytes.
