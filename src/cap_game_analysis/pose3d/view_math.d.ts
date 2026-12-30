/** view_math.js の型。app のテストが使う。 */
export interface Angle {
  yaw: number;
  pitch: number;
}
export interface Clip {
  first: number;
  release: number | null;
  fps: number;
  count: number;
}
export declare const View3D: {
  VIEWS: Record<"back" | "front" | "side" | "top" | "oblique", Angle>;
  turn(point: [number, number, number], angle: Angle): [number, number, number];
  frameAt(mediaTime: number, fps: number, count: number): number;
  seekTime(k: number, fps: number): number;
  paired(k: number, a: Clip, b: Clip): number | null;
  torso(joints: ((number[] | null)[] | null)[], neck: number): number | null;
};
