import { memo } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, { useAnimatedStyle, type SharedValue } from 'react-native-reanimated';

import { useColors } from '@/theme';

import type { MapEdge, Point } from './layout';

const DOT = 5;
const OPACITY = { live: 0.9, carried: 0.45, quiet: 0.16 } as const;
const DOTS = { live: 3, carried: 1, quiet: 0 } as const;

interface FlowLineProps {
  edge: MapEdge;
  /** Runs from 0 to 1 again and again. Left out when the phone asks for less motion. */
  clock: SharedValue<number> | null;
  /** Keeps the lines from pulsing all at once. */
  phase: number;
}

/** A thin curve with dots that travel along it while it carries something. */
export const FlowLine = memo(function FlowLine({ edge, clock, phase }: FlowLineProps) {
  const colors = useColors();
  const { points, flow, kind } = edge;
  const color = flow === 'quiet' ? colors.muted : kind === 'data' ? colors.flow : colors.accent;
  const count = DOTS[flow];
  return (
    <>
      <View style={[StyleSheet.absoluteFill, { opacity: OPACITY[flow] }]}>
        {points.slice(1).map((point, index) => (
          <Segment key={index} from={points[index]!} to={point} color={color} />
        ))}
      </View>
      {clock !== null &&
        Array.from({ length: count }, (_, index) => (
          <Dot
            key={index}
            points={points}
            clock={clock}
            phase={phase + index / count}
            color={color}
          />
        ))}
    </>
  );
});

function Segment({ from, to, color }: { from: Point; to: Point; color: string }) {
  const [dx, dy] = [to.x - from.x, to.y - from.y];
  // Slightly longer than the gap, so that no joint shows.
  const length = Math.hypot(dx, dy) + 0.75;
  return (
    <View
      style={[
        styles.segment,
        {
          width: length,
          left: (from.x + to.x - length) / 2,
          top: (from.y + to.y - styles.segment.height) / 2,
          backgroundColor: color,
          transform: [{ rotate: `${Math.atan2(dy, dx)}rad` }],
        },
      ]}
    />
  );
}

interface DotProps {
  points: readonly Point[];
  clock: SharedValue<number>;
  phase: number;
  color: string;
}

function Dot({ points, clock, phase, color }: DotProps) {
  const xs = points.map(({ x }) => x - DOT / 2);
  const ys = points.map(({ y }) => y - DOT / 2);
  const place = useAnimatedStyle(() => {
    const t = (clock.value + phase) % 1;
    const at = t * (xs.length - 1);
    const index = Math.min(Math.floor(at), xs.length - 2);
    const rest = at - index;
    return {
      opacity: Math.min(1, t * 8, (1 - t) * 8),
      transform: [
        { translateX: xs[index]! + (xs[index + 1]! - xs[index]!) * rest },
        { translateY: ys[index]! + (ys[index + 1]! - ys[index]!) * rest },
      ],
    };
  });
  return (
    <Animated.View style={[styles.dot, { backgroundColor: color, shadowColor: color }, place]} />
  );
}

const styles = StyleSheet.create({
  segment: { position: 'absolute', height: 1.5 },
  dot: {
    position: 'absolute',
    left: 0,
    top: 0,
    width: DOT,
    height: DOT,
    borderRadius: DOT / 2,
    shadowOpacity: 0.9,
    shadowRadius: 4,
    shadowOffset: { width: 0, height: 0 },
  },
});
