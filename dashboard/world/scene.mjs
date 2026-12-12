const WIDTH = 16;
const HEIGHT = 12;
const WALK_SECONDS_PER_TILE = 0.27;
const EMOTE_SECONDS = 1.8;
const MAX_LOOP_SECONDS = 60;

function check(condition, message) {
    if (!condition) throw new Error(message);
}

function record(value) {
    return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function entries(value, label) {
    check(record(value), `Invalid ${label}`);
    return Object.entries(value);
}

function lookup(catalog, id, label) {
    check(typeof id === 'string' && Object.hasOwn(catalog, id), `Unknown ${label}: ${id}`);
    return catalog[id];
}

function integer(value, min, max) {
    return Number.isInteger(value) && value >= min && value <= max;
}

function label(value) {
    return typeof value === 'string' && value.trim().length > 0 && Array.from(value).length <= 60;
}

function identifier(value) {
    return typeof value === 'string' && integer(value.length, 1, 60) && !/[^a-z0-9_-]/.test(value);
}

function validateSprite(sprite) {
    check(record(sprite) && typeof sprite.src === 'string'
        && sprite.src.endsWith('.png') && identifier(sprite.src.slice(0, -4)), 'Expected a local PNG asset');
}

export function validateManifest(manifest) {
    check(manifest?.schema_version === 1 && typeof manifest.version === 'string'
        && /^\d+\.\d+\.\d+$/.test(manifest.version), 'Unsupported asset manifest version');
    check(manifest.tile_size === 16, 'Expected 16px tiles');
    check(manifest.sprite_scale === undefined || [1, 2, 4].includes(manifest.sprite_scale),
        'Unsupported sprite scale');

    const rooms = entries(manifest.rooms, 'rooms');
    check(rooms.length > 0, 'Expected at least one room asset');
    for (const [id, room] of rooms) {
        check(identifier(id), 'Invalid room asset id');
        validateSprite(room);
        check(room.width === WIDTH * manifest.tile_size && room.height === HEIGHT * manifest.tile_size,
            'Room art must match the grid');
        for (const [mountId, mount] of entries(room.mounts ?? {}, 'room mounts')) {
            check(identifier(mountId) && record(mount) && ['wall', 'tabletop'].includes(mount.type)
                && identifier(mount.station_id) && Array.isArray(mount.anchor) && mount.anchor.length === 2
                && integer(mount.anchor[0], 0, room.width - 1) && integer(mount.anchor[1], 0, room.height - 1)
                && (mount.type === 'tabletop' ? identifier(mount.host) : mount.host === undefined),
            'Invalid room mount');
        }
    }

    const characters = entries(manifest.characters, 'characters');
    check(characters.length > 0, 'Expected at least one character asset');
    for (const [id, character] of characters) {
        check(identifier(id), 'Invalid character asset id');
        validateSprite(character);
        check(integer(character.frame_width, 1, 64) && integer(character.frame_height, 1, 64)
            && integer(character.frames, 1, 32), 'Invalid character frame dimensions');
        check(record(character.animations), 'Invalid character animations');
        for (const name of ['idle', 'walk', 'interact', 'emote']) {
            const frames = character.animations[name];
            check(Array.isArray(frames) && frames.length > 0
                && frames.every(frame => integer(frame, 0, character.frames - 1)), `Invalid ${name} animation`);
        }
    }

    for (const [id, prop] of entries(manifest.props, 'props')) {
        check(identifier(id), 'Invalid prop asset id');
        validateSprite(prop);
        check(integer(prop.width, 1, 256) && integer(prop.height, 1, 192)
            && identifier(prop.slot_type) && Array.isArray(prop.interactions)
            && prop.interactions.every(identifier), 'Invalid prop asset');
        check(prop.footprint === undefined || (Array.isArray(prop.footprint) && prop.footprint.length === 2
            && integer(prop.footprint[0], 1, WIDTH) && integer(prop.footprint[1], 1, HEIGHT)),
        'Invalid prop footprint');
    }
}

function tileIndex(x, y) {
    return y * WIDTH + x;
}

function walkPath(from, to, blocked) {
    const start = tileIndex(...from);
    const end = tileIndex(...to);
    const queue = [start];
    const previous = new Map([[start, null]]);

    for (let index = 0; index < queue.length && !previous.has(end); index += 1) {
        const current = queue[index];
        const x = current % WIDTH;
        const y = Math.floor(current / WIDTH);
        // Fixed neighbor order keeps equal-length paths reproducible.
        for (const [nextX, nextY] of [[x, y - 1], [x + 1, y], [x, y + 1], [x - 1, y]]) {
            if (!integer(nextX, 0, WIDTH - 1) || !integer(nextY, 0, HEIGHT - 1)) continue;
            const next = tileIndex(nextX, nextY);
            if (blocked.has(next) || previous.has(next)) continue;
            previous.set(next, current);
            queue.push(next);
        }
    }

    check(previous.has(end), `Unreachable station at ${to.join(', ')}`);
    const path = [];
    for (let tile = end; tile !== null; tile = previous.get(tile)) {
        path.push([tile % WIDTH, Math.floor(tile / WIDTH)]);
    }
    return path.reverse();
}

export function compileScene(scene, manifest) {
    validateManifest(manifest);
    check(scene?.schema_version === 1 && scene.manifest_version === manifest.version,
        'Unsupported scene or incompatible asset manifest');
    check(label(scene.description) && label(scene.bubble), 'Invalid scene text');

    const {room, character, props, script} = scene;
    check(record(room) && record(character) && identifier(character.id), 'Invalid room or character');
    const roomAsset = lookup(manifest.rooms, room.asset_id, 'room asset');
    const characterAsset = lookup(manifest.characters, character.asset_id, 'character asset');
    check(Array.isArray(room.grid) && room.grid.length === HEIGHT
        && room.grid.every(row => typeof row === 'string' && row.length === WIDTH && /^[.#]+$/.test(row)), 'Invalid room grid');
    const blocked = new Set();
    room.grid.forEach((row, y) => {
        Array.from(row).forEach((tile, x) => {
            if (tile === '#') blocked.add(tileIndex(x, y));
        });
    });

    const stations = Object.fromEntries(entries(room.stations, 'stations'));
    for (const [id, point] of Object.entries(stations)) {
        check(identifier(id) && Array.isArray(point) && point.length === 2
            && integer(point[0], 0, WIDTH - 1) && integer(point[1], 0, HEIGHT - 1)
            && !blocked.has(tileIndex(...point)), `Invalid station: ${id}`);
    }
    const start = lookup(stations, character.start, 'start station');
    const slots = entries(room.slots, 'slots');
    const reserved = new Set();
    for (const [id, slot] of slots) {
        check(identifier(id) && record(slot) && identifier(slot.type) && integer(slot.x, 0, WIDTH - 1)
            && integer(slot.y, 0, HEIGHT - 1) && integer(slot.width, 1, WIDTH - slot.x)
            && integer(slot.height, 1, HEIGHT - slot.y), `Invalid slot: ${id}`);
        const [stationX, stationY] = lookup(stations, slot.station_id, 'slot station');
        if (slot.type === 'wall' || slot.type === 'tabletop') {
            const mount = lookup(roomAsset.mounts ?? {}, id, 'room mount');
            check(slot.type === mount.type && slot.station_id === mount.station_id && slot.host === mount.host
                && slot.x === 0 && slot.y === 0 && slot.width === 1 && slot.height === 1
                && Array.isArray(slot.anchor) && slot.anchor.length === 2
                && slot.anchor.every((value, index) => value === mount.anchor[index]), 'Invalid mounted slot');
            continue;
        }
        check(slot.anchor === undefined && slot.host === undefined, 'Floor slots must use tile coordinates');
        check(stationY === slot.y + slot.height && stationX >= slot.x && stationX < slot.x + slot.width,
            `Slot station must be directly below ${id}`);
        for (let y = slot.y; y < slot.y + slot.height; y += 1) {
            for (let x = slot.x; x < slot.x + slot.width; x += 1) {
                const tile = tileIndex(x, y);
                check(!blocked.has(tile) && !reserved.has(tile), `Slot overlaps blocked or reserved tiles: ${id}`);
                reserved.add(tile);
            }
        }
    }
    for (const [id, point] of Object.entries(stations)) {
        check(!reserved.has(tileIndex(...point)), `Station overlaps a slot: ${id}`);
    }

    check(Array.isArray(props) && props.length <= slots.length, 'Invalid room props');
    const occupied = new Set();
    const placedProps = new Map();
    for (const prop of props) {
        check(record(prop) && identifier(prop.id) && !placedProps.has(prop.id), 'Invalid or duplicate prop id');
        const slot = lookup(room.slots, prop.slot_id, 'prop slot');
        const asset = lookup(manifest.props, prop.asset_id, 'prop asset');
        check(!occupied.has(prop.slot_id) && asset.slot_type === slot.type
            && asset.width <= slot.width * manifest.tile_size, `Prop does not fit slot: ${prop.id}`);
        occupied.add(prop.slot_id);
        placedProps.set(prop.id, {id: prop.id, asset, slot});
        if (prop.slot_id.startsWith('floor-')) {
            check(asset.footprint?.[0] === slot.width && asset.footprint?.[1] === slot.height,
                'Prop footprint must match the floor placement');
        }
        if (slot.anchor) {
            const left = Math.floor(slot.anchor[0] - asset.width / 2);
            check(left >= 0 && left + asset.width <= roomAsset.width && asset.height <= slot.anchor[1],
                'Mounted prop must be inside the room');
            continue;
        }
        for (let y = slot.y; y < slot.y + slot.height; y += 1) {
            for (let x = slot.x; x < slot.x + slot.width; x += 1) blocked.add(tileIndex(x, y));
        }
    }
    for (const {slot} of placedProps.values()) {
        if (slot.host) {
            const host = placedProps.get(slot.host);
            check(host && !host.slot.anchor && host.slot.station_id === slot.station_id, 'Invalid tabletop host');
        }
    }

    // Empty slots still advertise usable interaction stations to a future director.
    for (const point of Object.values(stations)) walkPath(start, point, blocked);

    check(Array.isArray(script) && integer(script.length, 1, 12), 'Expected one to twelve script steps');
    let stationId = character.start;
    const steps = [];

    function walkTo(nextStationId) {
        const path = walkPath(
            lookup(stations, stationId, 'station'), lookup(stations, nextStationId, 'station'), blocked,
        );
        if (path.length > 1) {
            steps.push({animation: 'walk', path, seconds: (path.length - 1) * WALK_SECONDS_PER_TILE});
        }
        stationId = nextStationId;
    }

    for (const step of script) {
        check(record(step), 'Invalid script step');
        if (step.action === 'walk_to') {
            walkTo(step.station_id);
            continue;
        }
        check(['wait', 'emote', 'interact'].includes(step.action), 'Unknown action');
        const seconds = step.action === 'emote' ? EMOTE_SECONDS : step.seconds;
        check(Number.isFinite(seconds) && seconds >= 0.5 && seconds <= 10, 'Invalid action duration');
        if (step.action === 'interact') {
            const prop = placedProps.get(step.prop_id);
            check(prop?.slot.station_id === stationId && prop.asset.interactions.includes(step.interaction),
                'Interaction must be supported and performed at the prop station');
        }
        steps.push({
            animation: step.action === 'wait' ? 'idle' : step.action,
            point: stations[stationId],
            seconds,
        });
    }
    walkTo(character.start);
    const duration = steps.reduce((total, step) => total + step.seconds, 0);
    check(duration > 0 && duration <= MAX_LOOP_SECONDS, 'Invalid loop duration');
    return {roomAsset, characterAsset, start, props: [...placedProps.values()], steps, duration};
}

export function poseAt(plan, seconds) {
    let remaining = seconds % plan.duration;
    const step = plan.steps.find(candidate => {
        if (remaining < candidate.seconds) return true;
        remaining -= candidate.seconds;
        return false;
    }) ?? plan.steps[0];

    let point = step.point;
    if (step.path) {
        const progress = remaining / WALK_SECONDS_PER_TILE;
        const cell = Math.min(Math.floor(progress), step.path.length - 2);
        const from = step.path[cell];
        const to = step.path[cell + 1];
        point = from.map((coordinate, axis) => coordinate + (to[axis] - coordinate) * (progress - cell));
    }
    const frames = plan.characterAsset.animations[step.animation];
    return {point, frame: frames[Math.floor(remaining * 8) % frames.length], emote: step.animation === 'emote'};
}
