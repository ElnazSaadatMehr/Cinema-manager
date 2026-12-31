"""Opt-in browser smoke test on SQL Server. Uses the same isolated fixture as the payment tests."""
import os
import threading
from datetime import timedelta

import pytest
from werkzeug.serving import make_server

from test_payments_db import TOMORROW, world as cinema_world  # noqa: F401

pytestmark=pytest.mark.skipif(
    os.getenv('CINEMA_TEST_DB')!='1' or 'test' not in os.getenv('DB_NAME','').lower()
    or os.getenv('CINEMA_BROWSER')!='1', reason='requires test SQL Server and CINEMA_BROWSER=1')


def test_calendar_zones_and_checkout(request, app_module, monkeypatch):
    world = request.getfixturevalue('cinema_world')
    from playwright.sync_api import sync_playwright
    from werkzeug.security import generate_password_hash
    from localization import localdate
    app=app_module.app
    monkeypatch.setenv('PAYMENT_FAILURE_RATE','0')
    day=TOMORROW+timedelta(days=1)
    with app.test_request_context():
        expected=localdate(day)
    cur=world.conn.cursor()
    cur.execute("UPDATE [User] SET Password=? WHERE Username=?",(generate_password_hash('demoPass9'),world.user))
    cur.execute("UPDATE Seat SET SeatType='VIP',Extra=25000 WHERE CinemaID=? AND SeatNo<=2",(world.cinema,))
    cur.execute("""INSERT [Session](CinemaID,HallNumber,ShowDate,StartTime,EndTime,FilmID,Price)
                   VALUES(?,1,?,'14:00','16:00',?,100000),(?,1,?,'18:00','20:00',?,120000)""",
                (world.cinema,TOMORROW,world.film,world.cinema,day,world.film))
    world.conn.commit()
    server=make_server('127.0.0.1',0,app,threaded=True)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge',headless=True)
            p=browser.new_page(base_url=f'http://127.0.0.1:{server.server_port}')
            p.set_default_timeout(5000)
            errors=[]
            p.on('pageerror',lambda e: errors.append(str(e)))
            p.route('https://**/*',lambda route:route.abort())
            p.goto('/')
            assert p.inner_text('.subnav [aria-current=page]')=='خانه'
            p.click('.landing-hero a[href="/movies"]')
            assert p.inner_text('.subnav [aria-current=page]')=='فیلم‌ها'
            p.click('#collapseMenu')
            assert p.is_hidden('#sideLinks a span')
            assert p.locator('.movie-card').count() and not p.locator('#schedule').count()
            p.click('.subnav a[href="/explore"]')
            p.wait_for_load_state('domcontentloaded')
            assert p.get_attribute('#collapseMenu','aria-expanded')=='false'
            p.click('#collapseMenu')
            assert p.inner_text('.subnav [aria-current=page]')=='سانس‌ها'
            assert p.is_visible('#schedule')
            p.click('.subnav a[href="/"]')
            p.click('.quick-links summary')
            assert p.is_hidden('.quick-links nav')
            p.click('.quick-links summary')
            p.click('.quick-links a[href$="#schedule"]')
            p.wait_for_url('**/explore#schedule')
            p.click('.quick-links a[href*="next=tickets"]')
            p.fill('#username',world.user)
            p.fill('#password','demoPass9')
            p.click('#loginForm button[type=submit]')
            p.wait_for_url('**/my_tickets#tickets')
            p.click('.quick-links a[href$="#movies"]')
            p.wait_for_url('**/movies#movies')
            p.click(f'[data-film-id="{world.film}"]')
            p.click('#calendarToggle')
            assert 'شنبه' in p.inner_text('#days')
            p.click(f'[data-date="{TOMORROW}"]')
            assert p.locator('#sessions button').count()==2
            assert p.is_hidden('#seatStage')
            p.click('#sessions button:first-of-type')
            p.wait_for_selector('.seat-free')
            assert 'ویلچر' in p.inner_text('.seat-legend') and 'ویژه' in p.inner_text('.seat-legend')
            assert not p.locator('.legend-swatch-disabled').count()
            assert p.input_value('[name=start_time]')=='14:00:00'
            cur.execute("UPDATE Seat SET Aisle=1 WHERE CinemaID=? AND SeatNo=3",(world.cinema,))
            world.conn.commit()
            p.click('#sessions button:last-of-type')
            p.wait_for_selector('.seat.aisle')
            p.click('#pickTogether')
            p.click('[data-zone=normal]')
            assert p.inner_text('#seatWarning') and not p.locator('.seat-selected').count()
            cur.execute("UPDATE Seat SET Aisle=0 WHERE CinemaID=? AND SeatNo=3",(world.cinema,))
            world.conn.commit()
            p.click('#calendarToggle')
            if not p.locator(f'[data-date="{day}"]').count():
                p.click('#nextMonth')
            p.click(f'[data-date="{day}"]')
            p.wait_for_selector('.legend-swatch-vip')
            assert expected.split()[0] in p.inner_text('#dateText')
            assert p.input_value('[name=show_date]')==str(day)
            assert p.input_value('[name=start_time]')=='18:00:00'
            p.wait_for_function("""() => {
                const color = selector => getComputedStyle(document.querySelector(selector)).backgroundColor;
                return color('.vip.seat-free') === color('.legend-swatch-vip')
                       && color('.vip.seat-free') !== color('.normal.seat-free');
            }""")
            p.click('#pickTogether')
            assert not p.locator('.seat-selected').count()
            p.click('[data-zone=normal]')
            assert p.locator('.normal.seat-selected').count()==2
            p.click('#pickTogether')
            p.click('[data-zone=vip]')
            assert p.locator('.vip.seat-selected').count()==2
            p.fill('#adjacent','3')
            p.click('#pickTogether')
            p.click('[data-zone=normal]')
            assert 'معمولی' in p.inner_text('#seatWarning')
            assert p.locator('.vip.seat-selected').count()==2
            p.set_viewport_size({'width':375,'height':812})
            assert p.eval_on_selector('#bookingModal','d=>d.scrollWidth<=d.clientWidth')
            p.click('#confirmBtn')
            p.wait_for_url('**/order/*')
            assert expected in p.inner_text('main')
            assert '۲۹۰٬۰۰۰ تومان' in p.inner_text('main')
            order_url=p.url
            p.click('#openMenu')
            p.keyboard.press('Escape')
            assert p.is_hidden('#sidebar')
            p.click('#openMenu')
            p.click('.language')
            p.wait_for_selector('html[lang=en]')
            assert p.url==order_url and '290,000 Toman' in p.inner_text('main')
            p.click('button[value=SIM]')
            p.wait_for_selector('img[alt=QR]')
            assert p.locator('img[alt=QR]').count()==2
            p.goto('/explore?sort=popular')
            p.click('#openMenu')
            assert p.inner_text('a[aria-current=page]')=='Best sellers'
            assert p.eval_on_selector('a[aria-current=page]',"e=>getComputedStyle(e).fontWeight")== '700'
            assert p.eval_on_selector_all('.subnav a',"els=>els.every(e=>getComputedStyle(e).textDecorationLine==='none')")
            p.click('.language')
            p.wait_for_selector('html[dir=rtl]')
            p.wait_for_load_state('domcontentloaded')
            assert 'پرفروش' in p.inner_text('a[aria-current=page]')
            movie=p.locator(f'.rank-row[data-film="{world.film}"]')
            assert movie.count()==1 and movie.get_attribute('data-rank')
            assert 'تومان' not in movie.inner_text() and 'بلیت' not in movie.inner_text()
            p.click('.rank-month [rel=prev]')
            p.wait_for_selector('.rank-month [rel=next]')
            assert not movie.count()
            p.click('.rank-month [rel=next]')
            movie.wait_for()
            assert movie.count()==1
            p.goto('/explore')
            assert p.is_visible('.basic-fields [name=title]')
            assert p.is_hidden('#filters [name=genre]')
            p.click('#filters summary')
            assert p.is_visible('#filters [name=genre]')
            p.click('#filters summary')
            p.fill('.basic-fields [name=title]','no-such-film-xyz')
            p.click('.filter-form button')
            assert 'سانسی پیدا نشد' in p.inner_text('#schedule')
            assert 'no-such-film-xyz' in p.inner_text('.applied')
            p.click('.applied a:first-child')
            assert 'این هفته' in p.inner_text('.schedule-head')
            p.click('#openMenu')
            p.click('.subnav a[href="/top-rated"]')
            movie.wait_for()
            assert movie.get_attribute('data-rank')==''
            assert not p.locator('.filter-form').count()
            try:
                cur.execute("""INSERT Review(Username,FilmID,Score,Body,Hidden)
                    VALUES(?,?,9,'Great',0),(?,?,1,'Hidden',1)""",
                    world.user,world.film,world.other,world.film)
                world.conn.commit()
                p.reload()
                assert movie.get_attribute('data-rank')
                assert '۹.۰ / ۱۰' in movie.inner_text() and '۱ رأی' in movie.inner_text()
            finally:
                cur.execute('DELETE Review WHERE FilmID=?',world.film)
                world.conn.commit()
            assert p.inner_text('a[aria-current=page]')=='برترین‌ها'
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
            cur.execute("""UPDATE Seat SET SeatType=CASE SeatNo WHEN 3 THEN 'Special' ELSE 'Wheelchair' END
                           WHERE CinemaID=? AND SeatNo IN (3,4)""",(world.cinema,))
            later=TOMORROW+timedelta(days=7)
            cur.execute("""INSERT [Session](CinemaID,HallNumber,ShowDate,StartTime,EndTime,FilmID,Price)
                           VALUES(?,1,?,'14:00','16:00',?,100000)""",(world.cinema,later,world.film))
            world.conn.commit()
            p.context.clear_cookies()
            p.goto(f'/movie/{world.film}')
            later_link=f'.show-row a[href*="day={later}"]'
            assert not p.locator(later_link).count()
            p.fill('.basic-fields [name=day]',str(later))
            p.click('.filter-form button')
            p.wait_for_selector(later_link)
            p.click('.clear-filters')
            assert not p.locator(later_link).count()
            p.goto(f'/movie/{world.film}?day={TOMORROW}')
            p.locator('a[href*="book="]').first.click()
            p.fill('#username',world.user)
            p.fill('#password','demoPass9')
            p.click('#loginForm button[type=submit]')
            p.wait_for_selector('.seat-free')
            assert p.input_value('[name=show_date]')==str(TOMORROW)
            assert p.input_value('[name=start_time]')=='14:00:00'
            for kind,color in [('special','rgb(134, 61, 196)'),('wheelchair','rgb(18, 100, 204)')]:
                seat=p.locator('.seat.'+kind)
                swatch=p.locator('.legend-swatch-'+kind)
                assert swatch.is_visible() and swatch.evaluate('e=>getComputedStyle(e).backgroundColor')==color
                seat.click()
                assert 'seat-selected' in seat.get_attribute('class')
                seat.click()
                p.wait_for_function('([kind,color])=>getComputedStyle(document.querySelector(".seat."+kind)).backgroundColor===color',
                                    arg=[kind,color])
            assert p.eval_on_selector('#bookingModal','d=>d.scrollWidth<=d.clientWidth')
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
