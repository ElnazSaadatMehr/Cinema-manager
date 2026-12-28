const timer = document.getElementById('timer');
if (timer) {
    const expires = Date.now() + Number(timer.dataset.seconds) * 1000;
    const digits = new Intl.NumberFormat(document.documentElement.lang, {
        minimumIntegerDigits: 2, useGrouping: false
    });
    function tick() {
        const left = Math.ceil((expires - Date.now()) / 1000);
        if (left < 0) {
            location.reload();
            return;
        }
        const parts = [Math.floor(left / 60) % 60, left % 60];
        if (left >= 3600) parts.unshift(Math.floor(left / 3600));
        timer.textContent = parts.map(n => digits.format(n)).join(':');
        timer.parentElement.classList.toggle('urgent', left <= 60);
        setTimeout(tick, 1000);
    }
    tick();
}

document.querySelectorAll('.copy-code').forEach(button => {
    button.addEventListener('click', async () => {
        const code = button.parentElement.querySelector('bdi');
        try {
            await navigator.clipboard.writeText(code.textContent);
            button.classList.add('copied');
            setTimeout(() => button.classList.remove('copied'), 1800);
        } catch {
            window.getSelection().selectAllChildren(code);
        }
    });
});
