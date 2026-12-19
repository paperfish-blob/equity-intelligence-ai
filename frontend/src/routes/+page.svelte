<script lang="ts">
	import { goto } from '$app/navigation';
	import { api } from '#lib/api.ts';
	import { claimCounts, etTime, pct, presetLabel, providerName, sessionDate, signClass } from '#lib/format.ts';
	import PickedCard from '#lib/components/PickedCard.svelte';
	import StatusChip from '#lib/components/StatusChip.svelte';
	import Skeleton from '#lib/components/Skeleton.svelte';
	import type { Provider, RunSummary, Tonight } from '#lib/types.ts';

	let data = $state<Tonight | null>(null);
	let error = $state<string | null>(null);
	let live = $state<RunSummary | null>(null);   // a run in progress
	let llm = $state(true);
	let provider = $state<Provider>('claude');
	let showLog = $state(false);
	let tickers = $state('');

	async function load() {
		try {
			data = await api.tonight();
			error = null;
			if (data.run?.status === 'running') watch(data.run.id);
		} catch (e) {
			error = (e as Error).message;
		}
	}

	let timer: ReturnType<typeof setTimeout> | undefined;
	function watch(id: number) {
		clearTimeout(timer);
		api.run(id).then((r) => {
			live = r;
			if (r.status === 'running') timer = setTimeout(() => watch(id), 2000);
			else { live = null; load(); }
		}).catch((e) => (error = (e as Error).message));
	}

	async function runNow() {
		error = null;
		try {
			const list = tickers.split(/[\s,]+/).map((t) => t.trim().toUpperCase()).filter(Boolean);
			const r = await api.startRun(list);
			live = r;
			watch(r.id);
		} catch (e) {
			error = (e as Error).message;
		}
	}

	$effect(() => {
		load();
		api.health().then((h) => { llm = h.llm; provider = h.provider; }).catch(() => {});
		return () => clearTimeout(timer);
	});

	const m = $derived(new Map((data?.market ?? []).map((e) => [e.source_id, e])));
	const num = (id: string) => {
		const v = m.get(id)?.value;
		return typeof v === 'number' ? v : null;
	};
	const total = $derived(data?.briefs.length ?? 0);
	const marketMissing = $derived((data?.market ?? []).filter((e) => e.kind === 'missing'));
</script>

