
import asyncio
import sqlite3
import os
from pathlib import Path

from dotenv import load_dotenv

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)


# =========================
# SETTINGS
# =========================

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS = {
    int(user_id.strip())
    for user_id in os.getenv("ADMIN_IDS", "").split(",")
    if user_id.strip().isdigit()
}

DB_DIR = Path(__file__).parent / "data"
DB_DIR.mkdir(exist_ok=True)
DB_PATH = DB_DIR / "mo_database.db"

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN ra dar file .env set kon.")


# =========================
# DATABASE
# =========================

db = sqlite3.connect(DB_PATH)
db.row_factory = sqlite3.Row
db.execute("PRAGMA foreign_keys = ON")


def init_db():
    db.execute("""
        CREATE TABLE IF NOT EXISTS lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lesson_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            FOREIGN KEY (lesson_id) REFERENCES lessons(id)
            ON DELETE CASCADE
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lesson_id INTEGER NOT NULL,
            file_id TEXT NOT NULL,
            file_name TEXT,
            FOREIGN KEY (lesson_id) REFERENCES lessons(id)
            ON DELETE CASCADE
        )
    """)

    columns = [
        row["name"]
        for row in db.execute("PRAGMA table_info(documents)").fetchall()
    ]

    if "session_id" not in columns:
        db.execute("ALTER TABLE documents ADD COLUMN session_id INTEGER")

    if "file_type" not in columns:
        db.execute("ALTER TABLE documents ADD COLUMN file_type TEXT DEFAULT 'document'")

    # Enteghal file-haye ghadimi be jalase aval har dars
    old_lessons = db.execute("""
        SELECT DISTINCT lesson_id
        FROM documents
        WHERE session_id IS NULL
    """).fetchall()

    for item in old_lessons:
        lesson_id = item["lesson_id"]

        session = db.execute("""
            SELECT id FROM sessions
            WHERE lesson_id = ?
            ORDER BY id LIMIT 1
        """, (lesson_id,)).fetchone()

        if session is None:
            cursor = db.execute("""
                INSERT INTO sessions (lesson_id, name)
                VALUES (?, ?)
            """, (lesson_id, "جلسه اول"))
            session_id = cursor.lastrowid
        else:
            session_id = session["id"]

        db.execute("""
            UPDATE documents
            SET session_id = ?
            WHERE lesson_id = ? AND session_id IS NULL
        """, (session_id, lesson_id))

    db.commit()


def get_lessons():
    return db.execute(
        "SELECT * FROM lessons ORDER BY id DESC"
    ).fetchall()


def get_lesson(lesson_id):
    return db.execute(
        "SELECT * FROM lessons WHERE id = ?",
        (lesson_id,)
    ).fetchone()


def add_lesson(name):
    db.execute(
        "INSERT INTO lessons (name) VALUES (?)",
        (name,)
    )
    db.commit()


def delete_lesson(lesson_id):
    db.execute(
        "DELETE FROM documents WHERE lesson_id = ?",
        (lesson_id,)
    )
    db.execute(
        "DELETE FROM sessions WHERE lesson_id = ?",
        (lesson_id,)
    )
    db.execute(
        "DELETE FROM lessons WHERE id = ?",
        (lesson_id,)
    )
    db.commit()


def get_sessions(lesson_id):
    return db.execute("""
        SELECT * FROM sessions
        WHERE lesson_id = ?
        ORDER BY id ASC
    """, (lesson_id,)).fetchall()


def get_session(session_id):
    return db.execute("""
        SELECT sessions.*, lessons.name AS lesson_name
        FROM sessions
        JOIN lessons ON lessons.id = sessions.lesson_id
        WHERE sessions.id = ?
    """, (session_id,)).fetchone()


def add_session(lesson_id, name):
    cursor = db.execute("""
        INSERT INTO sessions (lesson_id, name)
        VALUES (?, ?)
    """, (lesson_id, name))
    db.commit()
    return cursor.lastrowid


