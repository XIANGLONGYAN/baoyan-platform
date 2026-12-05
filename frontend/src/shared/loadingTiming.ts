export const LOADING_DELAY = 400;
export const LOADING_MIN_DURATION = 400;

/** Hold slow lazy imports through the minimum fallback display, including failures. */
export async function withLoadingDelay<T>(load: () => Promise<T>): Promise<T> {
  const started = performance.now();
  try { return await load(); }
  finally {
    const elapsed = performance.now() - started;
    if (elapsed >= LOADING_DELAY && elapsed < LOADING_DELAY + LOADING_MIN_DURATION) {
      await new Promise(resolve => setTimeout(resolve, LOADING_DELAY + LOADING_MIN_DURATION - elapsed));
    }
  }
}
