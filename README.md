# C5 – GranthLok: Digital Library & Book Resource Management

Web-based library system for Panchayat and school libraries replacing manual registers.
Stack: Python 3, Flask, MySQL (SQLite built in for zero-setup demo), HTML/CSS. Runs on a PC; optional USB barcode scanner.

## Quick start (2 minutes)
1. Install Python 3.9+.
2. Windows: double-click `run.bat`   |   Linux/Mac: `./run.sh`
3. Open http://127.0.0.1:5000. On a fresh database, sign in with `admin@granthlok.local` and `ChangeMe123!` (local demo only; change it before deployment).
4. Sign in as admin and open **User accounts** to create separate email/password accounts.
5. (Optional) load sample data: `python seed_demo.py`

By default it uses SQLite (no database install). **To use MySQL**, create nothing manually – just set before running:
```
set GL_DB_TYPE=mysql  GL_MYSQL_USER=root  GL_MYSQL_PASSWORD=yourpass      (Windows)
export GL_DB_TYPE=mysql GL_MYSQL_USER=root GL_MYSQL_PASSWORD=yourpass     (Linux/Mac)
```
(or edit `config.py`). The `granthlok` database and tables are created automatically (`schema_mysql.sql` is for reference).

## Email sign-in and multiple user accounts
- Sign in with an email address and password (not a username).
- Accounts are created by the administrator from **User accounts**; there is no public sign-up page.
- Passwords are stored as password hashes. Existing installations keep their existing password hashes. Existing accounts whose old username was not an email must have an email added by an administrator before email sign-in works.
- **Admin:** all library functions plus creating/enabling/disabling accounts.
- **Librarian:** books, members, issue/return, reports and exports.
- **Student:** read-only book catalogue and search.
- All accounts share one library catalogue, member list and transaction database. Library member records are separate from website login accounts.
- Existing SQLite/MySQL installations are upgraded by adding role and active-status columns; existing book/member/transaction data is preserved.

## Google Books + Firebase Firestore cloud catalogue
- **Google Books:** Use **Search Online Books** to find book metadata by title, author or ISBN. Basic public searches work without an API key; optionally set `GL_GOOGLE_BOOKS_API_KEY` for a Google Books API key.
- **Firebase:** Create a Firebase project, enable **Cloud Firestore**, create a service account in Firebase Project settings → Service accounts, and download its private JSON key.
- Install dependencies with `python -m pip install -r requirements.txt`.
- Set `GL_FIREBASE_PROJECT_ID` to the Firebase project ID and `GOOGLE_APPLICATION_CREDENTIALS` to the full path of the service-account JSON file. The app writes catalogue metadata to the `granthlok_books` Firestore collection. All GranthLok installations configured with the same Firebase project can view the shared catalogue.
- Use **Shared Cloud Catalogue** to search shared records and import them into the local catalogue. New and edited local book records and books imported from Google Books are also published to Firestore when Firebase is configured.
- Firestore Admin SDK access uses the service account and bypasses client security rules. Keep the JSON key private, never put it in the ZIP/repository, and grant it only to trusted server deployments. This cloud sync shares book metadata, not member records, passwords, borrowing transactions or live copy counts.

Windows PowerShell example (replace values with your own):
```powershell
$env:GL_FIREBASE_PROJECT_ID = "your-firebase-project-id"
$env:GOOGLE_APPLICATION_CREDENTIALS = "C:\secure\firebase-service-account.json"
$env:GL_ADMIN_EMAIL = "your-admin@example.com"
$env:GL_ADMIN_PASSWORD = "Use-a-long-unique-password"
$env:GL_SECRET = "replace-with-a-long-random-secret"
python app.py
```

## Before putting it on the public internet
Set a long, random `GL_SECRET`, a strong `GL_ADMIN_PASSWORD`, and your own `GL_ADMIN_EMAIL` before the first deployment. Use HTTPS; set `GL_HTTPS=1` behind an HTTPS deployment. Keep Firebase and database credentials private and back up the database. The default secret and password are for local testing only.

## Modules
| Module | Function |
|---|---|
| Book Catalogue | add/edit/delete, search, copies tracking, CSV export, Google Books search/import plus optional Firebase shared-cloud catalogue |
| Members | readers/students/teachers, search, current holdings |
| Issue | scan/enter book + member code, loan period, max 3 books, availability checks |
| Return | scan or one-click return, automatic fine (Rs 2/day, set in config.py) |
| Reports | monthly/total usage, most borrowed, active members, category & monthly trend, overdue list, never-issued books, CSV/print |

Online book lookup: use **☁ Search Online Books** from the catalogue to search Google Books by title, author or ISBN. Librarians/admins can import metadata into the local catalogue. This needs an internet connection; no Google API key is required for basic public searches. Imported records start with one copy, so only keep them as borrowable stock after the physical copy is acquired.

Barcode scanner: USB scanners act as keyboards - focus the field, scan, done. Use the accession number or ISBN as the barcode.

## Survey / Field Observation
Visit to Panchayat and school library: manual registers make catalogue management, issue/return tracking and usage monitoring difficult.
Stakeholders: Panchayat & school libraries, librarians, readers. Method: library survey + reports. Tools: Flask, MySQL.
Input: book details, member details, issue/return dates, transactions. Output: digital catalogue, issue/return records, usage reports.

## SDG Alignment
SDG 4 Quality Education (access to books/learning) · SDG 10 Reduced Inequalities (rural access to organized resources) ·
SDG 11 Sustainable Communities (community knowledge hubs) · SDG 17 Partnerships (Panchayat–school collaboration, open tools).

## Files
app.py (routes) · db.py (MySQL/SQLite layer + schema) · cloud_sync.py (optional Firebase sync) · config.py · seed_demo.py · templates/ · static/style.css
Change default password in the `users` table / code before real deployment and set `GL_SECRET`.

## Public search without Firebase
Open Library is enabled by default. Both Search Online Books and Shared Cloud Catalogue search public books without credentials. Firebase is still required for actual cross-installation sharing. Google Books is optional; set GL_GOOGLE_BOOKS_API_KEY (or GL_GOOGLE_BOOKS_KEY) to a real key. Public imports start with zero physical copies. The SQLite parent folder is created automatically. On Windows install dependencies using `python -m pip install -r requirements.txt` only if permitted by your device policy, then run `python app.py`. The batch launcher no longer attempts installation. Back up and retain your existing instance folder when upgrading.
