<script lang="ts">
	import { api, downloadCsv } from '#lib/api.ts';
	import { child, units, wording } from '#lib/app.svelte.ts';
	import BarChart, { average } from '#lib/BarChart.svelte';
	import { addDays, fmtDay, fmtDur, localDay, round, toUnit, unitLabel, type UnitKind } from '#lib/format.svelte.ts';
	import GrowthChart from '#lib/GrowthChart.svelte';
	import Icon from '#lib/Icon.svelte';
	import SupportReport from '#lib/SupportReport.svelte';

	let end = $state(localDay());
	// the charts show the 7 or 30 days that end on `end`
	let span = $state<7 | 30>(7);
	const period = $derived(span === 7 ? 'week' : 'month');
	let report = $state<any>(null);
	let growth = $state<any>(null);
	let metric = $state<'weight' | 'height' | 'head'>('weight');
	let error = $state('');
	let exporting = $state(false);

	$effect(() => {
		const c = child();
		if (!c) return;
		const to = end;
		api(`/children/${c.id}/reports/daily?from=${addDays(to, 1 - span)}&to=${to}`).then((r) => (report = r)).catch((e) => (error = e.message));
	});
	$effect(() => {
		const c = child();
		if (c) api(`/children/${c.id}/growth`).then((g) => (growth = g)).catch((e) => (error = e.message));
	});

	const days = $derived(report?.days ?? []);
	const labels = $derived(days.map((d: any) => (span === 7 ? fmtDay(d.date, { weekday: 'short' }) : fmtDay(d.date, { day: 'numeric', month: 'short' }))));
	const hours = (s: number) => Math.round((s / 3600) * 10) / 10;
	const rec = $derived(report?.sleep_recommendations?.[0]);
	const avgSleep = $derived(average(days.map((d: any) => d.sleep.total_seconds)));

	const KIND: Record<string, UnitKind> = { weight: 'weight', height: 'length', head: 'length' };
	const KEY = { weight: 'weight_kg', height: 'height_cm', head: 'head_cm' } as const;
	const conv = (v: number) => round(KIND[metric], toUnit(KIND[metric], v, units()), units());
	const pts = $derived(
		(growth?.points ?? [])
			.filter((p: any) => p[KEY[metric]] != null)
			.map((p: any) => ({ age: p.age_months, v: conv(p[KEY[metric]]), pct: p[`${metric}_percentile`] }))
	);
	const latest = $derived(pts.at(-1));

	async function exportCsv() {
		const c = child()!;
		exporting = true;
		try {
			await downloadCsv(c, localDay());
		} catch (e) {
			error = (e as Error).message;
		} finally {
			exporting = false;
		}
	}
</script>

<svelte:head><title>Reports · Frecklebubby</title></svelte:head>

