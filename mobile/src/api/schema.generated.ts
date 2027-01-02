// Generated from docs/openapi.json by `npm run api:generate`. Do not edit.
import { z } from 'zod';

export const AccountMode = z.enum(['paper', 'live']);
export type AccountMode = z.infer<typeof AccountMode>;

export const Account = z.object({
  id: z.guid(),
  name: z.string().min(1).max(40).regex(new RegExp('^[^\\x00-\\x1f]*$')),
  mode: AccountMode,
  created_at: z.iso.datetime(),
});
export type Account = z.infer<typeof Account>;

export const AccountNameRequest = z.object({
  name: z.string().min(1).max(40).regex(new RegExp('^[^\\x00-\\x1f]*$')),
});
export type AccountNameRequest = z.infer<typeof AccountNameRequest>;

export const ActivityKind = z.enum([
  'order_approved',
  'order_skipped',
  'order_submitted',
  'order_rejected',
  'kill_switch_on',
  'kill_switch_off',
  'live_trading_on',
  'live_trading_off',
  'preferences_changed',
  'position_closed',
  'dividend_paid',
]);
export type ActivityKind = z.infer<typeof ActivityKind>;

export const OrderSide = z.enum(['buy', 'sell']);
export type OrderSide = z.infer<typeof OrderSide>;

export const OrderView = z.object({
  id: z.guid(),
  account_id: z.guid(),
  pitch_id: z.union([z.guid(), z.null()]),
  mode: AccountMode,
  symbol: z.string().regex(new RegExp('^[A-Z][A-Z0-9]{0,5}([.-][A-Z]{1,2})?$')),
  side: OrderSide,
  quantity: z.int().gt(0),
  limit_price: z.string(),
  created_at: z.iso.datetime(),
  expires_at: z.iso.datetime(),
});
export type OrderView = z.infer<typeof OrderView>;

export const ActivityItem = z.object({
  id: z.int(),
  kind: ActivityKind,
  occurred_at: z.iso.datetime(),
  order: z.union([OrderView, z.null()]),
  details: z.array(z.string()),
});
export type ActivityItem = z.infer<typeof ActivityItem>;

export const ActivityPage = z.object({
  items: z.array(ActivityItem),
  next_cursor: z.union([z.int(), z.null()]),
});
export type ActivityPage = z.infer<typeof ActivityPage>;

export const ActivityState = z.enum(['waiting', 'working', 'done', 'failed', 'idle']);
export type ActivityState = z.infer<typeof ActivityState>;

export const AgentRole = z.enum([
  'fundamentals',
  'filings',
  'catalyst',
  'regulatory',
  'street',
  'technical',
  'trend_scout',
  'creator_crowd',
  'skeptic',
  'portfolio_manager',
  'position_monitor',
  'performance_reviewer',
]);
export type AgentRole = z.infer<typeof AgentRole>;

export const Inflow = z.object({ source: z.string().min(1), facts: z.union([z.int(), z.null()]) });
export type Inflow = z.infer<typeof Inflow>;

export const AgentActivity = z.object({
  agent: AgentRole,
  state: ActivityState,
  symbol: z.union([
    z.string().regex(new RegExp('^[A-Z][A-Z0-9]{0,5}([.-][A-Z]{1,2})?$')),
    z.null(),
  ]),
  accepted: z.int(),
  rejected: z.int(),
  reads: z.array(Inflow),
  hears: z.array(AgentRole),
});
export type AgentActivity = z.infer<typeof AgentActivity>;

export const AgentModelView = z.object({
  agent: AgentRole,
  model: z.string(),
  custom: z.boolean(),
});
export type AgentModelView = z.infer<typeof AgentModelView>;

export const Results = z.object({
  finished_ideas: z.int(),
  unscored_ideas: z.int(),
  average_return: z.union([z.string(), z.null()]),
  index_return: z.union([z.string(), z.null()]),
});
export type Results = z.infer<typeof Results>;

export const AgentRecord = z.object({ agent: AgentRole, liked: Results, doubted: Results });
export type AgentRecord = z.infer<typeof AgentRecord>;

export const AssetKind = z.enum(['stock', 'etf']);
export type AssetKind = z.infer<typeof AssetKind>;

