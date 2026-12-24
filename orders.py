"""Atomic checkout. One gateway attempt, one immutable allocation per ticket."""
import io
import uuid
from decimal import Decimal
from datetime import datetime, timezone
from functools import wraps

import qrcode
from flask import (Blueprint, abort, flash, redirect, render_template, request,
                   send_file, session, url_for, Response)

import payments
from localization import digits, lang, localdate
from database import db, SESSION_STARTS_AT

bp = Blueprint('orders', __name__)
SHOW = """JOIN [Session] S ON T.CinemaID=S.CinemaID AND T.HallNumber=S.HallNumber
 AND T.ShowDate=S.ShowDate AND T.StartTime=S.StartTime"""
SCOPE = """EXISTS (SELECT 1 FROM UserCinema UC WHERE UC.Username=? AND UC.CinemaID=T.CinemaID)"""
SNACKS = {'پاپ‌کورن': 50000, 'نوشیدنی': 25000}


class Invalid(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def signed(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get('username'):
            return redirect('/login_page')
        return view(*args, **kwargs)
    return wrapper


def scope():
    if session.get('role') == 'Admin':
        return '1=1', ()
    if session.get('role') in ('Staff', 'Operator'):
        return SCOPE, (session['username'],)
    return '1=0', ()


def audit(c, action, detail):
    c.execute("INSERT AuditLog(Actor,ActionName,Detail) VALUES(?,?,?)",
              (session['username'], action, str(detail)[:500]))


def notify(c, name, body):
    c.execute("INSERT Notice(Username,Body) VALUES(?,?)", (name, body))


def expire(c):
    c.execute("""UPDATE Orders SET State='Expired' WHERE State='Reserved' AND ExpiresAt<=SYSDATETIME()""")
    c.execute("""UPDATE T SET TicketStatus='Failed', ReleasedAs='Expired'
      FROM Ticket T JOIN Orders O ON O.OrderID=T.OrderID
      WHERE T.TicketStatus='Reserved' AND O.State='Expired'""")


def reserve(c, show, pairs, cap, form):
    username = session['username']
    expire(c)
    c.execute("SELECT Username FROM [User] WITH(UPDLOCK) WHERE Username=?", (username,))
    c.fetchone()
    c.execute(f"""SELECT S.Price,S.FilmID,{SESSION_STARTS_AT},SYSDATETIME(),C.CashMinutes
      FROM [Session] S WITH(HOLDLOCK) JOIN Cinema C ON C.CinemaID=S.CinemaID
      JOIN Movie M ON M.FilmID=S.FilmID WHERE S.CinemaID=? AND S.HallNumber=? AND S.ShowDate=?
      AND S.StartTime=? AND {SESSION_STARTS_AT}>GETDATE() AND S.Cancelled=0 AND M.MovieStatus='NowShowing'""", show)
    data = c.fetchone()
    require(data, 'The selected showtime does not exist or has already started.')
    price, film, starts, now, deadline = data
    from datetime import timedelta
    mode = 'Cash' if form.get('mode') == 'Cash' else 'Online'
    expiry = starts - timedelta(minutes=deadline) if mode == 'Cash' else min(starts, now+timedelta(minutes=10))
    require(expiry > now, 'مهلت رزرو حضوری تمام شده است.')
    c.execute(f"""SELECT COUNT(*) FROM Ticket T {SHOW} WHERE T.Username=?
       AND T.TicketStatus IN ('Reserved', 'Pending') AND {SESSION_STARTS_AT}>GETDATE()""", (username,))
    require(c.fetchone()[0]+len(pairs) <= cap, f'Maximum {cap} unpaid reservations.')
    slots = ','.join(['(?,?)']*len(pairs))
    c.execute(f"""SELECT A.RowNo,A.SeatNo,A.Extra,T.QRCode FROM Seat A WITH(HOLDLOCK)
        JOIN (VALUES {slots}) V(R,N) ON V.R=A.RowNo AND V.N=A.SeatNo
        LEFT JOIN Ticket T ON T.CinemaID=A.CinemaID AND T.HallNumber=A.HallNumber
        AND T.RowNo=A.RowNo AND T.SeatNo=A.SeatNo AND T.ShowDate=? AND T.StartTime=? AND T.TicketStatus<>'Failed'
        WHERE A.CinemaID=? AND A.HallNumber=? AND A.Enabled=1 ORDER BY A.RowNo,A.SeatNo""",
        tuple(n for p in pairs for n in p)+show[2:]+show[:2])
    seats = c.fetchall()
    require(len(seats)==len(pairs), 'Seat does not exist in the selected hall.')
    require(not any(s[3] for s in seats), 'Seat already taken.')
    prices = [price+s[2] for s in seats]
    total = sum(prices)
    code = form.get('coupon','').strip() or None
    discount = Decimal(0)
    if code:
        c.execute("""SELECT PercentOff,LimitAmount,MaxUses,PerUser FROM DiscountCode WITH(UPDLOCK)
            WHERE Code=? AND Ends>=CAST(GETDATE() AS date) AND MinAmount<=?
            AND (CinemaID IS NULL OR CinemaID=?) AND (FilmID IS NULL OR FilmID=?)""",(code,total,show[0],film))
        coupon = c.fetchone()
        require(coupon, 'کد تخفیف قابل استفاده نیست.')
        c.execute("""SELECT COUNT(*),COUNT(CASE WHEN Username=? THEN 1 END) FROM Orders
                     WHERE Coupon=? AND State NOT IN ('Expired','Cancelled')""",(username,code))
        used, mine = c.fetchone()
        require(used<coupon[2] and mine<coupon[3], 'ظرفیت تخفیف تمام شده است.')
        discount = min(coupon[1], round(total*coupon[0]/100,2))
    gift = form.get('gift','').strip() or None
    if gift:
        c.execute('SELECT Username FROM [User] WHERE Username=?',(gift,))
        require(c.fetchone(), 'گیرنده هدیه پیدا نشد.')
    snack = form.get('snack') or None
    extra = SNACKS.get(snack,0)
    require(not snack or extra, 'خوراکی نامعتبر')
    oid = str(uuid.uuid4())
    c.execute("""INSERT Orders(OrderID,Username,ExpiresAt,Mode,Total,Discount,Coupon,GiftTo,Snack,SnackAmount)
                 VALUES(?,?,?,?,?,?,?,?,?,?)""",(oid,username,expiry,mode,total+extra,discount,code,gift,snack,extra))
    rows = []
    remaining = discount
    for i, (r,n,_,_) in enumerate(seats):
        share = round(discount*prices[i]/total,2) if i<len(seats)-1 else remaining
        remaining -= share
        rows.extend((str(uuid.uuid4()),username,*show,r,n,oid,prices[i]-share))
    values = ','.join(["(?,?,?,?,?,?,?,?,?,?,'Reserved')"]*len(seats))
    c.execute("""INSERT INTO Ticket(QRCode,Username,CinemaID,HallNumber,ShowDate,StartTime,
              RowNo,SeatNo,OrderID,FinalPrice,TicketStatus) VALUES """+values,tuple(rows))
    return oid


def settle(c, order, tickets, method):
    amount = order.Total-order.Discount
    reference = method+'-'+uuid.uuid4().hex[:18]
    outcome, reason = 'Paid', None
    if method=='SIM':
        require(payments.simulation_enabled(), 'پرداخت آزمایشی غیرفعال است.')
        outcome, reason = payments.simulate_outcome()
    elif method=='Wallet':
        c.execute("UPDATE [User] SET Wallet=Wallet-? WHERE Username=? AND Wallet>=?",(amount,order.Username,amount))
        require(c.rowcount==1,'موجودی کافی نیست.')
    c.execute("""INSERT Attempt(Reference,OrderID,Amount,Method,Result,Reason) VALUES(?,?,?,?,?,?)""",
              (reference,order.OrderID,amount,method,outcome,reason))
    if outcome=='Failed':
        return 'پرداخت آزمایشی ناموفق بود. تا پایان مهلت می‌توانید دوباره تلاش کنید.'
    c.execute("""UPDATE Orders SET State='Paid' WHERE OrderID=? AND State='Reserved'
                 AND ExpiresAt>SYSDATETIME()""",(order.OrderID,))
    require(c.rowcount==1, 'سفارش دیگر قابل پرداخت نیست.')
    for i,t in enumerate(tickets):
        part = t.FinalPrice+(order.SnackAmount if i==0 else 0)
        c.execute("""INSERT Payment(Reference,Amount,PaymentStatus,CompletedDate)
          OUTPUT INSERTED.PaymentID VALUES(?,?,'Paid',SYSDATETIME())""",(f'{reference}-{i+1}',part))
        pid = c.fetchall()[0][0]
        c.execute("""UPDATE Ticket SET PaymentID=?,TicketStatus='Paid' WHERE QRCode=?
                     AND TicketStatus='Reserved' AND PaymentID IS NULL""",(pid,t.QRCode))
        require(c.rowcount==1,'وضعیت بلیت تغییر کرده است.')
        c.execute('INSERT PaymentMethod(PaymentID,MethodType) VALUES(?,?)',
                  (pid,'SimulatedGateway' if method=='SIM' else method))
    audit(c,method,reference)
    notify(c,order.Username,f'خرید موفق {amount:,} تومان · {reference} · /order/{order.OrderID}')
    if order.GiftTo:
        notify(c,order.GiftTo,f'بلیت هدیه دریافت کردید: /order/{order.OrderID}')
    return 'پرداخت با موفقیت ثبت شد: '+reference


@bp.route('/order/<oid>',methods=['GET','POST'])
@signed
def checkout(oid):
    who = session['username']
    allowed, args = scope()
    with db() as conn:
        c = conn.cursor()
        expire(c)
        c.execute("""SELECT O.*,DATEDIFF(second,SYSDATETIME(),ExpiresAt) AS Remaining
                     FROM Orders O WITH(UPDLOCK) WHERE O.OrderID=?""",(oid,))
        order = c.fetchone()
        if not order:
            abort(404)
        c.execute(f"""SELECT T.*,M.Title,C.CinemaName,S.Cancelled,CASE WHEN {allowed} THEN 1 ELSE 0 END CanStaff,
             R.Amount AS Returned FROM Ticket T {SHOW} JOIN Movie M ON S.FilmID=M.FilmID
             JOIN Cinema C ON C.CinemaID=T.CinemaID LEFT JOIN Refund R ON R.QRCode=T.QRCode
             WHERE T.OrderID=? ORDER BY T.RowNo,T.SeatNo""",args+(oid,))
        tickets = c.fetchall()
        owner = who==order.Username
        staff = session.get('role') in ('Admin','Staff') and all(t.CanStaff for t in tickets)
        if not tickets or not (owner or staff or (order.GiftTo==who and order.State=='Paid')):
            abort(404)
        if request.method=='POST':
            action = request.form.get('action')
            require(order.State=='Reserved' and not tickets[0].Cancelled, 'سفارش فعال نیست.')
            if owner and action=='cancel':
                c.execute("UPDATE Orders SET State='Cancelled' WHERE OrderID=?",(oid,))
                c.execute("UPDATE Ticket SET TicketStatus='Failed',ReleasedAs='Cancelled' WHERE OrderID=?",(oid,))
                msg = 'سفارش لغو شد.'
            elif (staff and action=='Cash') or (owner and action in ('SIM','Wallet')):
                msg = settle(c,order,tickets,action)
            else:
                abort(403)
            flash(msg,'info')
            return redirect(url_for('orders.checkout',oid=oid))
        c.execute("SELECT * FROM Attempt WHERE OrderID=? ORDER BY CreatedAt DESC",(oid,))
        return render_template('order.html',o=order,items=tickets,owner=owner,staff=staff,attempts=c.fetchall())


@bp.post('/refund/<tid>')
@signed
def refund(tid):
    with db() as conn:
        c = conn.cursor()
        c.execute(f"""SELECT T.Username,P.Amount,S.Cancelled,DATEDIFF_BIG(second,SYSDATETIME(),{SESSION_STARTS_AT}),
             T.OrderID FROM Ticket T WITH(UPDLOCK) {SHOW} JOIN Payment P ON T.PaymentID=P.PaymentID
             WHERE T.QRCode=? AND T.Username=? AND T.CheckedAt IS NULL AND T.TicketStatus='Paid'""",
             (tid,session['username']))
        row = c.fetchone()
        require(row,'بلیت قابل استرداد نیست.')
        name, amount, cancelled, seconds, oid = row
        rate = 100 if cancelled or seconds>=86400 else 90 if seconds>=21600 else 70 if seconds>=7200 else 0
        require(rate,'مهلت استرداد تمام شده است.')
        amount = round(amount*rate/100,2)
        c.execute("INSERT Refund(QRCode,Amount) VALUES(?,?)",(tid,amount))
        c.execute("UPDATE Ticket SET TicketStatus='Failed',ReleasedAs='Refunded' WHERE QRCode=?",(tid,))
        c.execute("UPDATE [User] SET Wallet=Wallet+? WHERE Username=?",(amount,name))
        c.execute("""UPDATE Orders SET State='Refunded' WHERE OrderID=? AND NOT EXISTS
          (SELECT 1 FROM Ticket WHERE OrderID=? AND TicketStatus='Paid')""",(oid,oid))
        audit(c,'refund',tid)
        notify(c,name,f'{amount:,} تومان بابت استرداد به کیف پول برگشت.')
    return redirect('/order/'+oid if oid else '/profile')


@bp.get('/pass/<tid>/<kind>')
@signed
def ticket_file(tid,kind):
    with db() as conn:
        c = conn.cursor()
        c.execute(f"""SELECT T.*,S.EndTime,M.Title,C.CinemaName FROM Ticket T {SHOW}
          JOIN Cinema C ON C.CinemaID=T.CinemaID JOIN Movie M ON M.FilmID=S.FilmID
          LEFT JOIN Orders O ON O.OrderID=T.OrderID WHERE T.QRCode=? AND (T.Username=? OR O.GiftTo=?)
          AND S.Cancelled=0 AND T.TicketStatus='Paid'""",(tid,session['username'],session['username']))
        t = c.fetchone()
    if not t:
        abort(404)
    if kind=='ics':
        start = datetime.combine(t.ShowDate,t.StartTime)
        end = datetime.combine(t.ShowDate,t.EndTime)
        title = t.Title.replace('\r',' ').replace('\n',' ')
        return Response(f'BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//CinemaOnline//EN\r\nBEGIN:VEVENT\r\nUID:{tid}@cinema\r\nDTSTAMP:{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}\r\nDTSTART:{start:%Y%m%dT%H%M%S}\r\nDTEND:{end:%Y%m%dT%H%M%S}\r\nSUMMARY:{title}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n',
                        mimetype='text/calendar',headers={'Content-Disposition':'attachment; filename=ticket.ics'})
    image = qrcode.make(tid).get_image().convert('RGB')
    buf = io.BytesIO()
    if kind=='pdf':
        from PIL import Image, ImageDraw, ImageFont, features
        page = Image.new('RGB',(960,1250),'white')
        draw = ImageDraw.Draw(page)
        try:
            font = ImageFont.truetype('arial.ttf',32)
        except OSError:
            font = ImageFont.truetype('DejaVuSans.ttf',32)
        seat_line=lang(f'سالن {digits(t.HallNumber)}    ردیف {digits(t.RowNo)}    صندلی {digits(t.SeatNo)}',
                       f'Hall {t.HallNumber}    Row {t.RowNo}    Seat {t.SeatNo}')
        for i,text in enumerate([lang('سینما آنلاین','CinemaOnline'),t.Title,t.CinemaName,
                                 f'{localdate(t.ShowDate)}   {digits(t.StartTime.strftime("%H:%M"))}',seat_line,tid]):
            if not features.check('raqm'):
                import arabic_reshaper
                from bidi.algorithm import get_display
                text=get_display(arabic_reshaper.reshape(text))
            draw.text((480,90+i*80),text,fill='black',font=font,anchor='mm')
        page.paste(image,((960-image.width)//2,610))
        page.save(buf,'PDF',resolution=150)
    elif kind=='png':
        image.save(buf,'PNG')
    else:
        abort(404)
    buf.seek(0)
    return send_file(buf,mimetype='application/pdf' if kind=='pdf' else 'image/png',
                     as_attachment=kind=='pdf',download_name='ticket.'+kind)
