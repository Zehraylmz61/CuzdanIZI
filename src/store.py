import json
import sqlite3
from contextlib import contextmanager

from src.config import STATE
from src.text import normalize


@contextmanager
def connect():
    STATE.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(STATE / "fintrack.db", timeout=30)
    db.row_factory = sqlite3.Row
    db.create_function("norm", 1, normalize, deterministic=True)
    db.execute("PRAGMA foreign_keys=ON")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize():
    with connect() as db:
        columns=lambda table:{r['name'] for r in db.execute(f'PRAGMA table_info({table})')}
        if columns('documents') and 'user_id' not in columns('documents'):
            backup=STATE/'backups/before-accounts.db';backup.parent.mkdir(parents=True,exist_ok=True)
            if not backup.exists():
                target=sqlite3.connect(backup)
                try:db.backup(target)
                finally:target.close()
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('PRAGMA foreign_keys=OFF')
        db.execute('BEGIN IMMEDIATE')
        db.execute('''CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            display_name TEXT NOT NULL, password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        definitions={
            'documents':'''id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), fingerprint TEXT NOT NULL,
                merchant TEXT NOT NULL,date TEXT NOT NULL,text TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id,fingerprint)''',
            'category_feedback':'''user_id INTEGER REFERENCES users(id), description_key TEXT NOT NULL,category TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(user_id,description_key)''',
            'receipt_alias_feedback':'''user_id INTEGER REFERENCES users(id),alias_key TEXT NOT NULL,merchant_key TEXT NOT NULL,
                document_type TEXT NOT NULL,raw_description TEXT NOT NULL,canonical_description TEXT NOT NULL,category TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(user_id,alias_key,merchant_key,document_type)'''}
        for table,definition in definitions.items():
            old=columns(table)
            if old and 'user_id' not in old:
                # Keep document IDs intact so existing expense foreign keys remain valid.
                db.execute(f'CREATE TABLE {table}_accounts ({definition})')
                names=','.join(sorted(old))
                db.execute(f'INSERT INTO {table}_accounts ({names}) SELECT {names} FROM {table}')
                db.execute(f'DROP TABLE {table}')
                db.execute(f'ALTER TABLE {table}_accounts RENAME TO {table}')
            elif not old:db.execute(f'CREATE TABLE {table} ({definition})')
        db.execute('''CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY,document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
            description TEXT NOT NULL,amount_cents INTEGER NOT NULL CHECK(amount_cents>0),
            category TEXT NOT NULL,confidence REAL,corrected INTEGER NOT NULL DEFAULT 0,anomaly TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            csrf_token TEXT NOT NULL,expires_at INTEGER NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
        db.execute('''CREATE TABLE IF NOT EXISTS auth_attempts (
            attempt_key TEXT PRIMARY KEY,failures INTEGER NOT NULL,window_start INTEGER NOT NULL)''')
        for name,table,keys in [('expense_category','expenses','category'),('document_date','documents','date'),
                                ('document_owner','documents','user_id,date'),('session_expiry','sessions','expires_at')]:
            db.execute(f'CREATE INDEX IF NOT EXISTS {name} ON {table}({keys})')
        if db.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Veritabanı ilişki kontrolü başarısız.')
        db.execute('PRAGMA user_version=2');db.commit();db.execute('PRAGMA foreign_keys=ON')


def category_feedback(description,user_id=None):
    import sqlite3
    from src.products import clean_product
    try:
        with connect() as db:
            row = db.execute("SELECT category FROM category_feedback WHERE description_key=? AND user_id IS ?", (clean_product(description),user_id)).fetchone()
        return row[0] if row else None
    except sqlite3.OperationalError:
        return None


def save_feedback(db, description, category,user_id=None):
    from src.products import clean_product
    db.execute("INSERT INTO category_feedback(user_id,description_key,category) VALUES(?,?,?) ON CONFLICT(user_id,description_key) DO UPDATE SET category=excluded.category,updated_at=CURRENT_TIMESTAMP", (user_id,clean_product(description),category))


def receipt_alias_feedback(description,merchant,document_type='unknown',user_id=None):
    from src.products import clean_product
    try:
        with connect() as db:
            row=db.execute('SELECT * FROM receipt_alias_feedback WHERE alias_key=? AND merchant_key=? AND document_type=? AND user_id IS ?',(clean_product(description),normalize(merchant),document_type,user_id)).fetchone()
        return dict(row) if row else None
    except sqlite3.OperationalError:return None


def save_receipt_alias(db,raw_description,canonical_description,category,merchant,document_type='unknown',user_id=None):
    from src.products import clean_product
    db.execute('''INSERT INTO receipt_alias_feedback(user_id,alias_key,merchant_key,document_type,raw_description,canonical_description,category)
      VALUES(?,?,?,?,?,?,?) ON CONFLICT(user_id,alias_key,merchant_key,document_type) DO UPDATE SET
      raw_description=excluded.raw_description,canonical_description=excluded.canonical_description,category=excluded.category,updated_at=CURRENT_TIMESTAMP''',
      (user_id,clean_product(raw_description),normalize(merchant),document_type,raw_description,canonical_description,category))


def all_expenses(user_id=None):
    with connect() as db:
        rows = db.execute("SELECT e.*, d.merchant, d.date FROM expenses e JOIN documents d ON e.document_id=d.id WHERE d.user_id IS ? ORDER BY d.date DESC, e.id DESC",(user_id,)).fetchall()
    return [{**dict(r), "anomaly": json.loads(r["anomaly"])} for r in rows]
