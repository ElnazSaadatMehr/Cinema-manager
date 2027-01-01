"""Accounts, opt-in email/SMS delivery and scheduled cinema jobs."""
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import ssl
import time
import urllib.request
from email.message import EmailMessage

from urllib.parse import parse_qsl, urlencode, urlsplit
from localization import iso_date, notice_content
from flask import (Blueprint, abort, current_app, flash, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import generate_password_hash, check_password_hash

from database import db, SESSION_STARTS_AT, POSTGRES
from orders import SHOW, require, signed, expire
import payments

bp=Blueprint('members',__name__)


@bp.get('/language')
def language():
    path=request.args.get('next','/')
    if not path.startswith('/') or path.startswith('//') or '\\' in path or any(ord(s)<32 for s in path):
        path='/'
    target=urlsplit(path)
    if target.path=='/explore' or target.path.startswith('/movie/'):
        query=dict(parse_qsl(target.query))
        if query.get('day'):
            try:
                query['day']=iso_date(query['day'])
            except ValueError:
                query.pop('day')
            path=target.path+'?'+urlencode(query)
    session['lang']='fa' if session.get('lang')=='en' else 'en'
    return redirect(path)


def clear_login():
    language=session.get('lang','fa')
    session.clear()
    session['lang']=language


@bp.before_app_request
def valid_session():
    if 'version' in session and request.endpoint not in ('static','logout'):
        with db() as conn:
            row=conn.cursor().execute("SELECT AuthVersion,Role FROM [User] WHERE Username=?",
                                      (session['username'],)).fetchone()
        if not row or (row[0],row[1])!=(session['version'],session.get('role')):
            clear_login()
            return redirect('/login_page')


def deliver(address,phone,body):
    if address and os.getenv('RESEND_API_KEY'):
        payload=json.dumps({'from':os.environ['SMTP_FROM'],'to':[address],
                            'subject':'CinemaOnline','text':body}).encode()
        req=urllib.request.Request('https://api.resend.com/emails',payload,
            {'Content-Type':'application/json','Authorization':'Bearer '+os.environ['RESEND_API_KEY'],
             'User-Agent':'CinemaOnline/1.0'})
        with urllib.request.urlopen(req,timeout=8):
            pass
    elif address and os.getenv('SMTP_HOST'):
        msg=EmailMessage()
        msg['Subject']='CinemaOnline'
        msg['From']=os.environ['SMTP_FROM']
        msg['To']=address
        msg.set_content(body)
        with smtplib.SMTP_SSL(os.environ['SMTP_HOST'],int(os.getenv('SMTP_PORT','465')),
                              context=ssl.create_default_context(),timeout=8) as smtp:
            if os.getenv('SMTP_USER'):
                smtp.login(os.environ['SMTP_USER'],os.environ['SMTP_PASSWORD'])
            smtp.send_message(msg)
    if phone and os.getenv('SMS_URL'):
        payload=json.dumps({'to':phone,'message':body}).encode()
        req=urllib.request.Request(os.environ['SMS_URL'],payload,
            {'Content-Type':'application/json','Authorization':'Bearer '+os.environ['SMS_TOKEN']})
        with urllib.request.urlopen(req,timeout=8):
            pass


def digest(code):
    return hmac.new(current_app.secret_key.encode(),code.encode(),hashlib.sha256).hexdigest()


def login_destination(params):
    if params.get('next')=='tickets':
        return url_for('my_tickets',_anchor='tickets')
    return url_for('index',**params)


def challenge(name,purpose):
    code=f'{secrets.randbelow(1000000):06}'
    with db() as conn:
        c=conn.cursor()
        c.execute("""SELECT Email,Phone,Verified FROM [User] WITH(UPDLOCK) WHERE Username=?""",(name,))
        user=c.fetchone()
        if user and (purpose!='reset' or user.Verified):
            c.execute("""SELECT Username FROM Challenge WHERE Username=? AND ExpiresAt>DATEADD(minute,4,GETDATE())""",(name,))
            if not c.fetchone():
                c.execute('DELETE Challenge WHERE Username=?',(name,))
                c.execute("""INSERT Challenge VALUES(?,?,?,DATEADD(minute,5,GETDATE()),5)""",(name,purpose,digest(code)))
                address,phone=(None,user.Phone) if purpose=='phone' else (user.Email,None)
                try:
                    deliver(address,phone,'CinemaOnline: '+code)
                except Exception:
                    current_app.logger.exception('Code delivery failed')
                if os.getenv('DEMO_CODES')=='1':
                    print('Demo verification:',name,code,flush=True)
    session['challenge']=[name,purpose]
    return redirect('/verify')


@bp.route('/verify',methods=['GET','POST'])
def verify():
    name,purpose=session.get('challenge',('',''))
    if request.method=='GET':
        return render_template('verify.html',purpose=purpose)
    if 'username' in request.form:
        return challenge(request.form['username'].strip(),'reset')
    if not name or (purpose in ('phone','email') and name!=session.get('username')):
        abort(400)
    with db() as conn:
        c=conn.cursor()
        row=c.execute("""SELECT Digest FROM Challenge WITH(UPDLOCK) WHERE Username=? AND Purpose=?
            AND Attempts>0 AND ExpiresAt>GETDATE()""",(name,purpose)).fetchone()
        if not row or not secrets.compare_digest(row[0],digest(request.form.get('code',''))):
            c.execute('UPDATE Challenge SET Attempts=Attempts-1 WHERE Username=? AND Attempts>0',(name,))
            flash('کد اشتباه یا منقضی است.','error')
            return redirect('/verify')
        c.execute('DELETE Challenge WHERE Username=?',(name,))
        session.pop('challenge',None)
        if purpose=='reset':
            password=request.form.get('password','')
            require(len(password)>=8,'حداقل ۸ نویسه وارد کنید.')
            c.execute('UPDATE [User] SET Password=?,AuthVersion=AuthVersion+1 WHERE Username=?',
                      (generate_password_hash(password),name))
            clear_login()
            return redirect('/login_page')
        if purpose=='login':
            user=c.execute('SELECT Username,Role,FirstName,AuthVersion FROM [User] WHERE Username=?',(name,)).fetchone()
            booking=session.pop('booking',None)
            clear_login()
            session.update(username=user[0],role=user[1],first_name=user[2],version=user[3])
            if booking:
                return redirect(login_destination(booking))
        elif purpose=='phone':
            c.execute("UPDATE [User] SET PhoneVerified=1 WHERE Username=? AND Phone IS NOT NULL",(name,))
        else:
            c.execute("UPDATE [User] SET Verified=1 WHERE Username=? AND Email IS NOT NULL",(name,))
    return redirect('/profile')


@bp.route('/profile',methods=['GET','POST'])
@signed
def profile():
    name=session['username']
    form=request.form
    action=form.get('action')
    if action in ('phone','email'):
        return challenge(name,action)
    with db() as conn:
        c=conn.cursor()
        expire(c)
        user=c.execute('SELECT * FROM [User] WHERE Username=?',(name,)).fetchone()
        if request.method=='POST':
            require(check_password_hash(user.Password,form.get('current','')),'رمز فعلی درست نیست.')
            first,last=form['first'].strip(),form['last'].strip()
            email,phone=form['email'].strip() or None,form['phone'].strip() or None
            require(first and last and (not phone or re.fullmatch(r'09[0-9]{9}',phone)),'اطلاعات نامعتبر')
            require(not email or re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email),'ایمیل نامعتبر')
            c.execute('SELECT Username FROM [User] WHERE Username<>? AND (Email=? OR Phone=?)',(name,email,phone))
            require(not c.fetchone(),'ایمیل یا تلفن تکراری است.')
            password=form.get('password')
            require(not password or len(password)>=8,'رمز جدید حداقل ۸ نویسه باشد.')
            verified=bool(user.Verified and email==user.Email)
            c.execute("""UPDATE [User] SET FirstName=?,LastName=?,Phone=?,Email=?,Verified=?,PhoneVerified=?,
                TwoFactor=?,Password=?,AuthVersion=AuthVersion+1 WHERE Username=?""",
                (first,last,phone,email,int(verified),int(bool(user.PhoneVerified and phone==user.Phone)),
                 int(verified and 'two' in form),generate_password_hash(password) if password else user.Password,name))
            c.execute('DELETE Challenge WHERE Username=?',(name,))
            session['first_name']=first
            session['version']=user.AuthVersion+1
            return redirect('/profile')
        history=c.execute(f"""SELECT O.OrderID,O.CreatedAt,O.State,O.Total,O.Discount,
                   Items.Seats,Items.ShowAt,M.Title,M.PersianTitle,M.PosterURL
            FROM Orders O
            LEFT JOIN (
                SELECT T.OrderID,COUNT(*) Seats,MIN(S.FilmID) FilmID,MIN({SESSION_STARTS_AT}) ShowAt
                FROM Ticket T {SHOW} GROUP BY T.OrderID
            ) Items ON Items.OrderID=O.OrderID
            LEFT JOIN Movie M ON M.FilmID=Items.FilmID
            WHERE O.Username=? OR (O.GiftTo=? AND O.State='Paid')
            ORDER BY O.CreatedAt DESC""",(name,name)).fetchall()
        favorites=c.execute("""SELECT M.* FROM Favorite F JOIN Movie M ON F.FilmID=M.FilmID WHERE F.Username=?""",(name,)).fetchall()
        rows=c.execute("SELECT TOP 80 CreatedAt,Body FROM Notice WHERE Username=? ORDER BY ID DESC",(name,)).fetchall()
        notices=[(n.CreatedAt, *notice_content(n.Body, english=session.get('lang')=='en')) for n in rows]
        points=c.execute("SELECT COUNT(*) FROM Ticket WHERE Username=? AND TicketStatus='Paid'",(name,)).fetchone()[0]
        return render_template('profile.html',u=user,history=history,favorites=favorites,notices=notices,points=points)


