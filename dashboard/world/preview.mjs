import {PixelWorldRenderer} from '../renderers/pixel_world_renderer.mjs';

async function readJson(path) {
    const response = await fetch(path, {signal: AbortSignal.timeout(5000)});
    if (!response.ok) throw new Error(`Could not load ${path}`);
    return response.json();
}

const room = document.getElementById('room');
const status = document.getElementById('status');

try {
    const [scene, manifest] = await Promise.all([
        readJson('fixtures/studio-scene.json'),
        readJson('assets/assets_manifest.json'),
    ]);
    const renderer = new PixelWorldRenderer();
    await renderer.mount(room, scene, manifest);
    document.getElementById('description').textContent = scene.description;
    status.textContent = '示例场景循环播放中';
} catch (error) {
    console.warn('Mindraft world preview failed', error);
    const fallback = room.querySelector('img');
    const hasImage = Boolean(fallback?.naturalWidth);
    if (!hasImage) fallback?.remove();
    status.textContent = hasImage ? '无法播放示例场景，已保留静态预览。' : '无法加载示例场景。';
}
