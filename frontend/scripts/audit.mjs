/**
 * Fails when npm reports a vulnerability that is not listed below.
 *
 * Every entry needs the SvelteKit 3 / adapter-vercel 7 upgrade, which is a breaking change.
 * Remove this list as part of that upgrade. Do not add entries just to make CI pass.
 */
import { spawnSync } from 'node:child_process';

const ACCEPTED = {
	// Affects features this app does not use: form actions, remote functions, prerendering
	'GHSA-pfhg-q3qv-9q6r': '@sveltejs/kit: redirect through enhanced form submission',
	'GHSA-3r8g-jcqq-3p5j': '@sveltejs/kit: denial of service in remote function forms',
	'GHSA-6cf5-gc4q-fm3x': '@sveltejs/kit: colliding query.batch remote functions',
	'GHSA-27mw-82g8-phjj': '@sveltejs/kit: script injection through prerendered page headers',
	'GHSA-jf9x-2fg2-hx4w': '@sveltejs/adapter-vercel: prerendered paths read as patterns',
	// Affects Vercel only, and pages here hold no per-user data: it is all loaded by the browser
	'GHSA-9pq4-5hcf-288c': '@sveltejs/adapter-vercel: cache poisoning',
	// Runs only while building, on our own file names
	'GHSA-3g3m-2fjr-6pw4': 'glob: traversal after a timeout',
	'GHSA-g3hv-75wg-m249': 'minimatch: denial of service',
	'GHSA-c859-jr93-m5j4': 'minimatch: imprecise escape()'
};

const { stdout, stderr } = spawnSync('npm', ['audit', '--json'], { encoding: 'utf8' });
let report;
try {
	report = JSON.parse(stdout);
} catch {
	/* handled below */
}
if (!report?.vulnerabilities) {
	// Never treat "could not check" as "nothing found"
	console.error('npm audit did not return a report:', report?.message ?? stderr);
	process.exit(1);
}

const found = new Map();
for (const { via } of Object.values(report.vulnerabilities)) {
	for (const advisory of via) {
		// Strings only point at another package in this report
		if (typeof advisory === 'object') found.set(advisory.url.split('/').pop(), advisory);
	}
}

const unexpected = [...found].filter(([id]) => !(id in ACCEPTED));
for (const [id, { name, severity, title }] of unexpected) {
	console.error(`${severity.toUpperCase()} ${name}: ${title} (${id})`);
}
const resolved = Object.keys(ACCEPTED).filter((id) => !found.has(id));
if (resolved.length) console.log('No longer reported, remove from ACCEPTED:', resolved.join(', '));

console.log(`${unexpected.length} unexpected, ${found.size - unexpected.length} accepted`);
process.exit(unexpected.length ? 1 : 0);