export const BrokerAccountView = z.object({
  name: z.string(),
  ending: z.string(),
  is_cash: z.boolean(),
  connected_as: z.union([z.string(), z.null()]),
});
export type BrokerAccountView = z.infer<typeof BrokerAccountView>;

export const Catalyst = z.object({
  description: z.string().min(1),
  expected_on: z.union([z.iso.date(), z.null()]),
});
export type Catalyst = z.infer<typeof Catalyst>;

export const CheckupStatus = z.enum(['steady', 'watch', 'look']);
export type CheckupStatus = z.infer<typeof CheckupStatus>;

export const CitedNumber = z.object({ fact_id: z.string().min(1), value: z.string() });
export type CitedNumber = z.infer<typeof CitedNumber>;

export const Direction = z.enum(['supports', 'opposes', 'neutral']);
export type Direction = z.infer<typeof Direction>;

export const EvidenceKind = z.enum([
  'fundamentals',
  'insider_activity',
  'market_event',
  'product_demand',
  'creator_attention',
  'analyst_opinion',
  'price_action',
]);
export type EvidenceKind = z.infer<typeof EvidenceKind>;

export const Evidence = z.object({
  kind: EvidenceKind,
  direction: Direction,
  statement: z.string().min(1),
  fact_ids: z.array(z.string().min(1)).min(1),
  numbers: z.array(CitedNumber),
});
export type Evidence = z.infer<typeof Evidence>;

export const SourceView = z.object({
  fact_id: z.string(),
  source: z.string(),
  url: z.union([z.string(), z.null()]),
  published_at: z.iso.datetime(),
});
export type SourceView = z.infer<typeof SourceView>;

export const CheckupView = z.object({
  status: CheckupStatus,
  headline: z.string(),
  summary: z.string(),
  evidence: z.array(Evidence),
  sources: z.array(SourceView),
  watch_for: z.array(z.string()),
  created_at: z.iso.datetime(),
});
export type CheckupView = z.infer<typeof CheckupView>;

export const RejectionReason = z.enum([
  'refused',
  'truncated',
  'invalid_output',
  'failed_checks',
  'model_unavailable',
]);
export type RejectionReason = z.infer<typeof RejectionReason>;

export const Gap = z.object({ agent: AgentRole, reason: RejectionReason });
export type Gap = z.infer<typeof Gap>;

export const Scorecard = z.object({
  id: z.guid(),
  agent: AgentRole,
  symbol: z.string().regex(new RegExp('^[A-Z][A-Z0-9]{0,5}([.-][A-Z]{1,2})?$')),
  created_at: z.iso.datetime(),
  score: z.int().min(1).max(5),
  confidence: z.string(),
  summary: z.string().min(1),
  evidence: z.array(Evidence),
  warnings: z.array(z.string().min(1)),
  unknowns: z.array(z.string().min(1)),
});
export type Scorecard = z.infer<typeof Scorecard>;

export const SkepticMemo = z.object({
  id: z.guid(),
  symbol: z.string().regex(new RegExp('^[A-Z][A-Z0-9]{0,5}([.-][A-Z]{1,2})?$')),
  created_at: z.iso.datetime(),
  headline: z.union([z.string().min(1), z.null()]),
  strongest_case: z.string().min(1),
  evidence: z.array(Evidence),
  missing_evidence: z.array(z.string().min(1)),
  kill_criteria: z.array(z.string().min(1)).min(1),
});
export type SkepticMemo = z.infer<typeof SkepticMemo>;

export const YearlyAmount = z.object({ year_ends_on: z.iso.date(), amount: z.int() });
export type YearlyAmount = z.infer<typeof YearlyAmount>;

export const CompanyStudy = z.object({
  symbol: z.string().regex(new RegExp('^[A-Z][A-Z0-9]{0,5}([.-][A-Z]{1,2})?$')),
  company_name: z.union([z.string(), z.null()]),
  scorecards: z.array(Scorecard),
  skeptic_memo: z.union([SkepticMemo, z.null()]),
  gaps: z.array(Gap),
  yearly_profits: z.array(YearlyAmount),
});
export type CompanyStudy = z.infer<typeof CompanyStudy>;

