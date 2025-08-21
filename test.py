import asyncio
import sqlite3
from datetime import datetime, timedelta
import re
from typing import Optional, Dict, Any
import logging
import time

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

# Конфигурация
BOT_TOKEN = "8006401538:AAHottmlqxSHyXkxbwdTxD5IidygxCRQFZ8"
CHANNEL_ID = -1002636190231
ADMIN_CHAT_ID = -1003047121105
CHANNEL_LINK = "https://t.me/madarawarend"
OWNER_LINK = "t.me/UTICHA0"
WELCOME_PHOTO = "https://postimg.cc/LJ9L29W4"

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Инициализация бота
bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)


# FSM States
class PhoneState(StatesGroup):
    waiting_phone = State()


class WithdrawState(StatesGroup):
    waiting_payment_details = State()


class CodeState(StatesGroup):
    waiting_code = State()


# База данных
class Database:
    def __init__(self, db_name="bot.db"):
        self.db_name = db_name
        self.init_db()

    def init_db(self):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()

            # Таблица пользователей
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    balance REAL DEFAULT 0.0,
                    is_blocked BOOLEAN DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # Таблица заказов
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    phone_number TEXT,
                    tariff TEXT,
                    price REAL,
                    status TEXT DEFAULT 'wait',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    completed_at TIMESTAMP,
                    code_sent BOOLEAN DEFAULT 0,
                    work_started_at TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users (user_id)
                )
            ''')

            # Таблица выводов
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS withdrawals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    amount REAL,
                    payment_details TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users (user_id)
                )
            ''')

            conn.commit()

    def add_user(self, user_id: int, username: str = None):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT OR IGNORE INTO users (user_id, username) 
                VALUES (?, ?)
            ''', (user_id, username))
            conn.commit()

    def get_user(self, user_id: int) -> Optional[Dict]:
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
            row = cursor.fetchone()
            if row:
                return {
                    'user_id': row[0],
                    'username': row[1],
                    'balance': row[2],
                    'is_blocked': row[3],
                    'created_at': row[4]
                }
        return None

    def block_user(self, user_id: int):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('UPDATE users SET is_blocked = 1 WHERE user_id = ?', (user_id,))
            conn.commit()

    def add_order(self, user_id: int, phone_number: str, tariff: str, price: float) -> int:
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO orders (user_id, phone_number, tariff, price) 
                VALUES (?, ?, ?, ?)
            ''', (user_id, phone_number, tariff, price))
            conn.commit()
            return cursor.lastrowid

    def get_order(self, order_id: int) -> Optional[Dict]:
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM orders WHERE id = ?', (order_id,))
            row = cursor.fetchone()
            if row:
                return {
                    'id': row[0],
                    'user_id': row[1],
                    'phone_number': row[2],
                    'tariff': row[3],
                    'price': row[4],
                    'status': row[5],
                    'created_at': row[6],
                    'completed_at': row[7],
                    'code_sent': row[8],
                    'work_started_at': row[9]
                }
        return None

    def update_order_status(self, order_id: int, status: str):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            if status == 'completed':
                cursor.execute('''
                    UPDATE orders SET status = ?, completed_at = CURRENT_TIMESTAMP 
                    WHERE id = ?
                ''', (status, order_id))
            elif status == 'in_work':
                cursor.execute('''
                    UPDATE orders SET status = ?, work_started_at = CURRENT_TIMESTAMP 
                    WHERE id = ?
                ''', (status, order_id))
            else:
                cursor.execute('UPDATE orders SET status = ? WHERE id = ?', (status, order_id))
            conn.commit()

    def mark_code_sent(self, order_id: int):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('UPDATE orders SET code_sent = 1 WHERE id = ?', (order_id,))
            conn.commit()

    def add_balance(self, user_id: int, amount: float):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE users SET balance = balance + ? WHERE user_id = ?
            ''', (amount, user_id))
            conn.commit()

    def subtract_balance(self, user_id: int, amount: float):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE users SET balance = balance - ? WHERE user_id = ?
            ''', (amount, user_id))
            conn.commit()

    def get_user_orders(self, user_id: int, status: str = None):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            if status:
                cursor.execute('''
                    SELECT * FROM orders WHERE user_id = ? AND status = ? 
                    ORDER BY created_at DESC
                ''', (user_id, status))
            else:
                cursor.execute('''
                    SELECT * FROM orders WHERE user_id = ? 
                    ORDER BY created_at DESC
                ''', (user_id,))
            return cursor.fetchall()

    def get_orders_by_phone(self, phone_number: str):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM orders WHERE phone_number = ? AND status IN ("wait", "in_work")',
                           (phone_number,))
            return cursor.fetchall()

    def get_active_orders_by_phone(self, phone_number: str):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM orders WHERE phone_number = ? AND status IN ("wait", "in_work")',
                           (phone_number,))
            return cursor.fetchall()

    def get_user_active_orders_count(self, user_id: int):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM orders WHERE user_id = ? AND status IN ("wait", "in_work")',
                           (user_id,))
            return cursor.fetchone()[0]

    def check_phone_exists_for_user(self, user_id: int, phone_number: str):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM orders WHERE user_id = ? AND phone_number = ? AND status IN ("wait", "in_work")',
                           (user_id, phone_number))
            return cursor.fetchone()[0] > 0
    
    def get_all_users(self):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT user_id FROM users')
            return cursor.fetchall()


# Глобальные переменные
db = Database()
active_timers = {}
stop_work_enabled = False

# Тарифы
TARIFFS = {
    "⚡ 60м - 7$": {"minutes": 60, "price": 7},
    "🔥 120м - 15$": {"minutes": 120, "price": 15},
    "💎 180м - 18$": {"minutes": 180, "price": 18},
    "👑 240м - 23$": {"minutes": 240, "price": 23}
}


