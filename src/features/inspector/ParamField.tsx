import { useId, type ReactNode } from 'react';
import type { ParamInfo } from '../../api/schemas';
import { useContent } from '../../content/context';
import type { Draft, Reason } from './paramForm';

interface Props {
  readonly operatorId: string;
  readonly param: ParamInfo;
  readonly draft: Draft;
  readonly error?: Reason;
  readonly onChange: (name: string, draft: Draft) => void;
}

interface InputProps {
  readonly id: string;
  readonly param: ParamInfo;
  readonly draft: Draft;
  readonly describedBy: string | undefined;
  readonly invalid: boolean;
  readonly label: string;
  readonly choiceLabel: (value: string) => string;
  readonly onChange: (draft: Draft) => void;
}

function EnumInput({ id, param, draft, describedBy, choiceLabel, onChange }: InputProps): ReactNode {
  return (
    <select id={id} value={String(draft)} aria-describedby={describedBy} onChange={(e) => onChange(e.target.value)}>
      {param.choices.map((choice) => (
        <option key={choice} value={choice}>
          {choiceLabel(choice)}
        </option>
      ))}
    </select>
  );
}

function BoolInput({ id, draft, describedBy, onChange }: InputProps): ReactNode {
  return (
    <input id={id} type="checkbox" checked={draft === true} aria-describedby={describedBy} onChange={(e) => onChange(e.target.checked)} />
  );
}

function Slider({ param, draft, label, onChange }: InputProps): ReactNode {
  const { t } = useContent();
  const { minimum, maximum, step } = param;
  if (minimum === null || maximum === null) return <span />;
  const numeric = Number(draft);
  const value = Number.isFinite(numeric) ? Math.min(Math.max(numeric, minimum), maximum) : minimum;
  return (
    <input
      type="range"
      aria-label={t('operatorPanel.sliderLabel', { name: label })}
      min={minimum}
      max={maximum}
      step={step ?? undefined}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

function NumberInput(props: InputProps): ReactNode {
  const { id, param, draft, describedBy, invalid, onChange } = props;
  const { minimum, maximum, step } = param;
  return (
    <div className="controls">
      <Slider {...props} />
      <input
        id={id}
        type="number"
        inputMode="decimal"
        min={minimum ?? undefined}
        max={maximum ?? undefined}
        step={step ?? 'any'}
        value={String(draft)}
        aria-invalid={invalid ? true : undefined}
        aria-describedby={describedBy}
        onChange={(e) => onChange(e.target.value)}
      />
    </div>
  );
}

const INPUTS = { bool: BoolInput, enum: EnumInput, int: NumberInput, float: NumberInput } as const;

export function ParamField({ operatorId, param, draft, error, onChange }: Props): ReactNode {
  const { t, has } = useContent();
  const id = useId();
  const base = `operators.${operatorId}.params.${param.name}`;
  const label = has(`${base}.label`) ? t(`${base}.label`) : param.name;
  const help = has(`${base}.help`) ? t(`${base}.help`) : '';
  const describedBy = [help ? `${id}-help` : '', error ? `${id}-error` : ''].filter(Boolean).join(' ') || undefined;
  const Input = INPUTS[param.kind];
  return (
    <div className="param">
      <label htmlFor={id}>{label}</label>
      <Input
        id={id}
        param={param}
        draft={draft}
        describedBy={describedBy}
        invalid={error !== undefined}
        label={label}
        choiceLabel={(value) => (has(`${base}.choices.${value}`) ? t(`${base}.choices.${value}`) : value)}
        onChange={(next) => onChange(param.name, next)}
      />
      {help ? (
        <small id={`${id}-help`} className="muted">
          {help}
        </small>
      ) : null}
      {error ? (
        <p id={`${id}-error`} className="field-error">
          {t(`validation.${error}`, { min: param.minimum ?? 0, max: param.maximum ?? 0 })}
        </p>
      ) : null}
    </div>
  );
}
