"""Cinema administration, admission and settlement reports."""
from datetime import date, datetime, timedelta
from pathlib import Path
import uuid
import io
import os
from media_storage import upload_jpeg, StorageError

from database import POSTGRES, driver
from PIL import Image,UnidentifiedImageError
from flask import (Blueprint, session, abort, flash, render_template, request, redirect,
                   current_app, url_for)
from orders import SHOW, audit, scope, require, signed, expire, Invalid
from database import db, SESSION_STARTS_AT
from localization import iso_date, month_key, lang, digits

bp=Blueprint('manage',__name__)
SESSION_ENDS_AT = ("(S.ShowDate + S.EndTime)" if POSTGRES else
                   "CAST(S.ShowDate AS datetime)+CAST(S.EndTime AS datetime)")


@bp.route('/entry',methods=['GET','POST'])
@signed
def entry():
    if session['role'] not in ('Admin','Operator','Staff'):
        abort(403)
    ticket=None
    tid=request.form.get('id','').strip()
    if tid:
        clause,args=scope()
        with db() as conn:
            c=conn.cursor()
            opens = (f"{SESSION_STARTS_AT} - interval '60 minutes'" if POSTGRES else
                     f"DATEADD(minute,-60,{SESSION_STARTS_AT})")
            ticket=c.execute(f"""SELECT T.*,M.Title,C.CinemaName,S.Cancelled,
                CASE WHEN GETDATE() BETWEEN {opens}
                AND {SESSION_ENDS_AT} THEN 1 ELSE 0 END InTime
                FROM Ticket T WITH(UPDLOCK) {SHOW} JOIN Movie M ON M.FilmID=S.FilmID
                JOIN Cinema C ON C.CinemaID=T.CinemaID WHERE T.QRCode=? AND {clause}""",(tid,)+args).fetchone()
            if not ticket or ticket.TicketStatus!='Paid' or ticket.Cancelled:
                flash('بلیت معتبر نیست.','error')
                ticket=None
            elif ticket.CheckedAt or not ticket.InTime:
                flash('قبلاً استفاده شده' if ticket.CheckedAt else 'خارج از زمان ورود','error')
                ticket=None
            elif 'confirm' in request.form:
                c.execute('UPDATE Ticket SET CheckedAt=SYSDATETIME(),CheckedBy=? WHERE QRCode=? AND CheckedAt IS NULL',
                          (session['username'],tid))
                audit(c,'check-in',tid)
                flash('ورود ثبت شد.','success')
                return redirect('/entry')
    return render_template('entry.html',t=ticket)


def image_url(key):
    f=request.files.get(key)
    if not f:
        return None
    with Image.open(f.stream) as im:
        require(im.width*im.height<=16000000,'تصویر بزرگ است')
        im.thumbnail((1800,1800))
        name=uuid.uuid4().hex+'.jpg'
        if os.getenv('RENDER') or os.getenv('SUPABASE_URL') or os.getenv('SUPABASE_STORAGE_KEY'):
            data=io.BytesIO()
            im.convert('RGB').save(data,format='JPEG',quality=90)
            try:
                return upload_jpeg(name,data.getvalue())
            except StorageError as exc:
                raise Invalid(lang('ذخیرهٔ تصویر در سرور ممکن نشد.','Image upload failed.')) from exc
        folder=Path(current_app.static_folder)/'media'
        folder.mkdir(exist_ok=True)
        im.convert('RGB').save(folder/name,quality=90)
        return '/static/media/'+name