export const DeviceView = z.object({
  id: z.guid(),
  name: z.string(),
  paired_at: z.iso.datetime(),
  revoked_at: z.union([z.iso.datetime(), z.null()]),
  is_current: z.boolean(),
});
export type DeviceView = z.infer<typeof DeviceView>;

export const Level = z.enum(['off', 'low', 'normal', 'high']);
export type Level = z.infer<typeof Level>;

export const DialView = z.object({
  name: z.string(),
  level: Level,
  default: Level,
  why: z.string(),
  study: z.union([z.string(), z.null()]),
  can_turn_off: z.boolean(),
});
export type DialView = z.infer<typeof DialView>;

export const FieldProblem = z.object({ field: z.string(), problem: z.string() });
export type FieldProblem = z.infer<typeof FieldProblem>;

export const ErrorDetail = z.object({
  code: z.string(),
  message: z.string(),
  fields: z.array(FieldProblem),
});
export type ErrorDetail = z.infer<typeof ErrorDetail>;

export const ErrorResponse = z.object({ error: ErrorDetail });
export type ErrorResponse = z.infer<typeof ErrorResponse>;

export const Health = z.object({ status: z.literal('ok') });
export type Health = z.infer<typeof Health>;

export const HoldingView = z.object({
  symbol: z.string(),
  name: z.union([z.string(), z.null()]),
  kind: AssetKind,
  sector: z.union([z.string(), z.null()]),
  quantity: z.string(),
  sellable_shares: z.int(),
  average_cost: z.string(),
  market_price: z.string(),
  market_value: z.string(),
  unrealized_gain: z.string(),
  weight: z.string(),
  opened_at: z.union([z.iso.datetime(), z.null()]),
  review_reasons: z.array(z.string()),
  stopped_trading: z.boolean(),
  checkup: z.union([CheckupView, z.null()]),
});
export type HoldingView = z.infer<typeof HoldingView>;

export const Valuation = z.object({
  bear: z.string(),
  base: z.string(),
  bull: z.string(),
  method: z.string().min(1),
});
export type Valuation = z.infer<typeof Valuation>;

export const Pitch = z.object({
  id: z.guid(),
  symbol: z.string().regex(new RegExp('^[A-Z][A-Z0-9]{0,5}([.-][A-Z]{1,2})?$')),
  company_name: z.string().min(1),
  created_at: z.iso.datetime(),
  business: z.string().min(1),
  variant_view: z.string().min(1),
  evidence: z.array(Evidence).min(1),
  catalysts: z.array(Catalyst),
  valuation: z.union([Valuation, z.null()]),
  bear_case: z.string().min(1),
  response_to_skeptic: z.string().min(1),
  kill_criteria: z.array(z.string().min(1)).min(1),
  review_on: z.iso.date(),
  suggested_weight: z.string(),
  unknowns: z.array(z.string().min(1)),
});
export type Pitch = z.infer<typeof Pitch>;

export const Progress = z.enum(['working', 'partly_filled', 'filled', 'cancelled', 'failed']);
export type Progress = z.infer<typeof Progress>;

export const OrderProgressView = z.object({
  state: Progress,
  filled_quantity: z.string(),
  average_price: z.union([z.string(), z.null()]),
  problem: z.string(),
});
export type OrderProgressView = z.infer<typeof OrderProgressView>;

export const TicketState = z.enum([
  'awaiting_decision',
  'expired',
  'skipped',
  'approved',
  'check_broker',
  'submitted',
  'rejected',
]);
export type TicketState = z.infer<typeof TicketState>;

export const TicketView = z.object({
  order: OrderView,
  notional: z.string(),
  state: TicketState,
  reasons: z.array(z.string()),
  progress: z.union([OrderProgressView, z.null()]),
});
export type TicketView = z.infer<typeof TicketView>;

export const Idea = z.object({
  pitch: z.union([Pitch, z.null()]),
  ticket: z.union([TicketView, z.null()]),
  blocked_because: z.array(z.string()),
});
export type Idea = z.infer<typeof Idea>;

export const LevelChoice = z.object({ name: z.string(), level: Level });
export type LevelChoice = z.infer<typeof LevelChoice>;

export const InfluenceChange = z.object({
  agents: z.array(LevelChoice),
  sources: z.array(LevelChoice),
});
export type InfluenceChange = z.infer<typeof InfluenceChange>;

