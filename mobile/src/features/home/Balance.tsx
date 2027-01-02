import { StyleSheet, View } from 'react-native';

import type { PortfolioView } from '@/api';
import { AppText, Notice } from '@/components';
import { dateTime, gain, worth } from '@/format';
import { space } from '@/theme';

/** Longer than a long weekend, when markets are closed and figures stay the same. */
const OLD_AFTER_MS = 4 * 24 * 60 * 60 * 1000;

interface BalanceProps {
  portfolio: PortfolioView | null;
  loadedAt: Date | null;
  /** Why there are no figures, if moomoo is the reason. */
  problem: string | null;
}

export function Balance({ portfolio, loadedAt, problem }: BalanceProps) {
  if (portfolio === null) {
    return problem !== null ? (
      <Notice tone="caution" title="No figures from moomoo">
        {problem}
      </Notice>
    ) : (
      <Notice tone="info" title="No account figures yet">
        They appear after the next run on your Mac.
      </Notice>
    );
  }
  const { as_of: asOf, total_value: total, unrealized_gain: change, cash } = portfolio;
  const isInvested = portfolio.holdings.length + portfolio.other_holdings.length > 0;
  const isOld = loadedAt !== null && loadedAt.getTime() - Date.parse(asOf) > OLD_AFTER_MS;
  const tone = change.startsWith('-') ? 'danger' : 'gain';
  return (
    <>
      <View style={styles.balance}>
        <AppText variant="display" numberOfLines={1} adjustsFontSizeToFit>
          {worth(total)}
        </AppText>
        {isInvested && (
          <AppText variant="strong" tone={Number(change) === 0 ? 'muted' : tone}>
            {gain(change)}
          </AppText>
        )}
        <AppText variant="small" tone="muted">
          {worth(cash)} in cash · {dateTime(asOf)}
        </AppText>
      </View>
      {isOld && (
        <Notice tone="caution" title="These figures are old">
          Your Mac may not have run, or a stock may have stopped trading.
        </Notice>
      )}
    </>
  );
}

const styles = StyleSheet.create({ balance: { gap: space.xs, paddingVertical: space.sm } });
