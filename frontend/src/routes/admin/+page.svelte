<script lang="ts">
	import { onMount } from 'svelte';
	import { admin, ApiError, type AdminStats, type AdminTablePage } from '$lib/api';

	// --- session ---
	let username: string | null = null;
	let checking = true;
	let loginUser = '';
	let loginPassword = '';
	let loginError = '';
	let tab: 'overview' | 'tables' = 'overview';

	// --- overview ---
	let days = 30;
	let stats: AdminStats | null = null;
	let statsError = '';

	// --- tables ---
	let tableList: { name: string; columns: string[] }[] = [];
	let table = 'jobs';
	let search = '';
	let filters: Record<string, string> = {};
	let sort = 'created_at';
	let desc = true;
	let limit = 50;
	let offset = 0;
	let page: AdminTablePage | null = null;
	let tableError = '';
	let selected: Record<string, unknown> | null = null;
	let debounce: ReturnType<typeof setTimeout>;

	onMount(async () => {
		try {
			username = (await admin.me()).username;
			await loadAll();
		} catch {
			username = null;
		} finally {
			checking = false;
		}
	});

	async function loadAll() {
		await Promise.all([loadStats(), loadTables()]);
	}

	async function signIn() {
		loginError = '';
		try {
			username = (await admin.login(loginUser, loginPassword)).username;
			loginPassword = '';
			await loadAll();
		} catch (e) {
			loginError = e instanceof ApiError ? e.message : 'Could not sign in.';
		}
	}

	async function signOut() {
		await admin.logout();
		username = null;
		stats = null;
		page = null;
	}

	function handle(e: unknown, set: (m: string) => void) {
		if (e instanceof ApiError && e.status === 401) username = null;
		else set(e instanceof ApiError ? e.message : 'Could not load data.');
	}

	async function loadStats() {
		try {
			stats = await admin.stats(days);
			statsError = '';
		} catch (e) {
			handle(e, (m) => (statsError = m));
		}
	}

	async function loadTables() {
		try {
			tableList = await admin.tables();
			await loadRows();
		} catch (e) {
			handle(e, (m) => (tableError = m));
		}
	}

	async function loadRows() {
		try {
			page = await admin.rows(table, { search, sort, desc, limit, offset, filters });
			tableError = '';
		} catch (e) {
			handle(e, (m) => (tableError = m));
		}
	}

	function changed() {
		clearTimeout(debounce);
		debounce = setTimeout(() => {
			offset = 0;
			loadRows();
		}, 300);
	}

	function pickTable() {
		search = '';
		filters = {};
		sort = 'created_at';
		desc = true;
		offset = 0;
		selected = null;
		loadRows();
	}

	function sortBy(col: string) {
		desc = sort === col ? !desc : true;
		sort = col;
		loadRows();
	}

	function go(delta: number) {
		offset = Math.max(0, offset + delta * limit);
		loadRows();
	}

	function cell(v: unknown): string {
		if (v === null || v === undefined) return '';
		if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(v)) return new Date(v).toLocaleString();
		if (typeof v === 'object') return JSON.stringify(v);
		return String(v);
	}

	$: columns = tableList.find((t) => t.name === table)?.columns ?? [];
	$: maxDay = stats ? Math.max(1, ...stats.per_day.map((d) => d.done + d.failed)) : 1;
	$: active = stats ? stats.jobs.queued + stats.jobs.running : 0;
	$: completedInRange = stats ? stats.per_day.reduce((n, d) => n + d.done, 0) : 0;
</script>

<svelte:head><title>Admin · Diet Network</title></svelte:head>

