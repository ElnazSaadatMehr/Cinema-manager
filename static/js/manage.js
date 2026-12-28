(() => {
    const dialog = document.querySelector('.manage-dialog');
    if (!dialog.showModal) return;
    const content = dialog.querySelector('.dialog-content');
    const title = dialog.querySelector('h2');
    const icons = {
        charts:'M3 3v18h18M7 16v-5m6 5V5m6 11V8',
        movie:'M3 4h18v16H3z M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4M7 12h10',
        cinema:'M3 21h18M5 21V4h14v17M9 8h1m4 0h1m-6 4h1m4 0h1m-5 9v-5h4v5',
        role:'M13 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M2 21a7 6 0 0 1 14 0M19 8v6m-3-3h6',
        coupon:'M2 5h20v5a2 2 0 0 0 0 4v5H2v-5a2 2 0 0 0 0-4z M9 15l6-6M9 9h.1M15 15h.1',
        review:'M4 4h16v13H9l-5 4zM8 9h8m-8 4h5',
        logs:'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l4 2',
        halls:'M6 12V6q0-3 3-3h6q3 0 3 3v6M3 12h3v3h12v-3h3v7H3zM6 19v2m12-2v2',
        show:'M3 5h18v16H3zM7 3v4M17 3v4M3 10h18M9 15h6m-3-3v6',
        occupancy:'M21 12a9 9 0 1 1-9-9v9zM16 3a9 9 0 0 1 5 5h-5z'
    };
    const tools = new Map();
    for (const section of document.querySelectorAll('.manage-tools > details')) {
        const button = document.createElement('button');
        button.type = 'button';
        button.setAttribute('aria-haspopup','dialog');
        button.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[section.id]}"/></svg>
            <span><strong></strong><small></small></span>`;
        const summary = section.querySelector('summary');
        button.querySelector('strong').textContent = summary.textContent;
        button.querySelector('small').textContent = section.dataset.hint;
        section.replaceWith(button);
        summary.hidden = true;
        section.open = true;
        tools.set(section.id, {section, button});
        button.onclick = () => openTool(section.id);
    }

    function openTool(id) {
        const {section, button} = tools.get(id);
        title.textContent = button.querySelector('strong').textContent;
        dialog.dataset.tool = id;
        content.replaceChildren(section);
        if (location.hash === '#' + id) {
            section.prepend(...document.querySelectorAll('body > .container > .alert'));
        }
        dialog.showModal();
        content.scrollTop = 0;
    }
    dialog.querySelector('.dismiss').onclick = () => dialog.close();
    dialog.addEventListener('click', event => {
        if (event.target === dialog) dialog.close();
    });
    dialog.addEventListener('close', () => {
        content.querySelectorAll('details > .alert').forEach(alert => alert.remove());
        tools.get(dialog.dataset.tool).button.focus({preventScroll:true});
        if (tools.has(location.hash.slice(1))) history.replaceState(null,'',location.pathname);
    });
    const initial = location.hash.slice(1);
    if (tools.has(initial)) openTool(initial);
})();
