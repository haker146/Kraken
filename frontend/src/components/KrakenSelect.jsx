import React, { useEffect, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import './KrakenSelect.css';

export default function KrakenSelect({
  value,
  options = [],
  onChange,
  placeholder = 'Wybierz…',
}) {
  const [open, setOpen] = useState(false);
  const root = useRef(null);
  const current = options.find((item) => item.id === value) || null;

  useEffect(() => {
    if (!open) return undefined;
    const onDoc = (event) => {
      if (!root.current?.contains(event.target)) setOpen(false);
    };
    const onKey = (event) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDoc);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div className={`kraken-select${open ? ' is-open' : ''}`} ref={root}>
      <button
        type="button"
        className="kraken-select-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
      >
        <span className="kraken-select-copy">
          <strong>{current?.label || current?.id || placeholder}</strong>
          {current?.hint ? <em>{current.hint}</em> : null}
        </span>
        <ChevronDown size={16} />
      </button>
      {open && (
        <ul className="kraken-select-menu" role="listbox">
          {options.map((item) => {
            const on = item.id === value;
            return (
              <li key={item.id}>
                <button
                  type="button"
                  role="option"
                  aria-selected={on}
                  className={on ? 'is-on' : ''}
                  onClick={() => {
                    onChange?.(item.id);
                    setOpen(false);
                  }}
                >
                  <span className="kraken-select-copy">
                    <strong>{item.label || item.id}</strong>
                    {item.hint ? <em>{item.hint}</em> : null}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
