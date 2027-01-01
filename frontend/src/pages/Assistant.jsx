/**
 * Asystent Krakena — chat with catalog/PCGW/Steam evidence.
 */
import React, { useEffect, useRef, useState } from 'react';
import { Sparkles, Loader2, ShieldCheck, Hash, Package, Wrench, ExternalLink, Send, Plus, Play } from 'lucide-react';
import { useAppStore } from '../store/useAppStore';
import { bridge } from '../lib/bridge';
import './Assistant.css';

const EXAMPLES = [
  'Jak zainstalować pack do Red Dead Redemption 2 i jakie ma DRM?',
  'Jaki jest najnowszy build Hogwarts Legacy, czy nadal ma Denuvo?',
  'Podaj link do wątku cs.rin.ru Red Dead Redemption 2',
];

function AssistantBubble({ payload, onHub, onMakePlayable, playBusy }) {
  const prose = payload?.prose || {};
  const sources = (payload.sources || []).filter((s) => s.url);
  return (
    <article className="assistant-bubble">
      {payload.name ? (
        <div className="assistant-kicker">{payload.name} · {payload.app_id}</div>
      ) : null}
      <p className="assistant-verdict">{prose.verdict || payload.message}</p>
      {(prose.denuvo || prose.latest_build || prose.pack || prose.install) ? (
        <ul className="assistant-facts">
          {prose.denuvo ? <li><ShieldCheck size={14} /><span>{prose.denuvo}</span></li> : null}
          {prose.latest_build ? <li><Hash size={14} /><span>{prose.latest_build}</span></li> : null}
          {prose.pack && prose.pack !== prose.verdict ? <li><Package size={14} /><span>{prose.pack}</span></li> : null}
          {prose.install && payload.intent === 'install' ? <li><Wrench size={14} /><span>{prose.install}</span></li> : null}
        </ul>
      ) : null}
      {(payload.install_steps || []).length > 0 && payload.intent === 'install' ? (
        <ol className="assistant-steps">
          {payload.install_steps.map((step, i) => (
            <li key={`${i}-${step}`}>{step}</li>
          ))}
        </ol>
      ) : null}
      <div className="assistant-meta">
        {payload.latest_buildid ? <code>Steam {payload.latest_buildid}</code> : null}
        {payload.catalog_filename ? <code>{payload.catalog_filename}</code> : null}
        {payload.pack_build_explicit && payload.crack_buildid ? <code>Pack {payload.crack_buildid}</code> : null}
        {payload.from_gemini ? <span>Gemini z evidence</span> : <span>Katalog / cs.rin.ru</span>}
      </div>
      {sources.length > 0 && (
        <div className="assistant-sources">
          {sources.map((s) => (
            <button
              key={s.url || s.id || s.label}
              type="button"
              className="assistant-src"
              onClick={() => bridge.call('open_url', s.url)}
            >
              {s.label || s.id} <ExternalLink size={10} />
            </button>
          ))}
        </div>
      )}
      {payload.app_id ? (
        <div className="assistant-actions">
          {(payload.can_install || payload.intent === 'install' || payload.needs_crack_file) ? (
            <button
              type="button"
              className="assistant-hub is-fill"
              disabled={playBusy}
              onClick={() => onMakePlayable(payload)}
            >
              {playBusy ? <Loader2 size={12} className="spin" /> : <Play size={12} />}
              Uczyń grywalnym
            </button>
          ) : null}
          <button type="button" className="assistant-hub" onClick={() => onHub(payload)}>
            Otwórz Game Hub
          </button>
        </div>
      ) : null}
    </article>
  );
}

