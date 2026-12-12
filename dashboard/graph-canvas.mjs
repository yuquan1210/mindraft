import { layoutNoteGraph } from './note-graph-layout.mjs';

const light = { node: '#526540', isolated: '#807a68', edge: '#8d9a7a', ink: '#3e4833', halo: '#d5dec4' };
const dark = { node: '#b5c69a', isolated: '#a39e8b', edge: '#7f8d70', ink: '#d9dfcc', halo: '#4a563e' };

export function createGraphCanvas(canvas, { nodes, edges }, { hover, select }) {
    const ctx = canvas.getContext('2d');
    const { positions, adjacency, width, height } = layoutNoteGraph(nodes, edges);
    const root = document.documentElement;
    const theme = matchMedia('(prefers-color-scheme: dark)');
    const view = { x: 0, y: 0, scale: 1, fitScale: 1, width: 0, height: 0, adjusted: false };
    let active;
    let pointer;
    let hovered;

    function screen(id) {
        const point = positions.get(id);
        return { x: point.x * view.scale + view.x, y: point.y * view.scale + view.y };
    }

    function radius(id) {
        const degree = adjacency.get(id).length;
        const base = degree ? 6 + Math.min(5, Math.sqrt(degree) * 1.4) : 4.5;
        return Math.max(2.3, Math.min(16, base * Math.sqrt(view.scale)));
    }

    function draw() {
        const colors = (root.dataset.theme ?? (theme.matches ? 'dark' : 'light')) === 'dark' ? dark : light;
        ctx.clearRect(0, 0, view.width, view.height);
        const activeEdges = new Set(active?.kind === 'node' ? adjacency.get(active.value.id)
            : active?.kind === 'edge' ? [active.value] : []);
        const activeNodes = new Set(active?.kind === 'node' ? [active.value.id] : []);
        for (const edge of activeEdges) {
            activeNodes.add(edge.source);
            activeNodes.add(edge.target);
        }

        for (const edge of edges) {
            const a = screen(edge.source);
            const b = screen(edge.target);
            const highlighted = activeEdges.has(edge);
            ctx.globalAlpha = highlighted ? 1 : active ? 0.28 : 0.66;
            ctx.strokeStyle = highlighted ? colors.node : colors.edge;
            ctx.lineWidth = highlighted ? 2.1 : 1.15;
            ctx.beginPath();
            ctx.moveTo(a.x, a.y);
            ctx.lineTo(b.x, b.y);
            ctx.stroke();
        }

        ctx.textAlign = 'center';
        ctx.textBaseline = 'top';
        ctx.font = '11px system-ui, sans-serif';
        for (const node of nodes) {
            const point = screen(node.id);
            const size = radius(node.id);
            const focused = active?.kind === 'node' && active.value === node;
            const related = activeNodes.has(node.id);
            const hasEdges = adjacency.get(node.id).length > 0;
            ctx.globalAlpha = active && !related ? 0.38 : 1;
            if (focused) {
                ctx.fillStyle = colors.halo;
                ctx.beginPath();
                ctx.arc(point.x, point.y, size + 5, 0, Math.PI * 2);
                ctx.fill();
            }
            ctx.fillStyle = hasEdges || focused ? colors.node : colors.isolated;
            ctx.strokeStyle = ctx.fillStyle;
            ctx.lineWidth = 1.5;
            ctx.beginPath();
            ctx.arc(point.x, point.y, size, 0, Math.PI * 2);
            if (hasEdges || focused) ctx.fill();
            else ctx.stroke();

            if (focused || (hasEdges && nodes.length <= 80 && view.scale >= 0.85)) {
                ctx.fillStyle = colors.ink;
                const label = node.date || node.title;
                const text = label.length > 18 ? `${label.slice(0, 17)}…` : label;
                ctx.fillText(text, point.x, point.y + size + 5);
            }
        }
        ctx.globalAlpha = 1;
    }

    function fit() {
        view.fitScale = Math.min((view.width - 26) / width, (view.height - 46) / height, 1.8);
        view.scale = Math.max(0.015, view.fitScale);
        view.x = (view.width - width * view.scale) / 2;
        view.y = (view.height - height * view.scale) / 2 + 6;
        view.adjusted = false;
        draw();
    }

    function resize() {
        const { width, height } = canvas.getBoundingClientRect();
        if (!width || !height) return;
        const dpr = Math.min(devicePixelRatio || 1, 2);
        view.x += (width - view.width) / 2;
        view.y += (height - view.height) / 2;
        view.width = width;
        view.height = height;
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        if (view.adjusted) draw();
        else fit();
    }

    function zoom(factor, x = view.width / 2, y = view.height / 2) {
        const scale = Math.max(Math.max(0.01, view.fitScale / 2), Math.min(4.5, view.scale * factor));
        view.x = x - (x - view.x) * scale / view.scale;
        view.y = y - (y - view.y) * scale / view.scale;
        view.scale = scale;
        view.adjusted = true;
        draw();
    }

    function locate(id) {
        const point = screen(id);
        if (view.scale < 0.65 || point.x < 30 || point.x > view.width - 30
            || point.y < 45 || point.y > view.height - 27) {
            view.scale = Math.max(view.scale, 0.85);
            view.x = view.width / 2 - positions.get(id).x * view.scale;
            view.y = view.height / 2 - positions.get(id).y * view.scale;
            view.adjusted = true;
            draw();
        }
    }

    function hit(point) {
        let match = null;
        let best = Infinity;
        for (const node of nodes) {
            const center = screen(node.id);
            const distance = Math.hypot(point.x - center.x, point.y - center.y);
            if (distance <= Math.max(9, radius(node.id) + 3) && distance < best) {
                best = distance;
                match = { kind: 'node', value: node };
            }
        }
        if (match) return match;
        best = 7;
        for (const edge of edges) {
            const a = screen(edge.source);
            const b = screen(edge.target);
            const dx = b.x - a.x;
            const dy = b.y - a.y;
            const fraction = ((point.x - a.x) * dx + (point.y - a.y) * dy) / (dx * dx + dy * dy);
            if (fraction <= 0 || fraction >= 1) continue;
            const distance = Math.hypot(point.x - a.x - fraction * dx, point.y - a.y - fraction * dy);
            if (distance < best) {
                best = distance;
                match = { kind: 'edge', value: edge };
            }
        }
        return match;
    }

    function coordinates(event) {
        const area = canvas.getBoundingClientRect();
        return { x: event.clientX - area.left, y: event.clientY - area.top };
    }

    function showHover(item) {
        if (hovered?.value !== item?.value) {
            hovered = item;
            hover(item);
        }
        canvas.classList.toggle('graph-over-item', Boolean(item));
    }

    canvas.addEventListener('wheel', event => {
        event.preventDefault();
        const point = coordinates(event);
        zoom(Math.exp(-Math.max(-140, Math.min(140, event.deltaY)) * 0.005), point.x, point.y);
    }, { passive: false });
    canvas.addEventListener('pointerdown', event => {
        if (event.button !== 0 || pointer) return;
        const point = coordinates(event);
        pointer = { id: event.pointerId, point, x: view.x, y: view.y, dragged: false };
        canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener('pointermove', event => {
        const point = coordinates(event);
        if (!pointer) {
            if (event.pointerType !== 'touch') showHover(hit(point));
            return;
        }
        if (event.pointerId !== pointer.id) return;
        const dx = point.x - pointer.point.x;
        const dy = point.y - pointer.point.y;
        if (!pointer.dragged && Math.hypot(dx, dy) < 4) return;
        pointer.dragged = true;
        showHover(null);
        canvas.classList.add('graph-dragging');
        view.x = pointer.x + dx;
        view.y = pointer.y + dy;
        view.adjusted = true;
        draw();
    });
    canvas.addEventListener('pointerup', event => {
        if (event.pointerId !== pointer?.id) return;
        if (!pointer.dragged) select(hit(coordinates(event)));
        pointer = null;
        canvas.classList.remove('graph-dragging');
    });
    canvas.addEventListener('lostpointercapture', () => {
        pointer = null;
        canvas.classList.remove('graph-dragging');
    });
    canvas.addEventListener('pointerleave', () => showHover(null));
    theme.addEventListener('change', draw);
    new MutationObserver(draw).observe(root, { attributes: true, attributeFilter: ['data-theme'] });
    new ResizeObserver(resize).observe(canvas);
    resize();
    return { adjacency, fit, zoom, locate, setActive(item) { active = item; draw(); } };
}
