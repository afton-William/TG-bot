import os
import asyncio
import asyncpg
from aiogram import F, Dispatcher, Bot, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage

from aiogram.filters import Command
from aiogram.types import ReplyKeyboardRemove
from buttons import phone_button
from rejex import is_valid_uz_phone
from states import RegisterState

from dotenv import load_dotenv

load_dotenv()

DB_DSN = os.getenv("DATABASE_URL")
BOT_TOKEN = os.getenv("BOT_TOKEN")


async def init_db_pool() -> asyncpg.Pool:
    pool = await asyncpg.create_pool(dsn=DB_DSN, min_size=1, max_size=10)
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                tg_id BIGINT UNIQUE NOT NULL,
                full_name VARCHAR(150),
                phone_number VARCHAR(20) NOT NULL UNIQUE,
                role VARCHAR(20) NOT NULL DEFAULT 'user',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
    return pool


# 2. Baza query funksiyalari (CRUD)
async def get_user(pool: asyncpg.Pool, tg_id: int):
    async with pool.acquire() as conn:
        return await conn.fetchrow(
            """
            SELECT id, tg_id, full_name, phone_number, role, created_at
            FROM users
            WHERE tg_id = $1;
            """,
            tg_id,
        )



async def register_user(
    pool: asyncpg.Pool,
    tg_id: int,
    full_name: str,
    phone_number: str,
):
    async with pool.acquire() as conn:
        return await conn.fetchrow(
            """
            INSERT INTO users (tg_id, full_name, phone_number)
            VALUES ($1, $2, $3)
            ON CONFLICT (tg_id)
            DO UPDATE SET
                full_name = EXCLUDED.full_name,
                phone_number = EXCLUDED.phone_number
            RETURNING id, tg_id, full_name, phone_number, role;
            """,
            tg_id,
            full_name,
            phone_number,
        )


dp = Dispatcher(storage=MemoryStorage())


@dp.message(Command("start"))
async def start(msg: types.Message, state: FSMContext, db_pool: asyncpg.Pool):
    await state.clear()
    user = await get_user(db_pool, msg.from_user.id)
    if user:
        if user['role'] == "owner":
            await msg.answer("Xush kelibsiz BOSS")
        await msg.answer(
            f"Xush kelibsiz, {user['full_name']}!\n"
            f"Telefon raqamingiz: {user['phone_number']}",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    await msg.answer(
        "Assalomu alaykum! Ro'yxatdan o'tish uchun ismingizni kiriting:",
        reply_markup=ReplyKeyboardRemove(),
    )
    await state.set_state(RegisterState.first_name)


@dp.message(RegisterState.first_name)
async def process_first_name(msg: types.Message, state: FSMContext):
    if not msg.text or not msg.text.strip():
        await msg.answer("Iltimos, ismingizni matn ko'rinishida kiriting:")
        return

    first_name = msg.text.strip()
    if len(first_name) > 70:
        await msg.answer("Ism juda uzun. Qisqaroq ism kiriting:")
        return

    await state.update_data(first_name=first_name)
    await msg.answer("Familiyangizni kiriting:")
    await state.set_state(RegisterState.last_name)


@dp.message(RegisterState.last_name)
async def process_last_name(msg: types.Message, state: FSMContext):
    if not msg.text or not msg.text.strip():
        await msg.answer("Iltimos, familiyangizni matn ko'rinishida kiriting:")
        return

    last_name = msg.text.strip()
    if len(last_name) > 70:
        await msg.answer("Familiya juda uzun. Qisqaroq familiya kiriting:")
        return

    await state.update_data(last_name=last_name)
    await msg.answer(
        "Telefon raqamingizni yuboring (pastdagi tugma orqali yoki `+998XXXXXXXXX` formatida):",
        reply_markup=phone_button,
    )
    await state.set_state(RegisterState.phone_number)


@dp.message(RegisterState.phone_number)
async def process_phone_number(
    msg: types.Message,
    state: FSMContext,
    db_pool: asyncpg.Pool,
):
    if msg.contact:
        phone = msg.contact.phone_number.strip()
        if not phone.startswith("+"):
            phone = f"+{phone}"
    elif msg.text:
        phone = msg.text.strip()
    else:
        await msg.answer(
            "Iltimos, telefon raqamingizni tugma orqali yuboring yoki `+998XXXXXXXXX` formatida yozing.",
            reply_markup=phone_button,
        )
        return

    if not is_valid_uz_phone(phone):
        await msg.answer(
            "Telefon raqami noto'g'ri formatda. Namuna: +998901234567",
            reply_markup=phone_button,
        )
        return

    data = await state.get_data()
    full_name = f"{data['first_name']} {data['last_name']}"

    try:
        user = await register_user(db_pool, msg.from_user.id, full_name, phone)
    except asyncpg.UniqueViolationError:
        await msg.answer(
            "Bu telefon raqami allaqachon ro'yxatdan o'tgan. Boshqa raqam kiriting:",
            reply_markup=phone_button,
        )
        return

    await state.clear()
    await msg.answer(
        f"Ro'yxatdan o'tish muvaffaqiyatli yakunlandi!\n"
        f"Ism-familiya: {user['full_name']}\n"
        f"Telefon: {user['phone_number']}",
        reply_markup=ReplyKeyboardRemove(),
    )



async def main():
    bot = Bot(token=BOT_TOKEN)
    db_pool = await init_db_pool()

    # db_pool ni barcha handlerlarga avtomatik uzatish (workflow_data)
    dp["db_pool"] = db_pool

    try:
        await dp.start_polling(bot)
    finally:
        await db_pool.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())