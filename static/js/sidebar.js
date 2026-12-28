(() => {
    const sidebar = document.getElementById('sidebar');
    const drawer = document.getElementById('menuDrawer');
    const toggle = document.getElementById('collapseMenu');
    const mobile = matchMedia('(max-width: 960px)');
    const theme = document.getElementById('themeToggle');
    const root = document.documentElement;
    function updateThemeLabel() {
        const label = root.dataset.theme === 'light' ? theme.dataset.dark : theme.dataset.light;
        theme.querySelector('span').textContent = label;
        theme.title = label;
        theme.setAttribute('aria-label', label);
    }
    theme.onclick = () => {
        root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light';
        updateThemeLabel();
        try { localStorage.setItem('cinema.theme', root.dataset.theme); } catch {}
    };
    updateThemeLabel();
    let compact = false;
    try { compact = localStorage.getItem('cinema.compactMenu') === '1'; } catch {}

    function layout() {
        if (drawer.open) drawer.close();
        if (mobile.matches) drawer.append(sidebar);
        else drawer.after(sidebar);
        document.body.classList.toggle('compact-menu', compact && !mobile.matches);
        toggle.setAttribute('aria-expanded', String(!compact));
    }
    toggle.onclick = () => {
        compact = !compact;
        document.body.classList.toggle('compact-menu', compact);
        toggle.setAttribute('aria-expanded', String(!compact));
        try { localStorage.setItem('cinema.compactMenu', compact ? '1' : '0'); } catch {}
    };
    document.getElementById('openMenu').onclick = () => {
        drawer.showModal();
        document.getElementById('closeMenu').focus();
    };
    drawer.onclick = event => {
        if (event.target === drawer || event.target.closest('a, #closeMenu')) drawer.close();
    };
    mobile.addEventListener('change', layout);
    layout();
})();
