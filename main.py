import asyncio
import logging
import aiosqlite
import os
import shlex
from datetime import datetime
from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

# --- НАСТРОЙКИ (Берутся из настроек Render) ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
GROUP_CHAT_ID = int(os.getenv("GROUP_CHAT_ID", 0))

# Настройка пути к базе данных (для бесплатного тарифа Render)
DISK_PATH = "/var/data" if os.path.exists("/var/data") else "."
DB_PATH = os.path.join(DISK_PATH, "cats.db")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# --- БАЗА ДАННЫХ ---
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS cats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER UNIQUE,
                name TEXT,
                tribe TEXT,
                name_chain TEXT,
                birth_date TEXT,
                rank TEXT,
                parents TEXT,
                children TEXT,
                siblings TEXT,
                stats TEXT,
                photo_id TEXT,
                status TEXT DEFAULT 'active'
            )
        """)
        await db.commit()

async def get_cat_by_user(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM cats WHERE user_id = ?", (user_id,)) as cursor:
            return await cursor.fetchone()

async def get_all_cats():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT id, name, tribe, rank FROM cats WHERE status = 'active'") as cursor:
            return await cursor.fetchall()

async def save_cat(data: dict):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR REPLACE INTO cats 
            (user_id, name, tribe, name_chain, birth_date, rank, parents, children, siblings, stats, photo_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            data['user_id'], data['name'], data['tribe'], data['name_chain'],
            data['birth_date'], data['rank'], data['parents'], data['children'],
            data['siblings'], data['stats'], data['photo_id']
        ))
        await db.commit()

async def update_cat_rank(user_id, new_rank):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE cats SET rank = ? WHERE user_id = ?", (new_rank, user_id))
        await db.commit()

# --- ВОЗРАСТ ---
def get_age_string(birth_date_str: str) -> str:
    try:
        birth = datetime.strptime(birth_date_str, "%Y-%m-%d").date()
        delta = datetime.now().date() - birth
        total_days = delta.days
        lunes = total_days // 30
        days = total_days % 30
        return f"{lunes} лун и {days} дней"
    except:
        return "неизвестно"

# --- FSM ДЛЯ АНКЕТЫ ---
class Anketa(StatesGroup):
    name = State()
    tribe = State()
    name_chain = State()
    birth_date = State()
    rank = State()
    parents = State()
    children = State()
    siblings = State()
    stats = State()
    photo = State()

# --- ХЕНДЛЕРЫ ---
@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    if message.chat.type != "private":
        await message.answer("Пожалуйста, заполните анкету в личных сообщениях со мной.")
        return
    existing = await get_cat_by_user(message.from_user.id)
    if existing:
        await message.answer(f"Вы уже зарегистрированы как {existing[2]}. Если хотите обновить анкету, напишите /reset.")
        return
    await message.answer("Добро пожаловать! Давайте заполним анкету. Как вас зовут?")
    await state.set_state(Anketa.name)

@dp.message(Command("reset"))
async def cmd_reset(message: types.Message, state: FSMContext):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM cats WHERE user_id = ?", (message.from_user.id,))
        await db.commit()
    await state.clear()
    await message.answer("Анкета удалена. Напишите /start, чтобы начать заново.")

@dp.message(Anketa.name)
async def process_name(message: types.Message, state: FSMContext):
    await state.update_data(name=message.text.strip())
    await message.answer("Какое ваше племя? (Например: Грозовое, Речное, Теней, Ветра, Небесное)")
    await state.set_state(Anketa.tribe)

@dp.message(Anketa.tribe)
async def process_tribe(message: types.Message, state: FSMContext):
    await state.update_data(tribe=message.text.strip())
    await message.answer("Напишите вашу цепь имен (от котенка до текущего имени, через запятую).\nНапример: Котенок, Лапка, Лапа, Воитель, Предводитель")
    await state.set_state(Anketa.name_chain)

@dp.message(Anketa.name_chain)
async def process_chain(message: types.Message, state: FSMContext):
    await state.update_data(name_chain=message.text.strip())
    await message.answer("Введите дату рождения в формате ГГГГ-ММ-ДД (например, 2025-01-01). От неё будет рассчитываться возраст.")
    await state.set_state(Anketa.birth_date)

@dp.message(Anketa.birth_date)
async def process_birth(message: types.Message, state: FSMContext):
    try:
        datetime.strptime(message.text.strip(), "%Y-%m-%d")
        await state.update_data(birth_date=message.text.strip())
        await message.answer("Какая ваша должность? (Котенок, Оруженосец, Воитель, Глашатай, Целитель, Предводитель, Старейшина)")
        await state.set_state(Anketa.rank)
    except ValueError:
        await message.answer("Неверный формат. Введите дату как ГГГГ-ММ-ДД.")

@dp.message(Anketa.rank)
async def process_rank(message: types.Message, state: FSMContext):
    await state.update_data(rank=message.text.strip())
    cats = await get_all_cats()
    if cats:
        cat_list = "\n".join([f"{i+1}. {c[1]} ({c[2]}, {c[3]})" for i, c in enumerate(cats)])
        await message.answer(f"Выберите родителей из списка (введите номера через запятую) или напишите 'нет', если родителей нет в игре:\n\n{cat_list}")
    else:
        await message.answer("Пока нет зарегистрированных котов. Напишите 'нет' или имена родителей вручную.")
    await state.set_state(Anketa.parents)

@dp.message(Anketa.parents)
async def process_parents(message: types.Message, state: FSMContext):
    text = message.text.strip().lower()
    if text == "нет":
        parents = "нет"
    else:
        cats = await get_all_cats()
        selected = []
        try:
            indices = [int(x.strip()) - 1 for x in text.split(",")]
            for idx in indices:
                if 0 <= idx < len(cats):
                    selected.append(cats[idx][1])
            parents = ", ".join(selected) if selected else "нет"
        except:
            parents = message.text.strip()
    await state.update_data(parents=parents)
    await message.answer("Есть ли у вас дети? Напишите имена через запятую или 'нет'.")
    await state.set_state(Anketa.children)

@dp.message(Anketa.children)
async def process_children(message: types.Message, state: FSMContext):
    await state.update_data(children=message.text.strip())
    await message.answer("Есть ли у вас братья или сестры? Напишите имена через запятую или 'нет'.")
    await state.set_state(Anketa.siblings)

@dp.message(Anketa.siblings)
async def process_siblings(message: types.Message, state: FSMContext):
    await state.update_data(siblings=message.text.strip())
    await message.answer(
        "Введите статистику силы через запятую в порядке:\n"
        "сила, скорость, скрытность, умение плавать, ползание по деревьям, скалолазание, слух, обоняние, зрение, охота, бой\n"
        "Каждый параметр от 1 до 10. Пример: 5,7,6,4,8,7,9,8,7,6,5"
    )
    await state.set_state(Anketa.stats)

@dp.message(Anketa.stats)
async def process_stats(message: types.Message, state: FSMContext):
    vals = message.text.strip().split(",")
    if len(vals) != 11:
        await message.answer("Нужно ровно 11 чисел. Попробуйте еще раз.")
        return
    try:
        stats_list = [int(v.strip()) for v in vals]
        if any(v < 1 or v > 10 for v in stats_list):
            raise ValueError
    except:
        await message.answer("Все значения должны быть целыми числами от 1 до 10. Попробуйте еще раз.")
        return
    stats_str = ",".join(map(str, stats_list))
    await state.update_data(stats=stats_str)
    await message.answer("Отправьте фото вашего персонажа (или напишите 'без фото').")
    await state.set_state(Anketa.photo)

@dp.message(Anketa.photo, F.photo)
async def process_photo(message: types.Message, state: FSMContext):
    photo_id = message.photo[-1].file_id
    await state.update_data(photo_id=photo_id)
    await finish_anketa(message, state)

@dp.message(Anketa.photo)
async def process_no_photo(message: types.Message, state: FSMContext):
    await state.update_data(photo_id=None)
    await finish_anketa(message, state)

async def finish_anketa(message: types.Message, state: FSMContext):
    data = await state.get_data()
    data['user_id'] = message.from_user.id
    await save_cat(data)
    await state.clear()

    age = get_age_string(data['birth_date'])
    stats_names = ["сила", "скорость", "скрытность", "плавание", "ползание", "скалолазание", "слух", "обоняние", "зрение", "охота", "бой"]
    stats_vals = data['stats'].split(",")
    stats_fmt = "\n".join([f"  • {stats_names[i]}: {stats_vals[i]}" for i in range(len(stats_names))])

    text = (
        f"🐾 **Анкета кота-воителя** 🐾\n"
        f"**Имя:** {data['name']}\n"
        f"**Племя:** {data['tribe']}\n"
        f"**Цепь имен:** {data['name_chain']}\n"
        f"**Возраст:** {age}\n"
        f"**Должность:** {data['rank']}\n"
        f"**Родители:** {data['parents']}\n"
        f"**Дети:** {data['children']}\n"
        f"**Братья/Сестры:** {data['siblings']}\n"
        f"**Статистика:**\n{stats_fmt}"
    )
    await message.answer("Анкета сохранена! Публикую в группе.")
    try:
        if data.get('photo_id'):
            await bot.send_photo(GROUP_CHAT_ID, photo=data['photo_id'], caption=text, parse_mode="Markdown")
        else:
            await bot.send_message(GROUP_CHAT_ID, text, parse_mode="Markdown")
    except Exception as e:
        await message.answer(f"Не удалось опубликовать в группе. Ошибка: {e}")

# --- ПРИВЕТСТВИЕ НОВЫХ УЧАСТНИКОВ ---
@dp.message(F.new_chat_members)
async def greet_new_member(message: types.Message):
    for member in message.new_chat_members:
        if member.is_bot:
            continue
        try:
            await bot.send_message(
                member.id,
                f"Привет, {member.full_name}! Добро пожаловать в мир котов-воителей.\n"
                f"Пожалуйста, заполни анкету, нажав /start."
            )
        except:
            await message.answer(f"Привет, {member.full_name}! Напиши мне в личные сообщения /start, чтобы заполнить анкету.")

# --- КОМАНДЫ АДМИНИСТРАТОРА ---
@dp.message(Command("воитель"))
async def admin_command(message: types.Message, command: CommandObject):
    if message.chat.type == "private":
        await message.answer("Эта команда работает только в группе.")
        return
    args = command.args
    if not args:
        await message.answer("Формат: !воитель \"Имя\" повысить/понизить/выгнать/умер/влюбился")
        return
    try:
        parts = shlex.split(args)
    except:
        await message.answer("Ошибка в кавычках.")
        return
    if len(parts) < 2:
        await message.answer("Укажите имя и действие.")
        return
    name = parts[0]
    action = parts[1].lower()

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id, rank FROM cats WHERE name = ? AND status = 'active'", (name,)) as cursor:
            cat = await cursor.fetchone()
    if not cat:
        await message.answer(f"Кот с именем {name} не найден.")
        return
    user_id = cat[0]

    if action == "повысить":
        new_rank = parts[2] if len(parts) > 2 else "Воитель"
        await update_cat_rank(user_id, new_rank)
        await message.answer(f"✅ {name} повышен до {new_rank}.")
    elif action == "понизить":
        new_rank = parts[2] if len(parts) > 2 else "Оруженосец"
        await update_cat_rank(user_id, new_rank)
        await message.answer(f"✅ {name} понижен до {new_rank}.")
    elif action == "выгнать":
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("UPDATE cats SET status = 'exiled' WHERE user_id = ?", (user_id,))
            await db.commit()
        await message.answer(f"✅ {name} изгнан из племени.")
    elif action == "умер":
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("UPDATE cats SET status = 'dead' WHERE user_id = ?", (user_id,))
            await db.commit()
        await message.answer(f"✅ {name} отправился к Звёздному племени.")
    elif action == "влюбился":
        await message.answer(f"✅ {name} влюбился!")
    else:
        await message.answer("Неизвестное действие. Доступно: повысить, понизить, выгнать, умер, влюбился.")

# --- ВЕБ-СЕРВЕР ДЛЯ RENDER (обязательно) ---
async def handle_health(request):
    return web.Response(text="Bot is running successfully!")

async def start_web_server():
    port = int(os.environ.get("PORT", 8080))
    app = web.Application()
    app.router.add_get("/", handle_health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"Health-check сервер запущен на порту {port}")

# --- ЗАПУСК ---
async def main():
    await init_db()
    asyncio.create_task(start_web_server())
    print("Бот запущен и слушает обновления...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
