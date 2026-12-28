"""Presentation only: SQL keys, input values, references and user content stay intact."""
import re
from datetime import date, datetime
from decimal import Decimal

import jdatetime
from flask import session


def lang(fa, en):
    return en if session.get('lang') == 'en' else fa


def persian_digits(value):
    return str(value).translate(str.maketrans('0123456789,', '۰۱۲۳۴۵۶۷۸۹٬'))


def digits(value):
    return persian_digits(value) if lang(True, False) else str(value)


def localdate(day):
    if not day:
        return '—'
    if isinstance(day, datetime):
        return localdate(day.date()) + ' · ' + digits(day.strftime('%H:%M'))
    if session.get('lang') == 'en':
        return day.strftime('%A, %Y-%m-%d')
    weekday = ('دوشنبه','سه‌شنبه','چهارشنبه','پنجشنبه','جمعه','شنبه','یکشنبه')[day.weekday()]
    jalali = jdatetime.date.fromgregorian(date=day)
    return weekday + ' ' + digits(jalali.strftime('%Y/%m/%d'))


def input_date(value):
    """Keep the stored value Gregorian; show editable Jalali dates in Persian."""
    if not value or session.get('lang')=='en':
        return value or ''
    try:
        day = date.fromisoformat(str(value))
        return digits(jdatetime.date.fromgregorian(date=day).strftime('%Y/%m/%d'))
    except ValueError:
        return value


def iso_date(value):
    year, month, day = map(int, re.split('[-/]',value.strip()))
    if session.get('lang')!='en' and year<1700:
        return jdatetime.date(year,month,day).togregorian().isoformat()
    return date(year,month,day).isoformat()


def month_key(day):
    if session.get('lang')=='en':
        return str(day)[:7]
    return digits(jdatetime.date.fromgregorian(date=day).strftime('%Y/%m'))


