import csv, io, re, json, urllib.parse, urllib.request, urllib.error, uuid
from datetime import date, datetime, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session, Response
from werkzeug.security import check_password_hash, generate_password_hash
from flask_wtf.csrf import CSRFProtect, CSRFError
import config
from db import q, one, init_db
from lending import operate, LoanError
from cloud_books import search as search_public
from cloud_sync import sync_book, search_shared_books, firebase_configured

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = __import__("os").getenv("GL_HTTPS", "0") == "1"
csrf = CSRFProtect(app)

@app.errorhandler(CSRFError)
def csrf_error(error):
    if request.endpoint == 'login':
        flash('Login form expired or cookies are blocked. Please enable cookies and sign in again using the same browser address.', 'err')
        return redirect(url_for('login'))
    return 'Form expired or invalid. Reload the page and try again.', 400


def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if "user_id" not in session:
            return redirect(url_for("login"))
        user = one("SELECT id,email,role,is_active FROM users WHERE id=?", (session["user_id"],))
        if not user or not user["is_active"]:
            session.clear()
            return redirect(url_for("login"))
        session["role"] = user["role"]
        session["user"] = user["email"]
        return f(*a, **k)
    return w

def role_required(*roles):
    def decorate(f):
        @wraps(f)
        @login_required
        def wrapped(*args, **kwargs):
            if session.get("role") not in roles:
                flash("You do not have permission to access that page.", "err")
                return redirect(url_for("books") if session.get("role") == "student" else url_for("dashboard"))
            return f(*args, **kwargs)
        return wrapped
    return decorate

@app.context_processor
def inject():
    return {"lib": config.LIBRARY_NAME, "current_role": session.get("role")}

def today(): return date.today().isoformat()

def fine_for(due, ret=None):
    end = datetime.strptime(ret or today(), "%Y-%m-%d").date()
    days = (end - datetime.strptime(due, "%Y-%m-%d").date()).days
    return max(0, days) * config.FINE_PER_DAY

# ---------- auth ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        u = one("SELECT * FROM users WHERE email=?", (email,))
        valid = False
        if u and u.get("is_active", 1) and u.get("password_hash"):
            try:
                valid = check_password_hash(u["password_hash"], request.form.get("password", ""))
            except (ValueError, TypeError):
                app.logger.warning("Invalid stored password hash for user ID %s", u["id"])
        if valid:
            session.clear()
            session["user_id"] = u["id"]
            session["user"] = u.get("email") or email
            session["role"] = u.get("role", "librarian")
            return redirect(url_for("books") if session["role"] == "student" else url_for("dashboard"))
        flash("Invalid email or password, or account disabled. Local administrators can use reset_admin.py to recover access.", "err")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ---------- account administration (admin only) ----------
@app.route("/users", methods=["GET", "POST"])
@role_required("admin")
def users():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "librarian")
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            flash("Enter a valid email address.", "err")
        elif len(password) < 10:
            flash("Use a password with at least 10 characters.", "err")
        elif role not in ("admin", "librarian", "student"):
            flash("Choose a valid role.", "err")
        elif one("SELECT id FROM users WHERE email=?", (email,)):
            flash("That email address already has an account.", "err")
        else:
            q("INSERT INTO users(username,email,password_hash,role,is_active) VALUES(?,?,?,?,1)",
              (email, email, generate_password_hash(password), role))
            flash(f"Account created for {email}.", "ok")
            return redirect(url_for("users"))
    rows = q("SELECT id, username, email, role, is_active FROM users ORDER BY email, username")
    return render_template("users.html", rows=rows)

@app.route("/users/<int:uid>/email", methods=["POST"])
@role_required("admin")
def user_email_update(uid):
    email = request.form.get("email", "").strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        flash("Enter a valid email address.", "err")
    elif one("SELECT id FROM users WHERE email=? AND id<>?", (email, uid)):
        flash("That email address is already in use.", "err")
    else:
        q("UPDATE users SET email=?, username=? WHERE id=?", (email, email, uid))
        if session.get("user_id") == uid:
            session["user"] = email
        flash("Login email updated.", "ok")
    return redirect(url_for("users"))

