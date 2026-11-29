import type { ReactNode } from 'react';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { describeError } from '../../lab/errorText';
import { useLab } from '../../lab/labContext';

export function RunStatus(): ReactNode {
  const { t, has } = useContent();
  const { run } = useLab();
  const operatorName = (id: string): string => (has(`operators.${id}.name`) ? t(`operators.${id}.name`) : id);

  switch (run.phase) {
    case 'idle':
      return null;
    case 'running': {
      const progress = run.view && run.view.progress.total > 0 ? ` ${t('run.progress', run.view.progress)}` : '';
      return (
        <StatusMessage kind="info">
          {run.cancelling ? t('run.cancelling') : t('run.processing')}
          {progress}
        </StatusMessage>
      );
    }
    case 'done':
      return <StatusMessage kind="success">{t('run.completed', { operator: operatorName(run.view.operator) })}</StatusMessage>;
    case 'cancelled':
      return <StatusMessage kind="info">{t('run.cancelled')}</StatusMessage>;
    case 'error':
      return <StatusMessage kind="error">{describeError(run.error, t, has, run.operator)}</StatusMessage>;
  }
}