def delete_session(session_id):
    db.execute(
        "DELETE FROM documents WHERE session_id = ?",
        (session_id,)
    )
    db.execute(
        "DELETE FROM sessions WHERE id = ?",
        (session_id,)
    )
    db.commit()


def add_document(lesson_id, session_id, file_id, file_name, file_type):
    db.execute("""
        INSERT INTO documents
        (lesson_id, session_id, file_id, file_name, file_type)
        VALUES (?, ?, ?, ?, ?)
    """, (lesson_id, session_id, file_id, file_name, file_type))
    db.commit()


def get_documents(session_id):
    return db.execute("""
        SELECT * FROM documents
        WHERE session_id = ?
        ORDER BY id ASC
    """, (session_id,)).fetchall()


def count_documents(session_id):
    result = db.execute("""
        SELECT COUNT(*) AS total
        FROM documents
        WHERE session_id = ?
    """, (session_id,)).fetchone()
    return result["total"]


init_db()


# =========================
# BOT AND FSM
# =========================

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


class AdminState(StatesGroup):
    add_lesson = State()
    add_session = State()
    upload_files = State()


def is_admin(user_id):
    return user_id in ADMIN_IDS


# =========================
# KEYBOARDS
# =========================

def main_keyboard(user_id):
    buttons = [
        [InlineKeyboardButton(
            text="📚 مشاهده درس‌ها",
            callback_data="show_lessons"
        )]
    ]

    if is_admin(user_id):
        buttons.append([
            InlineKeyboardButton(
                text="⚙️ پنل مدیریت",
                callback_data="admin_panel"
            )
        ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def admin_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="➕ اضافه کردن درس",
                callback_data="add_lesson"
            )
        ],
        [
            InlineKeyboardButton(
                text="➕ اضافه کردن جلسه",
                callback_data="add_session"
            )
        ],
        [
            InlineKeyboardButton(
                text="📤 آپلود فایل جلسه",
                callback_data="upload_lesson"
            )
        ],
        [
            InlineKeyboardButton(
                text="🗑 حذف جلسه",
                callback_data="delete_session"
            )
        ],
        [
            InlineKeyboardButton(
                text="🗑 حذف درس",
                callback_data="delete_lesson"
            )
        ],
        [
            InlineKeyboardButton(
                text="🔙 بازگشت",
                callback_data="home"
            )
        ]
    ])


