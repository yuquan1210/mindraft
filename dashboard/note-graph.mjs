import { createGraphCanvas } from './graph-canvas.mjs';
import { domainLabels, fetchJson, formatNoteTitle, showDashboardTitle } from './shared.mjs';

const status = document.getElementById('graph-status');
const workspace = document.querySelector('.graph-workspace');
const picker = document.getElementById('graph-note-select');
const details = document.getElementById('graph-detail');
const query = new URLSearchParams(location.search);

function text(tag, value, className) {
    const element = document.createElement(tag);
    element.textContent = value;
    if (className) element.className = className;
    return element;
}

function noteLink(section) {
    const link = text('a', formatNoteTitle(section));
    const url = new URL(section.href, location.href);
    if (url.pathname.startsWith('/note-sections/')) {
        for (const key of ['domain', 'subcategory', 'page']) {
            if (query.has(key)) url.searchParams.set(key, query.get(key));
        }
    }
    link.href = url.pathname + url.search + url.hash;
    return link;
}

function showNote(node, adjacency, nodeById, select) {
    details.append(text('h2', node.title));
    const groups = new Set(node.sections.map(section => domainLabels[section.category] || section.category));
    const metadata = [node.date === node.title ? '' : node.date, ...groups].filter(Boolean);
    if (metadata.length) details.append(text('p', metadata.join(' · '), 'note-meta'));
    if (!node.sections.length) {
        details.append(text('p', '这篇笔记尚无分析摘要。', 'graph-hint'));
        return;
    }

    const summaries = document.createElement('ul');
    summaries.className = 'graph-detail-list';
    for (const section of node.sections) {
        const row = document.createElement('li');
        row.append(noteLink(section));
        if (section.subcategory) row.append(text('span', section.subcategory, 'note-meta graph-subcategory'));
        if (section.summary) row.append(text('p', section.summary));
        summaries.append(row);
    }
    details.append(summaries);

    const edges = adjacency.get(node.id);
    if (edges.length) {
        details.append(text('h3', '关联笔记', 'graph-related-heading'));
        const list = document.createElement('ul');
        list.className = 'graph-related';
        const neighbors = edges.map(edge => ({ edge, note: nodeById.get(edge.source === node.id ? edge.target : edge.source) }));
        neighbors.sort((a, b) => a.note.title.localeCompare(b.note.title));
        for (const { edge, note } of neighbors) {
            const row = document.createElement('li');
            const button = text('button', note.title);
            button.type = 'button';
            button.addEventListener('click', () => {
                select({ kind: 'edge', value: edge });
                details.querySelector('h2')?.focus({ preventScroll: true });
            });
            row.append(button);
            list.append(row);
        }
        details.append(list);
    }
}

function showEdge(edge, nodeById) {
    const heading = text('h2', '关联理由');
    heading.tabIndex = -1;
    details.append(heading, text('p', `${nodeById.get(edge.source).title} 与 ${nodeById.get(edge.target).title}`, 'note-meta'));
    const reasons = document.createElement('ul');
    reasons.className = 'graph-detail-list';
    for (const record of edge.reasons) {
        const row = document.createElement('li');
        row.append(noteLink(record.sections[0]), document.createTextNode(' ↔ '), noteLink(record.sections[1]),
                   text('p', record.reason));
        reasons.append(row);
    }
    details.append(reasons);
}

function start({ nodes, edges }) {
    if (!nodes.length) {
        status.textContent = '暂无可显示的笔记。';
        return;
    }
    status.textContent = `${nodes.length} 篇笔记 · ${edges.length} 条已核验关联`;
    workspace.hidden = false;
    const nodeById = new Map(nodes.map(node => [node.id, node]));
    picker.append(new Option('选择笔记', ''));
    const ordered = [...nodes].sort((a, b) => (b.date || '').localeCompare(a.date || '') || a.title.localeCompare(b.title));
    for (const node of ordered) picker.append(new Option(node.title, node.id));

    let pinned;
    let hovered;
    let rendered;
    const graph = createGraphCanvas(document.getElementById('graph-canvas'), { nodes, edges }, {
        hover(item) { hovered = item; update(); },
        select: pin,
    });

    function update() {
        const shown = hovered || pinned || null;
        if (rendered?.value === shown?.value && rendered !== undefined) return;
        rendered = shown;
        graph.setActive(shown);
        details.replaceChildren();
        if (shown?.kind === 'node') showNote(shown.value, graph.adjacency, nodeById, pin);
        else if (shown?.kind === 'edge') showEdge(shown.value, nodeById);
        else details.append(text('p', '悬停可预览笔记，点击节点可固定详情。', 'graph-hint'));
        details.scrollTop = 0;
    }

    function pin(item) {
        hovered = null;
        pinned = item;
        picker.value = item?.kind === 'node' ? item.value.id : '';
        update();
    }

    function openNode(id) {
        const node = nodeById.get(id);
        pin(node ? { kind: 'node', value: node } : null);
        if (node) graph.locate(id);
    }

    picker.addEventListener('change', () => openNode(picker.value));
    document.querySelector('[data-zoom="in"]').addEventListener('click', () => graph.zoom(1.3));
    document.querySelector('[data-zoom="out"]').addEventListener('click', () => graph.zoom(1 / 1.3));
    document.querySelector('[data-zoom="fit"]').addEventListener('click', graph.fit);
    openNode(query.get('note'));
}

status.textContent = '正在加载笔记关系…';
fetchJson('runtime-config.json').then(config => {
    if (config.dashboard_title) showDashboardTitle(config.dashboard_title);
}).catch(() => {});
fetchJson('note-graph.json').then(start).catch(() => {
    workspace.hidden = true;
    status.textContent = '无法加载笔记关系图，请刷新页面重试。';
});
