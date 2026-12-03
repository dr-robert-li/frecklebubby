<script lang="ts">
	import { api, softMessage } from '#lib/api.ts';
	import { app, loadMe, refresh, units, wording } from '#lib/app.svelte.ts';
	import Back from '#lib/Back.svelte';
	import { fmtAgo, fmtDay, fmtTime, localDay } from '#lib/format.svelte.ts';
	import { entryDetail, tracker, type Entry } from '#lib/trackers.ts';

	type Job = { id: number; status: 'pending' | 'running' | 'done' | 'failed'; progress: { stage?: string; children?: number; entries?: Record<string, number>; skipped?: number; review?: number }; error: string | null };
	type HbChild = { cid: string; name: string; child_id: number | null };
	type Sync = { enabled: boolean; review: number; every_hours?: number; lookback_hours?: number; last_run_at?: string | null; error?: string | null; children: number[] };
	type Side = Pick<Entry, 'type' | 'started_at' | 'ended_at' | 'data' | 'notes'>;
	type Clash = { id: number; kind: 'double' | 'edited'; child_id: number; mine: Side; theirs: Side };
	type Left = { id: number; kind: 'double' | 'deleted'; child_id: number; theirs: Side };
	const EVERY = [1, 2, 3, 4, 6, 8, 12, 24];
	const BACK = [24, 48, 72, 96, 120, 144, 168];
	const hours = (n: number) => (n === 1 ? '1 hour' : `${n} hours`);
	const days = (n: number) => (n === 24 ? '24 hours' : `${n / 24} days`);

	let email = $state('');
	let password = $state('');
	let timezone = $state(app.me?.family?.timezone ?? 'Australia/Sydney');
	let job = $state<Job | null>(null);
	let error = $state('');
	let busy = $state(false);
	const kids = $derived(app.me?.children ?? []);
	const kidName = (id: number) => kids.find((c) => c.id === id)?.name ?? 'a child';
	// step 2: the children of the Huckleberry account. to: 'new', 'skip' or the id of a child here
	let found = $state<(HbChild & { to: string; sync: boolean })[] | null>(null);
	let every = $state(1);
	let back = $state(72);
	let sync = $state<Sync | null>(null);
	let clashes = $state<Clash[]>([]);
	let left = $state<Left[]>([]);
	const total = $derived(Object.values(job?.progress.entries ?? {}).reduce((a, b) => a + b, 0));
	const chosen = $derived((found ?? []).filter((f) => f.to !== 'skip'));

	async function loadSync() {
		try {
			sync = await api<Sync>('/import/huckleberry/sync');
			clashes = sync.review ? await api<Clash[]>('/import/huckleberry/review') : [];
			left = await api<Left[]>('/import/huckleberry/review?left_out=true');
		} catch {
			sync = null; // a server with no import
		}
	}
	loadSync();

	async function signIn(e: SubmitEvent) {
		e.preventDefault();
		busy = true;
		error = '';
		try {
			const list = await api<HbChild[]>('/import/huckleberry/children', { method: 'POST', body: { email, password, timezone } });
			found = list.map((c) => ({ ...c, to: c.child_id ? String(c.child_id) : 'new', sync: false }));
		} catch (err) {
			error = softMessage(err, 'Import is not available on this server yet.');
		}
		busy = false;
	}

	async function start() {
		busy = true;
		error = '';
		try {
			const children = chosen.map((f) => ({ cid: f.cid, child_id: f.to === 'new' ? null : Number(f.to), sync: f.sync }));
			const { job_id } = await api<{ job_id: number }>('/import/huckleberry', { method: 'POST', body: { email, password, timezone, children, every_hours: every, lookback_hours: back } });
			password = '';
			found = null;
			poll(job_id);
		} catch (err) {
			error = softMessage(err, 'Import is not available on this server yet.');
			busy = false;
		}
	}

	async function poll(id: number) {
		try {
			job = await api<Job>(`/import/jobs/${id}`);
		} catch (err) {
			error = softMessage(err, 'Lost contact with the import. Try again later.');
			busy = false;
			return;
		}
		if (job.status === 'pending' || job.status === 'running') setTimeout(() => poll(id), 2000);
		else {
			busy = false;
			if (job.status === 'done') {
				await loadMe();
				refresh();
			}
			loadSync();
		}
	}

	async function setSync(body: { every_hours?: number; lookback_hours?: number }) {
		sync = await api<Sync>('/import/huckleberry/sync', { method: 'PATCH', body });
	}
	async function stopSync() {
		await api('/import/huckleberry/sync', { method: 'DELETE' });
		loadSync();
	}
	async function decide(decision: 'mine' | 'theirs' | 'both' | 'restore', ids?: number[]) {
		await api('/import/huckleberry/review', { method: 'POST', body: { decision, ids } });
		await loadSync();
		refresh();
	}
	const when = (x: Side) => `${localDay(x.started_at) === localDay() ? 'Today' : fmtDay(localDay(x.started_at), { weekday: 'short', day: 'numeric', month: 'short' })} ${fmtTime(x.started_at)}`;
