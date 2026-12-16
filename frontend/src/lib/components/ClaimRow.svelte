<script lang="ts">
	import SourceChip from './SourceChip.svelte';
	import type { BlockedClaim, Claim } from '../types.ts';

	let {
		claim, editing = false, text = $bindable(''), removed = $bindable(false), active = null, onselect, big = false, why
	}: {
		claim: Claim; editing?: boolean; text?: string; removed?: boolean; active?: string | null;
		onselect?: (id: string) => void; big?: boolean; why?: BlockedClaim;
	} = $props();

	const ok = $derived(claim.status === 'verified');
	const canEdit = $derived(editing && ok);
</script>

<div class="claim" class:unverified={!ok} class:removed>
	<span class={ok ? 'ok' : 'bad'} aria-label={ok ? 'verified' : 'unverified'}>{ok ? '✓' : '✗'}</span>
	<div>
		{#if canEdit}
			<div class="editrow">
				<textarea bind:value={text} rows="2" disabled={removed} aria-label="Claim text"></textarea>
				<label class="rm"><input type="checkbox" bind:checked={removed} /> Remove</label>
			</div>
			<div class="chips">
				{#each claim.source_ids as s (s)}<SourceChip id={s} active={active === s} {onselect} />{/each}
			</div>
		{:else}
			<span class="txt" class:big>{claim.text}</span>
			{#each claim.source_ids as s (s)}<SourceChip id={s} active={active === s} {onselect} />{/each}
			{#if claim.edited}<span class="ed">edited</span>{/if}
			{#if !ok}
				<div>
					<span class="reason">
						Blocked · {why?.reasons.map((r) => `${r.title} ${r.text}`).join(' ') || claim.fail_reasons.join(' · ') || 'Failed a check.'} Left out of the final brief.
					</span>
				</div>
			{/if}
		{/if}
	</div>
</div>

<style>
	.claim { display: grid; grid-template-columns: 22px 1fr; gap: 6px; padding: 6px 0; line-height: 1.55; }
	.ok { color: var(--up); font-weight: 700; }
	.bad { color: var(--red); font-weight: 700; }
	.unverified .txt { text-decoration: line-through; color: var(--faint); }
	.removed { opacity: 0.5; }
	.big { font-size: 18px; line-height: 1.5; font-weight: 560; letter-spacing: -0.01em; }
	.reason { display: inline-block; margin-top: 4px; font-size: 12px; color: var(--red); background: var(--red-bg); padding: 2px 8px; border-radius: 6px; }
	.ed { font-size: 11px; color: var(--accent); margin-left: 6px; }
	.editrow { display: flex; gap: 10px; align-items: flex-start; }
	textarea {
		flex: 1; font: inherit; line-height: 1.5; padding: 8px 10px; border: 1px solid var(--border-strong);
		border-radius: 8px; resize: vertical; background: var(--surface);
	}
	textarea:focus { outline: 2px solid var(--accent-bg); border-color: var(--accent); }
	.rm { font-size: 12px; color: var(--muted); display: flex; gap: 5px; align-items: center; padding-top: 8px; white-space: nowrap; }
	.chips { margin-top: 4px; margin-left: -3px; }
</style>
