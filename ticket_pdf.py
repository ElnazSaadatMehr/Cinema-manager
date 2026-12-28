"""Printable admission pass. The scanner reads the original, unscaled QR."""
from PIL import Image, ImageDraw, ImageFont, features

from localization import digits, lang, localdate


def _font(size, bold):
    try:
        return ImageFont.truetype('tahomabd.ttf' if bold else 'tahoma.ttf', size)
    except OSError:
        return ImageFont.truetype('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf', size)


def _display(text):
    if features.check('raqm'):
        return text
    import arabic_reshaper
    from bidi.algorithm import get_display
    return get_display(arabic_reshaper.reshape(text))


def render_ticket(ticket, qr):
    navy, muted, gold = '#182d47', '#52647a', '#efcd8c'
    paper, line = '#f6f1e7', '#d8ccba'
    page = Image.new('RGB', (900, 1140), paper)
    draw = ImageDraw.Draw(page)

    def label(text, y, size, color=navy, *, x=450, bold=False, width=740):
        text = _display(str(text))
        font = _font(size, bold)
        length = draw.textlength(text, font=font)
        if length > width:
            font = _font(max(1, int(size * width / length)), bold)
        draw.text((x, y), text, font=font, fill=color, anchor='mm')

    draw.rounded_rectangle((36, 36, 864, 1104), 35, fill='white', outline=line, width=2)
    draw.rounded_rectangle((36, 36, 864, 320), 35, fill=navy)
    draw.rectangle((36, 265, 864, 320), fill=navy)
    for x in (100, 635):
        draw.line((x, 103, x+165, 103), fill='#8e815f', width=2)
    label(lang('سینما آنلاین', 'CinemaOnline'), 100, 28, gold, bold=True)
    title = lang(getattr(ticket, 'PersianTitle', None) or ticket.Title, ticket.Title)
    label(title, 183, 46, 'white', bold=True)
    label(ticket.CinemaName, 258, 31, '#e1e9f1')

    label(localdate(ticket.ShowDate), 378, 31, bold=True)
    draw.line((86, 433, 814, 433), fill=line, width=2)
    fields = [
        (lang('ساعت', 'Time'), ticket.StartTime.strftime('%H:%M')),
        (lang('سالن', 'Hall'), ticket.HallNumber),
        (lang('ردیف', 'Row'), ticket.RowNo),
        (lang('صندلی', 'Seat'), ticket.SeatNo),
    ]
    for i, (name, value) in enumerate(lang(fields[::-1], fields)):
        x = 180 + i*180
        if i:
            draw.line((x-90, 468, x-90, 554), fill=line, width=2)
        label(name, 478, 25, muted, x=x)
        label(digits(value), 534, 37, x=x, bold=True, width=160)

    for x in range(84, 814, 28):
        draw.line((x, 608, x+14, 608), fill=line, width=3)
    for x in (36, 864):
        draw.ellipse((x-22, 586, x+22, 630), fill=paper)
    page.paste(qr, ((900-qr.width)//2, 823-qr.height//2))
    label(lang('برای ورود، این کد را نشان دهید.', 'Show this code at the entrance.'),
          1045, 26, muted)
    return page
