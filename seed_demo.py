"""Optional: load sample books/members.  python seed_demo.py"""
from db import q, one, init_db
init_db()
books = [("B001","Wings of Fire","A.P.J. Abdul Kalam","9788173711466","Biography","Universities Press","1999",3),
 ("B002","Godaan","Premchand","9788171670000","Fiction","Rajkamal","1936",2),
 ("B003","Discovery of India","Jawaharlal Nehru","9780143031031","History","Penguin","1946",2),
 ("B004","NCERT Science Class 8","NCERT","9788174505000","Textbook","NCERT","2020",5),
 ("B005","Malgudi Days","R.K. Narayan","9780143039655","Fiction","Penguin","1943",2),
 ("B006","Panchatantra Tales","Vishnu Sharma","9788129114000","Children","Rupa","2010",4)]
for b in books:
    if not one("SELECT id FROM books WHERE accession_no=?", (b[0],)):
        q("INSERT INTO books(accession_no,title,author,isbn,category,publisher,year,copies,available) VALUES(?,?,?,?,?,?,?,?,?)", b + (b[7],))
for m in [("M001","Asha Devi","Reader","9000000001","Ward 3"),("M002","Ravi Kumar","Student","9000000002","Class 9"),("M003","Sunita Patil","Reader","9000000003","Ward 5")]:
    if not one("SELECT id FROM members WHERE member_code=?", (m[0],)):
        q("INSERT INTO members(member_code,name,member_type,phone,address,joined) VALUES(?,?,?,?,?,'2026-01-01')", m)
print("Demo data loaded.")
