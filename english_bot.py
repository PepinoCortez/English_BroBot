from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, JobQueue, ContextTypes
from datetime import time
from zoneinfo import ZoneInfo
import json
import random
import asyncio
import logging
import telegram.error

# Настраиваем логирование
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# ВСТАВЬТЕ СВОЙ ТОКЕН
TOKEN = "7374968538:AAFEmi-w3jXgHfolm0sq7M3rIG61vPAcDGQ"

# Загружаем слова из файла
try:
    with open("words.json", "r", encoding="utf-8") as file:
        words = json.load(file)
except Exception as e:
    logger.error(f"Ошибка при загрузке words.json: {e}")
    words = []

# Функция планирования ежедневных заданий
def schedule_jobs(job_queue: JobQueue, chat_id, user_data):
    if user_data.get("jobs_scheduled"):
        return  # Уже запланировано

    timezone = ZoneInfo("Europe/Moscow")
    for hour in range(10, 23, 3):  # С 10:00 до 22:00 через каждые 3 часа
        job_queue.run_daily(
            send_quiz,
            time(hour=hour, minute=0, tzinfo=timezone),
            days=(0, 1, 2, 3, 4, 5, 6),
            data={"chat_id": chat_id}
        )
    user_data["jobs_scheduled"] = True


# Команда /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id

    # Инициализация пользовательских данных (если ещё нет)
    context.user_data.setdefault("correct_streak", 0)
    context.user_data.setdefault("initial_words_count", 0)
    initial_words_sent = context.user_data.get("initial_words_sent", False)

    if not initial_words_sent:
        await update.message.reply_text(
            "Йо-хо-хо, ковбой знаний! 🤠 "
            "Я — твой лексический шериф, бот для изучения английских слов и выражений, детка. "
            "Всего за день ты выучишь 9 сладких фразочек. "
            "Начнём с первой — ответишь правильно, и я открою следующую. "
            "По расписанию я буду наскакивать на тебя каждые 3 часа — с 10:00 до 22:00 по Москве. "
            "Если вдруг захочешь порцию вне графика — бей в /quiz, и новое слово примчится к тебе быстрее пули!"
        )
        try:
            await send_quiz(context, chat_id)
            context.user_data["initial_words_sent"] = True
        except Exception as e:
            logger.error(f"Ошибка при отправке первого квиза: {e}")
            await update.message.reply_text("Произошла ошибка при отправке квиза. Попробуй ещё раз позже!")

    # Запускаем расписание слов для пользователя (если ещё не запущено)
    schedule_jobs(context.job_queue, chat_id, context.user_data)


# Отправка квиза
async def send_quiz(context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    if not words:
        logger.error("Список слов пустой или не загружен")
        await context.bot.send_message(chat_id=chat_id, text="Ошибка: список слов пустой. Проверь файл words.json!")
        return

    word_index = random.randint(0, len(words) - 1)
    word = words[word_index]
    expression = word.get("expression", "")
    correct_answer = word.get("meaning", "")
    options = word.get("options", []).copy()

    if not expression or not correct_answer or len(options) != 3:
        logger.error(f"Некорректные данные в words.json: {word}")
        await context.bot.send_message(chat_id=chat_id, text="Ошибка: некорректные данные в словаре. Проверь файл words.json!")
        return

    random.shuffle(options)

    keyboard = []
    for opt in options:
        # Формируем callback_data, удостоверяемся что длина не превышает 64 байта
        callback_data = f"quiz|{word_index}|{opt}"
        if len(callback_data.encode("utf-8")) > 64:
            logger.error(f"callback_data слишком длинный: {callback_data}")
            await context.bot.send_message(chat_id=chat_id, text="Ошибка: данные для кнопок слишком длинные!")
            return
        keyboard.append([InlineKeyboardButton(opt, callback_data=callback_data)])

    reply_markup = InlineKeyboardMarkup(keyboard)

    try:
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"Как переводится: *{expression}*?",
            reply_markup=reply_markup,
            parse_mode="Markdown"
        )
    except telegram.error.BadRequest as e:
        logger.error(f"Ошибка при отправке квиза: {e}, word_index: {word_index}, options: {options}")
        await context.bot.send_message(chat_id=chat_id, text="Ошибка при отправке квиза. Попробуй ещё раз позже!")