export const InfluenceView = z.object({ agents: z.array(DialView), sources: z.array(DialView) });
export type InfluenceView = z.infer<typeof InfluenceView>;

export const KillSwitchChange = z.object({ change_id: z.int(), is_on: z.literal(false) });
export type KillSwitchChange = z.infer<typeof KillSwitchChange>;

export const KillSwitchChallengeView = z.object({
  purpose: z.string(),
  nonce: z.string(),
  subject: z.string(),
  digest: z.string(),
  decision: z.string(),
  expires_at: z.iso.datetime(),
  change: KillSwitchChange,
});
export type KillSwitchChallengeView = z.infer<typeof KillSwitchChallengeView>;

export const KillSwitchView = z.object({
  is_on: z.boolean(),
  changed_at: z.union([z.iso.datetime(), z.null()]),
});
export type KillSwitchView = z.infer<typeof KillSwitchView>;

export const LiveAccountRequest = z.object({
  name: z.string().min(1).max(40).regex(new RegExp('^[^\\x00-\\x1f]*$')),
  ending: z.string().regex(new RegExp('^\\d{1,4}$')),
});
export type LiveAccountRequest = z.infer<typeof LiveAccountRequest>;

export const LiveLimitsInput = z.object({
  largest_order: z.union([z.number().max(1000000).gt(0), z.string()]),
  largest_day: z.union([z.number().max(1000000).gt(0), z.string()]),
});
export type LiveLimitsInput = z.infer<typeof LiveLimitsInput>;

export const LiveLimitsOutput = z.object({ largest_order: z.string(), largest_day: z.string() });
export type LiveLimitsOutput = z.infer<typeof LiveLimitsOutput>;

export const LiveTradingProposal = z.object({
  account_id: z.guid(),
  after_change: z.int(),
  limits: LiveLimitsOutput,
});
export type LiveTradingProposal = z.infer<typeof LiveTradingProposal>;

export const LiveTradingChallengeView = z.object({
  purpose: z.string(),
  nonce: z.string(),
  subject: z.string(),
  digest: z.string(),
  decision: z.string(),
  expires_at: z.iso.datetime(),
  change: LiveTradingProposal,
});
export type LiveTradingChallengeView = z.infer<typeof LiveTradingChallengeView>;

export const LiveTradingRequest = z.object({ limits: LiveLimitsInput });
export type LiveTradingRequest = z.infer<typeof LiveTradingRequest>;

export const SignedAnswer = z.object({ nonce: z.string(), signature: z.string() });
export type SignedAnswer = z.infer<typeof SignedAnswer>;

export const LiveTradingStart = z.object({ limits: LiveLimitsInput, answer: SignedAnswer });
export type LiveTradingStart = z.infer<typeof LiveTradingStart>;

export const LiveTradingView = z.object({
  limits: z.union([LiveLimitsOutput, z.null()]),
  changed_at: z.union([z.iso.datetime(), z.null()]),
  allowed_by_broker: z.boolean(),
});
export type LiveTradingView = z.infer<typeof LiveTradingView>;

export const ModelChoice = z.object({
  agent: z.union([AgentRole, z.null()]),
  model: z.union([z.string(), z.null()]),
});
export type ModelChoice = z.infer<typeof ModelChoice>;

export const ModelsView = z.object({
  options: z.array(z.string()),
  default: z.union([z.string(), z.null()]),
  agents: z.array(AgentModelView),
});
export type ModelsView = z.infer<typeof ModelsView>;

export const OrderChallengeView = z.object({
  purpose: z.string(),
  nonce: z.string(),
  subject: z.string(),
  digest: z.string(),
  decision: z.string(),
  expires_at: z.iso.datetime(),
  order: OrderView,
  notional: z.string(),
});
export type OrderChallengeView = z.infer<typeof OrderChallengeView>;

export const OtherKind = z.enum(['cdr', 'fund', 'stock', 'other']);
export type OtherKind = z.infer<typeof OtherKind>;

