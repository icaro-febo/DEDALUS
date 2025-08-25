# main.py ----------------- DEDALUS -----------------
import os
from datetime import datetime, timedelta, time
import pytz

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

from config import TELEGRAM_TOKEN, DRIVE_FOLDER_BEATS, DRIVE_FOLDER_RECS, SERVICE_ACCOUNT_FILE, CALENDAR_ID, CALENDAR_TIMEZONE
from drive_utils import list_files, download_file
from googleapiclient.discovery import build
from google.oauth2 import service_account
from googleapiclient.errors import HttpError

MAX_TG_MB = 50 * 1024 * 1024  # 50 MB in byte
TIME_SLOTS = [
    ("Mattina", time(9,30), time(12,0)),
    ("Pomeriggio", time(15,0), time(19,0))
]

# ------------------ GOOGLE CALENDAR ------------------
SCOPES = ['https://www.googleapis.com/auth/calendar']
creds = service_account.Credentials.from_service_account_file(
    SERVICE_ACCOUNT_FILE, scopes=SCOPES
)
calendar_service = build('calendar', 'v3', credentials=creds)

TIMEZONE = pytz.timezone(CALENDAR_TIMEZONE)

# ------------------ HELPERS ------------------
async def reply_or_edit(obj, text, reply_markup=None):
    if hasattr(obj, "edit_message_text"):
        await obj.edit_message_text(text, reply_markup=reply_markup)
    else:
        await obj.message.reply_text(text, reply_markup=reply_markup)

# ------------------- START -------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_main_menu(update)

async def show_main_menu(query_or_update):
    keyboard = [
        [InlineKeyboardButton("🎵 Beats", callback_data="beats")],
        [InlineKeyboardButton("🎤 Recs", callback_data="recs")],
        [InlineKeyboardButton("📅 Eventi", callback_data="eventi")],
    ]
    markup = InlineKeyboardMarkup(keyboard)
    await reply_or_edit(query_or_update, "Benvenuto! Scegli un'opzione:", reply_markup=markup)

async def help_cmd(update, context):
    await start(update, context)

# ------------------- MENU HANDLER -------------------
async def menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "beats":
        await beats_menu(query, context)
    elif query.data == "recs":
        keyboard = [[InlineKeyboardButton("🔙 Indietro", callback_data="main")]]
        await query.edit_message_text("Per accedere a Recs usa il comando:\n/recs <codice_artista>", reply_markup=InlineKeyboardMarkup(keyboard))
    elif query.data == "eventi":
        await eventi_menu(query, context)
    elif query.data == "main":
        await show_main_menu(query)

# ------------------- BEATS -------------------
async def beats_menu(query, context: ContextTypes.DEFAULT_TYPE):
    files = list_files(DRIVE_FOLDER_BEATS, limit=20)
    if not files:
        keyboard = [[InlineKeyboardButton("🔙 Indietro", callback_data="main")]]
        await query.edit_message_text("Nessun beat trovato.", reply_markup=InlineKeyboardMarkup(keyboard))
        return

    context.user_data["beats_list"] = files
    keyboard = [
        [InlineKeyboardButton(f"{i+1}. {f['name']}", callback_data=f"beat_{i}")]
        for i, f in enumerate(files)
    ]
    keyboard.append([InlineKeyboardButton("🔙 Indietro", callback_data="main")])
    await query.edit_message_text("Scegli un beat:", reply_markup=InlineKeyboardMarkup(keyboard))

async def beats_download_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if not query.data.startswith("beat_"):
        return
    index = int(query.data.split("_")[1])
    files = context.user_data.get("beats_list", [])
    if 0 <= index < len(files):
        await _scarica_e_invia(query, context, files[index])
    else:
        await query.edit_message_text("❌ Numero non valido.")

