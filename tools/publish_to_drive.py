"""Upload the weekly .pptx to Drive as Google Slides, export a PDF, record the links.

    python tools/publish_to_drive.py    # -> .tmp/deck/publish_<date>.json

Files land in a Drive folder "Skill Trends" (created on first run, drive.file scope).
Re-running the same date replaces that week's Slides file instead of duplicating it.
"""
import io
import json

from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

import google_auth
from common import DECK, log, run_date

L = log("publish")
FOLDER = "Skill Trends"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
SLIDES_MIME = "application/vnd.google-apps.presentation"
FOLDER_MIME = "application/vnd.google-apps.folder"


def find(drive, name, mime, parent=None):
    q = f"name = '{name}' and mimeType = '{mime}' and trashed = false"
    if parent:
        q += f" and '{parent}' in parents"
    files = drive.files().list(q=q, fields="files(id)").execute().get("files", [])
    return files[0]["id"] if files else None


def folder_id(drive):
    fid = find(drive, FOLDER, FOLDER_MIME)
    if fid:
        return fid
    return drive.files().create(body={"name": FOLDER, "mimeType": FOLDER_MIME},
                                fields="id").execute()["id"]


def main():
    pptx = DECK / f"Skill_Trends_{run_date()}.pptx"
    if not pptx.exists():
        raise FileNotFoundError(f"{pptx} missing; run build_deck.py first")
    drive = google_auth.service("drive", "v3")
    parent = folder_id(drive)
    title = f"Skill Trends {run_date()}"
    media = MediaFileUpload(str(pptx), mimetype=PPTX_MIME, resumable=True)
    existing = find(drive, title, SLIDES_MIME, parent)
    if existing:
        f = drive.files().update(fileId=existing, media_body=media,
                                 fields="id,webViewLink").execute()
    else:
        f = drive.files().create(body={"name": title, "mimeType": SLIDES_MIME, "parents": [parent]},
                                 media_body=media, fields="id,webViewLink").execute()
    L.info("slides: %s", f["webViewLink"])

    pdf = DECK / f"Skill_Trends_{run_date()}.pdf"
    buf = io.FileIO(pdf, "wb")
    dl = MediaIoBaseDownload(buf, drive.files().export_media(fileId=f["id"], mimeType="application/pdf"))
    done = False
    while not done:
        _, done = dl.next_chunk()
    buf.close()
    L.info("pdf: %s (%.1f MB)", pdf.name, pdf.stat().st_size / 1e6)

    out = {"slides_id": f["id"], "slides_url": f["webViewLink"], "pdf": str(pdf), "pptx": str(pptx),
           "folder_url": f"https://drive.google.com/drive/folders/{parent}"}
    (DECK / f"publish_{run_date()}.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    main()
