import { useEffect, useId, useState, type ReactNode } from 'react';
import { ApiError } from '../../api/client';
import type { EvaluationView as Result, SuiteInfo } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { describeError } from '../../lab/errorText';
import { useLab } from '../../lab/labContext';
import { EvaluationResult } from './EvaluationView';

type State =
  | { status: 'idle' }
  | { status: 'running' }
  | { status: 'error'; error: ApiError }
  | { status: 'done'; result: Result };

function useSuites(): SuiteInfo[] {
  const { api } = useLab();
  const [suites, setSuites] = useState<SuiteInfo[]>([]);
  useEffect(() => {
    const controller = new AbortController();
    api.suites(controller.signal).then(setSuites, () => undefined);
    return () => controller.abort();
  }, [api]);
  return suites;
}

/** Re-run the lab's measured experiments on synthetic scenes whose right answers are known. */
export function HarnessPanel(): ReactNode {
  const { t, has } = useContent();
  const { api } = useLab();
  const suites = useSuites();
  const selectId = useId();
  const [selected, setSelected] = useState('edges');
  const [state, setState] = useState<State>({ status: 'idle' });
  const word = (suffix: string): string => (has(`harness.suite.${selected}.${suffix}`) ? t(`harness.suite.${selected}.${suffix}`) : '');

  const run = (): void => {
    setState({ status: 'running' });
    api.runSuite(selected).then(
      (result) => setState({ status: 'done', result }),
      (error: unknown) => setState({ status: 'error', error: error instanceof ApiError ? error : new ApiError('network') }),
    );
  };

  return (
    <section aria-labelledby="harness-heading" className="stack">
      <div>
        <h2 id="harness-heading" tabIndex={-1}>
          {t('harness.heading')}
        </h2>
        <p>{t('harness.intro')}</p>
      </div>
      <div className="card stack">
        <div className="param">
          <label htmlFor={selectId}>{t('harness.suiteLabel')}</label>
          <select id={selectId} value={selected} onChange={(e) => { setSelected(e.target.value); setState({ status: 'idle' }); }}>
            {(suites.length > 0 ? suites.map((s) => s.id) : [selected]).map((id) => (
              <option key={id} value={id}>
                {has(`harness.suite.${id}.name`) ? t(`harness.suite.${id}.name`) : id}
              </option>
            ))}
          </select>
        </div>
        <p>{word('description')}</p>
        <p className="muted">{word('lookFor')}</p>
        <div className="row">
          <button type="button" className="primary" onClick={run} disabled={state.status === 'running'}>
            {state.status === 'running' ? t('harness.running') : t('harness.run')}
          </button>
        </div>
      </div>
      {state.status === 'error' ? <StatusMessage kind="error">{describeError(state.error, t, has)}</StatusMessage> : null}
      {state.status === 'done' ? <EvaluationResult result={state.result} exportUrl={api.suiteExportUrl(selected)} /> : null}
    </section>
  );
}