def lessons_keyboard(action):
    lessons = get_lessons()
    buttons = []

    for lesson in lessons:
        buttons.append([
            InlineKeyboardButton(
                text=f"📘 {lesson['name']}",
                callback_data=f"{action}_{lesson['id']}"
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            text="🔙 بازگشت",
            callback_data="admin_panel"
            if action != "userlesson"
            else "home"
        )
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def sessions_keyboard(lesson_id, action):
    sessions = get_sessions(lesson_id)
    buttons = []

    for session in sessions:
        buttons.append([
            InlineKeyboardButton(
                text=f"📁 {session['name']}",
                callback_data=f"{action}_{session['id']}"
            )
        ])

    if action == "open_session":
        back_data = "userlesson_" + str(lesson_id)
    elif action == "upload_session":
        back_data = "upload_" + str(lesson_id)
    else:
        back_data = "delete_session"

    buttons.append([
        InlineKeyboardButton(
            text="🔙 بازگشت",
            callback_data=back_data
        )
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


# =========================
# START
# =========================

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()

    await message.answer(
        "سلام! به ربات Mo خوش اومدی 🌟\n\n"
        "برای استفاده از امکانات، یکی از گزینه‌ها رو انتخاب کن.",
        reply_markup=main_keyboard(message.from_user.id)
    )


@dp.callback_query(F.data == "home")
async def home(callback: CallbackQuery, state: FSMContext):
    await state.clear()

    await callback.message.edit_text(
        "🏠 منوی اصلی",
        reply_markup=main_keyboard(callback.from_user.id)
    )
    await callback.answer()


# =========================
# ADMIN PANEL
# =========================

@dp.callback_query(F.data == "admin_panel")
async def admin_panel(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("شما دسترسی ادمین ندارید!", show_alert=True)
        return

    await state.clear()

    await callback.message.edit_text(
        "⚙️ پنل مدیریت Mo\n\n"
        "یکی از عملیات زیر رو انتخاب کن:",
        reply_markup=admin_keyboard()
    )
    await callback.answer()


# =========================
# ADD LESSON
# =========================

@dp.callback_query(F.data == "add_lesson")
async def add_lesson_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("دسترسی ندارید!", show_alert=True)
        return

    await state.set_state(AdminState.add_lesson)

    await callback.message.edit_text(
        "📝 اسم درس جدید رو ارسال کن:"
    )
    await callback.answer()


@dp.message(AdminState.add_lesson)
async def add_lesson_finish(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await state.clear()
        return

    if not message.text:
        await message.answer("لطفاً اسم درس رو به صورت متن بفرست.")
        return

    name = message.text.strip()

    if len(name) > 60:
        await message.answer("اسم درس خیلی طولانیه. کوتاه‌تر بنویس.")
        return

    if not name:
        await message.answer("اسم درس نمی‌تونه خالی باشه.")
        return

    add_lesson(name)
    await state.clear()

    await message.answer(
        f"✅ درس «{name}» با موفقیت اضافه شد.",
        reply_markup=admin_keyboard()
    )


# =========================
# ADD SESSION
# =========================

@dp.callback_query(F.data == "add_session")
async def add_session_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("دسترسی ندارید!", show_alert=True)
        return

    lessons = get_lessons()

    if not lessons:
        await callback.answer("اول باید یک درس بسازی.", show_alert=True)
        return

    await state.clear()

    await callback.message.edit_text(
        "📚 جلسه جدید رو برای کدوم درس می‌خوای بسازی؟",
        reply_markup=lessons_keyboard("newsession")
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("newsession_"))
async def choose_lesson_for_session(
    callback: CallbackQuery,
    state: FSMContext
):
    if not is_admin(callback.from_user.id):
        await callback.answer("دسترسی ندارید!", show_alert=True)
        return

    lesson_id = int(callback.data.split("_")[1])
    lesson = get_lesson(lesson_id)

    if not lesson:
        await callback.answer("این درس پیدا نشد.", show_alert=True)
        return

    await state.update_data(lesson_id=lesson_id)
    await state.set_state(AdminState.add_session)

    await callback.message.edit_text(
        f"📘 درس انتخاب‌شده: {lesson['name']}\n\n"
        "حالا اسم جلسه رو ارسال کن.\n"
        "مثلاً: جلسه اول"
    )
    await callback.answer()


@dp.message(AdminState.add_session)
async def add_session_finish(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await state.clear()
        return

    if not message.text:
        await message.answer("اسم جلسه رو به صورت متن ارسال کن.")
        return

    name = message.text.strip()

    if not name or len(name) > 60:
        await message.answer("اسم جلسه باید بین ۱ تا ۶۰ کاراکتر باشه.")
        return

    data = await state.get_data()
    lesson_id = data.get("lesson_id")

    lesson = get_lesson(lesson_id)

    if not lesson:
        await state.clear()
        await message.answer("درس موردنظر پیدا نشد.")
        return

    session_id = add_session(lesson_id, name)

    await state.update_data(
        lesson_id=lesson_id,
        session_id=session_id
    )
    await state.set_state(AdminState.upload_files)

    await message.answer(
        f"✅ جلسه «{name}» برای درس «{lesson['name']}» ساخته شد.\n\n"
        "📤 حالا فایل‌های همین جلسه رو ارسال کن.\n"
        "می‌تونی چند فایل پشت سر هم بفرستی.\n\n"
        "برای پایان آپلود، کلمه زیر رو ارسال کن:\n"
        "tamoom"
    )


# =========================
# UPLOAD FILE: SELECT LESSON
# =========================

@dp.callback_query(F.data == "upload_lesson")
async def upload_lesson_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("دسترسی ندارید!", show_alert=True)
        return

    await state.clear()

    if not get_lessons():
        await callback.answer("هنوز درسی ساخته نشده.", show_alert=True)
        return

    await callback.message.edit_text(
        "📚 فایل‌ها رو برای کدوم درس می‌خوای آپلود کنی؟",
        reply_markup=lessons_keyboard("upload")
    )
    await callback.answer()


@dp.callback_query(F.data.regexp(r"^upload_\d+$"))
async def upload_choose_lesson(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("دسترسی ندارید!", show_alert=True)
        return

    lesson_id = int(callback.data.split("_")[1])
    lesson = get_lesson(lesson_id)

    if not lesson:
        await callback.answer("درس پیدا نشد.", show_alert=True)
        return

    sessions = get_sessions(lesson_id)

    if not sessions:
        await callback.answer(
            "برای این درس هنوز جلسه‌ای نساختی.",
            show_alert=True
        )
        return

    await callback.message.edit_text(
        f"📘 درس: {lesson['name']}\n\n"
        "فایل‌ها رو به کدوم جلسه اضافه کنیم؟",
        reply_markup=sessions_keyboard(lesson_id, "upload_session")
    )
    await callback.answer()


@dp.callback_query(F.data.regexp(r"^upload_session_\d+$"))
async def upload_choose_session(
    callback: CallbackQuery,
    state: FSMContext
):
    if not is_admin(callback.from_user.id):
        await callback.answer("دسترسی ندارید!", show_alert=True)
        return

    session_id = int(callback.data.split("_")[2])
    session = get_session(session_id)

    if not session:
        await callback.answer("جلسه پیدا نشد.", show_alert=True)
        return

    await state.update_data(
        lesson_id=session["lesson_id"],
        session_id=session_id
    )
    await state.set_state(AdminState.upload_files)

    await callback.message.edit_text(
        f"📘 درس: {session['lesson_name']}\n"
        f"📁 جلسه: {session['name']}\n\n"
        "فایل‌های موردنظرت رو ارسال کن.\n"
        "برای پایان آپلود بنویس: tamoom"
    )
    await callback.answer()


# =========================
# SAVE UPLOADED FILES
# =========================

async def save_uploaded_file(
    message: Message,
    state: FSMContext,
    file_id: str,
    file_name: str,
    file_type: str
):
    if not is_admin(message.from_user.id):
        await state.clear()
        return

    data = await state.get_data()
    lesson_id = data.get("lesson_id")
    session_id = data.get("session_id")

    if not lesson_id or not session_id:
        await state.clear()
        await message.answer("جلسه انتخاب نشده. دوباره از پنل مدیریت شروع کن.")
        return

    session = get_session(session_id)

    if not session:
        await state.clear()
        await message.answer("این جلسه دیگه وجود نداره.")
        return

    add_document(
        lesson_id,
        session_id,
        file_id,
        file_name,
        file_type
    )

    total = count_documents(session_id)

    await message.answer(
        f"✅ فایل «{file_name}» ذخیره شد.\n"
        f"📁 تعداد فایل‌های این جلسه: {total}\n\n"
        "فایل بعدی رو بفرست یا برای پایان بنویس: tamoom"
    )


@dp.message(AdminState.upload_files, F.text)
async def upload_finish_or_text(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await state.clear()
        return

    if message.text.strip().lower() in ["tamoom", "تمام", "پایان"]:
        data = await state.get_data()
        session_id = data.get("session_id")
        session = get_session(session_id) if session_id else None

        total = count_documents(session_id) if session else 0

        await state.clear()

        await message.answer(
            f"✅ آپلود به پایان رسید.\n"
            f"📁 تعداد فایل‌های ذخیره‌شده: {total}",
            reply_markup=admin_keyboard()
        )
        return

    await message.answer(
        "برای آپلود، فایل یا عکس یا ویدئو یا صوت ارسال کن.\n"
        "برای پایان هم بنویس: tamoom"
    )


@dp.message(AdminState.upload_files, F.document)
async def upload_document(message: Message, state: FSMContext):
    document = message.document
    mime = document.mime_type or ""
    file_type = "document"

    if mime.startswith("audio/"):
        file_type = "audio"
    elif mime.startswith("video/"):
        file_type = "video"

    file_name = document.file_name or "file"

    await save_uploaded_file(
        message,
        state,
        document.file_id,
        file_name,
        file_type
    )


@dp.message(AdminState.upload_files, F.photo)
async def upload_photo(message: Message, state: FSMContext):
    photo = message.photo[-1]

    await save_uploaded_file(
        message,
        state,
        photo.file_id,
        message.caption or "photo.jpg",
        "photo"
    )


@dp.message(AdminState.upload_files, F.audio)
async def upload_audio(message: Message, state: FSMContext):
    audio = message.audio

    await save_uploaded_file(
        message,
        state,
        audio.file_id,
        audio.file_name or audio.title or "audio.mp3",
        "audio"
    )


@dp.message(AdminState.upload_files, F.voice)
async def upload_voice(message: Message, state: FSMContext):
    await save_uploaded_file(
        message,
        state,
        message.voice.file_id,
        "voice.ogg",
        "voice"
    )


@dp.message(AdminState.upload_files, F.video)
async def upload_video(message: Message, state: FSMContext):
    video = message.video

    await save_uploaded_file(
        message,
        state,
        video.file_id,
        video.file_name or "video.mp4",
        "video"
    )


# =========================
# DELETE LESSON
# =========================

@dp.callback_query(F.data == "delete_lesson")
async def delete_lesson_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("دسترسی ندارید!", show_alert=True)
        return

    if not get_lessons():
        await callback.answer("درسی برای حذف وجود نداره.", show_alert=True)
        return

    await state.clear()

    await callback.message.edit_text(
        "🗑 کدوم درس رو می‌خوای حذف کنی؟",
        reply_markup=lessons_keyboard("deletelesson")
    )
    await callback.answer()


@dp.callback_query(F.data.regexp(r"^deletelesson_\d+$"))
async def delete_lesson_confirm(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("دسترسی ندارید!", show_alert=True)
        return

    lesson_id = int(callback.data.split("_")[1])
    lesson = get_lesson(lesson_id)

    if not lesson:
        await callback.answer("درس پیدا نشد.", show_alert=True)
        return

    delete_lesson(lesson_id)

    await callback.message.edit_text(
        f"✅ درس «{lesson['name']}» و تمام جلسه‌ها و فایل‌های آن حذف شد.",
        reply_markup=admin_keyboard()
    )
    await callback.answer()


# =========================
# DELETE SESSION
# =========================

@dp.callback_query(F.data == "delete_session")
async def delete_session_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("دسترسی ندارید!", show_alert=True)
        return

    await state.clear()

    if not get_lessons():
        await callback.answer("درسی وجود نداره.", show_alert=True)
        return

    await callback.message.edit_text(
        "📚 جلسه مربوط به کدوم درس رو می‌خوای حذف کنی؟",
        reply_markup=lessons_keyboard("deletesessionlesson")
    )
    await callback.answer()


@dp.callback_query(F.data.regexp(r"^deletesessionlesson_\d+$"))
async def delete_session_choose_lesson(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("دسترسی ندارید!", show_alert=True)
        return

    lesson_id = int(callback.data.split("_")[1])
    lesson = get_lesson(lesson_id)

    if not lesson:
        await callback.answer("درس پیدا نشد.", show_alert=True)
        return

    sessions = get_sessions(lesson_id)

    if not sessions:
        await callback.answer("این درس جلسه‌ای نداره.", show_alert=True)
        return

    await callback.message.edit_text(
        f"📘 درس: {lesson['name']}\n\n"
        "کدوم جلسه رو می‌خوای حذف کنی؟",
        reply_markup=sessions_keyboard(lesson_id, "deletesession")
    )
    await callback.answer()


@dp.callback_query(F.data.regexp(r"^deletesession_\d+$"))
async def delete_session_confirm(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("دسترسی ندارید!", show_alert=True)
        return

    session_id = int(callback.data.split("_")[1])
    session = get_session(session_id)

    if not session:
        await callback.answer("جلسه پیدا نشد.", show_alert=True)
        return

    delete_session(session_id)

    await callback.message.edit_text(
        f"✅ جلسه «{session['name']}» و فایل‌های داخلش حذف شد.",
        reply_markup=admin_keyboard()
    )
    await callback.answer()


# =========================
# USERS: SHOW LESSONS
# =========================

@dp.callback_query(F.data == "show_lessons")
async def show_lessons(callback: CallbackQuery):
    lessons = get_lessons()

    if not lessons:
        await callback.answer("هنوز درسی اضافه نشده.", show_alert=True)
        return

    buttons = []

    for lesson in lessons:
        buttons.append([
            InlineKeyboardButton(
                text=f"📘 {lesson['name']}",
                callback_data=f"userlesson_{lesson['id']}"
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            text="🔙 بازگشت",
            callback_data="home"
        )
    ])

    await callback.message.edit_text(
        "📚 یکی از درس‌ها رو انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await callback.answer()


@dp.callback_query(F.data.regexp(r"^userlesson_\d+$"))
async def user_choose_lesson(callback: CallbackQuery):
    lesson_id = int(callback.data.split("_")[1])
    lesson = get_lesson(lesson_id)

    if not lesson:
        await callback.answer("درس پیدا نشد.", show_alert=True)
        return

    sessions = get_sessions(lesson_id)

    if not sessions:
        await callback.answer(
            "هنوز جلسه‌ای برای این درس ثبت نشده.",
            show_alert=True
        )
        return

    await callback.message.edit_text(
        f"📘 درس: {lesson['name']}\n\n"
        "📁 جلسه موردنظرت رو انتخاب کن:",
        reply_markup=sessions_keyboard(lesson_id, "open_session")
    )
    await callback.answer()


# =========================
# USERS: OPEN SESSION FILES
# =========================

@dp.callback_query(F.data.regexp(r"^open_session_\d+$"))
async def user_open_session(callback: CallbackQuery):
    session_id = int(callback.data.split("_")[2])
    session = get_session(session_id)

    if not session:
        await callback.answer("جلسه پیدا نشد.", show_alert=True)
        return

    documents = get_documents(session_id)

    if not documents:
        await callback.answer(
            "هنوز فایلی داخل این جلسه قرار نگرفته.",
            show_alert=True
        )
        return

    await callback.answer("در حال ارسال فایل‌ها...")

    await callback.message.answer(
        f"📘 درس: {session['lesson_name']}\n"
        f"📁 جلسه: {session['name']}\n\n"
        f"📦 تعداد فایل‌ها: {len(documents)}"
    )

    for item in documents:
        try:
            file_id = item["file_id"]
            file_type = item["file_type"] or "document"
            caption = item["file_name"] or None

            if file_type == "photo":
                await callback.message.answer_photo(
                    photo=file_id,
                    caption=caption
                )

            elif file_type == "audio":
                await callback.message.answer_audio(
                    audio=file_id,
                    caption=caption
                )

            elif file_type == "voice":
                await callback.message.answer_voice(
                    voice=file_id
                )

            elif file_type == "video":
                await callback.message.answer_video(
                    video=file_id,
                    caption=caption
                )

            else:
                await callback.message.answer_document(
                    document=file_id,
                    caption=caption
                )

        except Exception:
            await callback.message.answer(
                f"⚠️ ارسال فایل «{item['file_name']}» با خطا مواجه شد."
            )


# =========================
# RUN
# =========================

async def main():
    if BOT_TOKEN == "PASTE_NEW_BOT_TOKEN_HERE":
        raise ValueError(
            "لطفاً توکن جدید ربات را در قسمت BOT_TOKEN قرار بده."
        )

    print("Mo Bot is running...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        db.close()
