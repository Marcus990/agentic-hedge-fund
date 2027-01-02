import { useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import type { TeamActivity } from '@/api';
import { AppText } from '@/components';
import { space } from '@/theme';

import { describe } from './describe';
import { FlowLines } from './FlowLines';
import type { NodeId } from './graph';
import { BETWEEN, layOut } from './layout';
import { MapBox } from './MapBox';

const COLUMNS = ['Data', 'Desks', 'Decision'];

interface AgentMapProps {
  team: TeamActivity;
  onSelect: (id: NodeId) => void;
}

/** The whole team on one screen: data on the left, the decision on the right. */
export function AgentMap({ team, onSelect }: AgentMapProps) {
  const [width, setWidth] = useState(0);
  const map = useMemo(() => (width === 0 ? null : layOut(team, width)), [team, width]);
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
            <FlowLines edges={map.edges} isLive={team.outcome === 'running'} />
            {map.nodes.map((node) => (
              <MapBox
                key={node.id}
                node={node}
                box={map.box}
                {...describe(node.id, team)}
                onPress={() => onSelect(node.id)}
              />
            ))}
          </>
        )}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  map: { gap: space.sm },
  columns: { flexDirection: 'row', gap: BETWEEN },
  column: { flex: 1 },
});