# ------------------- RECS -------------------
async def recs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Uso: /recs <codice_artista>")
        return

    artist_code = context.args[0].strip()
    subfolders = list_files(DRIVE_FOLDER_RECS, folders_only=True)

    artist_folder = None
    artist_name = None
    for f in subfolders:
        if artist_code in f["name"]:
            artist_folder = f["id"]
            artist_name = f["name"].replace(artist_code, "").strip() or f["name"].split()[0]
            break

    if not artist_folder:
        await update.message.reply_text("❌ Codice artista non trovato.")
        return

    files = list_files(artist_folder)
    if not files:
        await update.message.reply_text(f"Nessun file trovato per {artist_name}.")
        return

    context.user_data["recs_list"] = files
    keyboard = [
        [InlineKeyboardButton(f"{i+1}. {f['name']}", callback_data=f"rec_{i}")]
        for i, f in enumerate(files)
    ]
    keyboard.append([InlineKeyboardButton("🔙 Indietro", callback_data="main")])
    await update.message.reply_text(f"Benvenuto {artist_name}! Scegli un file:", reply_markup=InlineKeyboardMarkup(keyboard))

async def recs_download_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not query.data.startswith("rec_"):
        return
    index = int(query.data.split("_")[1])
    files = context.user_data.get("recs_list", [])
    if 0 <= index < len(files):
        await _scarica_e_invia(query, context, files[index])
    else:
        await query.edit_message_text("❌ Numero non valido.")

# ------------------- SCARICA E INVIA -------------------
async def _scarica_e_invia(query_or_update, context, file_entry):
    file_id = file_entry["id"]
    file_name = file_entry["name"]
    size_bytes = int(file_entry.get("size", 0)) if file_entry.get("size") else None

    if size_bytes and size_bytes > MAX_TG_MB:
        size_mb = size_bytes / (1024 * 1024)
        await reply_or_edit(query_or_update, f"❌ Il file '{file_name}' pesa {size_mb:.1f} MB e supera il limite di 50 MB.")
        return

    await reply_or_edit(query_or_update, f"⬇️ Scarico '{file_name}'…")

    try:
        local_path = download_file(file_id, file_name)
        if not local_path or not os.path.exists(local_path):
            raise FileNotFoundError
        with open(local_path, "rb") as f:
            if hasattr(query_or_update, "message"):
                await query_or_update.message.reply_document(document=f, filename=file_name)
            else:
                await query_or_update.reply_document(document=f, filename=file_name)
    except Exception:
        await reply_or_edit(query_or_update, "❌ Errore durante il download/invio del file.")
    finally:
        try: os.remove(local_path)
        except Exception: pass

# ------------------- EVENTI / BOOKING -------------------
async def eventi_menu(update_or_query, context: ContextTypes.DEFAULT_TYPE):
    keyboard = []
    today = datetime.now(TIMEZONE)
    for i in range(7):
        day = today + timedelta(days=i)
        date_str = day.strftime("%Y-%m-%d")
        display_str = day.strftime("%a %d/%m")
        keyboard.append([InlineKeyboardButton(display_str, callback_data=f"day_{date_str}")])
    keyboard.append([InlineKeyboardButton("🔙 Indietro", callback_data="main")])
    await reply_or_edit(update_or_query, "Scegli il giorno:", reply_markup=InlineKeyboardMarkup(keyboard))