export const OtherHoldingView = z.object({
  name: z.string(),
  code: z.string(),
  symbol: z.string(),
  kind: OtherKind,
  quantity: z.string(),
  currency: z.string(),
  average_cost: z.union([z.string(), z.null()]),
  market_price: z.union([z.string(), z.null()]),
  market_value: z.union([z.string(), z.null()]),
  unrealized_gain: z.union([z.string(), z.null()]),
  us_dollar_value: z.union([z.string(), z.null()]),
  weight: z.union([z.string(), z.null()]),
  tracks: z.union([z.string(), z.null()]),
  checkup: z.union([CheckupView, z.null()]),
});
export type OtherHoldingView = z.infer<typeof OtherHoldingView>;

export const PairingRequest = z.object({
  code: z.string(),
  device_name: z.string().min(1).max(64),
  public_key: z.string(),
});
export type PairingRequest = z.infer<typeof PairingRequest>;

export const PairingResponse = z.object({ device_id: z.guid(), token: z.string() });
export type PairingResponse = z.infer<typeof PairingResponse>;

export const PaperAccountRequest = z.object({
  name: z.string().min(1).max(40).regex(new RegExp('^[^\\x00-\\x1f]*$')),
  starting_cash: z.union([z.number().min(100).max(10000000), z.string()]),
});
export type PaperAccountRequest = z.infer<typeof PaperAccountRequest>;

export const PitchView = z.object({
  pitch: Pitch,
  scorecards: z.array(Scorecard),
  skeptic_memo: z.union([SkepticMemo, z.null()]),
  sources: z.array(SourceView),
  blocked_because: z.array(z.string()),
});
export type PitchView = z.infer<typeof PitchView>;

export const PortfolioView = z.object({
  as_of: z.iso.datetime(),
  cash: z.string(),
  total_value: z.string(),
  unrealized_gain: z.string(),
  holdings: z.array(HoldingView),
  other_holdings: z.array(OtherHoldingView),
  can_sell: z.boolean(),
});
export type PortfolioView = z.infer<typeof PortfolioView>;

export const PositionChange = z.object({
  account_id: z.guid(),
  symbol: z.string().regex(new RegExp('^[A-Z][A-Z0-9]{0,5}([.-][A-Z]{1,2})?$')),
  quantity: z.int(),
  last_traded_on: z.iso.date(),
  price_per_share: z.string(),
});
export type PositionChange = z.infer<typeof PositionChange>;

export const PositionChallengeView = z.object({
  purpose: z.string(),
  nonce: z.string(),
  subject: z.string(),
  digest: z.string(),
  decision: z.string(),
  expires_at: z.iso.datetime(),
  change: PositionChange,
  proceeds: z.string(),
});
export type PositionChallengeView = z.infer<typeof PositionChallengeView>;

export const PositionClose = z.object({
  price_per_share: z.union([z.number().min(0).max(1000000), z.string()]),
  answer: SignedAnswer,
});
export type PositionClose = z.infer<typeof PositionClose>;

export const PositionProposal = z.object({
  price_per_share: z.union([z.number().min(0).max(1000000), z.string()]),
});
export type PositionProposal = z.infer<typeof PositionProposal>;

export const RiskLimitsOutput = z.object({
  max_pick_sleeve: z.string(),
  max_position: z.string(),
  max_sector: z.string(),
  min_order_value: z.string(),
  warn_trades_per_week: z.int().min(0),
  max_trades_per_week: z.int().min(0),
  max_trades_per_year: z.int().min(0),
  warn_sell_within_days: z.int().min(0),
});
export type RiskLimitsOutput = z.infer<typeof RiskLimitsOutput>;

export const PreferencesContentOutput = z.object({
  horizon_years: z.int(),
  excluded_symbols: z.array(z.string().regex(new RegExp('^[A-Z][A-Z0-9]{0,5}([.-][A-Z]{1,2})?$'))),
  excluded_sectors: z.array(z.string().min(1)),
  limits: RiskLimitsOutput,
});
export type PreferencesContentOutput = z.infer<typeof PreferencesContentOutput>;

export const PreferencesChallengeView = z.object({
  purpose: z.string(),
  nonce: z.string(),
  subject: z.string(),
  digest: z.string(),
  decision: z.string(),
  expires_at: z.iso.datetime(),
  preferences: PreferencesContentOutput,
  loosens: z.array(z.string()),
});
export type PreferencesChallengeView = z.infer<typeof PreferencesChallengeView>;

