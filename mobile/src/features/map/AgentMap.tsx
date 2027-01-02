import { router } from 'expo-router';
import { useEffect, useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import {
  cancelAnimation,
  Easing,
  useReducedMotion,
  useSharedValue,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';

import type { AgentRole, TeamActivity } from '@/api';
import { AppText } from '@/components';
import { AGENTS, sourceLabel } from '@/features/labels';
import { plural } from '@/format';
import { space } from '@/theme';

import { FlowLine } from './FlowLine';
import { BETWEEN, factsFrom, layOut, type MapNode } from './layout';
import { MapBox } from './MapBox';
import { AGENT_LOOKS, sourceLook } from './people';

const LIVE_MS = 1_800;
/** Slow, so that the last run looks like history and not like work. */
const REPLAY_MS = 5_000;
/** Spreads the dots of neighbouring lines evenly. */
const GOLDEN = 0.618;
const COLUMNS = ['Data', 'Agents', 'Decision'];

/** The whole team on one screen: data on the left, the decision on the right. */
export function AgentMap({ team }: { team: TeamActivity }) {
  const [width, setWidth] = useState(0);
  const map = useMemo(() => (width === 0 ? null : layOut(team, width)), [team, width]);
  const clock = useClock(team.outcome === 'running' ? LIVE_MS : REPLAY_MS);
  return (
    <View style={styles.map}>
      <View style={styles.columns}>
        {COLUMNS.map((name) => (
          <AppText key={name} variant="small" tone="muted" numberOfLines={1} style={styles.column}>
            {name}
          </AppText>
        ))}
      </View>
      <View
        testID="agent-map"
        onLayout={({ nativeEvent }) => setWidth(nativeEvent.layout.width)}
        style={{ height: map?.height }}
      >
        {map !== null && (
          <>
            <View pointerEvents="none">
              {map.edges.map((edge, index) => (
                <FlowLine key={edge.id} edge={edge} clock={clock} phase={(index * GOLDEN) % 1} />
              ))}
            </View>
            {map.nodes.map((node) => (
              <MapBox key={node.id} node={node} box={map.box} {...describe(node, team)} />
            ))}
          </>
        )}
      </View>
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

function describe({ id }: MapNode, team: TeamActivity) {
  if (id === 'rules') {
    return {
      title: 'Risk',
      name: 'Risk management, the rules that limit every order',
      symbol: 'checkmark.shield.fill' as const,
      onPress: () => router.push('/preferences'),
    };
  }
  if (id === 'you') {
    return {
      title: 'You decide',
      name: 'You, the chief investment officer, who approve or skip each idea',
      symbol: 'faceid' as const,
      onPress: () => router.navigate('/'),
    };
  }
  const [kind, key] = id.split(':') as ['source' | 'agent', string];
  if (kind === 'source') {
    const { short: title, symbol } = sourceLook(key);
    const onPress = () => router.push({ pathname: '/source/[source]', params: { source: key } });
    const facts = factsFrom(team, key);
    const note = facts === 0 ? undefined : plural(facts, 'fact');
    return { title, symbol, name: sourceLabel(key), note, onPress };
  }
  const role = key as AgentRole;
  const look = AGENT_LOOKS[role];
  const agent = team.agents.find((item) => item.agent === role);
  return {
    title: look?.short ?? AGENTS[role],
    symbol: look?.symbol ?? ('person.fill' as const),
    name: AGENTS[role],
    note: agent?.symbol ?? (agent?.accepted ? answers(role, agent.accepted) : undefined),
    onPress: () => router.push({ pathname: '/agent/[agent]', params: { agent: role } }),
  };
}

function answers(role: AgentRole, count: number): string {
  return role === 'portfolio_manager' ? plural(count, 'idea') : plural(count, 'answer');
}

const styles = StyleSheet.create({
  map: { gap: space.sm },
  columns: { flexDirection: 'row', gap: BETWEEN },
  column: { flex: 1 },
});
