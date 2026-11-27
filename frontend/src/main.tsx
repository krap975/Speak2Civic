import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity, ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Compass,
  Globe2, LockKeyhole, Play, RefreshCw, ShieldCheck, Sparkles, Volume2,
} from 'lucide-react';

import { request, type Operation, type Session, type State } from './api';
import './styles.css';

const statusLabels: Record<State, string> = {
  IDLE: 'Ready', RUNNING: 'Working', PRIVATE: 'Private control', COMPLETED: 'Action complete', ERROR: 'Needs attention',
};
const messages = {
  'en-IN': {
    ready: 'Choose an official destination to get started.',
    public: 'Choose a public link to continue or take control to use the website directly.',
    private: 'Private control is active. You can resume the assistant when you are finished.',
  },
  'ta-IN': {
    ready: 'தொடங்க ஓர் அதிகாரப்பூர்வ இணையதளத்தைத் தேர்வுசெய்யுங்கள்.',
    public: 'தொடர ஓர் இணைப்பைத் தேர்வுசெய்யுங்கள் அல்லது இணையதளத்தை நீங்களே பயன்படுத்துங்கள்.',
    private: 'தனிப்பட்ட கட்டுப்பாடு செயல்பாட்டில் உள்ளது. முடிந்ததும் உதவியாளரை மீண்டும் இயக்கலாம்.',
  },
};
const emptySession: Session = {
  state: 'IDLE', page: null, recommendation: null, activity: [], desktopAvailable: false,
};

