/**
 * API service — Centralized HTTP client with JWT injection and error handling.
 */

import { browser } from '$app/environment';
import { env } from '$env/dynamic/public';
import type { UserProfile } from '$lib/stores/auth.svelte';

// Read when the app runs, not when it is built, so one image works in every environment
const API_BASE = env.PUBLIC_API_URL || '/api/v1';

export interface ApiResponse<T = unknown> {
	success: boolean;
	message?: string;
	data?: T;
	errors?: Record<string, string[]>;
}

export class ApiError extends Error {
	status: number;
	errors?: Record<string, string[]>;

	constructor(message: string, status: number, errors?: Record<string, string[]>) {
		super(message);
		this.name = 'ApiError';
		this.status = status;
		this.errors = errors;
	}
}

function getAccessToken(): string | null {
	if (!browser) return null;
	return localStorage.getItem('sme-access-token');
}

function getRefreshToken(): string | null {
	if (!browser) return null;
	return localStorage.getItem('sme-refresh-token');
}

/**
 * Exchange the refresh token for a new pair.
 *
 * The backend treats a reused refresh token as stolen and ends the session, so only one refresh
 * may run at a time. `staleToken` is the access token that was rejected: if the stored one has
 * changed by the time we hold the lock, another request or tab already refreshed it.
 */
async function refreshAccessToken(staleToken: string): Promise<string | null> {
	const refresh = async (): Promise<string | null> => {
		const current = getAccessToken();
		if (current !== staleToken) return current;

		const refreshToken = getRefreshToken();
		if (!refreshToken) return null;

		try {
			const res = await fetch(`${API_BASE}/auth/refresh`, {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ refresh_token: refreshToken })
			});
			if (!res.ok) return null;

			const { access_token, refresh_token } = (await res.json()).data;
			// Do not restore a session that was signed out while we waited
			if (getRefreshToken() !== refreshToken) return null;
			localStorage.setItem('sme-access-token', access_token);
			localStorage.setItem('sme-refresh-token', refresh_token);
			return access_token;
		} catch {
			return null;
		}
	};

	// Web Locks cover every tab, but browsers only provide them on HTTPS and localhost
	if (navigator.locks) return navigator.locks.request('sme-token-refresh', refresh);
	refreshInFlight ??= refresh().finally(() => (refreshInFlight = null));
	return refreshInFlight;
}

let refreshInFlight: Promise<string | null> | null = null;

/**
 * Send a request with JWT injection and token refresh. Throws ApiError unless it succeeds.
 */
async function apiRequest(endpoint: string, options: RequestInit = {}): Promise<Response> {
	const url = `${API_BASE}${endpoint}`;
	const headers = new Headers(options.headers);
	// A caller that sets its own token must not have it replaced by the stored one
	const token = headers.has('Authorization') ? null : getAccessToken();

	// The browser sets the multipart boundary itself for FormData
	if (!headers.has('Content-Type') && !(options.body instanceof FormData)) {
		headers.set('Content-Type', 'application/json');
	}
	if (token) headers.set('Authorization', `Bearer ${token}`);

	let res = await fetch(url, { ...options, headers });

	// Auto-refresh on 401
	if (res.status === 401 && token) {
		const newToken = await refreshAccessToken(token);
		if (newToken) {
			headers.set('Authorization', `Bearer ${newToken}`);
			res = await fetch(url, { ...options, headers });
		}
	}

	if (!res.ok) {
		let errorData: any = {};
		try {
			errorData = await res.json();
		} catch {
			/* ignore parse error */
		}

		throw new ApiError(
			errorData.message ||
				(typeof errorData.detail === 'string' && errorData.detail) ||
				`Request failed (${res.status})`,
			res.status,
			errorData.errors
		);
	}

	return res;
}

/**
 * Core fetch wrapper for JSON responses.
 */
export async function apiFetch<T = unknown>(
	endpoint: string,
	options: RequestInit = {}
): Promise<T> {
	const res = await apiRequest(endpoint, options);

	// Handle 204 No Content
	if (res.status === 204) return undefined as T;

	return res.json();
}

/** Download a file without putting the access token in a URL. */
export async function apiDownload(endpoint: string): Promise<Blob> {
	return (await apiRequest(endpoint)).blob();
}

/**
 * Load the profile for a token that is not stored yet, as when signing in.
 */
export async function fetchProfile(accessToken: string): Promise<UserProfile> {
	const headers = { Authorization: `Bearer ${accessToken}` };
	return (await apiFetch<{ data: UserProfile }>('/auth/me', { headers })).data;
}

/**
 * End a login on the server. Best effort: signing out locally must work even when offline.
 */
export function revokeSession(refreshToken: string): void {
	fetch(`${API_BASE}/auth/revoke`, {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ refresh_token: refreshToken }),
		keepalive: true // finish even if the page closes
	}).catch(() => {});
}

// ── Convenience Methods ──────────────────────────────────────────
export const api = {
	get: <T>(endpoint: string) => apiFetch<T>(endpoint),

	post: <T>(endpoint: string, data?: unknown) =>
		apiFetch<T>(endpoint, {
			method: 'POST',
			body: data ? JSON.stringify(data) : undefined
		}),

	put: <T>(endpoint: string, data?: unknown) =>
		apiFetch<T>(endpoint, {
			method: 'PUT',
			body: data ? JSON.stringify(data) : undefined
		}),

	patch: <T>(endpoint: string, data?: unknown) =>
		apiFetch<T>(endpoint, {
			method: 'PATCH',
			body: data ? JSON.stringify(data) : undefined
		}),

	delete: <T>(endpoint: string) => apiFetch<T>(endpoint, { method: 'DELETE' })
};
