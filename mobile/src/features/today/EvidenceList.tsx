import { Linking, StyleSheet, View } from 'react-native';

import type { Evidence, SourceView } from '@/api';
import { AppText, Card } from '@/components';
import { sourceLabel } from '@/features/labels';
import { date } from '@/format';
import { space } from '@/theme';

const KINDS: Record<Evidence['kind'], string> = {
  fundamentals: 'Company accounts',
  insider_activity: 'Trades by company insiders',
  market_event: 'Market news or prices',
  product_demand: 'Demand for its products',
  creator_attention: 'Attention online',
};

interface EvidenceListProps {
  title: string;
  evidence: Evidence[];
  sources: SourceView[];
}

export function EvidenceList({ title, evidence, sources }: EvidenceListProps) {
  if (evidence.length === 0) return null;
  return (
    <Card>
      <AppText variant="heading">{title}</AppText>
      {evidence.map((item, index) => (
        <View key={index} style={styles.item}>
          <AppText>
            <AppText variant="strong">{KINDS[item.kind]}: </AppText>
            {item.statement}
          </AppText>
          {distinct(sources.filter(({ fact_id: id }) => item.fact_ids.includes(id))).map(
            (source) => (
              <Source key={source.fact_id} source={source} />
            ),
          )}
        </View>
      ))}
    </Card>
  );
}

function Source({ source: { source, url, published_at: publishedAt } }: { source: SourceView }) {
  const text = `Source: ${sourceLabel(source)}, ${date(publishedAt)}`;
  // Only web pages. A link of any other kind could open another app.
  if (url === null || !url.startsWith('https://')) {
    return (
      <AppText variant="small" tone="muted">
        {text}
      </AppText>
    );
  }
  return (
    <AppText
      variant="small"
      tone="muted"
      accessibilityRole="link"
      style={styles.link}
      onPress={() => void Linking.openURL(url).catch(() => undefined)}
    >
      {text}
    </AppText>
  );
}

/** Several facts often come from one document, which needs to be named only once. */
function distinct(sources: SourceView[]): SourceView[] {
  const byText = new Map(
    sources.map((item) => [`${item.source} ${item.url} ${date(item.published_at)}`, item]),
  );
  return [...byText.values()];
}

const styles = StyleSheet.create({
  item: { gap: space.xs },
  link: { textDecorationLine: 'underline' },
});
