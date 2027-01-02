import type { ActivityState, TeamActivity } from '@/api';

export interface Point {
  x: number;
  y: number;
}

/** What a box on the map stands for. */
export type NodeId = `source:${string}` | `agent:${string}` | 'rules' | 'you';

export interface MapNode {
  id: NodeId;
  state: ActivityState;
  /** The middle of the box. */
  center: Point;
}

export interface MapEdge {
  id: string;
  /** Data comes from a source. A view is what one agent tells another. */
  kind: 'data' | 'view';
  /** `live` moves now, `carried` did in this run, and `quiet` carried nothing. */
  flow: 'live' | 'carried' | 'quiet';
  points: readonly Point[];
}

export interface TeamMap {
  height: number;
  box: { width: number; height: number };
  nodes: readonly MapNode[];
  edges: readonly MapEdge[];
}

const ROW = 56;
const BOX_HEIGHT = 42;
/** The space between two columns, where the lines run. */
export const BETWEEN = 34;
const COLUMNS = 3;
/** Enough for a curve to look smooth at this size. */
const STEPS = 16;

const MONITOR = 'position_monitor';
const BROKER = 'moomoo';

/** Rows from the top, chosen so that few lines cross and none runs behind a box. */
const SOURCE_ORDER = [
  'finra',
  'signals',
  'massive',
  'economy',
  'jobs',
  'valuation',
  'sec',
  'planned_sales',
  'congress',
  'big_funds',
  'news',
  'alpha_vantage',
  'analysts',
  'contracts',
  'trials',
  'recalls',
  'apple_charts',
  'steam',
  'wikipedia',
  'reddit',
  'creator',
];
/** Every other source-reading agent is an analyst and sits in the middle column. */
const DECIDERS = ['skeptic', 'portfolio_manager'];
/** The least distance between two boxes of agents, in rows. */
const GAP = 1.3;

/** Places the team on a screen of a given width: sources, analysts, then the decision. */
export function layOut(team: TeamActivity, width: number): TeamMap {
  const box = { width: (width - BETWEEN * (COLUMNS - 1)) / COLUMNS, height: BOX_HEIGHT };
  const at = (column: number, row: number): Point => ({
    x: column * (box.width + BETWEEN) + box.width / 2,
    y: row * ROW + BOX_HEIGHT / 2,
  });

  const known = SOURCE_ORDER.flatMap((name) => team.sources.find((s) => s.source === name) ?? []);
  const unknown = team.sources.filter(
    ({ source }) => source !== BROKER && !SOURCE_ORDER.includes(source),
  );
  const broker = team.sources.filter(({ source }) => source === BROKER);
  const sources = [...known, ...unknown, ...broker];
  const places = placeAgents(team, sources.map(nameOf));
  const agents = team.agents.flatMap((agent) => {
    const place = places.agents.get(agent.agent);
    return place === undefined ? [] : [{ ...agent, center: at(place.column, place.row) }];
  });
  const manager = agents.find(({ agent }) => agent === 'portfolio_manager');
  const hasIdeas = (manager?.accepted ?? 0) > 0;
  const isSizing = team.current_step === 'tickets';
  const outcomeOf = (isDone: boolean): ActivityState =>
    isSizing ? 'working' : isDone ? 'done' : 'idle';

  const nodes: MapNode[] = [
    ...sources.map(({ source, state }, row) => ({
      id: `source:${source}` as const,
      state,
      center: at(0, source === BROKER ? places.broker : row),
    })),
    ...agents.map(({ agent, state, center }) => ({ id: `agent:${agent}` as const, state, center })),
    { id: 'rules', state: outcomeOf(hasIdeas), center: at(2, places.rules) },
    { id: 'you', state: hasIdeas && !isSizing ? 'done' : 'idle', center: at(2, places.you) },
  ];
  const find = (id: NodeId) => nodes.find((node) => node.id === id);

  const edges: MapEdge[] = [];
  const connect = (from: NodeId, to: NodeId, kind: MapEdge['kind'], flow: MapEdge['flow']) => {
    const [start, end] = [find(from), find(to)];
    if (start === undefined || end === undefined) return;
    const points = curve(start.center, end.center, box);
    edges.push({ id: `${from}>${to}`, kind, flow, points });
  };

  const readByAnalysts = new Set(
    agents
      .filter(({ agent, hears }) => agent !== MONITOR && hears.length === 0)
      .flatMap(({ reads }) => reads.map(nameOf)),
  );
  for (const { agent, state, accepted, reads, hears } of agents) {
    const isWorking = state === 'working';
    for (const { source, facts } of reads) {
      // These two read everything. Only what they read alone gets a line of its own.
      if ((hears.length > 0 || agent === MONITOR) && readByAnalysts.has(source)) continue;
      const hasCarried = facts === null ? accepted > 0 : facts > 0;
      const flow = !hasCarried ? 'quiet' : isWorking ? 'live' : 'carried';
      connect(`source:${source}`, `agent:${agent}`, 'data', flow);
    }
    for (const name of hears) {
      const hasSpoken = (agents.find((other) => other.agent === name)?.accepted ?? 0) > 0;
      const hasHeard = state === 'done' || state === 'failed';
      const flow = !hasSpoken ? 'quiet' : isWorking ? 'live' : hasHeard ? 'carried' : 'quiet';
      connect(`agent:${name}`, `agent:${agent}`, 'view', flow);
    }
  }
  // It learns from the broker what to check. That is a list of names, not facts.
  const monitor = agents.find(({ agent }) => agent === 'position_monitor');
  const isChecking = monitor?.state === 'working';
  const hasChecked = (monitor?.accepted ?? 0) > 0;
  const names = isChecking ? 'live' : hasChecked ? 'carried' : 'quiet';
  connect('source:moomoo', 'agent:position_monitor', 'data', names);

  const last = isSizing ? 'live' : hasIdeas ? 'carried' : 'quiet';
  connect('agent:portfolio_manager', 'rules', 'view', last);
  connect('source:moomoo', 'rules', 'data', last);
  connect('rules', 'you', 'view', last);

  const rows = Math.max(sources.length, places.broker + 1, places.you + 1);
  return { height: (rows - 1) * ROW + BOX_HEIGHT, box, nodes, edges };
}

