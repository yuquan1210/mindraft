import {mountSample, mountScene, readJson, showSampleFallback} from './sample.mjs';

async function mountDashboardScene(room, fixture) {
    const manifest = await readJson('assets/assets_manifest.json');
    try {
        const scene = await readJson('data/scene.json', {optional: true});
        if (scene !== null) {
            return {...await mountScene(room, scene, manifest), generated: true};
        }
    } catch (error) {
        console.warn('Mindraft generated scene is unavailable', error);
    }
    return mountSample(room, fixture, manifest);
}

export async function showWorld(fixture) {
    const section = document.getElementById('world-section');
    const room = document.getElementById('world-room');
    const status = document.getElementById('world-status');
    const button = document.getElementById('world-playback');
    const fallback = new Image(256, 192);
    fallback.alt = '示例房间的静态画面';
    fallback.src = 'assets/studio.png';
    room.appendChild(fallback);
    section.hidden = false;

    try {
        const {renderer, description, generated} = await mountDashboardScene(room, fixture);
        document.getElementById('world-description').textContent = description;
        document.getElementById('world-source').textContent = generated ? '记忆驱动' : '离线示例';
        const sceneLabel = generated ? '记忆场景' : '示例场景';
        let paused = matchMedia('(prefers-reduced-motion: reduce)').matches;

        function updatePlayback() {
            if (paused) {
                renderer.pause();
            } else {
                renderer.resume();
            }
            const action = paused ? '播放' : '暂停';
            button.dataset.icon = paused ? 'play' : 'pause';
            button.setAttribute('aria-label', action);
            button.title = action;
            status.textContent = `${sceneLabel}${paused ? '已暂停' : '循环播放中'}`;
        }

        button.addEventListener('click', () => {
            paused = !paused;
            updatePlayback();
        });
        updatePlayback();
        status.classList.add('visually-hidden');
        button.hidden = false;
    } catch (error) {
        console.warn('Mindraft world preview failed', error);
        showSampleFallback(room, status);
    }
}
