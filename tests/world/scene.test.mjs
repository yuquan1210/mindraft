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

for (const fixture of read('./invalid-fixtures.json')) {
    test(fixture.name, () => {
        const inputs = structuredClone({scene, manifest});
        const owner = fixture.path.slice(0, -1).reduce((node, key) => node[key], inputs[fixture.document]);
        owner[fixture.path.at(-1)] = fixture.value;
        assert.throws(() => compileScene(inputs.scene, inputs.manifest), new RegExp(fixture.error));
    });
}
