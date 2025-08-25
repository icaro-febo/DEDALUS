import os
from googleapiclient.discovery import build
from google.oauth2.service_account import Credentials

# Configurazione Google Drive
SCOPES = ['https://www.googleapis.com/auth/drive']
creds = Credentials.from_service_account_file("credentials.json", scopes=SCOPES)
drive_service = build('drive', 'v3', credentials=creds)

def list_files(folder_id, limit=None, folders_only=False):
    """
    Lista file o cartelle in una cartella di Google Drive.
    :param folder_id: ID della cartella
    :param limit: numero massimo di risultati
    :param folders_only: se True ritorna solo cartelle, altrimenti solo file
    :return: lista di file/cartelle come dizionari {id, name, size}
    """
    query = f"'{folder_id}' in parents"
    if folders_only:
        query += " and mimeType = 'application/vnd.google-apps.folder'"
    else:
        query += " and mimeType != 'application/vnd.google-apps.folder'"

    results = drive_service.files().list(
        q=query,
        pageSize=limit if limit else 100,
        orderBy="name_natural",
        fields="files(id, name, size)"
    ).execute()

    return results.get("files", [])


def download_file(file_id, filename):
    """
    Scarica un file da Google Drive in locale e restituisce il percorso del file.
    """
    request = drive_service.files().get_media(fileId=file_id)
    local_path = os.path.join("downloads", filename)
    os.makedirs("downloads", exist_ok=True)

    from googleapiclient.http import MediaIoBaseDownload
    import io

    fh = io.FileIO(local_path, 'wb')
    downloader = MediaIoBaseDownload(fh, request)

    done = False
    while not done:
        status, done = downloader.next_chunk()

    return local_path
