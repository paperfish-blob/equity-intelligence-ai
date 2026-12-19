<script lang="ts">
	import { pct, signClass } from '../format.ts';
	import type { Selection } from '../types.ts';

	let { selection }: { selection: Selection } = $props();

	let open = $state(false);

	const NAMES: Record<string, string> = { new_highs: 'New 52-week highs', top_gainers: 'Top gainers' };

	const sel = $derived(selection.kind === 'screens' ? selection : null);
	const perIndustry = $derived.by(() => {
		const out = new Map<string, number>();
		for (const p of sel?.picked ?? []) out.set(p.industry, (out.get(p.industry) ?? 0) + 1);
		return out;
	});
	const maxPerf = $derived(Math.max(0.1, ...(sel?.industries ?? []).map((i) => Math.abs(i.perf_week ?? 0))));
	const kept = $derived((sel?.screens ?? []).reduce((n, s) => n + s.kept, 0));
	const passed = $derived(sel ? Math.max(0, sel.unique - sel.picked.length) : 0);

	const summary = $derived(sel ? [
		`${sel.top_industries} strongest industries this week`,
		...sel.screens.map((s) => `${NAMES[s.name] ?? s.label} ${s.failed ? 'failed' : `${s.total} found → ${s.kept} kept`}`),
		`${sel.picked.length} picked by the day's move`
	].join(' · ') : '');

	function listing(items: string[]): string {
		return items.length < 2 ? items.join('') : `${items.slice(0, -1).join(', ')} and ${items.at(-1)}`;
	}
</script>

