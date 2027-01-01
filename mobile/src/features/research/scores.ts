import type { CompanyStudy, Scorecard, SkepticMemo } from '@/api';
import type { Score } from '@/components';
import { AGENTS } from '@/features/labels';

/** Every analyst that was asked, also the ones without a usable answer. */
export function scoresOf({ scorecards, gaps }: Pick<CompanyStudy, 'scorecards' | 'gaps'>): Score[] {
  return [
    ...scorecards.map(({ agent, score }: Scorecard) => ({ name: AGENTS[agent], score })),
    ...gaps
      .filter(({ agent }) => agent !== 'skeptic')
      .map(({ agent }) => ({ name: AGENTS[agent], score: null })),
  ].sort((a, b) => a.name.localeCompare(b.name));
}

/** The main worry in a few words. Older memos have none, so their first sentence stands in. */
export function concern({ headline, strongest_case: text }: Worry): string {
  return headline ?? firstSentence(text);
}

export type Worry = Pick<SkepticMemo, 'headline' | 'strongest_case'>;

function firstSentence(text: string): string {
  return /^.+?[.!?](?=\s+[A-Z])/s.exec(text)?.[0] ?? text;
}
