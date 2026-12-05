import { useEffect, useRef } from 'react';

export interface HomeIntroProps { onComplete: () => void }
/** No overlay or animation in the foundation. Caller decides whether to mount it. */
export function HomeIntro({ onComplete }: HomeIntroProps) {
  const completed = useRef(false);
  useEffect(() => { if (!completed.current) { completed.current = true; onComplete(); } }, [onComplete]);
  return null;
}
