import { StrictMode, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity, ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Compass, Globe2, LockKeyhole,
  Mic, Play, ShieldCheck, Sparkles, Square, Volume2,
} from 'lucide-react';

import { request, type ConversationEntry, type Language, type Operation, type Session, type State } from './api';
import { recognitionConstructor, speak, speechLocale, type LocalRecognition } from './voice';
import './styles.css';

const labels: Record<State, string> = {
  IDLE: 'Ready', RUNNING: 'Working', PRIVATE: 'Private control', COMPLETED: 'Action complete', ERROR: 'Needs attention',
};
const empty: Session = {
  state: 'IDLE', page: null, recommendation: null, activity: [], desktopAvailable: false, desktopReady: false,
  watchAvailable: false, agentActive: false, geminiConfigured: false, conversation: [],
};
const replies: Record<Language, Record<string, string>> = {
  'en-IN': {
    ready: 'Ask for a public service or try the practice demo.',
    request: 'Find public information about {topic}.', demo: 'Run the practice portal demo.',
    opened: 'The page is ready. You can explore or take control.',
    unsupported: 'Try asking about driving licences, scholarships, health, pensions or helplines.',
    sensitive: 'Keep sensitive details out of the assistant. Take Control if you need to use the website directly.',
    handoff: 'Private control is ready. Use the browser panel.',
    stopped: 'The assistant stopped.', failed: 'I could not open the page. Try again or choose another destination.',
  },
  'ta-IN': {
    ready: 'ஒரு பொதுச் சேவையைக் கேளுங்கள் அல்லது பயிற்சியைத் தொடங்குங்கள்.',
    request: '{topic} பற்றிய பொதுத் தகவலைக் கண்டறியுங்கள்.', demo: 'பயிற்சியைத் தொடங்குங்கள்.',
    opened: 'பக்கம் தயாராக உள்ளது. பார்க்கலாம் அல்லது கட்டுப்பாட்டை ஏற்கலாம்.',
    unsupported: 'ஓட்டுநர் உரிமம், கல்வி உதவித்தொகை, மருத்துவம், ஓய்வூதியம் அல்லது உதவி எண் பற்றிக் கேளுங்கள்.',
    sensitive: 'தனிப்பட்ட விவரங்களை இங்கே கொடுக்க வேண்டாம். இணையதளத்தை நீங்களே பயன்படுத்த கட்டுப்பாட்டை ஏற்கவும்.',
    handoff: 'தனிப்பட்ட கட்டுப்பாடு இயக்கப்பட்டுள்ளது. உலாவியைப் பயன்படுத்துங்கள்.',
    stopped: 'உதவியாளர் நிறுத்தப்பட்டார்.', failed: 'பக்கத்தைத் திறக்க முடியவில்லை. மீண்டும் முயலுங்கள்.',
  },
  tanglish: {
    ready: 'Public service pathi kelunga, illa practice demo try pannunga.',
    request: '{topic} pathi public information venum.', demo: 'Practice demo start pannunga.',
    opened: 'Page ready. Explore pannalaam, illa control eduthukkalaam.',
    unsupported: 'Driving licence, scholarship, maruthuvam, pension illa helpline pathi kelunga.',
    sensitive: 'Private details inga solladheenga. Website use panna Take Control press pannunga.',
    handoff: 'Private control ready. Browser panel use pannunga.',
    stopped: 'Assistant nindruchu.', failed: 'Page open aagala. Marubadiyum try pannunga.',
  },
};

