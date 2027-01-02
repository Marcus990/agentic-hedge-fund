import type { Href } from 'expo-router';
import type { SFSymbol } from 'expo-symbols';

import type { AgentRole, TeamActivity } from '@/api';
import { AGENTS, sourceLabel } from '@/features/labels';
import { plural } from '@/format';

import type { NodeId } from './graph';
import { factsFrom } from './layout';
import { agentLook, END_LOOKS, sourceLook } from './people';

/** What the app says about a box on the map. */
export interface Description {
  /** Short enough for the box. */
  title: string;
  /** In full, for a heading and to be read aloud. */
  name: string;
  symbol: SFSymbol;
  /** One short line, such as how many answers were given. */
  note: string | undefined;
  about: string;
  why: string;
  /** Where to read or change more. */
  more: { label: string; href: Href };
}

export function describe(id: NodeId, team: TeamActivity): Description {
  if (id === 'rules' || id === 'you') {
    const { short: title, ...look } = END_LOOKS[id];
    return {
      ...look,
      title,
      note: undefined,
      more:
        id === 'rules'
          ? { label: 'See your limits', href: '/preferences' }
          : { label: 'See your ideas', href: '/' },
    };
  }
  const [kind, key] = id.split(':') as ['source' | 'agent', string];
  if (kind === 'source') {
    const { short: title, symbol, about, why } = sourceLook(key);
    const facts = factsFrom(team, key);
    return {
      title,
      name: sourceLabel(key),
      symbol,
      note: facts === 0 ? undefined : plural(facts, 'fact'),
      about,
      why,
      more: {
        label: 'See its data',
        href: { pathname: '/source/[source]', params: { source: key } },
      },
    };
  }
  const role = key as AgentRole;
  const { short: title, symbol, about, why } = agentLook(role);
  const agent = team.agents.find((item) => item.agent === role);
  return {
    title,
    name: AGENTS[role] ?? role,
    symbol,
    note: agent?.symbol ?? (agent?.accepted ? answers(role, agent.accepted) : undefined),
    about,
    why,
    more: { label: 'See its work', href: { pathname: '/agent/[agent]', params: { agent: role } } },
  };
}

function answers(role: AgentRole, count: number): string {
  return role === 'portfolio_manager' ? plural(count, 'idea') : plural(count, 'answer');
}