# Проверка подписки
async def check_subscription(user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(CHANNEL_ID, user_id)
        return member.status in ['member', 'administrator', 'creator']
    except:
        return False


# Проверка блокировки пользователя
async def check_user_blocked(user_id: int) -> bool:
    user = db.get_user(user_id)
    return user and user['is_blocked']


# Функция для подсчета оставшегося времени холда
def get_remaining_hold_time(order):
    if order['status'] != 'in_work' or not order['work_started_at']:
        return None

    tariff_info = TARIFFS.get(order['tariff'])
    if not tariff_info:
        return None

    work_started = datetime.fromisoformat(order['work_started_at'])
    hold_duration = timedelta(minutes=tariff_info['minutes'])
    end_time = work_started + hold_duration
    remaining = end_time - datetime.now()

    if remaining.total_seconds() <= 0:
        return "⏰ Время истекло"

    hours = remaining.seconds // 3600
    minutes = (remaining.seconds % 3600) // 60

    if hours > 0:
        return f"⏳ {hours}ч {minutes}м"
    else:
        return f"⏳ {minutes}м"


# Создание клавиатур
def create_subscription_keyboard():
    keyboard = InlineKeyboardBuilder()
    keyboard.add(InlineKeyboardButton(text="🌟 Подписаться", url=CHANNEL_LINK))
    keyboard.add(InlineKeyboardButton(text="✅ Проверить подписку", callback_data="check_subscription"))
    keyboard.adjust(1)
    return keyboard.as_markup()


def create_main_keyboard():
    keyboard = InlineKeyboardBuilder()
    keyboard.add(InlineKeyboardButton(text="📱 Сдать номер", callback_data="rent"))
    keyboard.add(InlineKeyboardButton(text="👤 Мой профиль", callback_data="profile"))
    keyboard.add(InlineKeyboardButton(text="📋 Правила", callback_data="rules"))
    keyboard.adjust(1)
    return keyboard.as_markup()


def create_tariff_keyboard():
    keyboard = InlineKeyboardBuilder()
    for tariff in TARIFFS.keys():
        keyboard.add(InlineKeyboardButton(text=tariff, callback_data=f"tariff_{tariff}"))
    keyboard.add(InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_main"))
    keyboard.adjust(2, 1)
    return keyboard.as_markup()


def create_phone_confirm_keyboard(tariff: str):
    keyboard = InlineKeyboardBuilder()
    keyboard.add(InlineKeyboardButton(text=f"📋 {tariff}", callback_data="disabled"))
    keyboard.add(InlineKeyboardButton(text="🔙 Назад", callback_data="rent"))
    keyboard.adjust(1)
    return keyboard.as_markup()


def create_confirm_keyboard(phone: str, tariff: str):
    keyboard = InlineKeyboardBuilder()
    keyboard.add(InlineKeyboardButton(text=f"📞 {phone}", callback_data="disabled"))
    keyboard.add(InlineKeyboardButton(text=f"📋 {tariff}", callback_data="disabled"))
    keyboard.add(InlineKeyboardButton(text="✅ Подтвердить номер", callback_data="confirm_order"))
    keyboard.add(InlineKeyboardButton(text="🔙 Назад", callback_data="rent"))
    keyboard.adjust(1)
    return keyboard.as_markup()


def create_admin_keyboard(order_id: int):
    keyboard = InlineKeyboardBuilder()
    keyboard.add(InlineKeyboardButton(text="📨 Отправить код", callback_data=f"send_code_{order_id}"))
    keyboard.add(InlineKeyboardButton(text="🚀 В работу", callback_data=f"to_work_{order_id}"))
    keyboard.add(InlineKeyboardButton(text="⏭️ Пропустить", callback_data=f"skip_{order_id}"))
    keyboard.add(InlineKeyboardButton(text="🚫 Заблокировать", callback_data=f"block_{order_id}"))
    keyboard.adjust(2)
    return keyboard.as_markup()


def create_user_code_keyboard():
    keyboard = InlineKeyboardBuilder()
    keyboard.add(InlineKeyboardButton(text="✅ Код введен успешно", callback_data="entered_code"))
    return keyboard.as_markup()


def create_profile_keyboard():
    keyboard = InlineKeyboardBuilder()
    keyboard.add(InlineKeyboardButton(text="💰 Вывод средств", callback_data="withdraw"))
    keyboard.add(InlineKeyboardButton(text="📊 Мои отчеты", callback_data="report"))
    keyboard.add(InlineKeyboardButton(text="🔙 Главное меню", callback_data="back_to_main"))
    keyboard.adjust(2, 1)
    return keyboard.as_markup()


def create_report_keyboard():
    keyboard = InlineKeyboardBuilder()
    keyboard.add(InlineKeyboardButton(text="📅 Сегодня", callback_data="report_today"))
    keyboard.add(InlineKeyboardButton(text="📈 За неделю", callback_data="report_week"))
    keyboard.add(InlineKeyboardButton(text="📋 За все время", callback_data="report_all"))
    keyboard.add(InlineKeyboardButton(text="✅ Успешные", callback_data="report_successful"))
    keyboard.add(InlineKeyboardButton(text="❌ Слетевшие", callback_data="report_failed"))
    keyboard.add(InlineKeyboardButton(text="🔙 Назад", callback_data="profile"))
    keyboard.adjust(2, 1, 2, 1)
    return keyboard.as_markup()


def create_rules_keyboard():
    keyboard = InlineKeyboardBuilder()
    keyboard.add(InlineKeyboardButton(text="❓ FAQ", callback_data="faq"))
    keyboard.add(InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_main"))
    keyboard.adjust(1)
    return keyboard.as_markup()


def create_faq_keyboard():
    keyboard = InlineKeyboardBuilder()
    keyboard.add(InlineKeyboardButton(text="🔙 Назад", callback_data="rules"))
    keyboard.adjust(1)
    return keyboard.as_markup()


def create_withdraw_keyboard():
    keyboard = InlineKeyboardBuilder()
    keyboard.add(InlineKeyboardButton(text="🔙 Назад", callback_data="profile"))
    keyboard.adjust(1)
    return keyboard.as_markup()


# Валидация номера телефона
def validate_phone(phone: str) -> str:
    phone = re.sub(r'[^\d+]', '', phone)

    if phone.startswith('+7') and len(phone) == 12:
        return phone
    elif phone.startswith('8') and len(phone) == 11:
        return '+7' + phone[1:]
    elif len(phone) == 10 and phone.isdigit():
        return '+7' + phone

    return None


# Таймер для холда
async def start_hold_timer(order_id: int):
    order = db.get_order(order_id)
    if not order:
        return

    tariff_info = TARIFFS.get(order['tariff'])
    if not tariff_info:
        return

    hold_minutes = tariff_info['minutes']

    # Ждем указанное количество минут
    await asyncio.sleep(hold_minutes * 60)

    # Проверяем, что заказ все еще в работе
    order = db.get_order(order_id)
    if order and order['status'] == 'in_work':
        # Переводим в статус завершен
        db.update_order_status(order_id, 'completed')
        db.add_balance(order['user_id'], order['price'])

        # Уведомляем пользователя
        try:
            await bot.send_message(
                order['user_id'],
                f"🎉 <b>Номер успешно отстоял холд</b>\n\n"
                f"┌─ 📱 <b>Информация о номере</b>\n"
                f"├ 📞 <b>Номер:</b> <code>{order['phone_number']}</code>\n"
                f"├ 📋 <b>Тариф:</b> <code>{order['tariff']}</code>\n"
                f"└ 💰 <b>Зачислено:</b> <code>{order['price']}$</code>\n\n"
                f"💎 <b>Средства добавлены на ваш баланс!</b>",
                parse_mode="HTML"
            )
        except:
            pass

        # Удаляем из активных таймеров
        if order_id in active_timers:
            del active_timers[order_id]


# Обработчики команд
@dp.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    username = message.from_user.username

    # Проверяем блокировку
    if await check_user_blocked(user_id):
        return

    # Добавляем пользователя в БД
    db.add_user(user_id, username)

    # Проверяем подписку
    if not await check_subscription(user_id):
        await message.answer(
            "🔒 <b>Упссс...</b>\n\n"
            "🌟 Для использования бота необходимо подписаться на наш канал",
            reply_markup=create_subscription_keyboard(),
            parse_mode="HTML"
        )
        return

    # Отправляем главное меню
    try:
        await message.answer_photo(
            photo=WELCOME_PHOTO,
            caption=f"🎉 <b>Добро пожаловать в Madara Rent!</b>\n\n"
                    f"🔗 <a href='{CHANNEL_LINK}'>Наш канал</a> | 👤 <a href='{OWNER_LINK}'>Владелец</a>",
            reply_markup=create_main_keyboard(),
            parse_mode="HTML"
        )
    except:
        await message.answer(
            f"🎉 <b>Добро пожаловать в Madara Rent!</b>\n\n"
            f"🔗 <a href='{CHANNEL_LINK}'>Наш канал</a> | 👤 <a href='{OWNER_LINK}'>Владелец</a>",
            reply_markup=create_main_keyboard(),
            parse_mode="HTML"
        )


@dp.message(Command("cancel"))
async def cmd_cancel(message: Message):
    if message.chat.id != ADMIN_CHAT_ID:
        return

    try:
        args = message.text.split()
        if len(args) < 2:
            await message.answer(
                "❌ <b>Неверный формат команды!</b>\n\n"
                "📝 <b>Использование:</b> <code>/cancel +79123456789</code>\n\n"
                "💡 <b>Команда отменяет все активные заказы по номеру</b>",
                parse_mode="HTML"
            )
            return

        phone_number = args[1]
        orders = db.get_active_orders_by_phone(phone_number)

        if not orders:
            await message.answer(
                f"🔍 <b>Активные заказы не найдены</b>\n\n"
                f"📞 <b>Номер:</b> <code>{phone_number}</code>",
                parse_mode="HTML"
            )
            return

        canceled_count = 0
        for order in orders:
            order_id = order[0]
            user_id = order[1]
            status = order[5]

            if status in ['wait', 'in_work']:
                db.update_order_status(order_id, 'canceled')
                canceled_count += 1

                # Останавливаем таймер если есть
                if order_id in active_timers:
                    active_timers[order_id].cancel()
                    del active_timers[order_id]

                # Уведомляем пользователя
                try:
                    await bot.send_message(
                        user_id,
                        f"<b>Номер помечен как слетевший</b>\n\n"
                        f"┌─ 📱 <b>Информация</b>\n"
                        f"├ 📞 <b>Номер:</b> <code>{phone_number}</code>\n"
                        f"├ 📋 <b>Тариф:</b> <code>{order[3]}</code>\n"
                        f"└ ❌ <b>Статус:</b> Отменен\n\n"
                        f"🔄 <b>Попробуйте сдать другой номер</b>",
                        parse_mode="HTML"
                    )
                except:
                    pass

        await message.answer(
            f"<b>Операция выполнена успешно</b>\n\n"
            f"┌─ 📊 <b>Результат</b>\n"
            f"├ 📞 <b>Номер:</b> <code>{phone_number}</code>\n"
            f"├ ❌ <b>Отменено заказов:</b> <code>{canceled_count}</code>\n"
            f"└ 📅 <b>Время:</b> <code>{datetime.now().strftime('%H:%M:%S')}</code>",
            parse_mode="HTML"
        )

    except Exception as e:
        await message.answer(
            f"💥 <b>Ошибка выполнения команды!</b>\n\n"
            f"📝 <b>Детали:</b> <code>{str(e)}</code>\n\n"
            f"🔧 <b>Обратитесь к разработчику</b>",
            parse_mode="HTML"
        )


@dp.message(Command("rass"))
async def cmd_rass(message: Message):
    if message.chat.id != ADMIN_CHAT_ID:
        return
    
    try:
        text = message.text.split(" ", 1)[1]
    except:
        await message.answer("❌ <b>Введите текст для рассылки!</b>\n\n📝 <b>Пример:</b> <code>/rass Привет всем!</code>", parse_mode="HTML")
        return
    
    # Получаем всех пользователей из БД
    users = db.get_all_users()
    
    sent_count = 0
    failed_count = 0
    
    for user in users:
        try:
            await bot.send_message(user[0], text, parse_mode="HTML")
            sent_count += 1
            await asyncio.sleep(0.1)  # Пауза между отправкой
        except:
            failed_count += 1
    
    await message.answer(
        f"📢 <b>Рассылка завершена!</b>\n\n"
        f"┌─ 📊 <b>Статистика</b>\n"
        f"├ ✅ <b>Отправлено:</b> <code>{sent_count}</code>\n"
        f"├ ❌ <b>Не доставлено:</b> <code>{failed_count}</code>\n"
        f"└ 👥 <b>Всего пользователей:</b> <code>{len(users)}</code>",
        parse_mode="HTML"
    )


@dp.message(Command("stop"))
async def cmd_stop(message: Message):
    global stop_work_enabled
    if message.chat.id != ADMIN_CHAT_ID:
        return
    
    stop_work_enabled = True
    
    # Переводим все номера в очереди в финальный режим
    with sqlite3.connect(db.db_name) as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM orders WHERE status = 'wait'")
        cursor.execute("UPDATE orders SET status = 'completed' WHERE status = 'in_work'")
        conn.commit()
    
    # Для всех номеров в холде начисляем выплату и завершаем
    with sqlite3.connect(db.db_name) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM orders WHERE status = 'in_work'")
        in_work_orders = cursor.fetchall()
    
    for order in in_work_orders:
        db.add_balance(order[1], order[4])
        
        # Уведомляем пользователя о завершении
        try:
            await bot.send_message(
                order[1],
                f"🎉 <b>Номер завершен досрочно из-за стопворка!</b>\n\n"
                f"┌─ 📱 <b>Информация о заказе</b>\n"
                f"├ 📞 <b>Номер:</b> <code>{order[2]}</code>\n"
                f"├ 📋 <b>Тариф:</b> <code>{order[3]}</code>\n"
                f"└ 💰 <b>Зачислено:</b> <code>{order[4]}$</code>\n\n"
                f"💎 <b>Средства добавлены на ваш баланс!</b>",
                parse_mode="HTML"
            )
        except:
            pass
    
    # Останавливаем все активные таймеры
    for timer in active_timers.values():
        timer.cancel()
    active_timers.clear()
    
    await message.answer(
        f"🛑 <b>СТОП ВОРК ОБЪЯВЛЕН!</b>\n\n"
        f"┌─ ✅ <b>Выполнено</b>\n"
        f"├ 🗑️ Очередь очищена\n"
        f"├ ✅ Номера в холде завершены\n"
        f"├ 💰 Выплаты начислены\n"
        f"└ ⏰ Таймеры остановлены\n\n"
        f"⏰ <b>Время:</b> <code>{datetime.now().strftime('%H:%M:%S')}</code>",
        parse_mode="HTML"
    )


@dp.message(Command("starting"))
async def cmd_starting(message: Message):
    global stop_work_enabled
    if message.chat.id != ADMIN_CHAT_ID:
        return
    
    stop_work_enabled = False
    
    await message.answer(
        f"🚀 <b>СТОП ВОРК ОТМЕНЕН!</b>\n\n"
        f"┌─ ✅ <b>Статус</b>\n"
        f"├ 📱 Можно сдавать номера\n"
        f"├ 🔄 Бот работает в обычном режиме\n"
        f"└ 🎯 Готов принимать заказы\n\n"
        f"⏰ <b>Время:</b> <code>{datetime.now().strftime('%H:%M:%S')}</code>",
        parse_mode="HTML"
    )


# Обработчики callback'ов
@dp.callback_query(F.data == "check_subscription")
async def check_sub_callback(callback: CallbackQuery):
    user_id = callback.from_user.id

    if await check_subscription(user_id):
        await callback.message.edit_text(
            "🎉 <b>Подписка подтверждена</b>\n\n"
            "┌─ <b>Доступ разрешен</b>\n"
            "├ 🚀 Все функции доступны\n"
            "└ 💎 Добро пожаловать в команду!\n\n"
            "🔄 <b>Нажмите</b> /start <b>для продолжения</b>",
            parse_mode="HTML"
        )
    else:
        await callback.answer("❌ Подписка не найдена! Подпишитесь на канал и попробуйте снова.", show_alert=True)


@dp.callback_query(F.data == "rent")
async def rent_callback(callback: CallbackQuery, state: FSMContext):
    if await check_user_blocked(callback.from_user.id):
        return
    
    # Проверяем стоп-ворк
    if stop_work_enabled:
        await callback.answer("❌ Стоп ворк! Сдача номеров временно приостановлена.", show_alert=True)
        return

    # Проверяем количество активных заказов пользователя
    active_count = db.get_user_active_orders_count(callback.from_user.id)
    if active_count >= 5:
        await callback.answer("❌ У вас уже максимум 5 номеров в очереди/холде. Дождитесь завершения или отмены.", show_alert=True)
        return

    try:
        await callback.message.edit_caption(
            caption="🎯 <b>Выберите подходящий тариф</b>\n\n"
                    "👇 <b>Выберите тариф ниже:</b>",
            reply_markup=create_tariff_keyboard(),
            parse_mode="HTML"
        )
    except:
        try:
            await callback.message.edit_text(
                text="🎯 <b>Выберите подходящий тариф</b>\n\n"
                     "👇 <b>Выберите тариф ниже:</b>",
                reply_markup=create_tariff_keyboard(),
                parse_mode="HTML"
            )
        except:
            await callback.message.answer(
                text="🎯 <b>Выберите подходящий тариф</b>\n\n"
                     "👇 <b>Выберите тариф ниже:</b>",
                reply_markup=create_tariff_keyboard(),
                parse_mode="HTML"
            )


@dp.callback_query(F.data == "rules")
async def rules_callback(callback: CallbackQuery):
    if await check_user_blocked(callback.from_user.id):
        return
    
    rules_text = (
        "📋 <b>Правила</b>\n\n"
        "🕒 Мы работаем каждый день кроме воскресенья, в воскресенье мы отдыхаем, дорабатываем бота, греем номера и готовимся к новой неделе.\n\n"
        "В субботу день сокращённый: покупатели обычно завершают свою работу чуть раньше, и соответственно стопворк объявляется раньше обычного.\n\n"
        "🟢 Понедельник\n"
        "🟢 Вторник\n"
        "🟢 Среда\n"
        "🟢 Четверг\n"
        "🟢 Пятница\n"
        "🟡 Суббота\n"
        "🔴 Воскресенье\n\n"
        "Номера в очередь можно добавлять с 07:00 утра до 19:00 по Москве, но не факт что их сразу примут в работу.\n\n"
        "У нас много разных покупателей на ваши номера, и они работают в разное время.\n\n"
        "Обычно наш распорядок дня следующий:\n\n"
        "🔴 07:00 - 9:00 | Время занять первые места в очереди номеров. Покупатели ещё не проснулись, но чем раньше вы добавите номера в очередь, тем быстрее вас выдадут покупателям, когда они проснутся.\n\n"
        "🟡 08:00 - 09:00 | Выход первых покупателей. Обычно они берут совсем немного номеров, плавно просыпаются и готовятся к работе.\n\n"
        "🟢 09:00 - 17:00 | Полноценная работа, покупатели в полную силу берут ваши номера.\n\n"
        "🟡 17:00 - 18:00 | Покупатели плавно стопворкают, отпуская ваши номера обратно в очередь, на случай если они потребуются другим покупателям.\n\n"
        "🔴 18:00- 19:00 | Где-то в этом промежутке времени последний покупатель стопворкает, и мы объявляем стопворк.\n\n"
        "💸 22:00 - 05:00 | В этом промежутке времени бот рассылает вам выплаты за день и отчёты.\n\n"
        "Бот и администрация бота всегда указывает время в Московской часовой зоне, UTC+3. Не путайтесь"
    )
    
    try:
        await callback.message.edit_caption(
            caption=rules_text,
            reply_markup=create_rules_keyboard(),
            parse_mode="HTML"
        )
    except:
        try:
            await callback.message.edit_text(
                text=rules_text,
                reply_markup=create_rules_keyboard(),
                parse_mode="HTML"
            )
        except:
            await callback.message.answer(
                text=rules_text,
                reply_markup=create_rules_keyboard(),
                parse_mode="HTML"
            )


@dp.callback_query(F.data == "faq")
async def faq_callback(callback: CallbackQuery):
    if await check_user_blocked(callback.from_user.id):
        return
    
    faq_text = (
        "❓ <b>Часто задаваемые вопросы:</b>\n\n"
        "<b>Вопрос 1: Что такое отвяз?</b>\n\n"
        "Отвяз — это когда номер отвязывается от аккаунта.\n\n"
        "Если отвязал — выплаты не будет, даже если номер простоял всё время.\n\n"
        "<b>Вопрос 2: Как правильно сдавать номер?</b>\n\n"
        "В личке бота выбери «Сдать номер» и отправь номер (10 цифр, , пример: 9191234567) в ответ на сообщение.\n\n"
        "Номер попадёт в очередь, и ты получишь уведомление, когда его возьмут.\n\n"
        "<b>Вопрос 3: Когда выплата?</b>\n\n"
        "Выплаты начисляются ежедневно до 05:00 МСК, если номер отстоял тарифное время ( 60 , 120, 180, 240 минут).\n\n"
        "<b>Вопрос 4: Что такое «отвяз» и как он влияет?</b>\n\n"
        "Если ты отвязал номер, выплаты не будет, даже если он простоял тарифное время.\n\n"
        "Отвязанный номер считается слетевшим! 🚫\n\n"
        "<b>Вопрос 5: Выплаты приходят в личные сообщения в бота</b>"
    )
    
    try:
        await callback.message.edit_caption(
            caption=faq_text,
            reply_markup=create_faq_keyboard(),
            parse_mode="HTML"
        )
    except:
        try:
            await callback.message.edit_text(
                text=faq_text,
                reply_markup=create_faq_keyboard(),
                parse_mode="HTML"
            )
        except:
            await callback.message.answer(
                text=faq_text,
                reply_markup=create_faq_keyboard(),
                parse_mode="HTML"
            )


@dp.callback_query(F.data.startswith("tariff_"))
async def tariff_callback(callback: CallbackQuery, state: FSMContext):
    if await check_user_blocked(callback.from_user.id):
        return

    tariff = callback.data.replace("tariff_", "")
    await state.update_data(tariff=tariff)

    tariff_info = TARIFFS.get(tariff, {})
    price = tariff_info.get('price', 0)
    minutes = tariff_info.get('minutes', 0)

    text_content = (f"<b>Введите номер телефона</b>\n\n"
                    f"┌─ 📋 <b>Выбранный тариф</b>\n"
                    f"├ 🎯 <code>{tariff}</code>\n"
                    f"├ ⏰ <b>Холд:</b> <code>{minutes} минут</code>\n"
                    f"└ 💰 <b>Выплата:</b> <code>{price}$</code>\n\n"
                    f"📝 <b>Форматы ввода:</b>\n"
                    f"├ <code>+79123456789</code>\n"
                    f"├ <code>89123456789</code>\n"
                    f"└ <code>9123456789</code>\n\n"
                    f"<b>Введите ваш номер:</b>")

    try:
        await callback.message.edit_caption(
            caption=text_content,
            reply_markup=create_phone_confirm_keyboard(tariff),
            parse_mode="HTML"
        )
    except:
        try:
            await callback.message.edit_text(
                text=text_content,
                reply_markup=create_phone_confirm_keyboard(tariff),
                parse_mode="HTML"
            )
        except:
            await callback.message.answer(
                text=text_content,
                reply_markup=create_phone_confirm_keyboard(tariff),
                parse_mode="HTML"
            )
    await state.set_state(PhoneState.waiting_phone)


@dp.message(PhoneState.waiting_phone)
async def phone_handler(message: Message, state: FSMContext):
    if await check_user_blocked(message.from_user.id):
        return

    phone = validate_phone(message.text)
    if not phone:
        await message.answer(
            "❌ <b>Неверный формат номера</b>\n\n"
            "📝 <b>Правильные форматы:</b>\n"
            "├ <code>+79123456789</code>\n"
            "├ <code>89123456789</code>\n"
            "└ <code>9123456789</code>\n\n"
            "🔄 <b>Попробуйте еще раз:</b>",
            parse_mode="HTML"
        )
        return

    # Проверяем, не сдает ли пользователь уже этот номер
    if db.check_phone_exists_for_user(message.from_user.id, phone):
        await message.answer(
            "❌ <b>Этот номер уже в очереди или холде</b>\n\n"
            "🔄 <b>Попробуйте другой номер или дождитесь завершения текущего заказа</b>",
            parse_mode="HTML"
        )
        return

    data = await state.get_data()
    tariff = data.get('tariff')
    tariff_info = TARIFFS.get(tariff, {})

    await message.delete()

    try:
        await message.answer(
            f"<b>Проверьте данные номера</b>\n\n"
            f"┌─ 📋 <b>Детали номера</b>\n"
            f"├ 📞 <b>Номер:</b> <code>{phone}</code>\n"
            f"├ 🎯 <b>Тариф:</b> <code>{tariff}</code>\n"
            f"├ ⏰ <b>Холд:</b> <code>{tariff_info.get('minutes', 0)} мин</code>\n"
            f"└ 💰 <b>Выплата:</b> <code>{tariff_info.get('price', 0)}$</code>\n\n"
            f"<b>Все верно?</b>",
            reply_markup=create_confirm_keyboard(phone, tariff),
            parse_mode="HTML"
        )
        await state.update_data(phone=phone)
    except:
        pass


@dp.callback_query(F.data == "confirm_order")
async def confirm_order_callback(callback: CallbackQuery, state: FSMContext):
    if await check_user_blocked(callback.from_user.id):
        return

    data = await state.get_data()
    phone = data.get('phone')
    tariff = data.get('tariff')

    if not phone or not tariff:
        await callback.answer("❌ Ошибка данных", show_alert=True)
        return

    tariff_info = TARIFFS.get(tariff)
    if not tariff_info:
        await callback.answer("❌ Неверный тариф", show_alert=True)
        return

    # Проверяем еще раз количество активных заказов и дублирование номера
    active_count = db.get_user_active_orders_count(callback.from_user.id)
    if active_count >= 5:
        await callback.answer("❌ У вас уже максимум 5 номеров в очереди/холде.", show_alert=True)
        return

    if db.check_phone_exists_for_user(callback.from_user.id, phone):
        await callback.answer("❌ Этот номер уже в очереди или холде!", show_alert=True)
        return

    # Создаем заказ
    order_id = db.add_order(
        callback.from_user.id,
        phone,
        tariff,
        tariff_info['price']
    )

    # Отправляем в админ чат
    admin_text = (
        f"🔔 <b>Новая заявка на холд #{order_id}</b>\n\n"
        f"┌─ 👤 <b>Пользователь</b>\n"
        f"├ 🆔 <code>{callback.from_user.id}</code>\n"
        f"└ 👤 @{callback.from_user.username or 'нет'}\n\n"
        f"┌─ 📱 <b>Детали заказа</b>\n"
        f"├ 📞 <b>Номер:</b> <code>{phone}</code>\n"
        f"├ 🎯 <b>Тариф:</b> <code>{tariff}</code>\n"
        f"├ 💰 <b>Выплата:</b> <code>{tariff_info['price']}$</code>\n"
        f"└ 🔔 <b>Статус:</b> Ожидает код\n\n"
        f"⏰ <b>Время:</b> <code>{datetime.now().strftime('%H:%M:%S')}</code>"
    )

    try:
        await bot.send_message(
            ADMIN_CHAT_ID,
            admin_text,
            reply_markup=create_admin_keyboard(order_id),
            parse_mode="HTML"
        )
    except Exception as e:
        logger.error(f"Ошибка отправки в админ чат: {e}")

    # Исправляем ошибку с edit_caption - используем edit_text вместо
    try:
        await callback.message.edit_text(
            "<b>Номер добавлен в очередь</b>\n\n"
            "┌─ ✅ <b>Статус</b>\n"
            "├ 📤 Отправлено оператору\n"
            "├ ⏳ Ожидайте обработки\n"
            "└ 🔔 Уведомим о статусе\n\n",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔙 Главное меню", callback_data="back_to_main")]
            ]),
            parse_mode="HTML"
        )
    except:
        # Если не удается редактировать, отправляем новое сообщение
        await callback.message.answer(
            "<b>Номер добавлен в очередь</b>\n\n"
            "┌─ ✅ <b>Статус</b>\n"
            "├ 📤 Отправлено оператору\n"
            "├ ⏳ Ожидайте обработки\n"
            "└ 🔔 Уведомим о статусе\n\n",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔙 Главное меню", callback_data="back_to_main")]
            ]),
            parse_mode="HTML"
        )

    await state.clear()


