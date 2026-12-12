import {compileScene, poseAt} from '../world/scene.mjs';

const ASSET_ROOT = new URL('../assets/', import.meta.url);

function spriteKey({src, width, height, frames = 1}) {
    return `${src}:${width}:${height}:${frames}`;
}

async function loadImage({src, width, height}) {
    const image = new Image();
    const response = await fetch(new URL(src, ASSET_ROOT), {
        cache: 'no-cache',
        signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw new Error(`Could not load ${src}`);
    const imageUrl = URL.createObjectURL(await response.blob());
    try {
        image.src = imageUrl;
        await image.decode();
        if (image.naturalWidth !== width || image.naturalHeight !== height) {
            throw new Error(`Unexpected image dimensions: ${src}`);
        }
        return image;
    } finally {
        URL.revokeObjectURL(imageUrl);
    }
}

export class PixelWorldRenderer {
    #container;
    #manifest;
    #engine;
    #canvas;
    #bubble;
    #drawEvent;
    #shutdown;
    #paused = false;
    #skipDelta = true;
    #onVisibility = () => { this.#skipDelta = true; };
    #sprites = new Map();
    #revision = 0;

    async mount(container, scene, manifest) {
        this.destroy();
        this.#container = container;
        this.#manifest = manifest;
        await this.update(scene);
    }

    async update(scene) {
        if (!this.#container) throw new Error('Mount the world before updating it');
        const revision = ++this.#revision;
        const manifest = this.#manifest;
        const plan = compileScene(scene, manifest);
        const character = plan.characterAsset;
        const scale = manifest.sprite_scale ?? 1;
        const assets = [
            plan.roomAsset,
            {
                src: character.src,
                width: character.frame_width * character.frames,
                height: character.frame_height,
                frames: character.frames,
            },
            ...plan.props.map(prop => prop.asset),
        ].map(asset => ({...asset, width: asset.width * scale, height: asset.height * scale}));

        const keys = assets.map(spriteKey);
        const [{default: kaplay}, ...images] = await Promise.all([
            import('../vendor/kaplay-3001.0.19/kaplay.mjs'),
            ...assets.map((asset, index) => this.#sprites.has(keys[index]) ? null : loadImage(asset)),
        ]);
        await this.#shutdown;
        if (revision !== this.#revision) return;

        if (!this.#engine) {
            const canvas = document.createElement('canvas');
            canvas.setAttribute('role', 'img');
            this.#engine = kaplay({
                canvas,
                root: this.#container,
                width: plan.roomAsset.width * scale,
                height: plan.roomAsset.height * scale,
                pixelDensity: 1,
                crisp: true,
                global: false,
                debug: false,
                focus: false,
            });
            // KAPLAY fixes the internal resolution. CSS scales that canvas to fit the preview.
            canvas.style.removeProperty('width');
            canvas.style.removeProperty('height');
            canvas.tabIndex = -1;
            this.#canvas = canvas;
            canvas.ownerDocument.addEventListener('visibilitychange', this.#onVisibility);
            this.#bubble = document.createElement('p');
            this.#bubble.className = 'world-bubble';
            this.#bubble.hidden = true;
        }

        const engine = this.#engine;
        const sprites = assets.map((asset, index) => {
            const key = keys[index];
            if (!this.#sprites.has(key)) {
                const sprite = engine.loadSprite(null, images[index], {sliceX: asset.frames ?? 1, sliceY: 1});
                this.#sprites.set(key, sprite);
            }
            return this.#sprites.get(key);
        });
        const [room, resident, ...props] = sprites;
        const canvas = this.#canvas;
        const bubble = this.#bubble;
        const size = manifest.tile_size;
        const floorFeet = new Map(plan.props.filter(({slot}) => !slot.anchor)
            .map(({id, slot}) => [id, (slot.y + slot.height) * size]));
        const layers = plan.props.map(({asset, slot}, index) => {
            if (slot.anchor) {
                const [x, y] = slot.anchor;
                const foot = slot.host ? floorFeet.get(slot.host) + 0.1 : -1;
                return {foot, options: {
                    sprite: props[index],
                    pos: engine.vec2(Math.floor(x - asset.width / 2) * scale, (y - asset.height) * scale),
                }};
            }
            const foot = (slot.y + slot.height) * size;
            const x = slot.x * size + Math.floor((slot.width * size - asset.width) / 2);
            return {foot, options: {
                sprite: props[index],
                pos: engine.vec2(x * scale, (foot - asset.height) * scale),
            }};
        });

        canvas.setAttribute('aria-label', scene.description);
        bubble.textContent = scene.bubble;
        this.#container.replaceChildren(canvas, bubble);
        this.#drawEvent?.cancel();
        this.#skipDelta = true;
        let seconds = 0;
        this.#drawEvent = engine.onDraw(() => {
            if (!this.#paused && !canvas.ownerDocument.hidden && !this.#skipDelta) {
                seconds = (seconds + Math.min(engine.dt(), 0.1)) % plan.duration;
            }
            this.#skipDelta = false;
            const {point, frame, emote} = poseAt(plan, seconds);
            const x = Math.round((point[0] + 0.5) * size - character.frame_width / 2);
            const foot = Math.round((point[1] + 1) * size - 2);
            const y = foot - character.frame_height;
            const actor = {foot, options: {sprite: resident, frame, pos: engine.vec2(x * scale, y * scale)}};

            engine.drawSprite({sprite: room});
            for (const layer of [...layers, actor].sort((a, b) => a.foot - b.foot)) {
                engine.drawSprite(layer.options);
            }
            bubble.toggleAttribute('hidden', !emote);
            if (emote) {
                const inset = 4;
                const stageWidth = canvas.clientWidth;
                const stageHeight = canvas.clientHeight;
                const bubbleWidth = bubble.offsetWidth;
                const bubbleHeight = bubble.offsetHeight;
                const center = (x + character.frame_width / 2) / plan.roomAsset.width * stageWidth;
                const left = Math.max(inset, Math.min(center - bubbleWidth / 2, stageWidth - bubbleWidth - inset));
                const top = Math.max(inset, y / plan.roomAsset.height * stageHeight - bubbleHeight - inset);
                bubble.style.left = `${left}px`;
                bubble.style.top = `${top}px`;
            }
        });
    }

    pause() {
        this.#paused = true;
    }

    resume() {
        this.#paused = false;
        this.#skipDelta = true;
    }

    destroy() {
        this.#revision += 1;
        this.#drawEvent?.cancel();
        if (this.#engine) {
            const engine = this.#engine;
            this.#shutdown = new Promise(resolve => engine.onCleanup(resolve));
            engine.quit();
        }
        this.#canvas?.ownerDocument.removeEventListener('visibilitychange', this.#onVisibility);
        this.#canvas?.remove();
        this.#bubble?.remove();
        this.#sprites.clear();
        this.#engine = undefined;
        this.#canvas = undefined;
        this.#bubble = undefined;
        this.#drawEvent = undefined;
        this.#container = undefined;
        this.#manifest = undefined;
        this.#paused = false;
    }
}
