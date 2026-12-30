import hashlib
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from api.main import app
from src import auth,store
from tests.test_api import record

PASSWORD='Test-password-2026'


@pytest.fixture
def clients(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'STATE',tmp_path)
    with TestClient(app) as a:
        b=TestClient(app);anonymous=TestClient(app)
        try:yield a,b,anonymous
        finally:b.close();anonymous.close()


def register(client,email='first@example.test'):
    response=client.post('/api/auth/register',json={'email':email,'password':PASSWORD,'display_name':'Deneme Kullanıcısı'})
    assert response.status_code==201,response.text
    data=response.json();client.headers['X-CSRF-Token']=data['csrf_token']
    return data


def test_anonymous_requests_cannot_access_any_personal_endpoint(clients):
    a,_,_=clients
    for path in ['/api/auth/me','/api/categories','/api/expenses','/api/summary','/api/documents/1','/api/training-data/export','/api/reports']:
        assert a.get(path).status_code==401,path
    for path,body in [('/api/classify',{'description':'SÜT'}),('/api/chat',{'question':'Harcamalarım ne kadar?'}),
                      ('/api/receipts/preview-text',{'text':'MARKET\nSÜT 10,00'}),('/api/receipts/confirm',record())]:
        assert a.post(path,json=body).status_code==401,path
    assert a.post('/api/receipts/preview',files={'file':('file.txt',b'MARKET SUT 10,00')}).status_code==401
    assert a.delete('/api/documents/1').status_code==401
    assert a.patch('/api/expenses/1/category',json={'category':'Gıda'}).status_code==401
    assert a.get('/api/health').status_code==200


def test_registration_persists_salted_hash_and_only_hashed_session_token(clients):
    a,_,_=clients;data=register(a,'FIRST@Example.Test')
    assert data['user']['email']=='first@example.test'
    assert 'password_hash' not in data['user']
    with store.connect() as db:
        row=db.execute('SELECT * FROM users').fetchone();session=db.execute('SELECT * FROM sessions').fetchone()
    assert auth.verify_password(PASSWORD,row['password_hash'])
    assert PASSWORD not in row['password_hash'] and row['password_hash'].startswith('scrypt$')
    assert session['token_hash']==hashlib.sha256(a.cookies.get(auth.COOKIE).encode()).hexdigest()
    assert session['token_hash']!=a.cookies.get(auth.COOKIE)
    cookie=a.get('/api/auth/me');assert cookie.headers['cache-control']=='no-store'
    duplicate=a.post('/api/auth/register',json={'email':' first@example.test ','password':PASSWORD,'display_name':'Başka Ad'})
    assert duplicate.status_code==409
    assert a.get('/api/auth/me').json()['user']['id']==data['user']['id']


def test_login_cookie_logout_and_revoked_token_replay(clients):
    a,b,anonymous=clients;register(a)
    response=b.post('/api/auth/login',json={'email':'first@example.test','password':PASSWORD})
    assert response.status_code==200
    cookie=response.headers['set-cookie'].lower()
    assert 'httponly' in cookie and 'samesite=lax' in cookie and 'max-age=604800' in cookie
    b.headers['X-CSRF-Token']=response.json()['csrf_token'];token=b.cookies.get(auth.COOKIE)
    assert b.post('/api/auth/logout').status_code==204
    assert b.get('/api/auth/me').status_code==401
    anonymous.cookies.set(auth.COOKIE,token,domain='testserver.local',path='/')
    assert anonymous.get('/api/expenses').status_code==401
    assert a.get('/api/auth/me').status_code==200  # Other sessions are independent.


def test_csrf_and_cross_origin_requests_are_rejected(clients):
    a,b,_=clients;data=register(a)
    assert a.post('/api/receipts/confirm',json=record(),headers={'X-CSRF-Token':''}).status_code==403
    assert a.post('/api/auth/logout',headers={'X-CSRF-Token':'incorrect'}).status_code==403
    assert a.post('/api/auth/logout',headers={'X-CSRF-Token':b'\xff'}).status_code==403
    assert a.post('/api/receipts/confirm',json=record(),headers={'Origin':'https://untrusted.example'}).status_code==403
    assert b.post('/api/auth/login',json={'email':'first@example.test','password':PASSWORD},headers={'Origin':'https://untrusted.example'}).status_code==403
    assert a.post('/api/receipts/confirm',json=record(),headers={'Origin':'http://testserver','X-CSRF-Token':data['csrf_token']}).status_code==201