@dp.callback_query(F.data == "profile")
async def profile_callback(callback: CallbackQuery):
    if await check_user_blocked(callback.from_user.id):
        return

    user = db.get_user(callback.from_user.id)
    if not user:
        return

    # Подсчет статистики
    wait_orders = db.get_user_orders(callback.from_user.id, 'wait')
    work_orders = db.get_user_orders(callback.from_user.id, 'in_work')
    completed_orders = db.get_user_orders(callback.from_user.id, 'completed')

    profile_text = (f"👤 <b>Ваш профиль</b>\n\n"
                    f"┌─ 📊 <b>Статистика</b>\n"
                    f"├ 💰 <b>Баланс:</b> <code>{user['balance']:.2f}$</code>\n"
                    f"├ ⏳ <b>В очереди:</b> <code>{len(wait_orders)}</code>\n"
                    f"├ 🔄 <b>В холде:</b> <code>{len(work_orders)}</code>\n"
                    f"└ ✅ <b>Завершено:</b> <code>{len(completed_orders)}</code>\n\n"
                    f" <b>Выберите действие:</b>")

    try:
        await callback.message.edit_caption(
            caption=profile_text,
            reply_markup=create_profile_keyboard(),
            parse_mode="HTML"
        )
    except:
        try:
            await callback.message.edit_text(
                text=profile_text,
                reply_markup=create_profile_keyboard(),
                parse_mode="HTML"
            )
        except:
            await callback.message.answer(
                text=profile_text,
                reply_markup=create_profile_keyboard(),
                parse_mode="HTML"
            )