export default function Assistant() {
  const setActiveGame = useAppStore((s) => s.setActiveGame);
  const setActivePage = useAppStore((s) => s.setActivePage);
  const setHubBackPage = useAppStore((s) => s.setHubBackPage);
  const chat = useAppStore((s) => s.assistantChat);
  const pushChat = useAppStore((s) => s.pushAssistantChat);
  const clearChat = useAppStore((s) => s.clearAssistantChat);
  const [query, setQuery] = useState('');
  const [busy, setBusy] = useState(false);
  const [playBusy, setPlayBusy] = useState(false);
  const [progress, setProgress] = useState('');
  const scroller = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    return bridge.on('task_progress', (raw) => {
      try {
        const payload = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (payload?.task === 'kraken_assistant' && payload.status) {
          setProgress(String(payload.status));
        }
      } catch { /* ignore */ }
    });
  }, []);

  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [chat.messages, busy]);

  const makePlayable = async (payload) => {
    if (!payload?.app_id || playBusy) return;
    setPlayBusy(true);
    try {
      const res = await bridge.invokeAsync(
        'make_game_playable',
        [String(payload.app_id), payload.name || ''],
        'make_playable',
        String(payload.app_id),
        180000,
      );
      pushChat({
        role: 'assistant',
        text: res?.message || res?.msg || 'Gotowe.',
        app_id: payload.app_id,
        name: payload.name,
        payload: {
          message: res?.message || res?.msg,
          prose: { verdict: res?.message || res?.msg || 'Gotowe.' },
          app_id: payload.app_id,
          name: payload.name,
        },
      });
    } catch (e) {
      pushChat({
        role: 'assistant',
        text: String(e?.message || e),
        payload: { message: String(e?.message || e) },
      });
    } finally {
      setPlayBusy(false);
    }
  };

  const openHub = (payload) => {
    if (!payload?.app_id) return;
    setActiveGame({
      app_id: String(payload.app_id),
      name: payload.name || `App ${payload.app_id}`,
      cover_url: payload.cover_url
        || payload.image_url
        || `https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/${payload.app_id}/library_600x900.jpg`,
      image_url: payload.image_url || payload.cover_url || '',
    });
    setHubBackPage('assistant');
    setActivePage('game-hub');
  };

  const ask = async (text) => {
    const q = String(text || query || '').trim();
    if (!q || busy) return;
    setQuery('');
    setBusy(true);
    setProgress('Rozpoznaję tytuł…');
    pushChat({ role: 'user', text: q });
    const history = [
      ...(chat.messages || []).slice(-6).map((m) => ({
        role: m.role,
        text: m.role === 'user' ? m.text : (m.payload?.prose?.verdict || m.text || ''),
      })),
      { role: 'user', text: q },
    ];
    try {
      const payload = await bridge.invokeAsync(
        'ask_kraken_assistant',
        [JSON.stringify({
          query: q,
          app_id: chat.appId || '',
          history,
        })],
        'kraken_assistant',
        null,
        120000,
      );
      if (!payload?.success && !payload?.app_id) {
        pushChat({
          role: 'assistant',
          text: payload?.message || 'Nie udało się zebrać evidence.',
          payload: { message: payload?.message || 'Nie udało się zebrać evidence.' },
        });
      } else {
        pushChat({
          role: 'assistant',
          text: (payload.prose || {}).verdict || payload.message || '',
          app_id: payload.app_id,
          name: payload.name,
          payload,
        });
      }
    } catch (e) {
      pushChat({
        role: 'assistant',
        text: String(e?.message || e),
        payload: { message: String(e?.message || e) },
      });
    } finally {
      setBusy(false);
      setProgress('');
      inputRef.current?.focus();
    }
  };

  const onKey = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      ask();
    }
  };

  const empty = (chat.messages || []).length === 0;

  return (
    <div className="assistant-page">
      <header className="assistant-head">
        <Sparkles size={16} />
        <div className="assistant-head-copy">
          <h1>Asystent Krakena</h1>
          {chat.name ? (
            <p>Rozmowa: {chat.name}{chat.appId ? ` · ${chat.appId}` : ''}</p>
          ) : (
            <p>Czat o DRM, instalacji packa i forach (cs.rin.ru). Gemini nie zgaduje warez-URL.</p>
          )}
        </div>
        <button type="button" className="assistant-new" onClick={clearChat} disabled={empty && !query}>
          <Plus size={14} /> Nowa rozmowa
        </button>
      </header>

      <div className="assistant-thread" ref={scroller}>
        {empty ? (
          <div className="assistant-empty">
            <Sparkles size={22} />
            <h2>O czym chcesz pogadać?</h2>
            <p>Pytania zostają w wątku — możesz dopytać „podaj linka” albo „jak zainstalować”.</p>
            <div className="assistant-empty-chips">
              {EXAMPLES.map((ex) => (
                <button key={ex} type="button" className="assistant-chip" onClick={() => ask(ex)}>
                  {ex}
                </button>
              ))}
            </div>
          </div>
        ) : (
          (chat.messages || []).map((m) => (
            <div key={m.id} className={`assistant-row is-${m.role}`}>
              {m.role === 'user' ? (
                <div className="assistant-user">{m.text}</div>
              ) : (
                <AssistantBubble
                  payload={m.payload || { message: m.text }}
                  onHub={openHub}
                  onMakePlayable={makePlayable}
                  playBusy={playBusy}
                />
              )}
            </div>
          ))
        )}
        {busy ? (
          <div className="assistant-row is-assistant">
            <div className="assistant-typing">
              <Loader2 size={14} className="spin" />
              {progress || 'Zbieram evidence…'}
            </div>
          </div>
        ) : null}
      </div>

      <form
        className="assistant-composer"
        onSubmit={(e) => { e.preventDefault(); ask(); }}
      >
        <textarea
          ref={inputRef}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={onKey}
          rows={2}
          placeholder={chat.name ? `Dopytaj o ${chat.name}…` : 'Napisz pytanie o grę, DRM albo pack…'}
        />
        <button type="submit" className="assistant-go" disabled={busy || !query.trim()}>
          {busy ? <Loader2 size={16} className="spin" /> : <Send size={16} />}
        </button>
      </form>
    </div>
  );
}
