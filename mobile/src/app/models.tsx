import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { asApiError, type AgentRole, type ModelChoice } from '@/api';
import {
  AppText,
  ListRow,
  Notice,
  ResourceView,
  Screen,
  Section,
  SessionNotice,
} from '@/components';
import { AGENTS } from '@/features/labels';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';
import { radius, space, useColors } from '@/theme';

const names: Record<string, string> = {
  'codex:gpt-6.3-astra': 'GPT-6.3 Astra',
  'plan:claude-sonnet-5-6': 'Claude Sonnet 5.6',
  'plan:claude-opus-5-6': 'Claude Opus 5.6',
};
const nameOf = (model: string) => names[model] ?? model;

export default function ModelsScreen() {
  const { client } = usePairedSession();
  const resource = useResource(client.models);
  const [expanded, setExpanded] = useState<AgentRole | null | undefined>(undefined);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const colors = useColors();
  const busy = saving || resource.isRefreshing;

  async function save(choice: ModelChoice) {
    setSaving(true);
    setProblem(null);
    try {
      await client.chooseModel(choice);
      setExpanded(undefined);
    } catch (error) {
      setProblem(asApiError(error).message);
    } finally {
      setSaving(false);
      resource.refresh();
    }
  }

  function row(agent: AgentRole | null, model: string | null, custom: boolean) {
    const title = agent === null ? 'Team default' : AGENTS[agent];
    const open = expanded === agent;
    const selected = custom ? model : null;
    const reset = agent === null ? 'Use Mac settings' : 'Follow team default';
    return (
      <View key={agent ?? 'team'}>
        <ListRow
          title={title}
          detail={model === null ? 'Mac settings' : nameOf(model)}
          trailing={
            <AppText variant="small" tone={custom ? 'accent' : 'muted'}>
              {agent !== null && (custom ? 'Custom  ' : 'Default  ')}
              {open ? '−' : '+'}
            </AppText>
          }
          onPress={() => setExpanded(open ? undefined : agent)}
        />
        {open && (
          <View style={[styles.choices, { backgroundColor: colors.surface }]}>
            {[null, ...(resource.data?.options ?? [])].map((choice) => (
              <Pressable
                key={choice ?? 'reset'}
                accessibilityRole="radio"
                accessibilityLabel={choice === null ? reset : nameOf(choice)}
                accessibilityState={{ checked: selected === choice, disabled: busy }}
                disabled={busy}
                style={styles.option}
                onPress={() => {
                  if (choice === selected) setExpanded(undefined);
                  else void save({ agent, model: choice });
                }}
              >
                <AppText tone={choice === selected ? 'accent' : 'text'}>
                  {choice === null ? reset : nameOf(choice)}
                </AppText>
                <AppText tone="accent">{choice === selected ? '✓' : ''}</AppText>
              </Pressable>
            ))}
          </View>
        )}
      </View>
    );
  }

  return (
    <Screen title="AI Models" mode={null}>
      <SessionNotice />
      <AppText tone="muted">
        Changes apply next run. Each model uses its own plan’s allowance.
      </AppText>
      {problem !== null && (
        <Notice tone="caution" title="Couldn’t confirm the change">
          {problem}
        </Notice>
      )}
      <ResourceView resource={resource}>
        {(view) => (
          <>
            {row(null, view.default, view.default !== null)}
            <Section title="Agents">
              <AppText variant="small" tone="muted">
                Custom choices stay in place when the team default changes.
              </AppText>
              <View>
                {view.agents.map(({ agent, model, custom }) => row(agent, model, custom))}
              </View>
            </Section>
          </>
        )}
      </ResourceView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  choices: { borderRadius: radius.control, paddingHorizontal: space.md },
  option: {
    minHeight: 48,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
});