@dp.callback_query(F.data == "withdraw")
async def withdraw_callback(callback: CallbackQuery, state: FSMContext):
    if await check_user_blocked(callback.from_user.id):
        return

    user = db.get_user(callback.from_user.id)
    if not user or user['balance'] <= 0:
        await callback.answer("❌ Недостаточно средств для вывода", show_alert=True)
        return

    withdraw_text = (f"💰 <b>Вывод средств</b>\n\n"
                     f"┌─ 💎 <b>Доступно к выводу</b>\n"
                     f"└ 💵 <code>{user['balance']:.2f}$</code>\n\n"
                     f"📝 <b>Отправьте ссылку на счет CryptoBot для получения денег:</b>\n")

    try:
        await callback.message.edit_caption(
            caption=withdraw_text,
            reply_markup=create_withdraw_keyboard(),
            parse_mode="HTML"
        )
    except:
        try:
            await callback.message.edit_text(
                text=withdraw_text,
                reply_markup=create_withdraw_keyboard(),
                parse_mode="HTML"
            )
        except:
            await callback.message.answer(
                text=withdraw_text,
                reply_markup=create_withdraw_keyboard(),
                parse_mode="HTML"
            )
    await state.set_state(WithdrawState.waiting_payment_details)


@dp.message(WithdrawState.waiting_payment_details)
async def withdraw_details_handler(message: Message, state: FSMContext):
    if await check_user_blocked(message.from_user.id):
        return

    user = db.get_user(message.from_user.id)
    if not user:
        return

    # Списываем с баланса
    amount = user['balance']
    db.subtract_balance(message.from_user.id, amount)

    # Отправляем заявку админу
    admin_text = (
        f"💰 <b>ЗАЯВКА НА ВЫВОД</b>\n\n"
        f"┌─ 👤 <b>Пользователь</b>\n"
        f"├ 🆔 <code>{message.from_user.id}</code>\n"
        f"└ 👤 @{message.from_user.username or 'нет'}\n\n"
        f"┌─ 💳 <b>Счет</b>\n"
        f"└ <code>{message.text}</code>\n\n"
        f"┌─ 💵 <b>Сумма</b>\n"
        f"└ <code>{amount:.2f}$</code>\n\n"
        f"⏰ <b>Время:</b> <code>{datetime.now().strftime('%H:%M:%S')}</code>"
    )

    try:
        await bot.send_message(ADMIN_CHAT_ID, admin_text, parse_mode="HTML")
    except:
        pass

    await message.answer(
        f"✅ <b>Заявка принята в обработку!</b>\n\n"
        f"┌─ 💰 <b>Детали заявки</b>\n"
        f"├ 💵 <b>Сумма:</b> <code>{amount:.2f}$</code>\n"
        f"└ ⏰ <b>Время:</b> До 24 часов\n\n"
        f"🔔 <b>Ожидайте выплаты!</b>",
        reply_markup=create_main_keyboard(),
        parse_mode="HTML"
    )
    await state.clear()


