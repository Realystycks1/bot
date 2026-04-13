import asyncio
import html
import logging
import os
import sqlite3
from contextlib import closing
from typing import Dict, List, Optional, Tuple

from deep_translator import GoogleTranslator
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

# =========================
# CONFIG
# =========================
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "8723935659:AAE1lDl65SbFqNULJqUyU81RAKtH95zBKWc")
ADMIN_LOGIN = "Realystycks"
ADMIN_PASSWORD = "ggvp228337"
DB_PATH = os.getenv("BOT_DB_PATH", "bot.db")

logging.basicConfig(
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# =========================
# STATES
# =========================
(
    ADMIN_LOGIN_STATE,
    ADMIN_PASSWORD_STATE,
    ADMIN_MENU_STATE,
    ADMIN_SET_BROADCAST_STATE,
    ADMIN_SET_PROMO_STATE,
) = range(5)

# =========================
# LANGUAGES
# code, display_name, flag
# =========================
LANGUAGES: List[Tuple[str, str, str]] = [
    ("en", "English", "🇬🇧"),
    ("ru", "Русский", "🇷🇺"),
    ("hi", "हिन्दी", "🇮🇳"),
    ("pl", "Polski", "🇵🇱"),
    ("fr", "Français", "🇫🇷"),
    ("es", "Español", "🇪🇸"),
    ("de", "Deutsch", "🇩🇪"),
    ("pt", "Português", "🇵🇹"),
    ("it", "Italiano", "🇮🇹"),
    ("tr", "Türkçe", "🇹🇷"),
    ("uk", "Українська", "🇺🇦"),
    ("ar", "العربية", "🇸🇦"),
    ("zh-CN", "中文", "🇨🇳"),
    ("ja", "日本語", "🇯🇵"),
    ("ko", "한국어", "🇰🇷"),
    ("nl", "Nederlands", "🇳🇱"),
    ("sv", "Svenska", "🇸🇪"),
    ("no", "Norsk", "🇳🇴"),
    ("da", "Dansk", "🇩🇰"),
    ("fi", "Suomi", "🇫🇮"),
    ("cs", "Čeština", "🇨🇿"),
    ("ro", "Română", "🇷🇴"),
    ("hu", "Magyar", "🇭🇺"),
    ("el", "Ελληνικά", "🇬🇷"),
    ("he", "עברית", "🇮🇱"),
    ("id", "Bahasa Indonesia", "🇮🇩"),
    ("ms", "Bahasa Melayu", "🇲🇾"),
    ("th", "ไทย", "🇹🇭"),
    ("vi", "Tiếng Việt", "🇻🇳"),
    ("bn", "বাংলা", "🇧🇩"),
    ("ur", "اردو", "🇵🇰"),
    ("fa", "فارسی", "🇮🇷"),
    ("ta", "தமிழ்", "🇮🇳"),
    ("te", "తెలుగు", "🇮🇳"),
    ("mr", "मराठी", "🇮🇳"),
    ("sr", "Српски", "🇷🇸"),
]

LANGUAGE_MAP: Dict[str, str] = {code: name for code, name, _ in LANGUAGES}


# =========================
# DATABASE
# =========================
class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    language_code TEXT,
                    is_admin INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bot_config (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
                """
            )

            defaults = {
                "broadcast_text": "",
                "broadcast_media_type": "",   # text/photo/video
                "broadcast_file_id": "",
                "promo_link": "",
                "promo_code": "",
            }

            for key, value in defaults.items():
                conn.execute(
                    "INSERT OR IGNORE INTO bot_config (key, value) VALUES (?, ?)",
                    (key, value),
                )

    def upsert_user(self, user_id: int, username: Optional[str], first_name: Optional[str]) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO users (user_id, username, first_name)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    username=excluded.username,
                    first_name=excluded.first_name,
                    updated_at=CURRENT_TIMESTAMP
                """,
                (user_id, username, first_name),
            )

    def set_user_language(self, user_id: int, language_code: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                UPDATE users
                SET language_code = ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
                """,
                (language_code, user_id),
            )

    def get_user_language(self, user_id: int) -> Optional[str]:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT language_code FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            return row["language_code"] if row and row["language_code"] else None

    def set_admin(self, user_id: int, is_admin: bool) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                UPDATE users
                SET is_admin = ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
                """,
                (1 if is_admin else 0, user_id),
            )

    def is_admin(self, user_id: int) -> bool:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT is_admin FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            return bool(row and row["is_admin"])

    def set_config(self, key: str, value: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO bot_config (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (key, value),
            )

    def get_config(self, key: str, default: str = "") -> str:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT value FROM bot_config WHERE key = ?",
                (key,),
            ).fetchone()
            return row["value"] if row else default

    def get_all_users_with_languages(self) -> List[sqlite3.Row]:
        with closing(self._connect()) as conn:
            return conn.execute(
                """
                SELECT user_id, language_code, username, first_name
                FROM users
                WHERE language_code IS NOT NULL
                """
            ).fetchall()

    def count_users(self) -> int:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
            return int(row["cnt"])

    def count_users_with_language(self) -> int:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM users WHERE language_code IS NOT NULL"
            ).fetchone()
            return int(row["cnt"])


