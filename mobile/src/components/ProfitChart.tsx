import { StyleSheet, View } from 'react-native';

import type { YearlyAmount } from '@/api';
import { shortMoney } from '@/format';
import { space, useColors } from '@/theme';

import { AppText } from './AppText';

const HEIGHT = 96;
const SMALLEST = 2;

/** Profit in each year, with losses below the line. Each amount is also written out. */
export function ProfitChart({ years }: { years: readonly YearlyAmount[] }) {
  const colors = useColors();
  const highest = Math.max(0, ...years.map(({ amount }) => amount));
  const lowest = Math.min(0, ...years.map(({ amount }) => amount));
  const scale = HEIGHT / (highest - lowest || 1);
  return (
    <View style={styles.chart}>
      {years.map(({ year_ends_on: end, amount }) => {
        const isLoss = amount < 0;
        const year = end.slice(0, 4);
        const height = Math.max(Math.abs(amount) * scale, SMALLEST);
        return (
          <View
            key={end}
            accessible
            accessibilityLabel={`${year}: ${isLoss ? 'loss' : 'profit'} of ${shortMoney(Math.abs(amount))}`}
            style={styles.year}
          >
            <AppText
              variant="small"
              tone={isLoss ? 'danger' : 'text'}
              numberOfLines={1}
              adjustsFontSizeToFit
              style={styles.amount}
            >
              {shortMoney(amount)}
            </AppText>
            <View style={styles.plot}>
              <View
                style={[
                  styles.bar,
                  {
                    height,
                    top: isLoss ? highest * scale : highest * scale - height,
                    backgroundColor: isLoss ? colors.danger : colors.gain,
                  },
                ]}
              />
            </View>
            <AppText variant="small" tone="muted">
              {year}
            </AppText>
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  chart: { flexDirection: 'row', gap: space.sm },
  year: { flex: 1, alignItems: 'center', gap: space.xs },
  amount: { fontSize: 12, fontVariant: ['tabular-nums'] },
  plot: { height: HEIGHT + SMALLEST, alignSelf: 'stretch' },
  bar: { position: 'absolute', left: '12%', right: '12%', borderRadius: 4 },
});
