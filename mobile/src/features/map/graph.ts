import type { ActivityState, TeamActivity } from '@/api';

/** What a box on the map stands for. */
export type NodeId = `source:${string}` | `agent:${string}` | 'rules' | 'you';

/** Something that one box passes on to another. */
export interface Link {
  from: NodeId;
  to: NodeId;
  /** Data comes from a source. A view is what one agent tells another. */
  kind: 'data' | 'view';
  /** `live` moves now, `carried` did in this run, and `quiet` carried nothing. */
  flow: 'live' | 'carried' | 'quiet';
  /** Left out of the map of the whole team, to keep it readable. */
  isMinor: boolean;
}

export const MONITOR = 'position_monitor';
export const BROKER = 'moomoo';
/** The orders are being sized and checked at this step. */
const SIZING = 'tickets';

/** Who passes something on to whom. */
export function linksOf({ agents, current_step: step }: TeamActivity): Link[] {
  const links: Link[] = [];
  const connect = (
    from: NodeId,
    to: NodeId,
    kind: Link['kind'],
    flow: Link['flow'],
    isMinor = false,
  ) => links.push({ from, to, kind, flow, isMinor });

  const readByDesks = new Set(
    agents
      .filter(({ agent, hears }) => agent !== MONITOR && hears.length === 0)
      .flatMap(({ reads }) => reads.map(({ source }) => source)),
  );
  for (const { agent, state, accepted, reads, hears } of agents) {
    const isWorking = state === 'working';
    for (const { source, facts } of reads) {
      const isShared = readByDesks.has(source);
      // It reads everything that the desks read, and hears from each of them anyway.
      if (hears.length > 0 && isShared) continue;
      const hasCarried = facts === null ? accepted > 0 : facts > 0;
      const flow = !hasCarried ? 'quiet' : isWorking ? 'live' : 'carried';
      connect(`source:${source}`, `agent:${agent}`, 'data', flow, agent === MONITOR && isShared);
    }
    for (const name of hears) {
      const hasSpoken = (agents.find((other) => other.agent === name)?.accepted ?? 0) > 0;
      const hasHeard = state === 'done' || state === 'failed';
      const flow = !hasSpoken ? 'quiet' : isWorking ? 'live' : hasHeard ? 'carried' : 'quiet';
      connect(`agent:${name}`, `agent:${agent}`, 'view', flow);
    }
  }
  const monitor = agents.find(({ agent }) => agent === MONITOR);
  if (monitor !== undefined) {
    const hasChecked = monitor.accepted > 0;
    const names = monitor.state === 'working' ? 'live' : hasChecked ? 'carried' : 'quiet';
    // It learns from the broker what to check. That is a list of names, not facts.
    connect(`source:${BROKER}`, `agent:${MONITOR}`, 'data', names);
    connect(`agent:${MONITOR}`, 'you', 'view', hasChecked ? 'carried' : 'quiet', true);
  }
  const last = step === SIZING ? 'live' : hasIdeas(agents) ? 'carried' : 'quiet';
  connect('agent:portfolio_manager', 'rules', 'view', last);
  connect(`source:${BROKER}`, 'rules', 'data', last);
  connect('rules', 'you', 'view', last);
  return links;
}

/** How each box is doing. */
export function statesOf({
  sources,
  agents,
  current_step: step,
}: TeamActivity): Map<NodeId, ActivityState> {
  const isSizing = step === SIZING;
  const isDone = hasIdeas(agents);
  return new Map<NodeId, ActivityState>([
    ...sources.map(({ source, state }) => [`source:${source}`, state] as const),
    ...agents.map(({ agent, state }) => [`agent:${agent}`, state] as const),
    ['rules', isSizing ? 'working' : isDone ? 'done' : 'idle'],
    ['you', isDone && !isSizing ? 'done' : 'idle'],
  ]);
}

/** The links that lead to a box or on from it, however many steps away. */
export function pathThrough(links: readonly Link[], id: NodeId): Link[] {
  return [...follow(links, id, 'to', 'from'), ...follow(links, id, 'from', 'to')];
}

function follow(links: readonly Link[], start: NodeId, near: 'from' | 'to', far: 'from' | 'to') {
  const reached = new Set([start]);
  // A set also visits what is added to it on the way.
  for (const id of reached) {
    for (const link of links) if (link[near] === id) reached.add(link[far]);
  }
  return links.filter((link) => reached.has(link[near]));
}

function hasIdeas(agents: TeamActivity['agents']): boolean {
  return (agents.find(({ agent }) => agent === 'portfolio_manager')?.accepted ?? 0) > 0;
}
