<script lang="ts">
	import { api } from '#lib/api.ts';
	import { pct, providerName } from '#lib/format.ts';
	import BacktestChart from '#lib/components/BacktestChart.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import type { Backtest, EvalRun, GoldenScores, GoldenStatus, Metric, Metrics } from '#lib/types.ts';

	let days = $state(28);
	let metrics = $state<Metrics | null>(null);
	let golden = $state<GoldenStatus | null>(null);
	let goldenRuns = $state<EvalRun<GoldenScores>[]>([]);
	let backtest = $state<EvalRun<Backtest> | null>(null);
	let label = $state('');
	let btBusy = $state(false);
	let error = $state<string | null>(null);

	const fail = (e: unknown) => (error = (e as Error).message);

	$effect(() => {
		const d = days;
		metrics = null;
		api.metrics(d).then((m) => (metrics = m)).catch(fail);
	});

	let poll: ReturnType<typeof setTimeout> | undefined;
	async function loadGolden() {
		try {
			[golden, goldenRuns] = await Promise.all([api.golden(), api.evalRuns<GoldenScores>('golden')]);
			clearTimeout(poll);
			if (golden.running) poll = setTimeout(loadGolden, 3000);
		} catch (e) { fail(e); }
	}

	$effect(() => {
		loadGolden();
		api.evalRuns<Backtest>('backtest', 1).then((r) => (backtest = r[0] ?? null)).catch(fail);
		return () => clearTimeout(poll);
	});

	async function build() {
		try { await api.goldenBuild(50); await loadGolden(); } catch (e) { fail(e); }
	}
	async function runGolden() {
		try { await api.goldenRun(label.trim() || undefined); await loadGolden(); } catch (e) { fail(e); }
	}
	async function runBacktest() {
		btBusy = true;
		try {
			await api.backtest();
			backtest = (await api.evalRuns<Backtest>('backtest', 1))[0] ?? null;
		} catch (e) { fail(e); } finally { btBusy = false; }
	}

	function actual(m: Metric): string {
		if (m.actual === null) return '—';
		if (m.unit === 'ratio') return `${(m.actual * 100).toFixed(0)}%`;
		if (m.unit === 'min') return `${m.actual.toFixed(0)} min`;
		return String(m.actual);
	}
	const score = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${(v * 100).toFixed(1)}%`);
	const themesRanked = $derived(
		backtest ? Object.entries(backtest.scores.by_theme).sort((a, b) => (b[1]['20']?.mean ?? -1e9) - (a[1]['20']?.mean ?? -1e9)) : []
	);
</script>

<main class="page">
	<div class="header-row">
		<div>
			<div class="eyebrow">Eval</div>
			<h1>Is the analyst working?</h1>
			<div class="sub">Success metrics from the spec, golden-set regression checks, and the theme backtest.</div>
		</div>
		<select class="select-native" bind:value={days} aria-label="Window">
			<option value={7}>Last 7 days</option><option value={28}>Last 4 weeks</option><option value={90}>Last 90 days</option>
		</select>
	</div>

	{#if error}<div class="notice err"><b>Error</b><span>{error}</span></div>{/if}

	<div class="card">
		<div class="card-hd">
			<h2>Success metrics</h2>
			{#if metrics}<span class="muted s">{metrics.briefs} briefs over {metrics.nights} nights since {metrics.since}</span>{/if}
		</div>
		{#if !metrics}
			<Skeleton lines={8} />
		{:else}
			<table>
				<thead><tr><th>Type</th><th>Metric</th><th>Target</th><th class="r">Actual</th><th class="r">Status</th></tr></thead>
				<tbody>
					{#each metrics.metrics as m (m.metric)}
						<tr>
							<td><span class="type" class:ns={m.type === 'North star'}>{m.type}</span></td>
							<td>{m.metric}</td>
							<td class="muted num">{m.target}</td>
							<td class="r num">{actual(m)}</td>
							<td class="r">
								{#if m.actual === null}<span class="faint">No data yet</span>
								{:else if m.met}<span class="pass">✓ On target</span>
								{:else}<span class="miss">✗ Off target</span>{/if}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		{/if}
	</div>

	<div class="grid">
		<div class="card">
			<div class="card-hd">
				<h2>Golden set</h2>
				{#if golden}<span class="muted s">set {golden.set} · {golden.items} frozen evidence packs</span>{/if}
			</div>
			<div class="card-bd controls">
				<button class="btn sm" onclick={build} disabled={golden?.running}>{golden?.items ? 'Rebuild from latest briefs' : 'Build from stored briefs'}</button>
				<input class="input sm" placeholder="Label, e.g. p-02" bind:value={label} />
				<button class="btn sm primary" onclick={runGolden} disabled={!golden?.items || !golden?.llm || golden?.running}>
					{golden?.running ? 'Running…' : 'Run'}
				</button>
			</div>
			{#if golden && !golden.llm}
				<div class="note">Running needs {providerName(golden.provider)} credentials: {#if golden.provider === 'groq'}<code>GROQ_API_KEY</code>{:else}<code>ant auth login</code> or <code>ANTHROPIC_API_KEY</code>{/if}.</div>
			{/if}
			{#if goldenRuns.length}
				<table class="gs">
					<thead><tr><th>Run</th><th class="r">Numbers</th><th class="r">Citations</th><th class="r">Grounding</th><th class="r">Advice</th><th class="r">Fallback</th><th class="r"></th></tr></thead>
					<tbody>
						{#each goldenRuns as r (r.id)}
							<tr>
								<td><div>{r.label || r.scores.set}</div><div class="co">{r.prompt_version} · {r.created_at.slice(0, 10)}</div></td>
								<td class="r num" class:miss={!r.scores.gates.numeric_match}>{score(r.scores.numeric_match)}</td>
								<td class="r num" class:miss={!r.scores.gates.citation_coverage}>{score(r.scores.citation_coverage)}</td>
								<td class="r num" class:miss={!r.scores.gates.catalyst_grounding}>{score(r.scores.catalyst_grounding)}</td>
								<td class="r num" class:miss={!r.scores.gates.advice_leaks}>{r.scores.advice_leaks}</td>
								<td class="r num" class:miss={!r.scores.gates.fallback_rate}>{score(r.scores.fallback_rate)}</td>
								<td class="r">{#if r.scores.passed}<span class="pass">Pass</span>{:else}<span class="miss">Fail</span>{/if}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			{:else}
				<div class="note">No golden runs yet. Build the set, then run it before any prompt or model change.</div>
			{/if}
			<div class="note">Gates: numbers ≥ 98% · citations 100% · grounding ≥ 95% · advice 0 · fallback &lt; 20%.</div>
		</div>

		<div class="card">
			<div class="card-hd">
				<h2>Theme backtest</h2>
				<button class="btn sm" onclick={runBacktest} disabled={btBusy}>{btBusy ? 'Running…' : backtest ? 'Re-run' : 'Run backtest'}</button>
			</div>
			{#if backtest && backtest.scores.n}
				<BacktestChart data={backtest.scores} />
				{#if themesRanked.length}
					<table class="gs">
						<thead><tr><th>Theme</th>{#each backtest.scores.horizons as h (h)}<th class="r">+{h}D</th>{/each}</tr></thead>
						<tbody>
							{#each themesRanked as [name, st] (name)}
								<tr>
									<td>{name}</td>
									{#each backtest.scores.horizons as h (h)}
										{@const c = st[String(h)]}
										<td class="r num">{c?.mean === null || c === undefined ? '—' : pct(c.mean, 2)}<span class="co"> n={c?.n ?? 0}</span></td>
									{/each}
								</tr>
							{/each}
						</tbody>
					</table>
				{/if}
				<div class="note">{backtest.scores.n} approved briefs · last run {backtest.created_at.slice(0, 16).replace('T', ' ')} UTC. A research check on the theme calls, not a trading signal.</div>
			{:else}
				<div class="empty">{backtest ? 'No approved briefs old enough to score yet.' : 'Not run yet. It needs approved briefs at least 5 sessions old.'}</div>
			{/if}
		</div>
	</div>
</main>

<style>
	.s { font-size: 12px; }
	.type { font-size: 11px; font-weight: 600; padding: 2px 7px; border-radius: 5px; background: var(--surface-alt); color: var(--muted); }
	.type.ns { background: var(--accent-bg); color: var(--accent); }
	.pass { color: var(--up); font-weight: 650; }
	.miss { color: var(--amber); font-weight: 650; }
	.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-top: 20px; align-items: start; }
	.gs td { padding: 10px 18px; }
	.gs th { padding: 10px 18px; }
	.controls { display: flex; gap: 8px; align-items: center; }
	.input.sm { height: 30px; font-size: 12px; width: 150px; }
	.note { padding: 12px 18px; border-top: 1px solid var(--border); font-size: 12px; color: var(--muted); }
	@media (max-width: 1100px) { .grid { grid-template-columns: 1fr; } }
</style>
