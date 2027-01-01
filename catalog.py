from datetime import date, time, timedelta
from decimal import Decimal, InvalidOperation

import jdatetime
from flask import Blueprint, request, session, render_template, redirect, abort, flash, url_for
from database import db, SESSION_STARTS_AT, POSTGRES
from orders import SHOW, require, signed, expire
from localization import iso_date

bp=Blueprint('catalog',__name__)


def sales_month(day, english):
    """Return Gregorian query bounds for the calendar shown to the visitor."""
    first=day.replace(day=1) if english else jdatetime.date.fromgregorian(date=day).replace(day=1)
    following=(first+timedelta(days=32)).replace(day=1)
    if english:
        return first,following,first.strftime('%B %Y')
    names='فروردین اردیبهشت خرداد تیر مرداد شهریور مهر آبان آذر دی بهمن اسفند'.split()
    return first.togregorian(),following.togregorian(),f'{names[first.month-1]} {first.year}'


@bp.get('/best-sellers')
def popular():
    today=date.today()
    try:
        day=date.fromisoformat(request.args.get('month',today.isoformat()))
        if day.year<1888 or day>today:
            abort(400)
    except ValueError:
        abort(400)
    start,end,label=sales_month(day,session.get('lang')=='en')
    with db() as conn:
        # FinalPrice is the discounted ticket share; Payment.Amount may include snacks.
        movies=conn.cursor().execute(f"""
            WITH Sales AS (
                SELECT S.FilmID, SUM(COALESCE(T.FinalPrice,P.Amount)) Revenue
                FROM Ticket T {SHOW} JOIN Payment P ON T.PaymentID=P.PaymentID
                WHERE P.PaymentStatus='Paid' AND T.TicketStatus='Paid'
                  AND P.CompletedDate>=? AND P.CompletedDate<?
                GROUP BY S.FilmID
            )
            SELECT M.FilmID,M.Title,M.PersianTitle,M.PosterURL,M.ReleaseYear,
                   RANK() OVER(ORDER BY A.Revenue DESC) Position
            FROM Sales A JOIN Movie M ON M.FilmID=A.FilmID
            WHERE M.MovieStatus NOT IN ('Archived','Draft')
            ORDER BY Position,M.FilmID""",(start,end)).fetchall()
    return render_template('rankings.html',movies=movies,month=label,
                           previous=start-timedelta(days=1) if start.year>1888 else None,
                           following=end if end<=today else None)


@bp.get('/top-rated')
def stars():
    with db() as conn:
        movies=conn.cursor().execute("""
            WITH Ratings AS (
                SELECT FilmID,AVG(CAST(Score AS decimal(10,6))) Score,COUNT(Score) Votes
                FROM Review WHERE Hidden=0 AND Score IS NOT NULL GROUP BY FilmID
            )
            SELECT M.FilmID,M.Title,M.PersianTitle,M.PosterURL,M.ReleaseYear,
                   A.Score,A.Votes,CASE WHEN A.Votes>0 THEN
                   RANK() OVER(ORDER BY COALESCE(A.Score,0) DESC,A.Votes DESC) END Position
            FROM Movie M LEFT JOIN Ratings A ON M.FilmID=A.FilmID
            WHERE M.MovieStatus='NowShowing' OR (M.MovieStatus='ComingSoon' AND A.Votes>0)
            ORDER BY COALESCE(A.Score,0) DESC,A.Votes DESC,M.FilmID""").fetchall()
    return render_template('rankings.html',movies=movies,month=None)


