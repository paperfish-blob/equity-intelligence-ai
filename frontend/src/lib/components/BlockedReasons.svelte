<script lang="ts">
	import SourceChip from './SourceChip.svelte';
	import { RULES, highlight, sentenceLabel } from '../rules.ts';
	import type { Brief, Explain } from '../types.ts';

	let {
		brief, explain, flags, active = null, onselect, onflag
	}: {
		brief: Brief; explain: Explain; flags: string[]; active?: string | null;
		onselect?: (id: string) => void; onflag: (claimId: string, on: boolean) => void;
	} = $props();

	const claims = $derived(new Map(brief.claims.map((c) => [c.id, c])));
	const catalystIds = $derived(brief.claims.filter((c) => c.section === 'catalyst').map((c) => c.id));
	// Reasons for the move first: they decide whether there is a brief at all.
	const blocked = $derived([...explain.blocked].sort((a, b) => Number(b.section === 'catalyst') - Number(a.section === 'catalyst')));
	const MARK = { passed: '✓', blocked: '✗', not_run: '–' };
</script>

<section class="card">
	<div class="hd">
		<h2>Why there's no written brief</h2>
		{#each explain.causes as c (c.key)}<p>{c.text}</p>{:else}{#each brief.fallback_reasons as r, i (i)}<p>{r}</p>{/each}{/each}
	</div>

	{#each blocked as b (b.claim_id)}
		{@const claim = claims.get(b.claim_id)}
		{@const on = flags.includes(b.claim_id)}
		{#if claim}
			<article>
				<div class="eyebrow">{sentenceLabel(b.claim_id, b.section, catalystIds)} · blocked</div>
				<p class="said">
					{#each highlight(claim.text, b.reasons.flatMap((r) => r.triggers)) as p, i (i)}{#if p.hit}<mark>{p.text}</mark>{:else}{p.text}{/if}{/each}
				</p>
				<div class="because">
					{#each b.reasons as r, i (i)}<div><b>{r.title}</b> {r.text}</div>{/each}
				</div>
				<ul class="steps" aria-label="Checks on this sentence">
					{#each RULES.filter((r) => r.key in b.checks) as r (r.key)}
						{@const state = b.checks[r.key]!}
						<li class={state} title={state === 'not_run' ? 'Not checked: an earlier check already blocked this' : undefined}>
							<span class="m">{MARK[state]}</span> {r.label}
						</li>
					{/each}
				</ul>
				<div class="act">
					<button type="button" class="textbtn" class:on aria-pressed={on} onclick={() => onflag(b.claim_id, !on)}>
						{on ? '✓ Flagged as a wrong block · Undo' : 'This block looks wrong'}
					</button>
					{#if claim.source_ids.length}
						<span class="muted s">Source {#each claim.source_ids as s (s)}<SourceChip id={s} active={active === s} {onselect} />{/each}</span>
					{/if}
				</div>
			</article>
		{/if}
	{/each}
</section>

<style>
	.hd { padding: 20px 24px 18px; }
	.hd h2 { font-size: 18px; }
	.hd p { margin-top: 6px; max-width: 68ch; }
	article { padding: 20px 24px; border-top: 1px solid var(--border); }
	.said { font-size: 16px; line-height: 1.5; font-weight: 540; margin: 6px 0 12px; }
	mark { background: rgba(185, 28, 28, 0.13); color: var(--red); border-radius: 4px; padding: 1px 4px; }
	.because { padding: 12px 14px; border-radius: 9px; background: var(--red-bg); font-size: 13px; display: grid; gap: 4px; }
	.because b { color: var(--red); }
	.steps { list-style: none; display: flex; flex-wrap: wrap; gap: 6px 18px; margin-top: 12px; font-size: 12px; color: var(--muted); }
	.m { font-weight: 700; }
	.passed .m { color: var(--up); }
	.blocked { color: var(--red); font-weight: 600; }
	.not_run { color: var(--faint); }
	.act { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 20px; margin-top: 14px; }
	.s { font-size: 12px; }
	.on { color: var(--up); }
</style>
