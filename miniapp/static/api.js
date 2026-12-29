const tg = window.Telegram?.WebApp;
const auth = tg?.initData ? { Authorization: "tma " + tg.initData } : {};
const errorText = {
  IME_UNAVAILABLE: "На этом рендерере нет FlorisBoard. Выключите клавиатуру и повторите попытку.",
  KEY_UNAVAILABLE: "Используйте русские или английские буквы, цифры и знаки .,?!:;- без двойных пробелов.",
  DRAFT_UNDERSAMPLED: "Недостаточно времени на нажатия. Увеличьте паузу перед отправкой.",
  GIFT_REFERENCE: "Проверьте ссылку t.me/nft/… или укажите числовой ID подарка.",
  GIFT_NOT_FOUND: "Telegram не нашёл этот подарок. Проверьте ссылку или номер.",
  GIFT_UNSUPPORTED: "Формат этого подарка пока не поддерживается.",
  GIFT_BUSY: "Telegram занят. Подождите пару секунд и повторите запрос.",
  GIFT_LIMIT: "В одной сцене можно использовать до восьми разных подарков из Telegram.",
  TELEGRAM_UNAVAILABLE: "Нет ответа от Telegram. Повторите попытку позже.",
  OPEN_IN_TELEGRAM: "Откройте студию заново через меню бота в Telegram.",
  ACCESS_DENIED: "Этот аккаунт не имеет доступа к студии.",
  WORKER_BUSY: "Сейчас создаётся другое видео. Повторите через несколько секунд.",
  VIDEO_LIMIT: "Ролик получился слишком большим. Сократите его или выберите 24 кадра/с.",
  VIDEO_INTERRUPTED: "Поток видео прервался до конца проверки. Создайте ролик ещё раз.",
  VIDEO_INVALID: "Ролик не прошёл проверку. Попробуйте создать его ещё раз.",
  STAGE_TIMEOUT: "Не удалось закончить ролик вовремя. Попробуйте сократить сцену.",
  BAD_INPUT: "Проверьте параметры сцены и повторите попытку.",
  NOT_READY: "Рендерер временно недоступен. Черновик останется на устройстве. Повторите попытку позже.",
  WARMING_UP: "Рендерер ещё запускается. Попробуйте через несколько секунд.",
  LAYOUT_OVERFLOW: "Сообщение не помещается на экране. Сократите текст.",
  ASSET_MISSING: "Одного из подарков больше нет в каталоге. Выберите другой.",
  INVALID_ORIGIN: "Адрес не совпадает с настройками студии.",
  EXPIRED: "Срок ссылки истёк. Создайте видео заново.",
  DELIVERY_BUSY: "Бот отправляет другой файл. Попробуйте через несколько секунд.",
  DELIVERY_FAILED: "Не удалось подтвердить отправку. Проверьте чат с ботом или скачайте в браузере.",
  BOT_CHAT_UNAVAILABLE: "Откройте личный чат с ботом, нажмите «Старт» и повторите отправку.",
  DOCUMENT_LIMIT: "Этот файл слишком большой для бота. Скачайте его в браузере.",
};
async function request(path, options = {}) {
  const response = await fetch(path, { ...options, headers: { ...auth, ...options.headers } });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    const error = new Error(errorText[err.code] || err.message || "Ошибка сервера. Попробуйте ещё раз.");
    error.code = err.code;
    throw error;
  }
  return response;
}

export { tg, request, errorText };
