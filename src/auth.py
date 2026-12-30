"""Database accounts and revocable, cookie-based sessions."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time

from fastapi import APIRouter,Depends,HTTPException,Request,Response
from pydantic import BaseModel,Field,field_validator

from src.store import connect

COOKIE='fintrack_session'
TTL=7*24*60*60
SCRYPT_N=2**17
router=APIRouter(prefix='/api/auth',tags=['Hesap'])


def hash_password(password):
    salt=secrets.token_bytes(16)
    digest=hashlib.scrypt(password.encode(),salt=salt,n=SCRYPT_N,r=8,p=1,maxmem=192*1024*1024,dklen=32)
    return f'scrypt${salt.hex()}${digest.hex()}'


def verify_password(password,encoded):
    try:
        algorithm,salt,expected=encoded.split('$')
        if algorithm!='scrypt':return False
        actual=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=SCRYPT_N,r=8,p=1,maxmem=192*1024*1024,dklen=32)
        return hmac.compare_digest(actual,bytes.fromhex(expected))
    except (ValueError,TypeError):return False


# Unknown accounts still perform the same password hashing work.
DUMMY_PASSWORD='scrypt$'+'00'*16+'$'+'00'*32


class Credentials(BaseModel):
    email: str=Field(min_length=3,max_length=254)
    password: str=Field(min_length=8,max_length=128)

    @field_validator('email')
    @classmethod
    def valid_email(cls,value):
        value=value.strip().casefold()
        if not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}",value) or '..' in value or len(value.split('@')[0])>64:
            raise ValueError('Geçerli bir e-posta adresi girin.')
        return value


class Registration(Credentials):
    display_name: str=Field(min_length=2,max_length=80)

    @field_validator('display_name')
    @classmethod
    def valid_name(cls,value):
        value=' '.join(value.split())
        if len(value)<2:raise ValueError('Ad soyad en az 2 karakter olmalı.')
        return value


def origin_check(request:Request):
    origin=request.headers.get('origin')
    if (origin and origin!=str(request.base_url).rstrip('/')) or request.headers.get('sec-fetch-site')=='cross-site':
        raise HTTPException(403,'İstek kaynağı doğrulanamadı.')


def token_hash(token):return hashlib.sha256(token.encode()).hexdigest()


def current_user(request:Request):
    token=request.cookies.get(COOKIE,'')
    if not token or len(token)>200:raise HTTPException(401,'Devam etmek için giriş yapın.')
    with connect() as db:
        row=db.execute('''SELECT u.id,u.email,u.display_name,s.csrf_token FROM sessions s JOIN users u ON u.id=s.user_id
            WHERE s.token_hash=? AND s.expires_at>?''',(token_hash(token),int(time.time()))).fetchone()
    if not row:raise HTTPException(401,'Oturumunuz sona erdi. Yeniden giriş yapın.')
    if request.method not in {'GET','HEAD','OPTIONS'}:
        origin_check(request)
        if not hmac.compare_digest(request.headers.get('x-csrf-token','').encode(),row['csrf_token'].encode()):
            raise HTTPException(403,'Oturum doğrulanamadı. Sayfayı yenileyin.')
    return dict(row)


def public_user(row):return {key:row[key] for key in ['id','email','display_name']}


def create_session(db,user_id,request,response):
    previous=request.cookies.get(COOKIE)
    if previous:db.execute('DELETE FROM sessions WHERE token_hash=?',(token_hash(previous),))
    token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(32);now=int(time.time())
    db.execute('DELETE FROM sessions WHERE expires_at<=?',(now,))
    db.execute('INSERT INTO sessions(token_hash,user_id,csrf_token,expires_at) VALUES(?,?,?,?)',(token_hash(token),user_id,csrf,now+TTL))
    response.set_cookie(COOKIE,token,max_age=TTL,httponly=True,samesite='lax',
                        secure=request.url.scheme=='https' or os.getenv('FINTRACK_COOKIE_SECURE','false').lower()=='true',path='/')
    response.headers['Cache-Control']='no-store'
    return csrf


def attempt_keys(request,email):
    ip=request.client.host if request.client else 'unknown'
    return [(token_hash('login:'+ip+':'+email),5),(token_hash('ip:'+ip),30)]


@router.post('/register',status_code=201)
def register(body:Registration,request:Request,response:Response):
    origin_check(request)
    encoded=hash_password(body.password)
    try:
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            first=db.execute('SELECT 1 FROM users LIMIT 1').fetchone() is None
            user_id=db.execute('INSERT INTO users(email,display_name,password_hash) VALUES(?,?,?)',(body.email,body.display_name,encoded)).lastrowid
            if first:
                for table in ['documents','category_feedback','receipt_alias_feedback']:
                    db.execute(f'UPDATE {table} SET user_id=? WHERE user_id IS NULL',(user_id,))
            csrf=create_session(db,user_id,request,response)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409,'Bu e-posta adresiyle bir hesap zaten var.') from exc
    return {'user':{'id':user_id,'email':body.email,'display_name':body.display_name},'csrf_token':csrf}


@router.post('/login')
def login(body:Credentials,request:Request,response:Response):
    origin_check(request);now=int(time.time());keys=attempt_keys(request,body.email)
    with connect() as db:
        for key,limit in keys:
            attempt=db.execute('SELECT * FROM auth_attempts WHERE attempt_key=?',(key,)).fetchone()
            if attempt and attempt['window_start']>now-900 and attempt['failures']>=limit:
                raise HTTPException(429,'Çok fazla giriş denemesi. 15 dakika sonra tekrar deneyin.',headers={'Retry-After':'900'})
        row=db.execute('SELECT * FROM users WHERE email=?',(body.email,)).fetchone()
    if not verify_password(body.password,row['password_hash'] if row else DUMMY_PASSWORD):
        with connect() as db:
            for key,_ in keys:
                db.execute('''INSERT INTO auth_attempts(attempt_key,failures,window_start) VALUES(?,1,?)
                    ON CONFLICT(attempt_key) DO UPDATE SET failures=CASE WHEN window_start<=? THEN 1 ELSE failures+1 END,
                    window_start=CASE WHEN window_start<=? THEN excluded.window_start ELSE window_start END''',(key,now,now-900,now-900))
            db.execute('DELETE FROM auth_attempts WHERE window_start<=?',(now-900,))
        raise HTTPException(401,'E-posta adresi veya şifre hatalı.')
    with connect() as db:
        db.execute('DELETE FROM auth_attempts WHERE attempt_key=?',(keys[0][0],))
        csrf=create_session(db,row['id'],request,response)
    return {'user':public_user(row),'csrf_token':csrf}


@router.get('/me')
def me(response:Response,user=Depends(current_user)):
    response.headers['Cache-Control']='no-store'
    return {'user':public_user(user),'csrf_token':user['csrf_token']}


@router.post('/logout',status_code=204)
def logout(request:Request,response:Response,user=Depends(current_user)):
    with connect() as db:db.execute('DELETE FROM sessions WHERE token_hash=?',(token_hash(request.cookies[COOKIE]),))
    response.delete_cookie(COOKIE,path='/',httponly=True,samesite='lax',
                           secure=request.url.scheme=='https' or os.getenv('FINTRACK_COOKIE_SECURE','false').lower()=='true')
    response.headers['Cache-Control']='no-store'
