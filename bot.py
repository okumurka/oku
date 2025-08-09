import asyncio
import json
import os
from pathlib import Path
from typing import List

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
from aiogram.fsm.state import StatesGroup, State
from aiogram.fsm.context import FSMContext
from aiogram.enums.parse_mode import ParseMode
from dotenv import load_dotenv

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID"))

bot = Bot(BOT_TOKEN, parse_mode=ParseMode.HTML)
dp = Dispatcher()

# --- Users storage ---
USERS_FILE = Path("users.json")

def load_users() -> List[int]:
    if USERS_FILE.exists():
        return json.loads(USERS_FILE.read_text())
    return []

def save_users(users: List[int]) -> None:
    USERS_FILE.write_text(json.dumps(users))

def add_user(user_id: int) -> None:
    users = load_users()
    if user_id not in users:
        users.append(user_id)
        save_users(users)

# --- Keyboards ---
kb_start = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="🔎 Пройти проверку КСР")]],
    resize_keyboard=True
)

kb_types = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Квартира"), KeyboardButton(text="Дом")],
        [KeyboardButton(text="База отдыха"), KeyboardButton(text="Гостиница")],
        [KeyboardButton(text="Отель")]
    ],
    resize_keyboard=True
)

kb_yesno = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="Да"), KeyboardButton(text="Нет")]],
    resize_keyboard=True
)

kb_owner = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Физлицо"), KeyboardButton(text="ИП")],
        [KeyboardButton(text="Юрлицо")]
    ],
    resize_keyboard=True
)

kb_phone = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="📞 Отправить телефон", request_contact=True)]],
    resize_keyboard=True
)

# --- FSM ---
class KSRForm(StatesGroup):
    kind = State()
    city = State()
    daily = State()
    listed = State()
    owner = State()
    phone = State()

# --- Helpers ---
PRICES = {
    "Дом": "от 10 000 ₽",
    "База отдыха": "от 15 000 ₽",
    "Гостиница": "от 15 000 ₽",
    "Отель": "от 20 000 ₽"
}

def need_ksr(kind: str, daily: str, listed: str) -> bool:
    if kind == "Квартира":
        return False
    return (daily == "Да" and listed == "Да")

def price_block(kind: str) -> str:
    if kind in PRICES:
        return (
            "<b>Стоимость услуги:</b>\n"
            f"— {kind}: {PRICES[kind]}\n"
        )
    return ""

# --- Handlers ---
@dp.message(CommandStart())
async def start(m: Message, state: FSMContext):
    add_user(m.from_user.id)
    await state.clear()
    await m.answer(
        "Привет! 👋 Я помогу понять, нужно ли вашему объекту проходить КСР.\n"
        "Нажмите кнопку ниже, чтобы пройти короткую проверку.",
        reply_markup=kb_start
    )

@dp.message(Command("broadcast"))
async def cmd_broadcast(message: Message):
    if message.from_user.id != ADMIN_ID:
        return
    text = message.text.replace("/broadcast", "").strip()
    if not text:
        await message.answer("Напишите: /broadcast текст_сообщения")
        return
    users = load_users()
    sent = 0
    for uid in users:
        try:
            await bot.send_message(uid, text)
            sent += 1
        except Exception:
            pass
    await message.answer(f"Рассылка завершена. Успешно отправлено: {sent}")

@dp.message(F.text == "🔎 Пройти проверку КСР")
async def begin(m: Message, state: FSMContext):
    await state.clear()
    await state.set_state(KSRForm.kind)
    await m.answer("Что вы сдаёте?", reply_markup=kb_types)

@dp.message(KSRForm.kind)
async def set_kind(m: Message, state: FSMContext):
    kind = m.text.strip()
    await state.update_data(kind=kind)

    if kind == "Квартира":
        await m.answer(
            "🎉 <b>КСР не требуется</b> для квартир.\n"
            "Если хотите, оставьте номер — свяжусь и подскажу, как увеличить брони.",
            reply_markup=kb_phone
        )
        await state.set_state(KSRForm.phone)
        return

    await state.set_state(KSRForm.city)
    await m.answer("Где находится ваш объект? (населённый пункт)", reply_markup=ReplyKeyboardRemove())

