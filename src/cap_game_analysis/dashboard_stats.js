// アプリ（app/web）と、1ファイルの HTML の両方が使う。HTML へは export を外して埋め込む。
// 絞り込みと集計。画面の描画には触れず、同じ入力なら同じ答えを返す。
export const Stats = (() => {
  const UNTYPED = "球種未入力";
  const typeOf = p => p.type || UNTYPED;

  const filterPitches = (pitches, f) => pitches.filter(p =>
    (!f.pitcher || p.pitcher === f.pitcher) && (!f.game || p.game === f.game) &&
    (!f.type || typeOf(p) === f.type) && (!f.side || p.side === f.side));

  const ratio = (pitches, within, hit) => {
    const base = pitches.filter(within);
    return [base.filter(hit).length, base.length];
  };

  // どれも [分子, 分母]。分からない球は分母に入れない
  const summarize = pitches => ({
    count: pitches.length,
    zone: ratio(pitches, p => p.inZone !== null, p => p.inZone),
    whiff: ratio(pitches, p => p.swung === true, p => p.whiff),
    ball: ratio(pitches, p => p.ball !== null, p => p.ball),
    hit: ratio(pitches, p => p.inPlay, p => p.hit),
  });

  // 測った球だけの平均と最高。何球のうち何球で測れたかを、必ず一緒に出す。
  // speed はスピードガンの初速、meanSpeed は映像から求めた平均で、混ぜて集計しない
  const speeds = (pitches, key = "speed") => {
    const known = pitches.map(p => p[key] ?? null).filter(v => v !== null);
    return { of: [known.length, pitches.length],
      mean: known.length ? known.reduce((a, b) => a + b, 0) / known.length : null, max: known.length ? Math.max(...known) : null };
  };

  // 割合の95%の範囲（ウィルソンの方法）
  const wilson = (a, n) => {
    if (!n) return null;
    const z = 1.96, p = a / n, d = 1 + z * z / n;
    const mid = (p + z * z / (2 * n)) / d, half = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d;
    return [Math.max(0, mid - half), Math.min(1, mid + half)];
  };

  const median = values => {
    const v = [...values].sort((a, b) => a - b), m = v.length >> 1;
    return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
  };

  // 8割以上の球がある時刻だけで、中央の軌道を作る。球が入れ替わる端で線が折れるのを防ぐ
  const medianCurve = curves => {
    const at = new Map();
    curves.forEach(c => c.forEach(([t, x, z]) => at.set(t, [...(at.get(t) || []), [x, z]])));
    return [...at].filter(([, v]) => v.length >= curves.length * .8).sort((a, b) => a[0] - b[0])
      .map(([t, v]) => [t, median(v.map(p => p[0])), median(v.map(p => p[1]))]);
  };

  return { UNTYPED, typeOf, filterPitches, summarize, speeds, wilson, median, medianCurve };
})();