@dp.callback_query(F.data == "report")
async def report_callback(callback: CallbackQuery):
    if await check_user_blocked(callback.from_user.id):
        return

    report_menu_text = ("📊 <b>Выберите период для отчета</b>\n\n"
                        "<b>Выберите тип отчета:</b>")

    try:
        await callback.message.edit_caption(
            caption=report_menu_text,
            reply_markup=create_report_keyboard(),
            parse_mode="HTML"
        )
    except:
        try:
            await callback.message.edit_text(
                text=report_menu_text,
                reply_markup=create_report_keyboard(),
                parse_mode="HTML"
            )
        except:
            await callback.message.answer(
                text=report_menu_text,
                reply_markup=create_report_keyboard(),
                parse_mode="HTML"
            )


@dp.callback_query(F.data == "back_to_main")
async def back_to_main_callback(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    
    # Проверяем тип сообщения и обрабатываем соответственно
    if callback.message.photo:
        # Если сообщение с фото, редактируем caption
        try:
            await callback.message.edit_caption(
                caption=f"🎉 <b>Добро пожаловать в Madara Rent!</b>\n\n"
                        f"🔗 <a href='{CHANNEL_LINK}'>Наш канал</a> | 👤 <a href='{OWNER_LINK}'>Владелец</a>",
                reply_markup=create_main_keyboard(),
                parse_mode="HTML"
            )
        except:
            # Если не удалось отредактировать, удаляем и отправляем новое с фото
            try:
                await callback.message.delete()
                await callback.message.answer_photo(
                    photo=WELCOME_PHOTO,
                    caption=f"🎉 <b>Добро пожаловать в Madara Rent!</b>\n\n"
                            f"🔗 <a href='{CHANNEL_LINK}'>Наш канал</a> | 👤 <a href='{OWNER_LINK}'>Владелец</a>",
                    reply_markup=create_main_keyboard(),
                    parse_mode="HTML"
                )
            except:
                # В крайнем случае отправляем текстовое сообщение
                await callback.message.answer(
                    f"🎉 <b>Добро пожаловать в Madara Rent!</b>\n\n"
                    f"🔗 <a href='{CHANNEL_LINK}'>Наш канал</a> | 👤 <a href='{OWNER_LINK}'>Владелец</a>",
                    reply_markup=create_main_keyboard(),
                    parse_mode="HTML"
                )
    else:
        # Если текстовое сообщение
        try:
            await callback.message.edit_text(
                f"🎉 <b>Добро пожаловать в Madara Rent!</b>\n\n"
                f"🔗 <a href='{CHANNEL_LINK}'>Наш канал</a> | 👤 <a href='{OWNER_LINK}'>Владелец</a>",
                reply_markup=create_main_keyboard(),
                parse_mode="HTML"
            )
        except:
            # Если не удалось отредактировать, отправляем новое с фото
            try:
                await callback.message.delete()
                await callback.message.answer_photo(
                    photo=WELCOME_PHOTO,
                    caption=f"🎉 <b>Добро пожаловать в Madara Rent!</b>\n\n"
                            f"🔗 <a href='{CHANNEL_LINK}'>Наш канал</a> | 👤 <a href='{OWNER_LINK}'>Владелец</a>",
                    reply_markup=create_main_keyboard(),
                    parse_mode="HTML"
                )
            except:
                await callback.message.answer(
                    f"🎉 <b>Добро пожаловать в Madara Rent!</b>\n\n"
                    f"🔗 <a href='{CHANNEL_LINK}'>Наш канал</a> | 👤 <a href='{OWNER_LINK}'>Владелец</a>",
                    reply_markup=create_main_keyboard(),
                    parse_mode="HTML"
                )


# Админские callback'и
@dp.callback_query(F.data.startswith("send_code_"))
async def send_code_callback(callback: CallbackQuery, state: FSMContext):
    if callback.message.chat.id != ADMIN_CHAT_ID:
        return

    order_id = int(callback.data.split("_")[2])
    order = db.get_order(order_id)

    if not order:
        await callback.answer("Заказ не найден")
        return

    await callback.message.reply(
        f"📨 <b>Отправка кода</b>\n\n"
        f"┌─ 📱 <b>Заказ #{order_id}</b>\n"
        f"├ 📞 <b>Номер:</b> <code>{order['phone_number']}</code>\n"
        f"└ 👤 <b>Пользователь:</b> <code>{order['user_id']}</code>\n\n"
        f"📝 <b>Отправьте код в ответ на это сообщение</b>\n\n"
        f"💡 <b>Можно отправить текстом или фото</b>",
        parse_mode="HTML"
    )

    await state.update_data(waiting_code_for_order=order_id)
    await state.set_state(CodeState.waiting_code)


@dp.message(CodeState.waiting_code)
async def code_handler(message: Message, state: FSMContext):
    if message.chat.id != ADMIN_CHAT_ID:
        return

    if not message.reply_to_message:
        return

    data = await state.get_data()
    order_id = data.get('waiting_code_for_order')

    if not order_id:
        return

    order = db.get_order(order_id)
    if not order:
        return

    # Удаляем сообщения
    await message.delete()
    await message.reply_to_message.delete()

    # Отмечаем код как отправленный
    db.mark_code_sent(order_id)

    # Отправляем код пользователю
    if message.photo:
        # Код в виде фото
        await bot.send_photo(
            order['user_id'],
            message.photo[-1].file_id,
            caption=f"📨 <b>Код для входа получен</b>\n\n"
                    f"┌─ 📱 <b>Информация</b>\n"
                    f"├ 📞 <b>Номер:</b> <code>{order['phone_number']}</code>\n"
                    f"├ 🖼️ <b>Код:</b> В прикрепленном фото\n"
                    f"└ ⏰ <b>Время:</b> 120 секунд на ввод\n\n"
                    f"⚠️ <b>После истечения времени номер будет отменен!</b>\n\n"
                    f"✅ <b>После ввода кода нажмите кнопку ниже</b>",
            reply_markup=create_user_code_keyboard(),
            parse_mode="HTML"
        )
    else:
        # Код в тексте
        await bot.send_message(
            order['user_id'],
            f"📨 <b>Код для входа получен</b>\n\n"
            f"┌─ 📱 <b>Информация</b>\n"
            f"├ 📞 <b>Номер:</b> <code>{order['phone_number']}</code>\n"
            f"├ 🔐 <b>Код:</b> <code>{message.text}</code>\n"
            f"└ ⏰ <b>Время:</b> 120 секунд на ввод\n\n"
            f"⚠️ <b>После истечения времени номер будет отменен!</b>\n\n"
            f"✅ <b>После ввода кода нажмите кнопку ниже</b>",
            reply_markup=create_user_code_keyboard(),
            parse_mode="HTML"
        )

    await state.clear()


@dp.callback_query(F.data == "entered_code")
async def entered_code_callback(callback: CallbackQuery):
    if await check_user_blocked(callback.from_user.id):
        return

    # Удаляем старое сообщение и отправляем новое
    try:
        await callback.message.delete()
    except:
        pass
    
    await callback.message.answer(
        f"<b>Код введен успешно</b>\n\n"
        f"┌─ 📋 <b>Статус</b>\n"
        f"├ 📤 Уведомление отправлено оператору\n"
        f"├ ⏳ Ожидайте перевода в холд\n"
        f"└ 🔔 Уведомим о статусе\n\n"
        f"💡 <b>Обычно проверка занимает 1-3 минуты</b>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Главное меню", callback_data="back_to_main")]
        ]),
        parse_mode="HTML"
    )

    # Отправляем уведомление в админ чат
    try:
        await bot.send_message(
            ADMIN_CHAT_ID,
            f"✅ <b>Пользователь вел код</b>\n\n"
            f"┌─ 👤 <b>Пользователь</b>\n"
            f"├ 🆔 <code>{callback.from_user.id}</code>\n"
            f"└ 👤 @{callback.from_user.username or 'нет'}\n\n"
            f"🔍 <b>Проверьте вход и переведите в работу!</b>\n"
            f"⏰ <b>Время:</b> <code>{datetime.now().strftime('%H:%M:%S')}</code>",
            parse_mode="HTML"
        )
    except:
        pass