db = Database(DB_PATH)


# =========================
# HELPERS
# =========================
def chunk_list(items: List[Tuple[str, str, str]], size: int) -> List[List[Tuple[str, str, str]]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def build_language_keyboard() -> InlineKeyboardMarkup:
    rows: List[List[InlineKeyboardButton]] = []
    for group in chunk_list(LANGUAGES, 3):
        row = [
            InlineKeyboardButton(f"{flag} {name}", callback_data=f"lang:{code}")
            for code, name, flag in group
        ]
        rows.append(row)
    return InlineKeyboardMarkup(rows)


def admin_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [
            ["📩 Установить рассылку"],
            ["🔗 Установить ссылку и промокод"],
            ["👀 Предпросмотр"],
            ["📣 Разослать всем сейчас"],
            ["📊 Статистика"],
            ["🚪 Выйти из админки"],
        ],
        resize_keyboard=True,
    )


def safe_translate(text: str, target_language: str) -> str:
    if not text:
        return text
    try:
        translated_text = GoogleTranslator(source="auto", target=target_language).translate(text)
        return html.unescape(translated_text) if translated_text else text
    except Exception as exc:
        logger.exception("Translation failed for %s: %s", target_language, exc)
        return text


def build_user_promo_keyboard(language_code: str) -> InlineKeyboardMarkup:
    button_text = safe_translate("🎁 Получить ссылку и промокод", language_code)
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(button_text, callback_data="get_promo")]]
    )


async def send_user_main_menu(chat_id: int, language_code: str, context: ContextTypes.DEFAULT_TYPE) -> None:
    menu_text = safe_translate(
        "Нажмите кнопку ниже, чтобы получить ссылку и промокод.",
        language_code,
    )
    await context.bot.send_message(
        chat_id=chat_id,
        text=menu_text,
        reply_markup=build_user_promo_keyboard(language_code),
    )


def get_broadcast_data() -> Tuple[str, str, str]:
    media_type = db.get_config("broadcast_media_type", "").strip()  # text/photo/video
    file_id = db.get_config("broadcast_file_id", "").strip()
    text = db.get_config("broadcast_text", "")
    return media_type, file_id, text


