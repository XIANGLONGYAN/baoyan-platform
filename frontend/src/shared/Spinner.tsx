import './spinner.css';

/** Small loading indicator. It stays invisible for `delay` ms so that quick loads show nothing. */
export function Spinner({ delay = 0 }: { delay?: number }) {
  return <div className="spinner" role="status" style={{ animationDelay: `${delay}ms` }}>
    <span className="spinner-ring" aria-hidden="true" />
    <span className="sr-only">正在加载</span>
  </div>;
}
