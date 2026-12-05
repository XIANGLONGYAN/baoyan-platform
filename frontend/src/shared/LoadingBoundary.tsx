import { Suspense, useLayoutEffect, useState, type ReactNode } from 'react';
import { Loading } from './Loading';

function Pending({ onChange }: { onChange: (pending: boolean) => void }) {
  useLayoutEffect(() => {
    onChange(true);
    return () => onChange(false);
  }, [onChange]);
  return null;
}

/** Keep the loader mounted after Suspense resolves so its minimum duration is real. */
export function LoadingBoundary({ children }: { children: ReactNode }) {
  const [pending, setPending] = useState(false);
  const [visible, setVisible] = useState(false);
  return <>
    <Loading active={pending} onVisibilityChange={setVisible} />
    <div className="loading-boundary-content" hidden={pending || visible} aria-busy={pending || undefined}>
      <Suspense fallback={<Pending onChange={setPending} />}>{children}</Suspense>
    </div>
  </>;
}