export const RiskLimitsInput = z.object({
  max_pick_sleeve: z.union([z.number().min(0).max(1), z.string()]).optional(),
  max_position: z.union([z.number().min(0).max(1), z.string()]).optional(),
  max_sector: z.union([z.number().min(0).max(1), z.string()]).optional(),
  min_order_value: z.union([z.number().min(0), z.string()]).optional(),
  warn_trades_per_week: z.int().min(0).optional(),
  max_trades_per_week: z.int().min(0).optional(),
  max_trades_per_year: z.int().min(0).optional(),
  warn_sell_within_days: z.int().min(0).optional(),
});
export type RiskLimitsInput = z.infer<typeof RiskLimitsInput>;

export const PreferencesContentInput = z.object({
  horizon_years: z.int(),
  excluded_symbols: z.array(z.string().regex(new RegExp('^[A-Z][A-Z0-9]{0,5}([.-][A-Z]{1,2})?$'))),
  excluded_sectors: z.array(z.string().min(1)),
  limits: RiskLimitsInput,
});
export type PreferencesContentInput = z.infer<typeof PreferencesContentInput>;

export const PreferencesChange = z.object({
  preferences: PreferencesContentInput,
  answer: z.union([SignedAnswer, z.null()]).optional(),
});
export type PreferencesChange = z.infer<typeof PreferencesChange>;

export const PreferencesProposal = z.object({ preferences: PreferencesContentInput });
export type PreferencesProposal = z.infer<typeof PreferencesProposal>;

export const RunOutcome = z.enum(['running', 'finished', 'cut_short', 'stopped']);
export type RunOutcome = z.infer<typeof RunOutcome>;

export const RunReport = z.object({
  started_at: z.iso.datetime(),
  finished_at: z.union([z.iso.datetime(), z.null()]),
  outcome: RunOutcome,
  stopped_at: z.union([z.string(), z.null()]),
  stopped_because: z.union([z.string(), z.null()]),
  companies: z.array(CompanyStudy),
});
export type RunReport = z.infer<typeof RunReport>;

export const RunSummary = z.object({
  started_at: z.iso.datetime(),
  outcome: RunOutcome,
  companies: z.int(),
  undecided: z.int(),
});
export type RunSummary = z.infer<typeof RunSummary>;

export const SaleRequest = z.object({ quantity: z.int().min(1) });
export type SaleRequest = z.infer<typeof SaleRequest>;

export const SaleView = z.object({ ticket: TicketView, warnings: z.array(z.string()) });
export type SaleView = z.infer<typeof SaleView>;

export const SourceStep = z.object({
  name: z.string().min(1),
  detail: z.string(),
  failed: z.boolean(),
  finished_at: z.iso.datetime(),
});
export type SourceStep = z.infer<typeof SourceStep>;

export const SourceActivity = z.object({
  source: z.string().min(1),
  state: ActivityState,
  steps: z.array(SourceStep),
});
export type SourceActivity = z.infer<typeof SourceActivity>;

export const TeamActivity = z.object({
  outcome: z.union([RunOutcome, z.null()]),
  started_at: z.union([z.iso.datetime(), z.null()]),
  finished_at: z.union([z.iso.datetime(), z.null()]),
  current_step: z.union([z.string(), z.null()]),
  sources: z.array(SourceActivity),
  agents: z.array(AgentActivity),
});
export type TeamActivity = z.infer<typeof TeamActivity>;

export const TrackRecord = z.object({
  finished_ideas: z.int(),
  unscored_ideas: z.int(),
  average_return: z.union([z.string(), z.null()]),
  index_return: z.union([z.string(), z.null()]),
  name: z.string().min(1),
});
export type TrackRecord = z.infer<typeof TrackRecord>;

export const TeamView = z.object({
  track_records: z.array(TrackRecord),
  agent_records: z.array(AgentRecord),
  research: z.array(PitchView),
});
export type TeamView = z.infer<typeof TeamView>;

export const TodayView = z.object({
  ideas: z.array(Idea),
  kill_switch_is_on: z.boolean(),
  latest_run: z.union([RunSummary, z.null()]),
});
export type TodayView = z.infer<typeof TodayView>;

export const TradeCounts = z.object({ last_7_days: z.int(), last_365_days: z.int() });
export type TradeCounts = z.infer<typeof TradeCounts>;
