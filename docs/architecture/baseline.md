# Исходная архитектура · 7d44474

[К целевой архитектуре](../architecture.md) · [План перехода](migration.md)

За исходную точку принят коммит `7d44474e37f0f3c5db69e4f1789bb296b81e0026`. Здесь описана ветка записи MP4. Факты о прототипе отделены от [требований к следующей версии](../requirements.md). Время генерации и показатели видео взяты из сохранённых отчётов. Это не результат повторного нативного запуска.

Ссылки на файлы ведут к текущей рабочей копии. Для исходного содержимого, например быстрого запуска, используйте `git show 7d44474:telegram-native-renderer-hd/scripts/quick-test.sh`. Изменения после этой ревизии описаны в [отчёте о реализации](../implementation.md).

## Путь от входа к ролику

```mermaid
flowchart TD
    bot["Bot API · только чтение"] --> api["bot_api.py + bot_api_cli.py"]
    api --> official["run-official-bot-gift-recording.py"]
    official -->|запуск без токена| run["run-recording.sh"]
    official -->|проверенный локальный манифест| gift["RecordingGiftInput"]
    local["Локальные ресурсы или Telethon"] --> cache["GiftImporter → AssetCache"]
    cache --> prep["prepare-imported-recording.py"]
    prep --> gift
    floris["FlorisBoard · отдельный запуск Compose"] -->|PNG и trace.json| norm["import-florisboard-capture.py"]
    norm -->|профиль| keyboard["KeyboardLayerInput + FlorisBoardMotion"]
    generic["Статическая клавиатура"] --> keyboard
    run -->|Gradle| cold["run-native.sh → prepare.py"]
    run -->|готовый classpath| quick["quick-test.sh"]
    cold --> test["NativeRenderTest · JUnit / Robolectric"]
    quick --> test
    run -->|без импорта| demo["prepare-recording-assets.py"]
    demo -->|локальная анимация| test
    gift --> test
    keyboard --> test
    test -->|экран, реплики, подарок| cap["StreamingNativeCapture"]
    test --> layer["KeyboardCaptureLayer"]
    layer -->|черновик и кадры клавиатуры| cap
    cap -->|rawvideo| ff["FFmpeg"]
    ff --> mp4["MP4"]
    cap -->|метрики| qa["verify-recording.py · ffprobe + FFmpeg"]
    mp4 --> qa
    qa --> report["Отчёт и контрольные кадры"]
```

Стрелки показывают запуск и передачу данных. В прототипе запись MP4 всегда содержит подарок. Можно выбрать импортированный ресурс, по умолчанию используется синтетический. Клавиатура необязательна. При воспроизведении FlorisBoard движок читает заранее записанные состояния. Подключение к аккаунту для синтетической сцены не требуется.

| Наблюдение в коде | Последствие для переписывания |
|---|---|
| [NativeRenderTest.java](../../telegram-native-renderer-hd/fixture/NativeRenderTest.java) задаёт реплики и собирает Android-экран. | Изменение диалога требует редактирования Java. Вынести сценарий в отдельную модель. |
| [Служебное сообщение подарка](../../telegram-native-renderer-hd/fixture/NativeRenderTest.java) всегда получает ID 3 и время +180 с. В [сцене с тремя ответами](../../telegram-native-renderer-hd/fixture/NativeRenderTest.java) перед ним уже шесть строк. | Разделить идентификатор события, порядок показа и отображаемое время переписки. |
| [StreamingNativeCapture](../../telegram-native-renderer-hd/fixture/StreamingNativeCapture.java) рассчитывает расписание, управляет анимацией и запускает FFmpeg. | Воспроизводимость таймингов сегодня зависит от графического окружения. |
| [Импортёр](../../telegram-gift-importer/gift_importer/media.py#L5) принимает TGS до 2 МиБ и JSON до 8 МиБ. [Путь Bot API](../../telegram-native-renderer-hd/scripts/run-official-bot-gift-recording.py#L27) допускает 256 КиБ и 4 МиБ. | Проверять совместимость с выбранным профилем до запуска JVM. Сохранить повторную проверку на границе процесса. |
| [Быстрый запуск](../../telegram-native-renderer-hd/scripts/quick-test.sh) ищет временный файл Gradle. Все восемь shell-скриптов в Git имеют режим `100644`. | Зафиксировать команду сборки, classpath и исполняемые файлы. Проверять запуск на чистой Linux-машине. |

### Что ещё важно сохранить

- [Ветка PNG и пакет WebM](../../telegram-native-renderer-hd/README.md) существует отдельно от потоковой записи. [encode.py](../../telegram-native-renderer-hd/scripts/encode.py) проверяет десять каталогов по 84 кадра. Эти значения не ограничивают произвольные сценарии MP4.
- [Трасса FlorisBoard](../../florisboard-native-jvm/full-capture/trace.json) содержит относительное время ввода. В [нормализованном профиле](../../telegram-native-renderer-hd/profiles/florisboard-original-full/floris-motion.json) 31 отсчёт и 6 уникальных PNG. Во время записи [слой клавиатуры](../../telegram-native-renderer-hd/fixture/KeyboardLayerInput.java) учитывает сдвиг 400 мс. Связи с системным IME нет.
- [Проверка MP4](../../telegram-native-renderer-hd/scripts/verify-recording.py) анализирует параметры файла и изменение пикселей в заданной области. Смена хеша области не доказывает, что в кадре видны нужная карточка и маркировка. Существенные условия проверяются через `assert` и могут отключаться при оптимизации Python.
- [Кэш импортёра](../../telegram-gift-importer/gift_importer/cache.py#L25) использует POSIX-вызовы. Сборка JNI рассчитана на Linux. Поддержку Windows всего конвейера предстоит оценивать отдельно.

## Происхождение контрольных чисел

| Наблюдение | Проверяемый источник |
|---|---|
| Три отправки на 1 400, 3 500 и 5 600 мс, подарок на 6 550 мс, последняя строка на 8 900 мс | [Метрики захвата](../../telegram-native-renderer-hd/profiles/florisboard-original-full/verification/capture-metrics.json) и [формирование событий](../../telegram-native-renderer-hd/fixture/StreamingNativeCapture.java) |
| 12 состояний поля, включая начальное пустое и три очистки | [Журнал черновика](../../telegram-native-renderer-hd/profiles/florisboard-original-full/verification/native-draft-trace.json) |
| Восемь анимаций строк длительностью 250 мс | [Журнал событий](../../telegram-native-renderer-hd/profiles/florisboard-original-full/verification/native-events.txt) |
| 315 декодированных кадров, 30 кадров/с, 10,5 с, без звука | [Сохранённая проверка](../../telegram-native-renderer-hd/profiles/florisboard-original-full/verification/verification.json) |
| Базовый ролик 6 с и режим реального времени | [Отчёт V6](../../telegram-native-renderer-hd/docs/v6-verification.md) |
| Статическая клавиатура и геометрия поля ввода | [Отчёт V7](../../telegram-native-renderer-hd/docs/v7-verification.md) |
| Для двух примеров прогретый запуск с проверкой занял 31,9998 и 30,6506 с, без получения ресурсов | [Отчёт Bot API](../../telegram-native-renderer-hd/docs/official-bot-api/generation-report-ru.md) |

Трасса и метрики позволяют проверить расписание независимо от Android. Для сравнения пикселей потребуется заново получить исходный ролик в закреплённой среде. Исходные материалы сторонних подарков и итоговые видео в репозитории отсутствуют.