def test_expired_session_and_secure_cookie_setting(clients,monkeypatch):
    a,_,_=clients;monkeypatch.setenv('FINTRACK_COOKIE_SECURE','true')
    response=a.post('/api/auth/register',json={'email':'secure@example.test','password':PASSWORD,'display_name':'Güvenli Hesap'})
    assert '; Secure' in response.headers['set-cookie']
    token=response.cookies.get(auth.COOKIE)
    a.cookies.clear();a.cookies.set(auth.COOKIE,token,domain='testserver.local',path='/')
    with store.connect() as db:db.execute('UPDATE sessions SET expires_at=1')
    assert a.get('/api/auth/me').status_code==401


def test_two_accounts_isolate_documents_expenses_chat_and_duplicate_receipts(clients):
    a,b,_=clients;register(a);register(b,'second@example.test')
    body=record('ONLY_FIRST_SECRET_MARKET meyve suyu',amount=12345)
    first=a.post('/api/receipts/confirm',json=body).json()['document_id']
    assert b.get('/api/expenses').json()==[]
    assert b.get('/api/summary').json()['total_cents']==0
    assert b.get(f'/api/documents/{first}').status_code==404
    assert b.delete(f'/api/documents/{first}').status_code==404
    expense=a.get('/api/expenses').json()[0]
    assert b.patch(f"/api/expenses/{expense['id']}/category",json={'category':'Giyim'}).status_code==404
    chat=b.post('/api/chat',json={'question':'ONLY_FIRST_SECRET_MARKET meyve suyu harcamam ne kadar?'}).json()
    assert chat['facts']['total_cents']==0
    assert all(s.get('document_id')!=first for s in chat['sources'])
    assert a.post('/api/receipts/confirm',json=body).status_code==409
    assert b.post('/api/receipts/confirm',json=body).status_code==201
    assert a.get('/api/summary').json()['document_count']==1
    assert b.get('/api/summary').json()['document_count']==1


def test_feedback_and_training_export_are_private(clients):
    a,b,_=clients;register(a);register(b,'second@example.test')
    body=record('first-review');body['remember_product_names']=True
    body['items'][0].update(description='nar suyu',raw_description='QZXNR 77',user_corrected=True)
    assert a.post('/api/receipts/confirm',json=body).status_code==201
    own=a.post('/api/classify',json={'description':'QZXNR 77','merchant':'Test Market'}).json()
    other=b.post('/api/classify',json={'description':'QZXNR 77','merchant':'Test Market'}).json()
    assert own['method']=='merchant_alias' and other['method']!='merchant_alias'
    assert a.get('/api/training-data/export').text
    assert b.get('/api/training-data/export').text==''
    expense=a.get('/api/expenses').json()[0]
    assert a.patch(f"/api/expenses/{expense['id']}/category",json={'category':'Giyim'}).status_code==200
    assert a.post('/api/classify',json={'description':'nar suyu'}).json()['method']=='user_correction'
    assert b.post('/api/classify',json={'description':'nar suyu'}).json()['category']=='Gıda'


def test_other_account_history_is_not_used_for_anomaly_detection(clients):
    a,b,_=clients;register(a);register(b,'second@example.test')
    for i in range(15):assert a.post('/api/receipts/confirm',json=record('history '+str(i))).status_code==201
    assert b.post('/api/receipts/confirm',json=record('new owner',amount=999999)).status_code==201
    assert b.get('/api/expenses').json()[0]['anomaly']['status']=='insufficient_history'


