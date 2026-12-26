/**
 * リリースから捕球までに、投捕間の長さをちょうど飛んだとみなした平均球速（km/h）。
 * 直したその場で出すため、Python の mean_speed.py の average_kmh と同じ式を持つ。変えるときは両方を直す。
 */
export function meanSpeed(
  release: number,
  caught: number,
  fps: number,
  distanceM: number,
  [low, high]: [number, number],
): number | null {
  if (caught <= release) return null;
  const kmh = (distanceM / ((caught - release) / fps)) * 3.6;
  return kmh >= low && kmh <= high ? Math.round(kmh * 10) / 10 : null;
}
