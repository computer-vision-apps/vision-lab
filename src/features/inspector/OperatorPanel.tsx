import { useId, type FormEvent, type ReactNode } from 'react';
import type { OperatorInfo, SampleInfo } from '../../api/schemas';
import { useContent } from '../../content/context';
import { useLab } from '../../lab/labContext';
import { ParamField } from './ParamField';
import { useOperatorForm } from './useOperatorForm';

interface Props {
  readonly kind: 'image' | 'video';
  readonly operators: readonly OperatorInfo[];
  readonly suggestion: SampleInfo | null;
  readonly maxRepeats: number;
}

const GROUP_ORDER = ['pixels', 'filters', 'regions', 'geometry', 'hough', 'features', 'neural', 'video', 'flow'];
type Form = ReturnType<typeof useOperatorForm>;

function OperatorPicker({ operators, form }: { operators: readonly OperatorInfo[]; form: Form }): ReactNode {
  const { t, has } = useContent();
  const id = useId();
  const groups = GROUP_ORDER.map((group) => ({ group, items: operators.filter((op) => op.group === group) }));
  return (
    <div className="param">
      <label htmlFor={id}>{t('operatorPanel.operator')}</label>
      <select id={id} value={form.selectedId} onChange={(e) => form.choose(e.target.value)}>
        {groups
          .filter(({ items }) => items.length > 0)
          .map(({ group, items }) => (
            <optgroup key={group} label={t(`groups.${group}`)}>
              {items.map((op) => (
                <option key={op.id} value={op.id}>
                  {has(`operators.${op.id}.name`) ? t(`operators.${op.id}.name`) : op.id}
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
    <button type="button" disabled={disabled} onClick={onClick}>
      {has(key) ? t(key) : t('operatorPanel.trySuggestion')}
    </button>
  );
}

export function OperatorPanel({ kind, operators, suggestion, maxRepeats }: Props): ReactNode {
  const { t } = useContent();
  const { run, runOperator, preset } = useLab();
  const headingId = useId();
  const form = useOperatorForm(operators, suggestion, maxRepeats, preset); // the parent keys this panel by formKey
  const { operator } = form;
  const running = run.phase === 'running';
  const invalid = form.hasErrors || (kind === 'image' && !form.repeats.ok);
  const canRun = operator !== undefined && !invalid && !running;

  const repeats = form.repeats.ok ? form.repeats.value : 1;
  const submit = (event: FormEvent): void => {
    event.preventDefault();
    if (operator && canRun) runOperator(operator.id, form.values, repeats);
  };
  const trySuggestion = (): void => {
    const picked = form.applySuggestion();
    if (picked) runOperator(picked.operatorId, picked.values, repeats); // the label names an action, so do it
  };

  return (
    <form className="card stack" aria-labelledby={headingId} onSubmit={submit}>
      <h3 id={headingId}>{t('operatorPanel.heading')}</h3>
      <OperatorPicker operators={operators} form={form} />
      {operator ? <OperatorHelp operatorId={operator.id} /> : null}
      {operator ? <ParamFieldset operator={operator} form={form} /> : null}
      {kind === 'image' ? <RepeatsField form={form} max={maxRepeats} /> : null}
      <ActionRow canRun={canRun} running={running} onReset={() => form.choose(form.selectedId)} />
      {suggestion ? <SuggestionButton sample={suggestion} disabled={running} onClick={trySuggestion} /> : null}
    </form>
  );
}
