import {PixelWorldRenderer} from '../renderers/pixel_world_renderer.mjs';

export const SAMPLE_FIXTURE = 'fixtures/studio-scene.json';

export async function readJson(path, {optional = false} = {}) {
    const response = await fetch(path, {cache: 'no-store', signal: AbortSignal.timeout(5000)});
    if (optional && response.status === 404) return null;
    if (!response.ok) throw new Error(`Could not load ${path}`);
    return response.json();
}

export async function mountSample(room, fixture, manifest) {
    if (fixture !== SAMPLE_FIXTURE) throw new Error('Unknown sample fixture');
    const [scene, assets] = await Promise.all([readJson(fixture), manifest ?? readJson('assets/assets_manifest.json')]);
    return mountScene(room, scene, assets);
}

export async function mountScene(room, scene, manifest) {
    const renderer = new PixelWorldRenderer();
    try {
        await renderer.mount(room, scene, manifest);
        return {renderer, description: scene.description};
    } catch (error) {
        renderer.destroy();
        throw error;
    }
}

export function showSampleFallback(room, status) {
    const image = room.querySelector('img');
    const update = () => {
        const hasImage = Boolean(image?.naturalWidth);
        room.hidden = !hasImage;
        status.textContent = hasImage ? '无法播放示例场景，已保留静态预览。' : '无法加载示例场景。';
    };
    image?.addEventListener('load', update, {once: true});
    update();
}
