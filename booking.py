#CONNESSIONE A GOOGLE CALENDAR

from google.oauth2 import service_account
from googleapiclient.discovery import build
from config import SERVICE_ACCOUNT_FILE, CALENDAR_ID

SCOPES = ['https://www.googleapis.com/auth/calendar']
creds = service_account.Credentials.from_service_account_file(
    SERVICE_ACCOUNT_FILE, scopes=SCOPES
)

calendar_service = build('calendar', 'v3', credentials=creds)

def list_events():
    """Legge i prossimi eventi nel calendario."""
    events_result = calendar_service.events().list(
        calendarId=CALENDAR_ID, maxResults=5, singleEvents=True,
        orderBy='startTime'
    ).execute()
    return events_result.get('items', [])
