import type { PortfolioView } from '@/api';
import {
  AppText,
  Card,
  DetailRow,
  Notice,
  ResourceView,
  Screen,
  SessionNotice,
} from '@/components';
import { HoldingCard } from '@/features/portfolio/HoldingCard';
import { dateTime, gain, money } from '@/format';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

/** Longer than a long weekend, when markets are closed and figures stay the same. */
const OLD_AFTER_MS = 4 * 24 * 60 * 60 * 1000;

export default function PortfolioScreen() {
  const { client } = usePairedSession();
  const resource = useResource(client.portfolio);
  return (
    <Screen title="Portfolio" isRefreshing={resource.isRefreshing} onRefresh={resource.refresh}>
      <SessionNotice />
      <ResourceView resource={resource}>
        {(portfolio) => (
          <Account
            portfolio={portfolio}
            isOld={
              resource.loadedAt !== null &&
              resource.loadedAt.getTime() - Date.parse(portfolio.as_of) > OLD_AFTER_MS
            }
          />
        )}
      </ResourceView>
    </Screen>
  );
}

function Account({ portfolio, isOld }: { portfolio: PortfolioView; isOld: boolean }) {
  const { as_of: asOf, holdings } = portfolio;
  return (
    <>
      {isOld && (
        <Notice tone="caution" title="These figures are old">
          At least one price is several days old. Your Mac may not have run, or a stock may have
          stopped trading.
        </Notice>
      )}
      <Card>
        <AppText variant="heading">Practice account</AppText>
        <DetailRow label="Total" value={money(portfolio.total_value)} />
        <DetailRow label="Cash" value={money(portfolio.cash)} />
        <DetailRow
          label="Gain or loss"
          value={gain(portfolio.unrealized_gain)}
          explanation="On what you hold now. It changes with prices until something is sold."
        />
        <AppText variant="small" tone="muted">
          As of {dateTime(asOf)}
        </AppText>
      </Card>
      {holdings.length === 0 && (
        <Card>
          <AppText variant="heading">No holdings</AppText>
          <AppText>Everything is in cash.</AppText>
        </Card>
      )}
      {holdings.map((holding) => (
        <HoldingCard key={holding.symbol} holding={holding} />
      ))}
    </>
  );
}
