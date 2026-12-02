<script lang="ts">
	import { api, downloadCsv } from '#lib/api.ts';
	import { child, wording } from '#lib/app.svelte.ts';
	import EntrySheet from '#lib/EntrySheet.svelte';
	import { units } from '#lib/app.svelte.ts';
	import { addDays, fmtDay, fmtDayLabel, fmtDur, fmtUnit, localDay } from '#lib/format.svelte.ts';
	import Icon from '#lib/Icon.svelte';
	import Pattern from '#lib/Pattern.svelte';
	import Timeline from '#lib/Timeline.svelte';
	import { trackers, type Entry } from '#lib/trackers.ts';
	import { layout } from '#lib/wide.svelte.ts';

	const VIEWS = [['day', 'Day'], ['week', 'Week'], ['month', 'Month'], ['list', 'List']] as const;
	let view = $state<(typeof VIEWS)[number][0]>('day');
	// Week and Month: the 7 or 30 days that end on the selected day, with the newest day first
	const span = $derived(view === 'week' ? 7 : view === 'month' ? 30 : 1);
	const days = $derived(Array.from({ length: span }, (_, i) => addDays(day, -i)));
	let day = $state(localDay());
	// types: the selected entry types. All are selected at the start.
	const all = $derived(trackers(wording()));
	let off = $state<string[]>([]);
	const types = $derived(all.filter((t) => !off.includes(t.type)));
	const SORTS: [string, string][] = [
		['time', 'Time'], ['duration', 'Duration'], ['volume', 'Volume'], ['weight', 'Weight'],
		['height', 'Length or height'], ['head', 'Head'], ['temperature', 'Temperature']
	];
	// List: a range of days, MAX_DAYS at most. With no range, the list shows all days.
	const MAX_DAYS = 180;
	let range = $state({ from: '', to: '' });
	const ranged = $derived(!!range.from && !!range.to);
	const dayCount = $derived(ranged ? Math.round((Date.parse(range.to) - Date.parse(range.from)) / 86400_000) + 1 : 0);
	let clamped = $state(false);
	let shown = $state(200); // rows on the screen for a range; "Show more" adds rows
	// Keep the range in order and not longer than MAX_DAYS: the end that you did not change moves.
	function setRange(key: 'from' | 'to', v: string) {
		const other = key === 'from' ? 'to' : 'from';
		const r = { ...range, [key]: v };
		if (v && !r[other]) r[other] = v;
		if (r.from && r.to && r.from > r.to) r[other] = v;
		clamped = !!v && Math.abs(Date.parse(r.to) - Date.parse(r.from)) / 86400_000 >= MAX_DAYS;
		if (clamped) r[other] = addDays(v, key === 'from' ? MAX_DAYS - 1 : 1 - MAX_DAYS);
		if (r.to > localDay()) r.to = localDay();
		range = v ? r : { from: '', to: '' };
	}
	let sort = $state('time');
	let dir = $state<'desc' | 'asc'>('desc');
	let entries = $state<Entry[]>([]);
	let more = $state(false);
	let loading = $state(true);
	let error = $state('');
	let edit = $state<Entry | null>(null);
	let version = $state(0);
	// Tablet Mode: Week and Month show the pattern and one selected day side by side
	const split = $derived(layout.wide && (view === 'week' || view === 'month'));
	let sel = $state('');
	const selDay = $derived(days.includes(sel) ? sel : day);
	const selEntries = $derived(entries.filter((e) => localDay(e.started_at) === selDay));

	async function load(append = false) {
		const c = child();
		if (!c) return;
		if (!types.length) return void ((entries = []), (more = false), (loading = false));
		loading = true;
		error = '';
		const q = new URLSearchParams();
		if (off.length) for (const t of types) q.append('type', t.type);
		if (view !== 'list') {
			// Week and Month start one day before, for a sleep that goes past midnight into the first day.
			q.set('from', `${addDays(day, span === 1 ? 0 : -span)}T00:00`);
			q.set('to', `${addDays(day, 1)}T00:00`);
			q.set('limit', '1000');
		} else {
			q.set('limit', ranged ? '1000' : '50');
			q.set('sort', sort);
			q.set('dir', dir);
			if (append) q.set('offset', String(entries.length));
			if (ranged) {
				q.set('from', `${range.from}T00:00`);
				q.set('to', `${addDays(range.to, 1)}T00:00`);
			}
		}
		try {
			let page = await api<Entry[]>(`/children/${c.id}/entries?${q}`);
			if (view !== 'list' || ranged) {
				// a month of a newborn can have more than 1000 entries: read all pages
				const all = [...page];
				while (page.length === 1000) {
					q.set('offset', String(all.length));
					page = await api<Entry[]>(`/children/${c.id}/entries?${q}`);
					all.push(...page);
				}
				page = all;
				shown = 200;
			}
			entries = append ? [...entries, ...page] : page;
			more = view === 'list' && !ranged && page.length === 50;
		} catch (e) {
			error = (e as Error).message;
		} finally {
			loading = false;
		}
	}

	$effect(() => {
		void [view, day, off, range, sort, dir, version, child()];
		load();
	});

	// the CSV has the same types, days and order as the list on the screen
	let exporting = $state(false);
	async function exportCsv() {
		const q = new URLSearchParams({ sort, dir });
		if (off.length) for (const t of types) q.append('type', t.type);
		if (ranged) {
			q.set('from', `${range.from}T00:00`);
			q.set('to', `${addDays(range.to, 1)}T00:00`);
		}
		exporting = true;
		error = '';
		try {
			await downloadCsv(child()!, localDay(), q.toString());
		} catch (e) {
			error = (e as Error).message;
		} finally {
			exporting = false;
		}
	}

	// the total of the selected days, for the amounts that you can add
	const total = $derived.by(() => {
		if (sort === 'volume')
			return fmtUnit('volume', entries.reduce((s, e) => s + (e.data.amount_ml ?? e.data.total_ml ?? (e.data.left_ml ?? 0) + (e.data.right_ml ?? 0)), 0), units());
		if (sort === 'duration')
			return fmtDur(entries.reduce((s, e) => s + (e.ended_at ? (Date.parse(e.ended_at) - Date.parse(e.started_at)) / 1000 : (e.data.left_seconds ?? 0) + (e.data.right_seconds ?? 0)), 0));
		return '';
	});
