"""Live diagnostics. Does not print keys or write to Firestore."""
from cloud_books import open_library, google_books, google_key, error_message
from cloud_sync import firestore_client, diagnosis
for name,fn in [('Open Library',open_library),('Google Books',google_books)]:
    if name=='Google Books' and not google_key(): print(name+': skipped (no API key)'); continue
    try: print(name+': connected; '+str(len(fn('Digital Electronics')))+' results')
    except Exception as e: print(name+': '+error_message(e))
try:
    c=firestore_client()
    if c is None: print('Firebase: not configured')
    else: print('Firebase: read successful; '+str(len(list(c.collection('granthlok_books').limit(1).stream(timeout=10))))+' sample records')
except Exception as e: print(diagnosis(e))
