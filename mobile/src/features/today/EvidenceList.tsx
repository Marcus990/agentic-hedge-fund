import type { Evidence } from '@/api';
import { AppText, Card } from '@/components';

const KINDS: Record<Evidence['kind'], string> = {
  fundamentals: 'Company accounts',
  insider_activity: 'Trades by company insiders',
  market_event: 'Market news or prices',
  product_demand: 'Demand for its products',
  creator_attention: 'Attention online',
};

export function EvidenceList({ title, evidence }: { title: string; evidence: Evidence[] }) {
  if (evidence.length === 0) return null;
  return (
    <Card>
      <AppText variant="heading">{title}</AppText>
      {evidence.map((item, index) => (
        <AppText key={index}>
          <AppText variant="strong">{KINDS[item.kind]}: </AppText>
          {item.statement}
        </AppText>
      ))}
    </Card>
  );
}
