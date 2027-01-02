import { router, useLocalSearchParams } from 'expo-router';
import { useCallback } from 'react';

import { useAccount } from '@/accounts';
import type { HoldingView } from '@/api';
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
import { CheckupCard } from '@/features/home/CheckupCard';
import { OtherHolding } from '@/features/home/OtherHolding';
import { gain, money, percent, quantity, worth } from '@/format';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function HoldingScreen() {
  const { symbol } = useLocalSearchParams<{ symbol: string }>();
  const { client } = usePairedSession();
  const { account } = useAccount();
  const resource = useResource(
    useCallback(() => client.portfolio(account.id), [client, account.id]),
  );
  const holding = resource.data?.holdings.find((item) => item.symbol === symbol);
  const other = resource.data?.other_holdings.find((item) => item.code === symbol);
  return (
    <Screen
      title={holding?.name ?? other?.name ?? symbol}
      isRefreshing={resource.isRefreshing}
      onRefresh={resource.refresh}
    >
      <SessionNotice />
      <ResourceView resource={resource}>
        {({ can_sell: canSell }) =>
          holding !== undefined ? (
            <Holding holding={holding} canSell={canSell} />
          ) : other !== undefined ? (
            <OtherHolding holding={other} />
          ) : (
            <AppText tone="muted">You do not hold {symbol}.</AppText>
          )
        }
      </ResourceView>
    </Screen>
  );
}

function Holding({ holding, canSell }: { holding: HoldingView; canSell: boolean }) {
  const { account } = useAccount();
  const { symbol } = holding;
  return (
    <>
      <AppText variant="small" tone="muted">
        {[symbol, holding.kind === 'etf' ? 'Fund' : 'Stock', holding.sector]
          .filter(Boolean)
          .join(' · ')}
      </AppText>
      <AppText variant="display" numberOfLines={1} adjustsFontSizeToFit>
        {worth(holding.market_value)}
      </AppText>
      {holding.review_reasons.length > 0 && (
        <Notice tone="info" title="Worth another look">
          {holding.review_reasons.map((reason, index) => (
            <AppText key={index}>{reason}</AppText>
          ))}
          <AppText variant="small" tone="muted">
            This is not advice to sell.
          </AppText>
        </Notice>
      )}
      {holding.checkup !== null && <CheckupCard checkup={holding.checkup} />}
      <Card>
        <DetailRow label="Since you bought it" value={gain(holding.unrealized_gain)} />
        <DetailRow label="Part of the account" value={percent(holding.weight)} />
        <DetailRow label="Shares" value={quantity(holding.quantity)} />
        <DetailRow label="Average price paid" value={money(holding.average_cost)} />
        <DetailRow label="Latest price" value={money(holding.market_price)} />
      </Card>
      {!canSell ? (
        <>
          <AppText variant="small" tone="muted">
            To sell it here, turn on real orders for this account. You can always use the moomoo
            app.
          </AppText>
          <Button
            label="Open account settings"
            kind="secondary"
            onPress={() => router.push({ pathname: '/account/[id]', params: { id: account.id } })}
          />
        </>
      ) : holding.stopped_trading ? (
        <Button
          label={`Close ${symbol}…`}
          kind="secondary"
          hint="For a company that was bought or left the exchange. Asks for Face ID later"
          onPress={() => router.push({ pathname: '/position/[symbol]', params: { symbol } })}
        />
      ) : (
        <Button
          label={`Sell ${symbol}…`}
          kind="secondary"
          hint="Asks how many shares. Nothing is sold until you approve it"
          onPress={() => router.push({ pathname: '/sell/[symbol]', params: { symbol } })}
        />
      )}
    </>
  );
}