# ------------------ CHECK DISPONIBILITÀ ------------------
def get_available_slots(date_str):
    day_start = TIMEZONE.localize(datetime.fromisoformat(date_str).replace(hour=0, minute=0))
    day_end = TIMEZONE.localize(datetime.fromisoformat(date_str).replace(hour=23, minute=59))

    try:
        events_result = calendar_service.events().list(
            calendarId=CALENDAR_ID,
            timeMin=day_start.isoformat(),
            timeMax=day_end.isoformat(),
            singleEvents=True,
            orderBy='startTime'
        ).execute()
        events = events_result.get('items', [])
    except Exception:
        events = []

    available = []
    for name, start_slot, end_slot in TIME_SLOTS:
        slot_start = day_start.replace(hour=start_slot.hour, minute=start_slot.minute)
        slot_end = day_start.replace(hour=end_slot.hour, minute=end_slot.minute)

        clash = False
        for e in events:
            e_start = e['start'].get('dateTime', e['start'].get('date'))
            e_end = e['end'].get('dateTime', e['end'].get('date'))
            e_start_dt = datetime.fromisoformat(e_start.replace('Z','+00:00')).astimezone(TIMEZONE)
            e_end_dt = datetime.fromisoformat(e_end.replace('Z','+00:00')).astimezone(TIMEZONE)
            if slot_start < e_end_dt and slot_end > e_start_dt:
                clash = True
                break
        if not clash:
            available.append((name, start_slot, end_slot))
    return available

async def select_time_slot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not query.data.startswith("day_"): return
    date_str = query.data.split("_")[1]
    context.user_data["selected_day"] = date_str

    available_slots = get_available_slots(date_str)
    if not available_slots:
        await query.edit_message_text(f"❌ Nessuna fascia libera disponibile per il {date_str}.")
        return

    keyboard = []
    for name, start, end in available_slots:
        label = f"{name} ({start.strftime('%H:%M')}–{end.strftime('%H:%M')})"
        keyboard.append([InlineKeyboardButton(label, callback_data=f"slot_{name}")])
    keyboard.append([InlineKeyboardButton("🔙 Indietro", callback_data="eventi")])
    await query.edit_message_text(
        f"Scegli una fascia oraria per il {date_str}:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def book_time_slot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not query.data.startswith("slot_"): return

    slot_name = query.data.split("_")[1]
    date_str = context.user_data.get("selected_day")
    if not date_str:
        await query.edit_message_text("❌ Seleziona prima un giorno.")
        return

    start_time, end_time = None, None
    for name, start, end in TIME_SLOTS:
        if name == slot_name:
            start_time, end_time = start, end
            break

    if not start_time:
        await query.edit_message_text("❌ Fascia oraria non valida.")
        return

    start_dt = TIMEZONE.localize(datetime.fromisoformat(date_str).replace(hour=start_time.hour, minute=start_time.minute))
    end_dt = TIMEZONE.localize(datetime.fromisoformat(date_str).replace(hour=end_time.hour, minute=end_time.minute))

    event = {
        'summary': f'Prenotazione Studio - {query.from_user.first_name}',
        'start': {'dateTime': start_dt.isoformat(), 'timeZone': CALENDAR_TIMEZONE},
        'end': {'dateTime': end_dt.isoformat(), 'timeZone': CALENDAR_TIMEZONE},
    }

    try:
        calendar_service.events().insert(calendarId=CALENDAR_ID, body=event).execute()
        await query.edit_message_text(f"✅ Prenotazione confermata per {date_str} ({slot_name} {start_time.strftime('%H:%M')}–{end_time.strftime('%H:%M')})!")
    except HttpError as e:
        await query.edit_message_text(f"❌ Errore durante la prenotazione: {e}")

# ------------------- MAIN -------------------
def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    # Comandi
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("recs", recs))

    # Callback menu principale
    app.add_handler(CallbackQueryHandler(menu_handler, pattern="^(beats|recs|eventi|main)$"))

    # Callback download beats/recs
    app.add_handler(CallbackQueryHandler(beats_download_handler, pattern="^beat_\\d+$"))
    app.add_handler(CallbackQueryHandler(recs_download_handler, pattern="^rec_\\d+$"))

    # Callback booking
    app.add_handler(CallbackQueryHandler(select_time_slot, pattern="^day_\\d{4}-\\d{2}-\\d{2}$"))
    app.add_handler(CallbackQueryHandler(book_time_slot, pattern="^slot_.*$"))
    app.add_handler(CallbackQueryHandler(eventi_menu, pattern="^eventi$"))

    app.run_polling()

if __name__ == "__main__":
    main()
