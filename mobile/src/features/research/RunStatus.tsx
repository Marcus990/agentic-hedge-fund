import { router } from 'expo-router';
import { StyleSheet, View } from 'react-native';

import type { RunOutcome, RunSummary } from '@/api';
import { AppText, Button, Card, Notice } from '@/components';
import { plural } from '@/format';
import { space } from '@/theme';

/** Explains a day without ideas. Only a finished run says anything about the companies. */
export function RunStatus({ run, hasIdeas }: { run: RunSummary | null; hasIdeas: boolean }) {
  if (run === null) {
    if (hasIdeas) return null;
    return (
      <Card>
        <AppText variant="heading">No research yet</AppText>
        <AppText tone="muted">The team has not run on your Mac yet.</AppText>
      </Card>
    );
  }
  if (run.outcome !== 'finished') return <Unfinished run={run} />;
  if (hasIdeas) return null;
  return (
    <Card>
      <View style={styles.text}>
        <AppText variant="heading">No new ideas</AppText>
        <AppText tone="muted">
          {plural(run.companies, 'company', 'companies')} studied. None was good enough to buy.
        </AppText>
      </View>
      <Button
        label="See the research"
        kind="secondary"
        onPress={() => router.navigate('/research')}
      />
    </Card>
  );
}

const UNFINISHED: Record<Exclude<RunOutcome, 'finished'>, { title: string; text: string }> = {
  running: { title: 'The team is working', text: 'Pull down to check again.' },
  cut_short: {
    title: 'The research was cut short',
    text: 'Some companies never reached a decision.',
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

const styles = StyleSheet.create({ text: { gap: space.xs, paddingBottom: space.xs } });