@bp.get('/explore')
@bp.get('/movie/<int:film>')
def explore(film=None):
    a=request.args.copy()
    if film is None and len(a)==1 and a.get('sort') in ('popular','stars'):
        return redirect(url_for('catalog.'+a['sort']))
    for key in a:
        a[key]=a[key].strip()
    if a.get('day'):
        try:
            a['day']=iso_date(a['day'])
        except ValueError:
            abort(400)
    where=["M.MovieStatus='NowShowing'","S.Cancelled=0",SESSION_STARTS_AT+'>GETDATE()']
    args=[]
    if film:
        where.append('S.FilmID=?')
        args.append(film)
    conditions={
        'city':'C.City LIKE ?', 'province':'C.Province LIKE ?', 'cinema':'C.CinemaName LIKE ?',
        'title':"CONCAT(M.Title,N' ',M.PersianTitle) LIKE ?", 'age':'M.AgeRating LIKE ?',
        'day':'S.ShowDate=TRY_CONVERT(date,?)','after':'S.StartTime>=TRY_CONVERT(time,?)',
        'min':'S.Price>=TRY_CONVERT(decimal(12,2),?)','max':'S.Price<=TRY_CONVERT(decimal(12,2),?)',
        'genre':'EXISTS(SELECT 1 FROM MovieGenre WHERE FilmID=M.FilmID AND Genre LIKE ?)',
        'language':'EXISTS(SELECT 1 FROM MovieLanguage WHERE FilmID=M.FilmID AND Language LIKE ?)',
        'type':"""EXISTS(SELECT 1 FROM Seat A WHERE A.CinemaID=S.CinemaID AND A.HallNumber=S.HallNumber
                  AND A.Enabled=1 AND A.SeatType=?)"""
    }
    if POSTGRES:
        conditions.update(day='S.ShowDate=?', after='S.StartTime>=?', min='S.Price>=?', max='S.Price<=?')
        try:
            if a.get('after'):
                time.fromisoformat(a['after'])
            for field in ('min','max'):
                if a.get(field):
                    amount=Decimal(a[field])
                    if not amount.is_finite() or abs(amount)>9999999999:
                        abort(400)
        except (ValueError,InvalidOperation):
            abort(400)
    for key,condition in conditions.items():
        if a.get(key):
            where.append(condition)
            value=a[key]
            if POSTGRES and key in ('after','min','max'):
                value=time.fromisoformat(value) if key=='after' else Decimal(value)
            args.append('%'+value+'%' if 'LIKE' in condition else value)
    sorts={'cheap':'Price','expensive':'Price DESC','popular':'Sold DESC','new':'ReleaseYear DESC,FilmID DESC',
           'stars':'COALESCE(Stars,0) DESC','cinema':'CinemaName'}
    priority=sorts.get(a.get('sort'))
    sort='CinemaName,CinemaID,ShowDate,'+(priority+',' if priority and priority!='CinemaName' else '')+'StartTime,ShowID'
    filters={key:a[key] for key in (*conditions,'free') if a.get(key)}
    this_week=not filters
    if this_week:
        # 1900-01-06 was a Saturday. The exclusive boundary is independent of SET DATEFIRST.
        where.append("S.ShowDate < cinema_now()::date + 7 - ((cinema_now()::date - DATE '1900-01-06') % 7)"
                     if POSTGRES else """S.ShowDate < DATEADD(day,7-DATEDIFF(day,'19000106',GETDATE())%7,
                        CAST(GETDATE() AS date))""")
    if a.get('sort') in sorts:
        filters['sort']=a['sort']
    with db() as conn:
        c=conn.cursor()
        expire(c)
        movie=None
        meta={}
        reviews=[]
        if film:
            movie=c.execute("SELECT * FROM Movie WHERE FilmID=? AND MovieStatus NOT IN ('Archived','Draft')",(film,)).fetchone()
            if not movie:
                abort(404)
            for label,table,field in [('بازیگران','CastMember','FullName'),('ژانر','MovieGenre','Genre'),('زبان','MovieLanguage','Language')]:
                meta[label]='، '.join(r[0] for r in c.execute(f'SELECT {field} FROM {table} WHERE FilmID=?',(film,)).fetchall())
            reviews=c.execute("""SELECT R.*,(SELECT COUNT(*) FROM Vote V WHERE V.FilmID=R.FilmID AND V.Author=R.Username) Votes
                    FROM Review R WHERE FilmID=? AND Hidden=0""",(film,)).fetchall()
        rows=c.execute(f"""WITH Schedule AS (
            SELECT S.*,M.Title,M.PersianTitle,M.PosterURL,M.ReleaseYear,C.CinemaName,C.City,C.Street,C.Alley,C.Phone1,
              (SELECT AVG(CAST(Score AS float)) FROM Review WHERE FilmID=S.FilmID AND Hidden=0) Stars,
              (SELECT COUNT(*) FROM Ticket B WHERE B.CinemaID=S.CinemaID AND B.HallNumber=S.HallNumber
                AND B.ShowDate=S.ShowDate AND B.StartTime=S.StartTime AND B.TicketStatus='Paid') Sold,
              (SELECT COUNT(*) FROM Seat A WHERE A.CinemaID=S.CinemaID AND A.HallNumber=S.HallNumber AND A.Enabled=1
                AND NOT EXISTS(SELECT 1 FROM Ticket B WHERE B.CinemaID=A.CinemaID AND B.HallNumber=A.HallNumber
                AND B.RowNo=A.RowNo AND B.SeatNo=A.SeatNo AND B.ShowDate=S.ShowDate AND B.StartTime=S.StartTime
                AND B.TicketStatus<>'Failed')) FreeCount
            FROM [Session] S JOIN Movie M ON M.FilmID=S.FilmID JOIN Cinema C ON C.CinemaID=S.CinemaID
            WHERE {' AND '.join(where)})
            SELECT * FROM Schedule {'WHERE FreeCount>0' if a.get('free') else ''} ORDER BY {sort}""",tuple(args)).fetchall()
        promos=c.execute("SELECT * FROM DiscountCode WHERE Ends>=CAST(GETDATE() AS date)").fetchall()
    cinemas={}
    for row in rows:
        cinemas.setdefault(row.CinemaID,[]).append(row)
    return render_template('explore.html',rows=rows,cinemas=cinemas.values(),m=movie,meta=meta,reviews=reviews,promos=promos,
                           filters=filters,this_week=this_week)


