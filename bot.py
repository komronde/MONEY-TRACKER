
import asyncio
import io
import math
import os
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    KeyboardButton,
    ReplyKeyboardMarkup,
    BufferedInputFile,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
)
from dotenv import load_dotenv

from database import (
    init_db,
    register_user,
    add_transaction,
    get_balance,
    get_monthly_summary,
    get_transactions,
    get_user_plan,
    set_user_plan,
    create_payment_request,
    get_payment_request,
    delete_pending_payment,
    review_payment_request,
)

# ==================================
# SOZLAMALAR
# ==================================

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN", "").strip()

ADMIN_IDS = [
    int(x.strip())
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
]

try:
    ADMIN_GROUP_ID = int(os.getenv("ADMIN_GROUP_ID", "").strip())
except (ValueError, TypeError):
    ADMIN_GROUP_ID = None

PAYMENT_CARD = os.getenv("PAYMENT_CARD", "").replace(" ", "").strip()
CARD_OWNER = os.getenv("CARD_OWNER", "").strip()

ADMIN_USERNAME = "Kamron_djaxanov"
ADMIN_LINK = f"https://t.me/{ADMIN_USERNAME}"

PREMIUM_PRICE = 9000
PRO_PRICE = 19000
PLAN_DAYS = 30

if not TOKEN:
    raise ValueError("BOT_TOKEN .env faylida topilmadi!")

bot = Bot(token=TOKEN)
dp = Dispatcher(storage=MemoryStorage())


# ==================================
# MENYU
# ==================================

menu = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="➕ Daromad"),
            KeyboardButton(text="➖ Xarajat"),
        ],
        [
            KeyboardButton(text="💰 Balans"),
            KeyboardButton(text="📊 Statistika"),
        ],
        [
            KeyboardButton(text="💎 Tariflar"),
            KeyboardButton(text="📁 Hisobot"),
        ],
    ],
    resize_keyboard=True,
)


# ==================================
# HOLATLAR
# ==================================

class TransactionForm(StatesGroup):
    amount = State()
    category = State()


class PaymentForm(StatesGroup):
    receipt = State()


# ==================================
# YORDAMCHI FUNKSIYALAR
# ==================================

def money(value):
    return f"{value:,.0f}".replace(",", " ") + " so‘m"


def plan_message(plan, expiry):
    names = {
        "free": "🆓 FREE",
        "premium": "⭐ PREMIUM",
        "pro": "👑 PRO",
    }

    result = f"Sizning tarifingiz: {names.get(plan, '🆓 FREE')}"

    if expiry:
        try:
            date = datetime.fromisoformat(expiry)
            result += "\nAmal qilish muddati: " + date.strftime("%d.%m.%Y")
        except ValueError:
            result += f"\nAmal qilish muddati: {expiry}"

    return result


def plan_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⭐ Premium — 9 000 so‘m",
                    callback_data="buy_premium",
                )
            ],
            [
                InlineKeyboardButton(
                    text="👑 Pro — 19 000 so‘m",
                    callback_data="buy_pro",
                )
            ],
            [
                InlineKeyboardButton(
                    text="📩 Administrator bilan bog‘lanish",
                    url=ADMIN_LINK,
                )
            ],
        ]
    )


def get_current_summary(user_id):
    now = datetime.now()
    return get_monthly_summary(user_id, now.year, now.month)


def pdf_safe_text(value):
    text = str(value)

    replacements = {
        "‘": "'",
        "’": "'",
        "ʻ": "'",
        "ʼ": "'",
        "—": "-",
        "–": "-",
        "−": "-",
        "o‘": "o'",
        "g‘": "g'",
        "O‘": "O'",
        "G‘": "G'",
        "oʻ": "o'",
        "gʻ": "g'",
        "Oʻ": "O'",
        "Gʻ": "G'",
    }

    for old, new in replacements.items():
        text = text.replace(old, new)

    return text.encode("ascii", errors="replace").decode("ascii")


