from flask import Blueprint, request, session, render_template, redirect, abort, flash
from database import db, SESSION_STARTS_AT
from orders import SHOW, require, signed, expire
from localization import iso_date

bp=Blueprint('catalog',__name__)


@bp.get('/explore')
@bp.get('/movie/<int:film>')
def explore(film=None):
    a=request.args.copy()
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
    for key,condition in conditions.items():
        if a.get(key):
            where.append(condition)
            args.append('%'+a[key]+'%' if 'LIKE' in condition else a[key])
    sorts={'cheap':'Price','expensive':'Price DESC','popular':'Sold DESC','new':'ReleaseYear DESC,FilmID DESC',
           'stars':'Stars DESC','cinema':'CinemaName'}
    priority=sorts.get(a.get('sort'))
    sort=(priority+',' if priority else '')+'ShowDate,StartTime,ShowID'
    filters={key:a[key] for key in (*conditions,'free') if a.get(key)}
    this_week=not filters
    if this_week:
        # 1900-01-06 was a Saturday. The exclusive boundary is independent of SET DATEFIRST.
        where.append("""S.ShowDate < DATEADD(day,7-DATEDIFF(day,'19000106',GETDATE())%7,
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
            SELECT S.*,M.Title,M.PersianTitle,M.ReleaseYear,C.CinemaName,C.City,C.Street,C.Alley,C.Phone1,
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
    return render_template('explore.html',rows=rows,m=movie,meta=meta,reviews=reviews,promos=promos,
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
