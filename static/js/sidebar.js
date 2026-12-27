(() => {
    const sidebar = document.getElementById('sidebar');
    const drawer = document.getElementById('menuDrawer');
    const toggle = document.getElementById('collapseMenu');
    const mobile = matchMedia('(max-width: 960px)');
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
