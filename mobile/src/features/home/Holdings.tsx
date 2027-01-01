import { router } from 'expo-router';

import type { HoldingView } from '@/api';
import { AppText, List, ListRow, Section } from '@/components';
import { gain, money, quantity } from '@/format';

export function Holdings({ holdings }: { holdings: readonly HoldingView[] }) {
  return (
    <Section title="Holdings">
      {holdings.length === 0 && <AppText tone="muted">Nothing yet. It is all in cash.</AppText>}
      <List>
        {holdings.map((holding) => (
          <ListRow
            key={holding.symbol}
            badge={holding.symbol}
            title={holding.name ?? holding.symbol}
            detail={needsAttention(holding) ?? `${quantity(holding.quantity)} shares`}
            value={money(holding.market_value)}
            valueDetail={gain(holding.unrealized_gain)}
            valueTone={tone(holding.unrealized_gain)}
            onPress={() =>
              router.push({ pathname: '/holding/[symbol]', params: { symbol: holding.symbol } })
            }
          />
        ))}
      </List>
    </Section>
  );
}

function needsAttention({ stopped_trading: hasStopped, review_reasons: reasons }: HoldingView) {
  if (hasStopped) return 'Stopped trading';
  return reasons.length > 0 ? 'Worth another look' : null;
}

function tone(change: string) {
  if (Number(change) === 0) return 'muted';
  return change.startsWith('-') ? 'danger' : 'gain';
}
