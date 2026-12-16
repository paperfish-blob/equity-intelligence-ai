<script lang="ts">
	import { ago, etTime } from '../format.ts';
	import type { BlockedClaim, Claim, Evidence } from '../types.ts';

	let {
		evidence, claim = null, why, age = null, freshDays = 5
	}: { evidence: Evidence | null; claim?: Claim | null; why?: BlockedClaim; age?: number | null; freshDays?: number } = $props();

	const isNews = $derived(evidence?.kind === 'news');
	const fresh = $derived(age === null || age <= freshDays);
	const judgeFailed = $derived(claim?.status === 'unverified' && claim.fail_kind === 'catalyst');
	const advice = $derived(claim?.fail_kind === 'advice');
</script>

<div class="card panel">
	{#if !evidence}
		<div class="eyebrow">Source</div>
		<p class="muted hint">Click a source chip such as <span class="src">news:1</span> to see the evidence behind a claim.</p>
	{:else}
		<div class="hd">
			<div class="eyebrow">Source</div>
			<span class="src on">{evidence.source_id}</span>
		</div>
		{#if isNews}
			<div class="headline">{evidence.display}</div>
			<div class="muted small">
				{[evidence.source_name, evidence.published_at && etTime(evidence.published_at, true), ago(evidence.published_at)].filter(Boolean).join(' · ')}
			</div>
		{:else if evidence.kind === 'missing'}
			<div class="headline">{evidence.display}</div>
		{:else}
			<div class="muted small field">{evidence.field}</div>
			<div class="value num">{evidence.display}</div>
			<div class="muted small">{evidence.source_name}</div>
		{/if}
		<div class="muted small">Fetched {etTime(evidence.fetched_at, true)}</div>

		{#if claim?.judge_quote}
			<div class="quote">“{claim.judge_quote}”</div>
		{/if}

		{#if claim}
			<div class="checks">
				{#if isNews}
					<div class:no={!fresh}>{fresh ? '✓' : '✗'} {age === null ? 'Freshness unknown' : `${fresh ? 'Fresh' : 'Stale'}: ${age} of ${freshDays} trading days old`}</div>
					{#if claim.section === 'catalyst' && why?.checks.news !== 'not_run'}
						<div class:no={judgeFailed}>{judgeFailed ? '✗' : '✓'} Grounding judge: {judgeFailed ? 'headline does not support the claim' : 'headline supports the claim'}</div>
					{/if}
				{:else if claim.checks.values_total}
					<div class:no={claim.checks.values_ok < claim.checks.values_total}>
						{claim.checks.values_ok === claim.checks.values_total ? '✓' : '✗'} Numbers match: {claim.checks.values_ok} of {claim.checks.values_total} cited values
					</div>
				{/if}
				{#if why?.checks.advice !== 'not_run'}
					<div class:no={advice}>{advice ? '✗ Advice filter: flagged' : '✓ Advice filter: clean'}</div>
				{/if}
			</div>
		{/if}

		{#if evidence.url}
			<a class="link open" href={evidence.url} target="_blank" rel="noopener noreferrer">{isNews ? 'Open article' : 'Open source'} ↗</a>
		{/if}
	{/if}
</div>

<style>
	.panel { padding: 18px; }
	.hd { display: flex; justify-content: space-between; align-items: center; }
	.hint { margin-top: 10px; font-size: 13px; }
	.headline { font-size: 15px; font-weight: 600; line-height: 1.45; margin: 10px 0 6px; }
	.field { margin-top: 10px; }
	.value { font-size: 22px; font-weight: 650; margin: 2px 0 4px; }
	.small { font-size: 12px; margin-top: 2px; }
	.quote { margin-top: 12px; padding: 10px 12px; border-left: 3px solid var(--accent); background: var(--surface-alt); border-radius: 0 8px 8px 0; font-size: 13px; color: var(--muted); }
	.checks { margin-top: 14px; display: flex; flex-direction: column; gap: 8px; font-size: 13px; }
	.checks > div { color: var(--ink); }
	.checks > div.no { color: var(--red); }
	.open { display: inline-block; margin-top: 14px; }
</style>
