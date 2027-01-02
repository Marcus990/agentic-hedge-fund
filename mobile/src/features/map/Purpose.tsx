import { AppText } from '@/components';

import type { Look } from './people';

/** What something is for and why the team has it, said the same way everywhere. */
export function Purpose({ about, why }: Pick<Look, 'about' | 'why'>) {
  if (about === '') return null;
  return (
    <>
      <AppText>{about}</AppText>
      <AppText tone="muted">{why}</AppText>
    </>
  );
}
