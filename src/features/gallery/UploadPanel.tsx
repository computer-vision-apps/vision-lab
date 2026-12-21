import { useId, useState, type ChangeEvent, type ReactNode } from 'react';
import type { Limits } from '../../api/schemas';
import { useContent } from '../../content/context';
import { useLab } from '../../lab/labContext';

const IMAGE_EXTENSIONS = ['.png', '.jpg', '.jpeg'];
const VIDEO_EXTENSIONS = ['.mp4', '.webm'];
const MIB = 1024 * 1024;
export const UPLOAD_INPUT_ID = 'gallery-file';

export function classifyFile(name: string): 'image' | 'video' | null {
  const lower = name.toLowerCase();
  if (IMAGE_EXTENSIONS.some((ext) => lower.endsWith(ext))) return 'image';
  if (VIDEO_EXTENSIONS.some((ext) => lower.endsWith(ext))) return 'video';
  return null;
}

type Problem = { key: string; values?: Record<string, number> } | null;

interface Props {
  readonly limits: Limits;
  readonly onChosen: (kind: 'image' | 'video') => void;
}

/** Open sends the chosen file to the server described in the upload notice. */
export function UploadPanel({ limits, onChosen }: Props): ReactNode {
  const { t } = useContent();
  const { chooseSource } = useLab();
  const inputId = UPLOAD_INPUT_ID;
  const helpId = useId();
  const problemId = useId();
  const [file, setFile] = useState<File | null>(null);
  const [problem, setProblem] = useState<Problem>(null);

  const onPick = (event: ChangeEvent<HTMLInputElement>): void => {
    const picked = event.target.files?.[0] ?? null;
    setFile(null);
    setProblem(null);
    if (!picked) return;
    const kind = classifyFile(picked.name);
    const cap = kind === 'video' ? limits.videoBytes : limits.imageBytes;
    if (kind === null) setProblem({ key: 'gallery.upload.unsupported' });
    else if (picked.size > cap) setProblem({ key: 'gallery.upload.tooLarge', values: { limitMb: Math.round(cap / MIB) } });
    else setFile(picked);
  };

  const open = (): void => {
    const kind = file ? classifyFile(file.name) : null;
    if (!file || !kind) return;
    chooseSource({ kind: 'file', file, mediaKind: kind });
    onChosen(kind);
  };

  return (
    <section className="card stack" aria-labelledby={`${inputId}-h`}>
      <h3 id={`${inputId}-h`}>{t('gallery.upload.heading')}</h3>
      <p id={helpId} className="muted">
        {t(limits.mode === 'demo' ? 'gallery.upload.helpDemo' : 'gallery.upload.help', {
          imageMb: Math.round(limits.imageBytes / MIB),
          videoMb: Math.round(limits.videoBytes / MIB),
          seconds: limits.videoSeconds,
          minutes: limits.retentionMinutes,
        })}
      </p>
      <div>
        <label htmlFor={inputId}>{t('gallery.upload.choose')}</label>
        <br />
        <input id={inputId} type="file" accept=".png,.jpg,.jpeg,.mp4,.webm" onChange={onPick}
          aria-invalid={problem ? true : undefined} aria-describedby={problem ? `${helpId} ${problemId}` : helpId} />
      </div>
      {problem ? (
        <p id={problemId} className="field-error" role="alert">
          {t(problem.key, problem.values)}
        </p>
      ) : null}
      {file ? <p>{t('gallery.upload.selected', { name: file.name })}</p> : null}
      <button type="button" className="primary" disabled={!file} onClick={open}>
        {t(file && classifyFile(file.name) === 'video' ? 'gallery.upload.openVideo' : 'gallery.upload.open')}
      </button>
    </section>
  );
}
