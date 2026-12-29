export function paintMuscles(skin, opacity, selected = 0) {
    const { triangles } = skin;
    const count = skin.points.length / 3;
    const weights = new Float32Array(count);
    const share = new Float32Array(count);
    let start = 0;
    skin.clip.header.counts.forEach((size, group)=>{
        const visible = group > 0 && (selected === 0 || selected === group);
        const t = Math.min(1, Math.max(0, (visible ? opacity[group - 1] ?? 0 : 0) / 0.8));
        const level = t === 0 ? 0 : 0.5 - Math.sin(Math.asin(1 - 2 * t) / 3);
        for(let i = start; i < start + size; i++){
            weights[triangles[i]] += level;
            share[triangles[i]]++;
        }
        start += size;
    });
    for(let i = 0; i < count; i++){
        share[i] = 1 / Math.max(1, share[i]);
        weights[i] *= share[i];
    }
    const next = new Float32Array(count);
    for(let pass = 0; pass < 6; pass++){
        for(let i = 0; i < triangles.length; i += 3){
            const sum = (weights[triangles[i]] + weights[triangles[i + 1]] + weights[triangles[i + 2]]) / 3;
            for(let j = 0; j < 3; j++)next[triangles[i + j]] += sum;
        }
        for(let i = 0; i < count; i++)weights[i] = next[i] * share[i];
        next.fill(0);
    }
    return weights;
}
export function paintSpot(skin, region, radius) {
    const { points: p, triangles, clip } = skin;
    const count = p.length / 3;
    const distance = new Float32Array(count).fill(Infinity);
    let frontier = [];
    for (const side of [
        'L',
        'R'
    ]){
        if (clip.has(region + side)) frontier.push(...clip.array(region + side, Uint16Array));
    }
    if (!frontier.length) return null;
    for (const i of frontier)distance[i] = 0;
    const edges = Array.from({
        length: count
    }, ()=>[]);
    for(let i = 0; i < triangles.length; i += 3){
        const [a, b, c] = triangles.subarray(i, i + 3);
        edges[a].push(b);
        edges[b].push(c);
        edges[c].push(a);
    }
    while(frontier.length){
        const next = [];
        for (const a of frontier){
            for (const b of edges[a]){
                const d = distance[a] + Math.hypot(p[3 * a] - p[3 * b], p[3 * a + 1] - p[3 * b + 1], p[3 * a + 2] - p[3 * b + 2]);
                if (d < radius && d < distance[b]) {
                    distance[b] = d;
                    next.push(b);
                }
            }
        }
        frontier = next;
    }
    return distance.map((d)=>Math.max(0, 1 - d / radius));
}
