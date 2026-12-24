// Only ISO dates and numeric seat coordinates cross the server boundary.
(() => {
    const $ = id => document.getElementById(id);
    const modal = $('bookingModal'), form = $('bookingForm');
    const fa = document.documentElement.lang === 'fa';
    const L = (persian, english) => fa ? persian : english;
    const locale = L('fa-IR-u-ca-persian', 'en-US');
    const number = n => Number(n).toLocaleString(locale);
    const money = n => number(n) + L(' تومان', ' Toman');
    const label = s => `${L('ردیف','Row')} ${number(s.row)}${L('،',',')} ${L('صندلی','Seat')} ${number(s.seat)}`;
    const maximum = Number($('adjacent').max);
    const key = s => `${s.row}-${s.seat}`;
    const selected = new Map();
    const dates = new Map();
    const months = new Map();
    let active, requestId = 0, monthIndex = 0, seats = [];

    function element(tag, text, css) {
        const node = document.createElement(tag);
        if (text) node.textContent = text;
        if (css) node.className = css;
        return node;
    }

    function button(text, click) {
        const b = element('button', text);
        b.type = 'button';
        b.addEventListener('click', click);
        return b;
    }

    async function get(url) {
        const response = await fetch(url);
        if (response.redirected) location.assign(response.url);
        if (!response.ok) throw new Error(response.status);
        return response.json();
    }

    const dateFormat = options => new Intl.DateTimeFormat(locale, {...options, timeZone:'UTC'});
    const monthFormat = dateFormat({month:'long',year:'numeric'});
    const dayFormat = dateFormat({day:'numeric'});
    const fullFormat = dateFormat({weekday:'long',day:'numeric',month:'long',year:'numeric'});
    const isoDay = iso => new Date(`${iso}T12:00:00Z`);
    const week = Array.from({length:7}, (_,i) =>
        dateFormat({weekday:'long'}).format(new Date(Date.UTC(2026,0,(fa ? 3 : 4)+i))));

    function calendar(open) {
        $('calendar').hidden = !open;
        $('calendarToggle').setAttribute('aria-expanded', String(open));
        if (open) {
            renderMonth();
            $('days').querySelector('[aria-pressed=true], button:not(:disabled)')?.focus();
        }
    }

    function renderMonth() {
        const month = [...months.keys()][monthIndex];
        const datesInMonth = months.get(month);
        $('monthName').textContent = month;
        $('prevMonth').disabled = monthIndex === 0;
        $('nextMonth').disabled = monthIndex === months.size-1;
        const grid = $('days');
        grid.replaceChildren(...week.map(name => element('span', name)));
        // Walk from the first available date to its calendar month boundary (including leap years).
        const day = isoDay(datesInMonth[0]);
        while (monthFormat.format(day.getTime()-86400000) === month) day.setUTCDate(day.getUTCDate()-1);
        const offset = (day.getUTCDay() + (fa ? 1 : 0)) % 7;
        for (let i=0;i<offset;i++) grid.append(element('span'));
        while (monthFormat.format(day) === month) {
            const iso = day.toISOString().slice(0,10);
            const b = button(dayFormat.format(day), () => chooseDate(iso));
            b.dataset.date = iso;
            b.disabled = !dates.has(iso);
            b.title = fullFormat.format(day);
            b.setAttribute('aria-label', b.title);
            b.setAttribute('aria-pressed', String(form.elements.show_date.value === iso));
            grid.append(b);
            day.setUTCDate(day.getUTCDate()+1);
        }
    }

    function resetMap() {
        requestId++;
        active = null;
        seats = [];
        selected.clear();
        form.elements.seats_json.value = '';
        $('confirmBtn').disabled = true;
        $('seatStage').hidden = true;
        $('seatWarning').textContent = '';
        $('bookingMessage').textContent = '';
        $('seatMapContainer').replaceChildren();
        showZone(false);
    }

    function chooseDate(iso, preferred) {
        resetMap();
        calendar(false);
        form.elements.show_date.value = iso;
        $('dateText').textContent = fullFormat.format(isoDay(iso));
        const shows = dates.get(iso);
        const group = $('sessions');
        group.replaceChildren();
        if (shows.length>1) group.append(element('p', L('سینما و ساعت را انتخاب کنید','Choose a cinema and time')));
        for (const show of shows) {
            const time = show.start_time.slice(0,5).replace(/\d/g, n=>number(n));
            const title = `\u2068${show.cinema_name}\u2069 · ${L('سالن','Hall')} ${number(show.hall_number)} · \u2066${time}\u2069 · \u2068${money(show.price)}\u2069`;
            const b = button(title, () => {
                if (active===show) return;
                resetMap();
                active = show;
                for (const field of ['cinema_id','hall_number','start_time']) form.elements[field].value = show[field];
                group.querySelectorAll('button').forEach(el => el.setAttribute('aria-pressed',String(el===b)));
                loadSeats();
            });
            group.append(b);
            if (show===preferred || shows.length===1) b.click();
        }
    }

    async function open(card, pref) {
        form.reset();
        resetMap();
        dates.clear();
        months.clear();
        monthIndex = 0;
        calendar(false);
        $('sessions').replaceChildren();
        $('dateText').textContent = L('انتخاب تاریخ سانس','Select date');
        $('modalMovieTitle').textContent = card.dataset.movieTitle;
        $('calendarToggle').disabled = true;
        $('bookingMessage').textContent = L('در حال دریافت سانس‌ها…','Loading showtimes…');
        modal.showModal();
        const id = requestId;
        try {
            const data = await get(`/get_showtimes/${card.dataset.filmId}`);
            if (id!==requestId) return;
            for (const show of data) {
                const iso = show.show_date;
                if (!dates.has(iso)) {
                    dates.set(iso,[]);
                    const month = monthFormat.format(isoDay(iso));
                    if (!months.has(month)) months.set(month,[]);
                    months.get(month).push(iso);
                }
                dates.get(iso).push(show);
            }
            $('calendarToggle').disabled = !dates.size;
            $('bookingMessage').textContent = dates.size ? '' : L('سانس آینده‌ای برای این فیلم وجود ندارد.','No upcoming shows.');
            const preferred = pref && data.find(s=> String(s.cinema_id)===pref.get('cinema') &&
                String(s.hall_number)===pref.get('hall') && s.show_date===pref.get('day') && s.start_time===pref.get('start'));
            if (preferred) {
                monthIndex = [...months.keys()].indexOf(monthFormat.format(isoDay(preferred.show_date)));
                chooseDate(preferred.show_date,preferred);
            } else if (dates.size) $('calendarToggle').focus();
        } catch {
            if (id===requestId) $('bookingMessage').textContent = L('دریافت سانس‌ها ممکن نشد.','Could not load showtimes.');
        }
    }

    const kinds = {normal:L('معمولی','Regular'), vip:'VIP', special:L('ویژه','Special'), wheelchair:L('ویلچر','Wheelchair')};
    const states = {taken:L('رزرو شده','Taken'), disabled:L('خارج از سرویس','Unavailable'), selected:L('انتخاب شما','Selected')};

    function sync() {
        const list = [...selected.values()].sort((a,b)=>a.row-b.row || a.seat-b.seat);
        form.elements.seats_json.value = JSON.stringify(list.map(({row,seat})=>({row,seat})));
        $('confirmBtn').disabled = !list.length;
        $('seatSelectionInfo').textContent = list.length
            ? `${list.map(label).join(' · ')} — ${money(list.reduce((sum,s)=>sum+s.price,0))}`
            : L('صندلی دلخواهتان را روی نقشه انتخاب کنید.','Select your seats on the map.');
        for (const s of seats) {
            const chosen = selected.has(key(s));
            s.button.classList.toggle('seat-selected',chosen);
            s.button.classList.toggle('seat-free',s.status==='free' && !chosen);
            s.button.setAttribute('aria-pressed',String(chosen));
        }
    }

    function draw(data) {
        const container = $('seatMapContainer');
        const wrapper = element('div',null,'seat-map-wrap');
        const screen = element('div',L('پردهٔ نمایش','Screen'),'seat-screen');
        screen.append(element('span',null,'seat-screen-arc'));
        const body = element('div',null,'seat-map-body');
        const rows = element('div',null,'seat-rows');
        let row, last;
        const old = new Set(selected.keys());
        selected.clear();
        seats = data;
        for (const s of seats) {
            if (s.row!==last) {
                row = element('div',null,'seat-row');
                row.append(element('span',number(s.row),'seat-row-label'));
                rows.append(row);
                last = s.row;
            }
            s.kind = (s.type || 'Normal').toLowerCase();
            const b = button(number(s.seat),()=>{
                $('seatWarning').textContent = '';
                if (selected.has(key(s))) selected.delete(key(s));
                else if (selected.size<maximum) selected.set(key(s),s);
                else $('seatWarning').textContent = L(`حداکثر ${number(maximum)} صندلی مجاز است.`,`Limit: ${maximum} seats.`);
                sync();
            });
            b.disabled = s.status!=='free';
            b.className = 'seat ' + (Object.hasOwn(kinds,s.kind)?s.kind:'') +
                (s.aisle?' aisle':'') + (b.disabled?' seat-taken':' seat-free') + (s.status==='disabled'?' off':'');
            b.title = `${label(s)} · ${kinds[s.kind] || ''} · ${states[s.status] || money(s.price)}`;
            b.setAttribute('aria-label',b.title);
            s.button = b;
            row.append(b);
            if (!b.disabled && old.has(key(s))) selected.set(key(s),s);
        }
        const legend = element('ul',null,'seat-legend');
        legend.setAttribute('aria-label',L('راهنمای رنگ صندلی‌ها','Seat legend'));
        for (const [kind,title] of Object.entries({...kinds,...states})) {
            if (kind==='disabled' && !data.some(s=>s.status==='disabled')) continue;
            const item = element('li');
            item.append(element('span',null,`legend-swatch legend-swatch-${kind}`),title);
            legend.append(item);
        }
        body.append(rows);
        wrapper.append(screen,body,legend);
        container.replaceChildren(wrapper);
        if (body.scrollWidth>body.clientWidth) {
            screen.prepend(element('small',L('برای دیدن همهٔ صندلی‌ها، نقشه را به طرفین بکشید.','Scroll sideways to see every seat.')));
        }
        if (old.size!==selected.size) $('seatWarning').textContent=L('بعضی صندلی‌ها دیگر آزاد نیستند. انتخابتان را بررسی کنید.','Some seats became unavailable. Review your selection.');
        sync();
    }

    async function loadSeats(refresh=false) {
        const id=++requestId;
        const s=active;
        if (!refresh) $('bookingMessage').textContent=L('دریافت نقشهٔ سالن…','Loading seats…');
        try {
            const data=await get(`/get_seats/${s.cinema_id}/${s.hall_number}/${s.show_date}/${s.start_time}`);
            if (id!==requestId) return;
            if (!data.length) {
                resetMap();
                $('bookingMessage').textContent=L('صندلی‌ای برای این سانس پیدا نشد.','No seats found for this show.');
                return;
            }
            $('bookingMessage').textContent='';
            $('seatStage').hidden=false;
            if (!refresh || data.length!==seats.length || data.some((v,i)=>Object.keys(v).some(k=>v[k]!==seats[i][k]))) draw(data);
        } catch {
            if (id!==requestId) return;
            if (!refresh) active=null;
            $('bookingMessage').textContent=L('دریافت نقشه ممکن نشد. دوباره تلاش کنید.','Cannot load seats. Please retry.');
        }
    }

    function showZone(open) {
        $('zone').hidden=!open;
        $('pickTogether').setAttribute('aria-expanded',String(open));
    }
    function together(kind) {
        const count=Number($('adjacent').value);
        const warning=$('seatWarning');
        if (!Number.isInteger(count) || count<1 || count>maximum) {
            warning.textContent=L(`تعداد باید بین ۱ تا ${number(maximum)} باشد.`,`Choose between 1 and ${maximum} seats.`);
            return;
        }
        let run=[];
        for (const s of seats) {
            const prev=run.at(-1);
            if (prev && (prev.row!==s.row || prev.seat+1!==s.seat || prev.aisle)) run=[];
            if (s.kind!==kind || s.status!=='free') {run=[];continue;}
            run.push(s);
            if (run.length===count) {
                selected.clear();
                run.forEach(v=>selected.set(key(v),v));
                warning.textContent='';
                showZone(false);
                sync();
                run[0].button.focus();
                return;
            }
        }
        warning.textContent=L(`در بخش ${kinds[kind]}، ${number(count)} صندلی آزاد کنار هم پیدا نشد. تعداد یا بخش را تغییر دهید.`,
            `No group of ${count} adjacent ${kinds[kind]} seats. Try fewer seats or another section.`);
        warning.scrollIntoView({block:'nearest'});
    }
    $('adjacent').addEventListener('input',()=>{showZone(false);$('seatWarning').textContent='';});
    $('pickTogether').onclick=()=>{
        $('seatWarning').textContent='';
        showZone(true);
        $('zone').querySelector('button').focus();
        $('zone').scrollIntoView({block:'nearest'});
    };
    document.querySelectorAll('[data-zone]').forEach(b=>b.onclick=()=>together(b.dataset.zone));
    $('calendarToggle').onclick=()=>calendar($('calendar').hidden);
    $('prevMonth').onclick=()=>{monthIndex--;renderMonth();};
    $('nextMonth').onclick=()=>{monthIndex++;renderMonth();};
    $('cancelBooking').onclick=$('dismiss').onclick=()=>modal.close();
    modal.addEventListener('close',resetMap);
    modal.addEventListener('click',e=>{
        const box=modal.getBoundingClientRect();
        if (e.target===modal && (e.clientX<box.left || e.clientX>box.right || e.clientY<box.top || e.clientY>box.bottom)) modal.close();
    });
    form.addEventListener('submit',e=>{if (!active || !selected.size) e.preventDefault();});
    const pref=new URLSearchParams(location.search);
    document.querySelectorAll('[data-film-id]').forEach(card=>{
        card.onclick=()=>open(card);
        if (pref.get('book')===card.dataset.filmId) open(card,pref);
    });
    setInterval(()=>{if (!document.hidden && modal.open && active && seats.length) loadSeats(true);},12000);
})();
