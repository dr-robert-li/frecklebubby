<script lang="ts">
	import { page } from '$app/state';
	import { api, runJob, softMessage } from '#lib/api.ts';
	import SleepTraining from '#lib/SleepTraining.svelte';
	import { onCommand } from '#lib/voice.svelte.ts';
	import { child, refresh, toast } from '#lib/app.svelte.ts';
	import { fmtDay, localDay } from '#lib/format.svelte.ts';
	import Chat, { send } from '#lib/Chat.svelte';
	import Cites from '#lib/Cites.svelte';
	import DayNightPlan from '#lib/DayNightPlan.svelte';
	import Icon from '#lib/Icon.svelte';
	import Insights from '#lib/Insights.svelte';
	import SourceSheet, { type Citation } from '#lib/SourceSheet.svelte';
	import { layout } from '#lib/wide.svelte.ts';

	const TABS = ['ask', 'insights', 'plan', 'milestones'] as const;
	// a link can open one tab: /assistant?tab=plan
	const want = page.url.searchParams.get('tab') as (typeof TABS)[number];
	let tab = $state<(typeof TABS)[number]>(TABS.includes(want) ? want : 'ask');
	let source = $state<Citation | null>(null);
	// Tablet Mode: the chat stays on the left, and the tabs select what is next to it
	const wide = $derived(layout.wide);
	const side = $derived(wide && tab === 'ask' ? 'insights' : tab);
	let regimePlan = $state<DayNightPlan>();

	// --- the sleep plan in words, milestones ---
	let plan = $state<any>(undefined);
	let planError = $state('');
	let planBusy = $state(false);
	let milestones = $state<any>(null);
	let msError = $state('');

	const cid = $derived(child()?.id);

	$effect(() => {
		if (!cid) return;
		api(`/children/${cid}/sleep/plan`).then((p) => (plan = p)).catch((e) => ((plan = null), (planError = softMessage(e))));
		loadMilestones();
	});

	function loadMilestones() {
		api(`/children/${cid}/milestones`).then((m) => (milestones = m)).catch((e) => (msError = softMessage(e, 'Milestones are not available now.')));
	}

	// Voice commands on this page go into the chat.
	$effect(() => onCommand((text) => ((tab = 'ask'), send(text, true))));

	async function makePlan() {
		planBusy = true;
		planError = '';
		try {
			plan = await runJob(`/children/${cid}/sleep/plan`);
		} catch (e) {
			planError = softMessage(e);
		} finally {
			planBusy = false;
		}
	}

	async function achieve(item: any) {
		try {
			await api(`/children/${cid}/entries`, { method: 'POST', body: { type: 'milestone', started_at: new Date().toISOString(), data: { key: item.key, title: item.text.slice(0, 100) } } });
			toast('Milestone saved');
			loadMilestones();
			refresh();
		} catch (e) {
			msError = (e as Error).message;
		}
	}

	const cite = (list: Citation[], n: number) => list.find((c) => c.n === n);
</script>

<svelte:head><title>Assistant · Frecklebubby</title></svelte:head>