<div class="top">
<h1>Reports</h1>
{#if error}<p class="error" role="alert">{error}</p>{/if}

<div class="support"><SupportReport /></div>

<div class="period">
<div class="seg" role="group" aria-label="Period">
	<button aria-pressed={span === 7} onclick={() => (span = 7)}>Week</button>
	<button aria-pressed={span === 30} onclick={() => (span = 30)}>Month</button>
</div>
<div class="spread week">
	<button class="icon" aria-label="Earlier {period}" onclick={() => (end = addDays(end, -span))}><Icon name="left" /></button>
	<strong>{fmtDay(addDays(end, 1 - span), { day: 'numeric', month: 'short' })} – {fmtDay(end, { day: 'numeric', month: 'short' })}</strong>
	<button class="icon" aria-label="Later {period}" disabled={end >= localDay()} onclick={() => (end = addDays(end, span) > localDay() ? localDay() : addDays(end, span))}><Icon name="right" /></button>
</div>
<p class="small muted">The dotted line in each chart is the average of a day. Days before the first logged day do not count.</p>
</div>
</div>

<div class="charts">
{#if report}
	<section class="card">
		<BarChart title="Sleep (hours)" {labels} fmt={(v) => `${Math.round(v * 10) / 10} h`}
			band={rec ? [rec.min_hours, rec.max_hours] : null}
			series={[
				{ label: 'Night', color: 'var(--s1)', values: days.map((d: any) => hours(d.sleep.night_seconds)) },
				{ label: 'Naps', color: 'var(--s2)', values: days.map((d: any) => hours(d.sleep.nap_seconds)) }
			]} />
		<p class="small muted">Average {hours(avgSleep)} h a day.
			{#if rec}Common range for this age: {rec.min_hours}–{rec.max_hours} h (<a href={rec.citation.url} target="_blank" rel="noopener">{rec.citation.publisher} {rec.citation.year ?? ''}</a>).{/if}</p>
	</section>
	<section class="card">
		<BarChart title="Feeds" counts {labels} series={[{ label: 'Feeds', color: 'var(--s1)', values: days.map((d: any) => d.feeds.count) }]} />
		<p class="small muted">Breastfeeding and bottle feeds.</p>
	</section>
	<section class="card">
		<BarChart title={wording() === 'diaper' ? 'Diapers' : 'Nappies'} counts {labels}
			series={[
				{ label: 'Wee', color: 'var(--s1)', values: days.map((d: any) => d.nappies.wet) },
				{ label: 'Poo', color: 'var(--s2)', values: days.map((d: any) => d.nappies.dirty) }
			]} />
	</section>
	{#if days.some((d: any) => d.play?.count)}
		{@const tr = report.tummy_recommendation}
		<section class="card">
			<BarChart title="Play per day (minutes)" {labels} fmt={(v) => `${Math.round(v)} min`}
				line={tr ? { value: tr.minutes, label: `${tr.minutes} min tummy time` } : null}
				series={[
					{ label: 'Tummy time', color: 'var(--s1)', values: days.map((d: any) => Math.round(d.play.tummy_seconds / 60)) },
					{ label: 'Other play', color: 'var(--s2)', values: days.map((d: any) => Math.round(Math.max(0, d.play.seconds - d.play.tummy_seconds) / 60)) }
				]} />
			<p class="small muted">Indoor play, outdoor play and tummy time with an end time. Time with two timers at once counts once.
				{#if tr}{tr.text} (<a href={tr.citation.url} target="_blank" rel="noopener">WHO {tr.citation.year ?? ''}</a>){/if}</p>
		</section>
	{/if}
	{#if days.some((d: any) => d.confined?.count)}
		<section class="card">
			<BarChart title="Confined time per day (minutes)" {labels} fmt={(v) => `${Math.round(v)} min`}
				series={[{ label: 'Confined', color: 'var(--s1)', values: days.map((d: any) => Math.round(d.confined.seconds / 60)) }]} />
			<p class="small muted">Time in a car seat, pram, bouncer, swing, carrier or high chair. Longest without a break in this {period}:
				{fmtDur(Math.max(...days.map((d: any) => d.confined.longest_seconds)))}.</p>
		</section>
	{/if}
	{#if days.some((d: any) => d.bath_count)}
		<section class="card">
			<BarChart title="Baths" counts {labels} series={[{ label: 'Baths', color: 'var(--s1)', values: days.map((d: any) => d.bath_count) }]} />
			<p class="small muted">{days.reduce((a: number, d: any) => a + d.bath_count, 0)} baths in this {period}.</p>
		</section>
	{/if}
	{#if days.some((d: any) => d.crying?.count)}
		<section class="card">
			<BarChart title="Crying per day (minutes)" {labels} fmt={(v) => `${Math.round(v)} min`}
				series={[{ label: 'Crying', color: 'var(--s1)', values: days.map((d: any) => Math.round(d.crying.seconds / 60)) }]} />
			<p class="small muted">Logged crying times with an end time.</p>
		</section>
	{/if}
{:else if !error}
	<p class="empty">Loading…</p>
{/if}

<section class="card">
	<h2>Growth</h2>
	<div class="seg" role="group" aria-label="Measurement">
		{#each [['weight', 'Weight'], ['height', 'Length'], ['head', 'Head']] as [k, l] (k)}
			<button aria-pressed={metric === k} onclick={() => (metric = k as typeof metric)}>{l}</button>
		{/each}
	</div>
	{#if growth && !growth.sex}
		<p class="notice">Add the child's sex in Settings to see WHO percentile curves.</p>
	{/if}
	{#if growth?.curves?.[metric]?.length}
		<GrowthChart curve={growth.curves[metric]} points={pts} {conv} unit={unitLabel(KIND[metric], units())} />
	{/if}
	{#if latest}
		<p class="latest"><strong>{latest.v} {unitLabel(KIND[metric], units())}</strong>
			{#if latest.pct != null}· {Math.round(latest.pct)}th percentile (WHO){/if}</p>
	{:else if growth}
		<p class="empty">No {metric === 'height' ? 'length' : metric} logged yet. Log one with the Growth tile on Home.</p>
	{/if}
</section>

<section class="card">
	<h2>Export</h2>
	<p class="muted small">All entries of {child()?.name} as a CSV file for a spreadsheet.</p>
	<button class="ghost wide" disabled={exporting} onclick={exportCsv}><Icon name="download" /> Download CSV</button>
</section>
</div>

<style>
	/* Tablet Mode: the charts in two columns; the controls keep a width that is easy to use */
	:global(html[data-wide]) .top {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 0 20px;
		align-items: start;
	}
	:global(html[data-wide]) .top > :global(:not(.support, .period)) {
		grid-column: 1 / -1;
	}
	/* With a report made, the report has the full width: next to the short controls it left one column empty */
	:global(html[data-wide]) .top:has(:global(.area)) > :global(*) {
		grid-column: 1 / -1;
	}
	:global(html[data-wide]) .top:has(:global(.area)) .period {
		max-width: 560px;
	}
	:global(html[data-wide]) .charts {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 0 20px;
		align-items: start;
	}
	:global(html[data-wide]) .charts > .empty {
		grid-column: 1 / -1;
	}
	.week {
		margin: 4px 0 12px;
	}
	.seg {
		margin: 8px 0 12px;
	}
	.latest {
		margin: 8px 0 0;
		font-size: 1.05rem;
	}
</style>