@dp.message(KSRForm.city)
async def set_city(m: Message, state: FSMContext):
    await state.update_data(city=m.text.strip())
    await state.set_state(KSRForm.daily)
    await m.answer("Сдаёте <b>посуточно</b>?", reply_markup=kb_yesno)

@dp.message(KSRForm.daily, F.text.in_({"Да","Нет"}))
async def set_daily(m: Message, state: FSMContext):
    await state.update_data(daily=m.text.strip())
    await state.set_state(KSRForm.listed)
    await m.answer("Размещаете объявления на сайтах (Авито, Суточно.ру, Яндекс.Путешествия)?", reply_markup=kb_yesno)

@dp.message(KSRForm.listed, F.text.in_({"Да","Нет"}))
async def set_listed(m: Message, state: FSMContext):
    await state.update_data(listed=m.text.strip())
    await state.set_state(KSRForm.owner)
    await m.answer("На кого оформлен объект?", reply_markup=kb_owner)

@dp.message(KSRForm.owner)
async def set_owner(m: Message, state: FSMContext):
    await state.update_data(owner=m.text.strip())
    await state.set_state(KSRForm.phone)
    await m.answer("Оставьте номер телефона для связи:", reply_markup=kb_phone)

@dp.message(KSRForm.phone, F.contact)
async def set_phone_contact(m: Message, state: FSMContext):
    phone = m.contact.phone_number
    await state.update_data(phone=phone)
    await finish_and_notify(m, state)

@dp.message(KSRForm.phone)
async def set_phone_text(m: Message, state: FSMContext):
    await state.update_data(phone=m.text.strip())
    await finish_and_notify(m, state)

async def finish_and_notify(m: Message, state: FSMContext):
    data = await state.get_data()
    kind = data.get("kind", "")
    city = data.get("city", "")
    daily = data.get("daily", "")
    listed = data.get("listed", "")
    owner = data.get("owner", "")
    phone = data.get("phone", m.text.strip() if m.text else "")

    if kind == "Квартира":
        result = "✅ <b>КСР не требуется</b> для квартир."
        price_text = ""
    else:
        ksr_needed = need_ksr(kind, daily, listed)
        if ksr_needed:
            result = "⚠️ <b>КСР требуется</b>. Я помогу оформить самооценку и регистрацию."
            price_text = price_block(kind)
        else:
            result = "ℹ️ По вашим ответам КСР может не понадобиться. Давайте уточним на консультации."
            price_text = price_block(kind)

    msg_user = (
        f"{result}\n\n"
        f"{price_text}"
        "Спасибо! Свяжусь с вами в ближайшее время.\n"
        "Если нужно быстрее — напишите сюда прямо сейчас."
    )
    await m.answer(msg_user, reply_markup=ReplyKeyboardRemove())

    msg_admin = (
        "🔥 <b>Новая заявка по КСР</b>\n"
        f"👤 Пользователь: @{m.from_user.username or '—'} (id {m.from_user.id})\n"
        f"🏷 Тип: {kind or '—'}\n"
        f"🌍 Город: {city or '—'}\n"
        f"🕒 Посуточно: {daily or '—'}\n"
        f"🌐 На сайтах: {listed or '—'}\n"
        f"👥 Оформлен на: {owner or '—'}\n"
        f"📞 Телефон: {phone or '—'}\n"
        f"📌 Итог: {'КСР требуется' if (kind!='Квартира' and need_ksr(kind, daily, listed)) else 'КСР не требуется/нужна консультация'}"
    )
    try:
        await bot.send_message(chat_id=ADMIN_ID, text=msg_admin)
    except Exception:
        pass

    await state.clear()

# --- Run ---
async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
