import { useEffect } from 'react';

export interface HomeIntroProps { onComplete: () => void }
/** No overlay or animation in the foundation. Caller decides whether to mount it. */
export function HomeIntro({ onComplete }: HomeIntroProps) {
  useEffect(() => { onComplete(); }, [onComplete]);
  return null;
}
