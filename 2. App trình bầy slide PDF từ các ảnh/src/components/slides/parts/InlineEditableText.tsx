import { useEffect, useRef, useState, type CSSProperties } from 'react';

interface InlineEditableTextProps {
  value: string;
  placeholder?: string;
  interactive?: boolean;
  multiline?: boolean;
  style?: CSSProperties;
  onChange?: (nextValue: string) => void;
}

export function InlineEditableText({
  value,
  placeholder = '',
  interactive = false,
  multiline = false,
  style,
  onChange,
}: InlineEditableTextProps) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value);
  const inputRef = useRef<HTMLInputElement | HTMLTextAreaElement | null>(null);

  useEffect(() => {
    setDraft(value);
  }, [value]);

  useEffect(() => {
    if (editing && inputRef.current) {
      inputRef.current.focus();
      inputRef.current.select();
    }
  }, [editing]);

  if (!interactive || !onChange) {
    return <span style={style}>{value || placeholder}</span>;
  }

  const commit = () => {
    setEditing(false);
    if (draft !== value) {
      onChange(draft);
    }
  };

  if (editing) {
    const sharedStyle: CSSProperties = {
      ...style,
      background: 'rgba(245, 158, 11, 0.14)',
      outline: '2px solid rgba(245, 158, 11, 0.85)',
      borderRadius: 6,
      padding: '2px 8px',
      width: '100%',
      minWidth: 120,
      resize: 'none',
    };

    if (multiline) {
      return (
        <textarea
          ref={(el) => {
            inputRef.current = el;
          }}
          rows={3}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              setDraft(value);
              setEditing(false);
            }
          }}
          onClick={(e) => e.stopPropagation()}
          style={sharedStyle}
        />
      );
    }

    return (
      <input
        ref={(el) => {
          inputRef.current = el;
        }}
        type="text"
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') commit();
          if (e.key === 'Escape') {
            setDraft(value);
            setEditing(false);
          }
        }}
        onClick={(e) => e.stopPropagation()}
        style={sharedStyle}
      />
    );
  }

  return (
    <span
      title="Nhấp để sửa chữ trực tiếp"
      onClick={(e) => {
        e.stopPropagation();
        setEditing(true);
      }}
      style={{
        ...style,
        cursor: 'text',
        borderRadius: 4,
        transition: 'box-shadow 150ms ease',
      }}
      className="hover:ring-2 hover:ring-amber-400/60"
    >
      {value || placeholder}
    </span>
  );
}
