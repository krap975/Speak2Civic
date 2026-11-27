export type State = 'IDLE' | 'RUNNING' | 'PRIVATE' | 'COMPLETED' | 'ERROR';
export type Operation = 'navigate' | 'click' | 'scroll' | 'back' | 'inspect' | 'guide';

export interface PageSummary {
  destination: string;
  links: string[];
  headings: number;
  scrollPercent: number;
  canGoBack: boolean;
}

export type Language = 'en-IN' | 'ta-IN' | 'tanglish';
export interface ConversationEntry {
  id: number;
  role: 'assistant' | 'user';
  message: string;
  topic: string | null;
  text?: string;
  language?: Language;
  sources?: { url: string; label: string }[];
}

export interface TaskState {
  goals: string[];
  remaining_budget: number;
  progress: 'running' | 'completed' | 'waiting' | 'stopped' | 'failed';
  termination_reason: string | null;
  completed_actions: { action: { operation: string }; verified: boolean }[];
}

export interface ConversationMemory {
  current_goal: string | null;
  selected_service: string | null;
  state: 'Tamil Nadu' | null;
  language: Language;
  pending_question: 'service' | 'state' | null;
  task_status: string;
}

export interface Session {
  memory?: ConversationMemory;
  task?: TaskState | null;
  state: State;
  page: PageSummary | null;
  recommendation: string | null;
  activity: string[];
  desktopAvailable: boolean;
  desktopReady: boolean;
  watchAvailable: boolean;
  agentActive: boolean;
  geminiConfigured: boolean;
  conversation: ConversationEntry[];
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