function App() {
  const [session, setSession] = useState(emptySession);
  const [destinations, setDestinations] = useState<Record<string, string>>({});
  const [selected, setSelected] = useState('india');
  const [language, setLanguage] = useState<keyof typeof messages>('en-IN');
  const [ready, setReady] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');

  async function load() {
    setError('');
    try {
      const [next, catalog] = await Promise.all([
        request<Session>('session'), request<Record<string, string>>('destinations'),
      ]);
      setSession(next);
      setDestinations(catalog);
      setReady(true);
    } catch {
      setError('The local service is unavailable. Try reconnecting.');
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function update(path: string, data: object) {
    setPending(true);
    setError('');
    try {
      setSession(await request<Session>(path, data));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not complete the request.');
      try {
        setSession(await request<Session>('session'));
      } catch {
        setReady(false);
      }
    } finally {
      setPending(false);
    }
  }

  const isPrivate = session.state === 'PRIVATE';
  const isBusy = pending || session.state === 'RUNNING';
  const page = session.page;
  const message = messages[language][isPrivate ? 'private' : page ? 'public' : 'ready'];

  function act(operation: Operation, target?: string) {
    void update('action', { operation, target });
  }

  function privacy(takeControl: boolean) {
    window.speechSynthesis?.cancel();
    void update(
      `privacy/${takeControl ? 'take-control' : 'resume'}`,
      takeControl ? {} : { authorized: true },
    );
  }

  function speak() {
    const voice = new SpeechSynthesisUtterance(message);
    voice.lang = language;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(voice);
  }

  return (
    <div className="shell">
      <header className="masthead">
        <a className="brand" href="/">
          <span className="brand-mark"><Compass size={24} aria-hidden="true" /></span>
          <span>Speak2Civic</span>
        </a>
        <span className={`status status-${session.state.toLowerCase()}`} role="status">
          <i />{!ready ? 'Disconnected' : isBusy ? 'Working' : statusLabels[session.state]}
        </span>
      </header>

      <main>
        <div className="intro">
          <h1>Public service navigator</h1>
          <p>Explore official Indian government services with guided browser controls.</p>
        </div>

        {error && (
          <div className="error" role="alert">
            <span>{error}</span>
            {!ready && <button onClick={() => void load()}>Reconnect</button>}
          </div>
        )}

        <div className="workspace">
          <section className="panel browser-panel" aria-labelledby="browser-title">
            <div className="panel-head">
              <h2 id="browser-title"><Globe2 size={19} /> Browser</h2>
              {isPrivate ? (
                <button className="primary compact" disabled={isBusy} onClick={() => privacy(false)}>
                  <Play size={16} /> Resume
                </button>
              ) : (
                <button className="secondary compact" disabled={!ready || isBusy} onClick={() => privacy(true)}>
                  <LockKeyhole size={16} /> Take Control
                </button>
              )}
            </div>

            {isPrivate ? (
              <>
                <div className="private-note">
                  <ShieldCheck size={19} />
                  <span>Browser control belongs to you. Resume closes this private browser session.</span>
                </div>
                {session.desktopAvailable ? (
                  <iframe className="desktop" title="Private browser"
                    src="/novnc/vnc.html?autoconnect=1&resize=scale&path=api%2Fdesktop" />
                ) : (
                  <div className="empty">Interactive browser access is available in Docker Compose.</div>
                )}
              </>
            ) : (
              <>
                <div className="browser-tools" aria-label="Browser navigation">
                  <button className="icon" aria-label="Previous page" title="Previous page"
                    disabled={!page?.canGoBack || isBusy} onClick={() => act('back')}><ArrowLeft size={18} /></button>
                  <button className="icon" aria-label="Refresh summary" title="Refresh summary"
                    disabled={!page || isBusy} onClick={() => act('inspect')}><RefreshCw size={16} /></button>
                  <select aria-label="Official destination" value={selected} disabled={!ready || isBusy}
                    onChange={event => setSelected(event.target.value)}>
                    {Object.entries(destinations).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
                  </select>
                  <button className="primary" disabled={!ready || isBusy} onClick={() => act('navigate', selected)}>
                    Open <ArrowRight size={17} />
                  </button>
                </div>

                {page ? (
                  <div className="summary">
                    <h3>{destinations[page.destination]}</h3>
                    <p>{page.headings} headings · {page.scrollPercent}% scrolled</p>
                    <div className="links" aria-label="Approved links">
                      {page.links.map(id => (
                        <button className="link" key={id} disabled={isBusy} onClick={() => act('click', id)}>
                          {destinations[id]}<ArrowRight size={17} />
                        </button>
                      ))}
                      {!page.links.length && <p>This page has no links in the public catalog.</p>}
                    </div>
                    <div className="scroll-tools">
                      <button className="secondary compact" disabled={isBusy} onClick={() => act('scroll', 'up')}>
                        <ArrowUp size={16} /> Scroll up
                      </button>
                      <button className="secondary compact" disabled={isBusy} onClick={() => act('scroll', 'down')}>
                        <ArrowDown size={16} /> Scroll down
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="empty">
                    <span className="empty-icon"><Compass size={34} /></span>
                    <h3>Open an official destination</h3>
                    <p>Approved links will appear here once the page loads.</p>
                  </div>
                )}
              </>
            )}
          </section>

          <aside className="sidebar">
            <section className="panel" aria-labelledby="assistant-title">
              <div className="panel-head">
                <h2 id="assistant-title"><Sparkles size={18} /> Assistant</h2>
              </div>
              <div className="side-content">
                <p lang={language}>{message}</p>
                {session.recommendation && !isPrivate && (
                  <p className="recommendation">Suggested next page: {destinations[session.recommendation]}</p>
                )}
                <div className="voice-controls">
                  <select aria-label="Guidance language" value={language}
                    onChange={event => setLanguage(event.target.value as keyof typeof messages)}>
                    <option value="en-IN">English</option>
                    <option value="ta-IN">தமிழ்</option>
                  </select>
                  <button className="secondary compact" disabled={!('speechSynthesis' in window) || isPrivate || isBusy}
                    onClick={speak}><Volume2 size={17} /> Listen</button>
                </div>
                {page && !isPrivate && (
                  <button className="secondary compact" disabled={isBusy} onClick={() => act('guide')}>
                    <Sparkles size={16} /> Suggest a next page
                  </button>
                )}
              </div>
            </section>

            <section className="panel" aria-labelledby="activity-title">
              <div className="panel-head"><h2 id="activity-title"><Activity size={18} /> Activity log</h2></div>
              <div className="side-content">
                {!session.activity.length ? <p>No browser activity yet.</p> : (
                  <ol className="activity" aria-live="polite">
                    {session.activity.map((item, index) => <li key={index}>{item}</li>)}
                  </ol>
                )}
              </div>
            </section>
          </aside>
        </div>
      </main>
    </div>
  );
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
