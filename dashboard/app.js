(async function () {
    const titleEl = document.getElementById('dashboard-title');
    const wordmarkMark = document.getElementById('wordmark-mark');
    const updatedEl = document.getElementById('last-updated');
    const journalDate = document.getElementById('journal-date');
    const emptyState = document.getElementById('empty-state');
    const fallbackBanner = document.getElementById('fallback-banner');
    const dailyInsightSection = document.getElementById('daily-insight-section');
    const dailyInsightText = document.getElementById('daily-insight-text');
    const domainSection = document.getElementById('domain-summaries');
    const domainList = document.getElementById('domain-list');
    const domainsLink = document.getElementById('domains-link');
    const activeTagsSection = document.getElementById('active-tags-section');
    const activeTagsList = document.getElementById('active-tags-list');
    const recentNotesSection = document.getElementById('recent-notes-section');
    const recentNotesList = document.getElementById('recent-notes-list');

    const domains = ['work', 'life', 'growth', 'wellbeing', 'identity'];
    const domainLabels = {
        work: '工作',
        life: '生活',
        growth: '成长',
        wellbeing: '身心',
        identity: '自我',
    };

    async function fetchJson(path, options) {
        const res = await fetch(path + '?t=' + Date.now(), options);
        if (!res.ok) {
            const error = new Error(`${path} ${res.status}`);
            error.status = res.status;
            throw error;
        }
        return res.json();
    }

    function formatDateTime(isoString) {
        if (!isoString) return '未知';
        const date = new Date(isoString);
        if (isNaN(date.getTime())) return isoString;
        return date.toLocaleString('zh-CN', {
            year: 'numeric',
            month: '2-digit',
            day: '2-digit',
            hour: '2-digit',
            minute: '2-digit',
        });
    }

    function showUpdateTime(isoString) {
        if (!isoString) {
            updatedEl.textContent = '';
            return;
        }
        const date = new Date(isoString);
        if (Number.isNaN(date.getTime())) {
            updatedEl.textContent = '数据更新于 ' + isoString;
            return;
        }
        journalDate.dateTime = date.toISOString();
        journalDate.textContent = date.toLocaleDateString('zh-CN', {
            year: 'numeric', month: 'long', day: 'numeric', weekday: 'short',
        });
        journalDate.hidden = false;
        updatedEl.textContent = '更新于 ' + date.toLocaleTimeString('zh-CN', {hour: '2-digit', minute: '2-digit'});
    }

    function showTitle(title) {
        titleEl.textContent = title;
        wordmarkMark.hidden = title !== 'Mindraft';
    }

    function formatNoteTitle(note) {
        const title = note.title || note.filename || '未命名笔记';
        if (!/^[a-z0-9]+(?:-[a-z0-9]+)+$/.test(title) || !/[a-z]/.test(title)) return title;
        return title.split('-').map(word => word[0].toUpperCase() + word.slice(1)).join(' ');
    }

    import('./note-browser.mjs')
        .then(({showNoteBrowser}) => showNoteBrowser({domains, domainLabels, formatNoteTitle, fetchJson}))
        .catch(error => {
            document.getElementById('note-browser-status').textContent = '分类笔记暂时无法加载。';
            console.warn('Mindraft note browser is unavailable', error);
        });

    let runtimeTitle;
    fetchJson('runtime-config.json', {signal: AbortSignal.timeout(5000)})
        .then(runtime => {
            if (typeof runtime?.dashboard_title === 'string' && runtime.dashboard_title) {
                runtimeTitle = runtime.dashboard_title;
                showTitle(runtimeTitle);
            }
            const world = runtime?.pixel_world;
            if (world?.enabled === true && world.renderer === 'pixel_world') {
                return import('./world/dashboard.mjs').then(({showWorld}) => showWorld(world.fixture));
            }
        })
        .catch(error => console.warn('Mindraft runtime configuration or world is unavailable', error));

    try {
        const config = await fetchJson('data/config.json');
        showTitle(runtimeTitle || config.dashboard_title || 'Mindraft');

        let summaries, stats, recentNotes;
        try {
            summaries = await fetchJson(config.data_files?.summaries || 'data/summaries.json');
        } catch (e) {
            summaries = null;
        }
        try {
            stats = await fetchJson(config.data_files?.stats || 'data/stats.json');
        } catch (e) {
            stats = null;
        }
        try {
            recentNotes = await fetchJson(config.data_files?.recent_notes || 'data/recent_notes.json');
        } catch (e) {
            recentNotes = null;
        }

        const [profile, roadmap] = await Promise.all([
            fetchJson(config.data_files?.profile || 'data/profile.json').catch(() => null),
            fetchJson(config.data_files?.roadmap || 'data/roadmap.json').catch(() => null),
        ]);
        if (profile?.mbti_description) {
            document.getElementById('profile-text').textContent = profile.mbti_description;
        }
        if (roadmap?.nodes?.length) {
            document.getElementById('roadmap-empty').hidden = true;
            const list = document.getElementById('roadmap-list');
            for (const node of roadmap.nodes) {
                const li = document.createElement('li');
                const heading = document.createElement('h4');
                heading.textContent = `${node.iso_week} · ${node.trigger === 'weekly' ? '周快照' : '记忆压缩'}`;
                const count = document.createElement('p');
                count.className = 'note-meta';
                count.textContent = `截至此时累计 ${node.note_count_at_time} 篇笔记`;
                const description = document.createElement('p');
                description.textContent = node.description;
                li.title = `${formatDateTime(node.archived_at)} · ${(node.tags || []).join(' / ')}`;
                li.append(heading, count, description);
                list.appendChild(li);
            }
        }

        const hasData = summaries || stats || (recentNotes && recentNotes.notes && recentNotes.notes.length > 0);

        if (!hasData) {
            emptyState.hidden = false;
            updatedEl.textContent = '';
            return;
        }

        showUpdateTime(summaries?.generated_at || stats?.generated_at);

        if (summaries) {
            if (summaries.fallback) {
                fallbackBanner.hidden = false;
            }
            if (summaries.daily_insight) {
                dailyInsightText.textContent = summaries.daily_insight;
                dailyInsightSection.hidden = false;
            }

            if (summaries.domain_summaries) {
                for (const domain of domains) {
                    const text = summaries.domain_summaries[domain];
                    if (!text) continue;
                    const row = document.createElement('div');
                    row.className = 'observation';
                    const label = document.createElement('dt');
                    label.textContent = domainLabels[domain];
                    const summary = document.createElement('dd');
                    summary.textContent = text;
                    row.append(label, summary);
                    domainList.appendChild(row);
                }
                const hasObservations = domainList.childElementCount > 0;
                domainSection.hidden = !hasObservations;
                domainsLink.hidden = !hasObservations;
            }
        }

        for (const [tag, info] of Object.entries(summaries?.tag_candidates || {})) {
            if (info?.status !== 'active') continue;
            const li = document.createElement('li');
            const count = document.createElement('span');
            count.className = 'tag-count';
            count.textContent = `${info.count} 篇`;
            li.append(tag, count);
            activeTagsList.appendChild(li);
        }
        activeTagsSection.hidden = activeTagsList.childElementCount === 0;

        if (recentNotes && recentNotes.notes && recentNotes.notes.length > 0) {
            for (const note of recentNotes.notes) {
                const li = document.createElement('li');
                const a = document.createElement('a');
                a.href = note.path || '#';
                a.textContent = formatNoteTitle(note);
                a.target = '_blank';
                a.rel = 'noopener';
                const meta = document.createElement('div');
                meta.className = 'note-meta';
                const category = Object.hasOwn(domainLabels, note.category) ? domainLabels[note.category] : note.category;
                meta.textContent = `${category || '–'} · ${formatDateTime(note.processed_at)}`;
                li.appendChild(a);
                li.appendChild(meta);
                recentNotesList.appendChild(li);
            }
            recentNotesSection.hidden = false;
        }
    } catch (err) {
        if (err.status !== 404) console.error(err);
        emptyState.hidden = false;
        showTitle(runtimeTitle || 'Mindraft');
        updatedEl.textContent = err.status === 404 ? '' : '无法加载分析数据。';
    }
})();