@app.route("/users/<int:uid>/toggle", methods=["POST"])
@role_required("admin")
def user_toggle(uid):
    target = one("SELECT id, is_active FROM users WHERE id=?", (uid,))
    if not target:
        flash("Account not found.", "err")
    elif target["id"] == session.get("user_id"):
        flash("You cannot disable your own account.", "err")
    else:
        q("UPDATE users SET is_active=? WHERE id=?", (0 if target["is_active"] else 1, uid))
        flash("Account status updated.", "ok")
    return redirect(url_for("users"))

# ---------- dashboard ----------
@app.route("/")
@role_required("admin", "librarian")
def dashboard():
    s = {
        "titles": one("SELECT COUNT(*) c FROM books")["c"],
        "copies": one("SELECT COALESCE(SUM(copies),0) c FROM books")["c"],
        "members": one("SELECT COUNT(*) c FROM members")["c"],
        "issued": one("SELECT COUNT(*) c FROM transactions WHERE return_date IS NULL")["c"],
        "overdue": one("SELECT COUNT(*) c FROM transactions WHERE return_date IS NULL AND due_date < ?", (today(),))["c"],
    }
    recent = q("""SELECT t.*, b.title, m.name FROM transactions t JOIN books b ON b.id=t.book_id
                  JOIN members m ON m.id=t.member_id ORDER BY t.id DESC LIMIT 8""")
    return render_template("dashboard.html", s=s, recent=recent)

# ---------- books ----------
@app.route("/books")
@login_required
def books():
    term = request.args.get("q", "").strip()
    if term:
        like = f"%{term}%"
        rows = q("""SELECT * FROM books WHERE title LIKE ? OR author LIKE ? OR isbn LIKE ? OR accession_no LIKE ?
                    OR category LIKE ? ORDER BY title""", (like,) * 5)
    else:
        rows = q("SELECT * FROM books ORDER BY title")
    return render_template("books.html", rows=rows, term=term)

@app.route("/books/cloud-search")
@login_required
def cloud_book_search():
    term = request.args.get("q", "").strip()[:200]
    results, errors = search_public(term) if term else ([], [])
    return render_template("cloud_books.html", term=term, results=results, error="; ".join(errors))

@app.route("/books/cloud-import", methods=["POST"])
@role_required("admin", "librarian")
def cloud_book_import():
    title = request.form.get("title", "").strip()[:255]
    if not title:
        flash("The online result has no title and cannot be imported.", "err")
        return redirect(url_for("cloud_book_search"))
    isbn = request.form.get("isbn", "").strip()[:30]
    if isbn and one("SELECT id FROM books WHERE isbn=?", (isbn,)):
        flash("A book with this ISBN is already in your local catalogue.", "err")
        return redirect(url_for("books"))
    # Accession numbers are local library identifiers, distinct from cloud ISBNs.
    accession = "CLD-" + (re.sub(r"[^A-Za-z0-9]", "", isbn)[-16:] if isbn else uuid.uuid4().hex[:12].upper())
    if one("SELECT id FROM books WHERE accession_no=?", (accession,)):
        accession = "CLD-" + uuid.uuid4().hex[:12].upper()
    values = (
        accession, title, request.form.get("author", "").strip()[:150], isbn,
        request.form.get("category", "").strip()[:80], request.form.get("publisher", "").strip()[:150],
        request.form.get("year", "").strip()[:10], 0, 0
    )
    try:
        q("""INSERT INTO books(accession_no,title,author,isbn,category,publisher,year,copies,available)
             VALUES(?,?,?,?,?,?,?,?,?)""", values)
        synced, sync_message = sync_book({"accession_no": accession, "title": title, "author": values[2],
            "isbn": isbn, "category": values[4], "publisher": values[5], "year": values[6]})
        msg = "Book imported from the online catalogue. Metadata saved with zero copies; update stock when you have the physical book."
        if firebase_configured():
            msg += " " + sync_message
        flash(msg, "ok")
    except Exception:
        flash("Could not import this book. It may already exist.", "err")
    return redirect(url_for("books"))

