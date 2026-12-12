"""Run with python -m unittest -v test_project. Uses temporary SQLite only."""
import tempfile, unittest, re
from pathlib import Path
from unittest.mock import patch
import config, db
from lending import operate, LoanError

class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.p=patch.object(config,'SQLITE_PATH',str(Path(self.tmp.name)/'nested'/'test.db')); self.p.start(); self.addCleanup(self.p.stop)
        self.p=patch.object(db,'MYSQL',False); self.p.start(); self.addCleanup(self.p.stop)
        db.init_db()
        db.q("INSERT INTO books(accession_no,title,copies,available) VALUES('B1','Test book',1,1)")
        db.q("INSERT INTO members(member_code,name) VALUES('M1','Test member')")
    def test_issue_return(self):
        operate('issue','B1','M1',14)
        self.assertEqual(db.one('SELECT available FROM books')['available'],0)
        with self.assertRaises(LoanError): operate('issue','B1','M1',14)
        tid=db.one('SELECT id FROM transactions')['id']; operate('return',tid=tid)
        self.assertEqual(db.one('SELECT available FROM books')['available'],1)
        with self.assertRaises(LoanError): operate('return',tid=tid)
    def test_bad_duration(self):
        with self.assertRaises(LoanError): operate('issue','B1','M1',-1)
        self.assertEqual(db.one('SELECT available FROM books')['available'],1)
    def test_web(self):
        from app import app
        app.config.update(TESTING=True)
        with app.test_client() as c:
            html=c.get('/login').get_data(as_text=True)
            token=re.search(r'name="csrf_token" value="([^"]+)"',html).group(1)
            r=c.post('/login',data=dict(email=config.INITIAL_ADMIN_EMAIL,password=config.INITIAL_ADMIN_PASSWORD,csrf_token=token),follow_redirects=True)
            self.assertEqual(r.status_code,200)
            with c.session_transaction() as sess:
                self.assertEqual(sess.get('role'), 'admin')
                self.assertEqual(sess.get('user'), config.INITIAL_ADMIN_EMAIL)
            self.assertEqual(r.request.path, '/')
            for path in ('/','/books','/members','/issue','/return','/reports','/users','/books/cloud-search'):
                self.assertEqual(c.get(path).status_code,200,path)
            for path,data in [('/issue',dict(book='B1',member='M1',days='14')),('/return',dict(code='B1'))]:
                html=c.get(path).get_data(as_text=True); token=re.search(r'name="csrf_token" value="([^"]+)"',html).group(1)
                self.assertEqual(c.post(path,data=dict(data,csrf_token=token),follow_redirects=True).status_code,200)
            self.assertEqual(db.one('SELECT available FROM books')['available'],1)
            for path in ('/books/shared-cloud',):
                res=c.get(path)
                self.assertEqual(res.status_code,200)
                body=res.get_data(as_text=True)
                self.assertIn('flash info',body)
                self.assertNotIn('flash err',body)
            db.q('UPDATE users SET is_active=0')
            self.assertEqual(c.get('/').status_code,302)
    def test_cloud_retry_and_errors(self):
        import io, json
        from urllib.error import URLError
        import cloud_books
        payload=json.dumps({'docs':[{'key':'/works/OL1W','title':'Retry Book','author_name':['Author']}]}).encode()
        class FakeResp(io.BytesIO):
            headers={}
            def __enter__(self): return self
            def __exit__(self,*a): pass
        calls={'n':0}
        def fake_urlopen(req,timeout=None):
            calls['n']+=1
            if calls['n']<2:
                raise URLError(ConnectionResetError(10054,'reset'))
            return FakeResp(payload)
        with patch.object(cloud_books,'urlopen',side_effect=fake_urlopen), patch.object(cloud_books.time,'sleep'):
            rows=cloud_books.open_library('Retry Book')
        self.assertEqual(calls['n'],2)
        self.assertEqual(rows[0]['title'],'Retry Book')
        self.assertIn('reset',cloud_books.error_message(URLError(ConnectionResetError(10054,'reset'))).lower())
        self.assertIn('timed out',cloud_books.error_message(TimeoutError('timed out')).lower())
        self.assertIn('dns',cloud_books.error_message(URLError('getaddrinfo failed')).lower())
