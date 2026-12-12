const nodeSpacing = 66;
const groupGap = 86;
const turn = Math.PI * 2;

function placeConnected(ids) {
    if (ids.length <= 3) {
        const radius = nodeSpacing / (2 * Math.sin(Math.PI / ids.length));
        return ids.map((id, index) => {
            const angle = turn * index / ids.length - Math.PI / 2;
            return { id, x: radius * Math.cos(angle), y: radius * Math.sin(angle) };
        });
    }
    const points = [{ id: ids[0], x: 0, y: 0 }];
    let level = 1;
    while (points.length < ids.length) {
        const radius = level * nodeSpacing;
        const count = Math.min(ids.length - points.length, Math.floor(turn * level));
        for (let index = 0; index < count; index++) {
            const angle = turn * index / count + (level % 2 ? -Math.PI / 4 : 0);
            points.push({ id: ids[points.length], x: radius * Math.cos(angle), y: radius * Math.sin(angle) });
        }
        level++;
    }
    return points;
}

function placeIsolated(ids) {
    const columns = Math.ceil(Math.sqrt(ids.length * 1.6));
    return ids.map((id, index) => ({ id, x: index % columns * 44, y: Math.floor(index / columns) * 44 }));
}

function bounds(points) {
    let left = Infinity;
    let right = -Infinity;
    let top = Infinity;
    let bottom = -Infinity;
    for (const { x, y } of points) {
        left = Math.min(left, x);
        right = Math.max(right, x);
        top = Math.min(top, y);
        bottom = Math.max(bottom, y);
    }
    return { left, top, width: right - left + groupGap, height: bottom - top + groupGap };
}

export function layoutNoteGraph(nodes, edges) {
    const adjacency = new Map(nodes.map(({ id }) => [id, []]));
    for (const edge of edges) {
        adjacency.get(edge.source).push(edge);
        adjacency.get(edge.target).push(edge);
    }
    const seeds = [...adjacency.keys()].sort((a, b) => adjacency.get(b).length - adjacency.get(a).length);
    const visited = new Set();
    const groups = [];
    const isolated = [];
    for (const seed of seeds) {
        if (!adjacency.get(seed).length) {
            isolated.push(seed);
        } else if (!visited.has(seed)) {
            const component = [seed];
            visited.add(seed);
            for (const id of component) {
                for (const edge of adjacency.get(id)) {
                    const neighbor = edge.source === id ? edge.target : edge.source;
                    if (!visited.has(neighbor)) {
                        visited.add(neighbor);
                        component.push(neighbor);
                    }
                }
            }
            groups.push(placeConnected(component));
        }
    }
    if (isolated.length) groups.push(placeIsolated(isolated));
    const boxes = groups.map(points => ({ points, ...bounds(points) }));
    const area = boxes.reduce((total, box) => total + box.width * box.height, 0);
    const rowLimit = boxes.reduce((limit, box) => Math.max(limit, box.width), Math.sqrt(area * 1.85));
    const positions = new Map();
    let x = 0;
    let y = 0;
    let rowHeight = 0;
    let width = 0;
    for (const box of boxes) {
        if (x && x + box.width > rowLimit) {
            x = 0;
            y += rowHeight;
            rowHeight = 0;
        }
        for (const point of box.points) {
            positions.set(point.id, { x: point.x - box.left + x + groupGap / 2,
                                      y: point.y - box.top + y + groupGap / 2 });
        }
        rowHeight = Math.max(rowHeight, box.height);
        x += box.width;
        width = Math.max(width, x);
    }
    return { positions, adjacency, width, height: y + rowHeight };
}