@app.route("/books/shared-cloud")
@login_required
def shared_cloud_books():
    term = request.args.get("q", "").strip()
    rows = search_shared_books(term)
    public, errors = search_public(term[:200]) if term else ([], [])
    return render_template("shared_cloud_books.html", term=term, rows=rows, public=public, errors=errors,
                           firebase_configured=firebase_configured())

@app.route("/books/sync-all", methods=["POST"])
@role_required("admin", "librarian")
def sync_all():
    if not firebase_configured():
        flash("Configure Firebase before synchronizing.", "err")
    else:
        count = 0
        for book in q("SELECT * FROM books ORDER BY id"):
            ok, message = sync_book(book)
            if not ok:
                flash(f"Synced {count} records before failure: {message}", "err")
                break
            count += 1
        else:
            flash(f"Synchronized {count} catalogue records.", "ok")
    return redirect(url_for("shared_cloud_books"))

@app.route("/books/shared-cloud-import", methods=["POST"])
@role_required("admin", "librarian")
def shared_cloud_book_import():
    title = request.form.get("title", "").strip()[:255]
    isbn = request.form.get("isbn", "").strip()[:30]
    if not title:
        flash("The cloud record has no title and cannot be imported.", "err")
    elif isbn and one("SELECT id FROM books WHERE isbn=?", (isbn,)):
        flash("A book with this ISBN is already in your local catalogue.", "err")
    else:
        accession = "CLD-" + (re.sub(r"[^A-Za-z0-9]", "", isbn)[-16:] if isbn else uuid.uuid4().hex[:12].upper())
        if one("SELECT id FROM books WHERE accession_no=?", (accession,)):
            accession = "CLD-" + uuid.uuid4().hex[:12].upper()
        fields = (accession, title, request.form.get("author", "").strip()[:150], isbn,
                  request.form.get("category", "").strip()[:80], request.form.get("publisher", "").strip()[:150],
                  request.form.get("year", "").strip()[:10])
        try:
            q("INSERT INTO books(accession_no,title,author,isbn,category,publisher,year,copies,available) VALUES(?,?,?,?,?,?,?,?,?)",
              fields + (0, 0))
            _, message = sync_book(dict(zip(("accession_no","title","author","isbn","category","publisher","year"), fields)))
            msg = "Book copied from the shared cloud catalogue. Verify physical stock before lending."
            if firebase_configured():
                msg += " " + message
            flash(msg, "ok")
        except Exception:
            flash("Could not import this cloud book; it may already exist.", "err")
    return redirect(url_for("shared_cloud_books"))

def book_fields(f):
    return (
        (f.get("accession_no") or "").strip(),
        (f.get("title") or "").strip(),
        (f.get("author") or "").strip(),
        (f.get("isbn") or "").strip(),
        (f.get("category") or "").strip(),
        (f.get("publisher") or "").strip(),
        (f.get("year") or "").strip(),
    )

@app.route("/books/add", methods=["GET", "POST"])
@role_required("admin", "librarian")
def book_add():
    if request.method == "POST":
        try:
            copies = max(0, int(request.form.get("copies") or 0))
            fields = book_fields(request.form)
            q("""INSERT INTO books(accession_no,title,author,isbn,category,publisher,year,copies,available)
                 VALUES(?,?,?,?,?,?,?,?,?)""", fields + (copies, copies))
            synced, message = sync_book(dict(zip(("accession_no","title","author","isbn","category","publisher","year"), fields)))
            flash("Book added." + (" " + message if firebase_configured() else ""), "ok")
            return redirect(url_for("books"))
        except Exception:
            flash("Could not save - accession number must be unique", "err")
    return render_template("book_form.html", b=request.form or {}, edit=False)

