<script lang="ts">
	// The calculated day and night plan: on the assistant screen, and a panel of Home in the wide layout.
	import { api, softMessage } from './api';
	import { child } from './app.svelte';
	import Cites from './Cites.svelte';
	import SourceSheet, { type Citation } from './SourceSheet.svelte';

	/** brief: only the schedule, for a panel */
	let { brief = false }: { brief?: boolean } = $props();
	let regime = $state<any>(undefined);
	let regimeError = $state('');
	let source = $state<Citation | null>(null);
	const cid = $derived(child()?.id);
	const cite = (list: Citation[], n: number) => list.find((c) => c.n === n);

	export function reload() {
		if (cid) api(`/children/${cid}/sleep/regime`).then((r) => (regime = r)).catch((e) => ((regime = null), (regimeError = softMessage(e))));
	}
	$effect(reload);

	type Row = { kind: string; part: 'day' | 'night'; [k: string]: any };
	/** The rows in runs of one part: the day, then the night (and the day again, if the plan has that). */
	const parts = $derived.by(() => {
		const out: { part: 'day' | 'night'; rows: Row[] }[] = [];
		for (const row of (regime?.schedule ?? []) as Row[]) {
			if (out.at(-1)?.part === row.part) out.at(-1)!.rows.push(row);
			else out.push({ part: row.part, rows: [row] });
		}
		return out;
	});
</script>

<section class="card" aria-label="Day and night plan">
	<h2>Day and night plan</h2>
	{#if regime}
		<p class="muted small">One typical 24 hours for {child()?.name}, {regime.age_band}. {regime.basis === 'own' ? `The start point is ${child()?.name}'s own logs of the last ${regime.days} days.` : regime.basis === 'mixed' ? `From ${child()?.name}'s logs and typical times for the age.` : 'From typical times for the age.'}</p>
		{#if regime.confidence === 'low'}<p class="notice">{regime.notes[0].text}</p>{/if}
		{#if regime.nudges.length && !brief}
			<div class="steps" role="note" aria-label="Steps and checks in this plan">
				<h3>Steps and checks in this plan</h3>
				{#each regime.nudges as n, i (i)}
					<p>{n.text}{#each n.cites as k (k)}{@const c = cite(regime.sources, k)}{#if c}<button class="mark" onclick={() => (source = c)} aria-label="Source {k}">{k}</button>{/if}{/each}</p>
				{/each}
			</div>
		{/if}
		<!-- The day and the night are two parts with a different shade, and a label on the side. -->
		{#each parts as p, n (n)}
			<div class="part {p.part}" role="group" aria-label={p.part === 'day' ? 'Day' : 'Night'}>
				<span class="side" aria-hidden="true">{p.part === 'day' ? 'Day' : 'Night'}</span>
				<ol class="schedule">
					{#each p.rows as row, i (i)}
						<li class={row.kind} class:changed={row.change}>
							<strong>{row.time}</strong>
							<span>{row.label}{row.end ? ` to ${row.end}` : ''}{#if row.optional} <span class="tag">some days</span>{/if}{#if row.change} <span class="tag step">small step</span>{:else if row.basis !== 'own'} <span class="tag">{row.basis === 'age' ? 'typical for the age' : 'partly typical'}</span>{/if}
								{#if row.change}<br /><span class="small">{row.change}</span>{/if}
								{#if row.note}<br /><span class="muted small">{row.note}</span>{/if}
								{#if row.earliest}<br /><span class="muted small">Usually starts {row.earliest} to {row.latest}</span>{/if}</span>
						</li>
					{/each}
				</ol>
			</div>
		{/each}
		{#if regime.facts.length && !brief}
			<h3>{child()?.name}'s numbers</h3>
			<dl class="facts">
				{#each regime.facts as f (f.key)}
					<dt>{f.label}</dt>
					<dd><strong>{f.value}</strong>{#if f.basis === 'age'} <span class="tag">typical for the age</span>{:else if f.basis === 'mixed'} <span class="tag">partly typical</span>{/if}
						{#if f.usual}<br /><span class="muted small">Usually {f.usual}</span>{/if}
						{#if f.common && f.basis !== 'age'}<br /><span class="muted small">Common for the age: {f.common}</span>{/if}</dd>
				{/each}
			</dl>
		{/if}
		{#if !brief}
		<h3>Good to know</h3>
		<ul class="notes">
			{#each regime.notes as n, i (i)}
				<li>{n.text}{#each n.cites as k (k)}{@const c = cite(regime.sources, k)}{#if c}<button class="mark" onclick={() => (source = c)} aria-label="Source {k}">{k}</button>{/if}{/each}</li>
			{/each}
		</ul>
		<Cites list={regime.sources} />
		{/if}
	{:else if regime === undefined && !regimeError}
		<p class="muted">Loading…</p>
	{/if}
	{#if regimeError}<p class="notice">{regimeError}</p>{/if}
	<p class="disclaimer">The app calculates this plan from the logs. It is a guide, not a target. General information, not medical advice.</p>
</section>

{#if source}<SourceSheet {source} onclose={() => (source = null)} />{/if}

<style>
	.part {
		display: flex;
		gap: 6px;
		border-radius: 18px;
		padding: 8px 8px 2px 4px;
		margin: 0 0 8px;
	}
	.part.day {
		background: color-mix(in srgb, var(--butter) 55%, transparent);
	}
	.part.night {
		background: color-mix(in srgb, var(--accent) 22%, transparent);
	}
	/* the label on the side reads from the bottom to the top */
	.side {
		writing-mode: vertical-rl;
		transform: rotate(180deg);
		text-align: center;
		font-weight: 800;
		font-size: 0.8rem;
		letter-spacing: 0.12em;
		text-transform: uppercase;
		color: var(--ink-strong);
		opacity: 0.7;
		flex: none;
	}
	.schedule {
		list-style: none;
		padding: 0;
		margin: 0;
		flex: 1;
		min-width: 0;
	}
	.schedule li {
		display: flex;
		gap: 14px;
		padding: 8px 12px;
		border-radius: 14px;
		margin-bottom: 6px;
		background: var(--cloud);
	}
	.schedule li.nap,
	.schedule li.night,
	.schedule li.bedtime {
		background: var(--lavender);
		color: var(--ink-strong);
	}
	.schedule li.feed {
		background: var(--rose);
		color: var(--ink-strong);
		padding-top: 4px;
		padding-bottom: 4px;
		margin-left: 20px;
	}
	.schedule li.changed {
		outline: 2px dashed var(--accent);
		outline-offset: -2px;
	}
	.steps {
		border: 2px solid var(--accent);
		border-radius: 14px;
		padding: 8px 12px;
		margin: 0 0 12px;
	}
	.steps h3 {
		margin: 0 0 4px;
	}
	.steps p {
		margin: 4px 0;
	}
	.tag.step {
		border-color: var(--accent);
	}
	.tag {
		font-size: 0.75rem;
		font-weight: 700;
		padding: 1px 8px;
		border-radius: 999px;
		border: 1.5px solid var(--line);
		white-space: nowrap;
	}
	.facts {
		display: grid;
		grid-template-columns: auto 1fr;
		gap: 6px 14px;
		margin: 0 0 12px;
	}
	.facts dd {
		margin: 0;
	}
	.notes li {
		margin-bottom: 6px;
	}
	.schedule strong {
		width: 48px;
		flex: none;
		font-variant-numeric: tabular-nums;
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
</style>