async def notify_user(user_id, text):
    try:
        await bot.send_message(user_id, text)
    except Exception as error:
        print(f"Foydalanuvchiga xabar yuborilmadi: {error}")


# ==================================
# START
# ==================================

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()

    user_id = message.from_user.id
    register_user(user_id)

    plan, expiry = get_user_plan(user_id)

    await message.answer(
        "Assalomu alaykum! 👋\n\n"
        "MONEY TRACKER botiga xush kelibsiz!\n\n"
        "Bot orqali pulingizni nazorat qiling:\n\n"
        "➕ Daromad qo‘shish\n"
        "➖ Xarajat qo‘shish\n"
        "💰 Balansni ko‘rish\n"
        "📊 Oylik statistika\n"
        "📁 PDF va Excel hisobotlar\n\n"
        + plan_message(plan, expiry),
        reply_markup=menu,
    )


# ==================================
# FOYDALANUVCHI ID
# ==================================

@dp.message(Command("myid"))
async def my_id(message: Message):
    await message.answer(
        f"Sizning Telegram ID raqamingiz:\n{message.from_user.id}"
    )


# ==================================
# GURUH ID OLISH
# ==================================

@dp.message(Command("groupid"))
async def group_id_handler(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        await message.answer(
            "Bu buyruqni MONEY TRACKER ADMIN guruhida yozing."
        )
        return

    if not message.from_user or message.from_user.id not in ADMIN_IDS:
        await message.answer(
            "⛔ Bu buyruq faqat administrator uchun."
        )
        return

    await message.answer(
        "✅ ADMIN GURUH ID:\n\n"
        f"`{message.chat.id}`\n\n"
        "Shu raqamni .env faylidagi ADMIN_GROUP_ID qatoriga yozing.",
        parse_mode="Markdown",
    )


# ==================================
# BEKOR QILISH
# ==================================

@dp.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    await state.clear()

    await message.answer(
        "Amal bekor qilindi.",
        reply_markup=menu,
    )


# ==================================
# DAROMAD
# ==================================

@dp.message(F.text == "➕ Daromad")
async def income_start(message: Message, state: FSMContext):
    await state.clear()
    await state.update_data(kind="income")
    await state.set_state(TransactionForm.amount)

    await message.answer(
        "➕ Daromad miqdorini kiriting.\n\n"
        "Masalan: 50000\n\n"
        "Bekor qilish: /cancel"
    )


# ==================================
# XARAJAT
# ==================================

@dp.message(F.text == "➖ Xarajat")
async def expense_start(message: Message, state: FSMContext):
    await state.clear()
    await state.update_data(kind="expense")
    await state.set_state(TransactionForm.amount)

    await message.answer(
        "➖ Xarajat miqdorini kiriting.\n\n"
        "Masalan: 25000\n\n"
        "Bekor qilish: /cancel"
    )


# ==================================
# SUMMA
# ==================================

@dp.message(TransactionForm.amount)
async def amount_input(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Iltimos, summani raqam bilan kiriting.")
        return

    try:
        amount = float(
            message.text.replace(" ", "").replace(",", ".")
        )

        if not math.isfinite(amount) or amount <= 0:
            raise ValueError

    except ValueError:
        await message.answer(
            "❌ Noto‘g‘ri summa.\n"
            "Masalan: 50000"
        )
        return

    await state.update_data(amount=amount)
    await state.set_state(TransactionForm.category)

    await message.answer(
        "Kategoriyani kiriting.\n\n"
        "Masalan:\n"
        "Oziq-ovqat\n"
        "Transport\n"
        "Ish haqi"
    )


# ==================================
# KATEGORIYA
# ==================================

@dp.message(TransactionForm.category)
async def category_input(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("Kategoriyani matn shaklida kiriting.")
        return

    data = await state.get_data()

    user_id = message.from_user.id
    amount = data["amount"]
    kind = data["kind"]
    category = message.text.strip()[:100]

    add_transaction(
        user_id,
        amount,
        category,
        kind,
    )

    await state.clear()

    type_name = "Daromad" if kind == "income" else "Xarajat"

    await message.answer(
        "✅ Muvaffaqiyatli saqlandi!\n\n"
        f"Turi: {type_name}\n"
        f"Summa: {money(amount)}\n"
        f"Kategoriya: {category}",
        reply_markup=menu,
    )


# ==================================
# BALANS
# ==================================

@dp.message(F.text == "💰 Balans")
async def balance_handler(message: Message):
    income, expense, balance = get_balance(message.from_user.id)

    await message.answer(
        "💰 SIZNING BALANSINGIZ\n\n"
        f"➕ Jami daromad: {money(income)}\n"
        f"➖ Jami xarajat: {money(expense)}\n"
        "━━━━━━━━━━━━━━\n"
        f"💵 Qolgan balans: {money(balance)}"
    )


# ==================================
# TARIFLAR
# ==================================

@dp.message(F.text == "💎 Tariflar")
async def show_plans(message: Message):
    register_user(message.from_user.id)

    plan, expiry = get_user_plan(message.from_user.id)

    await message.answer(
        "💎 MONEY TRACKER TARIFLARI\n\n"
        "🆓 FREE\n"
        "• Daromad va xarajat kiritish\n"
        "• Balansni ko‘rish\n\n"
        f"⭐ PREMIUM — {money(PREMIUM_PRICE)} / 30 kun\n"
        "• Oylik statistika\n"
        "• Kategoriya tahlili\n\n"
        f"👑 PRO — {money(PRO_PRICE)} / 30 kun\n"
        "• Premium imkoniyatlari\n"
        "• PDF hisobot\n"
        "• Excel hisobot\n\n"
        "━━━━━━━━━━━━━━\n"
        + plan_message(plan, expiry)
        + "\n\nKerakli tarifni tanlang:",
        reply_markup=plan_keyboard(),
    )


# ==================================
# TARIF TANLASH
# ==================================

@dp.callback_query(F.data.in_({"buy_premium", "buy_pro"}))
async def choose_plan(callback: CallbackQuery, state: FSMContext):
    if not PAYMENT_CARD or not CARD_OWNER:
        await callback.answer(
            "To‘lov ma'lumotlari sozlanmagan.",
            show_alert=True,
        )
        return

    if not ADMIN_GROUP_ID:
        await callback.answer(
            "Admin guruhi hali sozlanmagan. Administratorga murojaat qiling.",
            show_alert=True,
        )
        return

    plan = (
        "premium"
        if callback.data == "buy_premium"
        else "pro"
    )

    price = (
        PREMIUM_PRICE
        if plan == "premium"
        else PRO_PRICE
    )

    await state.clear()
    await state.update_data(
        payment_plan=plan,
        payment_amount=price,
    )
    await state.set_state(PaymentForm.receipt)

    await callback.message.answer(
        "💳 TO‘LOV MA'LUMOTLARI\n\n"
        f"Tarif: {plan.upper()}\n"
        f"Summa: {money(price)}\n\n"
        f"Karta: {PAYMENT_CARD}\n"
        f"Karta egasi: {CARD_OWNER}\n\n"
        "To‘lovni amalga oshirgach, chek rasmini shu chatga yuboring.\n\n"
        "Bekor qilish: /cancel"
    )

    await callback.answer()


# ==================================
# CHEKNI GURUHGA YUBORISH
# ==================================

@dp.message(PaymentForm.receipt)
async def receive_receipt(message: Message, state: FSMContext):
    file_id = None

    if message.photo:
        file_id = message.photo[-1].file_id

    elif (
        message.document
        and (message.document.mime_type or "").startswith("image/")
    ):
        file_id = message.document.file_id

    if not file_id:
        await message.answer(
            "❌ Chekni rasm ko‘rinishida yuboring.\n\n"
            "Bekor qilish: /cancel"
        )
        return

    if not ADMIN_GROUP_ID or not ADMIN_IDS:
        await message.answer(
            "Administrator guruhi yoki admin ID sozlanmagan."
        )
        await state.clear()
        return

    data = await state.get_data()

    plan = data.get("payment_plan")
    amount = data.get("payment_amount")

    if plan not in ("premium", "pro") or not isinstance(amount, int):
        await state.clear()
        await message.answer(
            "Tarif ma'lumotida xatolik. Qaytadan tarif tanlang."
        )
        return

    request = create_payment_request(
        user_id=message.from_user.id,
        plan=plan,
        amount=amount,
        receipt_file_id=file_id,
    )

    if not request["created"]:
        await state.clear()
        await message.answer(
            "⏳ Sizning avvalgi to‘lov chekingiz hali tekshirilmoqda.\n"
            "Iltimos, admin javobini kuting."
        )
        return

    payment_id = request["payment_id"]
    user = message.from_user

    caption = (
        "💳 YANGI TO‘LOV CHEKI\n\n"
        f"So‘rov raqami: #{payment_id}\n"
        f"Foydalanuvchi: {user.full_name}\n"
        f"Telegram ID: {user.id}\n"
        f"Username: @{user.username or 'yo‘q'}\n"
        f"Tarif: {plan.upper()}\n"
        f"Summa: {money(amount)}\n\n"
        "⚠️ Bank ilovasidan pul tushganini tekshiring.\n"
        "Chek rasmi o‘zi to‘lov tasdig‘i emas."
    )

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Tasdiqlash",
                    callback_data=f"pay_ok_{payment_id}",
                ),
                InlineKeyboardButton(
                    text="❌ Rad etish",
                    callback_data=f"pay_no_{payment_id}",
                ),
            ]
        ]
    )

    try:
        await bot.send_photo(
            chat_id=ADMIN_GROUP_ID,
            photo=file_id,
            caption=caption,
            reply_markup=keyboard,
        )

        await state.clear()

        await message.answer(
            "✅ Chekingiz administratorga yuborildi.\n"
            "To‘lov tekshirilgach, tarifingiz faollashtiriladi.",
            reply_markup=menu,
        )

    except Exception as error:
        print(f"Guruhga chek yuborishda xatolik: {error}")

        delete_pending_payment(payment_id)

        await state.clear()

        await message.answer(
            "❌ Chek guruhga yuborilmadi.\n"
            "Administrator guruhiga bot qo‘shilganini va "
            "xabar yuborish huquqi borligini tekshiring."
        )


