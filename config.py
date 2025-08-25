#LETTURA CHIAVI DA FILE .ENV

import os
from dotenv import load_dotenv

load_dotenv()  # Carica le variabili dal file .env

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
DRIVE_FOLDER_BEATS = os.getenv("DRIVE_FOLDER_BEATS")
DRIVE_FOLDER_RECS = os.getenv("DRIVE_FOLDER_RECS")
BACKUP_FOLDER_ID = os.getenv("BACKUP_FOLDER_ID")
CALENDAR_ID = os.getenv("CALENDAR_ID")
SERVICE_ACCOUNT_FILE = os.getenv("SERVICE_ACCOUNT_FILE")
CALENDAR_TIMEZONE = os.getenv("CALENDAR_TIMEZONE")