@app.route("/books/<int:bid>/edit", methods=["GET", "POST"])
@role_required("admin", "librarian")
def book_edit(bid):
    b = one("SELECT * FROM books WHERE id=?", (bid,))
    if not b: return redirect(url_for("books"))
    if request.method == "POST":
        try:
            copies = int(request.form.get("copies") or 0)
            if copies < 0: raise ValueError()
        except ValueError:
            flash("Enter a non-negative whole number of copies.", "err")
            return render_template("book_form.html", b=b, edit=True)
        out = b["copies"] - b["available"]
        if copies < out:
            flash(f"{out} copies are currently issued; copies cannot be less than that", "err")
        else:
            try:
                fields = book_fields(request.form)
                q("""UPDATE books SET accession_no=?,title=?,author=?,isbn=?,category=?,publisher=?,year=?,copies=?,available=?
                     WHERE id=?""", fields + (copies, copies - out, bid))
                synced, message = sync_book(dict(zip(("accession_no","title","author","isbn","category","publisher","year"), fields)))
                flash("Book updated." + (" " + message if firebase_configured() else ""), "ok")
                return redirect(url_for("books"))
            except Exception:
                flash("Accession number already exists", "err")
    return render_template("book_form.html", b=b, edit=True)

@app.route("/books/<int:bid>/delete", methods=["POST"])
@role_required("admin", "librarian")
def book_delete(bid):
    if one("SELECT id FROM transactions WHERE book_id=?", (bid,)):
        flash("Book has transaction history and cannot be deleted", "err")
    else:
        q("DELETE FROM books WHERE id=?", (bid,)); flash("Book deleted", "ok")
    return redirect(url_for("books"))

# ---------- members ----------
@app.route("/members")
@role_required("admin", "librarian")
def members():
    term = request.args.get("q", "").strip()
    like = f"%{term}%"
    rows = q("""SELECT m.*, (SELECT COUNT(*) FROM transactions t WHERE t.member_id=m.id AND t.return_date IS NULL) AS holding
                FROM members m WHERE m.name LIKE ? OR m.member_code LIKE ? OR m.phone LIKE ? ORDER BY m.name""", (like,) * 3)
    return render_template("members.html", rows=rows, term=term)

def member_fields(f):
    return (
        (f.get("member_code") or "").strip(),
        (f.get("name") or "").strip(),
        f.get("member_type") or "Reader",
        (f.get("phone") or "").strip(),
        (f.get("address") or "").strip(),
    )

@app.route("/members/add", methods=["GET", "POST"])
@role_required("admin", "librarian")
def member_add():
    if request.method == "POST":
        try:
            q("INSERT INTO members(member_code,name,member_type,phone,address,joined) VALUES(?,?,?,?,?,?)",
              member_fields(request.form) + (today(),))
            flash("Member added", "ok"); return redirect(url_for("members"))
        except Exception:
            flash("Member code must be unique", "err")
    return render_template("member_form.html", m=request.form or {}, edit=False)

@app.route("/members/<int:mid>/edit", methods=["GET", "POST"])
@role_required("admin", "librarian")
def member_edit(mid):
    m = one("SELECT * FROM members WHERE id=?", (mid,))
    if not m: return redirect(url_for("members"))
    if request.method == "POST":
        try:
            q("UPDATE members SET member_code=?,name=?,member_type=?,phone=?,address=? WHERE id=?", member_fields(request.form) + (mid,))
            flash("Member updated", "ok"); return redirect(url_for("members"))
        except Exception:
            flash("Member code already exists", "err")
    return render_template("member_form.html", m=m, edit=True)

@app.route("/members/<int:mid>/delete", methods=["POST"])
@role_required("admin", "librarian")
def member_delete(mid):
    if one("SELECT id FROM transactions WHERE member_id=?", (mid,)):
        flash("Member has transaction history and cannot be deleted", "err")
    else:
        q("DELETE FROM members WHERE id=?", (mid,)); flash("Member deleted", "ok")
    return redirect(url_for("members"))

# ---------- issue / return ----------
@app.route("/issue", methods=["GET", "POST"])
@role_required("admin", "librarian")
def issue():
    if request.method == "POST":
        try:
            days = int(request.form.get("days") or config.LOAN_DAYS)
            flash(operate('issue', request.form.get('book','').strip(), request.form.get('member','').strip(), days), 'ok')
        except (LoanError, ValueError) as exc:
            flash(str(exc), 'err')
        except Exception:
            app.logger.exception('Issue failed')
            flash('Issue failed; no changes committed. Please retry.', 'err')
        return redirect(url_for("issue"))
    return render_template("issue.html", days=config.LOAN_DAYS)

