import { router } from 'expo-router';

import type { RunOutcome, RunSummary } from '@/api';
import { AppText, Button, Card, Notice } from '@/components';
import { dateTime, plural } from '@/format';

/** Explains a day without ideas. Only a finished run says anything about the companies. */
export function RunStatusCard({ run, hasIdeas }: { run: RunSummary | null; hasIdeas: boolean }) {
  if (run === null) {
    if (hasIdeas) return null;
    return (
      <Card>
        <AppText variant="heading">No research yet</AppText>
        <AppText>The team has not run on your Mac yet.</AppText>
      </Card>
    );
  }
  return (
    <>
      {run.outcome === 'finished' ? !hasIdeas && <QuietDay /> : <Unfinished run={run} />}
      <Card>
        <AppText variant="heading">Latest research</AppText>
        <AppText variant="small" tone="muted">
          Started {dateTime(run.started_at)}
        </AppText>
        <AppText>{progress(run)}</AppText>
        <Button
          label="See what the team did"
          kind="secondary"
          hint="Shows what each agent said about each company"
          onPress={() => router.push('/research')}
        />
      </Card>
    </>
  );
}

function QuietDay() {
  return (
    <Card>
      <AppText variant="heading">Nothing new today</AppText>
      <AppText>
        Most days have no idea worth your attention. The team only brings one when the evidence
        holds up, so there is nothing you need to do.
      </AppText>
    </Card>
  );
}

const UNFINISHED: Record<Exclude<RunOutcome, 'finished'>, { title: string; text: string }> = {
  running: {
    title: 'The team is working',
    text: 'This can take a while. Pull down to check again.',
  },
  cut_short: {
    title: 'The research was cut short',
    text: 'Some companies never reached a decision, so having no idea about them says nothing about them.',
  },
  stopped: {
    title: 'The research stopped early',
    text: 'Something went wrong on your Mac before the team could decide.',
  },
};

export function Unfinished({ run: { outcome } }: { run: Pick<RunSummary, 'outcome'> }) {
  if (outcome === 'finished') return null;
  const { title, text } = UNFINISHED[outcome];
  return (
    <Notice tone={outcome === 'running' ? 'info' : 'caution'} title={title}>
      {text}
    </Notice>
  );
}

function progress({ companies, undecided }: RunSummary): string {
  if (companies === 0) return 'No company has been studied in this run.';
  const studied = `${plural(companies, 'company', 'companies')} studied`;
  return undecided === 0
    ? `${studied}. All of them reached a decision.`
    : `${studied}. ${undecided} did not reach a decision.`;
}
