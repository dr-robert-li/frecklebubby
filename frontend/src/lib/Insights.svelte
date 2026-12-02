<script lang="ts">
	// The insights from the logs: on the assistant screen, and a panel of Home in the wide layout.
	import { api, softMessage } from './api';
	import { child } from './app.svelte';
	import Cites from './Cites.svelte';
	import type { Citation } from './SourceSheet.svelte';

	type Insight = { kind: string; severity: 'info' | 'attention' | 'urgent'; title: string; body: string; citations: Citation[] };
	let insights = $state<Insight[] | null>(null);
	let insightsError = $state('');
	const cid = $derived(child()?.id);
	const ORDER = { urgent: 0, attention: 1, info: 2 };

	$effect(() => {
		if (!cid) return;
		api<Insight[]>(`/children/${cid}/insights`)
			.then((r) => (insights = [...r].sort((a, b) => ORDER[a.severity] - ORDER[b.severity])))
			.catch((e) => (insightsError = softMessage(e, 'Insights are not available now.')));
	});
</script>

<section aria-label="Insights">
	{#if insightsError}
		<p class="notice">{insightsError}</p>
	{:else if insights === null}
		<p class="empty">Loading…</p>
	{:else if !insights.length}
		<p class="empty card">No insights now. Keep logging and check again later.</p>
	{:else}
		{#each insights as c, i (i)}
			<article class="card insight {c.severity}">
				<p class="sev">{c.severity === 'urgent' ? 'Urgent' : c.severity === 'attention' ? 'Look at this' : 'For your information'}</p>
				<h2>{c.title}</h2>
				<p>{c.body}</p>
				<Cites list={c.citations} />
			</article>
		{/each}
	{/if}
	<p class="disclaimer">General information, not medical advice.</p>
</section>

<style>
	.insight {
		border-left: 8px solid var(--sky);
	}
	.insight > p:not(.sev) {
		white-space: pre-line; /* development cards: one line per item */
	}
	.insight.attention {
		border-left-color: #e2a53a;
	}
	.insight.urgent {
		border: 3px solid #c2334f;
		border-left-width: 8px;
		background: var(--danger-bg);
		color: var(--danger);
	}
	.insight.urgent h2 {
		color: var(--danger);
	}
	.sev {
		font-size: 0.8rem;
		font-weight: 800;
		text-transform: uppercase;
		letter-spacing: 0.04em;
		margin-bottom: 2px;
	}
</style>
