<script lang="ts">
	let { id, active = false, onselect }: { id: string; active?: boolean; onselect?: (id: string) => void } = $props();
</script>

<button type="button" class="src" class:on={active} title="Show source" onclick={() => onselect?.(id)}>{id}</button>
