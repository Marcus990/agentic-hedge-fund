import { useLocalSearchParams } from 'expo-router';

import { Screen, SessionNotice } from '@/components';
import { ClosePosition } from '@/features/portfolio/ClosePosition';

export default function PositionScreen() {
  const { symbol } = useLocalSearchParams<{ symbol: string }>();
  return (
    <Screen title={`Close ${symbol}`}>
      <SessionNotice />
      <ClosePosition symbol={symbol} />
    </Screen>
  );
}
