import asyncio
import logging
import re
import os
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramBadRequest
from aiogram.middleware.base import BaseMiddleware
from typing import Callable, Dict, Any, Awaitable

# --- НАСТРОЙКИ ---
BOT_TOKEN = "8135157053:AAHzaqE41WJLi3gXsBUE2G8EAanLGfO1uiE"
ADMIN_ID = 1303406598
USER_IDS_FILE = "user_ids.txt"

# ВАЖНО: Замените YOUR_CHANNEL_ID на ID вашего канала (например, -100123456789)
CHANNEL_ID = -2548160840 # <--- ВСТАВЬТЕ ID ВАШЕГО КАНАЛА ЗДЕСЬ
CHANNEL_LINK = "https://t.me/+jfLXyXIY7Xo4Zjcy" # Ваша ссылка для вступления

BLOCKED_TARGETS = {
    "@projeectssbot",
    "https://t.me/projeectssbot"
}

# --- ИНИЦИАЛИЗАЦИЯ БОТА ---
logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher()

# --- СОСТОЯНИЯ ---
class Form(StatesGroup):
    waiting_for_account_link = State()
    waiting_for_channel_link = State()
    waiting_for_bot_link = State()
    waiting_for_ddos_link = State()
    waiting_for_support_request = State()
    waiting_for_broadcast_message = State()

# --- MIDDLEWARE ДЛЯ ПРОВЕРКИ ПОДПИСКИ ---
class CheckSubscription(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[types.TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: types.Update,
        data: Dict[str, Any]
    ) -> Any:
        # Получаем объект пользователя из события
        user = data.get('event_from_user')

        # Если не можем определить пользователя, пропускаем проверку
        if not user:
            return await handler(event, data)

        # Пропускаем проверку для администратора бота
        if user.id == ADMIN_ID:
            return await handler(event, data)

        try:
            member = await bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user.id)
            # Проверяем статус пользователя
            if member.status in ['member', 'administrator', 'creator']:
                return await handler(event, data)
            else:
                # Если статус 'left' или 'kicked'
                await bot.send_message(
                    user.id,
                    "Для использования бота необходимо подписаться на наш канал.",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="✅ Подписаться", url=CHANNEL_LINK)]
                    ])
                )
        except TelegramBadRequest:
            # Если пользователь никогда не был в чате, у него нет статуса
            await bot.send_message(
                user.id,
                "Для использования бота необходимо подписаться на наш канал.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="✅ Подписаться", url=CHANNEL_LINK)]
                ])
            )

# --- УПРАВЛЕНИЕ ПОЛЬЗОВАТЕЛЯМИ ---
def get_all_user_ids():
    if not os.path.exists(USER_IDS_FILE):
        return set()
    with open(USER_IDS_FILE, "r") as file:
        return set(int(line.strip()) for line in file)

def add_user_id(user_id: int):
    user_ids = get_all_user_ids()
    if user_id not in user_ids:
        with open(USER_IDS_FILE, "a") as file:
            file.write(f"{user_id}\n")

