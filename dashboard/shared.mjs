export const domainLabels = {
    work: '工作',
    life: '生活',
    growth: '成长',
    wellbeing: '身心',
    identity: '自我',
};

export const domains = Object.keys(domainLabels);

export async function fetchJson(path, options) {
    const response = await fetch(path + '?t=' + Date.now(), options);
    if (!response.ok) {
        const error = new Error(`${path} ${response.status}`);
        error.status = response.status;
        throw error;
    }
    return response.json();
}

export function formatNoteTitle(note) {
    const title = note.title || note.filename || '未命名笔记';
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)+$/.test(title) || !/[a-z]/.test(title)) return title;
    return title.split('-').map(word => word[0].toUpperCase() + word.slice(1)).join(' ');
}

export function showDashboardTitle(title) {
    document.getElementById('dashboard-title').textContent = title;
    document.getElementById('wordmark-mark').hidden = title !== 'Mindraft';
}