</script>

<svelte:head><title>History · Frecklebubby</title></svelte:head>

<div class="hist" class:wide={layout.wide}>
<div class="controls">
<h1>History</h1>
<div class="seg" role="group" aria-label="View">
	{#each VIEWS as [k, l] (k)}<button aria-pressed={view === k} onclick={() => ((entries = []), (view = k))}>{l}</button>{/each}
</div>

<details class="filters card">
	<summary>Types: {off.length ? `${types.length} of ${all.length}` : 'all'}</summary>
	<div class="row">
		<button class="ghost" disabled={!off.length} onclick={() => (off = [])}>Select all</button>
		<button class="ghost" disabled={!types.length} onclick={() => (off = all.map((t) => t.type))}>Deselect all</button>
	</div>
	<div class="types">
		{#each all as t (t.type)}
			<label class="pick"><input type="checkbox" checked={!off.includes(t.type)}
				onchange={() => (off = off.includes(t.type) ? off.filter((x) => x !== t.type) : [...off, t.type])} /> {t.label}</label>
		{/each}
	</div>
</details>

{#if view === 'list'}
	<details class="filters card">
		<summary>Days: {ranged ? `${fmtDay(range.from, { day: 'numeric', month: 'short' })} to ${fmtDay(range.to, { day: 'numeric', month: 'short' })} (${dayCount} ${dayCount === 1 ? 'day' : 'days'})` : 'all'}</summary>
		<p class="muted small">Select a first day and a last day to show only these days together. A range can have {MAX_DAYS} days at most.</p>
		<div class="range">
			<label class="field"><span>First day</span><input type="date" value={range.from} max={localDay()} onchange={(e) => setRange('from', e.currentTarget.value)} /></label>
			<label class="field"><span>Last day</span><input type="date" value={range.to} max={localDay()} onchange={(e) => setRange('to', e.currentTarget.value)} /></label>
		</div>
		{#if clamped}<p class="notice small" role="status">The range was longer than {MAX_DAYS} days. The other day moved.</p>{/if}
		<div class="row">
			{#each [[7, 'Last 7 days'], [30, 'Last 30 days']] as [n, l] (n)}
				<button class="ghost" onclick={() => ((clamped = false), (range = { from: addDays(localDay(), 1 - Number(n)), to: localDay() }))}>{l}</button>
			{/each}
			<button class="ghost" disabled={!ranged} onclick={() => ((clamped = false), (range = { from: '', to: '' }))}>All days</button>
		</div>
	</details>
	<div class="order">
		<label class="field"><span>Order by</span>
			<select bind:value={sort}>
				{#each SORTS as [k, l] (k)}<option value={k}>{l}</option>{/each}
			</select>
		</label>
		<div class="seg" role="group" aria-label="Direction">
			<button aria-pressed={dir === 'desc'} onclick={() => (dir = 'desc')}>{sort === 'time' ? 'Newest first' : 'Largest first'}</button>
			<button aria-pressed={dir === 'asc'} onclick={() => (dir = 'asc')}>{sort === 'time' ? 'Oldest first' : 'Smallest first'}</button>
		</div>
	</div>
	{#if sort !== 'time'}<p class="muted small">The list shows only the entries that have this amount.</p>{/if}
{/if}

{#if view !== 'list'}
	<div class="spread daynav">
		<button class="icon" aria-label={span === 1 ? 'Day before' : `${span} days before`} onclick={() => (day = addDays(day, -span))}><Icon name="left" /></button>
		<label class="daypick"><span class="sr-only">{span === 1 ? 'Day' : 'Last day'}</span>
			<strong>{span === 1 ? fmtDayLabel(day) : `${fmtDay(days.at(-1)!, { day: 'numeric', month: 'short' })} to ${fmtDay(day, { day: 'numeric', month: 'short' })}`}</strong>
			<input type="date" bind:value={day} max={localDay()} aria-label="Choose a day" />
		</label>
		<button class="icon" aria-label={span === 1 ? 'Next day' : `${span} days after`} disabled={day >= localDay()} onclick={() => (day = addDays(day, span) > localDay() ? localDay() : addDays(day, span))}><Icon name="right" /></button>
	</div>
{/if}

{#if error}<p class="error" role="alert">{error}</p>{/if}
</div>

<div class="data" class:split>
<section class="card">
	{#if view === 'day'}
		<Timeline {entries} onpick={(e) => (edit = e)} empty={loading ? 'Loading…' : types.length ? 'Nothing logged on this day.' : 'Select one type or more.'} />
	{:else if view !== 'list'}
		{#if !types.length}
			<p class="empty">Select one type or more.</p>
		{:else}
			<Pattern {days} {entries} tall={view === 'week'} onpick={(d) => (split ? (sel = d) : ((entries = []), (day = d), (view = 'day')))} />
		{/if}
	{:else}
		{#if !types.length}
			<p class="empty">Select one type or more.</p>
		{:else}
			{#if ranged && entries.length}
				<p class="muted small sum">{entries.length} {entries.length === 1 ? 'entry' : 'entries'} in {dayCount} {dayCount === 1 ? 'day' : 'days'}{total ? `. Total: ${total}` : ''}</p>
			{/if}
			<Timeline entries={ranged ? entries.slice(0, shown) : entries} dated onpick={(e) => (edit = e)} empty={loading ? 'Loading…' : sort === 'time' ? (ranged ? 'Nothing logged on these days.' : 'Nothing logged yet.') : 'No entry has this amount.'} />
		{/if}
		{#if more}<button class="ghost wide" disabled={loading} onclick={() => load(true)}>Show more</button>{/if}
		{#if ranged && entries.length > shown}<button class="ghost wide" onclick={() => (shown += 200)}>Show more</button>{/if}
		{#if types.length && entries.length}
			<button class="ghost wide" disabled={exporting} onclick={exportCsv}><Icon name="download" /> Download this list as CSV</button>
			<p class="muted small">The file has all entries of the selected types and days, in this order.</p>
		{/if}
	{/if}
</section>
{#if split && types.length}
	<section class="card" aria-label="The selected day">
		<h2>{fmtDayLabel(selDay)}</h2>
		<Timeline entries={selEntries} onpick={(e) => (edit = e)} empty={loading ? 'Loading…' : 'Nothing logged on this day.'} />
	</section>
{/if}
</div>
</div>

{#if edit && child()}
	<EntrySheet type={edit.type} entry={edit} childId={child()!.id} onclose={() => ((edit = null), version++)} />
{/if}

<style>
	/* Tablet Mode: the controls on the left, the data in the other room */
	.hist.wide {
		display: grid;
		grid-template-columns: minmax(320px, 380px) minmax(0, 1fr);
		gap: 0 20px;
		align-items: start;
	}
	.data.split {
		display: grid;
		grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
		gap: 0 20px;
		align-items: start;
	}
	.seg {
		margin-bottom: 10px;
	}
	.filters {
		margin-bottom: 10px;
		padding: 10px 14px;
	}
	.filters summary {
		font-weight: 700;
		line-height: 36px;
		cursor: pointer;
	}
	.row {
		display: flex;
		gap: 8px;
		margin: 8px 0;
	}
	.types {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
	}
	.pick {
		display: flex;
		gap: 10px;
		align-items: center;
		padding: 6px 0;
	}
	.order {
		display: grid;
		gap: 8px;
		margin-bottom: 10px;
	}
	.daynav {
		margin-bottom: 10px;
	}
	.daypick {
		position: relative;
		display: flex;
		flex-direction: column;
		align-items: center;
		font-size: 1.05rem;
	}
	.daypick input {
		max-width: 170px;
		min-height: 40px;
		padding: 4px 10px;
		margin-top: 4px;
	}
	.range {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 8px;
	}
	.row {
		flex-wrap: wrap;
	}
	/* two wide buttons, one under the other */
	button.wide + button.wide {
		margin-top: 12px;
	}
	.sum {
		margin: 0 0 6px;
	}
</style>