# --- КЛАВИАТУРЫ ---
def get_start_keyboard():
    buttons = [
        [InlineKeyboardButton(text="🚨Пожаловаться🚨", callback_data="Ggg")],
        [InlineKeyboardButton(text="🚧Ddos🚧", callback_data="ZZZ")],
        [InlineKeyboardButton(text="👩‍💻Поддержка👩‍💻", callback_data="xxx")],
        [InlineKeyboardButton(text="💸Задонатить💸", callback_data="ttt")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def get_complaint_type_keyboard():
    buttons = [
        [InlineKeyboardButton(text="🛡️Жалоба на аккаунт🛡️", callback_data="Qqq")],
        [InlineKeyboardButton(text="⚖️Жалоба на канал⚖️", callback_data="Ppp")],
        [InlineKeyboardButton(text="📢Жалоба на бота📢", callback_data="Vvv")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def get_admin_keyboard():
    buttons = [
        [InlineKeyboardButton(text="🌟Рассылка всем🌟", callback_data="WWWW")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def get_donate_keyboard():
    buttons = [
        [InlineKeyboardButton(text="Поддержать", url="https://t.me/send?start=IVcZ4xJCGSPy")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

# --- АДМИН-ПАНЕЛЬ ---
@dp.message(Command("admin"), F.from_user.id == ADMIN_ID)
async def admin_panel(message: types.Message):
    await message.answer("Выберете следующие кнопки:", reply_markup=get_admin_keyboard())

@dp.callback_query(F.data == "WWWW", F.from_user.id == ADMIN_ID)
async def start_broadcast(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.edit_text("Введите текст, которым хотите разослать всем пользователям бота.")
    await state.set_state(Form.waiting_for_broadcast_message)
    await callback.answer()

@dp.message(Form.waiting_for_broadcast_message, F.from_user.id == ADMIN_ID)
async def process_broadcast(message: types.Message, state: FSMContext):
    await state.clear()
    user_ids = get_all_user_ids()
    sent_count = 0
    failed_count = 0
    
    if not user_ids:
        await message.answer("Список пользователей пуст. Некому отправлять.")
        return

    await message.answer(f"Начинаю рассылку для {len(user_ids)} пользователей...")

    for user_id in user_ids:
        try:
            await bot.copy_message(chat_id=user_id, from_chat_id=message.chat.id, message_id=message.message_id)
            sent_count += 1
        except TelegramBadRequest as e:
            logging.error(f"Failed to send message to {user_id}: {e}")
            failed_count += 1
        except Exception as e:
            logging.error(f"An unexpected error occurred with user {user_id}: {e}")
            failed_count += 1
        await asyncio.sleep(0.1)

    await message.answer(f"✅ Рассылка завершена!\n\n"
                         f"Успешно отправлено: {sent_count}\n"
                         f"Не удалось отправить: {failed_count}")


# --- ОСНОВНЫЕ ОБРАБОТЧИКИ ---
@dp.message(CommandStart())
async def handle_start(message: types.Message, state: FSMContext):
    add_user_id(message.from_user.id)
    await state.clear()
    start_text = (
        "Привет! Хочешь пожаловаться на телеграмм канал/бот/аккаунт? "
        "Тогда ты попал в нужные руки!\n"
        "Выбери одну из нужных кнопок.\n\n"
        "Owner - @xernat ."
    )
    await message.answer(start_text, reply_markup=get_start_keyboard())

@dp.callback_query(F.data == "Ggg")
async def handle_complaint_button(callback: types.CallbackQuery):
    await callback.message.edit_text("Выберете, что хотите сделать:", reply_markup=get_complaint_type_keyboard())
    await callback.answer()

@dp.callback_query(F.data == "ZZZ")
async def handle_ddos_button(callback: types.CallbackQuery, state: FSMContext):
    text = (
        "На данный момент мы можем ддосить только боты. отправьте ссылку или юзернейм (@) бота, которого хотите ддоснуть. "
        "Помните! Что ddos - это нагрузка на бота, а не снос"
    )
    await callback.message.edit_text(text)
    await state.set_state(Form.waiting_for_ddos_link)
    await callback.answer()

@dp.callback_query(F.data == "xxx")
async def handle_support_button(callback: types.CallbackQuery, state: FSMContext):
    text = "Напишите ваш запрос, и на него ответит администратор."
    await callback.message.edit_text(text)
    await state.set_state(Form.waiting_for_support_request)
    await callback.answer()

@dp.callback_query(F.data == "ttt")
async def handle_donate_button(callback: types.CallbackQuery):
    donate_text = ("Если вы отправите нам хотя бы 1 цент, нам уже будет приятно. "
                   "Так же, лучшим донатерам, мы будем обращать ваши жалобы быстрее и обрабатывать быстрее.")
    await callback.message.edit_text(donate_text, reply_markup=get_donate_keyboard())
    await callback.answer()

@dp.callback_query(F.data.in_({"Qqq", "Ppp", "Vvv"}))
async def handle_complaint_type(callback: types.CallbackQuery, state: FSMContext):
    complaint_type = callback.data
    text = ""
    if complaint_type == "Qqq":
        text = "Пожалуйста, отправьте ссылку на сообщение где данный человек нарушил. Можно сообщение найти в чате."
        await state.set_state(Form.waiting_for_account_link)
    elif complaint_type == "Ppp":
        text = "Пожалуйста, отправьте ссылку на канал или его юзернейм (@), и ссылки на нарушение, где он нарушил."
        await state.set_state(Form.waiting_for_channel_link)
    elif complaint_type == "Vvv":
        text = "Пожалуйста, отправьте ссылку на бота или его юзернейм (@)."
        await state.set_state(Form.waiting_for_bot_link)
    await callback.message.edit_text(text)
    await callback.answer()

# --- ФУНКЦИИ ПРОВЕРКИ ---
def is_link(text: str) -> bool:
    return re.search(r"https?://\S+", text) is not None

def is_link_or_username(text: str) -> bool:
    return is_link(text) or text.strip().startswith('@')

# --- ОБРАБОТЧИКИ ВВОДА ПОЛЬЗОВАТЕЛЯ ---
@dp.message(Form.waiting_for_account_link)
async def receive_account_link(message: types.Message, state: FSMContext):
    if is_link(message.text):
        user = message.from_user
        username = f"@{user.username}" if user.username else f"ID: {user.id}"
        admin_message_text = (
            f"❗️Новая жалоба (на аккаунт)❗️\n\n"
            f"<b>Отправитель:</b> {username}\n<b>ID:</b> <code>{user.id}</code>\n"
            f"------------------------------------\n<b>Текст жалобы:</b>\n{message.text}\n"
            f"------------------------------------\n👇 <b>Чтобы ответить, используйте «Ответить».</b>"
        )
        try:
            await bot.send_message(ADMIN_ID, admin_message_text)
            await message.answer("✅ Спасибо! Ваша жалоба отправлена.\n\n/start")
        except Exception as e:
            logging.error(f"Не удалось отправить сообщение админу: {e}")
            await message.answer("❌ Произошла ошибка. Попробуйте позже.")
        await state.clear()
    else:
        await message.answer("❗️Пожалуйста, проверьте, что это ссылка.")

@dp.message(Form.waiting_for_channel_link)
@dp.message(Form.waiting_for_bot_link)
async def receive_target_link_or_username(message: types.Message, state: FSMContext):
    current_state = await state.get_state()
    complaint_type = "на канал" if current_state == Form.waiting_for_channel_link else "на бота"
    
    if complaint_type == "на бота" and message.text.strip() in BLOCKED_TARGETS:
        await message.answer("❌Этого бота нельзя снести/ddos . Выберете другую жертву❌")
        return

    if is_link_or_username(message.text):
        user = message.from_user
        username = f"@{user.username}" if user.username else f"ID: {user.id}"
        admin_message_text = (
            f"❗️Новая жалоба ({complaint_type})❗️\n\n"
            f"<b>Отправитель:</b> {username}\n<b>ID пользователя для ответа:</b> <code>{user.id}</code>\n"
            f"------------------------------------\n<b>Текст жалобы:</b>\n{message.text}\n"
            f"------------------------------------\n👇 <b>Чтобы ответить, используйте «Ответить».</b>"
        )
        try:
            await bot.send_message(ADMIN_ID, admin_message_text)
            await message.answer("✅ Спасибо! Ваша жалоба отправлена.\n\n/start")
        except Exception as e:
            logging.error(f"Не удалось отправить сообщение админу: {e}")
            await message.answer("❌ Произошла ошибка. Попробуйте позже.")
        await state.clear()
    else:
        await message.answer("❗️Пожалуйста, проверьте, что это ссылка или юзернейм (начинается с @).")

@dp.message(Form.waiting_for_ddos_link)
async def receive_ddos_link(message: types.Message, state: FSMContext):
    if message.text.strip() in BLOCKED_TARGETS:
        await message.answer("❌Этого бота нельзя снести/ddos . Выберете другую жертву❌")
        return

    if is_link_or_username(message.text):
        user = message.from_user
        username = f"@{user.username}" if user.username else f"ID: {user.id}"
        admin_message_text = (
            f"🚧 Новый запрос на Ddos 🚧\n\n"
            f"<b>Отправитель:</b> {username}\n<b>ID пользователя для ответа:</b> <code>{user.id}</code>\n"
            f"------------------------------------\n<b>Цель:</b>\n{message.text}"
        )
        try:
            await bot.send_message(ADMIN_ID, admin_message_text)
            await message.answer("✅ Ваш запрос на Ddos принят и отправлен администратору.")
        except Exception as e:
            logging.error(f"Не удалось отправить ddos-запрос админу: {e}")
            await message.answer("❌ Произошла ошибка. Попробуйте позже.")
        await state.clear()
    else:
        await message.answer("❗️Пожалуйста, проверьте, что это ссылка или юзернейм (начинается с @).")

@dp.message(Form.waiting_for_support_request)
async def receive_support_request(message: types.Message, state: FSMContext):
    user = message.from_user
    username = f"@{user.username}" if user.username else f"ID: {user.id}"
    admin_message_text = (
        f"👩‍💻 Новый запрос в поддержку 👩‍💻\n\n"
        f"<b>Отправитель:</b> {username}\n<b>ID пользователя для ответа:</b> <code>{user.id}</code>\n"
        f"------------------------------------\n<b>Текст запроса:</b>\n{message.text}"
    )
    try:
        await bot.send_message(ADMIN_ID, admin_message_text)
        await message.answer("✅ Ваш запрос отправлен администратору. Ожидайте ответа.")
    except Exception as e:
        logging.error(f"Не удалось отправить запрос в поддержку админу: {e}")
        await message.answer("❌ Произошла ошибка. Попробуйте позже.")
    await state.clear()

# --- ОБРАБОТЧИК ОТВЕТА АДМИНА ---
@dp.message(F.from_user.id == ADMIN_ID, F.reply_to_message)
async def handle_admin_reply(message: types.Message):
    replied_message = message.reply_to_message
    if replied_message.from_user.id == bot.id:
        match = re.search(r"ID пользователя для ответа: (\d+)", replied_message.text)
        if not match:
             match = re.search(r"ID: (\d+)", replied_message.text)

        if match:
            user_id = int(match.group(1))
            try:
                await bot.send_message(user_id, f"<b>Вам пришел ответ от администратора:</b>\n\n{message.text}")
                await message.answer("✅ Ответ успешно отправлен пользователю.")
            except Exception as e:
                logging.error(f"Ошибка при отправке ответа пользователю {user_id}: {e}")
                await message.answer(f"❌ Не удалось отправить ответ. Ошибка: {e}")
        else:
            await message.answer("Не удалось найти ID пользователя в исходном сообщении.")

# --- ЗАПУСК БОТА ---
async def main():
    # Регистрируем Middleware для проверки подписки
    dp.update.middleware(CheckSubscription())
    
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())