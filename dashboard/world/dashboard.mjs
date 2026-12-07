import {mountSample, showSampleFallback} from './sample.mjs';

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
        const {renderer, description} = await mountSample(room, fixture);
        document.getElementById('world-description').textContent = description;
        let paused = matchMedia('(prefers-reduced-motion: reduce)').matches;

        function updatePlayback() {
            if (paused) {
                renderer.pause();
            } else {
                renderer.resume();
            }
            button.textContent = paused ? '播放' : '暂停';
            status.textContent = paused ? '示例场景已暂停' : '示例场景循环播放中';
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
