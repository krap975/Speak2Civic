import { useEffect, useRef, useState } from 'react';
import { Globe2, LockKeyhole, Maximize2, Minimize2, RefreshCw } from 'lucide-react';

interface Props {
  privateMode: boolean;
  available: boolean;
  ready: boolean;
  title: string;
  url: string;
}

/** Only hosts the existing viewer. Never reads iframe DOM, pixels or private state. */
export function BrowserViewer({ privateMode, available, ready, title, url }: Props) {
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [slow, setSlow] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const expandButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    setLoaded(false);
    setSlow(false);
    if (!available || !ready) return;
    const timer = setTimeout(() => setSlow(true), 12000);
    return () => clearTimeout(timer);
  }, [attempt, available, ready, privateMode]);

  function expand() {
    const node = dialog.current;
    if (!node) return;
    // Keep the same iframe mounted; the native dialog supplies focus containment.
    node.close();
    if (expanded) node.show(); else node.showModal();
    setExpanded(!expanded);
    expandButton.current?.focus();
  }

  return <dialog open ref={dialog} className={`viewer-shell ${expanded ? 'expanded' : ''}`}
    aria-label={expanded ? 'Expanded browser viewer' : 'Browser viewer'}
    onCancel={event => { event.preventDefault(); if (expanded) expand(); }}>
    <div className="viewer-toolbar">
      <div className="site-meta">
        {privateMode ? <LockKeyhole size={17} /> : <Globe2 size={17} />}
        <div><strong title={title}>{title}</strong><span title={url}>{url}</span></div>
      </div>
      <div className="button-row">
        <button className="icon" aria-label="Reconnect browser viewer" disabled={!available || !ready}
          onClick={() => { setLoaded(false); setSlow(false); setAttempt(attempt + 1); }}><RefreshCw size={17} /></button>
        <button className="icon" ref={expandButton} aria-label={expanded ? 'Close expanded browser' : 'Expand browser'}
          aria-expanded={expanded} onClick={expand}>{expanded ? <Minimize2 size={17} /> : <Maximize2 size={17} />}</button>
      </div>
    </div>
    <div className="viewer-stage">
      {available && ready ? <>
        {!loaded && <div className="viewer-loading" role="status">{slow ? 'The viewer is taking longer to load. Try reconnecting.' : 'Loading browser viewer…'}</div>}
        <iframe key={`${privateMode}-${attempt}`} className="desktop" title={privateMode ? 'Private browser' : 'Read-only browser'}
          src={`/novnc/vnc.html?autoconnect=1&resize=scale&${privateMode ? '' : 'view_only=1&'}path=api%2F${privateMode ? 'desktop' : 'watch'}`}
          onLoad={() => setLoaded(true)} onError={() => { setLoaded(false); setSlow(true); }} />
      </> : <div className="browser-empty">
        {privateMode ? <LockKeyhole size={30} strokeWidth={1.3} /> : <Globe2 size={34} strokeWidth={1.2} />}
        <h3>{privateMode ? (available ? 'Preparing your private browser' : 'Private control is active') : 'Your browser, alongside you.'}</h3>
        <p>{privateMode ? (available ? 'The assistant is paused while your viewer starts.' : 'A live viewer is not connected in this setup. Resume the assistant to close this private session.') :
          'Ask for a service in chat. Explore approved public pages here, then take control when you need to.'}</p>
        {!privateMode && !available && <span className="viewer-note">Live view is not connected in this setup. Chat and public-page navigation still work.</span>}
      </div>}
    </div>
    {available && ready && <div className="viewer-footnote">Connection status appears inside the viewer. If disconnected, use reconnect above.</div>}
  </dialog>;
}
