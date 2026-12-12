import {domainLabels, domains, fetchJson, formatNoteTitle, showDashboardTitle} from './shared.mjs';

const PAGE_SIZE = 50;

function generatedNoteHref(path) {
    if (typeof path !== 'string' || !path.endsWith('.md')) return null;
    const parts = path.split('/');
    if (parts[0] !== 'ai_notes' || parts.slice(1).some(part => !part || part === '.' || part === '..')) return null;
    return '/' + parts.map(encodeURIComponent).join('/');
}

function setOptions(select, allLabel, values) {
    select.replaceChildren(new Option(allLabel, ''));
    for (const [value, label] of values) {
        select.append(new Option(label, value));
    }
}

function makeNoteRow(note, search) {
    const row = document.createElement('li');
    const details = document.createElement('details');
    const heading = document.createElement('summary');
    const title = document.createElement('strong');
    title.textContent = formatNoteTitle(note);
    const meta = document.createElement('span');
    meta.className = 'note-meta';
    const category = [domainLabels[note.category], note.subcategory].filter(Boolean).join(' / ');
    meta.append(category);
    if (note.journal_date) {
        const time = document.createElement('time');
        time.dateTime = time.textContent = note.journal_date;
        meta.append(' · ', time);
    }
    heading.append(title, meta);
    if (note.summary) {
        const excerpt = document.createElement('span');
        excerpt.className = 'note-browser-excerpt';
        excerpt.textContent = note.summary;
        heading.append(excerpt);
    }

    const content = document.createElement('p');
    content.className = 'note-browser-body';
    const openNote = document.createElement('a');
    openNote.className = 'icon-button';
    openNote.dataset.icon = note.sectionUrl ? 'forward' : 'file';
    const label = note.sectionUrl ? '打开分类段落' : '打开生成笔记';
    openNote.setAttribute('aria-label', label);
    openNote.title = label;
    openNote.href = note.sectionUrl ? `${note.sectionUrl}${search}#${note.section_id}` : note.href;
    if (!note.sectionUrl) {
        openNote.target = '_blank';
        openNote.rel = 'noopener';
    }
    const actions = document.createElement('div');
    actions.className = 'note-row-actions';
    actions.append(openNote);
    details.append(heading, content, actions);
    row.append(details);

    let loading = false;
    let loaded = false;
    details.addEventListener('toggle', async () => {
        if (!details.open || loaded || loading) return;
        loading = true;
        content.textContent = '正在读取笔记…';
        try {
            const response = await fetch(note.sectionUrl ? `${note.sectionUrl}?body=1` : note.href,
                {signal: AbortSignal.timeout(10_000)});
            if (!response.ok) throw new Error('Generated note could not be read');
            const markdown = await response.text();
            const body = note.sectionUrl ? markdown
                : markdown.replace(/^---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$)(?:\r?\n)*/, '');
            content.textContent = body || '这篇笔记没有正文。';
            loaded = true;
        } catch {
            content.textContent = '无法读取正文。关闭并重新展开可重试。';
        } finally {
            loading = false;
        }
    });
    return row;
}

function makePager(nav) {
    const [previous, next] = [['previous', '上一页'], ['next', '下一页']].map(([icon, label]) => {
        const button = document.createElement('button');
        button.className = 'icon-button';
        button.type = 'button';
        button.dataset.icon = icon;
        button.setAttribute('aria-label', label);
        button.setAttribute('aria-controls', 'note-browser-list');
        button.title = label;
        return button;
    });
    const indicator = document.createElement('span');
    indicator.className = 'note-page-indicator';
    if (nav.id === 'note-page-top') indicator.setAttribute('aria-live', 'polite');
    nav.append(previous, indicator, next);
    return {nav, previous, next, indicator};
}

