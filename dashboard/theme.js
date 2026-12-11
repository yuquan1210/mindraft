(() => {
    const root = document.documentElement;
    const systemTheme = window.matchMedia('(prefers-color-scheme: dark)');
    const storageKey = 'mindraft-theme';
    let button;
    let preference;

    function applyTheme(value) {
        preference = value === 'light' || value === 'dark' ? value : null;
        if (preference) {
            root.dataset.theme = preference;
        } else {
            delete root.dataset.theme;
        }
        if (button) {
            const dark = effectiveTheme() === 'dark';
            const action = dark ? '切换到浅色' : '切换到深色';
            button.dataset.icon = dark ? 'sun' : 'moon';
            button.setAttribute('aria-label', action);
            button.title = action;
        }
    }

    function effectiveTheme() {
        return preference ?? (systemTheme.matches ? 'dark' : 'light');
    }

    function restoreTheme() {
        try {
            applyTheme(window.localStorage.getItem(storageKey));
        } catch {
            applyTheme(preference);
        }
    }

    restoreTheme();
    window.addEventListener('pageshow', event => {
        if (event.persisted) restoreTheme();
    });
    window.addEventListener('storage', event => {
        if (event.key === storageKey || event.key === null) restoreTheme();
    });
    systemTheme.addEventListener('change', () => applyTheme(preference));

    document.addEventListener('DOMContentLoaded', () => {
        button = document.querySelector('[data-theme-toggle]');
        if (!button) return;
        applyTheme(preference);
        button.hidden = false;
        button.addEventListener('click', () => {
            applyTheme(effectiveTheme() === 'dark' ? 'light' : 'dark');
            try {
                window.localStorage.setItem(storageKey, preference);
            } catch {
                // The current page can still change theme when storage is blocked.
            }
        });
    });
})();
