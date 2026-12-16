import { analytics, createApp, createWorkspaceClient, server } from '@databricks/appkit';

// All monitoring data comes from SQL files in config/queries (analytics plugin). They read
// Databricks system tables scoped to this workspace via the server-injected :workspaceId and
// run as the viewing user (*.obo.sql).
// The only custom route returns the workspace URL so the UI can deep-link to jobs and runs.

let workspaceUrl: Promise<string> | null = null;

// Deployed apps get DATABRICKS_HOST; locally the host usually comes from a CLI profile.
async function resolveWorkspaceUrl(): Promise<string> {
  try {
    const host = await createWorkspaceClient({}).config.getHost();
    return host.origin;
  } catch {
    const raw = process.env.DATABRICKS_HOST ?? '';
    if (raw === '') return '';
    return (raw.startsWith('http') ? raw : `https://${raw}`).replace(/\/+$/, '');
  }
}

createApp({
  plugins: [
    // System-table queries take 5-10 s each, and several run in parallel per page. On a small
    // warehouse they queue, so the default 18 s timeout would abort them and the client would
    // keep retrying.
    analytics({ timeout: 120_000 }),
    server(),
  ],
  onPluginsReady(appkit) {
    appkit.server.extend((app) => {
      app.get('/api/config', (_req, res) => {
        workspaceUrl ??= resolveWorkspaceUrl();
        void workspaceUrl.then((url) => res.json({ workspaceUrl: url }));
      });
    });
  },
}).catch(console.error);