@bp.post('/social/<int:film>')
@signed
def social(film):
    name=session['username']
    f=request.form
    with db() as conn:
        c=conn.cursor()
        if 'fav' in f:
            c.execute('DELETE Favorite WHERE Username=? AND FilmID=?',(name,film))
            if not c.rowcount:
                c.execute('INSERT Favorite VALUES(?,?)',(name,film))
        elif 'wait' in f:
            if POSTGRES:
                c.execute("INSERT INTO Waitlist VALUES(?,?) ON CONFLICT DO NOTHING",(name,f['wait']))
            else:
                c.execute("""IF NOT EXISTS(SELECT 1 FROM Waitlist WHERE Username=? AND ShowID=?)
                           INSERT Waitlist VALUES(?,?)""",(name,f['wait'],name,f['wait']))
        elif 'vote' in f:
            c.execute('DELETE Vote WHERE Voter=? AND Author=? AND FilmID=?',(name,f['vote'],film))
            if not c.rowcount:
                c.execute('INSERT Vote VALUES(?,?,?)',(name,f['vote'],film))
        else:
            require(c.execute(f"""SELECT TOP 1 T.QRCode FROM Ticket T {SHOW}
                WHERE S.FilmID=? AND T.Username=? AND T.CheckedAt IS NOT NULL AND T.TicketStatus='Paid'""",
                (film,name)).fetchone(),'ثبت نظر بعد از ورود به سالن ممکن است.')
            score=f.get('score',0,type=int)
            require(1<=score<=10 and len(f['body'])<=1000,'امتیاز یا متن نامعتبر')
            c.execute('UPDATE Review SET Score=?,Body=? WHERE Username=? AND FilmID=?',(score,f['body'],name,film))
            if not c.rowcount:
                c.execute("INSERT Review(Username,FilmID,Score,Body) VALUES(?,?,?,?)",(name,film,score,f['body']))
    flash('ثبت شد','success')
    return redirect(f'/movie/{film}')
