export interface CurvePoint {
  x: number;
  y: number;
}

export interface CubicSegment {
  p1x: number;
  p1y: number;
  cp1x: number;
  cp1y: number;
  cp2x: number;
  cp2y: number;
  p2x: number;
  p2y: number;
}

/**
 * Fritsch–Carlson monotone cubic Hermite segments (equivalent to D3 monotoneX).
 * Optionally clamps interior control points against a lower boundary curve
 * (remembering SVG Y grows downward, so smaller Y = higher value) to guarantee
 * zero overlap between adjacent stacked bands via the Bezier convex-hull property.
 */
export function computeMonotoneSegments(
  points: CurvePoint[],
  floorSegments?: CubicSegment[],
): CubicSegment[] {
  const count = points.length;
  if (count < 2) return [];

  const dx = new Array<number>(count - 1);
  const slopes = new Array<number>(count - 1);
  for (let i = 0; i < count - 1; i += 1) {
    dx[i] = points[i + 1].x - points[i].x || 1;
    slopes[i] = (points[i + 1].y - points[i].y) / dx[i];
  }

  const tangents = new Array<number>(count);
  tangents[0] = slopes[0];
  tangents[count - 1] = slopes[count - 2];
  for (let i = 1; i < count - 1; i += 1) {
    const s0 = slopes[i - 1];
    const s1 = slopes[i];
    if (s0 * s1 <= 0) {
      tangents[i] = 0;
    } else {
      const w1 = 2 * dx[i] + dx[i - 1];
      const w2 = dx[i] + 2 * dx[i - 1];
      tangents[i] = (w1 + w2) / (w1 / s0 + w2 / s1);
    }
  }

  const segments: CubicSegment[] = [];
  for (let i = 0; i < count - 1; i += 1) {
    const p1 = points[i];
    const p2 = points[i + 1];
    const step = dx[i] / 3;
    let cp1y = p1.y + tangents[i] * step;
    let cp2y = p2.y - tangents[i + 1] * step;
    const floor = floorSegments?.[i];
    if (floor) {
      cp1y = Math.min(cp1y, floor.cp1y);
      cp2y = Math.min(cp2y, floor.cp2y);
    }
    segments.push({
      p1x: p1.x,
      p1y: p1.y,
      cp1x: p1.x + step,
      cp1y,
      cp2x: p2.x - step,
      cp2y,
      p2x: p2.x,
      p2y: p2.y,
    });
  }
  return segments;
}

export function segmentsToPath(segments: CubicSegment[]): string {
  if (!segments.length) return "";
  let path = `M ${segments[0].p1x.toFixed(2)} ${segments[0].p1y.toFixed(2)}`;
  for (const s of segments) {
    path += ` C ${s.cp1x.toFixed(2)} ${s.cp1y.toFixed(2)}, ${s.cp2x.toFixed(2)} ${s.cp2y.toFixed(2)}, ${s.p2x.toFixed(2)} ${s.p2y.toFixed(2)}`;
  }
  return path;
}

export function reverseSegmentsToPath(segments: CubicSegment[]): string {
  if (!segments.length) return "";
  const last = segments.at(-1)!;
  let path = `L ${last.p2x.toFixed(2)} ${last.p2y.toFixed(2)}`;
  for (let i = segments.length - 1; i >= 0; i -= 1) {
    const s = segments[i];
    path += ` C ${s.cp2x.toFixed(2)} ${s.cp2y.toFixed(2)}, ${s.cp1x.toFixed(2)} ${s.cp1y.toFixed(2)}, ${s.p1x.toFixed(2)} ${s.p1y.toFixed(2)}`;
  }
  return path;
}

export function activeBoundaryPath(
  segments: CubicSegment[],
  values: number[],
): string {
  let path = "";
  let drawing = false;
  for (let i = 0; i < segments.length; i += 1) {
    const active = (values[i] ?? 0) > 0 || (values[i + 1] ?? 0) > 0;
    if (!active) {
      drawing = false;
      continue;
    }
    const s = segments[i];
    if (!drawing) {
      path += `M ${s.p1x.toFixed(2)} ${s.p1y.toFixed(2)} `;
      drawing = true;
    }
    path += `C ${s.cp1x.toFixed(2)} ${s.cp1y.toFixed(2)}, ${s.cp2x.toFixed(2)} ${s.cp2y.toFixed(2)}, ${s.p2x.toFixed(2)} ${s.p2y.toFixed(2)} `;
  }
  return path.trim();
}

export function buildMonotonePath(points: CurvePoint[]): string {
  const count = points.length;
  if (!count) return "";
  if (count === 1)
    return `M ${points[0].x.toFixed(2)} ${points[0].y.toFixed(2)}`;
  return segmentsToPath(computeMonotoneSegments(points));
}
