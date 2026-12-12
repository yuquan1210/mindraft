import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {compileScene, poseAt} from '../../dashboard/world/scene.mjs';

function read(path) {
    return JSON.parse(readFileSync(new URL(path, import.meta.url)));
}

const scene = read('../../dashboard/fixtures/studio-scene.json');
const manifest = read('../../dashboard/assets/assets_manifest.json');

test('sample walks, interacts, emotes, and returns to its start', () => {
    const plan = compileScene(scene, manifest);
    assert.deepEqual(plan, compileScene(scene, manifest));
    assert.ok(plan.duration < 60);
    assert.deepEqual(plan.steps.map(step => step.animation),
        ['walk', 'interact', 'walk', 'interact', 'emote', 'idle', 'walk']);
    assert.deepEqual(plan.steps.at(-1).path.at(-1), plan.start);
    let time = 0;
    for (const step of plan.steps) {
        assert.equal(poseAt(plan, time + step.seconds / 2).emote, step.animation === 'emote');
        time += step.seconds;
    }
    assert.deepEqual(poseAt(plan, plan.duration), poseAt(plan, 0));
});

test('sprite density does not affect scene geometry or playback', () => {
    const legacyManifest = {...manifest};
    delete legacyManifest.sprite_scale;
    assert.deepEqual(compileScene(scene, legacyManifest), compileScene(scene, {...manifest, sprite_scale: 2}));
    assert.deepEqual(compileScene(scene, legacyManifest), compileScene(scene, {...manifest, sprite_scale: 4}));
    assert.throws(() => compileScene(scene, {...manifest, sprite_scale: 0}), /Unsupported sprite scale/);
});

test('mounted props share existing stations and floor props use a two-dimensional footprint', () => {
    const layered = structuredClone(scene);
    const mounts = manifest.rooms[scene.room.asset_id].mounts;
    for (const [slotId, assetId] of [['desk-surface', 'desk-plant'], ['wall-left', 'wall-photo']]) {
        layered.room.slots[slotId] = {x: 0, y: 0, width: 1, height: 1, ...mounts[slotId]};
        layered.props.push({id: `prop-${slotId}`, slot_id: slotId, asset_id: assetId});
    }
    layered.room.slots['floor-13-3'] = {type: 'surface', x: 13, y: 3, width: 2, height: 1, station_id: 'at-floor-13-3'};
    layered.room.stations['at-floor-13-3'] = [13, 4];
    layered.props.push({id: 'prop-floor-13-3', slot_id: 'floor-13-3', asset_id: 'cleaning-caddy'});
    layered.script = [
        {action: 'walk_to', station_id: 'at_desk'},
        {action: 'interact', prop_id: 'prop-desk-surface', interaction: 'tend', seconds: 2},
        {action: 'walk_to', station_id: 'at-floor-13-3'},
        {action: 'interact', prop_id: 'prop-floor-13-3', interaction: 'clean', seconds: 2},
    ];
    const plan = compileScene(layered, manifest);
    assert.equal(plan.props.length, 5);
    assert.deepEqual(plan.steps.filter(step => step.animation === 'interact').map(step => step.point),
        [scene.room.stations.at_desk, [13, 4]]);

    const noDesk = structuredClone(layered);
    noDesk.props = noDesk.props.filter(prop => prop.id !== 'prop-desk');
    assert.throws(() => compileScene(noDesk, manifest), /Invalid tabletop host/);
    layered.room.slots['floor-13-3'].width = 1;
    assert.throws(() => compileScene(layered, manifest), /Prop does not fit slot|Prop footprint/);
});

for (const fixture of read('./invalid-fixtures.json')) {
    test(fixture.name, () => {
        const inputs = structuredClone({scene, manifest});
        const owner = fixture.path.slice(0, -1).reduce((node, key) => node[key], inputs[fixture.document]);
        owner[fixture.path.at(-1)] = fixture.value;
        assert.throws(() => compileScene(inputs.scene, inputs.manifest), new RegExp(fixture.error));
    });
}
