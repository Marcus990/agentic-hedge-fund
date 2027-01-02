import type { ActivityState, TeamActivity } from '@/api';

import { BROKER, linksOf, MONITOR, statesOf, type Link, type NodeId } from './graph';

export interface Point {
  x: number;
  y: number;
}

export interface MapNode {
  id: NodeId;
  state: ActivityState;
  /** The middle of the box. */
  center: Point;
}

export interface MapEdge extends Pick<Link, 'kind' | 'flow'> {
  id: string;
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

/** Rows from the top, chosen so that few lines cross and none runs behind a box. */
export const SOURCE_ORDER = [
  'finra',
  'flows',
  'signals',
  'massive',
  'analysts',
  'economy',
  'jobs',
  'valuation',
  'sec',
  'planned_sales',
  'congress',
  'big_funds',
  'news',
  'alpha_vantage',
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
  const states = statesOf(team);
  const nodeAt = (id: NodeId, center: Point) => ({ id, state: states.get(id) ?? 'idle', center });
  const nodes: MapNode[] = [
    ...sources.map(({ source }, row) =>
      nodeAt(`source:${source}`, at(0, source === BROKER ? places.broker : row)),
    ),
    ...agents.map(({ agent, center }) => nodeAt(`agent:${agent}`, center)),
    nodeAt('rules', at(2, places.rules)),
    nodeAt('you', at(2, places.you)),
  ];
  const edges = draw(
    linksOf(team).filter(({ isMinor }) => !isMinor),
    nodes,
    box,
  );

  const rows = Math.max(sources.length, places.broker + 1, places.you + 1);
  return { height: (rows - 1) * ROW + BOX_HEIGHT, box, nodes, edges };
}

/** A line for each link between two boxes that are shown. */
export function draw(
  links: readonly Pick<Link, 'from' | 'to' | 'kind' | 'flow'>[],
  nodes: readonly Pick<MapNode, 'id' | 'center'>[],
  box: TeamMap['box'],
): MapEdge[] {
  const centers = new Map<string, Point>(nodes.map(({ id, center }) => [id, center]));
  return links.flatMap(({ from, to, kind, flow }) => {
    const [start, end] = [centers.get(from), centers.get(to)];
    if (start === undefined || end === undefined) return [];
    return [{ id: `${from}>${to}`, kind, flow, points: curve(start, end, box) }];
  });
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
