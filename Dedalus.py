import os
import io
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from googleapiclient.discovery import build
from google.oauth2.service_account import Credentials
from rapidfuzz import process, fuzz
from datetime import datetime, timedelta

# ---- CARICO VARIABILI DA .env ----
load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
BEATS_FOLDER_ID = os.getenv("BEATS_FOLDER_ID")
RECS_FOLDER_ID = os.getenv("RECS_FOLDER_ID")
BACKUP_FOLDER_ID = os.getenv("BACKUP_FOLDER_ID")
SERVICE_ACCOUNT_FILE = os.getenv("SERVICE_ACCOUNT_FILE")
CALENDAR_ID = os.getenv("CALENDAR_ID")
CALENDAR_TIMEZONE = os.getenv("CALENDAR_TIMEZONE", "Europe/Rome")

# ---- CONFIG GOOGLE API (Drive + Calendar) ----
SCOPES = [
    'https://www.googleapis.com/auth/drive.readonly',
    'https://www.googleapis.com/auth/calendar.readonly'
]
creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE, scopes=SCOPES)

drive_service = build('drive', 'v3', credentials=creds)
calendar_service = build('calendar', 'v3', credentials=creds)

# Memoria utenti
user_search_results = {}
user_artist_folders = {}  # {user_id: folder_id}
user_artist_names = {}    # {user_id: artist_name}

# ---- COMANDI ----
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Ciao! 👋\n"
        "Puoi usare questi comandi:\n"
        "/beats per cercare nei Beats\n"
        "/recs per accedere alle tue tracce\n"
        "/eventi per vedere i tuoi prossimi appuntamenti"
    )

# ---------------- BEATS ----------------
async def beats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = " ".join(context.args) if context.args else None
    results = drive_service.files().list(
        q=f"'{BEATS_FOLDER_ID}' in parents and mimeType!='application/vnd.google-apps.folder'",
        pageSize=50,
        fields="files(id, name)"
    ).execute()

    files = results.get('files', [])
    print("DEBUG - Files in BEATS:", files)  # <-- debug

    if not files:
        await update.message.reply_text("Nessun file trovato in Beats.")
        return

    if query:
        scored = process.extract(query, [f['name'] for f in files], scorer=fuzz.token_sort_ratio, limit=5)
        best_matches = [files[idx] for (_, _, idx) in scored]
    else:
        best_matches = files  # tutti i beat

    user_search_results[update.effective_user.id] = best_matches
    msg = "Ecco i Beats trovati:\n"
    for i, f in enumerate(best_matches, start=1):
        msg += f"{i}. {f['name']}\n"
    msg += "\nUsa /scarica numero per ricevere il file."
    await update.message.reply_text(msg)

# ---------------- RECS ----------------
async def recs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Per accedere manda: /codice TUOCODICE")

async def codice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usa così: /codice TUOCODICE")
        return
    code = context.args[0].strip()

    results = drive_service.files().list(
        q=f"'{RECS_FOLDER_ID}' in parents and mimeType='application/vnd.google-apps.folder'",
        pageSize=100,
        fields="files(id, name)"
    ).execute()
    folders = results.get('files', [])
    print("DEBUG - Cartelle in RECS:", folders)  # <-- debug

    matched_folder = None
    artist_name = None
    for folder in folders:
        if code in folder['name']:
            matched_folder = folder['id']
            artist_name = folder['name'].split(" ")[0]  # prima parte come nome artista
            break

    if not matched_folder:
        await update.message.reply_text("Codice non valido ❌")
        return

    user_artist_folders[update.effective_user.id] = matched_folder
    user_artist_names[update.effective_user.id] = artist_name

    await update.message.reply_text(
        f"Benvenuto {artist_name}! 🎤\n"
        "Scrivi /cercarecs + titolo della traccia per cercare tra le tue tracce."
    )

async def cercarecs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usa così: /cercarecs + titolo della traccia")
        return

    user_id = update.effective_user.id
    if user_id not in user_artist_folders:
        await update.message.reply_text("Devi prima fare /codice TUOCODICE")
        return

    query = " ".join(context.args)
    folder_id = user_artist_folders[user_id]
    results = drive_service.files().list(
        q=f"'{folder_id}' in parents and mimeType!='application/vnd.google-apps.folder'",
        pageSize=50,
        fields="files(id, name)"
    ).execute()

    files = results.get('files', [])
    print(f"DEBUG - Files in cartella {folder_id}:", files)  # <-- debug

    if not files:
        await update.message.reply_text("Nessun file trovato nella tua cartella.")
        return

    scored = process.extract(query, [f['name'] for f in files], scorer=fuzz.token_sort_ratio, limit=5)
    best_matches = [files[idx] for (_, _, idx) in scored]

    user_search_results[user_id] = best_matches
    msg = "Ecco le tracce trovate:\n"
    for i, f in enumerate(best_matches, start=1):
        msg += f"{i}. {f['name']}\n"
    msg += "\nUsa /scarica numero per ricevere la traccia."
    await update.message.reply_text(msg)

# ---------------- SCARICA ----------------
async def scarica(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usa così: /scarica numero")
        return
    try:
        choice = int(context.args[0]) - 1
    except ValueError:
        await update.message.reply_text("Devi inserire un numero valido.")
        return

    user_id = update.effective_user.id
    if user_id not in user_search_results:
        await update.message.reply_text("Prima fai una ricerca.")
        return

    files = user_search_results[user_id]
    if choice < 0 or choice >= len(files):
        await update.message.reply_text("Numero non valido.")
        return

    file_id = files[choice]['id']
    file_name = files[choice]['name']

    request = drive_service.files().get_media(fileId=file_id)
    file_data = io.BytesIO(request.execute())
    file_data.name = file_name

    await update.message.reply_document(document=file_data, filename=file_name)

# ---------------- EVENTI (Calendar) ----------------
async def eventi(update: Update, context: ContextTypes.DEFAULT_TYPE):
    now = datetime.utcnow().isoformat() + "Z"  # ora in formato RFC3339
    events_result = calendar_service.events().list(
        calendarId=CALENDAR_ID,
        timeMin=now,
        maxResults=5,
        singleEvents=True,
        orderBy='startTime'
    ).execute()

    events = events_result.get('items', [])
    if not events:
        await update.message.reply_text("Nessun evento trovato 📭")
        return

    msg = "📅 Prossimi eventi:\n\n"
    for e in events:
        start = e['start'].get('dateTime', e['start'].get('date'))
        start_fmt = start.replace("T", " ").split("+")[0]  # più leggibile
        msg += f"• {e['summary']} — {start_fmt}\n"

    await update.message.reply_text(msg)

# ---- MAIN ----
def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("beats", beats))
    app.add_handler(CommandHandler("recs", recs))
    app.add_handler(CommandHandler("codice", codice))
    app.add_handler(CommandHandler("cercarecs", cercarecs))
    app.add_handler(CommandHandler("scarica", scarica))
    app.add_handler(CommandHandler("eventi", eventi))

    print("🤖 Bot avviato...")
    app.run_polling()

if __name__ == "__main__":
    main()
