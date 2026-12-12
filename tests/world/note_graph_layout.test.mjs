import assert from 'node:assert/strict';
import test from 'node:test';
import { layoutNoteGraph } from '../../dashboard/note-graph-layout.mjs';

test('positions each connected or isolated note independently and deterministically', () => {
    const nodes = ['a', 'b', 'c', 'd', 'e'].map(id => ({ id }));
    const edges = [{ source: 'a', target: 'b' }, { source: 'b', target: 'c' }, { source: 'c', target: 'a' }];
    const layout = layoutNoteGraph(nodes, edges);

    assert.deepEqual(layout.positions, layoutNoteGraph(nodes, edges).positions);
    assert.deepEqual(layout.adjacency.get('a'), [edges[0], edges[2]]);
    assert.deepEqual(layout.adjacency.get('e'), []);
    assert.equal(new Set([...layout.positions.values()].map(({ x, y }) => `${x},${y}`)).size, nodes.length);
    const a = layout.positions.get('a');
    const b = layout.positions.get('b');
    const c = layout.positions.get('c');
    assert.ok(Math.abs((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)) > 1);
});

test('lays out a 5,000-note vault with finite coordinates within the graph', () => {
    const nodes = Array.from({ length: 5000 }, (_, index) => ({ id: String(index) }));
    const edges = nodes.slice(1, 2000).map(({ id }, index) => ({ source: String(index), target: id }));
    const layout = layoutNoteGraph(nodes, edges);

    assert.equal(layout.positions.size, nodes.length);
    for (const { x, y } of layout.positions.values()) {
        assert.ok(x >= 0 && x <= layout.width && y >= 0 && y <= layout.height);
    }
});