FA = {
    'Two imprisoned men bond over a number of years, finding solace and eventual redemption.':
        'اندی، بانکداری که به حبس ابد محکوم شده، در زندان شاوشنک با رد دوست می‌شود. در سال‌هایی که برای دیگران شبیه هم می‌گذرند، اندی با ساختن کتابخانه و دنبال کردن رؤیای آزادی، به زندگی خودش و هم‌بندی‌هایش معنای تازه‌ای می‌دهد.',
    'A thief who steals corporate secrets through dream-sharing technology.':
        'دام کاب با ورود به خواب دیگران، رازهایشان را می‌دزدد. این بار برای بازگشت به خانه باید کاری برعکس انجام دهد: ایده‌ای را در ذهن یک نفر بکارد، بی‌آنکه او متوجه شود. اما خاطرات کاب مأموریت گروه را به خطر می‌اندازند.',
    'درامی اجتماعی درباره یک زوج ایرانی درگیر مسائل خانوادگی.':
        'سیمین می‌خواهد برای آیندهٔ دخترش از ایران برود، اما نادر نمی‌خواهد پدر بیمارش را تنها بگذارد. وقتی سیمین خانه را ترک می‌کند، نادر برای مراقبت از پدرش زنی را استخدام می‌کند. یک اتفاق، زندگی دو خانواده را به هم گره می‌زند.',
    'CreditCard':'کارت بانکی','OnlineGateway':'درگاه آنلاین',
    'Paid':'پرداخت‌شده','Reserved':'رزرو شده','Failed':'ناموفق','Pending':'در انتظار پرداخت',
    'Cancelled':'لغو شده','Refunded':'مسترد شده','Expired':'منقضی شده','Used':'استفاده شده',
    'Online':'آنلاین','Cash':'نقدی','Wallet':'کیف پول','SimulatedGateway':'درگاه آزمایشی',
    'SIM':'آزمایشی','Customer':'مشتری','Staff':'کارمند','Admin':'مدیر','Operator':'اپراتور',
    'NowShowing':'در حال اکران','Archived':'بایگانی','Draft':'پیش‌نویس','ComingSoon':'به‌زودی',
    'Normal':'معمولی','Special':'ویژه','Wheelchair':'ویلچر','VIP':'VIP',
    'Drama':'درام','Action':'اکشن','Thriller':'هیجان‌انگیز','Sci-Fi':'علمی‌تخیلی',
    'Crime':'جنایی','Family':'خانوادگی','Comedy':'کمدی','English':'انگلیسی','Persian':'فارسی','Japanese':'ژاپنی',
    'SIMULATED_DECLINE':'رد پرداخت آزمایشی','SIMULATED_INSUFFICIENT_FUNDS':'موجودی آزمایشی ناکافی',
    'SIMULATED_TIMEOUT':'پایان مهلت آزمایشی','PENDING_EXPIRED':'انقضای پرداخت','SEED_DATA':'دادهٔ نمونه',
    'check-in':'ثبت ورود','refund':'استرداد','movie':'فیلم','cinema':'سینما','show':'سانس',
    'hall':'سالن','seat':'صندلی','review':'دیدگاه','role':'نقش','price':'قیمت','cancel':'لغو','coupon':'تخفیف',
    'The simulated gateway declined this payment.':'درگاه آزمایشی پرداخت را رد کرد.',
    'The simulated gateway reported insufficient funds.':'موجودی آزمایشی کافی نبود.',
    'The simulated gateway did not answer in time.':'مهلت پاسخ درگاه آزمایشی به پایان رسید.',
    'The payment was not completed in time and was cancelled automatically.':'مهلت پرداخت پایان یافت و پرداخت لغو شد.',
    'This is demo data from the seed script.':'این پرداخت نمونه است.',
    'The payment did not complete.':'پرداخت کامل نشد.',
    'Service unavailable':'سرویس در دسترس نیست',
    'The database cannot be reached right now. Please try again in a few minutes.':'اتصال به پایگاه داده برقرار نشد. چند دقیقهٔ دیگر دوباره تلاش کنید.',
    'Request not accepted':'درخواست پذیرفته نشد',
    'The form is invalid or has expired. Go back, reload the page and try again.':'فرم نامعتبر یا منقضی شده است. صفحه را تازه کنید و دوباره تلاش کنید.',
    'Page not found':'صفحه پیدا نشد','We could not find what you were looking for.':'صفحهٔ موردنظر در دسترس نیست.',
    'Something went wrong':'خطای داخلی','An unexpected error happened. It has been logged.':'خطایی غیرمنتظره رخ داد و ثبت شد.',
    'Database connection error. Please try again later.':'اتصال به پایگاه داده برقرار نشد. دوباره تلاش کنید.',
    'Please log in to continue.':'برای ادامه وارد حساب شوید.',
    'Access denied. Staff access required.':'این بخش مخصوص کارکنان است.',
    'Please fill in all required fields.':'همهٔ فیلدهای ضروری را پر کنید.',
    'Username must be at least 3 characters and contain no spaces.':'نام کاربری باید حداقل ۳ نویسه و بدون فاصله باشد.',
    'Please enter a valid email address.':'نشانی ایمیل معتبر وارد کنید.',
    'Passwords do not match.':'رمزهای عبور یکسان نیستند.',
    'Password must be at least 6 characters long.':'رمز عبور باید حداقل ۶ نویسه باشد.',
    'Username already exists. Please choose a different one.':'این نام کاربری قبلاً ثبت شده است.',
    'Email already registered. Please use a different email.':'این ایمیل قبلاً ثبت شده است.',
    'Username or email already exists. Please try different values.':'نام کاربری یا ایمیل تکراری است.',
    'Database error occurred. Please try again later.':'خطای پایگاه داده. بعداً دوباره تلاش کنید.',
    'A database error occurred. Please try again later.':'خطای پایگاه داده. بعداً دوباره تلاش کنید.',
    'Registration successful! Please log in.':'ثبت‌نام انجام شد. وارد حساب شوید.',
    'Please enter both username and password.':'نام کاربری و رمز عبور را وارد کنید.',
    'Too many failed login attempts. Please wait a few minutes and try again.':'تعداد تلاش‌های ناموفق زیاد است. چند دقیقهٔ دیگر دوباره امتحان کنید.',
    'Invalid username or password.':'نام کاربری یا رمز عبور نادرست است.',
    'You have been logged out successfully.':'از حساب خارج شدید.',
    'Please select at least one seat before booking.':'برای رزرو حداقل یک صندلی انتخاب کنید.',
    'Invalid seat data. Please select your seats again.':'اطلاعات صندلی معتبر نیست. دوباره انتخاب کنید.',
    'Please select at least one seat.':'حداقل یک صندلی انتخاب کنید.',
    'Seat data is malformed. Please select your seats again.':'اطلاعات صندلی معتبر نیست. دوباره انتخاب کنید.',
    'The selected showtime is not valid. Please choose it again.':'سانس انتخاب‌شده معتبر نیست.',
    'The selected showtime does not exist or has already started.':'سانس پیدا نشد یا قبلاً شروع شده است.',
    'Seat does not exist in the selected hall.':'این صندلی در سالن انتخابی در دسترس نیست.',
    'Seat already taken.':'این صندلی قبلاً رزرو شده است.',
    'Your reservation was cancelled and the seat was released.':'رزرو لغو و صندلی آزاد شد.',
    'This ticket cannot be cancelled (it is not an unpaid reservation of yours).':'این بلیت قابل لغو نیست.',
    'Online payment is currently switched off.':'پرداخت آنلاین غیرفعال است.',
    'This ticket is not an unpaid reservation any more, so nothing was changed.':'این بلیت دیگر در انتظار پرداخت نیست. تغییری ثبت نشد.',
}