def film_form(c,f):
    ident=f.get('id',type=int)
    day=date.fromisoformat(iso_date(f['release']))
    require(f['state'] in ('Draft','ComingSoon','NowShowing','Archived'),'وضعیت نامعتبر')
    trailer=f['trailer'].strip() or None
    require(not trailer or trailer.startswith('https://'),'نشانی تریلر نامعتبر')
    fields=['Title','PersianTitle','ImdbID','AgeRating','Director','Producer','Description',
            'MovieStatus','TrailerURL','DurationMin','ReleaseYear','ReleaseMonth','ReleaseDay']
    values=[f[k].strip() for k in fields[:7]]+[f['state'],trailer,int(f['minutes']),day.year,day.month,day.day]
    for key in ('PosterURL','BannerURL'):
        path=image_url(key)
        if path:
            fields.append(key)
            values.append(path)
    if ident:
        c.execute('UPDATE Movie SET '+','.join(k+'=?' for k in fields)+' WHERE FilmID=?',tuple(values+[ident]))
        require(c.rowcount==1,'فیلم نامعتبر')
    else:
        c.execute('INSERT Movie('+','.join(fields)+') OUTPUT INSERTED.FilmID VALUES('+','.join('?' for _ in fields)+')',tuple(values))
        ident=c.fetchall()[0][0]
    for table,key in [('MovieGenre','Genre'),('CastMember','FullName'),('MovieLanguage','Language')]:
        c.execute(f'DELETE FROM {table} WHERE FilmID=?',(ident,))
        for item in {x.strip() for x in f[key].replace('،',',').split(',')}:
            if item:
                c.execute(f'INSERT {table}(FilmID,{key}) VALUES(?,?)',(ident,item))
    return ident


def schedule(c,cinema,f):
    hall=int(f['hall'])
    film=int(f['film'])
    start=datetime.strptime(f['start'],'%H:%M')
    end=datetime.strptime(f['end'],'%H:%M')
    first=date.fromisoformat(iso_date(f['day']))
    count=int(f['days'])
    key=f.get('show',type=int)
    require(1<=count<=90 and (not key or count==1),'بازه نامعتبر')
    row=c.execute("""SELECT C.GapMinutes,M.DurationMin FROM Hall H WITH(UPDLOCK,HOLDLOCK)
        JOIN Cinema C ON H.CinemaID=C.CinemaID JOIN Movie M ON M.FilmID=?
        WHERE H.CinemaID=? AND H.HallNumber=?""",(film,cinema,hall)).fetchone()
    require(row and end-start>=timedelta(minutes=row[1]),'مدت سانس کمتر از زمان فیلم یا سالن نامعتبر است.')
    if key:
        require(not c.execute(f"SELECT TOP 1 T.QRCode FROM Ticket T {SHOW} WHERE S.ShowID=?",(key,)).fetchone(),
                'سانس دارای سابقه فروش را لغو کنید و سانس جدید بسازید.')
    for i in range(count):
        day=first+timedelta(days=i)
        moment=datetime.combine(day,start.time())
        require(moment>datetime.now(),'سانس باید در آینده باشد.')
        conflict=c.execute(f"""SELECT StartTime FROM [Session] S WITH(UPDLOCK,HOLDLOCK)
           WHERE CinemaID=? AND HallNumber=? AND ShowID<>? AND Cancelled=0
           AND {SESSION_STARTS_AT}<? AND {SESSION_ENDS_AT}>?""",
           (cinema,hall,key or -1,datetime.combine(day,end.time())+timedelta(minutes=row[0]),
            moment-timedelta(minutes=row[0]))).fetchone()
        require(not conflict,f'تداخل سانس یا زمان نظافت در {day}')
        vals=(hall,day,start.strftime('%H:%M'),end.strftime('%H:%M'),film,int(f['price']),cinema)
        if key:
            c.execute("""UPDATE [Session] SET HallNumber=?,ShowDate=?,StartTime=?,EndTime=?,FilmID=?,Price=?
               WHERE CinemaID=? AND ShowID=? AND Cancelled=0""",vals+(key,))
            require(c.rowcount==1,'سانس پیدا نشد')
        else:
            c.execute("""INSERT [Session](HallNumber,ShowDate,StartTime,EndTime,FilmID,Price,CinemaID)
                       VALUES(?,?,?,?,?,?,?)""",vals)
    c.execute("""INSERT Notice(Username,Body) SELECT F.Username,CONCAT(N'سانس جدید: ',M.Title)
                FROM Favorite F JOIN Movie M ON M.FilmID=F.FilmID WHERE F.FilmID=?""",(film,))


