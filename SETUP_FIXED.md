# GranthLok corrected build
Back up your instance folder before updating. Copy it into this project if retaining data. Existing passwords are intentionally preserved.

PowerShell in the extracted GranthLok folder:

```powershell
python -m pip install -r requirements.txt
python -m unittest -v test_project
python app.py
```
Open http://127.0.0.1:5000. Fresh SQLite login: admin@granthlok.local / ChangeMe123! (local demo only). For existing users use their existing passwords. To reset an admin locally, use reset_admin.py; it requires access to the local database. Set a strong GL_SECRET and administrator password before deployment. If package installation is blocked by Device Guard, contact your administrator.

## Google Books
Enable Books API in Google Cloud and create a restricted API key. In the same PowerShell window (replace placeholders):
```powershell
$env:GL_GOOGLE_BOOKS_API_KEY = "REPLACE_WITH_REAL_KEY"
```
Open Library needs no key. Google Books is skipped if no key is present.

## Firebase community catalogue
In Firebase Console create/select a project, create a Firestore database in Native mode, and obtain a server service-account credential through Project settings > Service accounts. Store it outside this project, never share or commit the JSON. Use a service account authorized to read/write Firestore (e.g. Cloud Datastore User). Do not make Firestore publicly writable. In PowerShell set:
```powershell
$env:GOOGLE_APPLICATION_CREDENTIALS = "C:\path\to\service-account.json"
$env:GL_FIREBASE_PROJECT_ID = "your-real-project-id"
$env:GL_LIBRARY_ID = "community-library-01"
python test_cloud.py
python app.py
```
Each separate library needs a unique GL_LIBRARY_ID. Installations of the same library should share that ID only if they share the same accession namespace. In Shared Cloud Catalogue click Sync all local books. A second library connected to the same Firebase project can search the shared catalogue. Public search remains independent. Sync publishes metadata only; accounts, loans and physical inventory remain local. Old cloud documents from previous versions and renamed/deleted accessions may remain; remove them manually after verification. Search scans the community collection and is suitable for small catalogues; larger deployments need indexed search. Live write permissions require testing Sync all local books.

## Verification limitations
Python compile checks passed. SQLite loan tests passed with a test-only password-hash stub, not real authentication. Firestore tests used a mock client. Flask/Werkzeug could not be installed in the build environment, so full web tests are included but not executed. Live Google/Firebase and MySQL not verified. Concurrent stock edits/deletes outside loan operations still require further hardening for production.