EN = {
    'درامی اجتماعی درباره یک زوج ایرانی درگیر مسائل خانوادگی.':
        'Simin wants to move abroad for her daughter’s future. Nader wants to stay and care for his ailing father. When Simin moves out, Nader hires a caregiver, and a dispute draws both families into a search for the truth.',
    'NowShowing':'Now showing','ComingSoon':'Coming soon','CreditCard':'Credit card','OnlineGateway':'Online gateway',
    'عنوان':'Title','استان':'Province','شهر':'City','رده سنی':'Age rating','نوع صندلی':'Seat type',
    'تاریخ':'Date','بعد از ساعت':'After','حداقل قیمت پایه':'Minimum base price','حداکثر قیمت پایه':'Maximum base price',
    'نزدیک‌ترین':'Soonest','امتیاز':'Rating','پرفروش':'Best selling','ارزان':'Lowest price','گران':'Highest price','جدید':'Newest',
    'عنوان اصلی':'Original title','عنوان فارسی':'Persian title','شناسه IMDb':'IMDb ID','کارگردان':'Director',
    'تهیه‌کننده':'Producer','خلاصه':'Synopsis','ژانرها با ویرگول':'Genres, comma-separated',
    'زبان‌ها با ویرگول':'Languages, comma-separated','بازیگران با ویرگول':'Cast, comma-separated',
    'دقیقه':'Minutes','انتشار':'Release date','لینک مستقیم تریلر HTTPS':'Trailer URL (HTTPS)',
    'پوستر':'Poster','بنر':'Banner','نام':'Name','تلفن':'Phone','نشانی':'Address',
    'فاصله نظافت (دقیقه)':'Cleaning gap (minutes)','مهلت حضوری (دقیقه قبل از شروع)':'Cash deadline (minutes before show)',
    'کد':'Code','درصد':'Percent','سقف':'Maximum discount','حداقل خرید':'Minimum spend','اعتبار':'Valid until',
    'ظرفیت':'Capacity','سهم هر نفر':'Per user','شماره سالن جدید':'New hall number','تعداد ردیف':'Rows',
    'صندلی هر ردیف':'Seats per row','سالن':'Hall','ردیف':'Row','صندلی':'Seat','اضافه قیمت':'Surcharge',
    'تاریخ شروع':'Start date','تعداد روز':'Days','آغاز':'Start','پایان':'End','قیمت پایه':'Base price',
    'شناسه فقط برای ویرایش':'ID for editing only','قیمت':'Price',
    'پاپ‌کورن':'Popcorn','نوشیدنی':'Drink','روز':'Day','ماه':'Month','سینما':'Cinema',
    'فیلم':'Movie','روش پرداخت':'Payment method','ژانر':'Genre','زبان':'Language','بازیگران':'Cast',
    'ثبت شد':'Saved','کد اشتباه یا منقضی است.':'Invalid or expired code.',
    'پرداخت با موفقیت ثبت شد.':'Payment successful.',
    'حداقل ۸ نویسه وارد کنید.':'Enter at least 8 characters.','رمز فعلی درست نیست.':'Incorrect current password.',
    'اطلاعات نامعتبر':'Invalid details','ایمیل نامعتبر':'Invalid email','ایمیل یا تلفن تکراری است.':'Email or phone already registered.',
    'رمز جدید حداقل ۸ نویسه باشد.':'New password must contain at least 8 characters.',
    'متن نامعتبر':'Invalid text','مهلت رزرو حضوری تمام شده است.':'The counter reservation deadline has passed.',
    'کد تخفیف قابل استفاده نیست.':'This discount code is not applicable.',
    'ظرفیت تخفیف تمام شده است.':'Discount limit reached.','گیرنده هدیه پیدا نشد.':'Gift recipient not found.',
    'خوراکی نامعتبر':'Invalid snack','پرداخت آزمایشی غیرفعال است.':'Simulated payment is disabled.',
    'موجودی کافی نیست.':'Insufficient balance.',
    'پرداخت آزمایشی ناموفق بود. تا پایان مهلت می‌توانید دوباره تلاش کنید.':'Simulated payment failed. Try again before the deadline.',
    'سفارش دیگر قابل پرداخت نیست.':'Order is no longer payable.','وضعیت بلیت تغییر کرده است.':'Ticket status has changed.',
    'سفارش فعال نیست.':'Order is inactive.','سفارش لغو شد.':'Order cancelled.',
    'بلیت قابل استرداد نیست.':'Ticket cannot be refunded.','مهلت استرداد تمام شده است.':'Refund period has ended.',
    'بلیت معتبر نیست.':'Invalid ticket.','قبلاً استفاده شده':'Already used','خارج از زمان ورود':'Outside admission hours',
    'ورود ثبت شد.':'Admission recorded.','تصویر بزرگ است':'Image too large','وضعیت نامعتبر':'Invalid status',
    'نشانی تریلر نامعتبر':'Invalid trailer URL','فیلم نامعتبر':'Invalid movie','بازه نامعتبر':'Invalid range',
    'مدت سانس کمتر از زمان فیلم یا سالن نامعتبر است.':'The slot is too short or the hall is invalid.',
    'سانس دارای سابقه فروش را لغو کنید و سانس جدید بسازید.':'Cancel the booked showtime and create a new one.',
    'سانس باید در آینده باشد.':'Choose a future showtime.','سانس پیدا نشد':'Showtime not found',
    'زمان نامعتبر':'Invalid time','نقش خودتان را نمی‌توانید تغییر دهید.':'You cannot change your own role.',
    'نام کاربری نامعتبر':'Invalid username','سینما را انتخاب کنید.':'Select a cinema.',
    'ابعاد سالن نامعتبر':'Invalid hall size','صندلی نامعتبر':'Invalid seat',
    'این صندلی بلیت فعال دارد.':'This seat has an active booking.','سانس نامعتبر':'Invalid showtime',
    'سانس فعال پیدا نشد':'No active showtime found','محدودیت نامعتبر':'Invalid limit',
    'اطلاعات نامعتبر، تکراری یا ناسازگار است.':'Invalid, duplicate or conflicting details.',
    'ثبت نظر بعد از ورود به سالن ممکن است.':'Reviews are available after check-in.',
    'امتیاز یا متن نامعتبر':'Invalid rating or text',
    'صندلی آزاد شد؛ سانس‌های فیلم را بررسی کنید.':'A seat is available. Check the movie schedule.',
}


