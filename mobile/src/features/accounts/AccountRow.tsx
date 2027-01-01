import { StyleSheet, View } from 'react-native';

import { IconButton, ListRow } from '@/components';
import { gain, money } from '@/format';
import { space } from '@/theme';

import type { AccountFigures } from './load-figures';

interface AccountRowProps {
  figures: AccountFigures;
  isShown: boolean;
  onOpen: () => void;
  onManage: () => void;
}

/** Tapping the row opens the account. The button next to it opens its settings. */
export function AccountRow({ figures, isShown, onOpen, onManage }: AccountRowProps) {
  const { account, portfolio, problem } = figures;
  const change = portfolio?.unrealized_gain ?? '0';
  const hasChange = Number(change) !== 0;
  return (
    <View style={styles.row}>
      <View style={styles.main}>
        <ListRow
          title={account.name}
          detail={problem ?? describe(figures, isShown)}
          value={portfolio === null ? '—' : money(portfolio.total_value)}
          {...(hasChange && {
            valueDetail: gain(change),
            valueTone: change.startsWith('-') ? 'danger' : 'gain',
          })}
          onPress={onOpen}
        />
      </View>
      <IconButton symbol="ellipsis" label={`Manage ${account.name}`} onPress={onManage} />
    </View>
  );
}

function describe({ portfolio }: AccountFigures, isShown: boolean): string {
  const count = (portfolio?.holdings.length ?? 0) + (portfolio?.other_holdings.length ?? 0);
  const holds = count === 0 ? 'No holdings' : `${count} holding${count === 1 ? '' : 's'}`;
  return isShown ? `${holds} · On Home now` : holds;
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  main: { flex: 1 },
});
