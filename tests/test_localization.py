from datetime import date

from flask import session

from localization import input_date, iso_date, localdate


def test_new_year_and_weekday(app_module):
    with app_module.app.test_request_context():
        day = date(2026, 3, 21)
        assert localdate(day)=='شنبه ۱۴۰۵/۰۱/۰۱'
        assert iso_date(input_date(day))==day.isoformat()
        assert iso_date('۱۳۹۹/۱۲/۳۰')=='2021-03-20'
        session['lang']='en'
        assert localdate(day)=='Saturday, 2026-03-21'
        assert input_date(day)==day


def test_language_switch_preserves_date_and_filter(app_module, fake_db):
    browser=app_module.app.test_client()
    url='/explore?day=1405/01/01&sort=stars'
    assert browser.get(url).status_code==200
    assert fake_db.sql_containing('WITH Schedule AS')[0][1]==('2026-03-21',)
    response=browser.get('/language', query_string={'next':url})
    assert response.location=='/explore?day=2026-03-21&sort=stars'
    html=browser.get(response.location).get_data(as_text=True)
    assert 'dir="ltr"' in html and 'Top rated' in html
    response=browser.get('/language',query_string={'next':response.location},follow_redirects=True)
    html=response.get_data(as_text=True)
    assert 'dir="rtl"' in html and '۱۴۰۵/۰۱/۰۱' in html and 'برترین‌ها' in html
    assert browser.get('/language',query_string={'next':'//example.org'}).location=='/'


def test_default_language_errors_and_switch(app_module):
    browser=app_module.app.test_client()
    fa=browser.get('/register_page').get_data(as_text=True)
    assert 'تکرار رمز عبور' in fa and 'Confirm Password' not in fa
    assert 'صفحه پیدا نشد' in browser.get('/invalid').get_data(as_text=True)
    browser.get('/language')
    en=browser.get('/register_page').get_data(as_text=True)
    assert 'Confirm Password' in en and 'تکرار رمز عبور' not in en
    assert 'Page not found' in browser.get('/invalid').get_data(as_text=True)
