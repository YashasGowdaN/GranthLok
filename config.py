import os
# DB_TYPE: "sqlite" (zero setup, default) or "mysql" (set env vars or edit below)
DB_TYPE = os.getenv("GL_DB_TYPE", "sqlite")
SQLITE_PATH = os.path.join(os.path.dirname(__file__), "instance", "granthlok.db")
MYSQL_HOST = os.getenv("GL_MYSQL_HOST", "localhost")
MYSQL_PORT = int(os.getenv("GL_MYSQL_PORT", "3306"))
MYSQL_USER = os.getenv("GL_MYSQL_USER", "root")
MYSQL_PASSWORD = os.getenv("GL_MYSQL_PASSWORD", "")
MYSQL_DB = os.getenv("GL_MYSQL_DB", "granthlok")
SECRET_KEY = os.getenv("GL_SECRET", "dev-only-change-this-secret-before-deployment")
INITIAL_ADMIN_EMAIL = os.getenv("GL_ADMIN_EMAIL", "admin@granthlok.local").strip().lower()
INITIAL_ADMIN_PASSWORD = os.getenv("GL_ADMIN_PASSWORD", "ChangeMe123!")
GOOGLE_BOOKS_API_KEY = os.getenv("GL_GOOGLE_BOOKS_API_KEY", "").strip()
FIREBASE_PROJECT_ID = os.getenv("GL_FIREBASE_PROJECT_ID", "").strip()
LOAN_DAYS = 14          # default loan period
FINE_PER_DAY = 2        # Rs per overdue day
MAX_BOOKS_PER_MEMBER = 3
LIBRARY_NAME = os.getenv("GL_LIBRARY", "Panchayat / School Library")