def save_layout(c,cid,f):
    hall,r,n=map(int,(f['hall'],f['rows'],f['seats']))
    require(1<=r<=60 and 1<=n<=60 and hall>0,'ابعاد سالن نامعتبر')
    custom=f.get('lengths','').strip().replace('،',',')
    lengths=[int(x) for x in custom.split(',')] if custom else [n]*r
    require(len(lengths)==r and all(1<=v<=60 for v in lengths),
            lang('برای هر ردیف یک عدد بین ۱ تا ۶۰ وارد کنید.','Enter one size from 1 to 60 per row.'))
    key=(cid,hall)
    exists=c.execute('SELECT Capacity FROM Hall WITH(UPDLOCK,HOLDLOCK) WHERE CinemaID=? AND HallNumber=?',key).fetchone()
    if f['action']=='hall':
        require(not exists,lang('این سالن موجود است. برای ویرایش آن را انتخاب کنید.','Hall already exists. Select it to edit.'))
        c.execute('INSERT Hall(CinemaID,HallNumber,Capacity) VALUES(?,?,?)',key+(sum(lengths),))
    else:
        require(exists,lang('سالن پیدا نشد.','Hall not found.'))
    # Keep every seat inside the new outline, including its type, price and aisle.
    limits=','.join(f'({i},?)' for i in range(1,r+1))
    params=tuple(lengths)+key
    outside=f"""LEFT JOIN (VALUES {limits}) L(R,N) ON L.R=A.RowNo
        WHERE A.CinemaID=? AND A.HallNumber=? AND (L.R IS NULL OR A.SeatNo>L.N)"""
    if exists:
        ticket=c.execute(f"""SELECT TOP 1 A.RowNo,A.SeatNo FROM Ticket A WITH(HOLDLOCK)
            {outside} ORDER BY A.RowNo,A.SeatNo""",params).fetchone()
        if ticket:
            raise Invalid(lang(f'ردیف {digits(ticket[0])}، صندلی {digits(ticket[1])} سابقهٔ بلیت دارد و قابل حذف نیست.',
                               f'Row {ticket[0]}, seat {ticket[1]} has ticket history and cannot be removed.'))
        if POSTGRES:
            c.execute(f"""WITH sizes(r,n) AS (VALUES {limits})
                DELETE FROM Seat A WHERE A.CinemaID=? AND A.HallNumber=? AND NOT EXISTS
                (SELECT 1 FROM sizes L WHERE L.r=A.RowNo AND A.SeatNo<=L.n)""",params)
        else:
            c.execute(f'DELETE A FROM Seat A {outside}',params)
    nums = ('SELECT generate_series(1,60) n' if POSTGRES else
            'SELECT TOP (60) ROW_NUMBER() OVER(ORDER BY object_id) n FROM sys.all_objects ORDER BY object_id')
    c.execute(f"""WITH nums AS ({nums})
        INSERT INTO Seat(CinemaID,HallNumber,RowNo,SeatNo,SeatType)
        SELECT ?,?,L.R,B.n,'Normal' FROM (VALUES {limits}) L(R,N) JOIN nums B ON B.n<=L.N
        WHERE NOT EXISTS (SELECT 1 FROM Seat A WHERE A.CinemaID=? AND A.HallNumber=? AND A.RowNo=L.R AND A.SeatNo=B.n)""",
        key+params)
    c.execute('UPDATE Hall SET Capacity=? WHERE CinemaID=? AND HallNumber=?',(sum(lengths),)+key)