def translate(value):
    return lang(FA, EN).get(value, value)


def notice_content(body, *, english=False):
    """Separate the internal order link from the message, including older payment notices."""
    text = (body or '').strip()
    order_id = None
    if text.startswith(('خرید موفق ', 'بلیت هدیه دریافت کردید:', 'پایان مهلت پرداخت نزدیک است:')):
        link = re.search(r'(?: · |: )/order/([a-zA-Z0-9-]+)$', text)
        if link:
            order_id = link[1]
            text = text[:link.start()]

    purchase = re.fullmatch(r'خرید موفق (\d[\d,]*(?:\.\d+)?) تومان(?: · .*)?', text)
    refund = re.fullmatch(r'(\d[\d,]*(?:\.\d+)?) تومان بابت استرداد به کیف پول برگشت\.', text)
    if purchase or refund:
        amount = Decimal((purchase or refund)[1].replace(',', ''))
        price = f'{amount:,.0f}'
        if purchase:
            text = (f'Your purchase of {price} Toman was successful.' if english else
                    f'خرید شما به مبلغ {persian_digits(price)} تومان با موفقیت انجام شد.')
        else:
            text = (f'{price} Toman was refunded to your wallet.' if english else
                    f'{persian_digits(price)} تومان به کیف پول شما برگشت.')
    elif text == 'بلیت هدیه دریافت کردید':
        text = 'You received a gift ticket.' if english else 'یک بلیت هدیه دریافت کردید.'
    elif text == 'پایان مهلت پرداخت نزدیک است':
        text = 'Your payment deadline is approaching.' if english else 'مهلت پرداخت سفارش شما رو به پایان است.'
    elif english:
        text = message(text)
    return text, order_id


