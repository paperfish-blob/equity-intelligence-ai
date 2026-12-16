import type {
	Backtest, Brief, BriefDetail, EvalRun, Forward, GoldenScores, GoldenStatus, Health, Metrics, PriceSeries,
	ReviewRequest, RunSummary, Theme, Tonight
} from './types.ts';

// Empty base = same origin; the dev server proxies /api to the backend on :8100.
const BASE = ((import.meta.env.VITE_API_URL as string | undefined) ?? '').replace(/\/$/, '');

export class ApiError extends Error {
	constructor(public status: number, message: string) {
		super(message);
	}
}

async function req<T>(method: 'GET' | 'POST' | 'PUT', path: string, body?: unknown): Promise<T> {
	let res: Response;
	try {
		res = await fetch(BASE + path, {
			method,
			headers: body === undefined ? undefined : { 'content-type': 'application/json' },
			body: body === undefined ? undefined : JSON.stringify(body)
		});
	} catch {
		throw new ApiError(0, 'Cannot reach the API. Is the backend running on port 8100?');
	}
	if (!res.ok) {
		let msg = res.statusText;
		try {
			const j = await res.json();
			msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail ?? j);
		} catch { /* keep statusText */ }
		throw new ApiError(res.status, msg);
	}
	return res.json() as Promise<T>;
}

function qs(params: Record<string, string | number | undefined | null>): string {
	const p = new URLSearchParams();
	for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v));
	const s = p.toString();
	return s ? `?${s}` : '';
}

export const api = {
	health: () => req<Health>('GET', '/api/health'),

	tonight: (runId?: number) => req<Tonight>('GET', `/api/tonight${qs({ run_id: runId })}`),
	runs: (limit = 30) => req<RunSummary[]>('GET', `/api/runs${qs({ limit })}`),
	run: (id: number) => req<RunSummary>('GET', `/api/runs/${id}`),
	startRun: (tickers?: string[]) => req<RunSummary>('POST', '/api/runs', { tickers: tickers?.length ? tickers : null }),

	briefs: (f: { date?: string; ticker?: string; theme?: string; status?: string; since?: string; limit?: number } = {}) =>
		req<Brief[]>('GET', `/api/briefs${qs(f)}`),
	brief: (id: number) => req<BriefDetail>('GET', `/api/briefs/${id}`),
	review: (id: number, body: ReviewRequest) => req<Brief>('POST', `/api/briefs/${id}/review`, body),
	flagBlock: (id: number, claimId: string, flagged: boolean) =>
		req<{ flags: string[] }>('PUT', `/api/briefs/${id}/claims/${claimId}/flag`, { flagged }),
	themes: () => req<Theme[]>('GET', '/api/themes'),
	prices: (ticker: string, until?: string) => req<PriceSeries>('GET', `/api/prices/${ticker}${qs({ until })}`),
	forward: (since?: string) => req<Forward>('GET', `/api/forward${qs({ since })}`),

	metrics: (days = 28) => req<Metrics>('GET', `/api/metrics${qs({ days })}`),
	evalRuns: <S = GoldenScores | Backtest>(kind?: 'golden' | 'backtest', limit = 20) =>
		req<EvalRun<S>[]>('GET', `/api/eval/runs${qs({ kind, limit })}`),
	golden: () => req<GoldenStatus>('GET', '/api/eval/golden'),
	goldenBuild: (n = 50) => req<{ set: string; items: number }>('POST', `/api/eval/golden/build${qs({ n })}`),
	goldenRun: (label?: string) => req<{ started: boolean }>('POST', `/api/eval/golden/run${qs({ label })}`),
	backtest: () => req<Backtest>('POST', '/api/eval/backtest')
};
