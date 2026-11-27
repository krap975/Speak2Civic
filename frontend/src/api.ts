export type State = 'IDLE' | 'RUNNING' | 'PRIVATE' | 'COMPLETED' | 'ERROR';
export type Operation = 'navigate' | 'click' | 'scroll' | 'back' | 'inspect' | 'guide';

export interface PageSummary {
  context?: { title: string; url: string };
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
  response_mode?: 'gemini' | 'deterministic';
  diagnostic?: string;
  evidence?: { id: string; source: string; quote: string }[];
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
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, data === undefined ? undefined : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
    });
  } catch { throw new Error('Cannot reach the assistant. Check your connection and try again.'); }
  if (!response.ok) {
    // Never render arbitrary server/proxy exception bodies in the interface.
    throw new Error(response.status === 409 ? 'The assistant is paused or busy. Resume or stop the current task first.' :
      response.status === 400 || response.status === 422 ? 'That request is unavailable. Choose an approved public service and try again.' :
      response.status === 502 ? 'The page could not be opened. Try again or choose another public service.' :
      'The assistant is temporarily unavailable. Please try again.');
  }
  try { return await response.json() as T; }
  catch { throw new Error('The assistant returned an incomplete response. Please reconnect.'); }
}
