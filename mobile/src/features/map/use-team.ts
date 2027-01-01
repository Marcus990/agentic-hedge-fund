import { useCallback } from 'react';

import { asApiError, type ApiClient, type RunReport, type TeamActivity } from '@/api';
import { usePolling } from '@/hooks/use-polling';
import { useResource, type Resource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

const LIVE_MS = 3_000;
const QUIET_MS = 20_000;

export interface TeamAtWork {
  team: TeamActivity;
  /** Empty before the first run. */
  run: RunReport | null;
}

/** The team and its findings, kept up to date while the screen is open. */
export function useTeam(): Resource<TeamAtWork> {
  const { client } = usePairedSession();
  const resource = useResource(useCallback(() => load(client), [client]));
  const isLive = resource.data?.team.outcome === 'running';
  usePolling(resource.refresh, isLive ? LIVE_MS : QUIET_MS);
  return resource;
}

async function load(client: ApiClient): Promise<TeamAtWork> {
  const [team, run] = await Promise.all([
    client.teamActivity(),
    client.latestRun().catch((reason: unknown) => {
      if (asApiError(reason).is('run_not_found')) return null;
      throw reason;
    }),
  ]);
  return { team, run };
}