{#snippet chips(list: Citation[])}
	<Cites {list} />
{/snippet}

<h1>Assistant</h1>
<div class="asst" class:wide>
{#if wide}<div class="left"><Chat /></div>{/if}
<div class="right">
<div class="seg tabs" role="tablist" aria-label="Assistant sections">
	{#each [['ask', 'Ask'], ['insights', 'Insights'], ['plan', 'Sleep plan'], ['milestones', 'Milestones']].filter(([k]) => !wide || k !== 'ask') as [k, l] (k)}
		<button role="tab" aria-selected={side === k} onclick={() => (tab = k as typeof tab)}>{l}</button>
	{/each}
</div>

{#if side === 'ask'}
	<Chat />
{:else if side === 'insights'}
	<Insights />
{:else if side === 'plan'}
	<DayNightPlan bind:this={regimePlan} />
	<SleepTraining onchange={() => regimePlan?.reload()} />
	<section class="card" aria-label="Sleep plan">
		<h2>Sleep plan in words</h2>
		{#if plan}
			<p class="muted small">Made {fmtDay(localDay(plan.created_at), { day: 'numeric', month: 'long' })}</p>
			<p>{plan.summary}</p>
			{#if plan.advice?.length}
				<ul>
					{#each plan.advice as a, i (i)}
						<li>{a.text}{#each a.cites ?? [] as n (n)}{@const c = cite(plan.citations, n)}{#if c}<button class="mark" onclick={() => (source = c)} aria-label="Source {n}">{n}</button>{/if}{/each}</li>
					{/each}
				</ul>
			{/if}
			{@render chips(plan.citations ?? [])}
		{:else if plan === null && !planError}
			<p class="muted">The assistant can write a sleep plan in words for {child()?.name}: a summary of the day and night plan above, and tips with sources.</p>
		{/if}
		{#if planError}<p class="notice">{planError}</p>{/if}
		<button class="wide" disabled={planBusy || plan === undefined} onclick={makePlan}>
			<Icon name="sparkle" /> {planBusy ? 'Writing the sleep plan… this can take a minute' : plan ? 'Write new sleep plan' : 'Write a sleep plan'}
		</button>
		<p class="disclaimer">General information, not medical advice.</p>
	</section>
{:else}
	<section aria-label="Milestones">
		{#if msError}<p class="notice">{msError}</p>{/if}
		{#if milestones}
			<p class="muted small">Checklist from CDC "Learn the Signs. Act Early." Every child grows at their own pace.{#if milestones.corrected} The bands use the corrected age ({milestones.age_months} months from the due date), as the NHS and the AAP advise until 2 years.{/if}</p>
			{#each milestones.bands as band (band.age_months)}
				<details class="card band" open={band.age_months <= milestones.age_months + 2 && band.age_months >= milestones.age_months - 3}>
					<summary><h2>By {band.age_months} months</h2><span class="muted small">{band.items.filter((x: any) => x.achieved).length} of {band.items.length}</span></summary>
					<ul class="list">
						{#each band.items as item (item.key)}
							<li class="ms">
								{#if item.achieved}
									<span class="done" aria-label="Done"><Icon name="check" size={20} /></span>
								{:else}
									<button class="icon tick" aria-label="Mark done: {item.text}" onclick={() => achieve(item)}></button>
								{/if}
								<span>{item.text}<br /><span class="muted small dom">{item.domain}{item.achieved_at ? ` · ${fmtDay(localDay(item.achieved_at), { day: 'numeric', month: 'short' })}` : ''}</span></span>
							</li>
						{/each}
					</ul>
					<a class="small" href={band.items[0]?.source.url} target="_blank" rel="noopener">Source: {band.items[0]?.source.publisher}</a>
				</details>
			{/each}
		{:else if !msError}
			<p class="empty">Loading…</p>
		{/if}
	</section>
{/if}

</div>
</div>

{#if source}<SourceSheet {source} onclose={() => (source = null)} />{/if}

<style>
	.asst.wide {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 0 20px;
		align-items: start;
	}
	/* the chat stays in view when the other column is long */
	.asst.wide .left {
		position: sticky;
		top: 12px;
	}
	.asst.wide .left :global(.msgs) {
		max-height: calc(100vh - 420px);
		overflow-y: auto;
	}
	.tabs {
		margin-bottom: 14px;
	}
	.tabs button {
		font-size: 0.85rem;
		padding: 6px 4px;
	}
	.mark {
		display: inline-block;
		border-radius: 999px;
		min-height: 24px;
		min-width: 24px;
		padding: 0 6px;
		margin: 0 2px;
		font-size: 0.75rem;
		vertical-align: super;
		background: var(--lavender);
	}
	.band summary {
		display: flex;
		justify-content: space-between;
		align-items: center;
		cursor: pointer;
		min-height: 44px;
		list-style: none;
	}
	.band summary h2 {
		margin: 0;
	}
	.ms {
		display: flex;
		gap: 12px;
		align-items: flex-start;
	}
	.tick {
		background: var(--surface);
		border: 2px solid var(--muted);
		width: 44px;
		height: 44px;
		border-radius: 12px;
	}
	.dom::first-letter {
		text-transform: uppercase;
	}
	.done {
		width: 44px;
		height: 44px;
		flex: none;
		display: grid;
		place-items: center;
		background: var(--mint);
		border-radius: 12px;
		color: var(--ink-strong);
	}
</style>