# ==================================
# TO‘LOVNI TASDIQLASH
# ==================================

@dp.callback_query(F.data.startswith("pay_ok_"))
async def approve_payment(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer(
            "⛔ Bu amal faqat administrator uchun.",
            show_alert=True,
        )
        return

    try:
        payment_id = int(
            callback.data.removeprefix("pay_ok_")
        )

        payment = get_payment_request(payment_id)

        if not payment or payment["status"] != "pending":
            await callback.answer(
                "Bu to‘lov allaqachon ko‘rib chiqilgan.",
                show_alert=True,
            )
            return

        result = review_payment_request(
            payment_id,
            "approved",
            PLAN_DAYS,
        )

        if not result:
            await callback.answer(
                "Bu to‘lov allaqachon ko‘rib chiqilgan.",
                show_alert=True,
            )
            return

        await notify_user(
            result["user_id"],
            "🎉 To‘lovingiz tasdiqlandi!\n\n"
            f"{result['plan'].upper()} tarifingiz "
            f"{PLAN_DAYS} kunga faollashtirildi.\n\n"
            "MONEY TRACKER'dan foydalanishingiz mumkin.",
        )

        try:
            await callback.message.edit_caption(
                caption=(
                    (callback.message.caption or "")
                    + "\n\n✅ TASDIQLANDI"
                ),
                reply_markup=None,
            )
        except Exception as error:
            print(f"Xabarni yangilashda xatolik: {error}")

        await callback.answer(
            "✅ To‘lov tasdiqlandi. Tarif yoqildi!"
        )

    except Exception as error:
        print(f"To‘lovni tasdiqlashda xatolik: {error}")
        await callback.answer(
            "Xatolik yuz berdi.",
            show_alert=True,
        )


# ==================================
# TO‘LOVNI RAD ETISH
# ==================================

@dp.callback_query(F.data.startswith("pay_no_"))
async def reject_payment(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer(
            "⛔ Bu amal faqat administrator uchun.",
            show_alert=True,
        )
        return

    try:
        payment_id = int(
            callback.data.removeprefix("pay_no_")
        )

        result = review_payment_request(
            payment_id,
            "rejected",
        )

        if not result:
            await callback.answer(
                "Bu to‘lov allaqachon ko‘rib chiqilgan.",
                show_alert=True,
            )
            return

        await notify_user(
            result["user_id"],
            "❌ To‘lov chekingiz tasdiqlanmadi.\n\n"
            "Iltimos, to‘lovni tekshiring va administrator bilan bog‘laning.",
        )

        try:
            await callback.message.edit_caption(
                caption=(
                    (callback.message.caption or "")
                    + "\n\n❌ RAD ETILDI"
                ),
                reply_markup=None,
            )
        except Exception as error:
            print(f"Xabarni yangilashda xatolik: {error}")

        await callback.answer("To‘lov rad etildi.")

    except Exception as error:
        print(f"To‘lovni rad etishda xatolik: {error}")
        await callback.answer(
            "Xatolik yuz berdi.",
            show_alert=True,
        )


# ==================================
# STATISTIKA
# ==================================

@dp.message(F.text == "📊 Statistika")
async def statistics(message: Message):
    user_id = message.from_user.id
    plan, expiry = get_user_plan(user_id)

    if plan not in ("premium", "pro"):
        await message.answer(
            "🔒 Oylik statistika PREMIUM tarifida mavjud.\n\n"
            f"Premium narxi: {money(PREMIUM_PRICE)} / 30 kun",
            reply_markup=plan_keyboard(),
        )
        return

    income, expense, count, categories = get_current_summary(user_id)

    now = datetime.now()

    text = (
        f"📊 {now.strftime('%m.%Y')} OYLIK STATISTIKA\n\n"
        f"➕ Daromad: {money(income)}\n"
        f"➖ Xarajat: {money(expense)}\n"
        f"💰 Farq: {money(income - expense)}\n"
        f"🧾 Tranzaksiyalar: {count}\n"
    )

    if categories:
        text += "\n📌 XARAJAT KATEGORIYALARI\n"

        for category, total in categories:
            text += f"\n• {category}: {money(total)}"
    else:
        text += "\nBu oy xarajatlar kiritilmagan."

    await message.answer(text)


# ==================================
# HISOBOT MENYUSI
# ==================================

@dp.message(F.text == "📁 Hisobot")
async def export_menu(message: Message):
    plan, expiry = get_user_plan(message.from_user.id)

    if plan != "pro":
        await message.answer(
            "🔒 PDF va Excel hisobotlari PRO tarifida mavjud.\n\n"
            f"PRO narxi: {money(PRO_PRICE)} / 30 kun",
            reply_markup=plan_keyboard(),
        )
        return

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📄 PDF",
                    callback_data="export_pdf",
                ),
                InlineKeyboardButton(
                    text="📊 Excel",
                    callback_data="export_excel",
                ),
            ]
        ]
    )

    await message.answer(
        "Hisobot formatini tanlang:",
        reply_markup=keyboard,
    )


