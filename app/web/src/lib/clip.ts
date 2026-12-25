/** 切り出した区間。endFrame は含まない */
export interface Span {
  startFrame: number;
  endFrame: number;
}

/** 動画の時刻と、元の動画のコマの番号を行き来する。切り出した動画の k 番目は、startFrame + k のコマ。 */
export function frameAt(sec: number, fps: number, { startFrame, endFrame }: Span): number {
  return Math.min(endFrame - 1, startFrame + Math.floor(sec * fps + 0.01));
}
/** そのコマの表示時間の真ん中。端を指すと、隣のコマが出ることがある */
export const timeOf = (frame: number, fps: number, { startFrame }: Span) => (frame - startFrame + 0.5) / fps;
