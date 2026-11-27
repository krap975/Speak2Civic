import type { Language } from './api';

type SpeechEvent = { results: ArrayLike<ArrayLike<{ transcript: string }>> };

export interface LocalRecognition {
  lang: string;
  processLocally: boolean;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: SpeechEvent) => void) | null;
  onerror: ((event?: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  abort(): void;
}

interface LocalRecognitionConstructor {
  new(): LocalRecognition;
  available?: (config: { langs: string[]; processLocally: boolean }) => Promise<string>;
  install?: (config: { langs: string[] }) => Promise<boolean>;
}

export function recognitionConstructor(): LocalRecognitionConstructor | undefined {
  const host = window as Window & {
    SpeechRecognition?: LocalRecognitionConstructor;
    webkitSpeechRecognition?: LocalRecognitionConstructor;
  };
  return host.SpeechRecognition ?? host.webkitSpeechRecognition;
}

export function speechLocale(language: Language) {
  return language === 'ta-IN' ? 'ta-IN' : 'en-IN';
}

export function speak(text: string, language: Language, onFinish: () => void = () => {}) {
  if (!('speechSynthesis' in window)) { onFinish(); return; }
  const lang = speechLocale(language);
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = lang;
  utterance.onend = onFinish;
  utterance.onerror = onFinish;
  const local = window.speechSynthesis.getVoices().find(voice =>
    voice.localService && voice.lang.split('-')[0] === lang.split('-')[0],
  );
  if (local) utterance.voice = local;
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(utterance);
}
