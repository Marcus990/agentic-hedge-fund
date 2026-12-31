import { router } from 'expo-router';

import type { HoldingView } from '@/api';
import { AppText, Button, Card, DetailRow, Notice } from '@/components';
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
      {holding.review_reasons.length > 0 && (
        <Notice tone="info" title="Worth another look">
          {holding.review_reasons.map((reason, index) => (
            <AppText key={index}>• {reason}</AppText>
          ))}
          <AppText variant="small" tone="muted">
            This is not advice to sell.
          </AppText>
        </Notice>
      )}
      <DetailRow label="Worth" value={money(holding.market_value)} />
      <DetailRow label="Part of the account" value={percent(holding.weight)} />
      <DetailRow label="Since you bought it" value={gain(holding.unrealized_gain)} />
      <DetailRow label="Shares" value={quantity(holding.quantity)} />
      <DetailRow label="Average price paid" value={money(holding.average_cost)} />
      <DetailRow label="Price in this update" value={money(holding.market_price)} />
      {holding.stopped_trading ? (
        <Button
          label={`Close ${holding.symbol}…`}
          kind="secondary"
          hint="For a company that was bought or left the exchange. Asks for Face ID later"
          onPress={() => router.push(`/position/${encodeURIComponent(holding.symbol)}`)}
        />
      ) : (
        <Button
          label={`Sell ${holding.symbol}…`}
          kind="secondary"
          hint="Asks how many shares. Nothing is sold until you approve it"
          onPress={() => router.push(`/sell/${encodeURIComponent(holding.symbol)}`)}
        />
      )}
    </Card>
  );
}
