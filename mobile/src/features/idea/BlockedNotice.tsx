import { AppText, Notice } from '@/components';

/** An idea without an order, in the words of the rules that stopped it. */
export function BlockedNotice({ reasons }: { reasons: string[] }) {
  return (
    <Notice tone="info" title="Stopped by the safety rules">
      {reasons.map((reason) => (
        <AppText key={reason}>{reason}</AppText>
      ))}
    </Notice>
  );
}
