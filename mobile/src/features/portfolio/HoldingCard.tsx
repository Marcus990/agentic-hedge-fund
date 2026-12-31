import type { HoldingView } from '@/api';
import { AppText, Card, DetailRow } from '@/components';
import { gain, money, percent, quantity } from '@/format';

export function HoldingCard({ holding }: { holding: HoldingView }) {
  const isFund = holding.kind === 'etf';
  return (
    <Card>
      <AppText variant="heading">{holding.symbol}</AppText>
      <AppText variant="small" tone="muted">
        {isFund ? 'Fund that holds many companies (ETF)' : 'Stock of one company'}
        {holding.sector !== null && ` · ${holding.sector}`}
      </AppText>
      <DetailRow label="Worth" value={money(holding.market_value)} />
      <DetailRow label="Part of the account" value={percent(holding.weight)} />
      <DetailRow label="Since you bought it" value={gain(holding.unrealized_gain)} />
      <DetailRow label="Shares" value={quantity(holding.quantity)} />
      <DetailRow label="Average price paid" value={money(holding.average_cost)} />
      <DetailRow label="Price in this update" value={money(holding.market_price)} />
    </Card>
  );
}