function App() {
  const [session, setSession] = useState(empty);
  const [catalog, setCatalog] = useState<Record<string, string>>({});
  const [selected, setSelected] = useState('india');
  const [language, setLanguage] = useState<Language>('en-IN');
  const [text, setText] = useState('');
  const [voiceOn, setVoiceOn] = useState(false);
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [ready, setReady] = useState(false);
  const [pending, setPending] = useState(false);
  const [privacyPending, setPrivacyPending] = useState(false);
  const [error, setError] = useState('');
  const recognition = useRef<LocalRecognition | null>(null);
  const voiceEpoch = useRef(0);
  const peerAudioPause = useRef(0);
  const revision = useRef(0);
  const channel = useRef<BroadcastChannel | null>(null);
  const latest = useRef(session);
  const commandPending = useRef(false);
  const transition = useRef(false);
  const conversation = useRef<HTMLOListElement>(null);
  const timeline = useRef<HTMLOListElement>(null);
  const isPrivate = session.state === 'PRIVATE';
  const busy = pending || session.state === 'RUNNING';
  const secure = isPrivate || privacyPending;

  function stopAudio() {
    voiceEpoch.current += 1;
    const instance = recognition.current;
    recognition.current = null;
    instance?.abort();
    window.speechSynthesis?.cancel();
    setListening(false);
    setSpeaking(false);
  }

  function accept(next: Session) {
    if ((next.state === 'PRIVATE' || next.state === 'RUNNING') && next.state !== latest.current.state) {
      stopAudio();
      setText('');
    }
    latest.current = next;
    if (next.memory) setLanguage(next.memory.language);
    setSession(next);
  }

  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const privacyChannel = typeof BroadcastChannel === 'function' ? new BroadcastChannel('speak2civic-privacy') : null;
    channel.current = privacyChannel;
    if (privacyChannel) privacyChannel.onmessage = () => {
      peerAudioPause.current = performance.now() + 1000;
      stopAudio();
      setText('');
    };
    async function poll() {
      const generation = revision.current;
      try {
        const next = await request<Session>('session');
        if (alive && generation === revision.current) {
          accept(next);
          setReady(true);
        }
      } catch {
        if (alive) {
          stopAudio();
          setReady(false);
        }
      } finally {
        if (alive) timer = setTimeout(poll, 400);
      }
    }
    void request<Record<string, string>>('destinations').then(data => {
      if (alive) setCatalog(data);
    }).catch(() => { if (alive) setError('Could not load the public catalog. Refresh to retry.'); });
    void poll();
    return () => {
      alive = false;
      clearTimeout(timer);
      privacyChannel?.close();
      channel.current = null;
      voiceEpoch.current += 1;
      const instance = recognition.current;
      recognition.current = null;
      instance?.abort();
      window.speechSynthesis?.cancel();
    };
  }, []);

  const lastReply = session.conversation.at(-1);
  const spokenReply = useRef<number | null>(null);

  function message(entry: ConversationEntry) {
    return (entry.text ?? replies[language][entry.message] ?? ({ next: 'What should I do next?', documents: 'What documents do I need?', explain: 'Explain this page.', back: 'Go back.', continue: 'Continue.', preference: 'Tamil Nadu.', language: 'Change response language.', stop: 'Stop.', clarify: 'Help me choose a public service.', new_task: 'Find public information about {topic}.', clarification: 'Choose {topic}.' } as Record<string, string>)[entry.message] ?? entry.message)
      .replace('{topic}', entry.topic ? catalog[entry.topic] ?? 'public services' : 'public services');
  }

  useEffect(() => {
    if (!lastReply || lastReply.role !== 'assistant' || !voiceOn || secure || busy || listening) return;
    if (spokenReply.current === lastReply.id) return;
    spokenReply.current = lastReply.id;
    stopAudio();
    const epoch = voiceEpoch.current;
    setSpeaking(true);
    speak(message(lastReply), lastReply.language ?? language, () => {
      if (voiceEpoch.current === epoch) setSpeaking(false);
    });
  }, [lastReply, voiceOn, secure, busy, listening, language]);

  useEffect(() => {
    for (const list of [conversation.current, timeline.current]) {
      if (list) list.scrollTop = list.scrollHeight;
    }
  }, [session.conversation.length, session.activity.length]);

  async function update(path: string, data: object, foreground = true) {
    const generation = ++revision.current;
    if (foreground) {
      commandPending.current = true;
      setPending(true);
    }
    setError('');
    try {
      const next = await request<Session>(path, data);
      if (generation === revision.current) {
        revision.current += 1;
        accept(next);
      }
    } catch (failure) {
      if (generation === revision.current) {
        setError(failure instanceof Error ? failure.message : 'Could not complete the request.');
      }
    } finally {
      if (foreground) {
        commandPending.current = false;
        setPending(false);
      }
    }
  }

  function act(operation: Operation, target?: string) {
    if (commandPending.current || transition.current || latest.current.state === 'PRIVATE') return;
    stopAudio();
    void update('action', { operation, target });
  }

  function run(utterance: string, demo = false) {
    if ((!demo && !utterance.trim()) || commandPending.current || transition.current ||
        latest.current.state === 'PRIVATE') return;
    stopAudio();
    channel.current?.postMessage('pause audio');
    setText('');
    void update('agent/run', { text: demo ? '' : utterance.trim().slice(0, 350), language, demo });
  }

  async function privacy(takeControl: boolean) {
    if (transition.current) return;
    transition.current = true;
    setPrivacyPending(true);
    stopAudio();
    channel.current?.postMessage('pause audio');
    setText('');
    await update(takeControl ? 'privacy/take-control' : 'privacy/resume', takeControl ? {} : { authorized: true }, false);
    transition.current = false;
    setPrivacyPending(false);
  }

  async function listen() {
    if (listening) { stopAudio(); return; }
    if (secure || busy || !ready || performance.now() < peerAudioPause.current) return;
    stopAudio();
    channel.current?.postMessage('pause audio');
    const Constructor = recognitionConstructor();
    if (!Constructor) { setError('On-device speech input is unavailable. Type your request below.'); return; }
    const instance = new Constructor();
    if (!('processLocally' in instance)) {
      setError('This browser lacks on-device speech recognition. Type your request below.');
      return;
    }
    const epoch = ++voiceEpoch.current;
    // Explicit activation only. Allow cancelled speech to drain before opening the mic.
    await new Promise(resolve => setTimeout(resolve, 200));
    if (voiceEpoch.current !== epoch || window.speechSynthesis?.speaking) return;
    instance.lang = speechLocale(language);
    instance.processLocally = true;
    instance.continuous = false;
    instance.interimResults = false;
    setError('');
    try {
      const available = await Constructor.available?.({ langs: [instance.lang], processLocally: true });
      if (voiceEpoch.current !== epoch) return;
      if (available && available !== 'available') {
        setError('This language needs an on-device speech pack. Use text input if your browser cannot install it.');
        if (available === 'downloadable' && Constructor.install) {
          const installed = await Constructor.install({ langs: [instance.lang] });
          if (voiceEpoch.current !== epoch || !installed) return;
          setError('');
        } else return;
      }
      const current = await request<Session>('session');
      if (voiceEpoch.current !== epoch || current.state === 'PRIVATE' || current.state === 'RUNNING' ||
          transition.current || performance.now() < peerAudioPause.current) return;
      recognition.current = instance;
      instance.onresult = event => {
        if (recognition.current === instance && voiceEpoch.current === epoch) {
          run(event.results[0]?.[0]?.transcript ?? '');
        }
      };
      instance.onend = () => {
        if (recognition.current === instance) {
          recognition.current = null;
          setListening(false);
        }
      };
      instance.onerror = () => {
        if (recognition.current === instance) {
          setError('Speech input stopped. Check microphone permission or type your request.');
          stopAudio();
        }
      };
      window.speechSynthesis?.cancel();
      setSpeaking(false);
      await new Promise(resolve => setTimeout(resolve, 200));
      if (voiceEpoch.current !== epoch || transition.current || latest.current.state === 'PRIVATE' ||
          latest.current.state === 'RUNNING' || window.speechSynthesis?.speaking) return;
      instance.start();
      setListening(true);
    } catch {
      if (voiceEpoch.current === epoch) {
        stopAudio();
        setError('Microphone input could not start. Type your request below.');
      }
    }
  }

  const showWatcher = session.watchAvailable && !secure;
  const publicPage = !secure ? session.page : null;
  const isDemo = publicPage?.destination.startsWith('demo-');
  const canRun = ready && !secure && !busy;
  const canChat = ready && !secure && !pending;
  const voiceState = secure ? 'Paused' : listening ? 'Listening' : busy ? 'Processing' : speaking ? 'Speaking' : 'Ready for a follow-up';

  return (
    <div className="shell">
      <header className="masthead">
        <a className="brand" href="/"><span className="brand-mark"><Compass size={24} /></span>Speak2Civic</a>
        <span className={`status status-${session.state.toLowerCase()}`} role="status">
          <i />{!ready ? 'Connecting' : privacyPending ? 'Switching control' : labels[session.state]}
        </span>
      </header>

      <main>
        <div className="intro">
          <h1>Public service navigator</h1>
          <p>Find Indian government services in English, Tamil or Tanglish.</p>
        </div>
        {error && <div className="error" role="alert">{error}</div>}

        <div className="workspace">
          <section className="panel browser-panel" aria-labelledby="browser-title">
            <div className="panel-head">
              <h2 id="browser-title"><Globe2 size={19} /> Browser</h2>
              <div className="button-row">
                {isPrivate ? (
                  <button className="primary compact" disabled={privacyPending}
                    onClick={() => void privacy(false)}><Play size={16} /> Resume</button>
                ) : (
                  <>
                    <button className="secondary compact" disabled={!session.agentActive || secure}
                      onClick={() => { stopAudio(); void update('agent/stop', {}, false); }}><Square size={15} /> Stop</button>
                    <button className="secondary compact" disabled={!ready || privacyPending}
                      onClick={() => void privacy(true)}><LockKeyhole size={16} /> Take Control</button>
                  </>
                )}
              </div>
            </div>
            {isPrivate ? (
              <>
                <div className="private-note"><ShieldCheck size={19} />
                  <span>Assistant and microphone paused. Resume closes this private browser.</span></div>
                {session.desktopAvailable && session.desktopReady && !privacyPending ? (
                  <iframe className="desktop" title="Private browser"
                    src="/novnc/vnc.html?autoconnect=1&resize=scale&path=api%2Fdesktop" />
                ) : <div className="empty">{session.desktopAvailable ? 'Preparing the private browser…' : 'Private browser access requires the Docker desktop services.'}</div>}
              </>
            ) : secure ? <div className="empty">Switching to private control…</div> : (
              <>
                <div className="browser-tools" aria-label="Browser navigation">
                  <button className="icon" aria-label="Previous page" disabled={!publicPage?.canGoBack || busy}
                    onClick={() => act('back')}><ArrowLeft size={18} /></button>
                  <select aria-label="Official destination" value={selected} disabled={!canRun}
                    onChange={event => setSelected(event.target.value)}>
                    {Object.entries(catalog).filter(([key]) => !key.startsWith('demo-')).map(([id, label]) =>
                      <option key={id} value={id}>{label}</option>)}
                  </select>
                  <button className="primary" disabled={!canRun || !catalog[selected]}
                    onClick={() => act('navigate', selected)}>Open <ArrowRight size={17} /></button>
                </div>
                {showWatcher && (
                  <iframe className="desktop" title="Read-only browser"
                    src="/novnc/vnc.html?autoconnect=1&resize=scale&view_only=1&path=api%2Fwatch" />
                )}
                {publicPage ? (
                  <div className={`summary ${showWatcher ? 'summary-compact' : ''}`}>
                    <h3>{catalog[publicPage.destination]}</h3>
                    <p>{isDemo ? 'Simulated portal · ' : ''}{publicPage.headings} headings · {publicPage.scrollPercent}% scrolled</p>
                    <div className="links" aria-label="Approved links">
                      {publicPage.links.map(id => <button className="link" key={id} disabled={busy}
                        onClick={() => act('click', id)}>{catalog[id]}<ArrowRight size={17} /></button>)}
                    </div>
                    <div className="button-row">
                      <button className="secondary compact" disabled={busy}
                        onClick={() => act('scroll', 'up')}><ArrowUp size={16} /> Scroll up</button>
                      <button className="secondary compact" disabled={busy}
                        onClick={() => act('scroll', 'down')}><ArrowDown size={16} /> Scroll down</button>
                    </div>
                  </div>
                ) : !showWatcher && <div className="empty">
                  <span className="empty-icon"><Compass size={34} /></span>
                  <h3>Open an official destination</h3><p>Ask the assistant or choose a public page.</p>
                </div>}
              </>
            )}
          </section>

          <aside className="sidebar">
            <section className="panel" aria-labelledby="assistant-title">
              <div className="panel-head">
                <h2 id="assistant-title"><Sparkles size={18} /> Assistant</h2>
                <span className="mode">{session.geminiConfigured ? 'Gemini configured' : 'Keyless mode'}</span>
              </div>
              <div className="side-content">
                <div className="voice-controls">
                  <select aria-label="Assistant language" value={language} disabled={secure}
                    onChange={event => {
                      stopAudio();
                      const choice = event.target.value as Language;
                      setLanguage(choice);
                      void update('agent/run', { text: choice === 'ta-IN' ? 'Explain in Tamil' : choice === 'tanglish' ? 'Explain in Tanglish' : 'Explain in English', language: choice });
                    }}>
                    <option value="en-IN">English</option><option value="ta-IN">தமிழ்</option>
                    <option value="tanglish">Tanglish</option>
                  </select>
                  <button className="secondary compact" aria-pressed={voiceOn}
                    disabled={secure || !('speechSynthesis' in window)} onClick={() => {
                      if (voiceOn) stopAudio();
                      setVoiceOn(!voiceOn);
                    }}><Volume2 size={17} /> {voiceOn ? 'Voice on' : 'Voice off'}</button>
                </div>
                <p role="status" aria-label="Voice interaction state">{voiceState}</p>
                {session.memory?.selected_service && !secure && <p>
                  {catalog[session.memory.selected_service] ?? 'Public service'}
                  {session.memory.state ? ` · ${session.memory.state}` : ''}
                </p>}
                <button className="secondary compact" disabled={secure || (!speaking && !listening && !busy)}
                  onClick={() => { stopAudio(); if (busy) void update('agent/stop', {}, false); }}>
                  <Square size={15} /> Interrupt
                </button>
                {session.memory?.pending_question && !secure && <p role="status">
                  {session.memory.pending_question === 'service' ? replies[language].unsupported : language === 'ta-IN' ? 'எந்த மாநிலம்?' : language === 'tanglish' ? 'Endha state?' : 'Which state?'}
                </p>}
                <ol ref={conversation} className="conversation" aria-label="Conversation history" aria-live="polite">
                  {session.conversation.map((entry) => (
                    <li className={entry.role} key={entry.id}><strong>{entry.role === 'user' ? 'You' : 'Assistant'}</strong>
                      <span lang={speechLocale(entry.language ?? language)}>{message(entry)}</span>
                      {!secure && entry.sources?.map(source => <a key={source.url} href={source.url}
                        target="_blank" rel="noopener noreferrer">{source.label}</a>)}
                    </li>
                  ))}
                </ol>
                {!session.conversation.length && <p lang={speechLocale(language)}>{replies[language].ready}</p>}
                <form className="composer" onSubmit={event => { event.preventDefault(); run(text); }}>
                  <label htmlFor="request">Ask about a public service</label>
                  <input id="request" type="text" value={text} maxLength={350} autoComplete="off"
                    placeholder="Where can I find driving licence information?"
                    disabled={!canChat} onChange={event => setText(event.target.value)} />
                  <div className="button-row">
                    <button type="button" className="secondary compact" aria-pressed={listening}
                      disabled={!canRun} onClick={() => void listen()}>
                      <Mic size={17} /> {listening ? 'Stop listening' : 'Speak'}</button>
                    <button className="primary compact" disabled={!canChat || !text.trim()}
                      type="submit">Send <ArrowRight size={16} /></button>
                  </div>
                </form>
                <button className="secondary compact" disabled={!canRun} onClick={() => run('', true)}>
                  <Play size={15} /> Try the simulated portal
                </button>
              </div>
            </section>

            <section className="panel" aria-labelledby="activity-title">
              <div className="panel-head"><h2 id="activity-title"><Activity size={18} /> Activity timeline</h2></div>
              <div className="side-content">
                {session.task && !secure && <p>
                  {session.task.progress}: {session.task.remaining_budget} actions remaining
                  {session.task.termination_reason ? ` · ${session.task.termination_reason.replaceAll('_', ' ')}` : ''}
                </p>}
                {session.activity.length ? <ol ref={timeline} className="activity" aria-live="polite">
                  {session.activity.map((item, index) => <li key={index}>{item}</li>)}
                </ol> : <p>No browser activity yet.</p>}
              </div>
            </section>
          </aside>
        </div>
      </main>
    </div>
  );
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