def change(c,admin,ids):
    f=request.form
    action=f['action']
    cid=f.get('cinema',type=int)
    if not admin and (cid not in ids or action not in ('show','cancel','seat','hall','resize','price')):
        abort(403)
    detail=cid
    if action=='movie':
        detail=film_form(c,f)
    elif action=='cinema':
        values=tuple(f[k] for k in ['name','phone','province','city','street','gap','cash'])
        require(0<=int(f['gap'])<=120 and 0<=int(f['cash'])<=1440,'زمان نامعتبر')
        if cid:
            c.execute("""UPDATE Cinema SET CinemaName=?,Phone1=?,Province=?,City=?,Street=?,GapMinutes=?,CashMinutes=?
                      WHERE CinemaID=?""",values+(cid,))
        else:
            c.execute("""INSERT Cinema(CinemaName,Phone1,Province,City,Street,GapMinutes,CashMinutes)
                       VALUES(?,?,?,?,?,?,?)""",values)
    elif action=='role':
        name,role=f['name'],f['role']
        require(name.casefold()!=session['username'].casefold(),'نقش خودتان را نمی‌توانید تغییر دهید.')
        c.execute("""UPDATE [User] SET Role=?,AuthVersion=AuthVersion+1 WHERE Username=? AND Username<>?""",
                  (role,name,session['username']))
        require(c.rowcount==1,'نام کاربری نامعتبر')
        c.execute('DELETE UserCinema WHERE Username=?',(name,))
        if role in ('Staff','Operator'):
            require(cid,'سینما را انتخاب کنید.')
            c.execute('INSERT UserCinema VALUES(?,?,?)',(name,cid,int('manager' in f and role=='Staff')))
        detail=f'{name} {role} {cid}'
    elif action in ('hall','resize'):
        save_layout(c,cid,f)
        detail=f"{cid} / {f['hall']}"
    elif action=='seat':
        hall,r,n=map(int,(f['hall'],f['row'],f['number']))
        require(hall>0 and 1<=r<=60 and 1<=n<=60 and f['kind'] in ('Normal','VIP','Wheelchair','Special'),'صندلی نامعتبر')
        identity=(cid,hall,r,n)
        if POSTGRES:
            c.execute("SELECT Capacity FROM Hall WHERE CinemaID=? AND HallNumber=? FOR UPDATE",(cid,hall))
            c.execute("SELECT SeatNo FROM Seat WHERE CinemaID=? AND HallNumber=? AND RowNo=? AND SeatNo=? FOR UPDATE",identity)
        if 'enabled' not in f:
            require(not c.execute(f"""SELECT TOP 1 QRCode FROM Ticket T {SHOW} WHERE T.CinemaID=? AND T.HallNumber=?
                AND RowNo=? AND SeatNo=? AND TicketStatus<>'Failed' AND {SESSION_STARTS_AT}>GETDATE()""",identity).fetchone(),
                'این صندلی بلیت فعال دارد.')
        values=(f['kind'],int(f['extra']),int('enabled' in f),int('aisle' in f))+identity
        c.execute("""UPDATE Seat SET SeatType=?,Extra=?,Enabled=?,Aisle=?
                     WHERE CinemaID=? AND HallNumber=? AND RowNo=? AND SeatNo=?""",values)
        if not c.rowcount:
            c.execute("INSERT Seat(SeatType,Extra,Enabled,Aisle,CinemaID,HallNumber,RowNo,SeatNo) VALUES(?,?,?,?,?,?,?,?)",values)
        c.execute("""UPDATE Hall SET Capacity=(SELECT COUNT(*) FROM Seat WHERE CinemaID=? AND HallNumber=?)
                     WHERE CinemaID=? AND HallNumber=?""",(cid,hall,cid,hall))
    elif action=='show':
        schedule(c,cid,f)
    elif action=='price':
        c.execute("UPDATE [Session] SET Price=? WHERE CinemaID=? AND ShowID=? AND Cancelled=0",
                  (int(f['price']),cid,int(f['show'])))
        require(c.rowcount==1,'سانس نامعتبر')
    elif action=='cancel':
        key=int(f['show'])
        update = 'UPDATE sessions S SET Cancelled=1' if POSTGRES else 'UPDATE S SET Cancelled=1 FROM [Session] S'
        c.execute(f"""{update} WHERE S.CinemaID=? AND ShowID=?
          AND S.Cancelled=0 AND {SESSION_STARTS_AT}>GETDATE()""",(cid,key))
        require(c.rowcount==1,'سانس فعال پیدا نشد')
        c.execute(f"""INSERT Notice(Username,Body) SELECT DISTINCT T.Username,CONCAT(N'لغو سانس؛ برای استرداد به بلیت مراجعه کنید: ',S.ShowDate,' ',S.StartTime)
                   FROM Ticket T {SHOW} WHERE S.ShowID=? AND T.TicketStatus<>'Failed'""",(key,))
        c.execute(f"""UPDATE Orders SET State='Cancelled' WHERE State='Reserved' AND OrderID IN
                   (SELECT T.OrderID FROM Ticket T {SHOW} WHERE S.ShowID=?)""",(key,))
        c.execute(f"""UPDATE Ticket SET TicketStatus='Failed',ReleasedAs='Cancelled' WHERE TicketStatus='Reserved'
                   AND QRCode IN (SELECT T.QRCode FROM Ticket T {SHOW} WHERE S.ShowID=?)""",(key,))
        detail=key
    elif action=='coupon':
        vals=tuple(int(f[k]) for k in ['percent','limit','min','uses','userlimit'])
        require(min(vals)>=0 and min(vals[1],vals[3],vals[4])>0,'محدودیت نامعتبر')
        c.execute("INSERT DiscountCode VALUES(?,?,?,?,?,?,?,?,?)",(f['code'],*vals[:3],iso_date(f['ends']),*vals[3:],cid,f.get('film',type=int)))
        detail=f['code']
    elif action=='review':
        c.execute('UPDATE Review SET Hidden=1-Hidden WHERE Username=? AND FilmID=?',(f['name'],f['film']))
        detail=f['name']
    else:
        abort(400)
    audit(c,action,detail)


