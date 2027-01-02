import type { OtherHoldingView } from '@/api';
import { AppText, Card, DetailRow } from '@/components';
import { CheckupCard } from '@/features/home/CheckupCard';
import { gain, money, percent, quantity, worth } from '@/format';

const KINDS: Record<OtherHoldingView['kind'], string> = {
  cdr: 'CDR',
  fund: 'Fund',
  stock: 'Stock',
  other: 'Other',
};

/** A holding that can only be traded in the moomoo app, such as a Canadian ETF. */
export function OtherHolding({ holding }: { holding: OtherHoldingView }) {
  const { currency, tracks } = holding;
  const inUsDollars = currency === 'USD' ? null : holding.us_dollar_value;
  return (
    <>
      <AppText variant="small" tone="muted">
        {[holding.symbol, KINDS[holding.kind], currency].join(' · ')}
      </AppText>
      {holding.market_value !== null && (
        <AppText variant="display" numberOfLines={1} adjustsFontSizeToFit>
          {worth(holding.market_value, currency)}
        </AppText>
      )}
      {inUsDollars !== null && (
        <AppText variant="small" tone="muted">
          About {worth(inUsDollars)}
        </AppText>
      )}
      {holding.checkup !== null && <CheckupCard checkup={holding.checkup} />}
      <Card>
        {holding.unrealized_gain !== null && (
          <DetailRow label="Since you bought it" value={gain(holding.unrealized_gain, currency)} />
        )}
        {holding.weight !== null && (
          <DetailRow label="Part of the account" value={percent(holding.weight)} />
        )}
        <DetailRow label="Shares" value={quantity(holding.quantity)} />
        {holding.average_cost !== null && (
          <DetailRow label="Average price paid" value={money(holding.average_cost, currency)} />
        )}
        {holding.market_price !== null && (
          <DetailRow label="Latest price" value={money(holding.market_price, currency)} />
        )}
        {tracks !== null && <DetailRow label="Follows" value={`${tracks} in the US`} />}
      </Card>
      {tracks !== null && (
        <AppText variant="small" tone="muted">
          Counts toward your limit for {tracks}.
        </AppText>
      )}
      <AppText variant="small" tone="muted">
        To buy or sell it, use the moomoo app.
        {tracks === null && ' The team has no news source for it yet.'}
      </AppText>
    </>
  );
}
