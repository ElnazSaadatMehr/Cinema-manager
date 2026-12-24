from datetime import date, time, datetime
from decimal import Decimal

import pytest

from conftest import login_as, post, row


def checkout_db(fake_db, state='Reserved', name='user01'):
    order=row(OrderID='abc',Username=name,State=state,Total=Decimal('350000'),
              Discount=Decimal('30000'),GiftTo=None,Snack=None,SnackAmount=0,Mode='Online',Remaining=300)
    seats=[row(Title='Drama',QRCode=f't-{n}',FinalPrice=Decimal(amount),RowNo=1,SeatNo=n,
               ShowDate=date(2030,1,1),StartTime=time(17),CinemaName='Farhang',HallNumber=1,
               Cancelled=False,TicketStatus=state,CanStaff=False,CheckedAt=None)
           for n,amount in enumerate((140000,180000),1)]
    fake_db.on('FROM Orders O WITH(UPDLOCK)',[order])
    fake_db.on('END CanStaff',[*seats])
    fake_db.on('OUTPUT INSERTED.PaymentID',[(1,)])


def test_multiseat_checkout(client,fake_db,monkeypatch):
    login_as(client)
    checkout_db(fake_db)
    assert '320,000' in client.get('/order/abc').get_data(as_text=True)
    monkeypatch.setenv('PAYMENT_FAILURE_RATE','0')
    post(client,'/order/abc',{'action':'SIM','Total':'1'})
    assert len(fake_db.sql_containing('INSERT Attempt'))==1
    assert [args[1] for _,args in fake_db.sql_containing('INSERT Payment(')]==[140000,180000]
    assert len(fake_db.sql_containing('UPDATE Ticket SET PaymentID'))==2


def test_decline_keeps_order_retryable(client,fake_db,monkeypatch):
    login_as(client)
    checkout_db(fake_db)
    monkeypatch.setenv('PAYMENT_FAILURE_RATE','1')
    post(client,'/order/abc',{'action':'SIM'})
    assert fake_db.sql_containing('INSERT Attempt')[0][1][4]=='Failed'
    assert not fake_db.sql_containing('INSERT Payment(')
    assert not fake_db.sql_containing("SET State='Paid'")


def test_checkout_changed_midway_rolls_back(client,fake_db,monkeypatch):
    login_as(client)
    checkout_db(fake_db)
    monkeypatch.setenv('PAYMENT_FAILURE_RATE','0')
    fake_db.on('UPDATE Ticket SET PaymentID',rowcount=0)
    post(client,'/order/abc',{'action':'SIM'})
    assert fake_db.rollbacks==1 and not fake_db.commits


@pytest.mark.parametrize('role',['Customer','Staff','Operator'])
def test_other_cinema_and_other_owner_hidden(client,fake_db,role):
    login_as(client,role=role)
    checkout_db(fake_db,name='different')
    assert client.get('/order/abc').status_code==404
    assert post(client,'/order/abc',{'action':'Cash'}).status_code==404
    assert not fake_db.sql_containing('INSERT Payment(')


def test_refund_window(client,fake_db):
    login_as(client)
    fake_db.on('SELECT T.Username,P.Amount',[('user01',Decimal(100000),0,22000,'abc')])
    post(client,'/refund/t-1')
    assert fake_db.sql_containing('INSERT Refund')[0][1]==('t-1',90000)
    assert fake_db.sql_containing('Wallet=Wallet+')[0][1]==(90000,'user01')


def test_group_booking_server_prices(client,fake_db):
    login_as(client)
    fake_db.on('FROM [Session] S WITH',[(Decimal(100000),5,datetime(2030,1,1,18),datetime(2030,1,1),30)])
    fake_db.on('SELECT COUNT(*) FROM Ticket T',[(0,)])
    fake_db.on('FROM Seat A WITH',[(1,1,0,None),(1,2,50000,None)])
    response=post(client,'/book',dict(cinema_id=1,hall_number=2,show_date='2030-01-01',start_time='18:00',
                        seats_json='[{"row":1,"seat":1,"price":0},{"row":1,"seat":2}]'))
    assert response.location.startswith('/order/')
    assert fake_db.sql_containing('INSERT Orders')[0][1][4]==250000
    args=fake_db.sql_containing('INSERT INTO Ticket')[0][1]
    assert args[8]==args[18] and args[0]!=args[10] and args[9]+args[19]==250000


def test_access_and_admin_page(client,fake_db):
    login_as(client)
    assert client.get('/manage').status_code==403
    assert client.get('/entry').status_code==403
    login_as(client,role='Admin')
    fake_db.on('SELECT CAST(P.CompletedDate',[row(SaleDay=date.today(),CinemaName='C',Title='M',Method='Cash',
                                                  Amount=Decimal(50000),Returned=Decimal(0))])
    assert '50,000' in client.get('/manage').get_data(as_text=True)
    fake_db.on('SELECT C.GapMinutes',[(15,90)])
    fake_db.on('SELECT StartTime FROM',[(time(18),)])
    post(client,'/manage',dict(action='show',cinema=1,hall=2,film=1,start='18:05',end='20:00',
                               day='2090-05-01',days=1,price=100))
    assert fake_db.rollbacks==1 and not fake_db.sql_containing('INSERT [Session]')


def test_media(client,fake_db):
    login_as(client)
    fake_db.on('SELECT T.*,S.EndTime',[row(ShowDate=date.today(),StartTime=time(18),EndTime=time(20),
                                           Title='فیلم',CinemaName='سینما',HallNumber=1,RowNo=1,SeatNo=1)])
    for kind,header in [('png',b'\x89PNG'),('pdf',b'%PDF'),('ics',b'BEGIN:VCALENDAR')]:
        assert client.get('/pass/123/'+kind).data.startswith(header)


def test_member_views(client,fake_db):
    login_as(client)
    fake_db.on('SELECT * FROM [User]',[row(Username='user01',Wallet=0,FirstName='A',LastName='B')])
    fake_db.on('SELECT COUNT(*) FROM Ticket WHERE Username',[(0,)])
    for url in ['/profile','/help','/explore','/verify']:
        assert client.get(url).status_code==200
