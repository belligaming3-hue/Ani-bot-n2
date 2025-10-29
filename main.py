import telebot
from telebot import types
import sqlite3
from datetime import datetime, timedelta, date
import logging
import re  # Kanal o'chirish uchun regex qo'shildi
from io import StringIO  # TXT fayl uchun

# Logging sozlash
logging.basicConfig(level=logging.INFO)

# Bot tokenini o'zingiznikiga almashtiring
BOT_TOKEN = '8256673142:AAEgCqIzLlFtmgLQYx4JvGtjRkRdUBlnx5k'
bot = telebot.TeleBot(BOT_TOKEN)

# Ma'lumotlar bazasini yaratish
DB_NAME = 'anime_bot.db'

# Date adapterlari (Python 3.12 uchun)
def adapt_date_iso(val):
    return val.isoformat()

def convert_date(val):
    return date.fromisoformat(val.decode())

sqlite3.register_adapter(date, adapt_date_iso)
sqlite3.register_converter("date", convert_date)

def init_db():
    conn = sqlite3.connect(DB_NAME, detect_types=sqlite3.PARSE_DECLTYPES)
    cursor = conn.cursor()
    
    # Foydalanuvchilar jadvali
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            join_date DATE,
            subscribed BOOLEAN DEFAULT 0
        )
    ''')
    
    # subscribed ustunini qo'shish agar mavjud bo'lmasa
    cursor.execute("PRAGMA table_info(users)")
    columns = [row[1] for row in cursor.fetchall()]
    if 'subscribed' not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN subscribed BOOLEAN DEFAULT 0")
        logging.info("Subscribed ustuni qo'shildi.")
    
    # Adminlar jadvali
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS admins (
            admin_id INTEGER PRIMARY KEY
        )
    ''')
    
    # Kanallar uchun jadval yaratish (yangi struktura: title va invite_link qo'shildi)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS channels (
            channel_id INTEGER PRIMARY KEY,
            link TEXT,
            title TEXT,
            invite_link TEXT
        )
    ''')
    
    # Anime jadvali: kod, nom, fasllar soni, yuklash vaqti, sarlavha, sarlavha_rasmi
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS animes (
            code TEXT PRIMARY KEY,
            name TEXT,
            seasons_count INTEGER,
            upload_date DATE,
            header TEXT DEFAULT '',
            header_image_file_id TEXT DEFAULT ''
        )
    ''')
    
    # seasons_count ustunini qo'shish agar mavjud bo'lmasa
    cursor.execute("PRAGMA table_info(animes)")
    columns = [row[1] for row in cursor.fetchall()]
    if 'seasons_count' not in columns:
        cursor.execute("ALTER TABLE animes ADD COLUMN seasons_count INTEGER DEFAULT 1")
        logging.info("Seasons_count ustuni qo'shildi.")
    
    # header ustunini qo'shish
    if 'header' not in columns:
        cursor.execute("ALTER TABLE animes ADD COLUMN header TEXT DEFAULT ''")
        logging.info("Header ustuni qo'shildi.")
    
    # header_image_file_id ustunini qo'shish
    if 'header_image_file_id' not in columns:
        cursor.execute("ALTER TABLE animes ADD COLUMN header_image_file_id TEXT DEFAULT ''")
        logging.info("Header_image_file_id ustuni qo'shildi.")
    
    # Anime fasllari: kod, fasl raqami, qismlar soni
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS anime_seasons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT,
            season_num INTEGER,
            parts_count INTEGER,
            FOREIGN KEY (code) REFERENCES animes (code)
        )
    ''')
    
    # Anime qismlari: kod, fasl raqami, qism raqami, file_id, caption
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS anime_parts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT,
            season_num INTEGER,
            part_num INTEGER,
            file_id TEXT,
            caption TEXT,
            FOREIGN KEY (code) REFERENCES animes (code)
        )
    ''')
    
    # season_num ustunini qo'shish agar mavjud bo'lmasa
    cursor.execute("PRAGMA table_info(anime_parts)")
    columns = [row[1] for row in cursor.fetchall()]
    if 'season_num' not in columns:
        cursor.execute("ALTER TABLE anime_parts ADD COLUMN season_num INTEGER")
        logging.info("Season_num ustuni qo'shildi to anime_parts.")
    
    # Oylik va haftalik statistika uchun foydalanuvchi faolligi
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            activity_date DATE,
            FOREIGN KEY (user_id) REFERENCES users (user_id)
        )
    ''')
    
    # Dastlabki adminni qo'shish
    default_admin = 5668810530
    cursor.execute('INSERT OR IGNORE INTO admins (admin_id) VALUES (?)', (default_admin,))
    
    # Dastlabki kanal qo'shish (agar kerak bo'lsa, chat_id va link bilan)
    # Misol: default_channel_id = -1001234567890  # Kanal chat_id
    # default_link = '@AniRude1'
    # cursor.execute('INSERT OR IGNORE INTO channels (channel_id, link) VALUES (?, ?)', (default_channel_id, default_link))
    
    conn.commit()
    conn.close()

init_db()

# Kanallar bilan bog'liq funksiyalar
def add_channel(channel_id, link, title, invite_link=''):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('INSERT OR IGNORE INTO channels (channel_id, link, title, invite_link) VALUES (?, ?, ?, ?)', (channel_id, link, title, invite_link))
    conn.commit()
    conn.close()

def delete_channel_by_identifier(identifier):
    """Kanalni ID, @username yoki link bilan o'chirish"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Agar ID bo'lsa
    if identifier.isdigit() or (identifier.startswith('-') and identifier[1:].isdigit()):
        channel_id = int(identifier)
        cursor.execute('DELETE FROM channels WHERE channel_id=?', (channel_id,))
    else:
        # @username yoki link bo'lsa, get_chat bilan topish
        try:
            chat = bot.get_chat(identifier)
            channel_id = chat.id
            cursor.execute('DELETE FROM channels WHERE channel_id=?', (channel_id,))
        except:
            # Agar topilmasa, link bo'yicha qidirish
            cursor.execute('DELETE FROM channels WHERE link=? OR invite_link=?', (identifier, identifier))
    
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return deleted

def get_channels():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT channel_id, link, title, invite_link FROM channels')
    channels = cursor.fetchall()
    conn.close()
    return channels

def get_unsubscribed_channels(bot: telebot.TeleBot, user_id):
    """Faqat obuna bo'lmagan kanallarni qaytarish"""
    all_channels = get_channels()
    unsubscribed = []
    for ch in all_channels:
        channel_id, link, title, invite_link = ch
        try:
            status = bot.get_chat_member(channel_id, user_id).status
            if status in ['left', 'kicked']:
                unsubscribed.append((channel_id, link, title, invite_link))
        except Exception:
            # Private kanal bo'lsa, invite_link orqali so'rov yuborgan deb hisoblamaymiz, lekin tekshirish uchun obuna talab qilamiz
            unsubscribed.append((channel_id, link, title, invite_link))
    return unsubscribed

def check_subscriptions(bot: telebot.TeleBot, user_id):
    """Obuna tekshirish: private uchun ham get_chat_member ishlatish (so'rov yuborgan bo'lsa ham, a'zo bo'lmaguncha False)"""
    unsubscribed = get_unsubscribed_channels(bot, user_id)
    if unsubscribed:
        # Birinchi obuna bo'lmagan kanalni qaytarish
        missing = unsubscribed[0]
        title = missing[2] or missing[1]
        return False, title
    return True, None

# Foydalanuvchini bazaga qo'shish va faollik qo'shish
def add_user(user_id, username, first_name):
    conn = sqlite3.connect(DB_NAME, detect_types=sqlite3.PARSE_DECLTYPES)
    cursor = conn.cursor()
    cursor.execute('INSERT OR IGNORE INTO users (user_id, username, first_name, join_date, subscribed) VALUES (?, ?, ?, ?, 0)',
                   (user_id, username, first_name, date.today()))
    cursor.execute('INSERT OR IGNORE INTO user_activity (user_id, activity_date) VALUES (?, ?)',
                   (user_id, date.today()))
    conn.commit()
    conn.close()

# Admin tekshirish
def is_admin(user_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM admins WHERE admin_id = ?', (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result is not None

# Foydalanuvchilarga xabar yuborish (admin uchun, markup bilan)
def send_broadcast_message(text, markup=None, admin_id=None):
    if not is_admin(admin_id):
        return False
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT user_id FROM users WHERE subscribed = 1')
    users = [row[0] for row in cursor.fetchall()]
    conn.close()
    
    success_count = 0
    for user_id in users:
        try:
            bot.send_message(user_id, text, reply_markup=markup, parse_mode='HTML')
            success_count += 1
        except Exception as e:
            logging.error(f"Xabar yuborish xatosi {user_id}: {e}")
    return success_count

# Xavfsiz edit_message_text - duplicate yuborishni oldini olish uchun, yangi xabar yuborishda oldingi delete qilish
def safe_edit_message_text(bot, text, chat_id, message_id, reply_markup=None, parse_mode=None):
    try:
        bot.edit_message_text(text, chat_id, message_id, reply_markup=reply_markup, parse_mode=parse_mode)
    except telebot.apihelper.ApiTelegramException as e:
        if e.error_code == 400 and ("message is not modified" in e.description or "message can't be edited" in e.description):
            pass  # O'zgarish yo'q, e'tiborsiz qoldirish - duplicate bo'lmaydi
        elif e.error_code == 400 and "message to edit not found" in e.description:
            # Topilmasa, yangi yuborish, lekin oldingi delete qilishga urinmaslik
            bot.send_message(chat_id, text, reply_markup=reply_markup, parse_mode=parse_mode)
        else:
            raise e

# Xavfsiz delete_message
def safe_delete_message(bot, chat_id, message_id):
    try:
        bot.delete_message(chat_id, message_id)
    except telebot.apihelper.ApiTelegramException as e:
        if e.error_code == 400 and ("message to delete not found" in e.description or "message can't be deleted" in e.description):
            pass  # Topilmadi, e'tiborsiz qoldir
        else:
            raise e

# Pagination uchun callback data
def get_pagination_callback(code, season_num, page):
    return f"pag_{code}_{season_num}_{page}"

# /namuna komandasi - TXT fayl yuborish
@bot.message_handler(commands=['namuna'])
def namuna_handler(message):
    if not is_admin(message.from_user.id):
        bot.send_message(message.chat.id, "<b>❌ Admin huquqi kerak!</b>", parse_mode='HTML')
        return
    sample = """📢 Xabar matnini kiriting (HTML formatida):

Namuna:
Salom! Bu qalin va kursiv matn.
Kod: ABC123
Monospaced matn
Underline
Strike
Spoiler
Link

Yoki oddiy matn yozing."""
    # TXT fayl yaratish
    file_io = StringIO(sample)
    bot.send_document(message.chat.id, document=types.InputFile(file_io, 'namuna.txt'), caption="📝 Broadcast namunasi TXT fayl sifatida")

# /start komandasi (deep link bilan) - Kanallar inline tugmalarda
@bot.message_handler(commands=['start'])
def start_handler(message):
    user_id = message.from_user.id
    username = message.from_user.username
    first_name = message.from_user.first_name
    add_user(user_id, username, first_name)
    
    if len(message.text.split()) > 1:
        # Deep link: kod bilan start
        code = message.text.split()[1]
        subscribed, missing_channel = check_subscriptions(bot, user_id)
        if subscribed:
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute('UPDATE users SET subscribed = 1 WHERE user_id = ?', (user_id,))
            # Anime sarlavhasi va ma'lumotlarini olish
            cursor.execute('SELECT name, seasons_count, header, header_image_file_id FROM animes WHERE code = ?', (code,))
            anime = cursor.fetchone()
            conn.commit()
            if anime:
                name, seasons_count, header, header_image_file_id = anime
                markup = types.InlineKeyboardMarkup(row_width=1)
                markup.add(types.InlineKeyboardButton("📥 Yuklab olish", callback_data=f"download_{code}"))
                if header_image_file_id:
                    bot.send_photo(message.chat.id, header_image_file_id, caption=header or f"<b>🎌 Anime: {code}</b>", reply_markup=markup, parse_mode='HTML')
                elif header:
                    bot.send_message(message.chat.id, header, reply_markup=markup, parse_mode='HTML')
                else:
                    text = f"<b>🎌 Anime: {code}</b>\n<i>Qaysi faslni koʻrmoqchisiz?</i>"
                    markup = types.InlineKeyboardMarkup(row_width=1)
                    for s in range(1, seasons_count + 1):
                        markup.add(types.InlineKeyboardButton(f"📺 Fasl {s}", callback_data=f"season_{code}_{s}"))
                    bot.send_message(message.chat.id, text, reply_markup=markup, parse_mode='HTML')
            conn.close()
            return
        else:
            # Obuna talab qilish
            show_subscription_prompt(message.chat.id, None, missing_channel, user_id)
            return
    else:
        # Oddiy start
        subscribed, missing_channel = check_subscriptions(bot, user_id)
        if subscribed:
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute('UPDATE users SET subscribed = 1 WHERE user_id = ?', (user_id,))
            conn.commit()
            conn.close()
            
            greeting = f"<b>👋 Assalomu aleykum, {first_name}!</b>\n\n<i>Bu botda hamma turdagi animelar mavjud. Iltimos, anime kodini kiriting.</i>\n📢 <b>Kodlar bor kanalga kiring yoki admin bilan bogʻlaning.</b>"
            
            markup = types.InlineKeyboardMarkup(row_width=1)
            markup.add(
                types.InlineKeyboardButton("🔑 Kod kiritish", callback_data="enter_code"),
                types.InlineKeyboardButton("📺 Kodlar Kanali", url="https://t.me/AniRude1"),
                types.InlineKeyboardButton("👨‍💼 Admin bilan bogʻlanish", url="https://t.me/rude_lxz")
            )
            
            bot.send_message(message.chat.id, greeting, reply_markup=markup, parse_mode='HTML')
        else:
            show_subscription_prompt(message.chat.id, None, missing_channel, user_id)

def show_subscription_prompt(chat_id, message_id, missing_channel=None, user_id=None):
    if user_id is None:
        logging.error("User ID topilmadi show_subscription_prompt da")
        return
    unsubscribed = get_unsubscribed_channels(bot, user_id)
    text = f"<b>🔒 Majburiy obuna!</b>\n\n<i>Barcha kanallarga obuna boʻling.</i>\n\nObuna boʻlgandan keyin /start ni qayta bosing."
    
    markup = types.InlineKeyboardMarkup(row_width=1)
    # Har bir kanal uchun alohida tugma (title bilan, obuna bo'lmaganlar)
    for ch in unsubscribed:
        channel_id, link, title, invite_link = ch
        if invite_link:  # Private
            markup.add(types.InlineKeyboardButton(f"📢 {title} (Private)", url=invite_link))
        else:  # Public
            markup.add(types.InlineKeyboardButton(f"📢 {title}", url=f"https://t.me/{link[1:]}"))  # @ belgisini olib tashlash
    markup.add(
        types.InlineKeyboardButton("✅ Tekshirish", callback_data="check_sub")
    )
    
    if message_id:
        safe_edit_message_text(bot, text, chat_id, message_id, reply_markup=markup, parse_mode='HTML')
    else:
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode='HTML')

# Callback query handler
@bot.callback_query_handler(func=lambda call: True)
def callback_query(call):
    user_id = call.from_user.id
    add_user(user_id, call.from_user.username, call.from_user.first_name)  # Faollik yangilash
    
    if call.data == "check_sub":
        subscribed, missing_channel = check_subscriptions(bot, user_id)
        if subscribed:
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute('UPDATE users SET subscribed = 1 WHERE user_id = ?', (user_id,))
            conn.commit()
            conn.close()
            bot.answer_callback_query(call.id, "✅ Obuna tasdiqlandi! Endi botdan foydalanish.")
            # Start ni qayta ishga tushirish
            markup = types.InlineKeyboardMarkup(row_width=1)
            markup.add(
                types.InlineKeyboardButton("🔑 Kod kiritish", callback_data="enter_code"),
                types.InlineKeyboardButton("📺 Kodlar Kanali", url="https://t.me/AniRude1"),
                types.InlineKeyboardButton("👨‍💼 Admin bilan bogʻlanish", url="https://t.me/rude_lxz")
            )
            safe_edit_message_text(bot, f"<b>👋 Assalomu aleykum, {call.from_user.first_name}!</b>\n\n<i>Bu botda hamma turdagi animelar mavjud. Iltimos, anime kodini kiriting.</i>\n📢 <b>Kodlar bor kanalga kiring yoki admin bilan bogʻlaning.</b>", call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='HTML')
        else:
            bot.answer_callback_query(call.id, f"❌ {missing_channel} kanaliga obuna bo'lmagansiz!")
            show_subscription_prompt(call.message.chat.id, call.message.message_id, missing_channel, user_id)
    elif call.data == "enter_code":
        subscribed, _ = check_subscriptions(bot, user_id)
        if subscribed:
            safe_edit_message_text(bot, "<i>🔑 Anime kodini kiriting:</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
            bot.register_next_step_handler(call.message, process_code)
        else:
            show_subscription_prompt(call.message.chat.id, call.message.message_id, None, user_id)
    elif call.data.startswith("download_"):
        code = call.data.split("_")[1]
        subscribed, _ = check_subscriptions(bot, user_id)
        if subscribed:
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute('SELECT seasons_count FROM animes WHERE code = ?', (code,))
            anime = cursor.fetchone()
            if anime:
                seasons_count = anime[0]
                markup = types.InlineKeyboardMarkup(row_width=1)
                for s in range(1, seasons_count + 1):
                    markup.add(types.InlineKeyboardButton(f"📺 Fasl {s}", callback_data=f"season_{code}_{s}"))
                bot.send_message(call.message.chat.id, f"<b>🎌 Anime: {code}</b>\n<i>Qaysi faslni koʻrmoqchisiz?</i>", reply_markup=markup, parse_mode='HTML')
            conn.close()
        else:
            show_subscription_prompt(call.message.chat.id, call.message.message_id, None, user_id)
    elif call.data.startswith("season_"):
        subscribed, _ = check_subscriptions(bot, user_id)
        if subscribed:
            _, code, season_num = call.data.split("_")
            show_season_parts(call.message.chat.id, code, int(season_num), call.message.message_id)
        else:
            show_subscription_prompt(call.message.chat.id, call.message.message_id, None, user_id)
    elif call.data.startswith("pag_"):
        subscribed, _ = check_subscriptions(bot, user_id)
        if subscribed:
            _, code, season_num, page = call.data.split("_")
            show_season_parts(call.message.chat.id, code, int(season_num), call.message.message_id, int(page))
        else:
            show_subscription_prompt(call.message.chat.id, call.message.message_id, None, user_id)
    elif call.data.startswith("part_"):
        subscribed, _ = check_subscriptions(bot, user_id)
        if subscribed:
            code, season_num, part_num = call.data.split("_")[1:]
            send_anime_part(call.message.chat.id, code, int(season_num), int(part_num))
        else:
            show_subscription_prompt(call.message.chat.id, call.message.message_id, None, user_id)
    elif call.data == "close":
        safe_delete_message(bot, call.message.chat.id, call.message.message_id)
    elif call.data == "share":
        # Ulashish - oddiy tugma, funksiya yo'q
        pass
    # Admin callbacklar
    elif call.data == "admin_panel":
        if not is_admin(user_id):
            bot.answer_callback_query(call.id, "❌ Sizda admin huquqi yoʻq!")
            return
        show_admin_panel(call.message.chat.id, call.message.message_id)
    elif call.data == "edit_anime":
        if not is_admin(user_id):
            return
        safe_edit_message_text(bot, "<i>✏️ Tahrirlash uchun anime kodini kiriting:</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, edit_anime_menu)
    elif call.data == "add_anime":
        if not is_admin(user_id):
            return
        safe_edit_message_text(bot, "<i>➕ Anime sarlavhasi (rasm va matn bilan yuboring):</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, add_anime_header)
    elif call.data == "remove_anime":
        if not is_admin(user_id):
            return
        safe_edit_message_text(bot, "<i>➖ Oʻchirish uchun anime kodini kiriting:</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, remove_anime_code)
    elif call.data == "stats":
        if not is_admin(user_id):
            return
        stats_text = get_stats()
        safe_edit_message_text(bot, stats_text, call.message.chat.id, call.message.message_id, parse_mode='HTML')
    elif call.data == "broadcast":
        if not is_admin(user_id):
            return
        # Eslatma qo'shildi
        eslatma = "<b>📢 Xabar yuborish</b>\n\n<i>Namuna uchun /namuna komandasini yozing. Keyin matnni kiriting (HTML bilan).</i>"
        safe_edit_message_text(bot, eslatma, call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, broadcast_text_handler)
    elif call.data == "list_animes":
        if not is_admin(user_id):
            return
        animes_list = get_animes_list()
        safe_edit_message_text(bot, animes_list, call.message.chat.id, call.message.message_id, parse_mode='HTML')
    elif call.data == "manage_channels":
        if not is_admin(user_id):
            return
        markup = types.InlineKeyboardMarkup(row_width=1)
        markup.add(
            types.InlineKeyboardButton("➕ Kanal qoʻshish", callback_data="add_channel"),
            types.InlineKeyboardButton("➖ Kanal oʻchirish", callback_data="remove_channel"),
            types.InlineKeyboardButton("📋 Kanallar roʻyxati", callback_data="list_channels")
        )
        safe_edit_message_text(bot, "<b>📢 Kanallarni boshqarish (majburiy obuna uchun)</b>", call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='HTML')
    elif call.data == "manage_admins":
        if not is_admin(user_id):
            return
        markup = types.InlineKeyboardMarkup(row_width=1)
        markup.add(
            types.InlineKeyboardButton("➕ Yangi admin qoʻshish", callback_data="add_admin"),
            types.InlineKeyboardButton("➖ Admin oʻchirish", callback_data="remove_admin"),
            types.InlineKeyboardButton("📋 Adminlar roʻyxati", callback_data="list_admins")
        )
        safe_edit_message_text(bot, "<b>👥 Adminlarni boshqarish</b>", call.message.chat.id, call.message.message_id, reply_markup=markup, parse_mode='HTML')
    elif call.data == "list_channels":
        if not is_admin(user_id):
            return
        channels_list = get_channels_list()
        safe_edit_message_text(bot, channels_list, call.message.chat.id, call.message.message_id, parse_mode='HTML')
    elif call.data == "list_admins":
        if not is_admin(user_id):
            return
        admins_list = get_admins_list()
        safe_edit_message_text(bot, admins_list, call.message.chat.id, call.message.message_id, parse_mode='HTML')
    elif call.data == "add_channel":
        if not is_admin(user_id):
            return
        safe_edit_message_text(bot, "<i>➕ Kanal uchun inline tugma nomi (title) kiriting:</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, add_channel_title)
    elif call.data == "remove_channel":
        if not is_admin(user_id):
            return
        safe_edit_message_text(bot, "<i>➖ Oʻchirish uchun kanal ID, @username yoki link kiriting:</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, remove_channel_input)
    elif call.data == "add_admin":
        if not is_admin(user_id):
            return
        safe_edit_message_text(bot, "<i>➕ Yangi admin ID sini kiriting:</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, add_admin_id)
    elif call.data == "remove_admin":
        if not is_admin(user_id):
            return
        safe_edit_message_text(bot, "<i>➖ Oʻchirish uchun admin ID sini kiriting:</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, remove_admin_id)
    # Edit anime callbacklar
    elif call.data.startswith("edit_header_"):
        code = call.data.split("_")[2]
        if not is_admin(user_id):
            return
        safe_edit_message_text(bot, f"<i>✏️ {code} anime uchun yangi sarlavha (rasm va matn bilan yuboring):</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, lambda m: update_anime_header(m, code))
    elif call.data.startswith("edit_name_"):
        code = call.data.split("_")[2]
        if not is_admin(user_id):
            return
        safe_edit_message_text(bot, f"<i>✏️ {code} anime uchun yangi nom kiriting:</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, lambda m: update_anime_name(m, code))
    elif call.data.startswith("add_part_"):
        code = call.data.split("_")[2]
        if not is_admin(user_id):
            return
        safe_edit_message_text(bot, f"<i>➕ {code} anime uchun qism qo'shish: Fasl raqami va qism raqamini kiriting, masalan: 1 5. Keyin video yuboring.</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, lambda m: add_part_to_anime(m, code))
    elif call.data.startswith("remove_part_"):
        code = call.data.split("_")[2]
        if not is_admin(user_id):
            return
        safe_edit_message_text(bot, f"<i>➖ {code} anime dan qism o'chirish: Fasl va qism raqamlarini kiriting, masalan: 1 5</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, lambda m: remove_part_from_anime(m, code))
    elif call.data.startswith("replace_part_"):
        code = call.data.split("_")[2]
        if not is_admin(user_id):
            return
        safe_edit_message_text(bot, f"<i>🔄 {code} anime qism videosi almashtirish: Fasl va qism raqamlarini kiriting, keyin video yuboring, masalan: 1 5</i>", call.message.chat.id, call.message.message_id, parse_mode='HTML')
        bot.register_next_step_handler(call.message, lambda m: replace_part_start(m, code))

# Kanal qo'shish bosqichlari
def add_channel_title(message):
    if not is_admin(message.from_user.id):
        return
    title = message.text.strip()
    data = {'title': title}
    bot.send_message(message.chat.id, "<i>📢 Kanal turi: public yoki private? 'public' yoki 'private' yozing.</i>", parse_mode='HTML')
    bot.register_next_step_handler(message, lambda m: add_channel_type(m, data))

def add_channel_type(message, data):
    channel_type = message.text.strip().lower()
    if channel_type not in ['public', 'private']:
        bot.send_message(message.chat.id, "<b>❌ Noto'g'ri! 'public' yoki 'private' yozing.</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: add_channel_type(m, data))
        return
    data['type'] = channel_type
    if channel_type == 'public':
        bot.send_message(message.chat.id, "<i>@username yoki https://t.me/username kiriting.</i>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: add_channel_public(m, data))
    else:
        bot.send_message(message.chat.id, "<i>Private kanal chat_id (masalan: -1001234567890) kiriting.</i>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: add_channel_private_id(m, data))

def add_channel_public(message, data):
    link = message.text.strip()
    if not (link.startswith('@') or link.startswith('https://t.me/')):
        bot.send_message(message.chat.id, "<b>❌ Noto'g'ri format!</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: add_channel_public(m, data))
        return
    try:
        chat = bot.get_chat(link)
        channel_id = chat.id
        add_channel(channel_id, link, data['title'])
        bot.send_message(message.chat.id, f"<b>✅ Public kanal qo'shildi: {data['title']} - {link}</b>", parse_mode='HTML')
    except Exception as e:
        bot.send_message(message.chat.id, f"<b>❌ Xato: {e}</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: add_channel_public(m, data))

def add_channel_private_id(message, data):
    try:
        channel_id = int(message.text.strip())
        bot.send_message(message.chat.id, "<i>Invite link (https://t.me/+...) kiriting:</i>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: add_channel_private_link(m, data, channel_id))
    except:
        bot.send_message(message.chat.id, "<b>❌ Noto'g'ri ID!</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: add_channel_private_id(m, data))

def add_channel_private_link(message, data, channel_id):
    invite_link = message.text.strip()
    if not invite_link.startswith('https://t.me/+'):
        bot.send_message(message.chat.id, "<b>❌ Noto'g'ri invite link!</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: add_channel_private_link(m, data, channel_id))
        return
    add_channel(channel_id, '', data['title'], invite_link)
    bot.send_message(message.chat.id, f"<b>✅ Private kanal qo'shildi: {data['title']} - ID {channel_id}, Invite: {invite_link}</b>", parse_mode='HTML')

# Broadcast bosqichlari
def broadcast_text_handler(message):
    if not is_admin(message.from_user.id):
        return
    text = message.text.strip()
    if text.startswith('/'):
        # Slash komanda bo'lsa, uni admin uchun bajarish (masalan, oddiy xabar)
        bot.send_message(message.chat.id, f"<b>🔧 Komanda '{text}' admin uchun bajarildi (broadcast o'tkazilmadi).</b>", parse_mode='HTML')
        bot.send_message(message.chat.id, "<i>Endi inline tugma qo'shish yoki /skip yozing (lekin broadcast bo'lmaydi).</i>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: broadcast_button_handler(m, text, True))  # True for no broadcast
        return
    bot.send_message(message.chat.id, "<i>Endi inline tugma qo'shish yoki /skip yozing.</i>\n<b>Namuna:</b> Tugma nomi | url (masalan: 'Kanal' | https://t.me/channel)", parse_mode='HTML')
    bot.register_next_step_handler(message, lambda m: broadcast_button_handler(m, text))

def broadcast_button_handler(message, text, no_broadcast=False):
    button_input = message.text.strip()
    markup = None
    if button_input.lower() != '/skip':
        try:
            parts = button_input.split('|')
            if len(parts) == 2:
                name = parts[0].strip()
                url = parts[1].strip()
                markup = types.InlineKeyboardMarkup(row_width=1)
                markup.add(types.InlineKeyboardButton(name, url=url))
            else:
                bot.send_message(message.chat.id, "<b>❌ Noto'g'ri format! Tugma nomi | url</b>", parse_mode='HTML')
                bot.register_next_step_handler(message, lambda m: broadcast_button_handler(m, text, no_broadcast))
                return
        except:
            bot.send_message(message.chat.id, "<b>❌ Xato! /skip yozing.</b>", parse_mode='HTML')
            bot.register_next_step_handler(message, lambda m: broadcast_button_handler(m, text, no_broadcast))
            return
    if no_broadcast:
        bot.send_message(message.chat.id, "<b>✅ Komanda va tugma sozlandi (broadcast o'tkazilmadi).</b>", parse_mode='HTML')
    else:
        success = send_broadcast_message(text, markup, message.from_user.id)
        bot.send_message(message.chat.id, f"<b>✅ {success} foydalanuvchiga xabar yuborildi!</b>", parse_mode='HTML')

# Anime tahrirlash menyusi
def edit_anime_menu(message):
    if not is_admin(message.from_user.id):
        return
    code = message.text.strip()
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT name FROM animes WHERE code = ?', (code,))
    anime = cursor.fetchone()
    conn.close()
    if not anime:
        bot.send_message(message.chat.id, "<b>❌ Anime topilmadi!</b>", parse_mode='HTML')
        return
    
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("✏️ Sarlavha tahrirlash", callback_data=f"edit_header_{code}"),
        types.InlineKeyboardButton("✏️ Nom tahrirlash", callback_data=f"edit_name_{code}"),
        types.InlineKeyboardButton("➕ Qism qo'shish", callback_data=f"add_part_{code}"),
        types.InlineKeyboardButton("➖ Qism o'chirish", callback_data=f"remove_part_{code}"),
        types.InlineKeyboardButton("🔄 Video almashtirish", callback_data=f"replace_part_{code}")
    )
    bot.send_message(message.chat.id, f"<b>✏️ {code} - {anime[0]} ni tahrirlash</b>", reply_markup=markup, parse_mode='HTML')

def update_anime_header(message, code):
    if not is_admin(message.from_user.id):
        return
    if message.photo:
        header_text = message.caption or ""
        header_image_file_id = message.photo[-1].file_id
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute('UPDATE animes SET header = ?, header_image_file_id = ? WHERE code = ?', (header_text, header_image_file_id, code))
        conn.commit()
        conn.close()
        bot.send_message(message.chat.id, f"<b>✅ {code} sarlavhasi yangilandi!</b>", parse_mode='HTML')
    else:
        bot.send_message(message.chat.id, "<b>❌ Rasm va matn yuboring!</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: update_anime_header(m, code))

def update_anime_name(message, code):
    new_name = message.text.strip()
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('UPDATE animes SET name = ? WHERE code = ?', (new_name, code))
    conn.commit()
    conn.close()
    bot.send_message(message.chat.id, f"<b>✅ {code} nomi yangilandi: {new_name}</b>", parse_mode='HTML')

# Qism qo'shish yangilandi: bo'sh part yaratmasdan, darhol video so'rash
def add_part_to_anime(message, code):
    if not is_admin(message.from_user.id):
        return
    try:
        parts = message.text.strip().split()
        season_num = int(parts[0])
        part_num = int(parts[1])
        # Seasons_count ni yangilash
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute('SELECT seasons_count FROM animes WHERE code = ?', (code,))
        seasons = cursor.fetchone()[0]
        if season_num > seasons:
            cursor.execute('UPDATE animes SET seasons_count = ? WHERE code = ?', (season_num, code))
        # Yangi season yaratish agar kerak bo'lsa
        cursor.execute('INSERT OR IGNORE INTO anime_seasons (code, season_num, parts_count) VALUES (?, ?, 1)', (code, season_num))
        cursor.execute('UPDATE anime_seasons SET parts_count = parts_count + 1 WHERE code = ? AND season_num = ?', (code, season_num))
        # Bo'sh part qo'shmasdan, video so'rash
        conn.commit()
        conn.close()
        bot.send_message(message.chat.id, f"<b>✅ {code} Fasl {season_num} Qism {part_num} qo'shildi. Endi video va caption yuboring (majburiy!).</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: process_video_upload(m, code, season_num, part_num, 1, ""))  # parts_count=1, chunki yangi
    except:
        bot.send_message(message.chat.id, "<b>❌ Noto'g'ri format! Masalan: 1 5</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: add_part_to_anime(m, code))

def remove_part_from_anime(message, code):
    if not is_admin(message.from_user.id):
        return
    try:
        parts = message.text.strip().split()
        season_num = int(parts[0])
        part_num = int(parts[1])
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute('DELETE FROM anime_parts WHERE code = ? AND season_num = ? AND part_num = ?', (code, season_num, part_num))
        if cursor.rowcount > 0:
            cursor.execute('UPDATE anime_seasons SET parts_count = parts_count - 1 WHERE code = ? AND season_num = ?', (code, season_num))
        conn.commit()
        conn.close()
        bot.send_message(message.chat.id, f"<b>✅ {code} Fasl {season_num} Qism {part_num} o'chirildi!</b>", parse_mode='HTML')
    except:
        bot.send_message(message.chat.id, "<b>❌ Noto'g'ri format!</b>", parse_mode='HTML')

def replace_part_start(message, code):
    if not is_admin(message.from_user.id):
        return
    try:
        parts = message.text.strip().split()
        season_num = int(parts[0])
        part_num = int(parts[1])
        bot.send_message(message.chat.id, f"<b>✅ Almashtirish boshlandi. Video va caption yuboring.</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: replace_part_video(m, code, season_num, part_num))
    except:
        bot.send_message(message.chat.id, "<b>❌ Noto'g'ri format!</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: replace_part_start(m, code))

def replace_part_video(message, code, season_num, part_num):
    if message.video:
        file_id = message.video.file_id
        caption = message.caption or ""
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute('UPDATE anime_parts SET file_id = ?, caption = ? WHERE code = ? AND season_num = ? AND part_num = ?', (file_id, caption, code, season_num, part_num))
        conn.commit()
        conn.close()
        bot.send_message(message.chat.id, f"<b>✅ {code} Fasl {season_num} Qism {part_num} videosi almashtirildi!</b>", parse_mode='HTML')
    else:
        bot.send_message(message.chat.id, "<b>❌ Video yuboring!</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: replace_part_video(m, code, season_num, part_num))

# Anime qo'shish yangi usul: sarlavha bilan
def add_anime_header(message):
    if not is_admin(message.from_user.id):
        return
    if message.photo:
        header_text = message.caption or ""
        header_image_file_id = message.photo[-1].file_id
        msg = bot.send_message(message.chat.id, "<i>📝 Anime kodini kiriting:</i>", parse_mode='HTML')
        bot.register_next_step_handler(msg, lambda m: add_anime_code_with_header(m, header_text, header_image_file_id))
    else:
        bot.send_message(message.chat.id, "<b>❌ Sarlavha uchun rasm va matn yuboring!</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, add_anime_header)

def add_anime_code_with_header(message, header_text, header_image_file_id):
    code = message.text.strip()
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM animes WHERE code = ?', (code,))
    if cursor.fetchone():
        bot.send_message(message.chat.id, "<b>❌ Bunday kod allaqachon mavjud!</b>", parse_mode='HTML')
        conn.close()
        return
    conn.close()
    
    msg = bot.send_message(message.chat.id, "<i>📊 Necha fasl yuklaysiz? (Agar faslsiz boʻlsa /skip yozing)</i>", parse_mode='HTML')
    bot.register_next_step_handler(msg, lambda m: add_anime_seasons(m, code, header_text, header_image_file_id))

def add_anime_seasons(message, code, header_text, header_image_file_id):
    if message.text.strip().lower() == '/skip':
        seasons_count = 1
        msg = bot.send_message(message.chat.id, "<i>📊 Necha qism yuklaysiz?</i>", parse_mode='HTML')
        bot.register_next_step_handler(msg, lambda m: add_season_parts(m, code, 1, seasons_count, header_text, header_image_file_id, True))
        return
    
    try:
        seasons_count = int(message.text.strip())
        if seasons_count <= 0:
            raise ValueError
    except:
        bot.send_message(message.chat.id, "<b>❌ Notoʻgʻri son! Qaytadan urinib koʻring yoki /skip yozing.</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: add_anime_seasons(m, code, header_text, header_image_file_id))
        return
    
    bot.send_message(message.chat.id, f"<b>✅ Fasllar soni: {seasons_count}</b>\n<i>Fasl 1 uchun nechta qism yuklaysiz?</i>", parse_mode='HTML')
    bot.register_next_step_handler(message, lambda m: add_season_parts(m, code, 1, seasons_count, header_text, header_image_file_id, False))

def add_season_parts(message, code, current_season, seasons_count, header_text, header_image_file_id, skip):
    try:
        parts_count = int(message.text.strip())
        if parts_count <= 0:
            raise ValueError
    except:
        bot.send_message(message.chat.id, "<b>❌ Notoʻgʻri son! Qaytadan urinib koʻring.</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: add_season_parts(m, code, current_season, seasons_count, header_text, header_image_file_id, skip))
        return
    
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('INSERT INTO anime_seasons (code, season_num, parts_count) VALUES (?, ?, ?)',
                   (code, current_season, parts_count))
    conn.commit()
    conn.close()
    
    if current_season < seasons_count:
        next_season = current_season + 1
        bot.send_message(message.chat.id, f"<b>✅ Fasl {current_season} uchun {parts_count} qism saqlandi!</b>\n<i>Fasl {next_season} uchun nechta qism yuklaysiz?</i>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: add_season_parts(m, code, next_season, seasons_count, header_text, header_image_file_id, skip))
    else:
        msg = bot.send_message(message.chat.id, "<i>📝 Anime nomini kiriting (faqat roʻyxat uchun):</i>", parse_mode='HTML')
        bot.register_next_step_handler(msg, lambda m: add_anime_name(m, code, seasons_count, header_text, header_image_file_id, skip))

def add_anime_name(message, code, seasons_count, header_text, header_image_file_id, skip):
    name = message.text.strip()
    conn = sqlite3.connect(DB_NAME, detect_types=sqlite3.PARSE_DECLTYPES)
    cursor = conn.cursor()
    cursor.execute('INSERT INTO animes (code, name, seasons_count, upload_date, header, header_image_file_id) VALUES (?, ?, ?, ?, ?, ?)',
                   (code, name, seasons_count, date.today(), header_text, header_image_file_id))
    conn.commit()
    conn.close()
    
    bot.send_message(message.chat.id, "<b>✅ Anime ma'lumotlari saqlandi!</b>\n<i>Endi qismlarni yuklang. Fasl 1, Qism 1 dan boshlab ketma-ket yuboring (video + matn bilan).</i>", parse_mode='HTML')
    # Birinchi faslning qismlar sonini olish
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT parts_count FROM anime_seasons WHERE code = ? AND season_num = 1', (code,))
    first_parts = cursor.fetchone()[0]
    conn.close()
    bot.register_next_step_handler(message, lambda m: process_video_upload(m, code, 1, 1, first_parts, name))

# Video yuklash yangilandi: majburiy video tekshiruvi
def process_video_upload(message, code, season_num, current_part, parts_count, name):
    if message.video:
        file_id = message.video.file_id
        caption = message.caption or ""
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        # Part mavjudligini tekshirish, yo'q bo'lsa qo'shish
        cursor.execute('SELECT id FROM anime_parts WHERE code = ? AND season_num = ? AND part_num = ?', (code, season_num, current_part))
        if not cursor.fetchone():
            cursor.execute('INSERT INTO anime_parts (code, season_num, part_num, file_id, caption) VALUES (?, ?, ?, ?, ?)',
                           (code, season_num, current_part, file_id, caption))
        else:
            cursor.execute('UPDATE anime_parts SET file_id = ?, caption = ? WHERE code = ? AND season_num = ? AND part_num = ?',
                           (file_id, caption, code, season_num, current_part))
        conn.commit()
        conn.close()
        
        if current_part < parts_count:
            remaining = parts_count - current_part
            bot.send_message(message.chat.id, f"<b>✅ Fasl {season_num}, Qism {current_part} yuklandi!</b>\n<i>Qolgan {remaining} qismni yuboring.</i>", parse_mode='HTML')
            bot.register_next_step_handler(message, lambda m: process_video_upload(m, code, season_num, current_part + 1, parts_count, name))
        else:
            # Keyingi faslni tekshirish
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute('SELECT season_num, parts_count FROM anime_seasons WHERE code = ? AND season_num > ? ORDER BY season_num LIMIT 1', (code, season_num))
            next_season = cursor.fetchone()
            conn.close()
            
            if next_season:
                next_season_num, next_parts = next_season
                bot.send_message(message.chat.id, f"<b>✅ Fasl {season_num} to'liq yuklandi!</b>\n<i>Fasl {next_season_num}, Qism 1 ni yuboring ({next_parts} ta qism).</i>", parse_mode='HTML')
                bot.register_next_step_handler(message, lambda m: process_video_upload(m, code, next_season_num, 1, next_parts, name))
            else:
                bot.send_message(message.chat.id, "<b>🎉 Anime muvaffaqiyatli qo'shildi!</b>", parse_mode='HTML')
    else:
        bot.send_message(message.chat.id, "<b>❌ Video yuborish majburiy! Qaytadan urinib ko'ring yoki /cancel yozing.</b>", parse_mode='HTML')
        bot.register_next_step_handler(message, lambda m: process_video_upload(m, code, season_num, current_part, parts_count, name))

# Qism yuborish yangilandi: xatolik uchun log va yaxshi xabar
def send_anime_part(chat_id, code, season_num, part_num):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT file_id, caption FROM anime_parts WHERE code = ? AND season_num = ? AND part_num = ?',
                   (code, season_num, part_num))
    part = cursor.fetchone()
    conn.close()
    
    if part:
        file_id, caption = part
        if file_id:
            markup = types.InlineKeyboardMarkup(row_width=2)
            markup.add(
                types.InlineKeyboardButton("📤 Doʻstlarga ulashish", switch_inline_query="Anime qismi"),
                types.InlineKeyboardButton("❌ Yopish", callback_data="close")
            )
            bot.send_video(chat_id, file_id, caption=caption, reply_markup=markup, parse_mode='HTML')
        else:
            logging.warning(f"Video yuklanmagan: {code} Fasl {season_num} Qism {part_num}")  # Log qo'shildi
            bot.send_message(chat_id, f"<b>⚠️ {code} Fasl {season_num} Qism {part_num} yuklanmoqda... Admin bilan bog'laning yoki keyinroq urinib ko'ring.</b>", parse_mode='HTML')
    else:
        bot.send_message(chat_id, "<b>❌ Qism topilmadi! Admin bilan bog'laning.</b>", parse_mode='HTML')

def show_season_parts(chat_id, code, season_num, message_id=None, page=0):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT parts_count FROM anime_seasons WHERE code = ? AND season_num = ?', (code, season_num))
    season = cursor.fetchone()
    if not season:
        bot.send_message(chat_id, "<b>❌ Fasl topilmadi!</b>", parse_mode='HTML')
        conn.close()
        return
    parts_count = season[0]
    conn.close()
    
    items_per_page = 24
    total_pages = (parts_count + items_per_page - 1) // items_per_page
    start = page * items_per_page
    end = min(start + items_per_page, parts_count)
    
    markup = types.InlineKeyboardMarkup(row_width=3)
    buttons = []
    for i in range(start + 1, end + 1):
        buttons.append(types.InlineKeyboardButton(f"📺 Qism {i}", callback_data=f"part_{code}_{season_num}_{i}"))
    markup.add(*buttons)
    
    # Pagination tugmalari
    if total_pages > 1:
        nav_row = []
        if page > 0:
            nav_row.append(types.InlineKeyboardButton("⬅️ Oldingi", callback_data=get_pagination_callback(code, season_num, page - 1)))
        nav_row.append(types.InlineKeyboardButton("❌ Yopish", callback_data="close"))
        if page < total_pages - 1:
            nav_row.append(types.InlineKeyboardButton("➡️ Keyingi", callback_data=get_pagination_callback(code, season_num, page + 1)))
        markup.row(*nav_row)
    
    text = f"<b>🎌 Anime: {code} - Fasl {season_num}</b>\n<i>Qaysi qismni koʻrmoqchisiz? (Sahifa {page + 1}/{total_pages})</i>"
    
    if message_id:
        safe_edit_message_text(bot, text, chat_id, message_id, reply_markup=markup, parse_mode='HTML')
    else:
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode='HTML')

# Admin panel ko'rsatish (yangi tartib bo'yicha)
def show_admin_panel(chat_id, message_id):
    greeting = f"<b>🎛️ Salom, admin! Panelga xush kelibsiz</b>"
    
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(types.InlineKeyboardButton("✏️ Anime tahrirlash", callback_data="edit_anime"))
    markup.add(
        types.InlineKeyboardButton("➕ Anime qo'shish", callback_data="add_anime"),
        types.InlineKeyboardButton("➖ Anime o'chirish", callback_data="remove_anime")
    )
    markup.add(types.InlineKeyboardButton("📢 Xabar yuborish", callback_data="broadcast"))
    markup.add(
        types.InlineKeyboardButton("📊 Statistikalar", callback_data="stats"),
        types.InlineKeyboardButton("📚 Animelar ro'yxati", callback_data="list_animes")
    )
    markup.add(
        types.InlineKeyboardButton("📢 Kanallar", callback_data="manage_channels"),
        types.InlineKeyboardButton("👥 Adminlar", callback_data="manage_admins")
    )
    
    safe_edit_message_text(bot, greeting, chat_id, message_id, reply_markup=markup, parse_mode='HTML')

# /admin komandasi
@bot.message_handler(commands=['admin'])
def admin_command(message):
    if not is_admin(message.from_user.id):
        bot.send_message(message.chat.id, "<b>❌ Sizda admin huquqi yoʻq!</b>", parse_mode='HTML')
        return
    
    add_user(message.from_user.id, message.from_user.username, message.from_user.first_name)
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🎛️ Admin Panel", callback_data="admin_panel"))
    bot.send_message(message.chat.id, "<b>👨‍💼 Admin panel ochildi</b>", reply_markup=markup, parse_mode='HTML')

# Kanal o'chirish yangilandi: identifier bilan
def remove_channel_input(message):
    if not is_admin(message.from_user.id):
        return
    identifier = message.text.strip()
    deleted = delete_channel_by_identifier(identifier)
    if deleted:
        bot.send_message(message.chat.id, f"<b>✅ Kanal {identifier} o'chirildi!</b>", parse_mode='HTML')
    else:
        bot.send_message(message.chat.id, "<b>❌ Kanal topilmadi!</b>", parse_mode='HTML')

# Kod kiritish
def process_code(message):
    subscribed, _ = check_subscriptions(bot, message.from_user.id)
    if not subscribed:
        show_subscription_prompt(message.chat.id, None, None, message.from_user.id)
        return
    
    code = message.text.strip()
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT name, seasons_count, header, header_image_file_id FROM animes WHERE code = ?', (code,))
    anime = cursor.fetchone()
    conn.close()
    
    if anime:
        name, seasons_count, header, header_image_file_id = anime
        if header_image_file_id:
            markup = types.InlineKeyboardMarkup(row_width=1)
            markup.add(types.InlineKeyboardButton("📥 Yuklab olish", callback_data=f"download_{code}"))
            bot.send_photo(message.chat.id, header_image_file_id, caption=header or f"<b>🎌 Anime: {code}</b>", reply_markup=markup, parse_mode='HTML')
        elif header:
            markup = types.InlineKeyboardMarkup(row_width=1)
            markup.add(types.InlineKeyboardButton("📥 Yuklab olish", callback_data=f"download_{code}"))
            bot.send_message(message.chat.id, header, reply_markup=markup, parse_mode='HTML')
        else:
            markup = types.InlineKeyboardMarkup(row_width=1)
            for s in range(1, seasons_count + 1):
                markup.add(types.InlineKeyboardButton(f"📺 Fasl {s}", callback_data=f"season_{code}_{s}"))
            bot.send_message(message.chat.id, f"<b>🎌 Anime: {code}</b>\n<i>Qaysi faslni koʻrmoqchisiz?</i>", reply_markup=markup, parse_mode='HTML')
    else:
        bot.send_message(message.chat.id, "<b>❌ Bunday kod topilmadi. Qaytadan urinib koʻring.</b>", parse_mode='HTML')

# Anime o'chirish
def remove_anime_code(message):
    if not is_admin(message.from_user.id):
        return
    
    code = message.text.strip()
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('DELETE FROM animes WHERE code = ?', (code,))
    cursor.execute('DELETE FROM anime_seasons WHERE code = ?', (code,))
    cursor.execute('DELETE FROM anime_parts WHERE code = ?', (code,))
    conn.commit()
    deleted = cursor.rowcount > 0
    conn.close()
    if deleted:
        bot.send_message(message.chat.id, f"<b>✅ Anime <code>{code}</code> oʻchirildi!</b>", parse_mode='HTML')
    else:
        bot.send_message(message.chat.id, "<b>❌ Kod topilmadi!</b>", parse_mode='HTML')

# Statistikalar
def get_stats():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Foydalanuvchilar soni
    cursor.execute('SELECT COUNT(*) FROM users')
    users_count = cursor.fetchone()[0]
    
    # Animelar soni
    cursor.execute('SELECT COUNT(*) FROM animes')
    animes_count = cursor.fetchone()[0]
    
    # Oylik foydalanuvchilar
    month_ago = (datetime.now() - timedelta(days=30)).date()
    cursor.execute('SELECT COUNT(DISTINCT user_id) FROM user_activity WHERE activity_date >= ?', (month_ago,))
    monthly_users = cursor.fetchone()[0]
    
    # Haftalik
    week_ago = (datetime.now() - timedelta(days=7)).date()
    cursor.execute('SELECT COUNT(DISTINCT user_id) FROM user_activity WHERE activity_date >= ?', (week_ago,))
    weekly_users = cursor.fetchone()[0]
    
    conn.close()
    
    return f"""<b>📊 Statistikalar</b>

👥 <b>Foydalanuvchilar:</b> {users_count}
🎌 <b>Animelar:</b> {animes_count}
📅 <b>Oylik faol:</b> {monthly_users}
📆 <b>Haftalik faol:</b> {weekly_users}"""

# Admin qo'shish/o'chirish
def add_admin_id(message):
    if not is_admin(message.from_user.id):
        return
    
    try:
        admin_id = int(message.text.strip())
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute('INSERT OR IGNORE INTO admins (admin_id) VALUES (?)', (admin_id,))
        conn.commit()
        conn.close()
        bot.send_message(message.chat.id, f"<b>✅ Admin <code>{admin_id}</code> qo'shildi!</b>", parse_mode='HTML')
    except:
        bot.send_message(message.chat.id, "<b>❌ Notoʻgʻri ID!</b>", parse_mode='HTML')

def remove_admin_id(message):
    if not is_admin(message.from_user.id):
        return
    
    try:
        admin_id = int(message.text.strip())
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute('DELETE FROM admins WHERE admin_id = ?', (admin_id,))
        conn.commit()
        deleted = cursor.rowcount > 0
        conn.close()
        if deleted:
            bot.send_message(message.chat.id, f"<b>✅ Admin <code>{admin_id}</code> oʻchirildi!</b>", parse_mode='HTML')
        else:
            bot.send_message(message.chat.id, "<b>❌ Admin topilmadi!</b>", parse_mode='HTML')
    except:
        bot.send_message(message.chat.id, "<b>❌ Notoʻgʻri ID!</b>", parse_mode='HTML')

# Kanallar ro'yxati
def get_channels_list():
    channels = get_channels()
    if channels:
        list_text = "<b>📢 Majburiy obuna kanallari:</b>\n\n"
        for c in channels:
            channel_id, link, title, invite_link = c
            if invite_link:
                list_text += f"• <b>{title}</b> - {invite_link}\n"
            else:
                list_text += f"• <b>{title}</b> - {link}\n"
    else:
        list_text = "<b>❌ Kanallar yoʻq.</b>"
    return list_text

# Adminlar ro'yxati
def get_admins_list():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT admin_id FROM admins')
    admins = cursor.fetchall()
    conn.close()
    if admins:
        list_text = "<b>👥 Adminlar roʻyxati:</b>\n\n" + "\n".join([f"• <code>{a[0]}</code>" for a in admins])
    else:
        list_text = "<b>❌ Adminlar yoʻq.</b>"
    return list_text

# Animelar ro'yxati
def get_animes_list():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('SELECT code, name FROM animes')
    animes = cursor.fetchall()
    conn.close()
    if animes:
        list_text = "<b>📚 Animelar roʻyxati:</b>\n\n" + "\n".join([f"• <code>{a[0]}</code> - {a[1]}" for a in animes])
    else:
        list_text = "<b>❌ Animelar yoʻq.</b>"
    return list_text

# Botni ishga tushirish
if __name__ == '__main__':
    print("🤖 Bot ishga tushdi...")
    bot.polling(none_stop=True)