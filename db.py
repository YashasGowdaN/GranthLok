import sqlite3
from pathlib import Path
from werkzeug.security import generate_password_hash
import config

MYSQL = config.DB_TYPE == "mysql"

def get_conn():
    if MYSQL:
        import pymysql
        return pymysql.connect(host=config.MYSQL_HOST, port=config.MYSQL_PORT, user=config.MYSQL_USER,
                               password=config.MYSQL_PASSWORD, database=config.MYSQL_DB,
                               cursorclass=pymysql.cursors.DictCursor, charset="utf8mb4")
    db_path = Path(config.SQLITE_PATH).expanduser().resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn

def q(sql, args=()):
    """SELECT -> list of dicts; INSERT/UPDATE/DELETE -> lastrowid. Use ? placeholders."""
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute(sql.replace("?", "%s") if MYSQL else sql, args)
        if sql.lstrip().upper().startswith("SELECT"):
            return [dict(r) for r in cur.fetchall()]
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()

def one(sql, args=()):
    r = q(sql, args)
    return r[0] if r else None

SCHEMA_SQLITE = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE, email TEXT UNIQUE, password_hash TEXT, role TEXT NOT NULL DEFAULT 'librarian', is_active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS books(id INTEGER PRIMARY KEY AUTOINCREMENT, accession_no TEXT UNIQUE NOT NULL, title TEXT NOT NULL,
  author TEXT, isbn TEXT, category TEXT, publisher TEXT, year TEXT, copies INTEGER DEFAULT 1, available INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS members(id INTEGER PRIMARY KEY AUTOINCREMENT, member_code TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  member_type TEXT, phone TEXT, address TEXT, joined TEXT);
CREATE TABLE IF NOT EXISTS transactions(id INTEGER PRIMARY KEY AUTOINCREMENT, book_id INTEGER, member_id INTEGER,
  issue_date TEXT, due_date TEXT, return_date TEXT, fine INTEGER DEFAULT 0);
"""
SCHEMA_MYSQL = [
"CREATE TABLE IF NOT EXISTS users(id INT AUTO_INCREMENT PRIMARY KEY, username VARCHAR(254) UNIQUE, email VARCHAR(254) UNIQUE, password_hash VARCHAR(255), role VARCHAR(20) NOT NULL DEFAULT 'librarian', is_active TINYINT(1) NOT NULL DEFAULT 1)",
"""CREATE TABLE IF NOT EXISTS books(id INT AUTO_INCREMENT PRIMARY KEY, accession_no VARCHAR(50) UNIQUE NOT NULL, title VARCHAR(255) NOT NULL,
  author VARCHAR(150), isbn VARCHAR(30), category VARCHAR(80), publisher VARCHAR(150), year VARCHAR(10), copies INT DEFAULT 1, available INT DEFAULT 1)""",
"""CREATE TABLE IF NOT EXISTS members(id INT AUTO_INCREMENT PRIMARY KEY, member_code VARCHAR(50) UNIQUE NOT NULL, name VARCHAR(150) NOT NULL,
  member_type VARCHAR(30), phone VARCHAR(20), address VARCHAR(255), joined VARCHAR(10))""",
"""CREATE TABLE IF NOT EXISTS transactions(id INT AUTO_INCREMENT PRIMARY KEY, book_id INT, member_id INT,
  issue_date VARCHAR(10), due_date VARCHAR(10), return_date VARCHAR(10), fine INT DEFAULT 0,
  FOREIGN KEY(book_id) REFERENCES books(id), FOREIGN KEY(member_id) REFERENCES members(id))"""]

def init_db():
    if MYSQL:
        import pymysql
        c = pymysql.connect(host=config.MYSQL_HOST, port=config.MYSQL_PORT, user=config.MYSQL_USER, password=config.MYSQL_PASSWORD)
        c.cursor().execute(f"CREATE DATABASE IF NOT EXISTS `{config.MYSQL_DB}` CHARACTER SET utf8mb4")
        c.close()
        for statement in SCHEMA_MYSQL:
            q(statement)
        # Upgrade existing installations without deleting their users or library data.
        columns = {r["COLUMN_NAME"] for r in q(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=? AND TABLE_NAME='users'",
            (config.MYSQL_DB,))}
        if "role" not in columns:
            q("ALTER TABLE users ADD COLUMN role VARCHAR(20) NOT NULL DEFAULT 'librarian'")
        if "is_active" not in columns:
            q("ALTER TABLE users ADD COLUMN is_active TINYINT(1) NOT NULL DEFAULT 1")
    else:
        conn = get_conn(); conn.executescript(SCHEMA_SQLITE); conn.commit()
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "role" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'librarian'")
        if "is_active" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
        conn.commit(); conn.close()
    # Email login migration. Existing username accounts retain their password;
    # valid email usernames are copied automatically. Other legacy accounts need
    # an email address entered by an administrator in User accounts.
    if MYSQL:
        columns = {r["COLUMN_NAME"] for r in q(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=? AND TABLE_NAME='users'",
            (config.MYSQL_DB,))}
        if "email" not in columns:
            q("ALTER TABLE users ADD COLUMN email VARCHAR(254) NULL")
        # Older releases used a 50-character username column; email addresses can be longer.
        q("ALTER TABLE users MODIFY username VARCHAR(254) NULL")
        q("UPDATE users SET email=LOWER(username) WHERE email IS NULL AND username LIKE '%@%'")
        try:
            q("CREATE UNIQUE INDEX idx_users_email ON users(email)")
        except Exception:
            pass  # Index may already exist on an upgraded installation.
    else:
        conn = get_conn()
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "email" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
        conn.execute("UPDATE users SET email=LOWER(username) WHERE email IS NULL AND username LIKE '%@%'")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users(email)")
        conn.commit(); conn.close()

    # Create a first admin only for a fresh installation. On an existing
    # installation, never overwrite the administrator's password.
    admin = one("SELECT id FROM users WHERE role='admin' ORDER BY id LIMIT 1")
    if not admin:
        existing = one("SELECT id FROM users WHERE email=?", (config.INITIAL_ADMIN_EMAIL,))
        if existing:
            q("UPDATE users SET role='admin', email=? WHERE id=?", (config.INITIAL_ADMIN_EMAIL, existing["id"]))
        else:
            q("INSERT INTO users(username,email,password_hash,role,is_active) VALUES(?,?,?,?,?)",
              (config.INITIAL_ADMIN_EMAIL, config.INITIAL_ADMIN_EMAIL,
               generate_password_hash(config.INITIAL_ADMIN_PASSWORD), "admin", 1))
    else:
        # Ensure the first admin has an email address if it was created by an older release.
        current = one("SELECT id,email FROM users WHERE id=?", (admin["id"],))
        if not current.get("email"):
            q("UPDATE users SET email=?, username=? WHERE id=?",
              (config.INITIAL_ADMIN_EMAIL, config.INITIAL_ADMIN_EMAIL, admin["id"]))
