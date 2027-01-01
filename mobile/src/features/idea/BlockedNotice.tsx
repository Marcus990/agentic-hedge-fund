import { useAccount } from '@/accounts';
import { AppText, Notice } from '@/components';

/** An idea without an order, in the words of the rules that stopped it. */
export function BlockedNotice({ reasons }: { reasons: string[] }) {
  const { account } = useAccount();
  const title =
    account.mode === 'live' ? 'No order in this account' : 'Stopped by the safety rules';
  return (
    <Notice tone="info" title={title}>
      {reasons.map((reason) => (
        <AppText key={reason}>{reason}</AppText>
      ))}
    </Notice>
  );
}