# ==================================
# EXCEL HISOBOT
# ==================================

@dp.callback_query(F.data == "export_excel")
async def export_excel(callback: CallbackQuery):
    user_id = callback.from_user.id
    plan, expiry = get_user_plan(user_id)

    if plan != "pro":
        await callback.answer(
            "PRO tarifi kerak.",
            show_alert=True,
        )
        return

    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter

        transactions = get_transactions(user_id)
        income, expense, balance = get_balance(user_id)

        wb = Workbook()
        ws = wb.active
        ws.title = "Hisobot"

        ws.append(["MONEY TRACKER — HISOBOT"])
        ws.merge_cells("A1:F1")

        ws["A1"].font = Font(
            size=16,
            bold=True,
            color="FFFFFF",
        )
        ws["A1"].fill = PatternFill(
            "solid",
            fgColor="493B80",
        )
        ws["A1"].alignment = Alignment(
            horizontal="center",
        )

        ws.append([
            "Jami daromad",
            income,
            "Jami xarajat",
            expense,
            "Balans",
            balance,
        ])

        ws.append([])

        ws.append([
            "ID",
            "Turi",
            "Summa (so‘m)",
            "Kategoriya",
            "Sana",
        ])

        for cell in ws[4]:
            cell.font = Font(
                bold=True,
                color="FFFFFF",
            )
            cell.fill = PatternFill(
                "solid",
                fgColor="493B80",
            )
            cell.alignment = Alignment(
                horizontal="center",
            )

        for item in transactions:
            kind_name = (
                "Daromad"
                if item["kind"] == "income"
                else "Xarajat"
            )

            ws.append([
                item["id"],
                kind_name,
                float(item["amount"]),
                item["category"],
                item["created_at"],
            ])

        for row in ws.iter_rows(
            min_row=5,
            min_col=3,
            max_col=3,
        ):
            row[0].number_format = '#,##0.00'

        widths = [10, 16, 20, 28, 24, 20]

        for index, width in enumerate(widths, start=1):
            ws.column_dimensions[
                get_column_letter(index)
            ].width = width

        ws.freeze_panes = "A5"

        if transactions:
            ws.auto_filter.ref = f"A4:E{4 + len(transactions)}"

        file = io.BytesIO()
        wb.save(file)
        file.seek(0)

        await callback.message.answer_document(
            BufferedInputFile(
                file.getvalue(),
                filename="money_tracker.xlsx",
            ),
            caption="📊 MONEY TRACKER Excel hisobotingiz.",
        )

        await callback.answer("Excel tayyor!")

    except Exception as error:
        print(f"Excel xatoligi: {error}")

        await callback.message.answer(
            "Excel yaratishda xatolik yuz berdi."
        )
        await callback.answer(
            "Xatolik yuz berdi.",
            show_alert=True,
        )


