import { StrictMode, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity, ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Compass, Globe2, LockKeyhole,
  Mic, Play, ShieldCheck, Sparkles, Square, Volume2, Settings2, MessageSquare, ChevronDown, Send, RefreshCw, X,
} from 'lucide-react';

import { request, type ConversationEntry, type Language, type Operation, type Session, type State } from './api';
import { recognitionConstructor, speak, speechLocale, type LocalRecognition } from './voice';
import { BrowserViewer } from './BrowserViewer';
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
  const [connection, setConnection] = useState<'connecting' | 'online' | 'offline'>('connecting');
  const [mobileView, setMobileView] = useState<'conversation' | 'browser'>('conversation');
  const resumeDialog = useRef<HTMLDialogElement>(null);
  const resumeTrigger = useRef<HTMLButtonElement>(null);
  const recognition = useRef<LocalRecognition | null>(null);
  const voiceEpoch = useRef(0);
  const peerAudioPause = useRef(0);
  const revision = useRef(0);
  const channel = useRef<BroadcastChannel | null>(null);
  const latest = useRef(session);
  const commandPending = useRef(false);
  const transition = useRef(false);
  const conversation = useRef<HTMLDivElement>(null);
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
    if (next.state === 'PRIVATE' && latest.current.state !== 'PRIVATE') {
      setMobileView('browser');
      requestAnimationFrame(() => document.getElementById('browser-title')?.focus());
    }
    else if (next.state !== 'PRIVATE' && latest.current.state === 'PRIVATE') setMobileView('conversation');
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
          setConnection('online');
        }
      } catch {
        if (alive) {
          stopAudio();
          setReady(false);
          setConnection('offline');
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

  useEffect(() => {
    const viewport = window.visualViewport;
    const resize = () => document.documentElement.style.setProperty('--app-height', `${viewport?.height ?? window.innerHeight}px`);
    resize();
    viewport?.addEventListener('resize', resize);
    window.addEventListener('resize', resize);
    return () => { viewport?.removeEventListener('resize', resize); window.removeEventListener('resize', resize); };
  }, []);

  async function reconnect() {
    try {
      const [next, destinations] = await Promise.all([request<Session>('session'), request<Record<string, string>>('destinations')]);
      accept(next); setCatalog(destinations); setReady(true); setConnection('online'); setError('');
    } catch { setConnection('offline'); setReady(false); }
  }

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
    if (takeControl) setMobileView('browser');
    stopAudio();
    channel.current?.postMessage('pause audio');
    setText('');
    await update(takeControl ? 'privacy/take-control' : 'privacy/resume', takeControl ? {} : { authorized: true }, false);
    transition.current = false;
    setPrivacyPending(false);
    if (!takeControl && latest.current.state !== 'PRIVATE') requestAnimationFrame(() => document.getElementById('conversation-title')?.focus());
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
      instance.onerror = event => {
        if (recognition.current === instance) {
          setError(event?.error === 'not-allowed' || event?.error === 'service-not-allowed'
            ? 'Microphone permission denied. Allow microphone access in your browser, or type your request.'
            : event?.error === 'language-not-supported' ? 'This language is unavailable for on-device speech. Choose another language or type your request.'
            : event?.error === 'audio-capture' ? 'No microphone was found. Connect a microphone or type your request.'
            : 'Speech input stopped. Check microphone permission or type your request.');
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

  const publicPage = !secure ? session.page : null;
  const canRun = ready && !secure && !busy;
  const canChat = ready && !secure && !pending;
  const voiceState = secure ? 'Paused' : !ready ? 'Offline' : error || session.state === 'ERROR' ? 'Needs attention' : listening ? 'Listening' :
    session.agentActive ? 'Navigating' : busy ? 'Processing' : speaking ? 'Speaking' : session.memory?.pending_question ? 'Waiting for clarification' : 'Ready for a follow-up';
  const assistantStatus = connection === 'connecting' ? 'Connecting' : !ready ? 'Offline' : secure ? 'Private control' :
    voiceState === 'Ready for a follow-up' ? 'Ready' : voiceState;
  const spokenSupport = Boolean(recognitionConstructor());
  const failure = session.task?.termination_reason === 'timeout' ? 'This task took too long. Try a simpler request or choose a public page.' :
    session.state === 'ERROR' ? 'We could not complete that navigation. Try again or choose another public page.' : null;
  const currentTitle = publicPage?.context?.title || (publicPage ? catalog[publicPage.destination] : null) || 'Public browser';
  const currentUrl = publicPage?.context?.url || (publicPage ? 'Approved public page' : 'No website open');

  function changeLanguage(choice: Language) {
    stopAudio(); setLanguage(choice);
    void update('agent/run', { text: choice === 'ta-IN' ? 'Explain in Tamil' : choice === 'tanglish' ? 'Explain in Tanglish' : 'Explain in English', language: choice });
  }
  function interrupt() { stopAudio(); if (busy) void update('agent/stop', {}, false); }

  return (
    <div className="shell">
      <a className="skip-link" href="#conversation-title" onClick={event => {
        event.preventDefault(); setMobileView('conversation');
        requestAnimationFrame(() => document.getElementById('conversation-title')?.focus());
      }}>Skip to assistant</a>
      <header className="masthead">
        <a className="brand" href="/" aria-label="Speak2Civic home"><Compass size={25} strokeWidth={1.6} />Speak2Civic<span className="brand-caption">A simpler way forward</span></a>
        <div className="header-controls">
          <span className="assistant-status" role="status" aria-label="Assistant status"><span className="status-dot" />{assistantStatus}</span>
          <select aria-label="Assistant language" value={language} disabled={secure}
            onChange={event => changeLanguage(event.target.value as Language)}>
            <option value="en-IN">English</option><option value="ta-IN">தமிழ்</option><option value="tanglish">Tanglish</option>
          </select>
          <details className="settings" onKeyDown={event => {
            if (event.key === 'Escape') { event.currentTarget.open = false; event.currentTarget.querySelector('summary')?.focus(); }
          }}>
            <summary className="icon" aria-label="Settings"><Settings2 size={19} /></summary>
            <div className="settings-content">
              <strong>Made for your privacy</strong>
              <p>Only approved public pages are visible to the assistant. Use private control for forms and sign-in.</p>
              <p>{session.geminiConfigured ? 'AI assistance is configured. If unavailable, guided navigation takes over.' : 'Guided mode is active. No API key is needed for navigation or the simulated demo.'}</p>
              <p>Voice needs on-device speech support and a microphone. Text is always available.</p>
            </div>
          </details>
        </div>
      </header>

      <nav className="mobile-tabs" aria-label="Workspace views">
        <button aria-pressed={mobileView === 'conversation'} onClick={() => setMobileView('conversation')}><MessageSquare size={17} />Conversation</button>
        <button aria-pressed={mobileView === 'browser'} onClick={() => setMobileView('browser')}><Globe2 size={17} />{isPrivate ? 'Private browser' : 'Browser'}</button>
      </nav>

      <main className="main-content">
        {connection === 'offline' && <div className="notice" role="status" aria-label="Connection status"><span>Cannot reach the assistant. Check your connection; we will keep trying.</span><button className="secondary" onClick={() => void reconnect()}><RefreshCw size={16} />Reconnect</button></div>}
        {(error || failure) && <div className="notice" role="alert"><span>{error || failure}</span>{error && <button className="icon" aria-label="Dismiss message" onClick={() => setError('')}><X size={17} /></button>}</div>}
        <div className="workspace" data-mobile-view={mobileView}>
          <section className="assistant-panel" aria-labelledby="conversation-title">
            <div className="panel-head"><h2 id="conversation-title" tabIndex={-1}><Sparkles size={17} />Assistant</h2>
              {session.conversation.length > 0 && !secure ? <button className="quiet" aria-label="Try the simulated portal" disabled={!canRun} onClick={() => run('', true)}><Play size={14} />Simulated demo</button> :
                <span className="mode">{secure ? 'Paused for privacy' : session.geminiConfigured ? 'Here to help' : 'No setup needed'}</span>}</div>
            <div className="chat-scroll" ref={conversation}>
              {!session.conversation.length && !secure && <div className="welcome">
                <span className="eyebrow">YOUR VOICE. YOUR WAY.</span>
                <h1>How can I help<br className="desktop-break" /> you today?</h1>
                <p>Access government services using your voice.</p>
                <div className="suggestions" aria-label="Suggested requests">
                  {['Find driving licence information.', 'Find scholarship information.', 'Find government healthcare services.'].map(example =>
                    <button key={example} disabled={!canRun} onClick={() => run(example)}>{example}</button>)}
                </div>
                <button className="demo-button" disabled={!canRun} onClick={() => run('', true)}><Play size={15} />Try the simulated portal<span>No API key needed</span></button>
              </div>}
              {!!session.conversation.length && <h1 className="sr-only">Your conversation</h1>}
              <ol className="conversation" aria-label="Conversation history" aria-live="polite" aria-relevant="additions text">
                {session.conversation.map(entry => <li className={entry.role} key={entry.id}>
                  <strong>{entry.role === 'user' ? 'You' : 'Speak2Civic'}</strong>
                  <span lang={speechLocale(entry.language ?? language)}>{message(entry)}</span>
                  {!secure && entry.response_mode && <span className="response-mode">{entry.response_mode === 'gemini' ? 'Gemini explanation · evidence linked' : 'Guided answer · public sources'}</span>}
                  {!secure && !!entry.evidence?.length && <details className="evidence-details"><summary>Official evidence<ChevronDown size={14} /></summary>
                    {entry.evidence.map(item => <blockquote key={item.id} cite={item.source}>{item.quote}</blockquote>)}</details>}
                  {!secure && !!entry.sources?.length && <div className="sources">{entry.sources.map(source =>
                    <a key={source.url} href={source.url} target="_blank" rel="noopener noreferrer"><Globe2 size={14} />{source.label}</a>)}</div>}
                </li>)}
              </ol>
              {secure && <div className="private-chat"><LockKeyhole size={25} /><h3>You're in control.</h3><p>Private mode — the assistant cannot see or listen to your activity.</p><button className="secondary" onClick={() => setMobileView('browser')}>View private browser</button></div>}
              {session.memory?.pending_question && !secure && <p className="clarification" role="status">{session.memory.pending_question === 'service' ? replies[language].unsupported : language === 'ta-IN' ? 'எந்த மாநிலம்?' : language === 'tanglish' ? 'Endha state?' : 'Which state?'}</p>}
              {session.conversation.length > 0 && !secure && <div className="follow-ups" aria-label="Follow-up questions">{['What should I do next?', 'What documents do I need?', 'Explain this page.'].map(question => <button disabled={!canChat} key={question} onClick={() => run(question)}>{question}</button>)}</div>}
            </div>
            <div className="composer-area">
              <div className={`voice-status ${listening || speaking ? 'voice-active' : ''}`} role="status" aria-label="Voice interaction state">
                <span className="wave" aria-hidden="true">{[0, 1, 2, 3, 4].map(index => <i key={index} style={{ animationDelay: `${index * 110}ms` }} />)}</span><span>{voiceState}</span>
              </div>
              <div className="voice-controls">
                <button className="quiet" aria-pressed={voiceOn} disabled={secure || !('speechSynthesis' in window)} onClick={() => { if (voiceOn) stopAudio(); setVoiceOn(!voiceOn); }}><Volume2 size={17} />{voiceOn ? 'Voice on' : 'Voice off'}</button>
                <button className={`mic-button ${listening ? 'listening' : ''}`} aria-label={listening ? 'Stop listening' : 'Speak'} aria-describedby="mic-help" aria-pressed={listening} disabled={!canRun} onClick={() => void listen()}><Mic size={27} strokeWidth={1.6} /></button>
                <button className="quiet" aria-label="Interrupt" disabled={secure || (!speaking && !listening && !busy)} onClick={interrupt}><Square size={15} />Interrupt</button>
              </div>
              <p id="mic-help" className="mic-help">{secure ? 'Microphone off for private control.' : !spokenSupport ? 'Speech input is unavailable in this browser. Type instead.' : 'Tap the mic to talk, or type below.'}</p>
              <form className="composer" onSubmit={event => { event.preventDefault(); run(text); }}>
                <label className="sr-only" htmlFor="request">Ask about a public service</label>
                <input id="request" type="text" value={text} maxLength={350} autoComplete="off" enterKeyHint="send"
                  placeholder="Ask about a public service…" disabled={!canChat} onChange={event => setText(event.target.value)} />
                <button className="send-button" aria-label="Send" type="submit" disabled={!canChat || !text.trim()}><Send size={18} /></button>
              </form>
              <p className="privacy-caption"><ShieldCheck size={13} />Keep personal details out of chat.</p>
            </div>
          </section>

          <section className="browser-panel" aria-labelledby="browser-title">
            <div className="panel-head"><h2 id="browser-title" tabIndex={-1}><Globe2 size={17} />Browser</h2><span className="mode">{secure ? 'Only you have control' : 'Assistant-controlled · Public pages'}</span></div>
            {secure ? <>
              <div className="privacy-bar"><LockKeyhole size={19} /><div><strong>Private control</strong><p>Private mode — the assistant cannot see or listen to your activity.</p></div></div>
              {isPrivate ? <BrowserViewer key="private" privateMode available={session.desktopAvailable} ready={session.desktopReady && !privacyPending} title="Private browser" url="Private address hidden" /> : <div className="browser-empty" role="status">Switching to private control…</div>}
              <div className="takeover-bar"><p>Your private browser session will close and its state will be discarded when you resume.</p>
                <button className="primary" ref={resumeTrigger} disabled={!isPrivate || privacyPending} onClick={() => resumeDialog.current?.showModal()}><Play size={16} />Resume Assistant</button></div>
            </> : <>
              <BrowserViewer key="public" privateMode={false} available={session.watchAvailable} ready={ready} title={currentTitle} url={currentUrl} />
              {session.agentActive && <p className="navigation-progress" role="status">Finding the right public page…<button className="quiet" onClick={interrupt}><Square size={14} />Stop</button></p>}
              <div className="takeover-bar"><p><ShieldCheck size={15} />Public browsing is read-only. Take control for forms or sign-in.</p><button className="secondary" disabled={!ready || privacyPending} onClick={() => void privacy(true)}><LockKeyhole size={16} />Take Private Control</button></div>
              <details className="manual-navigation"><summary>Public page controls<ChevronDown size={15} /></summary>
                <div className="browser-tools" aria-label="Browser navigation">
                  <button className="icon" aria-label="Previous page" disabled={!publicPage?.canGoBack || busy} onClick={() => act('back')}><ArrowLeft size={17} /></button>
                  <select aria-label="Official destination" value={selected} disabled={!canRun} onChange={event => setSelected(event.target.value)}>{Object.entries(catalog).filter(([key]) => !key.startsWith('demo-')).map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select>
                  <button className="primary" disabled={!canRun || !catalog[selected]} onClick={() => act('navigate', selected)}>Open</button>
                </div>
                {publicPage && <div className="public-controls"><div className="links" aria-label="Approved links">{publicPage.links.map(id => <button className="secondary" key={id} disabled={busy} onClick={() => act('click', id)}>{catalog[id]}</button>)}</div><div className="button-row"><button className="secondary" disabled={busy} onClick={() => act('scroll', 'up')}><ArrowUp size={16} />Scroll up</button><button className="secondary" disabled={busy} onClick={() => act('scroll', 'down')}><ArrowDown size={16} />Scroll down</button></div></div>}
              </details>
            </>}
            <details className="activity-panel"><summary><span><Activity size={16} />Activity timeline</span><ChevronDown size={15} /></summary><div>
              {session.task && !secure && <p>{session.task.progress}: {session.task.remaining_budget} actions remaining{session.task.termination_reason ? ` · ${session.task.termination_reason.replaceAll('_', ' ')}` : ''}</p>}
              {session.activity.some(item => item.includes('Gemini unavailable')) && <p>AI assistance is unavailable. Guided navigation is continuing.</p>}
              <ol ref={timeline} className="activity" aria-live="polite">{session.activity.map((item, index) => <li key={index}>{item}</li>)}</ol>
              {!session.activity.length && <p>Your navigation steps will appear here.</p>}
            </div></details>
          </section>
        </div>
      </main>
      <dialog ref={resumeDialog} className="confirm-dialog" aria-labelledby="resume-title" aria-describedby="resume-description" onClose={() => resumeTrigger.current?.focus()}>
        <h2 id="resume-title">Resume the assistant?</h2><p id="resume-description">Your private browser session will close and its state will be discarded. The assistant will start fresh on public pages.</p>
        <div className="button-row"><button className="secondary" autoFocus onClick={() => resumeDialog.current?.close()}>Stay private</button><button className="primary" onClick={() => { resumeDialog.current?.close(); void privacy(false); }}>Resume Assistant</button></div>
      </dialog>
    </div>
  );
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
