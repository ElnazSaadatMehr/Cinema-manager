(() => {
    const form = document.getElementById('hallSize');
    const {rows, seats, lengths} = form.elements;
    const map = document.getElementById('hallMap');
    const count = document.getElementById('layoutCount');
    const editor = document.getElementById('seatEditor');
    const saved = new Map([...map.querySelectorAll('button')].map(b => [`${b.dataset.row}:${b.dataset.seat}`, b]));
    const fa = document.documentElement.lang === 'fa';
    const number = new Intl.NumberFormat(fa ? 'fa' : 'en').format;
    const valid = n => Number.isInteger(n) && n >= 1 && n <= 60;
    const original = [rows.value, seats.value, lengths.value].join('|');
    function preview() {
        const dirty = !editor || original !== [rows.value, seats.value, lengths.value].join('|');
        if (editor) editor.hidden = dirty;
        const custom = lengths.value.trim().replace(/[۰-۹]/g, d => '۰۱۲۳۴۵۶۷۸۹'.indexOf(d))
            .replace(/[٠-٩]/g, d => '٠١٢٣٤٥٦٧٨٩'.indexOf(d));
        seats.readOnly = !!custom;
        const r = Number(rows.value);
        const sizes = custom ? custom.split(/[,،]/).map(s => /^\d+$/.test(s.trim()) ? Number(s) : NaN)
                             : Array(valid(r) ? r : 0).fill(Number(seats.value));
        const ok = valid(r) && sizes.length === r && sizes.every(valid);
        form.querySelector('button').disabled = !ok;
        map.hidden = !ok;
        if (!ok) {
            count.textContent = fa ? 'برای هر ردیف یک تعداد از ۱ تا ۶۰ وارد کنید. تعداد ردیف‌ها هم باید بین ۱ تا ۶۰ باشد.' : 'Enter 1–60 rows with one size (1–60) per row.';
            return;
        }
        const total = sizes.reduce((a,b) => a+b, 0);
        const removed = [...saved.values()].filter(b => !(Number(b.dataset.seat) <= sizes[b.dataset.row-1])).length;
        count.textContent = (fa ? `ظرفیت: ${number(total)} صندلی` : `Capacity: ${number(total)} seats`) +
            (dirty ? (fa ? ' · پیش‌نمایش، هنوز ذخیره نشده' : ' · Unsaved preview') : '') +
            (removed ? (fa ? ` · حذف ${number(removed)} صندلی` : ` · Removing ${number(removed)} seats`) : '');
        const fragment = document.createDocumentFragment();
        sizes.forEach((size,i) => {
            const line = document.createElement('div');
            line.className = 'seat-row';
            const label = document.createElement('span');
            label.className = 'seat-row-label';
            label.textContent = number(i+1);
            line.append(label);
            for (let j=1; j<=size; j++) {
                const seat = saved.get(`${i+1}:${j}`) || document.createElement('span');
                if (!seat.className) {
                    seat.className = 'seat seat-free';
                    seat.textContent = number(j);
                } else seat.disabled = dirty;
                line.append(seat);
            }
            fragment.append(line);
        });
        map.replaceChildren(fragment);
    }
    form.addEventListener('input', preview);
    preview();
    map.addEventListener('click', event => {
        const b = event.target.closest('button');
        if (!b || !editor) return;
        map.querySelector('[aria-pressed=true]')?.removeAttribute('aria-pressed');
        b.setAttribute('aria-pressed','true');
        const fields = editor.elements;
        fields.row.value = b.dataset.row;
        fields.number.value = b.dataset.seat;
        fields.kind.value = b.dataset.kind;
        fields.extra.value = b.dataset.extra;
        fields.enabled.checked = !b.classList.contains('off');
        fields.aisle.checked = b.classList.contains('aisle');
        editor.scrollIntoView({block:'nearest'});
    });
})();
