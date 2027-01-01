import type { RejectionReason, Scorecard } from '@/api';
import { AppText, Card, Disclosure, List, ScoreMeter, Section } from '@/components';
import { AGENTS } from '@/features/labels';
import { percent } from '@/format';

import { concern, type Worry } from './scores';

const REASONS: Record<RejectionReason, string> = {
  refused: 'The AI model declined to answer.',
  truncated: 'The answer was cut off.',
  invalid_output: 'The answer could not be read.',
  failed_checks: 'The answer did not pass the fact checks, so it was not used.',
  model_unavailable: 'The AI model did not answer.',
};

interface FindingsProps {
  scorecards: readonly Scorecard[];
  gaps?: readonly { agent: Scorecard['agent']; reason: RejectionReason }[];
}

/** What each analyst said, one tap away from its score. */
export function Findings({ scorecards, gaps = [] }: FindingsProps) {
  return (
    <Section title="Analyst scores">
      <List>
        {scorecards.map((card) => (
          <Disclosure
            key={card.id}
            title={AGENTS[card.agent]}
            trailing={<ScoreMeter score={card.score} />}
            label={`${AGENTS[card.agent]}: ${card.score} out of 5`}
          >
            <AppText>{card.summary}</AppText>
            {card.warnings.map((warning, index) => (
              <AppText key={index}>Warning: {warning}</AppText>
            ))}
            <AppText variant="small" tone="muted">
              {percent(card.confidence)} sure of this
            </AppText>
          </Disclosure>
        ))}
        {gaps.map(({ agent, reason }, index) => (
          <Disclosure key={index} title={`${AGENTS[agent]}: no answer to use`}>
            <AppText tone="muted">{REASONS[reason]}</AppText>
          </Disclosure>
        ))}
      </List>
    </Section>
  );
}

/** Opens with one sentence, and holds the whole case one tap away. */
export function SkepticCard({ memo }: { memo: Worry }) {
  const short = concern(memo);
  const text = memo.strongest_case;
  // Without a headline, the first sentence is already in view.
  const rest = memo.headline === null ? text.slice(short.length).trim() : text;
  return (
    <Card>
      <AppText variant="small" tone="caution">
        The case against
      </AppText>
      <AppText>{short}</AppText>
      {rest !== '' && (
        <Disclosure title="Read the full case" hasDivider={false}>
          <AppText>{rest}</AppText>
        </Disclosure>
      )}
    </Card>
  );
}
