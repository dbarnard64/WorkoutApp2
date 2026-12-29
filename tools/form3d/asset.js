export class Asset {
    header;
    bytes;
    start;
    constructor(header, bytes, start = 0){
        this.header = header;
        this.bytes = bytes;
        this.start = start;
    }
    has(key) {
        return key in this.header.layout;
    }
    array(key, Type) {
        const span = this.header.layout[key];
        if (!span) throw new Error(`Missing section "${key}"`);
        const [offset, size] = span;
        const from = this.start + offset;
        if (offset < 0 || from + size > this.bytes.byteLength || size % Type.BYTES_PER_ELEMENT) {
            throw new Error(`Damaged section "${key}"`);
        }
        return new Type(this.bytes, from, size / Type.BYTES_PER_ELEMENT);
    }
    floats(key) {
        return this.array(key, Float32Array);
    }
}
export function readClip(bytes) {
    const view = new DataView(bytes);
    if (bytes.byteLength < 16 || view.getUint32(0) !== 0x54544631) throw new Error('Not a TTF1 clip');
    const start = view.getUint32(4, true);
    if (start < 16 || start % 16 || start >= bytes.byteLength) throw new Error('Damaged TTF1 clip');
    const header = JSON.parse(new TextDecoder().decode(new Uint8Array(bytes, 8, start - 8)));
    return new Asset(header, bytes, start);
}
/* Iron Log: every file is gzipped, and a rig or machine is one file, not two.
   The version in the address makes phones fetch a changed file again. */
async function get(url, signal) {
    const response = await fetch(url, {
        signal
    });
    if (!response.ok) throw new Error(`${response.status} for ${url}`);
    return new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
}
export class Library {
    base;
    shared = new Map();
    constructor(base){
        [this.base, this.v] = base.split('?');
        this.v = this.v ? '?' + this.v : '';
    }
    async clip(id, sex, signal) {
        return readClip(await get(`${this.base}/c/${id}.gz${this.v}`, signal));
    }
    rig(name) {
        return this.one('r', name);
    }
    equipment(name) {
        return this.one('e', name);
    }
    skin(sex) {
        return `${this.base}/${sex}.jpg${this.v}`;
    }
    one(folder, name) {
        const path = `${this.base}/${folder}/${name}.gz${this.v}`;
        let asset = this.shared.get(path);
        if (!asset) {
            asset = get(path).then(readClip);
            asset.catch(()=>this.shared.delete(path));
            this.shared.set(path, asset);
        }
        return asset;
    }
}
