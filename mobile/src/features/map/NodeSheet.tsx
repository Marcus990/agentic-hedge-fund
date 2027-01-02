import { router } from 'expo-router';
import { SymbolView } from 'expo-symbols';
import { useMemo, type ReactNode } from 'react';
import { Modal, PanResponder, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import Animated, {
  ReduceMotion,
  SlideInDown,
  useAnimatedStyle,
  useSharedValue,
  withTiming,
} from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import type { TeamActivity } from '@/api';
import {
  AppText,
  Button,
  Card,
  DetailRow,
  IconButton,
  List,
  ListRow,
  PrivacyShield,
  Section,
} from '@/components';
import { radius, space, useColors } from '@/theme';

import { describe } from './describe';
import { linksOf, statesOf, type NodeId } from './graph';
import { STATE_WORDS } from './MapBox';
import { PathView } from './PathView';
import { sourceLook } from './people';
import { Purpose } from './Purpose';

const RISE_MS = 280;
/** Dragged further than this, or flicked, the sheet closes. */
const FAR = 90;
const FAST = 0.9;

interface NodeSheetProps {
  team: TeamActivity;
  /** The box that was tapped last. It stays while the sheet fades away. */
  id: NodeId;
  isOpen: boolean;
  onSelect: (id: NodeId) => void;
  onClose: () => void;
}

/** Rises from the bottom with the purpose of one box. Its path stays in view above. */
export function NodeSheet({ team, id, isOpen, onSelect, onClose }: NodeSheetProps) {
  const colors = useColors();
  const insets = useSafeAreaInsets();
  return (
    <Modal visible={isOpen} transparent animationType="fade" onRequestClose={onClose}>
      <View style={[styles.screen, { paddingTop: insets.top + space.sm }]}>
        <Pressable
          testID="shade"
          accessible={false}
          onPress={onClose}
          style={[StyleSheet.absoluteFill, { backgroundColor: colors.background, opacity: 0.92 }]}
        />
        <View pointerEvents="box-none" style={styles.path}>
          <PathView team={team} id={id} onSelect={onSelect} />
        </View>
        <Sheet content={id} onClose={onClose} bottom={insets.bottom}>
          <Details team={team} id={id} onSelect={onSelect} onClose={onClose} />
        </Sheet>
      </View>
      <PrivacyShield />
    </Modal>
  );
}

interface SheetProps {
  /** Starts again from the top when this changes. */
  content: string;
  onClose: () => void;
  bottom: number;
  children: ReactNode;
}

function Sheet({ content, onClose, bottom, children }: SheetProps) {
  const colors = useColors();
  const offset = useSharedValue(0);
  const drag = useMemo(
    () =>
      PanResponder.create({
        onMoveShouldSetPanResponder: (_, { dx, dy }) => dy > 4 && dy > Math.abs(dx),
        onPanResponderMove: (_, { dy }) => offset.set(Math.max(0, dy)),
        onPanResponderRelease: (_, { dy, vy }) => {
          if (dy > FAR || vy > FAST) onClose();
          else offset.set(withTiming(0));
        },
        onPanResponderTerminate: () => offset.set(withTiming(0)),
      }),
    [offset, onClose],
  );
  const place = useAnimatedStyle(() => ({ transform: [{ translateY: offset.get() }] }));
  return (
    <Animated.View
      entering={SlideInDown.duration(RISE_MS).reduceMotion(ReduceMotion.System)}
      style={styles.rising}
    >
      <Animated.View
        accessibilityViewIsModal
        style={[
          styles.sheet,
          { backgroundColor: colors.background, borderColor: colors.border },
          place,
        ]}
      >
        <View testID="sheet-handle" {...drag.panHandlers} style={styles.grip}>
          <View style={[styles.handle, { backgroundColor: colors.raised }]} />
        </View>
        <ScrollView
          key={content}
          contentContainerStyle={[styles.content, { paddingBottom: bottom + space.md }]}
        >
          {children}
        </ScrollView>
      </Animated.View>
    </Animated.View>
  );
}

function Details({ team, id, onSelect, onClose }: Omit<NodeSheetProps, 'isOpen'>) {
  const colors = useColors();
  const { name, symbol, note, about, why, more } = describe(id, team);
  const state = STATE_WORDS[statesOf(team).get(id) ?? 'idle'];
  const links = linksOf(team);
  const before = links.filter(({ to }) => to === id).map(({ from }) => from);
  const after = links.filter(({ from }) => from === id).map(({ to }) => to);
  const origin = id.startsWith('source:') ? sourceLook(id.replace('source:', '')).origin : null;
  return (
    <>
      <View style={styles.heading}>
        <View style={[styles.symbol, { backgroundColor: colors.surface }]}>
          <SymbolView name={symbol} size={22} tintColor={colors.accent} />
        </View>
        <View style={styles.name}>
          <AppText variant="heading" accessibilityRole="header">
            {name}
          </AppText>
          <AppText variant="small" tone="muted">
            {[state.charAt(0).toUpperCase() + state.slice(1), note].filter(Boolean).join(' · ')}
          </AppText>
        </View>
        <IconButton symbol="xmark" label="Close" onPress={onClose} />
      </View>
      <Purpose about={about} why={why} />
      {origin !== null && (
        <Card>
          <DetailRow label="Comes from" value={origin.publisher} />
          <DetailRow label="Cost" value={origin.cost} />
        </Card>
      )}
      <Button
        label={more.label}
        kind="secondary"
        onPress={() => {
          onClose();
          router.navigate(more.href);
        }}
      />
      <Neighbours title="Gets From" ids={before} team={team} onSelect={onSelect} />
      <Neighbours title="Passes On To" ids={after} team={team} onSelect={onSelect} />
    </>
  );
}

interface NeighboursProps extends Pick<NodeSheetProps, 'team' | 'onSelect'> {
  title: string;
  ids: readonly NodeId[];
}

/** All of them, because the path above has room for only a few. */
function Neighbours({ title, ids, team, onSelect }: NeighboursProps) {
  if (ids.length === 0) return null;
  return (
    <Section title={title}>
      <List>
        {ids.map((id) => {
          const { title: name, note } = describe(id, team);
          return (
            <ListRow
              key={id}
              title={name}
              {...(note !== undefined && { value: note })}
              onPress={() => onSelect(id)}
            />
          );
        })}
      </List>
    </Section>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, gap: space.md },
  path: { paddingHorizontal: space.md },
  rising: { flex: 1 },
  sheet: {
    flex: 1,
    borderTopLeftRadius: 28,
    borderTopRightRadius: 28,
    borderWidth: StyleSheet.hairlineWidth,
    borderBottomWidth: 0,
    overflow: 'hidden',
  },
  grip: { alignItems: 'center', paddingVertical: 12 },
  handle: { width: 40, height: 5, borderRadius: 3 },
  content: { paddingHorizontal: space.md, gap: space.md },
  heading: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  symbol: {
    width: 46,
    height: 46,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.pill,
  },
  name: { flex: 1, gap: 2 },
});
