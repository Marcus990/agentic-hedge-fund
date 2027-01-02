import { router } from 'expo-router';

import type { HoldingView, OtherHoldingView, PortfolioView } from '@/api';
import { AppText, List, ListRow, Section } from '@/components';
import { gain, shares, worth } from '@/format';

export function Holdings({ portfolio }: { portfolio: PortfolioView }) {
  const { holdings, other_holdings: others } = portfolio;
  return (
    <>
      {(holdings.length > 0 || others.length === 0) && (
        <Section title={others.length > 0 ? 'US holdings' : 'Holdings'}>
          {holdings.length === 0 && <AppText tone="muted">Nothing yet. It is all in cash.</AppText>}
          <List>
            {holdings.map((holding) => (
              <ListRow
                key={holding.symbol}
                badge={holding.symbol}
                title={holding.name ?? holding.symbol}
                detail={needsAttention(holding) ?? shares(holding.quantity)}
                value={worth(holding.market_value)}
                valueDetail={gain(holding.unrealized_gain)}
                valueTone={tone(holding.unrealized_gain)}
                onPress={() => open(holding.symbol)}
              />
            ))}
          </List>
        </Section>
      )}
      {others.length > 0 && (
        <Section title={others.every(isCanadian) ? 'Canadian holdings' : 'Other holdings'}>
          <List>
            {others.map((other, index) => (
              <OtherRow key={`${other.code}-${index}`} other={other} />
            ))}
          </List>
        </Section>
      )}
    </>
  );
}

function OtherRow({ other }: { other: OtherHoldingView }) {
  const { currency, market_value: value, unrealized_gain: change } = other;
  return (
    <ListRow
      badge={other.symbol}
      title={other.name}
      detail={newsAbout(other) ?? shares(other.quantity)}
      {...(value !== null && { value: worth(value, currency) })}
      {...(change !== null && { valueDetail: gain(change, currency), valueTone: tone(change) })}
      // The code names the market, because other companies may have the same symbol in the US.
      onPress={() => open(other.code)}
    />
  );
}

function open(symbol: string) {
  router.push({ pathname: '/holding/[symbol]', params: { symbol } });
}

function isCanadian({ currency }: OtherHoldingView) {
  return currency === 'CAD';
}

function needsAttention(holding: HoldingView) {
  if (holding.stopped_trading) return 'Stopped trading';
  return holding.review_reasons.length > 0 ? 'Worth another look' : newsAbout(holding);
}

/** Only news that matters. A steady holding needs no words. */
function newsAbout({ checkup }: HoldingView | OtherHoldingView) {
  return checkup === null || checkup.status === 'steady' ? null : checkup.headline;
}

function tone(change: string) {
  if (Number(change) === 0) return 'muted';
  return change.startsWith('-') ? 'danger' : 'gain';
}
