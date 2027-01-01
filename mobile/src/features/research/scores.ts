import type { CompanyStudy, Scorecard } from '@/api';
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

/** The first sentence, because a list has room for one thought. */
export function firstSentence(text: string): string {
  return /^.+?[.!?](?=\s+[A-Z])/s.exec(text)?.[0] ?? text;
}
