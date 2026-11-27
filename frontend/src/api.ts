export type State = 'IDLE' | 'RUNNING' | 'PRIVATE' | 'COMPLETED' | 'ERROR';
export type Operation = 'navigate' | 'click' | 'scroll' | 'back' | 'inspect' | 'guide';

export interface PageSummary {
  destination: string;
  links: string[];
  headings: number;
  scrollPercent: number;
  canGoBack: boolean;
}

export interface Session {
  state: State;
  page: PageSummary | null;
  recommendation: string | null;
  activity: string[];
  desktopAvailable: boolean;
}

export async function request<T>(path: string, data?: object): Promise<T> {
  const response = await fetch(`/api/${path}`, data === undefined ? undefined : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail ?? 'The local service could not complete the request.');
  }
  return response.json() as Promise<T>;
}
