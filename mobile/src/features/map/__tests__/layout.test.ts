import type { AgentRole, TeamActivity } from '@/api';
import { team } from '@/testing/fixtures';

import { layOut } from '../layout';

const WIDTH = 360;
const flows = (activity: TeamActivity) =>
  Object.fromEntries(layOut(activity, WIDTH).edges.map(({ id, flow }) => [id, flow]));
const withAgent = (name: string, change: Partial<TeamActivity['agents'][number]>) => ({
  ...team,
  agents: team.agents.map((agent) => (agent.agent === name ? { ...agent, ...change } : agent)),
});

test('every box is on the map and none covers another', () => {
  const { nodes, box, height } = layOut(team, WIDTH);
  expect(nodes).toHaveLength(team.sources.length + team.agents.length + 2);
  for (const { id, center } of nodes) {
    expect(center.x - box.width / 2).toBeGreaterThanOrEqual(0);
    expect(center.x + box.width / 2).toBeLessThanOrEqual(WIDTH);
    expect(center.y + box.height / 2).toBeLessThanOrEqual(height);
    for (const other of nodes.filter((node) => node.id !== id)) {
      const isApart =
        Math.abs(center.x - other.center.x) >= box.width ||
        Math.abs(center.y - other.center.y) >= box.height;
      expect(isApart).toBe(true);
    }
  }
});

test('lines run from the edge of one box to the edge of the next', () => {
  const { nodes, edges, box } = layOut(team, WIDTH);
  const center = (id: string) => nodes.find((node) => node.id === id)!.center;
  const { points } = edges.find(({ id }) => id === 'source:sec>agent:fundamentals')!;
  expect(points[0]).toEqual({
    x: center('source:sec').x + box.width / 2,
    y: center('source:sec').y,
  });
  expect(points.at(-1)!.x).toBeCloseTo(center('agent:fundamentals').x - box.width / 2);
});

test('no line runs behind a box that it does not belong to', () => {
  const reads: Partial<Record<AgentRole, readonly string[]>> = {
    fundamentals: ['massive', 'economy', 'jobs', 'valuation', 'sec'],
    filings: ['sec', 'planned_sales', 'congress', 'big_funds'],
    catalyst: ['sec', 'news', 'alpha_vantage'],
    regulatory: ['contracts', 'trials', 'recalls', 'sec'],
    trend_scout: ['apple_charts', 'steam', 'wikipedia'],
    street: ['analysts', 'massive'],
    technical: ['signals', 'massive'],
    creator_crowd: ['reddit', 'creator'],
    position_monitor: ['sec', 'news', 'massive', 'recalls'],
  };
  const names = [...new Set(Object.values(reads).flat()), 'finra', 'moomoo'];
  const desks = Object.entries(reads).map(([agent, sources]) => ({
    ...team.agents[0]!,
    agent: agent as AgentRole,
    reads: sources.map((source) => ({ source, facts: 1 })),
  }));
  const { nodes, edges, box } = layOut(
    {
      ...team,
      sources: names.map((source) => ({ source, state: 'done' as const, steps: [] })),
      agents: [...desks, ...team.agents.slice(1)],
    },
    WIDTH,
  );
  expect(edges.map(({ id }) => id)).toContain('source:recalls>agent:regulatory');
  expect(edges.map(({ id }) => id)).not.toContain('source:recalls>agent:position_monitor');
  for (const { id, points } of edges.filter((edge) => edge.id.startsWith('source:'))) {
    for (const node of nodes.filter((item) => !id.split('>').includes(item.id))) {
      const isHit = points.some(
        ({ x, y }) =>
          Math.abs(x - node.center.x) < box.width / 2 &&
          Math.abs(y - node.center.y) < box.height / 2,
      );
      expect([id, node.id, isHit]).toEqual([id, node.id, false]);
    }
  }
});

test('shows what the last run carried, and nothing where nothing came', () => {
  expect(flows(team)).toEqual({
    'source:sec>agent:fundamentals': 'carried',
    'source:finra>agent:skeptic': 'quiet',
    'agent:fundamentals>agent:skeptic': 'carried',
    'agent:fundamentals>agent:portfolio_manager': 'carried',
    'agent:skeptic>agent:portfolio_manager': 'carried',
    'agent:portfolio_manager>rules': 'quiet',
    'source:moomoo>rules': 'quiet',
    'rules>you': 'quiet',
  });
});

test('moves only what the agent at work is given', () => {
  const now = flows(withAgent('skeptic', { state: 'working', symbol: 'ACME' }));
  expect(now['agent:fundamentals>agent:skeptic']).toBe('live');
  expect(now['source:sec>agent:fundamentals']).toBe('carried');
});

test('an idea goes on to the rules and to you', () => {
  const now = withAgent('portfolio_manager', { accepted: 1 });
  expect(flows(now)['rules>you']).toBe('carried');
  expect(flows({ ...now, current_step: 'tickets' })['rules>you']).toBe('live');
});

test('the holdings monitor learns from the broker what to check', () => {
  const monitor = { ...team.agents[0]!, agent: 'position_monitor' as const, hears: [] };
  const flowWhen = (change: Partial<typeof monitor>) =>
    flows({ ...team, agents: [...team.agents, { ...monitor, ...change }] })[
      'source:moomoo>agent:position_monitor'
    ];
  expect(flowWhen({ state: 'working' })).toBe('live');
  expect(flowWhen({ state: 'done', accepted: 2 })).toBe('carried');
  expect(flowWhen({ state: 'idle', accepted: 0 })).toBe('quiet');
});

test('a run from before facts were counted goes by its answers', () => {
  const old = withAgent('fundamentals', { reads: [{ source: 'sec', facts: null }] });
  expect(flows(old)['source:sec>agent:fundamentals']).toBe('carried');
});

test('a source that the app does not know gets its own row', () => {
  const extra: TeamActivity['sources'][number] = {
    source: 'new_source',
    state: 'done',
    steps: [],
  };
  const { nodes } = layOut({ ...team, sources: [...team.sources, extra] }, WIDTH);
  expect(nodes.map(({ id }) => id)).toContain('source:new_source');
});
