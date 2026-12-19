// Shapes returned by the backend (backend/app/models.py and routers).

export type Section = 'move' | 'catalyst' | 'fundamentals' | 'theme' | 'risk';
export type BriefMode = 'narrative' | 'data_card';
export type BriefStatus = 'pending_review' | 'approved' | 'edited' | 'rejected';
export type EvidenceKind = 'price' | 'fundamental' | 'earnings' | 'news' | 'market' | 'theme' | 'missing';

export interface Evidence {
	source_id: string;
	ticker: string | null;
	kind: EvidenceKind;
	field: string;
	value: number | string | null;
	display: string;
	url: string | null;
	source_name: string;
	fetched_at: string;
	published_at: string | null;
}

export interface ClaimValue { source_id: string; value: number }

export interface Claim {
	id: string;
	section: Section;
	text: string;
	source_ids: string[];
	values: ClaimValue[];
	status: 'verified' | 'unverified';
	fail_reasons: string[];
	fail_kind: 'source' | 'number' | 'date' | 'catalyst' | 'advice' | 'theme' | null;
	checks: { values_total: number; values_ok: number; numbers_total: number; numbers_ok: number };
	judge_quote: string | null;
	edited: boolean;
}

export interface Brief {
	id: number;
	run_id: number;
	ticker: string;
	company: string;
	date: string;
	mode: BriefMode;
	status: BriefStatus;
	claims: Claim[];
	theme_suggested: string | null;
	theme_final: string | null;
	fallback_reasons: string[];
	missing_sources: string[];
	footer?: string;
	prompt_version: string;
	model: string | null;
	presets: string[];
	change_pct: number | null;
	created_at: string | null;
	updated_at: string | null;
}

export interface TonightBrief extends Brief { facts: Record<string, string> }

export interface RunSummary {
	id: number;
	date: string;
	status: 'running' | 'done' | 'failed';
	started_at: string;
	finished_at: string | null;
	presets: string[];
	n_candidates: number;
	n_briefs: number;
	n_data_cards: number;
	error: string | null;
	log: string[];
}

export interface Tonight {
	run: RunSummary | null;
	briefs: TonightBrief[];
	market: Evidence[];
	reviewed: number;
	review_seconds: number;
	/** How the run's stocks were picked. Missing from an API started before it was added. */
	selection?: Selection | null;
}

export interface PickedStock { ticker: string; change_pct: number | null; industry: string; presets: string[] }

export interface ScreenRecord {
	name: string;
	label: string;
	url: string | null;
	total: number | null;
	/** Rows read before the industry filter; null on runs rebuilt from the log. */
	read: number | null;
	kept: number;
	failed: string | null;
}

/** 'log' means the record was rebuilt from an older run's log lines. */
export type Selection =
	| { kind: 'manual'; recorded: 'run' | 'log'; tickers: string[] }
	| {
		kind: 'screens';
		recorded: 'run' | 'log';
		industries_url: string;
		top_industries: number;
		industries: { name: string; perf_week: number | null }[];
		filters: string[];
		screens: ScreenRecord[];
		unique: number;
		cap: number;
		picked: PickedStock[];
		/** Stocks that passed a screen but moved less than the picks; null when not recorded. */
		passed_over: PickedStock[] | null;
		live_market?: boolean;
	};

export type CheckKey = 'source' | 'number' | 'date' | 'news' | 'theme' | 'advice';
export type CheckState = 'passed' | 'blocked' | 'not_run';
export type CauseKey = 'no_reason' | 'too_many' | 'move' | 'old_prices' | 'no_draft';

export interface BlockedClaim {
	claim_id: string;
	section: Section;
	reasons: { check: CheckKey; title: string; text: string; triggers: string[] }[];
	checks: Partial<Record<CheckKey, CheckState>>;
}

/** What each check found on one brief (backend/app/explain.py, check_results). */
export interface CheckResults {
	per_check: Record<CheckKey, { applies: number; passed: number; blocked: number }>;
	numbers: { total: number; ok: number };
	number_example: { text: string; source_id: string; display: string } | null;
	date_sentences: number;
	source_tags: number;
}

/** Why sentences were blocked, worked out by backend/app/explain.py. */
export interface Explain {
	results?: CheckResults;                    // missing from an API started before it existed
	causes: { key: CauseKey; text: string }[];
	blocked: BlockedClaim[];
	checks: Record<CheckKey, number | null> | null;   // blocked sentences per check; null = nothing to check
	prices_as_of: string | null;               // set only when prices stop before the brief's date
	max_blocked: number;
}

export interface SharedSource { url: string | null; kind: EvidenceKind; source_name: string; count: number }

export interface BriefDetail {
	brief: Brief;
	evidence: Evidence[];
	run_briefs: { id: number; ticker: string; status: BriefStatus; mode: BriefMode }[];
	news_age: Record<string, number>;
	/** Market and theme facts the run collected, counted by page. Missing from an API started before it was added. */
	shared_sources?: SharedSource[];
	/** Shared market and theme facts that no sentence cites. Missing from an API started before it was added. */
	unused_shared?: Evidence[];
	freshness_days: number;
	explain: Explain;
	flags: string[];
}

export interface Theme { name: string; definition: string; etfs: string[] }

export interface PriceSeries {
	ticker: string;
	url: string;
	dates: string[];
	close: (number | null)[];
	sma50: (number | null)[];
	sma200: (number | null)[];
	volume: number[];
}

export interface ReviewRequest {
	action: 'approve' | 'edit' | 'reject';
	theme_final?: string | null;
	edits?: { id: string; text: string }[];
	removed_claim_ids?: string[];
	seconds_open: number;
	note?: string | null;
}

export interface Metric {
	type: string;
	metric: string;
	target: string;
	actual: number | null;
	unit: 'min' | 'ratio' | 'count';
	met: boolean;
}

export interface Metrics { window_days: number; since: string; briefs: number; nights: number; metrics: Metric[] }

export interface GoldenScores {
	set: string;
	items: number;
	numeric_match: number | null;
	citation_coverage: number | null;
	catalyst_grounding: number | null;
	advice_leaks: number;
	fallback_rate: number;
	gates: Record<string, boolean>;
	passed: boolean;
}

export type HorizonStats = Record<string, { mean: number | null; n: number }>;

export interface Backtest {
	horizons: number[];
	tagged: HorizonStats;
	equal_weight: HorizonStats;
	by_theme: Record<string, HorizonStats>;
	n: number;
}

export interface EvalRun<S = GoldenScores | Backtest> {
	id: number;
	kind: 'golden' | 'backtest';
	label: string;
	prompt_version: string;
	model: string;
	scores: S;
	created_at: string;
}

export type Provider = 'claude' | 'groq';
export interface Health { status: string; llm: boolean; provider: Provider }
export interface GoldenStatus { set: string; items: number; running: boolean; llm: boolean; provider: Provider }

export type Forward = Record<string, Record<string, number | null>>;
