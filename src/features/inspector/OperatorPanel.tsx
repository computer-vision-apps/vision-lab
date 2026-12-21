import { useId, useState, type FormEvent, type ReactNode } from 'react';
import type { OperatorInfo, SampleInfo } from '../../api/schemas';
import { useContent } from '../../content/context';
import { useLab, type LabValue } from '../../lab/labContext';
import { ParamField } from './ParamField';
import { ReferencePhotoField } from './ReferencePhotoField';
import { useOperatorForm } from './useOperatorForm';

interface Props {
  readonly kind: 'image' | 'video';
  readonly operators: readonly OperatorInfo[];
  readonly suggestion: SampleInfo | null;
  readonly maxRepeats: number;
}

const GROUP_ORDER = ['pixels', 'filters', 'regions', 'geometry', 'hough', 'features', 'neural', 'video', 'flow'];
const STARTER_OPERATIONS = new Set([
  'identity', 'grayscale', 'channel', 'resize', 'box_blur', 'gaussian_blur', 'median_blur',
  'canny', 'threshold_global', 'contours', 'video_sample',
]);
type Form = ReturnType<typeof useOperatorForm>;

function OperatorPicker({ operators, selectedId, onChoose }: {
  operators: readonly OperatorInfo[]; selectedId: string; onChoose: (id: string) => void;
}): ReactNode {
  const { t, has } = useContent();
  const id = useId();
  const groups = GROUP_ORDER.map((group) => {
    const items = operators.filter((op) => op.group === group)
      .sort((a, b) => Number(STARTER_OPERATIONS.has(b.id)) - Number(STARTER_OPERATIONS.has(a.id)));
    return { group, items };
  });
  const option = (op: OperatorInfo): string => {
    const key = `operators.${op.id}.name`;
    if (!has(key)) return op.id;
    const name = t(key);
    return STARTER_OPERATIONS.has(op.id) ? name : t('operatorPanel.advancedOption', { name });
  };
  return (
    <div className="param">
      <label htmlFor={id}>{t('operatorPanel.operator')}</label>
      <select id={id} value={selectedId} onChange={(e) => onChoose(e.target.value)}>
        {groups
          .filter(({ items }) => items.length > 0)
          .map(({ group, items }) => (
            <optgroup key={group} label={t(`groups.${group}`)}>
              {items.map((op) => (
                <option key={op.id} value={op.id}>
                  {option(op)}
                </option>
              ))}
            </optgroup>
          ))}
      </select>
    </div>
  );
}

function OperatorHelp({ operatorId }: { operatorId: string }): ReactNode {
  const { t, has } = useContent();
  const word = (suffix: string): string => {
    const key = `operators.${operatorId}.${suffix}`;
    return has(key) ? t(key) : '';
  };
  const realPhotos = word('realPhotos');
  return (
    <>
      <p>{word('summary')}</p>
      <details>
        <summary>{t('operatorPanel.explain')}</summary>
        <p>{word('explain')}</p>
        {realPhotos ? (
          <>
            <h4>{t('operatorPanel.onRealPhotos')}</h4>
            <p>{realPhotos}</p>
          </>
        ) : null}
      </details>
    </>
  );
}

function RepeatsField({ form, max }: { form: Form; max: number }): ReactNode {
  const { t } = useContent();
  const id = useId();
  return (
    <div className="param">
      <label htmlFor={id}>{t('operatorPanel.repeats')}</label>
      <input
        id={id}
        type="number"
        min={1}
        max={max}
        step={1}
        value={form.repeatsText}
        aria-invalid={form.repeats.ok ? undefined : true}
        onChange={(e) => form.setRepeatsText(e.target.value)}
      />
      <small className="muted">{t('operatorPanel.repeatsHelp', { max })}</small>
      {form.repeats.ok ? null : <p className="field-error">{t(`validation.${form.repeats.reason}`, { min: 1, max })}</p>}
    </div>
  );
}

function ParamFieldset({ operator, form }: { operator: OperatorInfo; form: Form }): ReactNode {
  const { t } = useContent();
  return (
    <fieldset className="param-list">
      <legend>{operator.params.length > 0 ? t('operatorPanel.params') : t('operatorPanel.noParams')}</legend>
      {operator.params.map((param) => (
        <ParamField
          key={`${operator.id}.${param.name}`}
          operatorId={operator.id}
          param={param}
          draft={form.drafts[param.name] ?? ''}
          error={form.errors[param.name]}
          onChange={form.change}
        />
      ))}
    </fieldset>
  );
}