@dp.callback_query(F.data.startswith("to_work_"))
async def to_work_callback(callback: CallbackQuery):
    if callback.message.chat.id != ADMIN_CHAT_ID:
        return

    order_id = int(callback.data.split("_")[2])
    order = db.get_order(order_id)

    if not order:
        await callback.answer("Заказ не найден")
        return

    # Обновляем статус заказа
    db.update_order_status(order_id, 'in_work')

    tariff_info = TARIFFS.get(order['tariff'], {})

    # Обновляем сообщение в админ чате
    admin_text = (
        f"🚀 <b>Номер переведен в работу</b>\n\n"
        f"┌─ 📋 <b>Заказ #{order_id}</b>\n"
        f"├ 📞 <b>Номер:</b> <code>{order['phone_number']}</code>\n"
        f"├ 🎯 <b>Тариф:</b> <code>{order['tariff']}</code>\n"
        f"├ ⏰ <b>Холд:</b> <code>{tariff_info.get('minutes', 0)} мин</code>\n"
        f"└ 💰 <b>Выплата:</b> <code>{order['price']}$</code>\n\n"
        f"<b>Холд запущен</b> <code>{datetime.now().strftime('%H:%M:%S')}</code>"
    )

    await callback.message.edit_text(admin_text, parse_mode="HTML")

    # Уведомляем пользователя
    try:
        await bot.send_message(
            order['user_id'],
            f"🚀 <b>Номер переведен в работу!</b>\n\n"
            f"┌─ 📱 <b>Детали холда</b>\n"
            f"├ 📞 <b>Номер:</b> <code>{order['phone_number']}</code>\n"
            f"├ 🎯 <b>Тариф:</b> <code>{order['tariff']}</code>\n"
            f"├ ⏰ <b>Длительность:</b> <code>{tariff_info.get('minutes', 0)} мин</code>\n"
            f"└ 💰 <b>Выплата:</b> <code>{order['price']}$</code>\n\n"
            f"🔥 <b>Холд начался</b>\n\n"
            f"📊 <b>Следите за статусом в профиле</b>",
            parse_mode="HTML"
        )
    except:
        pass

    # Запускаем таймер холда
    timer_task = asyncio.create_task(start_hold_timer(order_id))
    active_timers[order_id] = timer_task


