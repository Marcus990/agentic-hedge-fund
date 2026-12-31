import type { ReactNode } from 'react';
import { ActivityIndicator } from 'react-native';

import { dateTime } from '@/format';
import type { Resource } from '@/hooks/use-resource';
import { useColors } from '@/theme';

import { Button } from './Button';
import { Notice } from './Notice';

/** Loading, failure, old data and fresh data look the same on every screen. */
export function ResourceView<T>({
  resource: { data, error, loadedAt, refresh, isRefreshing },
  children,
}: {
  resource: Resource<T>;
  children: (data: T) => ReactNode;
}) {
  const colors = useColors();
  const isRefused = error?.kind === 'refused';
  return (
    <>
      {error !== null && (
        <Notice
          tone="caution"
          title={
            data !== null && loadedAt !== null
              ? `Not up to date. Loaded ${dateTime(loadedAt.toISOString())}`
              : isRefused
                ? 'Not available'
                : 'No connection to your Mac'
          }
        >
          {error.message}
        </Notice>
      )}
      {data !== null && children(data)}
      {data === null && error === null && (
        <ActivityIndicator accessibilityLabel="Loading" color={colors.muted} size="large" />
      )}
      {error !== null && (
        <Button label="Try again" kind="secondary" busy={isRefreshing} onPress={refresh} />
      )}
    </>
  );
}