interface ActionProps {
  readonly canRun: boolean;
  readonly running: boolean;
  readonly onReset: () => void;
}

function ActionRow({ canRun, running, onReset }: ActionProps): ReactNode {
  const { t } = useContent();
  const { cancelRun } = useLab();
  return (
    <div className="row">
      <button type="submit" className="primary" disabled={!canRun}>
        {running ? t('operatorPanel.running') : t('operatorPanel.run')}
      </button>
      {running ? (
        <button type="button" onClick={cancelRun}>
          {t('common.cancel')}
        </button>
      ) : null}
      <button type="button" disabled={running} onClick={onReset}>
        {t('operatorPanel.reset')}
      </button>
    </div>
  );
}

interface SuggestionProps {
  readonly sample: SampleInfo;
  readonly disabled: boolean;
  readonly onClick: () => void;
}

function SuggestionButton({ sample, disabled, onClick }: SuggestionProps): ReactNode {
  const { t, has } = useContent();
  const key = `samples.${sample.id}.try`;
  return (
    <button type="button" className={sample.id === 'shapes' ? 'primary' : undefined} disabled={disabled} onClick={onClick}>
      {has(key) ? t(key) : t('operatorPanel.trySuggestion')}
    </button>
  );
}

function referenceLimit(id: string, { limits, source }: LabValue): number | null {
  if (id !== 'keypoints_homography' || limits?.mode !== 'local') return null;
  return limits.imageBytes - (source?.kind === 'file' ? source.file.size : 0);
}

function usePanelForm({ kind, operators, suggestion, maxRepeats }: Props) {
  const lab = useLab();
  const [photo, setPhoto] = useState<File | null>(null);
  const form = useOperatorForm(operators, suggestion, { maxRepeats, preset: lab.preset, hasReference: photo !== null });
  const { operator } = form;
  const photoLimit = referenceLimit(form.selectedId, lab);
  const tooLarge = (photo?.size ?? 0) > (photoLimit ?? Infinity);
  const running = lab.run.phase === 'running';
  const invalid = form.hasErrors || (kind === 'image' && !form.repeats.ok);
  const canRun = !invalid && !tooLarge && !running;

  const choose = (id: string): void => {
    if (id !== form.selectedId) setPhoto(null);
    form.choose(id);
  };

  const repeats = form.repeats.ok ? form.repeats.value : 1;
  const submit = (event: FormEvent): void => {
    event.preventDefault();
    if (!operator || !canRun) return;
    lab.runOperator(operator.id, form.values, repeats, photo ?? undefined);
  };
  const trySuggestion = (): void => {
    const picked = form.applySuggestion();
    if (picked) {
      setPhoto(null);
      lab.runOperator(picked.operatorId, picked.values, repeats);
    }
  };
  return { form, choose, photo, setPhoto, photoLimit, tooLarge, running, canRun, submit, trySuggestion };
}

export function OperatorPanel(props: Props): ReactNode {
  const { t } = useContent();
  const headingId = useId();
  const { kind, operators, suggestion, maxRepeats } = props;
  const {
    form, choose, photo, setPhoto, photoLimit, tooLarge, running, canRun, submit, trySuggestion,
  } = usePanelForm(props);
  const { operator } = form;
  return (
    <form className="card stack" aria-labelledby={headingId} onSubmit={submit}>
      <h3 id={headingId}>{t('operatorPanel.heading')}</h3>
      {suggestion ? <SuggestionButton sample={suggestion} disabled={running} onClick={trySuggestion} /> : null}
      <OperatorPicker operators={operators} selectedId={form.selectedId} onChoose={choose} />
      {operator ? <OperatorHelp operatorId={operator.id} /> : null}
      {photoLimit === null ? null : (
        <ReferencePhotoField photo={photo} tooLarge={tooLarge} disabled={running} onPick={setPhoto} />
      )}
      {operator ? <ParamFieldset operator={operator} form={form} /> : null}
      {kind === 'image' ? <RepeatsField form={form} max={maxRepeats} /> : null}
      <ActionRow
        canRun={operator !== undefined && canRun}
        running={running}
        onReset={() => form.choose(form.selectedId)}
      />
    </form>
  );
}
