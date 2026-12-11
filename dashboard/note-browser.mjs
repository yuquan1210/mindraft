import {domainLabels, domains, fetchJson, formatNoteTitle, showDashboardTitle} from './shared.mjs';

const PAGE_SIZE = 12;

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

function makeNoteRow(note) {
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
    openNote.href = note.href;
    openNote.target = '_blank';
    openNote.rel = 'noopener';
    openNote.textContent = note.sectionUrl ? '打开分类段落' : '打开生成笔记';
    details.append(heading, content, openNote);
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

async function showNoteBrowser() {
    const status = document.getElementById('note-browser-status');
    const data = await fetchJson('/note-catalog.json', {signal: AbortSignal.timeout(15_000)});
    const notes = data.notes
        .filter(note => domains.includes(note?.category))
        .map(note => {
            const sectionId = note.section_id;
            const sectionUrl = typeof sectionId === 'string' && /^section-[0-9a-f]{32}-[1-5]$/.test(sectionId)
                ? `/note-sections/${sectionId}` : null;
            return {...note, sectionUrl, href: sectionUrl ? `${sectionUrl}#${sectionId}` : generatedNoteHref(note.path)};
        })
        .filter(note => note.href);
    if (!notes.length) {
        status.textContent = '还没有可浏览的生成笔记。';
        return;
    }

    const domainSelect = document.getElementById('note-domain');
    const subSelect = document.getElementById('note-subcategory');
    const list = document.getElementById('note-browser-list');
    const more = document.getElementById('note-browser-more');
    let matching = [];

    function showMore() {
        const start = list.children.length;
        for (const note of matching.slice(start, start + PAGE_SIZE)) {
            list.append(makeNoteRow(note));
        }
        const shown = list.children.length;
        more.hidden = shown >= matching.length;
        if (!matching.length) {
            status.textContent = '此分类下没有生成笔记。';
        } else if (more.hidden) {
            status.textContent = `${matching.length} 条笔记`;
        } else {
            status.textContent = `已显示 ${shown} 条，共 ${matching.length} 条`;
        }
    }

    function applyFilters() {
        matching = notes.filter(note => (!domainSelect.value || domainSelect.value === note.category)
            && (!subSelect.value || subSelect.value === note.subcategory));
        list.replaceChildren();
        showMore();
    }

    function updateSubcategories() {
        const available = notes.filter(note => !domainSelect.value || domainSelect.value === note.category);
        const categories = [...new Set(available.map(note => note.subcategory).filter(Boolean))].sort();
        setOptions(subSelect, '全部子类', categories.map(name => [name, name]));
        subSelect.disabled = categories.length === 0;
        applyFilters();
    }

    setOptions(domainSelect, '全部领域', domains.map(domain => [domain, domainLabels[domain]]));
    domainSelect.addEventListener('change', updateSubcategories);
    subSelect.addEventListener('change', applyFilters);
    more.addEventListener('click', () => {
        const firstNew = list.children.length;
        showMore();
        list.children[firstNew]?.querySelector('summary')?.focus();
    });
    updateSubcategories();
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
