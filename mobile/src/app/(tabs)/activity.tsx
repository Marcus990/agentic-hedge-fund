import {
  AppText,
  Button,
  Card,
  DetailRow,
  Notice,
  ResourceView,
  Screen,
  SessionNotice,
} from '@/components';
import { ActivityCard } from '@/features/activity/ActivityCard';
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
              <AppText variant="heading">Trades</AppText>
              <DetailRow label="Last 7 days" value={String(counts.last_7_days)} />
              <DetailRow
                label="Last 365 days"
                value={String(counts.last_365_days)}
                explanation="Fewer is better. Fees add up, and very frequent trading in a real TFSA can be taxed."
              />
            </Card>
            {page?.items.length === 0 && (
              <Card>
                <AppText>Nothing has happened yet. Your decisions will be listed here.</AppText>
              </Card>
            )}
            {page?.items.map((item) => (
              <ActivityCard key={item.id} item={item} />
            ))}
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
