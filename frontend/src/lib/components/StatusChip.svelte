<script lang="ts">
	import { statusChip } from '../format.ts';
	import type { Brief } from '../types.ts';

	let { brief }: { brief: Pick<Brief, 'status' | 'mode' | 'missing_sources' | 'claims'> } = $props();
	const chip = $derived(statusChip(brief));
</script>

<span class="chip {chip.cls}">{chip.label}</span>
