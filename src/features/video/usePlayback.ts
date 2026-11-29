import { useEffect, useState } from 'react';

const STEP_MS = 125; // 8 frames per second of *playback*, independent of the clip's own frame rate

/** Frame position plus optional playback. Playback is started by the user, never automatically. */
export function usePlayback(total: number) {
  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(false);
  const last = Math.max(0, total - 1);

  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(() => {
      setPosition((current) => {
        if (current >= last) {
          setPlaying(false);
          return current;
        }
        return current + 1;
      });
    }, STEP_MS);
    return () => clearInterval(timer);
  }, [playing, last]);

  const seek = (next: number): void => {
    setPlaying(false);
    setPosition(Math.min(last, Math.max(0, next)));
  };
  const toggle = (): void => {
    if (!playing && position >= last) setPosition(0);
    setPlaying((value) => !value);
  };
  return { position: Math.min(position, last), playing, seek, toggle, last };
}
