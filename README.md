# TelegramChat

Локальная программа для выпуска постановочных видео с вымышленным диалогом. Задайте участников, реплики и время в JSON. HTTP API отдаёт видео потоком, а команда `studio render` сохраняет проверенный MP4, контрольные кадры и отчёт. По умолчанию в кадре видна пометка «ПОСТАНОВКА». Программа не входит в аккаунт, не отправляет сообщения и не проводит платежи.

## Telegram Mini App

При наличии [образа рендерера](docs/http-api.md#setup) выполните из корня проекта следующую команду.

```bash
docker compose up -d --build --wait --wait-timeout 120 api miniapp
```

Откройте [Chat Studio](http://127.0.0.1:8081/). Нажмите на участника, чтобы задать фото и статус. Выберите, чей экран показывать, добавьте сообщения и [подарки](docs/gifts.md), затем нажмите «Создать видео». В Mini App с настроенным ключом доступна [загрузка подарков из Telegram по ID и ссылке на NFT](docs/miniapp.md#telegram-import). Черновик сохраняется на устройстве. Локальный запуск работает без бота. Для запуска внутри Telegram настройте [HTTPS и кнопку меню](docs/miniapp.md). Для отдельного бота предусмотрены команды `/start` и `/app`.

Добавьте сообщения в редакторе или откройте готовую сцену через «…» → «Загрузить JSON». В [сборке с FlorisBoard](docs/http-api.md#live-keyboard) можно выбрать, какие ответы набирать на клавиатуре. Нажмите на смайлик в поле сообщения или загрузите [пример с эмодзи](docs/examples/live-emoji.scene.json) либо [пример с подарком и набором](docs/examples/live-gift.scene.json). Нажмите на время справа от реплики, чтобы перейти к ней в предпросмотре.

В «Настройках» на вкладке «Видео» выберите модель экрана, 24, 30 или 60 кадров/с и видимость надписи «ПОСТАНОВКА». Здесь же можно включить анимированный статус «печатает» перед сообщениями собеседника. Посмотрите [пример для iPhone 17 Pro Max с частотой 60 кадров/с](docs/examples/iphone.scene.json) и [описание настроек](docs/miniapp.md#video).

После появления счётчика кадров студию можно закрыть. Вернитесь в «…» → «Недавние видео», чтобы скачать проверенный MP4. Готовые файлы доступны до 10 минут. Если требуется остановить работу, откройте ход создания ролика и нажмите «Отменить рендер».

## HTTP API в Docker

Если образ `telegramchat-api:local` уже собран, запустите в корне проекта следующие команды PowerShell. При первой установке см. [сборку образа](docs/http-api.md#setup).

```powershell
docker compose up -d --wait --wait-timeout 105 api
curl.exe --fail --remove-on-error -H "Content-Type: application/json" --data-binary "@docs/examples/floris.scene.json" http://127.0.0.1:8080/v1/render -o chat.mp4
```

Сервис прогревает JVM и открывает чистый `ChatActivity` для каждого запроса. Ответ содержит фрагментированный MP4. Успех подтверждает корректное завершение HTTP-потока. [Контракт, ошибки и замеры](docs/http-api.md).

### Подарки Telegram

Уведомление над подарком по умолчанию выбирается автоматически, без цены. В редакторе откройте «Подарок» → «Событие подарка», чтобы показать улучшение, продажу или другое действие. [Все варианты](docs/gifts.md#actions) · [Пример JSON](docs/examples/gift-actions.scene.json)

[Установите каталог](docs/gifts.md) командой `python -m studio.gifts --starter` в подготовленном Linux или WSL. Если контейнер уже работает, выполните `docker compose restart api` и дождитесь готовности. В наборе 10 обычных и 3 коллекционных подарка. Проверить список и снять [сцену с сердцем и кольцом](docs/examples/gifts.scene.json) можно из PowerShell.

```powershell
curl.exe --fail http://127.0.0.1:8080/v1/gifts
curl.exe --fail --remove-on-error -H "Content-Type: application/json" --data-binary "@docs/examples/gifts.scene.json" http://127.0.0.1:8080/v1/render -o gifts.mp4
```

## Локальный CLI

В подготовленном рабочем каталоге на Windows откройте PowerShell. Команды выполняются из корня проекта через Ubuntu 24.04 в WSL.

```powershell
.\studio.ps1 doctor
.\studio.ps1 validate docs/examples/minimal.scene.json
.\studio.ps1 render docs/examples/minimal.scene.json --key chat-evening-01
```

Для сцены с подарком и записанным вводом один раз импортируйте локальные материалы.

```powershell
.\studio.ps1 import --source demo
.\studio.ps1 plan docs/examples/floris.scene.json --json
.\studio.ps1 render docs/examples/floris.scene.json --key chat-floris-01
```

На подготовленном Linux запустите `source ~/.cache/telegramchat/venv/bin/activate` и используйте `studio` вместо `.\studio.ps1`. Для новой машины см. [установку и проверку среды](docs/implementation.md#setup).

**Платформа.** Клиент HTTP может работать на любом устройстве с доступом к сервису. Сцену и план можно проверить обычным Python на Windows или Linux. При выпуске Robolectric открывает штатный `org.telegram.ui.ChatActivity` из исходников Telegram для Android. Экран сам размещает сообщения, разделитель даты и поле ввода. Доступны статический профиль клавиатуры, запись ввода и живой набор FlorisBoard через HTTP. Для сборки нужны Linux x86_64, JDK и Android SDK. Телефон, эмулятор и APK для пользователя не требуются. Подробнее о [выборе движка](docs/architecture/decisions.md#renderer).

Если вы обновляете уже собранный проект, один раз выполните в WSL `bash tools/prepare-host.sh --build`. Для нового плана используйте новый ключ. Подробнее о [сборке и работе ChatActivity](docs/implementation.md#chat-activity).

## Своя сцена

1. Скопируйте [две реплики](docs/examples/minimal.scene.json), [статическую клавиатуру с подарком](docs/examples/static.scene.json) или [запись трёх ответов](docs/examples/floris.scene.json). В примере с записью текст и моменты отправки ответов связаны с профилем. Для произвольного диалога начните с двух реплик.
2. Измените `participants`, `text` и `atMs`. Поле `atMs` задаёт время появления в ролике в миллисекундах, `chatTime` задаёт часы в чате. Необязательное поле `chatDate` задаёт день переписки в формате `YYYY-MM-DD`. По умолчанию это 25 декабря 2025 года. Между строками оставьте минимум 250 мс. Последняя анимация должна успеть завершиться.
3. Запустите `validate`, затем `render` с новым ключом. Повтор того же плана с тем же ключом возвращает прежнее задание. Изменённый план с прежним ключом даёт `KEY_CONFLICT`.

В конце `render` выводит ID задания и три пути. В Windows откройте `.studio\results\<ID>\` в папке проекта. Внутри лежат **video.mp4**, **contact.png** и **receipt.json**. Внешний вид и читаемость проверьте по кадрам. Команда `status <ID> --json` показывает историю, а `recover` сверяет незавершённые попытки после сбоя. Все команды используют один и тот же `--workspace`, по умолчанию `.studio`.

## Документация

| Задача | Документ |
|---|---|
| Редактор для телефона и компьютера, подключение бота | [Telegram Mini App](docs/miniapp.md) |
| Потоковый MP4, подготовка образа и проверка задержки | [HTTP API](docs/http-api.md) |
| Установка, профили, диагностика и выполненные испытания | [Реализация и проверка](docs/implementation.md) |
| Входные поля, команды и протокол | [Контракты](docs/architecture/contracts.md) · [JSON Schema](docs/contracts/scene.v1.schema.json) |
| Устройство кода и границы модулей | [Архитектура](docs/architecture.md) · [Решения](docs/architecture/decisions.md) |
| Что должна уметь программа | [Требования](docs/requirements.md) · [Приёмка](docs/acceptance.md) |
| Исходная версия и совместимость | [Разбор прототипа](docs/architecture/baseline.md) · [Переход](docs/architecture/migration.md) · [Отчёт о проектировании](docs/report.md) |

Дополнительные режимы доступны через прежние инструменты. См. [нативный рендерер](telegram-native-renderer-hd/README.md), [импортёр подарков](telegram-gift-importer/README.md) и [захват FlorisBoard](florisboard-native-jvm/README.md).