@dp.callback_query(F.data.startswith("skip_"))
async def skip_callback(callback: CallbackQuery):
    if callback.message.chat.id != ADMIN_CHAT_ID:
        return

    order_id = int(callback.data.split("_")[1])
    order = db.get_order(order_id)

    if not order:
        await callback.answer("Заказ не найден")
        return

    # Удаляем заказ или помечаем как пропущенный
    db.update_order_status(order_id, 'canceled')

    await callback.message.edit_text(
        f"⏭️ <b>Номер слетел или пропущен оператором</b>\n\n"
        f"┌─ 📋 <b>Заказ #{order_id}</b>\n"
        f"├ 📞 <b>Номер:</b> <code>{order['phone_number']}</code>\n"
        f"└ ❌ <b>Статус:</b> Пропущен\n\n"
        f"⏰ <b>Время:</b> <code>{datetime.now().strftime('%H:%M:%S')}</code>",
        parse_mode="HTML"
    )

    # Уведомляем пользователя
    try:
        await bot.send_message(
            order['user_id'],
            f"<b>Номер помечен как слетевший</b>\n\n"
            f"┌─ 📱 <b>Информация</b>\n"
            f"├ 📞 <b>Номер:</b> <code>{order['phone_number']}</code>\n"
            f"├ 📋 <b>Тариф:</b> <code>{order['tariff']}</code>\n"
            f"└ ❌ <b>Статус:</b> Отменен\n\n"
            f"🔄 <b>Попробуйте сдать другой номер</b>",
            parse_mode="HTML"
        )
    except:
        pass


@dp.callback_query(F.data.startswith("block_"))
async def block_callback(callback: CallbackQuery):
    if callback.message.chat.id != ADMIN_CHAT_ID:
        return

    order_id = int(callback.data.split("_")[1])
    order = db.get_order(order_id)

    if not order:
        await callback.answer("Заказ не найден")
        return

    # Блокируем пользователя
    db.block_user(order['user_id'])
    db.update_order_status(order_id, 'blocked')

    await callback.message.edit_text(
        f"🚫 <b>ПОЛЬЗОВАТЕЛЬ ЗАБЛОКИРОВАН</b>\n\n"
        f"┌─ 👤 <b>Заблокированный</b>\n"
        f"├ 🆔 <code>{order['user_id']}</code>\n"
        f"└ 📞 <code>{order['phone_number']}</code>\n\n"
        f"⏰ <b>Время:</b> <code>{datetime.now().strftime('%H:%M:%S')}</code>",
        parse_mode="HTML"
    )


