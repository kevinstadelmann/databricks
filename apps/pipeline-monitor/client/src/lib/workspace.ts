import { useEffect, useState } from 'react';

// The app is served from *.databricksapps.com, not the workspace, so the workspace URL
// for deep links comes from the server (/api/config, reads DATABRICKS_HOST).
let cached: Promise<string> | null = null;

function loadWorkspaceUrl(): Promise<string> {
  cached ??= fetch('/api/config')
    .then((res) => (res.ok ? res.json() : { workspaceUrl: '' }))
    .then((body: { workspaceUrl?: unknown }) => (typeof body.workspaceUrl === 'string' ? body.workspaceUrl : ''))
    .catch(() => '');
  return cached;
}

export function useWorkspaceUrl(): string {
  const [url, setUrl] = useState('');
  useEffect(() => {
    let active = true;
    void loadWorkspaceUrl().then((u) => {
      if (active) setUrl(u);
    });
    return () => {
      active = false;
    };
  }, []);
  return url;
}

export const jobUrl = (workspaceUrl: string, jobId: string) => (workspaceUrl ? `${workspaceUrl}/jobs/${jobId}` : '');

export const runUrl = (workspaceUrl: string, jobId: string, runId: string) =>
  workspaceUrl ? `${workspaceUrl}/jobs/${jobId}/runs/${runId}` : '';

export const tableUrl = (workspaceUrl: string, fullName: string) =>
  workspaceUrl ? `${workspaceUrl}/explore/data/${fullName.split('.').join('/')}` : '';
