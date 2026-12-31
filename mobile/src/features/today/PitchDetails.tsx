import type { PitchView } from '@/api';
import { AppText, Card, DetailRow } from '@/components';
import { date, money, percent } from '@/format';

import { EvidenceList } from './EvidenceList';

/** The whole idea, with the case against it as prominent as the case for it. */
export function PitchDetails({ research }: { research: PitchView }) {
  const { pitch, skeptic_memo: memo, sources } = research;
  const evidence = [...pitch.evidence, ...(memo?.evidence ?? [])];
  const pointing = (direction: 'supports' | 'opposes' | 'neutral') =>
    evidence.filter((item) => item.direction === direction);
  const unknowns = [...pitch.unknowns, ...(memo?.missing_evidence ?? [])];

  return (
    <>
      <Card>
        <AppText variant="heading">The idea</AppText>
        <AppText>{pitch.business}</AppText>
        <AppText>{pitch.variant_view}</AppText>
      </Card>
      <EvidenceList title="Evidence for it" evidence={pointing('supports')} sources={sources} />
      <Card>
        <AppText variant="heading">The skeptic’s case</AppText>
        <AppText variant="small" tone="muted">
          One agent’s only job is to argue against every idea.
        </AppText>
        <AppText>{memo?.strongest_case ?? pitch.bear_case}</AppText>
        <AppText variant="strong">The team’s answer</AppText>
        <AppText>{pitch.response_to_skeptic}</AppText>
      </Card>
      <EvidenceList title="Evidence against it" evidence={pointing('opposes')} sources={sources} />
      <EvidenceList
        title="Evidence that points neither way"
        evidence={pointing('neutral')}
        sources={sources}
      />
      <Bullets title="What nobody knows yet" items={unknowns} />
      <Card>
        <AppText variant="heading">Size and plan</AppText>
        <DetailRow
          label="Suggested size"
          value={`${percent(pitch.suggested_weight)} of the account`}
          explanation="The safety rules may allow less, so the order can be smaller."
        />
        <DetailRow label="Look at it again" value={date(pitch.review_on)} />
      </Card>
      {pitch.valuation !== null && (
        <Card>
          <AppText variant="heading">What a share might be worth</AppText>
          <AppText variant="small" tone="muted">
            Estimates, not predictions. {pitch.valuation.method}
          </AppText>
          <DetailRow label="If things go badly" value={money(pitch.valuation.bear)} />
          <DetailRow label="If things go as expected" value={money(pitch.valuation.base)} />
          <DetailRow label="If things go well" value={money(pitch.valuation.bull)} />
        </Card>
      )}
      <Bullets
        title="What could change the price"
        items={pitch.catalysts.map(({ description, expected_on: day }) =>
          day === null ? description : `${description} (${date(day)})`,
        )}
      />
      <Bullets title="Reasons to sell later" items={pitch.kill_criteria} />
    </>
  );
}

function Bullets({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <Card>
      <AppText variant="heading">{title}</AppText>
      {items.map((item, index) => (
        <AppText key={index}>• {item}</AppText>
      ))}
    </Card>
  );
}
