<script lang="ts" module>
	import { tick, untrack } from 'svelte';
	import { streamChat, type Msg } from './chat';

	// One conversation for the app: the assistant screen and the Home panel show the same state,
	// and an answer that streams is not lost when the person changes the tab or the screen.
	const st = $state({ messages: [] as Msg[], streaming: false, error: '' });
	let asked = false; // a message was sent since the history request
	let cidNow: number | undefined;

	/** One chat turn. `voice`: a voice command (saves also what is not sure). Returns the answer, or null. */
	export async function send(text: string, voice = false): Promise<Msg | null> {
		st.error = '';
		asked = true;
		st.messages.push({ role: 'user', content: text, citations: [] });
		st.messages.push({ role: 'assistant', content: '', citations: [] });
		const answer = st.messages[st.messages.length - 1];
		st.streaming = true;
		// Show the new question at the top of the screen; the answer grows below it.
		tick().then(() => [...document.querySelectorAll('.msgs li.user')].at(-1)?.scrollIntoView({ block: 'start', behavior: 'smooth' }));
		try {
			await streamChat(cidNow!, text, answer, voice);
			return answer;
		} catch (err) {
			st.error = (err as Error).message;
			if (!answer.content && !answer.logged) st.messages.pop();
			return null;
		} finally {
			st.streaming = false;
		}
	}

</script>

<script lang="ts">
	// The chat with the assistant: on the assistant screen, and a panel of Home in the wide layout.
	import { api, softMessage } from './api';
	import { child, refresh, toast, wording } from './app.svelte';
	import type { Item } from './chat';
	import Cites from './Cites.svelte';
	import EntrySheet from './EntrySheet.svelte';
	import Icon from './Icon.svelte';
	import Proposals, { type Proposal } from './Proposals.svelte';
	import SourceSheet, { type Citation } from './SourceSheet.svelte';
	import { tracker, type Entry } from './trackers';
	import VoiceButtons from './VoiceButtons.svelte';
	import { canVoice } from './voice.svelte';

	let source = $state<Citation | null>(null);
	let question = $state('');
	let sheet = $state<{ type: Entry['type']; entry: Entry } | null>(null);
	let busyMsg = $state<number | null>(null);
	const cid = $derived(child()?.id);

	$effect(() => {
		if (!cid) return;
		// A question sent before the history arrives must not be lost: keep the local turns then.
		// untrack: this effect must run again for a new child only, not when an answer starts or ends
		if (!untrack(() => st.streaming)) ((asked = false), (st.error = ''));
		cidNow = cid;
		api<Msg[]>(`/children/${cid}/assistant/messages`).then((m) => void (asked || (st.messages = m))).catch((e) => (st.error = softMessage(e)));
	});

	function ask(e: SubmitEvent) {
		e.preventDefault();
		const text = question.trim();
		if (!text || st.streaming) return;
		question = '';
		send(text);
	}

	const canUndo = (it: Item) =>
		!!it.entry_id || ['start', 'pause', 'resume'].includes(it.timer_action ?? '') || (it.timer_action === 'switch' && it.type === 'nursing');

	async function undo(m: Msg, k: number) {
		busyMsg = m.id!;
		try {
			const r = await api<Msg>(`/children/${cid}/assistant/messages/${m.id}/undo`, { method: 'POST', body: { item: k } });
			m.logged = r.logged;
			toast('Undone');
			refresh();
		} catch (e) {
			st.error = softMessage(e);
		} finally {
			busyMsg = null;
		}
	}

	async function saveProposals(m: Msg, proposals: Proposal[]) {
		busyMsg = m.id!;
		try {
			const r = await api<Msg>(`/children/${cid}/assistant/messages/${m.id}/proposals`, { method: 'POST', body: { proposals } });
			m.logged = r.logged;
			if (proposals.length) toast(proposals.length === 1 ? 'Saved 1 item' : `Saved ${proposals.length} items`);
			refresh();
		} catch (e) {
			st.error = softMessage(e);
		} finally {
			busyMsg = null;
		}
	}

	async function edit(it: Item) {
		try {
			const entry = await api<Entry>(`/entries/${it.entry_id}`);
			sheet = { type: entry.type, entry };
		} catch (e) {
			st.error = softMessage(e);
		}
	}

	async function clearChat() {
		await api(`/children/${cid}/assistant/messages`, { method: 'DELETE' }).catch(() => {});
		st.messages = [];
	}

	/** Split "text [1] more" into text parts and citation numbers. */
	const pieces = (s: string) => s.split(/(\[\d+\])/).map((p) => (/^\[\d+\]$/.test(p) ? Number(p.slice(1, -1)) : p));
	const cite = (list: Citation[], n: number) => list.find((c) => c.n === n);
</script>

