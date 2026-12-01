import {mountSample, SAMPLE_FIXTURE, showSampleFallback} from './sample.mjs';

const room = document.getElementById('room');
const status = document.getElementById('status');

try {
    const {description} = await mountSample(room, SAMPLE_FIXTURE);
    document.getElementById('description').textContent = description;
    status.textContent = '示例场景循环播放中';
} catch (error) {
    console.warn('Mindraft world preview failed', error);
    showSampleFallback(room, status);
}
