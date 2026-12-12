"""Interactive local administrator recovery; run only on an authorized installation."""
from getpass import getpass
import config
from db import init_db, q, one
from werkzeug.security import generate_password_hash, check_password_hash


def main():
    init_db()
    admins = q("SELECT id,email,username,is_active FROM users WHERE role='admin' ORDER BY id")
    if not admins:
        raise SystemExit('No administrator account found.')
    print('Database:', config.SQLITE_PATH if config.DB_TYPE != 'mysql' else config.MYSQL_DB)
    for n, user in enumerate(admins, 1):
        print(f"{n}. {user['email'] or user['username']} ({'active' if user['is_active'] else 'disabled'})")
    choice = input('Choose administrator number [1]: ').strip() or '1'
    if not choice.isdigit() or not 1 <= int(choice) <= len(admins):
        raise SystemExit('Invalid account selection.')
    user = admins[int(choice)-1]
    email = (user['email'] or '').strip().lower()
    if not email:
        raise SystemExit('Administrator has no email. Check database migration.')
    p = getpass('New password (10+ characters): ')
    if len(p) < 10 or p != getpass('Confirm password: '):
        raise SystemExit('Passwords do not match or are too short.')
    q('UPDATE users SET password_hash=?,is_active=1 WHERE id=? AND role=?', (generate_password_hash(p), user['id'], 'admin'))
    updated = one('SELECT password_hash,is_active FROM users WHERE id=?', (user['id'],))
    if not updated or not updated['is_active'] or not check_password_hash(updated['password_hash'],p):
        raise SystemExit('Password verification failed.')
    print('Administrator password updated and verified. Login email:', email)

if __name__ == '__main__':
    main()
