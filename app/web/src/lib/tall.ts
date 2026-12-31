import type { CSSProperties } from "react";

/** 縦の映像を、形を変えずに画面の高さへ収めるための属性。広さは main.css の [data-tall] で決める。横の映像では何も足さない。 */
export function tall(size: readonly [number, number] | null, style?: CSSProperties) {
  if (!size || size[0] >= size[1]) return { style };
  return { "data-tall": true, style: { ...style, "--ratio": String(size[0] / size[1]) } as CSSProperties };
}
