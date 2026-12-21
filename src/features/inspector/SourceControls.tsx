import type { ReactNode } from 'react';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { describeError } from '../../lab/errorText';
import { formKey, useLab } from '../../lab/labContext';
import { OperatorPanel } from './OperatorPanel';

export function SourceControls({ kind, onGallery }: {
  readonly kind: 'image' | 'video';
  readonly onGallery?: () => void;
}): ReactNode {
  const { t, has } = useContent();
  const { source, operators, limits, preset } = useLab();
  const { state, reload } = operators;
  if (!source) {
    return (
      <div className="card stack">
        <p>{t('inspector.noSourceForRun')}</p>
        {onGallery ? <button type="button" onClick={onGallery}>{t('inspector.goGallery')}</button> : null}
      </div>
    );
  }
  if (state.status === 'error') {
    return (
      <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: reload }}>
        {t('operators.loadFailed')} {describeError(state.error, t, has)}
      </StatusMessage>
    );
  }
  if (!limits) return null;
  if (state.status === 'loading') return <p>{t('common.loading')}</p>;
  return (
    <OperatorPanel key={`${formKey(source, preset)}:${limits.mode}`} kind={kind}
      operators={state.data.filter((operator) => operator.kind === kind)}
      suggestion={source.kind === 'sample' ? source.sample : null} maxRepeats={limits.timingRepeats} />
  );
}
