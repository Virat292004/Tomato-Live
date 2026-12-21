// Locate the closest point on the road, including between recorded vertices.
export function remainingRoad(path, location) {
  if (!location || path.length < 2) return path;
  const scale = Math.cos((location.lat * Math.PI) / 180);
  let best = Infinity,
    segment = 0;
  for (let i = 1; i < path.length; i++) {
    const a = path[i - 1],
      b = path[i];
    const x = (b.lng - a.lng) * scale,
      y = b.lat - a.lat;
    const dx = (location.lng - a.lng) * scale,
      dy = location.lat - a.lat;
    const t = Math.min(
      1,
      Math.max(0, (dx * x + dy * y) / (x * x + y * y || 1)),
    );
    const error = Math.hypot(dx - t * x, dy - t * y);
    if (error < best) {
      best = error;
      segment = i;
    }
  }
  const end = path.at(-1);
  if (
    Math.hypot((end.lng - location.lng) * scale, end.lat - location.lat) <
    0.00001
  )
    return [];
  return [location, ...path.slice(segment)];
}
