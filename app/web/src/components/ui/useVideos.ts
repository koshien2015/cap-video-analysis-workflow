import { useEffect, useState } from "react";

import type { Videos } from "../../../../shared/setup";
import { fetchVideos, messageOf } from "../../lib/api";

export function useVideos() {
  const [videos, setVideos] = useState<Videos["videos"] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let left = false;
    fetchVideos().then(
      (found) => !left && setVideos(found.videos),
      (e: unknown) => !left && setError(messageOf(e)),
    );
    return () => {
      left = true;
    };
  }, []);

  return { videos, error };
}

/** 「パスのコピー」は、前後に " を付ける。 */
export const plainPath = (text: string) => text.trim().replace(/^"(.*)"$/, "$1");
