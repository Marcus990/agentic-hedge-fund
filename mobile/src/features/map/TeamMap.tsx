import { useCallback, useState } from 'react';

import type { TeamActivity } from '@/api';

import { AgentMap } from './AgentMap';
import type { NodeId } from './graph';
import { NodeSheet } from './NodeSheet';

/** The map of the team. A tap on a box explains it and shows its path. */
export function TeamMap({ team }: { team: TeamActivity }) {
  const [selected, setSelected] = useState<NodeId | null>(null);
  const [isOpen, setIsOpen] = useState(false);
  const close = useCallback(() => setIsOpen(false), []);
  const select = useCallback((id: NodeId) => {
    setSelected(id);
    setIsOpen(true);
  }, []);
  return (
    <>
      <AgentMap team={team} onSelect={select} />
      {selected !== null && (
        <NodeSheet team={team} id={selected} isOpen={isOpen} onSelect={select} onClose={close} />
      )}
    </>
  );
}
