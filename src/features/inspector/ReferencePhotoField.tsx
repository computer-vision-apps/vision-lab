import { useId, useRef, type ReactNode } from 'react';
import { useContent } from '../../content/context';

interface Props {
  readonly photo: File | null;
  readonly tooLarge: boolean;
  readonly disabled: boolean;
  readonly onPick: (photo: File | null) => void;
}

export function ReferencePhotoField({ photo, tooLarge, disabled, onPick }: Props): ReactNode {
  const { t } = useContent();
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="param">
      <label htmlFor={id}>{t('matching.reference')}</label>
      <input
        ref={input}
        id={id}
        type="file"
        accept=".jpg,.jpeg,.png"
        disabled={disabled}
        aria-invalid={tooLarge || undefined}
        aria-describedby={tooLarge ? `${id}-help ${id}-error` : `${id}-help`}
        onChange={(event) => onPick(event.currentTarget.files?.[0] ?? null)}
      />
      <small id={`${id}-help`} className="muted">{t('matching.help')}</small>
      {tooLarge ? <p id={`${id}-error`} className="field-error" role="alert">{t('matching.tooLarge')}</p> : null}
      {photo ? (
        <button type="button" disabled={disabled} onClick={() => {
          if (input.current) input.current.value = '';
          onPick(null);
          input.current?.focus();
        }}>
          {t('matching.clear')}
        </button>
      ) : null}
    </div>
  );
}
