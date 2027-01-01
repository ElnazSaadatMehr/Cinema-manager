# راه‌اندازی CinemaOnline روی Supabase و Render

پروژه با Flask و Gunicorn روی Render اجرا می‌شود. داده‌ها در PostgreSQL و تصاویر
جدید در Supabase Storage می‌مانند. پوسترهای `static/posters` همراه برنامه هستند.
ورود، نقش‌ها و هش رمزهای فعلی حفظ می‌شوند؛ Supabase Auth لازم نیست.

## ۱. ساخت پروژه در Supabase

1. در [Supabase](https://supabase.com/dashboard) یک پروژهٔ Free بسازید. منطقه را
   نزدیک Render انتخاب کنید (پیش‌فرض `render.yaml` فرانکفورت است).
2. در **Storage** یک bucket عمومی به نام `cinema-media` بسازید. خواندن تصویرها
   عمومی است؛ برای کاربران ناشناس مجوز نوشتن ندهید.
3. از **Connect → Session pooler** آدرس PostgreSQL با پورت **5432** را بردارید.
   آدرس مستقیم و Transaction pooler روی پورت 6543 برای این تنظیمات مناسب نیستند.
4. Project URL مثل `https://PROJECT_REF.supabase.co` و کلید **Secret**
   (`sb_secret_...`، یا `service_role` قدیمی) را از تنظیمات پروژه بردارید.
   کلید فقط برای بک‌اند است؛ از کلید عمومی `anon` برای آپلود استفاده نکنید.
   اسکیما‌ی `cinema` را در فهرست Exposed schemas قرار ندهید.

## ۲. انتقال از SQL Server روی ویندوز

در پوشهٔ پروژه PowerShell باز کنید. پیش از کپی نهایی از مبدأ بکاپ بگیرید و ثبت
رزرو و تغییرات و اجرای `members.py` را موقتاً متوقف کنید. مبدأ باید تا
`database/05_cinema.sql` ارتقا یافته باشد. در نمونهٔ زیر نام سرور، پروژه و
میزبان Pooler را با مقدار **Connect** جایگزین کنید. رمز را در پنجرهٔ درخواست
رمز وارد کنید؛ آن را داخل فایل یا تاریخچهٔ فرمان ننویسید.

```powershell
python -m pip install -r requirements.txt
$env:DB_NAME = 'cinema'
$env:DB_SERVER = 'localhost'
$ref = 'PROJECT_REF'
$pool = 'HOST_FROM_SESSION_POOLER'
function Use-CinemaDb([string]$role) {
    $pw = Read-Host "Password for $role" -AsSecureString
    $encoded = [uri]::EscapeDataString([Net.NetworkCredential]::new('', $pw).Password)
    $env:DATABASE_URL = "postgresql://${role}.${ref}:${encoded}@${pool}:5432/postgres?sslmode=require"
}
Use-CinemaDb postgres
python migrate_postgres.py init
python migrate_postgres.py copy
```

`init` فقط یک بار روی پروژهٔ جدید اجرا می‌شود و ۲۶ جدول می‌سازد. اگر قبلاً
`supabase/schema.sql` را در SQL Editor اجرا کرده‌اید، `init` را تکرار نکنید.
`copy` بدون `--apply` یک اجرای آزمایشی است: داده‌ها و محدودیت‌ها را بررسی
می‌کند و تراکنش را برمی‌گرداند. اگر خطا دیدید ابتدا آن را رفع کنید.

اگر پوستر یا بنر آپلودی در `static/media` دارید، قبل از کپی نهایی این دو
متغیر را نیز در همان پنجره تنظیم کنید:

```powershell
$env:SUPABASE_URL = "https://${ref}.supabase.co"
$env:SUPABASE_STORAGE_KEY = [Net.NetworkCredential]::new('', (Read-Host 'Storage secret' -AsSecureString)).Password
```

پس از موفقیت اجرای آزمایشی:

```powershell
python migrate_postgres.py copy --apply
python migrate_postgres.py check
python migrate_postgres.py role
```

کپی ۲۵ جدول را با شناسه‌های اصلی منتقل و شمارهٔ بعدی شناسه‌ها را تنظیم می‌کند.
کدهای یک‌بارمصرف قبلی معتبر نیستند و منتقل نمی‌شوند. مقصد پُر بازنویسی نمی‌شود.
در صورت خطا تراکنش دیتابیس برمی‌گردد؛ فایل‌هایی که قبلاً به Storage رسیده‌اند
ممکن است باقی بمانند. `check` زمان تهران، تعداد فیلم‌ها و سانس‌های آینده را
نشان می‌دهد. اگر سانس آینده صفر است، از مدیریت سانس جدید بسازید.

`role` یک رمز **جدید** حداقل ۱۶ کاراکتری برای `cinema_app` می‌خواهد. آن را در
مدیر رمز نگه دارید. این نقش فقط به داده‌های برنامه دسترسی دارد. برای کنترل نهایی:

```powershell
Use-CinemaDb cinema_app
python migrate_postgres.py check
```

## ۳. انتشار روی Render

بعد از قرار گرفتن فایل‌های این نسخه در GitHub، در [Render](https://dashboard.render.com/)
گزینهٔ **New → Blueprint** را بزنید و مخزن `Cinema-manager` و شاخهٔ `main`
را انتخاب کنید. تنظیمات Docker، فونت فارسی PDF، HTTPS cookie، کلید ثابت
Flask و پلن Free در `render.yaml` قرار دارند. سه مقدار لازم:

| متغیر | مقدار |
|---|---|
| `DATABASE_URL` | آدرس Session pooler با `cinema_app.PROJECT_REF` و رمز **همین نقش**؛ رمز باید URL-encoded باشد. |
| `SUPABASE_URL` | آدرس HTTPS پروژه، بدون `/storage/v1` |
| `SUPABASE_STORAGE_KEY` | کلید Secret سمت سرور از مرحلهٔ ۱ |

بعد از `Use-CinemaDb cinema_app` می‌توانید با `Set-Clipboard -Value $env:DATABASE_URL`
آدرس را به فیلد امن Render منتقل کنید. سپس کلیپ‌بورد را پاک کنید و پنجره را ببندید.
رمز دیتابیس، کلیدها یا آدرس کامل اتصال را در Git یا چت نفرستید.

پس از Deploy، `/healthz` باید `ok` بدهد. صفحهٔ `/` و `/movies` اتصال به
دیتابیس را هم بررسی می‌کنند. با یک حساب آزمایشی ورود، رزرو، پرداخت شبیه‌سازی‌شده،
PDF و بارگذاری تصویر را بررسی کنید. برای ورود مدیر از حساب منتقل‌شده استفاده کنید.
اگر پروژه با داده‌های نمایشی ساخته شده، پیش از عمومی‌کردن رمز حساب‌های دارای
دسترسی مدیریت را تغییر دهید.

## ۴. اعلان‌ها و محدودیت‌های پلن رایگان

- پلن رایگان Render در بیکاری می‌خوابد. اولین درخواست ممکن است کند باشد.
  پروژهٔ رایگان Supabase هم ممکن است بعد از مدتی عدم فعالیت متوقف شود.
- آزادسازی صندلی‌های منقضی در مسیرهای رزرو و پرداخت انجام می‌شود. زمان
  پرداخت و استرداد بر اساس ساعت PostgreSQL به وقت تهران است.
- برای کد ایمیل، `RESEND_API_KEY` و `SMTP_FROM` (فرستندهٔ تأییدشده) را در
  Render تنظیم کنید. این روش HTTPS است. برای پیامک `SMS_URL` و `SMS_TOKEN`
  مطابق سرویس قبلی لازم‌اند. هزینه و سهمیهٔ این سرویس‌ها مستقل است.
  اگر کاربران فعلی ورود دومرحله‌ای دارند، پیش از انتقال نهایی ارسال کد را تست کنید.
- یادآوری خودکار و فهرست انتظار به اجرای دوره‌ای `python members.py --once`
  نیاز دارند. در یک زمان‌بند جدا با متغیرهای اتصال و ارسال پیام اجرا کنید؛
  یا روی یک سیستم روشن با همین تنظیمات `python members.py` را اجرا کنید.
  این Blueprint فقط یک وب‌سرویس رایگان می‌سازد و Worker پولی ندارد.

## اجرای محلی و تست

در پنجره‌ای بدون `DATABASE_URL`، اجرای `python app.py` در ویندوز همچنان از
SQL Server استفاده می‌کند. برای تست PostgreSQL فقط از یک دیتابیس محلی جدا با
نام `cinema_test` و اسکیمای بالا استفاده کنید. **تست‌ها را روی Supabase اجرا نکنید.**

```powershell
python -m pip install -r requirements-dev.txt
$env:DATABASE_URL = 'postgresql://postgres@127.0.0.1:5432/cinema_test'
$env:DB_NAME = 'cinema_test'
$env:CINEMA_TEST_DB = '1'
$env:CINEMA_BROWSER = '1'
python -m pytest -q
```

تست مرورگر به Microsoft Edge نیاز دارد. برای بازگشت به نسخهٔ محلی، پنجرهٔ
PowerShell جدیدی باز کنید. انتقال یک‌طرفه است؛ سفارش‌هایی که بعداً در سایت
ثبت می‌شوند خودکار به SQL Server برنمی‌گردند.