<section class="card pick">
	<div class="card-hd">
		<div>
			<h2>How tonight's stocks were picked</h2>
			{#if sel}
				<div class="muted s summary">{summary}</div>
			{:else if selection.kind === 'manual'}
				<div class="muted s summary">
					Picked by hand: {listing(selection.tickers)} {selection.tickers.length === 1 ? 'was' : 'were'} typed into Run now, so no screens ran.
				</div>
			{/if}
		</div>
		{#if sel}
			<button type="button" class="linkbtn" aria-expanded={open} onclick={() => (open = !open)}>{open ? 'Hide steps ⌃' : 'Show steps ⌄'}</button>
		{/if}
	</div>

	{#if sel && open}
		{#if sel.live_market}
			<div class="notice live"><b>The market was open.</b><span>This run screened that day's live movers, so the moves below were still changing.</span></div>
		{/if}
		<div class="steps">
			<div class="step">
				<div class="sh">
					<h3>1. This week's {sel.top_industries} strongest industries</h3>
					<a class="link s" href={sel.industries_url} target="_blank" rel="noopener noreferrer">Open on Finviz ↗</a>
				</div>
				<p class="muted s">Finviz industry groups, sorted by Finviz's 1-week performance figure.</p>
				<table class="ind">
					<thead><tr><th>Industry</th><th class="r">1-week</th><th class="r">Picked</th></tr></thead>
					<tbody>
						{#each sel.industries as i (i.name)}
							{@const n = perIndustry.get(i.name) ?? 0}
							<tr class:has={n > 0}>
								<td title={i.name}>{i.name}</td>
								<td class="r num">
									<span class="bar"><i class:neg={(i.perf_week ?? 0) < 0} style="width:{(Math.abs(i.perf_week ?? 0) / maxPerf) * 100}%"></i></span>
									<span class="pv {signClass(i.perf_week)}">{pct(i.perf_week)}</span>
								</td>
								<td class="r num" class:faint={!n}>{n}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>

			<div class="step">
				<h3>2. Two Finviz screens, kept only in those industries</h3>
				<p class="muted s">Both screens: {listing(sel.filters)}.</p>
				{#each sel.screens as s (s.name)}
					<div class="screen">
						<div>
							<div class="sn">{NAMES[s.name] ?? s.label}</div>
							{#if s.failed}
								<div class="s down">The screen failed: {s.failed}</div>
							{:else}
								<div class="s num">{s.total} found → <b>{s.kept} kept</b></div>
								{#if s.read !== null && s.total !== null && s.read < s.total}
									<div class="s muted">Only the {s.read} biggest movers were read.</div>
								{/if}
							{/if}
						</div>
						{#if s.url}<a class="link s" href={s.url} target="_blank" rel="noopener noreferrer">Open ↗</a>{/if}
					</div>
				{/each}
			</div>

			<div class="step">
				<h3>3. Ranked by the day's move, top {sel.cap} kept</h3>
				<p class="muted s num">
					{sel.unique} {sel.unique === 1 ? 'stock' : 'stocks'} passed{#if kept > sel.unique} ({kept - sel.unique} passed both screens){/if}
					→ {sel.picked.length} picked
				</p>
				<ol class="picks">
					{#each sel.picked as p (p.ticker)}
						<li><b>{p.ticker}</b><span class="muted ind-n" title={p.industry}>{p.industry}</span><span class="num {signClass(p.change_pct)}">{pct(p.change_pct)}</span></li>
					{/each}
				</ol>
				{#if sel.passed_over?.length}
					<p class="muted s">
						Passed the screens but moved less, so not picked:
						{#each sel.passed_over as p, i (p.ticker)}{i ? ', ' : ''}<b class="ink">{p.ticker}</b> <span class={signClass(p.change_pct)}>{pct(p.change_pct)}</span>{/each}.
					</p>
				{:else if passed}
					<p class="muted s">{passed} more {passed === 1 ? 'stock' : 'stocks'} passed the screens but moved less, so {passed === 1 ? 'it wasn’t' : 'they weren’t'} picked.</p>
				{/if}
				{#if sel.live_market}
					<p class="muted s">Moves as the screen showed them mid-session. The list below uses each stock's close.</p>
				{/if}
				<p class="muted s">Prices, news and earnings for each pick then come from Yahoo Finance and Finviz, listed on each brief.</p>
			</div>
		</div>
		{#if sel.recorded === 'log'}
			<p class="faint s note">This run is older than the saved record, so these steps were rebuilt from its log.</p>
		{/if}
	{/if}
</section>

<style>
	.pick { margin-bottom: 18px; }
	.s { font-size: 12px; }
	.num { font-variant-numeric: tabular-nums; }
	.summary { margin-top: 3px; }
	.linkbtn { border: 0; background: none; color: var(--accent); font-weight: 560; font-size: 12px; white-space: nowrap; cursor: pointer; }
	.live { margin: 14px 18px 0; }
	.steps { display: grid; grid-template-columns: 1.25fr 1fr 1fr; }
	.step { padding: 16px 18px; min-width: 0; }
	.step + .step { border-left: 1px solid var(--border); }
	.sh { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; }
	h3 { margin: 0; font-size: 13.5px; font-weight: 650; }
	.step p { margin: 4px 0 10px; }
	.ind { table-layout: fixed; width: 100%; }
	.ind th { font-size: 11px; font-weight: 600; color: var(--muted); text-align: left; padding: 4px 0; }
	.ind th:nth-child(2) { width: 120px; }
	.ind th:nth-child(3) { width: 52px; }
	.ind td { padding: 5px 0; font-size: 12.5px; border-top: 1px solid var(--border); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.ind tr.has td:first-child { font-weight: 600; }
	.bar { display: inline-block; width: 44px; height: 5px; border-radius: 3px; background: var(--surface-alt); overflow: hidden; vertical-align: middle; margin-right: 6px; }
	.bar i { display: block; height: 100%; background: var(--up); }
	.bar i.neg { background: var(--down); }
	.pv { display: inline-block; min-width: 50px; }
	.r { text-align: right; }
	.screen { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; padding: 10px 0; border-top: 1px solid var(--border); }
	.sn { font-weight: 600; font-size: 13px; }
	.picks { list-style: none; margin: 0 0 10px; padding: 0; }
	.picks li { display: grid; grid-template-columns: 56px minmax(0, 1fr) auto; gap: 8px; padding: 5px 0; border-top: 1px solid var(--border); font-size: 12.5px; }
	.ind-n { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.ink { color: var(--ink); font-weight: 600; }
	.note { margin: 0; padding: 0 18px 14px; }
	@media (max-width: 1000px) {
		.steps { grid-template-columns: 1fr; }
		.step + .step { border-left: 0; border-top: 1px solid var(--border); }
	}
</style>
