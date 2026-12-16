import { ExternalLink as ExternalLinkIcon } from 'lucide-react';
import type { ReactNode } from 'react';

// Link into the Databricks workspace (opens in a new tab). Renders plain text while the
// workspace URL is unknown.
export function ExternalLink({ href, children }: { href: string; children: ReactNode }) {
  if (!href) return <>{children}</>;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline"
    >
      {children}
      <ExternalLinkIcon className="h-3 w-3" aria-hidden="true" />
      <span className="sr-only">(opens in Databricks)</span>
    </a>
  );
}