def test_accounts_and_sessions_survive_database_reinitialization(clients):
    a,b,_=clients;data=register(a);token=a.cookies.get(auth.COOKIE)
    store.initialize();b.cookies.set(auth.COOKIE,token,domain='testserver.local',path='/')
    assert b.get('/api/auth/me').json()['user']==data['user']
    response=b.post('/api/auth/login',json={'email':'first@example.test','password':PASSWORD})
    assert response.status_code==200 and b.cookies.get(auth.COOKIE)!=token
    a.cookies.clear();a.cookies.set(auth.COOKIE,token,domain='testserver.local',path='/')
    assert a.get('/api/auth/me').status_code==401


def test_login_errors_are_generic_and_failed_attempts_are_limited(clients,monkeypatch):
    a,b,_=clients;register(a)
    missing=b.post('/api/auth/login',json={'email':'missing@example.test','password':PASSWORD})
    for _ in range(5):
        bad=b.post('/api/auth/login',json={'email':'first@example.test','password':'Wrong-password'})
        assert bad.status_code==401 and bad.json()==missing.json()
    assert b.post('/api/auth/login',json={'email':'first@example.test','password':PASSWORD}).status_code==429
    future=int(time.time())+901;monkeypatch.setattr(auth.time,'time',lambda:future)
    assert b.post('/api/auth/login',json={'email':'first@example.test','password':PASSWORD}).status_code==200


@pytest.mark.parametrize('changes',[{'email':'invalid'},{'email':"a' OR 1=1 --"},{'password':'short'},{'display_name':'  '}])
def test_invalid_registration_does_not_create_accounts(clients,changes):
    a,_,_=clients;body={'email':'valid@example.test','password':PASSWORD,'display_name':'Valid Name',**changes}
    assert a.post('/api/auth/register',json=body).status_code==422
    with store.connect() as db:assert db.execute('SELECT COUNT(*) FROM users').fetchone()[0]==0


def test_legacy_database_migration_preserves_records_and_assigns_only_first_account(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'STATE',tmp_path)
    db=sqlite3.connect(tmp_path/'fintrack.db')
    db.executescript('''CREATE TABLE documents(id INTEGER PRIMARY KEY,fingerprint TEXT UNIQUE NOT NULL,merchant TEXT NOT NULL,date TEXT NOT NULL,text TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE expenses(id INTEGER PRIMARY KEY,document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,description TEXT NOT NULL,amount_cents INTEGER NOT NULL,category TEXT NOT NULL,confidence REAL,corrected INTEGER DEFAULT 0,anomaly TEXT NOT NULL);
        CREATE TABLE category_feedback(description_key TEXT PRIMARY KEY,category TEXT NOT NULL,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE receipt_alias_feedback(alias_key TEXT,merchant_key TEXT,document_type TEXT,raw_description TEXT,canonical_description TEXT,category TEXT,updated_at TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(alias_key,merchant_key,document_type));
        INSERT INTO documents(id,fingerprint,merchant,date,text) VALUES(42,'legacy-hash','Eski Market','2026-11-20','Eski fiş');
        INSERT INTO expenses VALUES(7,42,'süt',2500,'Gıda',NULL,0,'{"status":"insufficient_history","is_anomaly":false}');
        INSERT INTO category_feedback(description_key,category) VALUES('ozel urun','Gıda');
        INSERT INTO receipt_alias_feedback(alias_key,merchant_key,document_type,raw_description,canonical_description,category) VALUES('legacy','eski market','unknown','LEGACY','süt','Gıda');''')
    db.commit();db.close()
    with TestClient(app) as a:
        assert (tmp_path/'backups/before-accounts.db').exists()
        with store.connect() as db:
            assert db.execute('SELECT user_id FROM documents WHERE id=42').fetchone()[0] is None
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
        register(a)
        assert a.get('/api/expenses').json()[0]['id']==7
        assert a.get('/api/documents/42').json()['text']=='Eski fiş'
        b=TestClient(app)
        try:
            register(b,'second@example.test');assert b.get('/api/expenses').json()==[]
            store.initialize();assert a.get('/api/summary').json()['total_cents']==2500
            assert b.delete('/api/documents/42').status_code==404
            assert a.delete('/api/documents/42').status_code==200
            with store.connect() as db:assert db.execute('SELECT COUNT(*) FROM expenses').fetchone()[0]==0
        finally:b.close()
