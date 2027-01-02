import type { TeamActivity } from '@/api';

import { linksOf, pathThrough, statesOf, type Link, type NodeId } from './graph';
import { BETWEEN, draw, SOURCE_ORDER, type MapEdge, type MapNode, type Point } from './layout';

/** Stands for the boxes of a column that had no room. */
export interface MoreNode {
  id: NodeId;
  count: number;
  center: Point;
}

export interface PathMap {
  height: number;
  box: { width: number; height: number };
  nodes: readonly MapNode[];
  more: readonly MoreNode[];
  edges: readonly MapEdge[];
}

const ROW = 46;
const BOX_HEIGHT = 38;
const COLUMNS = 3;
/** The decision takes four boxes, so every column may have as many. */
const MOST_ROWS = 4;
export const PATH_HEIGHT = (MOST_ROWS - 1) * ROW + BOX_HEIGHT;
/** As on the map of the whole team, from the first to the last word. */
const DECISION: readonly NodeId[] = ['agent:skeptic', 'agent:portfolio_manager', 'rules', 'you'];

/** Everything that leads to one box and on from it, small enough for the top of the screen. */
export function layOutPath(team: TeamActivity, id: NodeId, width: number): PathMap {
  const box = { width: (width - BETWEEN * (COLUMNS - 1)) / COLUMNS, height: BOX_HEIGHT };
  const states = statesOf(team);
  const links = pathThrough(linksOf(team), id);
  const wanted = new Set<NodeId>([id, ...links.flatMap(({ from, to }) => [from, to])]);

  const columns = Array.from({ length: COLUMNS }, (_, column) =>
    [...wanted].filter((node) => columnOf(node) === column).sort((a, b) => rank(a) - rank(b)),
  );
  const rows = Math.min(MOST_ROWS, Math.max(...columns.map(({ length }) => length)));
  const nodes: MapNode[] = [];
  const more: MoreNode[] = [];
  /** Where the lines of a box without room go. */
  const standIn = new Map<NodeId, NodeId>();
  columns.forEach((all, column) => {
    const isFull = all.length > MOST_ROWS;
    const shown = isFull ? all.slice(0, MOST_ROWS - 1) : all;
    const rest = all.slice(shown.length);
    const top = (rows - shown.length - (isFull ? 1 : 0)) / 2;
    const at = (row: number): Point => ({
      x: column * (box.width + BETWEEN) + box.width / 2,
      y: (top + row) * ROW + BOX_HEIGHT / 2,
    });
    shown.forEach((node, row) =>
      nodes.push({ id: node, state: states.get(node) ?? 'idle', center: at(row) }),
    );
    const [first] = rest;
    if (first !== undefined) {
      more.push({ id: first, count: rest.length, center: at(shown.length) });
      for (const node of rest) standIn.set(node, first);
    }
  });

  const drawn = new Map<string, Link>();
  for (const link of links) {
    const from = standIn.get(link.from) ?? link.from;
    const to = standIn.get(link.to) ?? link.to;
    // The path shows how things hang together, even when a run carried nothing.
    const flow = link.flow === 'quiet' ? 'carried' : link.flow;
    drawn.set(`${from}>${to}`, { ...link, from, to, flow });
  }
  return {
    height: (rows - 1) * ROW + BOX_HEIGHT,
    box,
    nodes,
    more,
    edges: draw([...drawn.values()], [...nodes, ...more], box),
  };
}

function columnOf(id: NodeId): number {
  if (id.startsWith('source:')) return 0;
  return DECISION.includes(id) ? 2 : 1;
}

function rank(id: NodeId): number {
  if (DECISION.includes(id)) return DECISION.indexOf(id);
  const place = SOURCE_ORDER.indexOf(id.replace('source:', ''));
  return place < 0 ? SOURCE_ORDER.length : place;
}
