import {
  AppText,
  Button,
  Card,
  DetailRow,
  List,
  Notice,
  ResourceView,
  Screen,
  SessionNotice,
} from '@/components';
import { ActivityRow } from '@/features/activity/ActivityRow';
import { useActivity } from '@/features/activity/use-activity';

export default function ActivityScreen() {
  const { resource, page, older } = useActivity();
  return (
    <Screen title="Activity" isRefreshing={resource.isRefreshing} onRefresh={resource.refresh}>
      <SessionNotice />
      <ResourceView resource={resource}>
        {({ counts }) => (
          <>
            <Card>
              <DetailRow label="Trades in 7 days" value={String(counts.last_7_days)} />
              <DetailRow
                label="Trades in a year"
                value={String(counts.last_365_days)}
                explanation="Fewer is better. Frequent trading in a real TFSA can be taxed."
              />
            </Card>
            {page?.items.length === 0 && (
              <AppText tone="muted">Nothing yet. Your decisions will be listed here.</AppText>
            )}
            <List>
              {page?.items.map((item) => (
                <ActivityRow key={item.id} item={item} />
              ))}
            </List>
            {older.error !== null && (
              <Notice tone="caution" title="Older entries did not load">
                {older.error}
              </Notice>
            )}
            {page !== null && page.next_cursor !== null && (
              <Button
                label="Show older"
                kind="secondary"
                busy={older.isBusy}
                onPress={() => older.run()}
              />
            )}
          </>
        )}
      </ResourceView>
    </Screen>
  );
}
