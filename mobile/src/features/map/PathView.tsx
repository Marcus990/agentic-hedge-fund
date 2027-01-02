import { useMemo, useState } from 'react';
import { StyleSheet, View } from 'react-native';

import type { TeamActivity } from '@/api';
import { AppText } from '@/components';
import { useColors } from '@/theme';

import { describe } from './describe';
import { FlowLines } from './FlowLines';
import type { NodeId } from './graph';
import { MapBox } from './MapBox';
import { layOutPath, PATH_HEIGHT, type MoreNode, type PathMap } from './path';

interface PathViewProps {
  team: TeamActivity;
  id: NodeId;
  onSelect: (id: NodeId) => void;
}

/** One box with all that leads to it and on from it. A tap moves on to another box. */
export function PathView({ team, id, onSelect }: PathViewProps) {
  const [width, setWidth] = useState(0);
  const map = useMemo(() => (width === 0 ? null : layOutPath(team, id, width)), [team, id, width]);
  return (
    <View
      testID="path-map"
      pointerEvents="box-none"
      onLayout={({ nativeEvent }) => setWidth(nativeEvent.layout.width)}
      style={styles.stage}
    >
      {map !== null && (
        <View pointerEvents="box-none" style={{ height: map.height }}>
          <FlowLines edges={map.edges} isLive={team.outcome === 'running'} />
          {map.nodes.map((node) => (
            <MapBox
              key={node.id}
              node={node}
              box={map.box}
              {...describe(node.id, team)}
              note={undefined}
              isSelected={node.id === id}
              onPress={() => onSelect(node.id)}
            />
          ))}
          {map.more.map((more) => (
            <More key={more.id} more={more} box={map.box} />
          ))}
        </View>
      )}
    </View>
  );
}

function More({ more: { count, center }, box }: { more: MoreNode; box: PathMap['box'] }) {
  const colors = useColors();
  return (
    <View
      style={[
        styles.more,
        {
          width: box.width,
          height: box.height,
          left: center.x - box.width / 2,
          top: center.y - box.height / 2,
          backgroundColor: colors.surface,
          borderColor: colors.border,
        },
      ]}
    >
      <AppText tone="muted" numberOfLines={1} maxFontSizeMultiplier={1.15} style={styles.count}>
        {`${count} more`}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  // Always as high as the highest path, so that the sheet below it stays in place.
  stage: { height: PATH_HEIGHT, justifyContent: 'center' },
  more: {
    position: 'absolute',
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: 12,
    borderWidth: 1,
    borderStyle: 'dashed',
  },
  count: { fontSize: 12, lineHeight: 14, fontWeight: '600' },
});