/** The most that one agent was given. The skeptic gets everything, so this is the whole. */
export function factsFrom(team: TeamActivity, name: string): number {
  const counts = team.agents.flatMap(({ reads }) =>
    reads.filter(({ source }) => source === name).map(({ facts }) => facts ?? 0),
  );
  return Math.max(0, ...counts);
}

/**
 * Puts each analyst beside the middle of what it reads, so that new sources and agents
 * need no places of their own. The broker comes last, next to those who ask it.
 */
function placeAgents(team: TeamActivity, sources: readonly string[]) {
  const agents = new Map<string, { column: number; row: number }>();
  const analysts = team.agents.filter(({ agent }) => !DECIDERS.includes(agent));
  let next = 0;
  const wanted = analysts.map(({ agent, reads }) => {
    const rows = reads.map(({ source }) => sources.indexOf(source)).filter((row) => row >= 0);
    const middle = rows.reduce((sum, row) => sum + row, 0) / Math.max(rows.length, 1);
    return { agent, row: agent === MONITOR ? 0 : middle };
  });
  wanted.sort((a, b) => Number(a.agent === MONITOR) - Number(b.agent === MONITOR) || a.row - b.row);
  for (const { agent, row } of wanted) {
    const free = Math.max(row, next);
    agents.set(agent, { column: 1, row: free });
    next = free + GAP;
  }
  const last = Math.max(0, next - GAP);
  // Below the last agent, so that its line to the rules has room to pass.
  const broker = Math.max(sources.length - 1, last + 1.4);
  const middle = Math.max(0.6 + GAP, last / 2);
  agents.set('skeptic', { column: 2, row: 0.6 });
  agents.set('portfolio_manager', { column: 2, row: middle });
  const rules = Math.max(broker - 0.9, middle + GAP);
  return { agents, broker, rules, you: rules + GAP };
}

const nameOf = ({ source }: { source: string }) => source;

/** From the edge of one box to the edge of the next, leaving and arriving straight. */
function curve(from: Point, to: Point, box: TeamMap['box']): Point[] {
  const isBelow = from.x === to.x;
  const start = isBelow
    ? { x: from.x, y: from.y + box.height / 2 }
    : { x: from.x + box.width / 2, y: from.y };
  const end = isBelow
    ? { x: to.x, y: to.y - box.height / 2 }
    : { x: to.x - box.width / 2, y: to.y };
  const middle = (start.x + end.x) / 2;
  return Array.from({ length: STEPS + 1 }, (_, step) => {
    const t = step / STEPS;
    return {
      x: bezier(t, start.x, middle, middle, end.x),
      y: bezier(t, start.y, start.y, end.y, end.y),
    };
  });
}

function bezier(t: number, a: number, b: number, c: number, d: number): number {
  const s = 1 - t;
  return s ** 3 * a + 3 * s ** 2 * t * b + 3 * s * t ** 2 * c + t ** 3 * d;
}
