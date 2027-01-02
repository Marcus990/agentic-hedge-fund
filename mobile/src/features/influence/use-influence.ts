import { useState } from 'react';

import { asApiError, type ApiError, type DialView, type InfluenceView } from '@/api';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export type Group = keyof InfluenceView;

/** The levels, and a way to change one. Each tap is saved at once. */
export function useInfluence() {
  const { client } = usePairedSession();
  const resource = useResource(client.influence);
  const [isSaving, setIsSaving] = useState(false);
  const [problem, setProblem] = useState<ApiError | null>(null);

  const save = async (agents: readonly DialView[], sources: readonly DialView[]) => {
    setIsSaving(true);
    setProblem(null);
    try {
      await client.changeInfluence({ agents: ownChoices(agents), sources: ownChoices(sources) });
    } catch (reason) {
      setProblem(asApiError(reason));
    }
    setIsSaving(false);
    resource.refresh();
  };

  const view = resource.data;
  return {
    resource,
    problem,
    // Until the Mac has answered, another tap would start from levels that are out of date.
    isBusy: isSaving || resource.isRefreshing,
    isChanged: view !== null && [...view.agents, ...view.sources].some(isOwnChoice),
    choose: (group: Group, name: string, level: DialView['level']) => {
      if (view === null) return;
      const next = {
        ...view,
        [group]: view[group].map((dial) => (dial.name === name ? { ...dial, level } : dial)),
      };
      void save(next.agents, next.sources);
    },
    reset: () => void save([], []),
  };
}

const isOwnChoice = ({ level, default: suggested }: DialView) => level !== suggested;

/** Levels that match the suggestion are left out, so they follow it if it improves. */
const ownChoices = (dials: readonly DialView[]) =>
  dials.filter(isOwnChoice).map(({ name, level }) => ({ name, level }));
