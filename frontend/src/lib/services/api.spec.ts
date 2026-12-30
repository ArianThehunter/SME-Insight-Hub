import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('$app/environment', () => ({ browser: true }));

import { api, apiDownload, apiFetch } from './api';

/** Minimal Web Locks: callbacks for one name run one after another. */
function createLocks() {
	let queue: Promise<unknown> = Promise.resolve();
	return {
		request: (_name: string, callback: () => Promise<unknown>) =>
			(queue = queue.then(callback, callback))
	};
}

/** A backend where only the newest pair works and each refresh token is accepted once. */
function createServer() {
	let generation = 1;
	const calls: { url: string; headers: Headers }[] = [];
	const fetch = vi.fn(async (url: string, init: RequestInit = {}) => {
		const headers = new Headers(init.headers);
		calls.push({ url, headers });
		await Promise.resolve();
		if (url.endsWith('/auth/refresh')) {
			if (JSON.parse(init.body as string).refresh_token !== `refresh-${generation}`) {
				return new Response('{}', { status: 401 });
			}
			generation += 1;
			return Response.json({
				data: { access_token: `access-${generation}`, refresh_token: `refresh-${generation}` }
			});
		}
		const valid = generation > 1 && headers.get('Authorization') === `Bearer access-${generation}`;
		return valid ? Response.json({ data: 'ok' }) : new Response('{}', { status: 401 });
	});
	return { fetch, calls, refreshes: () => calls.filter((c) => c.url.endsWith('/auth/refresh')) };
}

let server: ReturnType<typeof createServer>;
let storage: Map<string, string>;

beforeEach(() => {
	server = createServer();
	storage = new Map([
		['sme-access-token', 'access-1'],
		['sme-refresh-token', 'refresh-1']
	]);
	vi.stubGlobal('fetch', server.fetch);
	vi.stubGlobal('localStorage', {
		getItem: (key: string) => storage.get(key) ?? null,
		setItem: (key: string, value: string) => storage.set(key, value)
	});
});

describe.each([
	['with Web Locks', () => ({ locks: createLocks() })],
	['without Web Locks', () => ({})]
])('token refresh %s', (_name, createNavigator) => {
	beforeEach(() => vi.stubGlobal('navigator', createNavigator()));

	it('refreshes once when several requests expire together', async () => {
		const results = await Promise.all([api.get('/a'), api.get('/b'), api.get('/c')]);
		expect(results).toEqual([{ data: 'ok' }, { data: 'ok' }, { data: 'ok' }]);
		expect(server.refreshes()).toHaveLength(1);
		expect(storage.get('sme-refresh-token')).toBe('refresh-2');
	});

	it('does not restore a session that was signed out during the refresh', async () => {
		const respond = server.fetch.getMockImplementation()!;
		server.fetch.mockImplementation(async (url, init) => {
			const response = await respond(url, init);
			if (url.endsWith('/auth/refresh')) storage.clear();
			return response;
		});
		await expect(api.get('/a')).rejects.toMatchObject({ status: 401 });
		expect(storage.size).toBe(0);
	});
});

it('shares one refresh between two tabs', async () => {
	vi.stubGlobal('navigator', { locks: createLocks() });
	vi.resetModules();
	const otherTab = await import('./api');
	await Promise.all([api.get('/a'), otherTab.api.get('/b')]);
	expect(server.refreshes()).toHaveLength(1);
});

it('sends the token in a header, never in the URL, for downloads and uploads', async () => {
	vi.stubGlobal('navigator', {});
	await apiDownload('/documents/templates/customers');
	await apiFetch('/documents/upload', { method: 'POST', body: new FormData() });
	for (const call of server.calls) expect(call.url).not.toMatch(/token=|access-/);
	const upload = server.calls.at(-1)!;
	expect(upload.headers.get('Authorization')).toBe('Bearer access-2');
	expect(upload.headers.has('Content-Type')).toBe(false);
});
