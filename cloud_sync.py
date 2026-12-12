"""Optional server-side Firestore sharing of book metadata only."""
import hashlib
import logging
import os
from functools import lru_cache

import config

log = logging.getLogger(__name__)


def _firebase_settings():
    cred_path = (os.getenv("GOOGLE_APPLICATION_CREDENTIALS") or "").strip()
    project_id = (os.getenv("GL_FIREBASE_PROJECT_ID") or getattr(config, "FIREBASE_PROJECT_ID", "") or "").strip()
    return cred_path, project_id


@lru_cache(maxsize=1)
def _client(path, project):
    import firebase_admin
    from firebase_admin import credentials, firestore

    cred = credentials.Certificate(path)
    if cred.project_id != project:
        raise ValueError("Service account belongs to another project")
    try:
        app = firebase_admin.get_app("granthlok")
    except ValueError:
        app = firebase_admin.initialize_app(cred, {"projectId": project}, name="granthlok")
    if app.project_id != project:
        raise ValueError("Restart after changing Firebase project")
    return firestore.client(app=app)


def firebase_configured():
    cred_path, project_id = _firebase_settings()
    return bool(cred_path and project_id and os.path.isfile(cred_path))


def firestore_client():
    if not firebase_configured():
        return None
    cred_path, project_id = _firebase_settings()
    return _client(cred_path, project_id)


def diagnosis(exc):
    log.warning("Firebase operation failed: %s", type(exc).__name__)
    return "Firebase " + type(exc).__name__ + ": check service account file, project ID, Firestore database and IAM permissions."


def sync_book(book):
    try:
        client = firestore_client()
        if client is None:
            return False, "Saved locally."
        library = os.getenv("GL_LIBRARY_ID", "").strip()
        if not library:
            return False, "Saved locally; set GL_LIBRARY_ID to a unique library identifier."
        accession = str(book.get("accession_no") or "")
        doc_id = hashlib.sha256((library + "\0" + accession).encode()).hexdigest()
        payload = {k: str(book.get(k) or "") for k in ("accession_no", "title", "author", "isbn", "category", "publisher", "year")}
        payload["source_library"] = library
        client.collection("granthlok_books").document(doc_id).set(payload, timeout=10)
        return True, "Book synchronized to Firebase."
    except Exception as exc:
        return False, diagnosis(exc)


def search_shared_books(term="", limit=100):
    try:
        client = firestore_client()
        if client is None:
            return None
        needle = term.casefold().strip()
        rows = []
        # Filter before limiting results; suitable for small community catalogues.
        for doc in client.collection("granthlok_books").stream(timeout=20):
            r = doc.to_dict()
            if not needle or needle in " ".join(str(r.get(k, "")) for k in ("title", "author", "isbn", "category")).casefold():
                rows.append(r)
        return sorted(rows, key=lambda r: str(r.get("title", "")).casefold())[:limit]
    except Exception as exc:
        diagnosis(exc)
        return None