async function showNoteBrowser() {
    const status = document.getElementById('note-browser-status');
    const data = await fetchJson('/note-catalog.json', {signal: AbortSignal.timeout(15_000)});
    const notes = data.notes
        .filter(note => domains.includes(note?.category))
        .map(note => {
            const sectionId = note.section_id;
            const sectionUrl = typeof sectionId === 'string' && /^section-[0-9a-f]{32}-[1-9][0-9]*$/.test(sectionId)
                ? `/note-sections/${sectionId}` : null;
            return {...note, sectionUrl, href: sectionUrl || generatedNoteHref(note.path)};
        })
        .filter(note => note.href);
    if (!notes.length) {
        status.textContent = '还没有可浏览的生成笔记。';
        return;
    }

    const domainSelect = document.getElementById('note-domain');
    const subSelect = document.getElementById('note-subcategory');
    const list = document.getElementById('note-browser-list');
    const topPager = makePager(document.getElementById('note-page-top'));
    const bottomPager = makePager(document.getElementById('note-page-bottom'));
    let currentPage = 1;

    function render(requestedPage, historyMethod) {
        const matching = notes.filter(note => (!domainSelect.value || domainSelect.value === note.category)
            && (!subSelect.value || subSelect.value === note.subcategory));
        const totalPages = Math.ceil(matching.length / PAGE_SIZE);
        currentPage = Math.min(Math.max(1, requestedPage), totalPages || 1);

        const params = new URLSearchParams();
        if (domainSelect.value) params.set('domain', domainSelect.value);
        if (subSelect.value) params.set('subcategory', subSelect.value);
        if (currentPage > 1) params.set('page', String(currentPage));
        const search = params.size ? `?${params}` : '';
        if (search !== window.location.search) {
            window.history[historyMethod](null, '', `${window.location.pathname}${search}${window.location.hash}`);
        }

        const start = (currentPage - 1) * PAGE_SIZE;
        list.replaceChildren(...matching.slice(start, start + PAGE_SIZE).map(note => makeNoteRow(note, search)));
        status.textContent = matching.length ? `${matching.length} 条笔记` : '此分类下没有生成笔记。';
        for (const {nav, previous, next, indicator} of [topPager, bottomPager]) {
            indicator.textContent = `第 ${currentPage} / ${totalPages} 页`;
            previous.hidden = next.hidden = totalPages < 2;
            previous.disabled = currentPage <= 1;
            next.disabled = currentPage >= totalPages;
            nav.hidden = totalPages < (nav === topPager.nav ? 1 : 2);
        }
    }

    function updateSubcategories() {
        const available = notes.filter(note => !domainSelect.value || domainSelect.value === note.category);
        const categories = [...new Set(available.map(note => note.subcategory).filter(Boolean))].sort();
        setOptions(subSelect, '全部子类', categories.map(name => [name, name]));
        subSelect.disabled = categories.length === 0;
    }

    function restoreLocation() {
        const params = new URLSearchParams(window.location.search);
        const domain = params.get('domain');
        domainSelect.value = domains.includes(domain) ? domain : '';
        updateSubcategories();
        subSelect.value = params.get('subcategory') || '';
        if (subSelect.selectedIndex === -1) subSelect.value = '';
        const page = params.get('page');
        render(/^\d+$/.test(page) ? Number(page) : 1, 'replaceState');
    }

    function changePage(step) {
        render(currentPage + step, 'pushState');
        const preferred = step > 0 ? topPager.next : topPager.previous;
        const fallback = step > 0 ? topPager.previous : topPager.next;
        (preferred.disabled ? fallback : preferred).focus({preventScroll: true});
        window.scrollTo(0, 0);
    }

    setOptions(domainSelect, '全部领域', domains.map(domain => [domain, domainLabels[domain]]));
    domainSelect.addEventListener('change', () => {
        updateSubcategories();
        render(1, 'pushState');
    });
    subSelect.addEventListener('change', () => render(1, 'pushState'));
    for (const {previous, next} of [topPager, bottomPager]) {
        previous.addEventListener('click', () => changePage(-1));
        next.addEventListener('click', () => changePage(1));
    }
    window.addEventListener('popstate', restoreLocation);
    restoreLocation();
    document.getElementById('note-filters').hidden = false;
}

async function loadPageTitle() {
    const runtime = await fetchJson('runtime-config.json', {signal: AbortSignal.timeout(5000)}).catch(() => null);
    const config = runtime?.dashboard_title ? runtime : await fetchJson('data/config.json', {
        signal: AbortSignal.timeout(5000),
    }).catch(() => null);
    if (typeof config?.dashboard_title === 'string' && config.dashboard_title) {
        showDashboardTitle(config.dashboard_title);
        document.title = `分类笔记 · ${config.dashboard_title}`;
    }
}

loadPageTitle();
showNoteBrowser().catch(error => {
    document.getElementById('note-browser-status').textContent = '分类笔记暂时无法加载。';
    console.warn('Mindraft note browser is unavailable', error);
});