# ==================================
# PDF HISOBOT
# ==================================

@dp.callback_query(F.data == "export_pdf")
async def export_pdf(callback: CallbackQuery):
    user_id = callback.from_user.id
    plan, expiry = get_user_plan(user_id)

    if plan != "pro":
        await callback.answer(
            "PRO tarifi kerak.",
            show_alert=True,
        )
        return

    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas

        transactions = get_transactions(user_id)
        income, expense, balance = get_balance(user_id)

        file = io.BytesIO()
        pdf = canvas.Canvas(file, pagesize=A4)

        width, height = A4
        y = height - 48

        def draw_page_header():
            nonlocal y

            pdf.setFont("Helvetica-Bold", 15)
            pdf.drawString(
                40,
                y,
                "MONEY TRACKER - HISOBOT",
            )

            y -= 24

            pdf.setFont("Helvetica", 9)
            pdf.drawString(
                40,
                y,
                "Sana: " + datetime.now().strftime("%d.%m.%Y %H:%M"),
            )

            y -= 24

            pdf.setFont("Helvetica-Bold", 10)
            pdf.drawString(
                40,
                y,
                "Jami daromad: " + pdf_safe_text(money(income)),
            )

            y -= 16
            pdf.drawString(
                40,
                y,
                "Jami xarajat: " + pdf_safe_text(money(expense)),
            )

            y -= 16
            pdf.drawString(
                40,
                y,
                "Balans: " + pdf_safe_text(money(balance)),
            )

            y -= 25

            pdf.setFont("Helvetica-Bold", 9)
            pdf.drawString(40, y, "Turi")
            pdf.drawString(105, y, "Summa")
            pdf.drawString(210, y, "Kategoriya")
            pdf.drawString(430, y, "Sana")

            y -= 14

            pdf.line(40, y, width - 40, y)
            y -= 16

        draw_page_header()
        pdf.setFont("Helvetica", 8)

        for item in transactions:
            if y < 45:
                pdf.showPage()
                y = height - 48
                draw_page_header()
                pdf.setFont("Helvetica", 8)

            kind_name = (
                "DAROMAD"
                if item["kind"] == "income"
                else "XARAJAT"
            )

            amount_text = f"{item['amount']:,.0f}".replace(",", " ")
            category_text = pdf_safe_text(item["category"])
            date_text = pdf_safe_text(item["created_at"])

            pdf.drawString(40, y, kind_name)
            pdf.drawRightString(190, y, amount_text)
            pdf.drawString(210, y, category_text[:30])
            pdf.drawString(430, y, date_text[:18])

            y -= 14

        if not transactions:
            pdf.drawString(
                40,
                y,
                "Hozircha tranzaksiyalar mavjud emas.",
            )

        pdf.save()
        file.seek(0)

        await callback.message.answer_document(
            BufferedInputFile(
                file.getvalue(),
                filename="money_tracker.pdf",
            ),
            caption="📄 MONEY TRACKER PDF hisobotingiz.",
        )

        await callback.answer("PDF tayyor!")

    except Exception as error:
        print(f"PDF xatoligi: {error}")

        await callback.message.answer(
            "PDF yaratishda xatolik yuz berdi."
        )
        await callback.answer(
            "Xatolik yuz berdi.",
            show_alert=True,
        )


