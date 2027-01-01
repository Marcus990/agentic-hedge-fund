import { useLocalSearchParams } from 'expo-router';

import type { CompanyStudy } from '@/api';
import { AppText, ProfitChart, ResourceView, Screen, Section, SessionNotice } from '@/components';
import { Findings, SkepticCard } from '@/features/research/Findings';
import { useResource } from '@/hooks/use-resource';
import { usePairedSession } from '@/session';

export default function CompanyScreen() {
  const { symbol } = useLocalSearchParams<{ symbol: string }>();
  const { client } = usePairedSession();
  const resource = useResource(client.latestRun);
  const company = resource.data?.companies.find((item) => item.symbol === symbol);
  return (
    <Screen
      title={company?.company_name ?? symbol}
      isRefreshing={resource.isRefreshing}
      onRefresh={resource.refresh}
    >
      <SessionNotice />
      <ResourceView resource={resource}>
        {() =>
          company === undefined ? (
            <AppText tone="muted">The latest run did not study {symbol}.</AppText>
          ) : (
            <Study company={company} />
          )
        }
      </ResourceView>
    </Screen>
  );
}

function Study({ company }: { company: CompanyStudy }) {
  const { symbol, skeptic_memo: memo, yearly_profits: profits, scorecards, gaps } = company;
  return (
    <>
      <AppText variant="small" tone="muted">
        {symbol} · Research, not advice to buy
      </AppText>
      {profits.length > 0 && (
        <Section title="Profit by year">
          <ProfitChart years={profits} />
        </Section>
      )}
      <Findings scorecards={scorecards} gaps={gaps} />
      {memo !== null && <SkepticCard memo={memo} />}
    </>
  );
}
