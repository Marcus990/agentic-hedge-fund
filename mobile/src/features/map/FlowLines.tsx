import { useEffect } from 'react';
import { View } from 'react-native';
import {
  cancelAnimation,
  Easing,
  useReducedMotion,
  useSharedValue,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';

import { FlowLine } from './FlowLine';
import type { MapEdge } from './layout';

const LIVE_MS = 1_800;
/** Slow, so that the last run looks like history and not like work. */
const REPLAY_MS = 5_000;
/** Spreads the dots of neighbouring lines evenly. */
const GOLDEN = 0.618;

/** All lines of a map. They lie behind the boxes and ignore taps. */
export function FlowLines({ edges, isLive }: { edges: readonly MapEdge[]; isLive: boolean }) {
  const clock = useClock(isLive ? LIVE_MS : REPLAY_MS);
  return (
    <View pointerEvents="none">
      {edges.map((edge, index) => (
        <FlowLine key={edge.id} edge={edge} clock={clock} phase={(index * GOLDEN) % 1} />
      ))}
    </View>
  );
}

function useClock(duration: number) {
  const isStill = useReducedMotion();
  const clock = useSharedValue(0);
  useEffect(() => {
    if (isStill) return;
    clock.value = 0;
    clock.value = withRepeat(withTiming(1, { duration, easing: Easing.linear }), -1);
    return () => cancelAnimation(clock);
  }, [clock, duration, isStill]);
  return isStill ? null : clock;
}