@app.route("/return", methods=["GET", "POST"])
@role_required("admin", "librarian")
def return_book():
    if request.method == "POST":
        try:
            flash(operate('return', request.form.get('code','').strip(), tid=request.form.get('tid')), 'ok')
        except (LoanError, ValueError) as exc:
            flash(str(exc), 'err')
        except Exception:
            app.logger.exception('Return failed; please retry')
            flash('Return failed; no changes committed.', 'err')
        return redirect(url_for("return_book"))
    rows = q("""SELECT t.*, b.title, b.accession_no, m.name, m.member_code FROM transactions t
                JOIN books b ON b.id=t.book_id JOIN members m ON m.id=t.member_id
                WHERE t.return_date IS NULL ORDER BY t.due_date""")
    for r in rows:
        r["overdue"] = r["due_date"] < today(); r["fine_now"] = fine_for(r["due_date"])
    return render_template("return.html", rows=rows)

# ---------- reports ----------
@app.route("/reports")
@role_required("admin", "librarian")
def reports():
    month = today()[:7]
    d = {
        "month_issues": one("SELECT COUNT(*) c FROM transactions WHERE issue_date LIKE ?", (month + "%",))["c"],
        "total_issues": one("SELECT COUNT(*) c FROM transactions")["c"],
        "fines": one("SELECT COALESCE(SUM(fine),0) c FROM transactions")["c"],
        "top_books": q("""SELECT b.title, COUNT(*) c FROM transactions t JOIN books b ON b.id=t.book_id
                          GROUP BY b.id, b.title ORDER BY c DESC LIMIT 5"""),
        "top_members": q("""SELECT m.name, COUNT(*) c FROM transactions t JOIN members m ON m.id=t.member_id
                            GROUP BY m.id, m.name ORDER BY c DESC LIMIT 5"""),
        "by_category": q("""SELECT COALESCE(b.category,'Uncategorised') cat, COUNT(*) c FROM transactions t
                            JOIN books b ON b.id=t.book_id GROUP BY b.category ORDER BY c DESC"""),
        "monthly": q("""SELECT SUBSTR(issue_date,1,7) mth, COUNT(*) c FROM transactions GROUP BY mth ORDER BY mth DESC LIMIT 12"""),
        "overdue": q("""SELECT t.*, b.title, m.name, m.phone FROM transactions t JOIN books b ON b.id=t.book_id
                        JOIN members m ON m.id=t.member_id WHERE t.return_date IS NULL AND t.due_date < ? ORDER BY t.due_date""", (today(),)),
        "never": q("""SELECT title, author FROM books WHERE NOT EXISTS (SELECT 1 FROM transactions t WHERE t.book_id=books.id) ORDER BY title LIMIT 10"""),
    }
    for r in d["overdue"]: r["fine_now"] = fine_for(r["due_date"])
    mx = max([x["c"] for x in d["top_books"]] + [1])
    return render_template("reports.html", d=d, mx=mx)

def csv_response(name, header, rows):
    buf = io.StringIO(); w = csv.writer(buf); w.writerow(header); w.writerows(rows)
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={name}.csv"})

@app.route("/export/<what>")
@role_required("admin", "librarian")
def export(what):
    if what == "books":
        r = q("SELECT accession_no,title,author,isbn,category,publisher,year,copies,available FROM books ORDER BY title")
        return csv_response("catalogue", ["Accession", "Title", "Author", "ISBN", "Category", "Publisher", "Year", "Copies", "Available"], [list(x.values()) for x in r])
    r = q("""SELECT b.accession_no, b.title, m.member_code, m.name, t.issue_date, t.due_date, t.return_date, t.fine
             FROM transactions t JOIN books b ON b.id=t.book_id JOIN members m ON m.id=t.member_id ORDER BY t.id DESC""")
    return csv_response("transactions", ["Accession", "Title", "Member code", "Member", "Issued", "Due", "Returned", "Fine"], [list(x.values()) for x in r])

if __name__ == "__main__":
    init_db()
    print(f"GranthLok running at http://127.0.0.1:5000  (first login: {config.INITIAL_ADMIN_EMAIL} / password from GL_ADMIN_PASSWORD)")
    app.run(host="127.0.0.1", port=5000, debug=False)
