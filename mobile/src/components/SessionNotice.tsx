import { useSession } from '@/session';

import { Notice } from './Notice';

/** Explains on every screen why nothing loads any more. */
export function SessionNotice() {
  const { state } = useSession();
  if (state.status !== 'paired' || !state.isRevoked) return null;
  return (
    <Notice tone="caution" title="This phone is no longer paired">
      Your Mac does not accept it any more. Open Settings, unpair this phone, then pair it again.
    </Notice>
  );
}
