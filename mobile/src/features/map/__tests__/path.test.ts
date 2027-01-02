import { team } from '@/testing/fixtures';

import { linksOf, pathThrough, type NodeId } from '../graph';
import { layOutPath, PATH_HEIGHT } from '../path';
import { sourceLook } from '../people';

const WIDTH = 360;
const path = (id: NodeId, activity = team) =>
  pathThrough(linksOf(activity), id)
    .map(({ from, to }) => `${from}>${to}`)
    .sort();
const many = {
  ...team,
  agents: team.agents.map((agent) =>
    agent.agent === 'fundamentals'
      ? { ...agent, reads: 'abcdefg'.split('').map((source) => ({ source, facts: 1 })) }
      : agent,
  ),
};

test('a path holds all that leads to a box and on from it', () => {
  expect(path('agent:skeptic')).toEqual([
    'agent:fundamentals>agent:skeptic',
    'agent:portfolio_manager>rules',
    'agent:skeptic>agent:portfolio_manager',
    'rules>you',
    'source:finra>agent:skeptic',
    'source:sec>agent:fundamentals',
  ]);
});

test('a path leaves out what has nothing to do with the box', () => {
  expect(path('source:finra').join()).not.toContain('fundamentals');
  expect(path('source:moomoo')).toEqual(['rules>you', 'source:moomoo>rules']);
});

test('the monitoring desk reports straight to you', () => {
  const monitor = {
    ...team.agents[0]!,
    agent: 'position_monitor' as const,
    hears: [],
  };
  const links = path('agent:position_monitor', { ...team, agents: [...team.agents, monitor] });
  expect(links).toEqual([
    'agent:position_monitor>you',
    'source:moomoo>agent:position_monitor',
    'source:sec>agent:position_monitor',
  ]);
});

test.each<NodeId>(['source:a', 'agent:fundamentals', 'agent:skeptic', 'rules', 'you'])(
  'the path of %s fits, and always shows the box itself',
  (id) => {
    const { nodes, more, box, height } = layOutPath(many, id, WIDTH);
    expect(nodes.map((node) => node.id)).toContain(id);
    expect(height).toBeLessThanOrEqual(PATH_HEIGHT);
    const places = [...nodes, ...more].map(({ center }) => center);
    for (const { x, y } of places) {
      expect(x - box.width / 2).toBeGreaterThanOrEqual(0);
      expect(x + box.width / 2).toBeLessThanOrEqual(WIDTH);
      expect(y - box.height / 2).toBeGreaterThanOrEqual(0);
      expect(y + box.height / 2).toBeLessThanOrEqual(height);
    }
    expect(new Set(places.map(({ x, y }) => `${x},${y}`)).size).toBe(places.length);
  },
);

test('boxes without room are counted, and share one line', () => {
  const { nodes, more, edges } = layOutPath(many, 'agent:fundamentals', WIDTH);
  expect(nodes.filter(({ id }) => id.startsWith('source:'))).toHaveLength(3);
  expect(more.map(({ count }) => count)).toEqual([4]);
  expect(edges.filter(({ id }) => id.startsWith('source:'))).toHaveLength(4);
});

test('something that the app does not know gets a plain name', () => {
  expect(sourceLook('new_source')).toMatchObject({ short: 'new_source', about: '' });
});
