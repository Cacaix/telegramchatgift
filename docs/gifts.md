# Подарки Telegram в ChatActivity

[Пример диалога](examples/gifts.scene.json) показывает входящее сердце с подписью и исходящее коллекционное кольцо. Для каждого события `kind: "gift"` выберите `asset` из `GET /v1/gifts`. Поле `caption` необязательно. Telegram рисует подпись внутри карточки и сам меняет её высоту. Допустимо от 1 до 128 символов с видимым текстом.

```json
{
  "id": "heart",
  "kind": "gift",
  "senderId": "mira",
  "atMs": 750,
  "chatTime": "19:00",
  "asset": "love-heart@1",
  "caption": "Для тебя, с любовью!"
}
```

Сервис воспроизводит внешний вид подарка для `private-demo`. Он не меняет владельца, не проверяет баланс, не выставляет лоты, не покупает и не выводит NFT. Номер из публичной ссылки используется при выборе модели. Реальные владельцы, история передачи и адрес кошелька в кадр не попадают. Ссылка вида `t.me/nft/…` сама по себе не подтверждает, что предмет выведен в TON. Для визуализации такой карточки используется тип `collectible`. Операции с блокчейном отдельно описаны в [документации Telegram](https://core.telegram.org/api/gifts#withdraw-a-collectible-gift-to-the-ton-blockchain).

## Установка набора

Выполните из корня проекта в Linux или WSL после [подготовки среды](implementation.md#setup). Для обновления уже собранного хоста после добавления подписей нужна повторная компиляция Java.

```bash
source "$HOME/.cache/telegramchat/venv/bin/activate"
bash tools/prepare-host.sh --compile-only
python -m studio.gifts --starter
python tools/build-api.py
docker compose up -d --wait --wait-timeout 105
curl --fail http://127.0.0.1:8080/v1/gifts
curl --fail --remove-on-error -H 'Content-Type: application/json' \
  --data-binary @docs/examples/gifts.scene.json \
  http://127.0.0.1:8080/v1/render -o gifts.mp4
```

[Импортёр](../studio/gifts.py) получает исходные TGS на этапе подготовки. При повторном запуске `--starter` он проверяет уже установленные версии локально. При ошибке загрузки команда завершится с ненулевым кодом и укажет неготовые версии. Успешные версии остаются на диске. Если источник изменил анимацию, проверку хеша нужно повторить при обновлении каталога.

Каталог по умолчанию хранится в `.studio/gifts` и подключается в Compose только для чтения. Для другого пути используйте `--output` при импорте и переменную `STUDIO_GIFT_DIR` при запуске Compose. Контейнер проверяет и загружает файлы до прогрева. После изменения каталога перезапустите `docker compose restart api` и дождитесь готовности. Пересборка образа при добавлении материалов не требуется. Без каталога `GET /v1/gifts` возвращает пустой список, встроенные примеры доступны отдельно.

## Какие данные используются

| Вид | Что видит клиент | Откуда получены материалы |
|---|---|---|
| Обычный, `regular` | Название, версия и каталожное количество Stars | [Снимок каталога Gift Club](https://gift-club.github.io/telegram-gifts-dataset/gift-collections/), анимация из [Gift Changes](https://api.changes.tg/). Хеш декодированного файла сверяется с [локальным списком](../studio/resources/regular-gifts.json). |
| Коллекционный, `collectible` | Название, модель, фон, символ и версия | Из выбранной страницы Telegram получены TGS модели, названия атрибутов и четыре цвета. Векторный узор загружается из [Gift Changes](https://api.changes.tg/). Для трёх примеров [закреплены](../studio/resources/collectible-gifts.json) атрибуты, цвета и хеши модели и узора. |
| Импорт через официальный Bot API | Те же поля соответствующего вида | Отдельный [импортёр Bot API](../telegram-gift-importer/BOT-API.md) записывает проверенный комплект. Ключ бота остаётся за пределами рендера. |

В начальный набор входят Love Heart, Teddy Bear, Gift Box, Red Rose, Birthday Cake, Bouquet of Flowers, Champagne Bottle, Trophy, Diamond Ring и Gem. У [Diamond Ring](https://t.me/nft/DiamondRing-1), [Heart Locket](https://t.me/nft/HeartLocket-1) и [Precious Peach](https://t.me/nft/PreciousPeach-1) есть отдельные коллекционные варианты. Обычное кольцо имеет версию `diamond-ring@1`, коллекционное — `diamond-ring-silver@1`. Rocket исключён из набора из-за выражения в Lottie, которое запрещено валидатором.

Каталожное количество Stars — справочное поле снимка, без оценки рыночной стоимости. Начальный набор использует внешние архивы. Он явно помечен `public-third-party-mirror-private-demo`. Для Love Heart хеш декодированной анимации совпал с [результатом предыдущей проверки через Bot API](../telegram-gift-importer/LIVE-VERIFICATION.json). Источник `telegram-bot-api-readonly` зарезервирован для комплектов отдельного официального импортёра. Публичный доступ к файлу не даёт разрешения на коммерческую публикацию.

## Добавление отдельного подарка

```bash
python -m studio.gifts --regular 5170145012310081615 --ref heart@1
python -m studio.gifts --collectible https://t.me/nft/DiamondRing-2 --ref ring@1
docker compose restart api
```

Для обычных подарков поддерживаются ID из закреплённого каталога. Для других обычных подарков или официального источника используйте [Bot API](https://core.telegram.org/bots/api#getavailablegifts). Например, для уже полученного манифеста выполните `python -m studio.gifts --manifest /path/to/regular.json --ref special@1`. Имена версий неизменяемы. Изменённому комплекту дайте следующую версию.

Для новой публичной ссылки требуется доступная страница Telegram с анимированной моделью и поддерживаемым символом. При изменении структуры страницы, отсутствии палитры, неподдерживаемом формате или несовпадении хешей импорт завершится ошибкой. Подмена демонстрационным рисунком не выполняется. При рендере принимается только локальная ссылка `asset`. HTTP-служба не обращается к маркетплейсам или Telegram.

### Проверка

Для отдельного окружения Python без сборки хоста установите `python -m pip install -e . -e ./telegram-gift-importer`. В окружении `tools/prepare-host.sh --build` оба пакета уже есть.

Для локального CLI добавьте нужные версии в его медиатеку. Эти команды не нужны клиенту HTTP.

```bash
for ref in love-heart@1 diamond-ring-silver@1; do
  studio import --source local --manifest ".studio/gifts/$ref/manifest.json" --ref "$ref"
done
studio validate docs/examples/gifts.scene.json
```

[Тесты импорта](../tests/test_gifts.py) работают без сети в подготовленном окружении. Для проверки всех 13 карточек на работающем экземпляре с установленным набором выполните `python -B -O -m tests.gift_acceptance`. Тест проверит каталог, отказ для неизвестной версии и публичной сцены, а затем декодирует 780 кадров с 13 подарками. Для сохранения ролика и JSON укажите `STUDIO_GIFT_OUTPUT` с путём к новой папке.