<main class="page">
	<div class="header-row">
		<div>
			<div class="eyebrow">Tonight</div>
			<h1>{data?.run ? sessionDate(data.run.date) : 'No runs yet'}</h1>
			{#if data?.run}
				<div class="sub">
					Run #{data.run.id} ·
					{#if data.run.status === 'done'}finished {etTime(data.run.finished_at)}{:else}{data.run.status}{/if}
					· {data.run.presets.map(presetLabel).join(' + ')}
				</div>
			{/if}
		</div>
		<form class="runbox" onsubmit={(e) => { e.preventDefault(); runNow(); }}>
			<input class="input" placeholder="Tickers (optional), e.g. NVDA, PLTR" bind:value={tickers} disabled={!!live} />
			<button class="btn primary" disabled={!!live}>{live ? 'Running…' : 'Run now'}</button>
		</form>
	</div>

	{#if error}<div class="notice err"><b>Error</b><span>{error}</span></div>{/if}
	{#if !llm}
		<div class="notice">
			<b>{providerName(provider)} isn't configured.</b>
			<span>Runs still gather data, but every ticker becomes a data card. {#if provider === 'groq'}Set <code>GROQ_API_KEY</code>{:else}Run <code>ant auth login</code> or set <code>ANTHROPIC_API_KEY</code>{/if} in <code>backend/.env</code>, then restart the API.</span>
		</div>
	{/if}

	{#if live}
		<div class="card progress">
			<div class="card-hd"><h2>Run #{live.id} in progress</h2><span class="muted s">{live.log.length} steps</span></div>
			<div class="log">{#each live.log.slice(-8) as l, i (i)}<div>{l}</div>{/each}</div>
		</div>
	{/if}

	{#if !data && !error}
		<div class="card"><Skeleton lines={6} /></div>
	{:else if data?.run}
		<div class="tiles">
			<div class="card tile">
				<div class="eyebrow">Above 50-day</div>
				<div class="v num">{m.get('mkt:pct_above_sma50')?.display ?? '—'}</div>
				<div class="bar"><i style="width:{num('mkt:pct_above_sma50') ?? 0}%"></i></div>
			</div>
			<div class="card tile">
				<div class="eyebrow">Above 200-day</div>
				<div class="v num">{m.get('mkt:pct_above_sma200')?.display ?? '—'}</div>
				<div class="bar"><i style="width:{num('mkt:pct_above_sma200') ?? 0}%"></i></div>
			</div>
			<div class="card tile">
				<div class="eyebrow">New highs / lows</div>
				<div class="v num">{m.get('mkt:new_highs')?.display ?? '—'} / {m.get('mkt:new_lows')?.display ?? '—'}</div>
				<div class="h">US stocks, 52-week</div>
			</div>
			<div class="card tile">
				<div class="eyebrow">Reviewed</div>
				<div class="v num">{data.reviewed} of {total}</div>
				<div class="h">{Math.round(data.review_seconds / 60)} min spent tonight</div>
				<div class="bar"><i style="width:{total ? (data.reviewed / total) * 100 : 0}%; background: var(--up)"></i></div>
			</div>
		</div>

		{#if marketMissing.length}
			<div class="notice"><b>Market context incomplete.</b><span>{marketMissing.map((e) => e.display).join(' · ')}</span></div>
		{/if}

		{#if data.selection}<PickedCard selection={data.selection} />{/if}

		<div class="card">
			{#if data.briefs.length}
				<table>
					<thead>
						<tr>
							<th>Ticker</th><th class="r">Move</th><th class="r">Vol ×</th><th>Preset</th>
							<th>Suggested theme</th><th>Claims</th><th>Status</th><th></th>
						</tr>
					</thead>
					<tbody>
						{#each data.briefs as b (b.id)}
							{@const cc = claimCounts(b)}
							<tr class="click" onclick={() => goto(`/brief/${b.id}`)}>
								<td><div class="tk">{b.ticker}</div><div class="co">{b.company}{b.facts['fund:industry'] ? ` · ${b.facts['fund:industry']}` : ''}</div></td>
								<td class="r num {signClass(b.change_pct)}">{pct(b.change_pct)}</td>
								<td class="r num">{b.facts['px:vol_ratio'] ?? '—'}</td>
								<td>{#each b.presets as p (p)}<span class="tag">{presetLabel(p)}</span> {/each}</td>
								<td>
									{#if b.mode === 'data_card'}<span class="faint">—</span>
									{:else}{b.theme_final ?? b.theme_suggested ?? 'No clear theme'}
										{#if b.theme_final && b.theme_final !== b.theme_suggested}<div class="co">suggested {b.theme_suggested ?? 'none'}</div>{/if}
									{/if}
								</td>
								<td>
									{#if cc.total}
										<span class="claims"><span class="mini" class:warn={cc.ok < cc.total}><i style="width:{(cc.ok / cc.total) * 100}%"></i></span><span class="num">{cc.ok}/{cc.total}</span></span>
									{:else}<span class="faint">—</span>{/if}
								</td>
								<td><StatusChip brief={b} /></td>
								<td class="r"><a class="link" href="/brief/{b.id}" onclick={(e) => e.stopPropagation()}>{b.status === 'pending_review' ? 'Review →' : 'Open →'}</a></td>
							</tr>
						{/each}
					</tbody>
				</table>
			{:else}
				<div class="empty">No candidates tonight.</div>
			{/if}
			<div class="runlog">
				<span><b>{data.run.n_candidates}</b> candidates</span>
				<span><b>{data.run.n_briefs - data.run.n_data_cards}</b> narratives</span>
				<span><b>{data.run.n_data_cards}</b> data cards</span>
				{#if data.run.error}<span class="down">{data.run.error}</span>{/if}
				<button class="linkbtn" onclick={() => (showLog = !showLog)}>{showLog ? 'Hide' : 'Show'} run log</button>
			</div>
			{#if showLog}<div class="log full">{#each data.run.log as l, i (i)}<div>{l}</div>{/each}</div>{/if}
		</div>
		<p class="disclaimer foot">For research only. Not investment advice.</p>
	{:else if data}
		<div class="card empty">
			No runs yet. Press <b>Run now</b> to screen tonight's leaders, or enter tickers to brief specific names.
		</div>
	{/if}
</main>

<style>
	.runbox { display: flex; gap: 10px; }
	.runbox .input { width: 280px; }
	.s { font-size: 12px; }
	.progress { margin-bottom: 18px; }
	.log { font: 12px/1.6 var(--mono); color: var(--muted); padding: 12px 18px; max-height: 220px; overflow: auto; }
	.log.full { max-height: 340px; border-top: 1px solid var(--border); }
	.runlog { display: flex; align-items: center; gap: 22px; padding: 12px 18px; font-size: 12px; color: var(--muted); border-top: 1px solid var(--border); background: var(--surface-alt); }
	.runlog b { color: var(--ink); font-weight: 600; }
	.linkbtn { margin-left: auto; border: 0; background: none; color: var(--accent); font-weight: 560; font-size: 12px; }
	.claims { display: inline-flex; align-items: center; gap: 8px; }
	.mini { width: 46px; height: 5px; border-radius: 3px; background: var(--surface-alt); overflow: hidden; }
	.mini i { display: block; height: 100%; background: var(--up); }
	.mini.warn i { background: var(--amber); }
	.foot { margin-top: 14px; }
</style>
