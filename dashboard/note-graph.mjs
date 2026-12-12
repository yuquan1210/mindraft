const connections = Array.from(document.querySelectorAll('.relationship-select'), button => ({
    button,
    reason: document.getElementById(button.getAttribute('aria-controls')),
}));

function selectConnection(selected) {
    for (const { button, reason } of connections) {
        const active = button === selected;
        button.setAttribute('aria-pressed', String(active));
        reason.hidden = !active;
    }
}

for (const { button } of connections) {
    button.addEventListener('click', () => selectConnection(button));
    button.hidden = false;
}
if (connections.length) selectConnection(connections[0].button);