def audit_detail(entry):
    detail=entry.Detail
    if not detail:
        return '—'
    if entry.ActionName=='role':
        name, role, branch=detail.rsplit(' ',2)
        return f'{name} · {translate(role)} · {digits(branch) if branch!="None" else "—"}'
    return detail


def message(value):
    """Localize known application messages without translating user-defined text."""
    patterns = lang([
        (r'Welcome back, (.*)!', r'خوش آمدید، \1!'),
        (r'One of the fields is too long .*', 'طول یکی از فیلدها بیشتر از حد مجاز است.'),
        (r'You can select a maximum of (\d+) seats per booking.', r'در هر رزرو حداکثر \1 صندلی انتخاب کنید.'),
        (r'Maximum (\d+) unpaid reservations.', r'حداکثر \1 رزرو پرداخت‌نشده مجاز است.'),
        (r'Duplicate seat Row (\d+) Seat (\d+) in your selection.', r'ردیف \1، صندلی \2 تکراری است.'),
        (r'Booking details incomplete.*', 'اطلاعات سانس ناقص است.'),
        (r'One or more seats were just taken.*', 'یک یا چند صندلی به‌تازگی رزرو شده‌اند. لطفاً دوباره انتخاب کنید.'),
        (r'This ticket cannot be paid now:.*', 'پرداخت این بلیت ممکن نیست. مالکیت، وضعیت و زمان سانس را بررسی کنید.'),
        (r'Something went wrong while processing the payment.*', 'پرداخت کامل نشد. وضعیت بلیت را بررسی کنید.'),
        (r'Ticket marked as paid \(cash\). Payment reference: (.*)', r'پرداخت نقدی ثبت شد. پیگیری: \1'),
    ], [
        (r'تداخل سانس یا زمان نظافت در (.*)',r'Schedule or cleaning time conflict on \1'),
        (r'سانس جدید: (.*)',r'New showtime: \1'),
        (r'(.*) · شروع سانس در کمتر از یک ساعت: (.*)',r'\1 · Starts within an hour: \2'),
        (r'لغو سانس؛ برای استرداد به بلیت مراجعه کنید: (.*)',r'Show cancelled. Open your ticket for a refund: \1'),
    ])
    for pattern, replacement in patterns:
        match = re.fullmatch(pattern, value)
        if match:
            return match.expand(replacement)
    return translate(value)
