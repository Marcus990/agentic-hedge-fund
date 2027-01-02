import type { AgentRole, DialView } from '@/api';
import {
  AppText,
  Button,
  Notice,
  ResourceView,
  Screen,
  Section,
  SessionNotice,
} from '@/components';
import { DialRow } from '@/features/influence/DialRow';
import { useInfluence, type Group } from '@/features/influence/use-influence';
import { AGENT_LOOKS, sourceLook } from '@/features/map/people';

const GROUPS: readonly { group: Group; title: string; nameOf: (name: string) => string }[] = [
  {
    group: 'agents',
    title: 'Agents',
    nameOf: (name) => AGENT_LOOKS[name as AgentRole]?.short ?? name,
  },
  { group: 'sources', title: 'Sources', nameOf: (name) => sourceLook(name).short },
];

/** How much each agent and source counts when the team scores a company. */
export default function InfluenceScreen() {
  const { resource, problem, isBusy, isChanged, choose, reset } = useInfluence();
  return (
    <Screen title="Influence" mode={null}>
      <SessionNotice />
      <AppText tone="muted">
        Counts from the next run. The dot marks what studies suggest. Your limits and Face ID always
        stay.
      </AppText>
      {problem !== null && (
        <Notice tone="caution" title="This was not saved">
          {problem.message}
        </Notice>
      )}
      <ResourceView resource={resource}>
        {(view) => (
          <>
            {GROUPS.map(({ group, title, nameOf }) => (
              <Section key={group} title={title}>
                {view[group].map((dial: DialView) => (
                  <DialRow
                    key={dial.name}
                    title={nameOf(dial.name)}
                    dial={dial}
                    isDisabled={isBusy}
                    onChoose={(level) => choose(group, dial.name, level)}
                  />
                ))}
              </Section>
            ))}
            {isChanged && (
              <Button label="Use what studies suggest" onPress={reset} disabled={isBusy} />
            )}
          </>
        )}
      </ResourceView>
    </Screen>
  );
}
