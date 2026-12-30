// 3Dの見比べページの計算。ページ（view.html）に埋め込み、app の vitest で確かめる。
export const View3D = {
  // yaw は縦の軸、pitch は横の軸の回転。座標は x が画像の右、y が下、z がカメラから奥
  VIEWS: {
    back: { yaw: 0, pitch: 0 }, front: { yaw: Math.PI, pitch: 0 }, side: { yaw: Math.PI / 2, pitch: 0 },
    top: { yaw: 0, pitch: Math.PI / 2 }, oblique: { yaw: Math.PI / 4, pitch: Math.PI / 9 },
  },
  /** 画面の右、画面の下、画面の奥 */
  turn([x, y, z], { yaw, pitch }) {
    const u = x * Math.cos(yaw) + z * Math.sin(yaw), w = -x * Math.sin(yaw) + z * Math.cos(yaw);
    return [u, y * Math.cos(pitch) - w * Math.sin(pitch), y * Math.sin(pitch) + w * Math.cos(pitch)];
  },
  frameAt(mediaTime, fps, count) {
    return Math.min(count - 1, Math.max(0, Math.round(mediaTime * fps)));
  },
  seekTime(k, fps) {
    return (k + 0.5) / fps;
  },
  /** a の k 番目のコマと、リリースからの秒が同じ b のコマ。範囲の外とリリースが無い球は null */
  paired(k, a, b) {
    if (a.release === null || b.release === null) return null;
    const at = b.release - b.first + Math.round(((k + a.first - a.release) / a.fps) * b.fps);
    return at >= 0 && at < b.count ? at : null;
  },
  /** 骨盤から首までの長さの中央値 */
  torso(joints, neck) {
    const found = joints.flatMap((f) => (f && f[neck] ? [Math.hypot(...f[neck])] : [])).sort((p, q) => p - q);
    return found.length ? found[found.length >> 1] : null;
  },
};