</script>

<Back title="Import from Huckleberry" />
<p class="muted">Copy children and entries from Huckleberry. You can run it again: it does not make copies twice. We do not store your Huckleberry password.</p>

{#if sync?.enabled}
	<section class="card stack">
		<h2>Keep in sync is {sync.error ? 'stopped' : 'on'}</h2>
		{#if sync.error}<p class="notice" role="alert">{sync.error}</p>{/if}
		<p class="muted">New and changed entries of {sync.children.map(kidName).join(' and ')} come from Huckleberry to Frecklebubby. Nothing goes to Huckleberry.{#if sync.last_run_at} Last sync: {fmtAgo(sync.last_run_at)}.{/if}</p>
		<label class="field"><span>Sync every</span>
			<select value={sync.every_hours} onchange={(e) => setSync({ every_hours: Number(e.currentTarget.value) })}>
				{#each EVERY as n (n)}<option value={n}>{hours(n)}</option>{/each}
			</select></label>
		<label class="field"><span>Look back</span>
			<select value={sync.lookback_hours} onchange={(e) => setSync({ lookback_hours: Number(e.currentTarget.value) })}>
				{#each BACK as n (n)}<option value={n}>{days(n)}</option>{/each}
			</select></label>
		<button class="ghost wide" onclick={stopSync}>Turn off sync</button>
		<p class="muted small">Turn off deletes the stored sign-in and its key. Your entries stay.</p>
	</section>
{/if}

{#if clashes.length}
	<section class="card stack" aria-label="Entries to review">
		<h2>{clashes.length} {clashes.length === 1 ? 'entry needs' : 'entries need'} review</h2>
		<p class="muted">These Huckleberry entries were not copied, because an entry here is the same event or you edited it here. Your entries are safe. Select what to keep.</p>
		{#each clashes as c (c.id)}
			<div class="pair">
				<p><strong>{tracker(c.mine.type, wording()).label}</strong> · {kidName(c.child_id)} · {c.kind === 'double' ? 'logged in the two apps' : 'changed in Huckleberry after your edit'}</p>
				<p class="small"><span class="who">Here</span> {when(c.mine)} · {entryDetail(c.mine as Entry, units(), wording())}</p>
				<p class="small"><span class="who">Huckleberry</span> {when(c.theirs)} · {entryDetail(c.theirs as Entry, units(), wording())}</p>
				<div class="row">
					<button class="ghost" onclick={() => decide('mine', [c.id])}>Keep mine</button>
					<button class="ghost" onclick={() => decide('theirs', [c.id])}>Use Huckleberry</button>
					{#if c.kind === 'double'}<button class="ghost" onclick={() => decide('both', [c.id])}>Keep both</button>{/if}
				</div>
			</div>
		{/each}
		{#if clashes.length > 1}<button class="ghost wide" onclick={() => decide('mine')}>Keep mine for all</button>{/if}
	</section>
{/if}

{#if left.length}
	<details class="card">
		<summary>{left.length} Huckleberry {left.length === 1 ? 'entry' : 'entries'} left out</summary>
		<p class="muted">These entries stay out of Frecklebubby, because you deleted them here or kept your entry. You can bring one back.</p>
		{#each left as c (c.id)}
			<div class="pair">
				<p><strong>{tracker(c.theirs.type, wording()).label}</strong> · {kidName(c.child_id)} · {c.kind === 'deleted' ? 'deleted here' : 'you kept yours'}</p>
				<p class="small">{when(c.theirs)} · {entryDetail(c.theirs as Entry, units(), wording())}</p>
				<div class="row"><button class="ghost" onclick={() => decide('restore', [c.id])}>Bring back</button></div>
			</div>
		{/each}
	</details>
{/if}

{#if !found}
	<form class="card stack" onsubmit={signIn}>
		<label class="field"><span>Huckleberry email</span><input type="email" bind:value={email} required autocomplete="off" /></label>
		<label class="field"><span>Huckleberry password</span><input type="password" bind:value={password} required autocomplete="off" /></label>
		<label class="field"><span>Time zone of the data</span><input bind:value={timezone} required /></label>
		{#if error}<p class="notice" role="alert">{error}</p>{/if}
		<button class="wide" type="submit" disabled={busy}>{busy ? (job ? 'Importing…' : 'Signing in…') : 'Sign in to Huckleberry'}</button>
	</form>
{:else}
	<section class="card stack">
		<h2>Where does the data go?</h2>
		{#each found as f (f.cid)}
			<fieldset class="field">
				<legend>{f.name}</legend>
				<label class="field"><span>Copy {f.name} to</span>
					<select bind:value={f.to} aria-label="Copy {f.name} to">
						<option value="new">A new child</option>
						{#each kids as c (c.id)}<option value={String(c.id)}>{c.name} (a child you have now)</option>{/each}
						<option value="skip">Do not copy</option>
					</select></label>
				{#if f.to !== 'skip'}
					<label class="pick"><input type="checkbox" bind:checked={f.sync} /> Keep {f.name} in sync</label>
				{/if}
			</fieldset>
		{/each}
		<p class="muted small">A child you have now keeps its name and birth date.</p>
		{#if chosen.some((f) => f.sync)}
			<label class="field"><span>Sync every</span>
				<select bind:value={every}>{#each EVERY as n (n)}<option value={n}>{hours(n)}</option>{/each}</select></label>
			<label class="field"><span>Look back</span>
				<select bind:value={back}>{#each BACK as n (n)}<option value={n}>{days(n)}</option>{/each}</select></label>
			<p class="muted small">Keep in sync stores a sign-in for Huckleberry on this server, encrypted. It is not your password. Each sync reads the look-back time again. An entry that you delete in Huckleberry in that time is also deleted here. Entries that you make or edit here are never changed. Huckleberry gives no official support for this, so the sync can stop to work.</p>
		{/if}
		{#if error}<p class="notice" role="alert">{error}</p>{/if}
		<button class="wide" disabled={busy || !chosen.length} onclick={start}>Start import</button>
		<button class="ghost wide" onclick={() => (found = null)}>Back</button>
	</section>
{/if}

{#if job}
	<section class="card" aria-live="polite">
		<h2>{{ pending: 'Waiting to start', running: 'Importing…', done: 'Import complete', failed: 'Import failed' }[job.status]}</h2>
		{#if job.progress.stage && job.status === 'running'}<p class="muted">Now: {job.progress.stage}</p>{/if}
		{#if job.status !== 'failed'}<progress max="1" value={job.status === 'done' ? 1 : undefined} aria-label="Import progress"></progress>{/if}
		{#if job.status === 'done'}<p>Select the child name at the top of the page to change child.</p>{/if}
		<p>{job.progress.children ?? 0} {job.progress.children === 1 ? 'child' : 'children'} · {total} entries{job.progress.skipped ? ` · ${job.progress.skipped} skipped` : ''}</p>
		{#if job.progress.review}<p class="notice">{job.progress.review} {job.progress.review === 1 ? 'entry needs' : 'entries need'} review. Look at the list on this page.</p>{/if}
		{#if Object.keys(job.progress.entries ?? {}).length}
			<ul class="counts">
				{#each Object.entries(job.progress.entries ?? {}) as [t, n] (t)}<li><span>{t}</span><strong>{n}</strong></li>{/each}
			</ul>
		{/if}
		{#if job.error}<p class="error">{job.error}</p>{/if}
	</section>
{/if}

<style>
	fieldset {
		border: 0;
		padding: 0;
		margin: 0;
	}
	legend {
		font-weight: 700;
		padding: 0;
		margin-bottom: 4px;
	}
	.pick {
		display: flex;
		align-items: center;
		gap: 10px;
		min-height: 44px;
	}
	summary {
		font-weight: 700;
		padding: 10px 0;
		cursor: pointer;
	}
	.pair {
		border-top: 1px solid var(--cloud);
		padding-top: 8px;
	}
	.pair p {
		margin: 2px 0;
	}
	.who {
		display: inline-block;
		min-width: 6.5em;
		font-weight: 700;
	}
	.row {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		margin-top: 6px;
	}
	progress {
		width: 100%;
		height: 12px;
		accent-color: var(--accent);
		margin: 8px 0;
	}
	.counts {
		list-style: none;
		padding: 0;
		margin: 0;
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
		gap: 6px;
	}
	.counts li {
		background: var(--cloud);
		border-radius: 12px;
		padding: 6px 10px;
		display: flex;
		justify-content: space-between;
	}
</style>