@bp.route('/help',methods=['GET','POST'])
def help_page():
    name=session.get('username')
    admin=session.get('role')=='Admin'
    messages=[]
    if name:
        with db() as conn:
            c=conn.cursor()
            if request.method=='POST':
                target=request.form['target'] if admin else name
                body=request.form['body'].strip()
                require(0<len(body)<=1000,'متن نامعتبر')
                c.execute('INSERT Support(Username,Author,Body) VALUES(?,?,?)',(target,name,body))
                return redirect('/help')
            messages=c.execute('SELECT TOP 100 * FROM Support WHERE Username=? OR ?=1 ORDER BY ID DESC',
                               (name,int(admin))).fetchall()
    return render_template('help.html',messages=messages,admin=admin)


def run_jobs():
    with db() as conn:
        payments.expire_stale_pending(conn)
        c=conn.cursor()
        expire(c)
        c.execute(f"""INSERT Notice(Username,Body,ReminderKey)
          SELECT T.Username,CONCAT(M.Title,N' · شروع سانس در کمتر از یک ساعت: ',S.StartTime),T.QRCode
          FROM Ticket T {SHOW} JOIN Movie M ON S.FilmID=M.FilmID WHERE S.Cancelled=0 AND T.TicketStatus='Paid'
          AND {SESSION_STARTS_AT} BETWEEN GETDATE() AND DATEADD(hour,1,GETDATE())
          AND NOT EXISTS(SELECT 1 FROM Notice WHERE ReminderKey=T.QRCode)""")
        c.execute("""INSERT Notice(Username,Body,ReminderKey)
          SELECT Username,CONCAT(N'پایان مهلت پرداخت نزدیک است: /order/',OrderID),CONCAT('pay:',OrderID)
          FROM Orders WHERE State='Reserved' AND ExpiresAt<DATEADD(minute,4,GETDATE())
          AND NOT EXISTS(SELECT 1 FROM Notice WHERE ReminderKey=CONCAT('pay:',OrderID))""")
        available=f"""S.Cancelled=0 AND {SESSION_STARTS_AT}>GETDATE() AND EXISTS(SELECT 1 FROM Seat A
          WHERE A.Enabled=1 AND A.CinemaID=S.CinemaID AND A.HallNumber=S.HallNumber AND NOT EXISTS(
          SELECT 1 FROM Ticket T WHERE T.CinemaID=A.CinemaID AND T.HallNumber=A.HallNumber AND T.RowNo=A.RowNo
          AND T.SeatNo=A.SeatNo AND T.ShowDate=S.ShowDate AND T.StartTime=S.StartTime AND T.TicketStatus<>'Failed'))"""
        message='صندلی آزاد شد؛ سانس‌های فیلم را بررسی کنید.'
        if POSTGRES:
            c.execute(f"""WITH alerts AS (DELETE FROM Waitlist W USING sessions S
              WHERE W.ShowID=S.ShowID AND {available} RETURNING W.Username)
              INSERT INTO Notice(Username,Body) SELECT Username,? FROM alerts""",(message,))
        else:
            c.execute(f"""DECLARE @alerts TABLE(u nvarchar(50));
              DELETE W OUTPUT deleted.Username INTO @alerts FROM Waitlist W JOIN [Session] S ON W.ShowID=S.ShowID
              WHERE {available}; INSERT Notice(Username,Body) SELECT u,? FROM @alerts""",(message,))
        rows=c.execute("""SELECT TOP 50 N.ID,N.Body,CASE WHEN U.Verified=1 THEN U.Email END,
          CASE WHEN U.PhoneVerified=1 THEN U.Phone END FROM Notice N JOIN [User] U ON U.Username=N.Username
          WHERE N.Sent=0 ORDER BY N.ID""").fetchall()
    for key,body,email,phone in rows:
        text, _ = notice_content(body)
        deliver(email,phone,text)
        with db() as conn:
            conn.cursor().execute('UPDATE Notice SET Sent=1 WHERE ID=?',(key,))


if __name__=='__main__':
    import logging
    import sys
    if '--once' in sys.argv:
        run_jobs()
        sys.exit(0)
    while True:
        try:
            run_jobs()
        except Exception:
            logging.getLogger(__name__).exception('Cinema jobs')
        time.sleep(45)