{#if checking}
	<p class="muted">Loading…</p>
{:else if !username}
	<form class="card stack login" on:submit|preventDefault={signIn}>
		<h1>Admin sign-in</h1>
		<label for="admin-user">Username</label>
		<input id="admin-user" type="text" bind:value={loginUser} autocomplete="username" required />
		<label for="admin-password">Password</label>
		<input id="admin-password" type="password" bind:value={loginPassword} autocomplete="current-password" required />
		{#if loginError}<div class="error-banner">{loginError}</div>{/if}
		<button type="submit">Sign in</button>
	</form>
{:else}
	<div class="head">
		<h1>Admin</h1>
		<div class="head-actions">
			<span class="muted">Signed in as {username}</span>
			<button class="btn-secondary" on:click={loadAll}>Refresh</button>
			<button class="btn-secondary" on:click={signOut}>Sign out</button>
		</div>
	</div>

	<div class="tabs" role="tablist">
		<button role="tab" class:on={tab === 'overview'} aria-selected={tab === 'overview'} on:click={() => (tab = 'overview')}>Overview</button>
		<button role="tab" class:on={tab === 'tables'} aria-selected={tab === 'tables'} on:click={() => (tab = 'tables')}>Tables</button>
	</div>

	{#if tab === 'overview'}
		{#if statsError}<div class="error-banner">{statsError}</div>{/if}
		{#if stats}
			<div class="tiles">
				<div class="tile main"><span>Completed jobs</span><b>{stats.jobs.done}</b><small>{completedInRange} in the last {days} days</small></div>
				<div class="tile"><span>Failed</span><b>{stats.jobs.failed}</b></div>
				<div class="tile"><span>Running / queued now</span><b>{stats.jobs.running} / {stats.jobs.queued}</b></div>
				<div class="tile"><span>Users (verified)</span><b>{stats.users.total} ({stats.users.verified})</b></div>
				<div class="tile"><span>Samples inferred</span><b>{stats.samples_inferred.toLocaleString()}</b></div>
				<div class="tile"><span>Average run time</span><b>{stats.avg_run_seconds === null ? '—' : `${Math.round(stats.avg_run_seconds / 60 * 10) / 10} min`}</b></div>
			</div>

			<div class="card chart-card">
				<div class="chart-head">
					<h2>Jobs finished per day</h2>
					<label class="inline">Last
						<select bind:value={days} on:change={loadStats}>
							<option value={7}>7 days</option>
							<option value={30}>30 days</option>
							<option value={90}>90 days</option>
							<option value={365}>365 days</option>
						</select>
					</label>
				</div>
				<div class="legend"><i class="sw done"></i>Completed <i class="sw failed"></i>Failed</div>
				<div class="bars" style="--n: {stats.per_day.length}">
					{#each stats.per_day as d}
						<div class="bar" title="{d.date}: {d.done} completed, {d.failed} failed">
							<div class="seg failed" style="height: {(d.failed / maxDay) * 100}%"></div>
							<div class="seg done" style="height: {(d.done / maxDay) * 100}%"></div>
						</div>
					{/each}
				</div>
				<div class="axis muted"><span>{stats.per_day[0]?.date}</span><span>max {maxDay} per day</span><span>{stats.per_day.at(-1)?.date}</span></div>
				{#if active > 0}<p class="muted">{active} job(s) in progress are not in the chart until they finish.</p>{/if}
			</div>
		{/if}
	{:else}
		{#if tableError}<div class="error-banner">{tableError}</div>{/if}
		<div class="controls">
			<label class="inline">Table
				<select bind:value={table} on:change={pickTable}>
					{#each tableList as t}<option value={t.name}>{t.name}</option>{/each}
				</select>
			</label>
			<input class="search" type="text" placeholder="Search every column" bind:value={search} on:input={changed} aria-label="Search every column" />
			<label class="inline">Rows
				<select bind:value={limit} on:change={() => { offset = 0; loadRows(); }}>
					<option value={25}>25</option><option value={50}>50</option><option value={100}>100</option><option value={200}>200</option>
				</select>
			</label>
			<button class="btn-secondary" on:click={() => { search = ''; filters = {}; changed(); }}>Clear filters</button>
		</div>

		{#if page}
			<div class="grid-wrap card">
				<table class="grid">
					<thead>
						<tr>
							{#each columns as c}
								<th><button class="sort" on:click={() => sortBy(c)}>{c}{sort === c ? (desc ? ' ↓' : ' ↑') : ''}</button></th>
							{/each}
						</tr>
						<tr class="filters">
							{#each columns as c}
								<th><input type="text" placeholder="filter" aria-label="Filter {c}" bind:value={filters[c]} on:input={changed} /></th>
							{/each}
						</tr>
					</thead>
					<tbody>
						{#each page.rows as r}
							<tr class:sel={selected === r} on:click={() => (selected = selected === r ? null : r)}>
								{#each columns as c}<td title={cell(r[c])}>{cell(r[c])}</td>{/each}
							</tr>
						{:else}
							<tr><td colspan={columns.length} class="muted">No rows match.</td></tr>
						{/each}
					</tbody>
				</table>
			</div>
			<div class="pager">
				<span class="muted">{page.total === 0 ? 0 : offset + 1}–{Math.min(offset + limit, page.total)} of {page.total}</span>
				<button class="btn-secondary" disabled={offset === 0} on:click={() => go(-1)}>Previous</button>
				<button class="btn-secondary" disabled={offset + limit >= page.total} on:click={() => go(1)}>Next</button>
			</div>
			{#if selected}
				<div class="card detail">
					<h2>Selected row</h2>
					<dl>{#each columns as c}<dt>{c}</dt><dd>{cell(selected[c]) || '—'}</dd>{/each}</dl>
				</div>
			{/if}
		{/if}
	{/if}
{/if}

<style>
	.login { max-width: 380px; margin: 3rem auto; }
	.head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 1rem; margin-bottom: 1rem; }
	.head-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 0.6rem; }
	.tabs { display: flex; gap: 0.25rem; border-bottom: 1px solid var(--border); margin-bottom: 1.25rem; }
	.tabs button { background: none; color: var(--text-muted); border-radius: 8px 8px 0 0; border-bottom: 2px solid transparent; }
	.tabs button.on { color: var(--primary); border-bottom-color: var(--primary); }
	.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 0.75rem; margin-bottom: 1rem; }
	.tile { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 0.9rem 1rem; display: grid; gap: 0.2rem; }
	.tile span, .tile small { color: var(--text-muted); font-size: 0.85rem; }
	.tile b { font-size: 1.6rem; font-variant-numeric: tabular-nums; }
	.tile.main b { color: var(--primary); }
	.chart-card { display: grid; gap: 0.75rem; }
	.chart-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 0.5rem; }
	.chart-head h2, .detail h2 { margin: 0; font-size: 1.1rem; }
	.legend { display: flex; align-items: center; gap: 0.4rem; font-size: 0.85rem; color: var(--text-muted); }
	.sw { display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-left: 0.6rem; }
	.bars { display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr)); gap: 2px; height: 180px; align-items: end; border-bottom: 1px solid var(--border); }
	.bar { height: 100%; display: flex; flex-direction: column-reverse; }
	.seg.done, .sw.done { background: var(--primary); }
	.seg.failed, .sw.failed { background: var(--danger); }
	.axis { display: flex; justify-content: space-between; font-size: 0.8rem; }
	.inline { display: inline-flex; align-items: center; gap: 0.4rem; margin: 0; }
	select { padding: 0.45rem 0.6rem; border: 1px solid var(--border); border-radius: 8px; background: var(--surface); font-size: 0.95rem; }
	.controls { display: flex; flex-wrap: wrap; align-items: center; gap: 0.6rem; margin-bottom: 0.75rem; }
	.search { flex: 1 1 220px; width: auto; }
	.grid-wrap { padding: 0; overflow-x: auto; max-height: 65vh; }
	.grid { font-size: 0.85rem; white-space: nowrap; }
	.grid td { max-width: 260px; overflow: hidden; text-overflow: ellipsis; font-variant-numeric: tabular-nums; }
	.grid thead th { position: sticky; top: 0; background: var(--surface); z-index: 1; }
	.grid .filters th { top: 2.3rem; }
	.grid .filters input { padding: 0.3rem 0.4rem; font-size: 0.8rem; min-width: 90px; }
	.sort { background: none; color: var(--text); padding: 0.2rem 0; font-weight: 600; }
	.grid tbody tr { cursor: pointer; }
	.grid tbody tr:hover, .grid tr.sel { background: var(--bg); }
	.pager { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 0.6rem; margin-top: 0.75rem; }
	.detail { margin-top: 1rem; }
	.detail dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 0.3rem 1rem; margin: 0.75rem 0 0; font-size: 0.9rem; }
	.detail dt { color: var(--text-muted); }
	.detail dd { margin: 0; overflow-wrap: anywhere; }
</style>