# Обработка нажатий на кнопки
async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    parts = query.data.split("|")
    callback_type = parts[0]

    if callback_type == "quiz":
        if len(parts) != 3:
            logger.error(f"Некорректный callback_data для quiz: {query.data}")
            await query.message.reply_text("Ошибка в обработке ответа. Попробуй ещё раз!")
            return
        _, word_index_str, user_answer = parts
        try:
            word_index = int(word_index_str)
            if not (0 <= word_index < len(words)):
                raise ValueError()
        except ValueError:
            logger.error(f"Некорректный word_index в callback_data: {query.data}")
            await query.message.reply_text("Ошибка в обработке ответа. Попробуй ещё раз!")
            return

        word = words[word_index]
        expression = word.get("expression", "")
        correct_answer = word.get("meaning", "")

        if not expression or not correct_answer:
            logger.error(f"Некорректные данные для слова с индексом {word_index}: {word}")
            await query.message.reply_text("Ошибка: выражение не найдено. Попробуй ещё раз!")
            return

        if user_answer == correct_answer:
            context.user_data["correct_streak"] = context.user_data.get("correct_streak", 0) + 1
            initial_words_count = context.user_data.get("initial_words_count", 0)

            if initial_words_count < 3:
                context.user_data["initial_words_count"] = initial_words_count + 1
                await query.message.reply_text("Правильно! Молодец! 😊")

                if context.user_data["initial_words_count"] < 3:
                    await query.message.reply_text(f"Вот слово {context.user_data['initial_words_count']}/3!")
                    await asyncio.sleep(1)
                    await send_quiz(context, query.message.chat_id)
                else:
                    context.user_data["initial_words_sent"] = True
                    keyboard = [
                        [InlineKeyboardButton("Да", callback_data="continue|yes")],
                        [InlineKeyboardButton("Нет", callback_data="continue|no")]
                    ]
                    reply_markup = InlineKeyboardMarkup(keyboard)
                    await query.message.reply_text("Норма выполнена, хотите продолжить?", reply_markup=reply_markup)
                    context.user_data["correct_streak"] = 0
            else:
                await query.message.reply_text("Правильно! Молодец! 😊")
                keyboard = [
                    [InlineKeyboardButton("Да", callback_data="continue|yes")],
                    [InlineKeyboardButton("Нет", callback_data="continue|no")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                await query.message.reply_text("Хочешь добавки?", reply_markup=reply_markup)
                context.user_data["correct_streak"] = 0
        else:
            context.user_data["correct_streak"] = 0
            await query.message.reply_text(f"Неправильно. Правильный ответ: {correct_answer}. Попробуй ещё раз!")

    elif callback_type == "continue":
        if len(parts) != 2:
            logger.error(f"Некорректный callback_data для continue: {query.data}")
            await query.message.reply_text("Ошибка в обработке ответа. Попробуй ещё раз!")
            return
        _, user_answer = parts
        if user_answer == "yes":
            await query.message.reply_text("Отлично, вот следующее слово!")
            await asyncio.sleep(1)
            await send_quiz(context, query.message.chat_id)
        else:
            await query.message.reply_text("Увидимся через 3 часа, ковбой!")


# Команда /quiz
async def quiz(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        await send_quiz(context, update.message.chat_id)
    except Exception as e:
        logger.error(f"Ошибка при отправке квиза по команде /quiz: {e}")
        await update.message.reply_text("Ошибка при отправке квиза. Попробуй ещё раз позже!")


# Обработчик ошибок
async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Ошибка: {context.error}")
    if update and update.message:
        await update.message.reply_text("Произошла ошибка. Попробуй ещё раз позже!")


async def main():
    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("quiz", quiz))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_error_handler(error_handler)

    try:
        await app.initialize()
        await app.start()
        await app.updater.start_polling()
    except Exception as e:
        logger.error(f"Ошибка при запуске бота: {e}")

    while True:
        await asyncio.sleep(3600)


if __name__ == "__main__":
    asyncio.run(main())