# Обработчики отчетов
@dp.callback_query(F.data.startswith("report_"))
async def report_handler(callback: CallbackQuery):
    if await check_user_blocked(callback.from_user.id):
        return

    data_parts = callback.data.split("_")
    
    if len(data_parts) == 4 and data_parts[1] == "page":
        # Это пагинация: report_page_type_page_number
        report_type = data_parts[2]
        page = int(data_parts[3])
    else:
        # Обычный запрос отчета
        report_type = data_parts[1]
        page = 0

    user_id = callback.from_user.id
    orders = []

    if report_type == "today":
        # Заказы за сегодня
        with sqlite3.connect(db.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT * FROM orders 
                WHERE user_id = ? AND date(created_at) = date('now', 'localtime')
                ORDER BY created_at DESC
            ''', (user_id,))
            orders = cursor.fetchall()

    elif report_type == "week":
        # Заказы за неделю
        with sqlite3.connect(db.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT * FROM orders 
                WHERE user_id = ? AND created_at >= datetime('now', '-7 days', 'localtime')
                ORDER BY created_at DESC
            ''', (user_id,))
            orders = cursor.fetchall()

    elif report_type == "all":
        # Все заказы
        orders = db.get_user_orders(user_id)

    elif report_type == "successful":
        # Успешные заказы
        orders = db.get_user_orders(user_id, 'completed')

    elif report_type == "failed":
        # Слетевшие заказы
        orders = db.get_user_orders(user_id, 'canceled')

    if not orders:
        await callback.answer("📊 Нет данных для отображения", show_alert=True)
        return

    # Пагинация
    items_per_page = 10
    total_pages = (len(orders) - 1) // items_per_page + 1
    
    # Проверяем границы страниц
    if page < 0:
        page = 0
    elif page >= total_pages:
        page = total_pages - 1

    start_idx = page * items_per_page
    end_idx = start_idx + items_per_page
    page_orders = orders[start_idx:end_idx]

    # Формируем отчет
    report_title = get_report_title(report_type)
    report_text = f"📊 <b>Отчет: {report_title}</b>\n\n"

    total_earned = 0

    for i, order in enumerate(page_orders, start_idx + 1):
        status_emoji = get_status_emoji(order[5])  # status
        created_date = order[6].split()[0] if order[6] else "Неизвестно"

        # Подсчет заработка для всех заказов (не только на странице)
        if order[5] == 'completed':
            total_earned += order[4]

        # Информация о холде для активных заказов
        hold_info = ""
        if order[5] == 'in_work':
            order_dict = {
                'status': order[5],
                'work_started_at': order[9],
                'tariff': order[3]
            }
            remaining = get_remaining_hold_time(order_dict)
            if remaining:
                hold_info = f" ({remaining})"

        report_text += (
            f"<b>{i}.</b> {status_emoji} <b>#{order[0]}</b>\n"
            f"├ 📞 <code>{order[2]}</code>\n"
            f"├ 🎯 <code>{order[3]}</code>{hold_info}\n"
            f"├ 💰 <code>{order[4]}$</code>\n"
            f"└ 📅 <code>{created_date}</code>\n\n"
        )

    # Подсчитываем общий заработок для всех заказов
    total_earned_all = sum(order[4] for order in orders if order[5] == 'completed')

    # Добавляем итоги
    report_text += f"┌─ 📈 <b>Итоги</b>\n"
    report_text += f"├ 📊 <b>Всего заказов:</b> <code>{len(orders)}</code>\n"
    report_text += f"└ 💰 <b>Заработано:</b> <code>{total_earned_all:.2f}$</code>\n\n"

    if total_pages > 1:
        report_text += f"📄 <b>Страница {page + 1} из {total_pages}</b>"

    # Создаем клавиатуру
    keyboard = InlineKeyboardBuilder()

    # Пагинация
    if total_pages > 1:
        # Кнопка "Назад"
        if page > 0:
            keyboard.add(InlineKeyboardButton(text="◀️", callback_data=f"report_page_{report_type}_{page - 1}"))
        else:
            keyboard.add(InlineKeyboardButton(text="◀️", callback_data="disabled"))
        
        # Информация о странице
        keyboard.add(InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="disabled"))
        
        # Кнопка "Вперед"
        if page < total_pages - 1:
            keyboard.add(InlineKeyboardButton(text="▶️", callback_data=f"report_page_{report_type}_{page + 1}"))
        else:
            keyboard.add(InlineKeyboardButton(text="▶️", callback_data="disabled"))
        
        keyboard.adjust(3)

    keyboard.add(InlineKeyboardButton(text="🔙 К отчетам", callback_data="report"))
    keyboard.add(InlineKeyboardButton(text="🏠 Главное меню", callback_data="back_to_main"))
    keyboard.adjust(1)

    try:
        await callback.message.edit_caption(
            caption=report_text,
            reply_markup=keyboard.as_markup(),
            parse_mode="HTML"
        )
    except:
        # Если не удается отредактировать caption, пробуем edit_text
        try:
            await callback.message.edit_text(
                text=report_text,
                reply_markup=keyboard.as_markup(),
                parse_mode="HTML"
            )
        except:
            # В крайнем случае отправляем новое сообщение
            try:
                await callback.message.delete()
            except:
                pass
            await callback.message.answer(
                text=report_text,
                reply_markup=keyboard.as_markup(),
                parse_mode="HTML"
            )


def get_report_title(report_type: str) -> str:
    titles = {
        "today": "Сегодня",
        "week": "За неделю",
        "all": "За все время",
        "successful": "Успешные",
        "failed": "Слетевшие"
    }
    return titles.get(report_type, "Неизвестно")


def get_status_emoji(status: str) -> str:
    emojis = {
        "wait": "⏳",
        "in_work": "🔄",
        "completed": "✅",
        "canceled": "❌",
        "skipped": "⏭️",
        "blocked": "🚫"
    }
    return emojis.get(status, "❓")


# Обработчик для отключенных кнопок
@dp.callback_query(F.data == "disabled")
async def disabled_callback(callback: CallbackQuery):
    await callback.answer()


# Обновление статуса завершенных заказов
@dp.callback_query(F.data.startswith("update_completed_"))
async def update_completed_callback(callback: CallbackQuery):
    if callback.message.chat.id != ADMIN_CHAT_ID:
        return

    order_id = int(callback.data.split("_")[2])
    order = db.get_order(order_id)

    if not order:
        await callback.answer("Заказ не найден")
        return

    # Останавливаем таймер если есть
    if order_id in active_timers:
        active_timers[order_id].cancel()
        del active_timers[order_id]

    # Переводим в статус завершен
    db.update_order_status(order_id, 'completed')
    db.add_balance(order['user_id'], order['price'])

    await callback.message.edit_text(
        f"✅ <b>ЗАКАЗ ЗАВЕРШЕН ВРУЧНУЮ</b>\n\n"
        f"┌─ 📋 <b>Заказ #{order_id}</b>\n"
        f"├ 📞 <b>Номер:</b> <code>{order['phone_number']}</code>\n"
        f"├ 💰 <b>Выплачено:</b> <code>{order['price']}$</code>\n"
        f"└ ✅ <b>Статус:</b> Завершен\n\n"
        f"⏰ <b>Время:</b> <code>{datetime.now().strftime('%H:%M:%S')}</code>",
        parse_mode="HTML"
    )

    # Уведомляем пользователя
    try:
        await bot.send_message(
            order['user_id'],
            f"🎉 <b>Номер завершен досрочно!</b>\n\n"
            f"┌─ 📱 <b>Информация о заказе</b>\n"
            f"├ 📞 <b>Номер:</b> <code>{order['phone_number']}</code>\n"
            f"├ 📋 <b>Тариф:</b> <code>{order['tariff']}</code>\n"
            f"└ 💰 <b>Зачислено:</b> <code>{order['price']}$</code>\n\n"
            f"💎 <b>Средства добавлены на ваш баланс!</b>",
            parse_mode="HTML"
        )
    except:
        pass


# Запуск бота
async def main():
    logger.info("🚀 Запуск Madara Rent Bot...")

    # Пропускаем все накопившиеся апдейты
    await bot.delete_webhook(drop_pending_updates=True)

    # Запускаем поллинг
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("⏹️ Бот остановлен пользователем")
    except Exception as e:
        logger.error(f"💥 Ошибка при запуске бота: {e}")