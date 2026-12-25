import type { Videos } from "../../../../shared/setup";
import { setupHref } from "../../useRoute";
import ui from "./ui.module.css";
import { useVideos } from "./useVideos";

type Video = Videos["videos"][number];

const size = (bytes: number) => `${(bytes / 1024 ** 3).toFixed(1)} GB`;
const day = (sec: number) => new Date(sec * 1000).toLocaleDateString("ja-JP");

interface Props {
  path: string;
  onPick: (path: string) => void;
  /** 登録済みの動画も選べるようにする試合（動画を動かしたとき） */
  own?: string;
}

/** フォルダにある動画から選ぶか、場所を貼る。 */
export function VideoPicker({ path, onPick, own }: Props) {
  const { videos, error } = useVideos();
  const owner = (video: Video) => (video.game && video.game !== own ? video.game : null);
  return (
    <>
      {error && <p role="alert">{error}</p>}
      {!videos && !error && <p role="status">動画を探しています…</p>}
      {videos && videos.length > 0 && (
        <div className={ui.scroll}>
          <table className={ui.table}>
            <thead>
              <tr>
                <th scope="col">動画</th>
                <th scope="col">大きさ</th>
                <th scope="col">更新した日</th>
              </tr>
            </thead>
            <tbody>
              {videos.map((video) => (
                <tr key={video.path} className={video.path === path ? ui.on : undefined}>
                  <td>
                    {owner(video) ? (
                      <>
                        {video.name}（<a href={setupHref(owner(video) ?? "")}>{owner(video)}</a> で登録済み）
                      </>
                    ) : (
                      <label>
                        <input
                          type="radio"
                          name="video"
                          checked={video.path === path}
                          onChange={() => onPick(video.path)}
                        />{" "}
                        {video.name}
                      </label>
                    )}
                  </td>
                  <td>{size(video.bytes)}</td>
                  <td>{day(video.modified)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {videos?.length === 0 && <p>このツールのフォルダには動画がありません。下に場所を貼ってください。</p>}
      <label className={ui.field}>
        ほかのフォルダの動画は、場所を貼る（エクスプローラーで動画を右クリックして「パスのコピー」）
        <input value={path} onChange={(e) => onPick(e.target.value)} autoComplete="off" spellCheck={false} />
      </label>
    </>
  );
}