# ==================================
# ADMIN: TARIFNI QO‘LDA YOQISH
# ==================================

@dp.message(Command("activate"))
async def activate_plan(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer(
            "⛔ Bu buyruq faqat administrator uchun."
        )
        return

    args = (message.text or "").split()

    if len(args) != 4:
        await message.answer(
            "Tarifni faollashtirish:\n\n"
            "/activate USER_ID premium 30\n"
            "/activate USER_ID pro 30\n\n"
            "FREE ga qaytarish:\n"
            "/activate USER_ID free 0"
        )
        return

    try:
        user_id = int(args[1])
        plan = args[2].lower()
        days = int(args[3])

        if plan not in ("free", "premium", "pro"):
            raise ValueError("Tarif noto‘g‘ri.")

        if plan == "free":
            days = 0
        elif days <= 0 or days > 3650:
            raise ValueError("Kunlar soni noto‘g‘ri.")

        register_user(user_id)

        set_user_plan(
            user_id,
            plan,
            days if plan != "free" else None,
        )

        await message.answer(
            "✅ TARIF MUVAFFAQIYATLI O‘ZGARTIRILDI!\n\n"
            f"Foydalanuvchi ID: {user_id}\n"
            f"Tarif: {plan.upper()}\n"
            f"Muddat: {days} kun",
        )

        if plan == "free":
            notification = "Sizning tarifingiz FREE ga o‘zgartirildi."
        else:
            notification = (
                f"🎉 {plan.upper()} tarifingiz "
                f"{days} kunga faollashtirildi!"
            )

        await notify_user(user_id, notification)

    except (ValueError, TypeError) as error:
        await message.answer(
            f"❌ Xatolik: {error}\n\n"
            "Namuna: /activate 123456789 premium 30"
        )


# ==================================
# BOTNI ISHGA TUSHIRISH
# ==================================

async def main():
    init_db()

    print("MONEY TRACKER ishga tushdi!")

    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
