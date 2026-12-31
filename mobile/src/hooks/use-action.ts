import { useCallback, useRef, useState } from 'react';

interface Action<A extends unknown[]> {
  run: (...args: A) => void;
  isBusy: boolean;
  /** A message to show, or null. */
  error: string | null;
}

/** Runs something the person asked for, once at a time, and keeps its error to show. */
export function useAction<A extends unknown[]>(action: (...args: A) => Promise<void>): Action<A> {
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // State updates arrive late, so a fast second tap is stopped by this instead.
  const isRunning = useRef(false);

  const run = useCallback(
    (...args: A) => {
      if (isRunning.current) return;
      isRunning.current = true;
      setIsBusy(true);
      setError(null);
      action(...args)
        .catch((reason: unknown) => setError(messageOf(reason)))
        .finally(() => {
          isRunning.current = false;
          setIsBusy(false);
        });
    },
    [action],
  );
  return { run, isBusy, error };
}

export function messageOf(reason: unknown): string {
  return reason instanceof Error ? reason.message : 'Something went wrong. Try again.';
}