@bp.route('/manage',methods=['GET','POST'])
@signed
def manage():
    admin=session['role']=='Admin'
    if not admin and session['role']!='Staff':
        abort(403)
    with db() as conn:
        c=conn.cursor()
        cinemas=c.execute("""SELECT * FROM Cinema C WHERE ?=1 OR EXISTS(SELECT 1 FROM UserCinema U
              WHERE U.Username=? AND U.CinemaID=C.CinemaID AND U.IsManager=1)""",
              (int(admin),session['username'])).fetchall()
        ids=[r.CinemaID for r in cinemas]
        if not admin and not ids:
            return redirect('/dashboard')
        if request.method=='POST':
            try:
                change(c,admin,ids)
            except (ValueError,Invalid,driver.Error,UnidentifiedImageError) as e:
                conn.rollback()
                current_app.logger.warning('Management validation',exc_info=True)
                flash(str(e) if isinstance(e,Invalid) else 'اطلاعات نامعتبر، تکراری یا ناسازگار است.','error')
            else:
                flash('ثبت شد','success')
            if request.form.get('action') in ('hall','resize','seat'):
                return redirect(url_for('manage.manage',cid=request.form.get('cinema',type=int),
                                        hall=request.form.get('hall',type=int),_anchor='halls'))
            section=request.form.get('action')
            if section in ('price','cancel'):
                section='occupancy'
            return redirect(url_for('manage.manage',_anchor=section))
        expire(c)
        films=c.execute("""SELECT M.*,
          (SELECT STRING_AGG(Genre,',') FROM MovieGenre WHERE FilmID=M.FilmID) Genre,
          (SELECT STRING_AGG(FullName,',') FROM CastMember WHERE FilmID=M.FilmID) FullName,
          (SELECT STRING_AGG([Language],',') FROM MovieLanguage WHERE FilmID=M.FilmID) [Language]
          FROM Movie M""").fetchall()
        clause='1=1' if admin else 'S.CinemaID IN ('+','.join(str(i) for i in ids)+')'
        shows=c.execute(f"""SELECT S.*,M.Title,H.Capacity,
          (SELECT COUNT(*) FROM Seat A WHERE A.CinemaID=S.CinemaID AND A.HallNumber=S.HallNumber AND Enabled=1) ActiveSeats,
          (SELECT COUNT(*) FROM Ticket B WHERE B.CinemaID=S.CinemaID AND B.HallNumber=S.HallNumber
           AND B.ShowDate=S.ShowDate AND B.StartTime=S.StartTime AND B.TicketStatus='Paid') Sold
          FROM [Session] S JOIN Hall H ON S.CinemaID=H.CinemaID AND S.HallNumber=H.HallNumber
          JOIN Movie M ON M.FilmID=S.FilmID WHERE {clause} ORDER BY ShowDate DESC,StartTime""").fetchall()
        sales=c.execute(f"""SELECT CAST(P.CompletedDate AS date) SaleDay, C.CinemaName,M.Title,
          (SELECT MIN(MethodType) FROM PaymentMethod WHERE PaymentID=P.PaymentID) Method,
          P.Amount,COALESCE(R.Amount,0) Returned,T.OrderID,T.QRCode
          FROM Ticket T {SHOW} JOIN Payment P ON T.PaymentID=P.PaymentID JOIN Cinema C ON C.CinemaID=S.CinemaID
          JOIN Movie M ON M.FilmID=S.FilmID LEFT JOIN Refund R ON R.QRCode=T.QRCode
          WHERE P.PaymentStatus='Paid' AND {clause} ORDER BY P.CompletedDate DESC""").fetchall()
        stats=c.execute(f"""SELECT COUNT(DISTINCT CASE WHEN A.Result='Paid' THEN A.OrderID END) PaidOrders,
            COUNT(DISTINCT A.Reference) Attempts,
            COUNT(DISTINCT CASE WHEN A.Result='Failed' THEN A.Reference END) Failed,
            COUNT(DISTINCT CASE WHEN O.State='Cancelled' THEN O.OrderID END) Cancelled,
            COUNT(DISTINCT CASE WHEN O.State='Expired' THEN O.OrderID END) Expired
            FROM Orders O JOIN Ticket T ON T.OrderID=O.OrderID {SHOW}
            LEFT JOIN Attempt A ON A.OrderID=O.OrderID WHERE {clause}""").fetchone()
        from collections import Counter
        charts={k:Counter() for k in ['روز','ماه','سینما','فیلم','روش پرداخت']}
        for r in sales:
            for chart,key in zip(charts.values(),[r.SaleDay,month_key(r.SaleDay),r.CinemaName,r.Title,r.Method]):
                chart[key]+=r.Amount-r.Returned
        users=reviews=logs=[]
        if admin:
            users=c.execute('SELECT Username,Role FROM [User]').fetchall()
            reviews=c.execute('SELECT * FROM Review').fetchall()
            logs=c.execute('SELECT TOP 100 * FROM AuditLog ORDER BY ID DESC').fetchall()
        hall=c.execute(f"""SELECT S.*,C.CinemaName FROM Hall S JOIN Cinema C ON C.CinemaID=S.CinemaID
                           WHERE {clause} ORDER BY S.CinemaID,S.HallNumber""").fetchall()
        selected=next((h for h in hall if (h.CinemaID,h.HallNumber)==
                       (request.args.get('cid',type=int),request.args.get('hall',type=int))),None)
        if not selected and hall and 'new' not in request.args:
            selected=hall[0]
        layout=c.execute(f"""SELECT * FROM Seat S WHERE {clause} AND S.CinemaID=? AND S.HallNumber=?
          ORDER BY RowNo,SeatNo""",(selected.CinemaID,selected.HallNumber)).fetchall() if selected else []
        widths={}
        for seat in layout:
            widths[seat.RowNo]=seat.SeatNo
        lengths=[widths.get(i,0) for i in range(1,max(widths,default=0)+1)]
        return render_template('manage.html',admin=admin,cinemas=cinemas,films=films,shows=shows,halls=hall,
                               selected=selected,lengths=lengths,layout=layout,charts=charts,sales=sales,users=users,reviews=reviews,logs=logs,
                               stats=stats,today=date.today())
