<script lang="ts">
	let { lines = 3, height = 14 }: { lines?: number; height?: number } = $props();
</script>

<div class="sk">
	{#each Array(lines) as _, i (i)}
		<div class="skeleton" style="height:{height}px; width:{i === lines - 1 ? 60 : 100}%"></div>
	{/each}
</div>

<style>
	.sk { display: flex; flex-direction: column; gap: 10px; padding: 18px; }
</style>
