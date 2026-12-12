"""Atomic loan operations, independent of Flask."""
from datetime import date, timedelta
from db import get_conn, MYSQL
import config

class LoanError(ValueError): pass

def operate(action, code='', member='', days=14, tid=None):
    conn=get_conn()
    try:
        if MYSQL: conn.begin()
        else: conn.execute('BEGIN IMMEDIATE')
        cur=conn.cursor()
        def run(sql,args=()):
            cur.execute(sql.replace('?', '%s') if MYSQL else sql,args)
            return cur
        def row(sql,args=()):
            r=run(sql,args).fetchone(); return dict(r) if r else None
        lock=' FOR UPDATE' if MYSQL else ''
        today=date.today()
        if action=='issue':
            if not code or not member: raise LoanError('Enter book and member codes.')
            if not 1 <= days <= 365: raise LoanError('Loan period must be 1–365 days.')
            m=row('SELECT * FROM members WHERE member_code=?'+lock,(member,))
            if not m: raise LoanError('Member not found.')
            b=row('SELECT * FROM books WHERE accession_no=?'+lock,(code,))
            if not b:
                matches=run('SELECT * FROM books WHERE isbn=?'+lock,(code,)).fetchall()
                if len(matches)>1: raise LoanError('Multiple books match ISBN. Use accession number.')
                b=dict(matches[0]) if matches else None
            if not b: raise LoanError('Book not found.')
            if b['available']<1: raise LoanError('No physical copy available.')
            if row('SELECT id FROM transactions WHERE member_id=? AND book_id=? AND return_date IS NULL'+lock,(m['id'],b['id'])): raise LoanError('Member already holds this book.')
            held=run('SELECT id FROM transactions WHERE member_id=? AND return_date IS NULL'+lock,(m['id'],)).fetchall()
            if len(held)>=config.MAX_BOOKS_PER_MEMBER: raise LoanError('Member reached loan limit.')
            due=(today+timedelta(days=days)).isoformat()
            run('UPDATE books SET available=available-1 WHERE id=? AND available>0',(b['id'],))
            if cur.rowcount!=1: raise LoanError('No physical copy available.')
            run('INSERT INTO transactions(book_id,member_id,issue_date,due_date) VALUES(?,?,?,?)',(b['id'],m['id'],today.isoformat(),due))
            message=f"Issued '{b['title']}' to {m['name']} – due {due}"
        else:
            if tid:
                t=row('SELECT * FROM transactions WHERE id=? AND return_date IS NULL'+lock,(tid,))
            else:
                if not code: raise LoanError('Enter a book code.')
                matches=run('SELECT t.* FROM transactions t JOIN books b ON b.id=t.book_id WHERE t.return_date IS NULL AND (b.accession_no=? OR b.isbn=?)'+lock,(code,code)).fetchall()
                if len(matches)>1: raise LoanError('Multiple open loans. Select the member’s loan from the table.')
                t=dict(matches[0]) if matches else None
            if not t: raise LoanError('No open loan found.')
            fine=max(0,(today-date.fromisoformat(t['due_date'])).days)*config.FINE_PER_DAY
            run('UPDATE transactions SET return_date=?,fine=? WHERE id=? AND return_date IS NULL',(today.isoformat(),fine,t['id']))
            if cur.rowcount!=1: raise LoanError('Loan already returned.')
            run('UPDATE books SET available=available+1 WHERE id=? AND available<copies',(t['book_id'],))
            if cur.rowcount!=1: raise LoanError('Inventory inconsistency. Ask administrator to review stock.')
            message='Book returned'+(f' – fine Rs {fine}' if fine else '')
        conn.commit(); return message
    except Exception:
        conn.rollback(); raise
    finally: conn.close()
