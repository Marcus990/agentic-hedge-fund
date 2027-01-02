import type { PitchView } from '@/api';
import { AppText, Card, DetailRow, Disclosure, List, Section } from '@/components';
import { Findings, SkepticCard } from '@/features/research/Findings';
import { date, money, percent } from '@/format';

import { EvidenceList } from './EvidenceList';

/** Both sides are in view at once. Everything behind them is one tap away. */
export function PitchDetails({ research }: { research: PitchView }) {
  const { pitch, skeptic_memo: memo, scorecards, sources } = research;
  const evidence = [...pitch.evidence, ...(memo?.evidence ?? [])];
  const pointing = (direction: 'supports' | 'opposes' | 'neutral') =>
    evidence.filter((item) => item.direction === direction);
  const unknowns = [...pitch.unknowns, ...(memo?.missing_evidence ?? [])];

  return (
    <>
      <Card>
        <AppText variant="small" tone="accent">
          The case for
        </AppText>
        <AppText>{pitch.variant_view}</AppText>
      </Card>
      <SkepticCard memo={memo ?? { headline: null, strongest_case: pitch.bear_case }} />
      {scorecards.length > 0 && <Findings scorecards={scorecards} />}
      <Section title="Details">
        <List>
          <Disclosure title="What the company does">
            <AppText>{pitch.business}</AppText>
          </Disclosure>
          <EvidenceList title="Evidence for it" evidence={pointing('supports')} sources={sources} />
          <EvidenceList
            title="Evidence against it"
            evidence={pointing('opposes')}
            sources={sources}
          />
          <EvidenceList title="Neutral evidence" evidence={pointing('neutral')} sources={sources} />
          <Disclosure title="The manager’s answer to the short desk">
            <AppText>{pitch.response_to_skeptic}</AppText>
          </Disclosure>
          <Lines title="What nobody knows yet" items={unknowns} />
          {pitch.valuation !== null && (
            <Disclosure title="What a share might be worth">
              <DetailRow label="If things go badly" value={money(pitch.valuation.bear)} />
              <DetailRow label="As expected" value={money(pitch.valuation.base)} />
              <DetailRow label="If things go well" value={money(pitch.valuation.bull)} />
              <AppText variant="small" tone="muted">
                Estimates, not predictions. {pitch.valuation.method}
              </AppText>
            </Disclosure>
          )}
          <Disclosure title="Size and plan">
            <DetailRow
              label="Suggested size"
              value={`${percent(pitch.suggested_weight)} of the account`}
              explanation="The safety rules may allow less."
            />
            <DetailRow label="Look at it again" value={date(pitch.review_on)} />
          </Disclosure>
          <Lines
            title="What could change the price"
            items={pitch.catalysts.map(({ description, expected_on: day }) =>
              day === null ? description : `${description} (${date(day)})`,
            )}
          />
          <Lines title="Reasons to sell later" items={pitch.kill_criteria} />
        </List>
      </Section>
    </>
  );
}

function Lines({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <Disclosure title={title}>
      {items.map((item, index) => (
        <AppText key={index}>• {item}</AppText>
      ))}
    </Disclosure>
  );
}