async def send_broadcast_to_user(
    chat_id: int,
    language_code: str,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    media_type, file_id, source_text = get_broadcast_data()

    translated_text = safe_translate(source_text, language_code) if source_text.strip() else ""

    if media_type == "photo" and file_id:
        await context.bot.send_photo(
            chat_id=chat_id,
            photo=file_id,
            caption=translated_text if translated_text else None,
        )
        return

    if media_type == "video" and file_id:
        await context.bot.send_video(
            chat_id=chat_id,
            video=file_id,
            caption=translated_text if translated_text else None,
            supports_streaming=True,
        )
        return

    if translated_text:
        await context.bot.send_message(chat_id=chat_id, text=translated_text)
        return

    fallback_text = safe_translate(
        "Сообщение для пользователей пока не задано администратором.",
        language_code,
    )
    await context.bot.send_message(chat_id=chat_id, text=fallback_text)


async def send_promo_message(
    chat_id: int,
    language_code: str,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    promo_link = db.get_config("promo_link", "").strip()
    promo_code = db.get_config("promo_code", "").strip()

    if not promo_link and not promo_code:
        text = safe_translate(
            "Ссылка и промокод пока не настроены администратором.",
            language_code,
        )
        await context.bot.send_message(chat_id=chat_id, text=text)
        return

    title = safe_translate("Вот ваша ссылка и промокод:", language_code)
    link_label = safe_translate("Ссылка", language_code)
    code_label = safe_translate("Промокод", language_code)

    parts = [title]

    if promo_link:
        parts.append(f"{link_label}: {promo_link}")

    if promo_code:
        parts.append(f"{code_label}: {promo_code}")

    await context.bot.send_message(chat_id=chat_id, text="\n".join(parts))


async def require_admin(update: Update) -> bool:
    user = update.effective_user
    if not user:
        return False
    return db.is_admin(user.id)


# =========================
# USER FLOW
# =========================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return

    db.upsert_user(user.id, user.username, user.first_name)
    selected_lang = db.get_user_language(user.id)

    if selected_lang:
        lang_name = LANGUAGE_MAP.get(selected_lang, selected_lang)
        await update.message.reply_text(
            f"Ваш язык уже выбран: {lang_name}.\nЧтобы сменить язык, используйте /language"
        )
        await send_broadcast_to_user(user.id, selected_lang, context)
        await send_user_main_menu(user.id, selected_lang, context)
        return

    await update.message.reply_text(
        "Выберите язык / Choose your language:",
        reply_markup=build_language_keyboard(),
    )


async def language_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return

    db.upsert_user(user.id, user.username, user.first_name)
    await update.message.reply_text(
        "Выберите язык / Choose your language:",
        reply_markup=build_language_keyboard(),
    )


async def language_selected(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.from_user:
        return

    await query.answer()

    db.upsert_user(
        query.from_user.id,
        query.from_user.username,
        query.from_user.first_name,
    )

    data = query.data or ""
    language_code = data.split(":", 1)[1]
    language_name = LANGUAGE_MAP.get(language_code, language_code)

    db.set_user_language(query.from_user.id, language_code)

    confirm_text = safe_translate(
        f"✅ Язык сохранен: {language_name}\nСейчас вам автоматически придет сообщение на выбранном языке.",
        language_code,
    )
    await query.edit_message_text(confirm_text)

    await send_broadcast_to_user(query.from_user.id, language_code, context)
    await send_user_main_menu(query.from_user.id, language_code, context)


async def promo_button_clicked(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.from_user:
        return

    await query.answer()
    user_id = query.from_user.id
    language_code = db.get_user_language(user_id) or "en"
    await send_promo_message(user_id, language_code, context)


async def preview_me(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return

    db.upsert_user(user.id, user.username, user.first_name)
    language_code = db.get_user_language(user.id)
    if not language_code:
        await update.message.reply_text("Сначала выберите язык через /start или /language")
        return

    await send_broadcast_to_user(user.id, language_code, context)
    await send_user_main_menu(user.id, language_code, context)


# =========================
# ADMIN FLOW
# =========================
async def admin_entry(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    if not user or not update.message:
        return ConversationHandler.END

    db.upsert_user(user.id, user.username, user.first_name)

    if db.is_admin(user.id):
        await update.message.reply_text(
            "Вы уже вошли в админ-панель.",
            reply_markup=admin_menu_keyboard(),
        )
        return ADMIN_MENU_STATE

    context.user_data.pop("pending_admin_login", None)
    await update.message.reply_text("Введите логин администратора:")
    return ADMIN_LOGIN_STATE


async def admin_login_received(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return ConversationHandler.END

    context.user_data["pending_admin_login"] = update.message.text.strip()
    await update.message.reply_text("Введите пароль:")
    return ADMIN_PASSWORD_STATE


async def admin_password_received(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    if not user or not update.message:
        return ConversationHandler.END

    login = context.user_data.get("pending_admin_login", "")
    password = update.message.text.strip()

    if login == ADMIN_LOGIN and password == ADMIN_PASSWORD:
        db.set_admin(user.id, True)
        context.user_data.pop("pending_admin_login", None)
        await update.message.reply_text(
            "✅ Вход выполнен. Добро пожаловать в админ-панель.",
            reply_markup=admin_menu_keyboard(),
        )
        return ADMIN_MENU_STATE

    context.user_data.pop("pending_admin_login", None)
    await update.message.reply_text(
        "❌ Неверный логин или пароль.",
        reply_markup=ReplyKeyboardRemove(),
    )
    return ConversationHandler.END


async def admin_menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return ADMIN_MENU_STATE

    if not await require_admin(update):
        await update.message.reply_text("У вас нет доступа к админ-панели.")
        return ConversationHandler.END

    text = update.message.text.strip()

    if text == "📩 Установить рассылку":
        media_type, file_id, current_text = get_broadcast_data()
        current_kind = media_type if media_type else "text"

        await update.message.reply_text(
            "Отправьте новый контент для автоматической рассылки.\n\n"
            "Можно отправить:\n"
            "1) обычный текст\n"
            "2) фото с подписью\n"
            "3) видео с подписью\n\n"
            "Если отправите просто текст — медиа будет удалено и останется только текст.\n\n"
            f"Текущий тип: {current_kind}\n"
            f"Текущий file_id: {file_id if file_id else '<нет>'}\n"
            f"Текущий текст/подпись:\n{current_text if current_text else '<пусто>'}",
            reply_markup=ReplyKeyboardRemove(),
        )
        return ADMIN_SET_BROADCAST_STATE

    if text == "🔗 Установить ссылку и промокод":
        current_link = db.get_config("promo_link", "")
        current_code = db.get_config("promo_code", "")
        if not current_link:
            current_link = "<не задана>"
        if not current_code:
            current_code = "<не задан>"

        await update.message.reply_text(
            "Отправьте ссылку и промокод в 2 строки.\n\n"
            "Пример:\n"
            "https://site.com/register\n"
            "PROMO2026\n\n"
            f"Текущая ссылка: {current_link}\n"
            f"Текущий промокод: {current_code}",
            reply_markup=ReplyKeyboardRemove(),
        )
        return ADMIN_SET_PROMO_STATE

    if text == "👀 Предпросмотр":
        media_type, file_id, source_text = get_broadcast_data()
        promo_link = db.get_config("promo_link", "") or "<ссылка не установлена>"
        promo_code = db.get_config("promo_code", "") or "<промокод не установлен>"
        language_code = db.get_user_language(update.effective_user.id) or "ru"

        await update.message.reply_text(
            f"Тип рассылки: {media_type if media_type else 'text'}\n"
            f"file_id: {file_id if file_id else '<нет>'}\n"
            f"Текст/подпись:\n{source_text if source_text else '<пусто>'}\n\n"
            f"Ссылка: {promo_link}\n"
            f"Промокод: {promo_code}",
            reply_markup=admin_menu_keyboard(),
        )

        await send_broadcast_to_user(update.effective_user.id, language_code, context)
        await send_user_main_menu(update.effective_user.id, language_code, context)
        return ADMIN_MENU_STATE

    if text == "📣 Разослать всем сейчас":
        users = db.get_all_users_with_languages()
        if not users:
            await update.message.reply_text(
                "Нет пользователей с выбранным языком.",
                reply_markup=admin_menu_keyboard(),
            )
            return ADMIN_MENU_STATE

        ok_count = 0
        fail_count = 0

        await update.message.reply_text(
            "Начинаю рассылку...",
            reply_markup=admin_menu_keyboard(),
        )

        for row in users:
            try:
                await send_broadcast_to_user(row["user_id"], row["language_code"], context)
                await send_user_main_menu(row["user_id"], row["language_code"], context)
                ok_count += 1
                await asyncio.sleep(0.05)
            except Exception as exc:
                fail_count += 1
                logger.warning("Failed to send message to %s: %s", row["user_id"], exc)

        await update.message.reply_text(
            f"✅ Рассылка завершена.\nУспешно: {ok_count}\nОшибок: {fail_count}",
            reply_markup=admin_menu_keyboard(),
        )
        return ADMIN_MENU_STATE

    if text == "📊 Статистика":
        total_users = db.count_users()
        selected_language_users = db.count_users_with_language()
        await update.message.reply_text(
            f"👥 Всего пользователей: {total_users}\n"
            f"🌐 Выбрали язык: {selected_language_users}",
            reply_markup=admin_menu_keyboard(),
        )
        return ADMIN_MENU_STATE

    if text == "🚪 Выйти из админки":
        user = update.effective_user
        if user:
            db.set_admin(user.id, False)
        await update.message.reply_text(
            "Вы вышли из админ-панели.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return ConversationHandler.END

    await update.message.reply_text(
        "Выберите действие кнопкой ниже.",
        reply_markup=admin_menu_keyboard(),
    )
    return ADMIN_MENU_STATE


async def admin_set_broadcast_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return ADMIN_MENU_STATE

    if not await require_admin(update):
        await update.message.reply_text("У вас нет доступа.")
        return ConversationHandler.END

    new_text = update.message.text.strip()
    db.set_config("broadcast_media_type", "text")
    db.set_config("broadcast_file_id", "")
    db.set_config("broadcast_text", new_text)

    await update.message.reply_text(
        "✅ Текстовая рассылка сохранена.",
        reply_markup=admin_menu_keyboard(),
    )
    return ADMIN_MENU_STATE


async def admin_set_broadcast_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return ADMIN_MENU_STATE

    if not await require_admin(update):
        await update.message.reply_text("У вас нет доступа.")
        return ConversationHandler.END

    if not update.message.photo:
        await update.message.reply_text(
            "❌ Фото не найдено.",
            reply_markup=admin_menu_keyboard(),
        )
        return ADMIN_MENU_STATE

    biggest_photo = update.message.photo[-1]
    caption = update.message.caption or ""

    db.set_config("broadcast_media_type", "photo")
    db.set_config("broadcast_file_id", biggest_photo.file_id)
    db.set_config("broadcast_text", caption)

    await update.message.reply_text(
        "✅ Фото-рассылка сохранена. Подпись тоже сохранена и будет переводиться.",
        reply_markup=admin_menu_keyboard(),
    )
    return ADMIN_MENU_STATE


async def admin_set_broadcast_video(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return ADMIN_MENU_STATE

    if not await require_admin(update):
        await update.message.reply_text("У вас нет доступа.")
        return ConversationHandler.END

    if not update.message.video:
        await update.message.reply_text(
            "❌ Видео не найдено.",
            reply_markup=admin_menu_keyboard(),
        )
        return ADMIN_MENU_STATE

    video = update.message.video
    caption = update.message.caption or ""

    db.set_config("broadcast_media_type", "video")
    db.set_config("broadcast_file_id", video.file_id)
    db.set_config("broadcast_text", caption)

    await update.message.reply_text(
        "✅ Видео-рассылка сохранена. Подпись тоже сохранена и будет переводиться.",
        reply_markup=admin_menu_keyboard(),
    )
    return ADMIN_MENU_STATE


async def admin_set_promo_received(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not update.message:
        return ADMIN_MENU_STATE

    if not await require_admin(update):
        await update.message.reply_text("У вас нет доступа.")
        return ConversationHandler.END

    raw_text = update.message.text.strip()
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]

    if len(lines) < 2:
        await update.message.reply_text(
            "❌ Нужно отправить 2 строки:\n1) ссылка\n2) промокод",
            reply_markup=admin_menu_keyboard(),
        )
        return ADMIN_MENU_STATE

    db.set_config("promo_link", lines[0])
    db.set_config("promo_code", lines[1])

    await update.message.reply_text(
        "✅ Ссылка и промокод сохранены.",
        reply_markup=admin_menu_keyboard(),
    )
    return ADMIN_MENU_STATE


async def admin_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if update.message:
        await update.message.reply_text(
            "Действие отменено.",
            reply_markup=ReplyKeyboardRemove(),
        )
    return ConversationHandler.END


# =========================
# MAIN
# =========================
def main() -> None:
    if not BOT_TOKEN or BOT_TOKEN == "PASTE_YOUR_BOT_TOKEN_HERE":
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN in environment variables.")

    application = Application.builder().token(BOT_TOKEN).build()

    admin_handler = ConversationHandler(
        entry_points=[CommandHandler("admin", admin_entry)],
        states={
            ADMIN_LOGIN_STATE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, admin_login_received)
            ],
            ADMIN_PASSWORD_STATE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, admin_password_received)
            ],
            ADMIN_MENU_STATE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, admin_menu_router)
            ],
            ADMIN_SET_BROADCAST_STATE: [
                MessageHandler(filters.PHOTO & ~filters.COMMAND, admin_set_broadcast_photo),
                MessageHandler(filters.VIDEO & ~filters.COMMAND, admin_set_broadcast_video),
                MessageHandler(filters.TEXT & ~filters.COMMAND, admin_set_broadcast_text),
            ],
            ADMIN_SET_PROMO_STATE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, admin_set_promo_received)
            ],
        },
        fallbacks=[CommandHandler("cancel", admin_cancel)],
        allow_reentry=True,
    )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("language", language_command))
    application.add_handler(CommandHandler("preview", preview_me))
    application.add_handler(CallbackQueryHandler(language_selected, pattern=r"^lang:"))
    application.add_handler(CallbackQueryHandler(promo_button_clicked, pattern=r"^get_promo$"))
    application.add_handler(admin_handler)

    logger.info("Bot started")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()