<section class="card chat" aria-label="Chat">
	{#if !st.messages.length}
		<p class="muted">Ask about sleep, feeding or development. I use {child()?.name}'s logs and trusted sources. You can also tell me what happened, for example "120 ml formula at 2", and I log it.</p>
	{/if}
	<ul class="msgs" aria-live="polite" aria-busy={st.streaming}>
		{#each st.messages as m, i (i)}
			<li class={m.role}>
				{#if m.role === 'assistant'}
					{@const live = st.streaming && i === st.messages.length - 1}
					{#if m.logged?.items.length}
						<div class="logged" role="group" aria-label="Logged">
							<p class="lh"><Icon name="check" size={18} /> Logged</p>
							<ul>
								{#each m.logged.items as it, k (k)}
									<!-- An item saved before 0.2.2 can name a removed type (play, bath). -->
									{@const t = tracker(it.type, wording()) ?? tracker('activity', wording())}
									<li class:undone={it.undone}>
										<span class="bubble" style="background: var({t.color})"><Icon name={t.icon ?? t.type} size={18} /></span>
										<span class="what">{it.summary}{#if it.unsure && !it.undone}<br /><span class="unsure small">Not sure: {it.unsure}</span>{/if}</span>
										{#if it.undone}<span class="tag small">Undone</span>{/if}
										{#if !it.undone}
											{#if it.entry_id}<button class="ghost small" aria-label="Edit {it.summary}" onclick={() => edit(it)}>Edit</button>{/if}
											{#if canUndo(it)}<button class="ghost small" aria-label="Undo {it.summary}" disabled={busyMsg === m.id} onclick={() => undo(m, k)}>Undo</button>{/if}
										{/if}
									</li>
								{/each}
							</ul>
						</div>
					{/if}
					{#if m.logged?.proposals.length}
						<Proposals bind:proposals={m.logged.proposals} message={m.logged.message} busy={busyMsg === m.id} oncancel={() => saveProposals(m, [])} onsave={() => saveProposals(m, m.logged!.proposals)} />
					{/if}
					{#if live && m.waiting}<p class="muted" role="status">Waiting for the assistant…</p>{/if}
					{#each (m.content || (live && !m.logged && !m.waiting ? '…' : '')).split(/\n\n+/).filter(Boolean) as para, k (k)}
						<p class:urgent={para.startsWith('Urgent:')}>
							{#each pieces(para) as p, j (j)}
								{#if typeof p === 'number' && cite(m.citations, p)}
									<button class="mark" onclick={() => (source = cite(m.citations, p as number)!)} aria-label="Source {p}">{p}</button>
								{:else if typeof p === 'number' && live}<span class="mark">{p}</span>
								{:else}{typeof p === 'number' ? `[${p}]` : p}{/if}
							{/each}
						</p>
					{/each}
					<Cites list={m.citations} />
				{:else}
					<p>{m.content}</p>
				{/if}
			</li>
		{/each}
	</ul>
	{#if st.error}<p class="error" role="alert">{st.error}</p>{/if}
	<form class="row ask" onsubmit={ask}>
		<label for="q" class="sr-only">Your question</label>
		<input id="q" placeholder={canVoice() ? 'Ask or tell me…' : 'Ask, or tell me what happened…'} bind:value={question} autocomplete="off" />
		<button class="icon send" type="submit" disabled={st.streaming || !question.trim()} aria-label="Send"><Icon name="send" /></button>
		<VoiceButtons />
	</form>
	<div class="spread">
		<p class="disclaimer">General information, not medical advice.</p>
		{#if st.messages.length}<button class="plain small" onclick={clearChat}>Clear chat</button>{/if}
	</div>
</section>

{#if source}<SourceSheet {source} onclose={() => (source = null)} />{/if}
{#if sheet && cid}<EntrySheet type={sheet.type} entry={sheet.entry} childId={cid} onclose={() => (sheet = null)} />{/if}

<style>
	.unsure {
		color: var(--danger);
		font-weight: 700;
	}
	.msgs {
		list-style: none;
		padding: 0;
		margin: 0 0 12px;
		display: flex;
		flex-direction: column;
		gap: 10px;
	}
	.msgs li {
		max-width: 90%;
		padding: 10px 14px;
		border-radius: 20px;
	}
	.msgs li p {
		margin: 0;
		white-space: pre-wrap;
		overflow-wrap: anywhere;
	}
	.msgs li p + p {
		margin-top: 10px;
	}
	.msgs p.urgent {
		background: var(--danger-bg);
		color: var(--danger);
		border-left: 6px solid #c2334f;
		border-radius: 12px;
		padding: 8px 10px;
		font-weight: 700;
	}
	.msgs .user {
		align-self: flex-end;
		background: var(--lavender);
		color: var(--ink-strong);
		border-bottom-right-radius: 6px;
	}
	.msgs .assistant {
		align-self: flex-start;
		background: var(--cloud);
		border-bottom-left-radius: 6px;
	}
	.send {
		background: var(--lavender);
	}
	.logged {
		background: var(--surface);
		border-radius: 16px;
		padding: 8px 10px;
		margin-bottom: 8px;
	}
	.logged .lh {
		display: flex;
		gap: 6px;
		align-items: center;
		font-weight: 800;
		color: var(--ink-strong);
	}
	.logged ul {
		list-style: none;
		margin: 6px 0 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	.logged li {
		display: flex;
		align-items: center;
		gap: 8px;
		flex-wrap: wrap;
	}
	.logged li.undone .what {
		text-decoration: line-through;
		color: var(--muted);
	}
	.logged .tag {
		font-weight: 700;
		color: var(--muted);
	}
	.logged .what {
		flex: 1;
		min-width: 140px;
		font-size: 0.95rem;
	}
	.logged .bubble {
		width: 32px;
		height: 32px;
		border-radius: 50%;
		flex: none;
		display: grid;
		place-items: center;
		color: var(--ink-strong);
	}
	.logged button {
		min-height: 44px;
		padding: 4px 12px;
	}
	.ask input {
		border-radius: 999px;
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
	.tag {
		font-size: 0.75rem;
		font-weight: 700;
		padding: 1px 8px;
		border-radius: 999px;
		border: 1.5px solid var(--line);
		white-space: nowrap;
	}
</style>
