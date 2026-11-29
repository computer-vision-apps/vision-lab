import { useEffect, useState, type ReactNode } from 'react';
import type { ExperimentView } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { describeError } from '../../lab/errorText';
import { useLab } from '../../lab/labContext';
import type { Tab } from '../inspector/Inspector';

function useLabels() {
  const { t, has, formatNumber } = useContent();
  const operator = (id: string): string => (has(`operators.${id}.name`) ? t(`operators.${id}.name`) : id);
  const input = (view: ExperimentView): string =>
    view.input.source === 'sample' && has(`samples.${view.input.name}.title`)
      ? t(`samples.${view.input.name}.title`)
      : t('inspector.uploadName');
  const speed = (view: ExperimentView): string => {
    const timing = view.result?.timing ?? {};
    const fps = timing['endToEndFps']; // what the user waited for: decoding and saving included, not busy time alone
    const ms = timing['medianMs'];
    if ('processedFps' in timing || 'endToEndFps' in timing) {
      return typeof fps === 'number' ? t('results.timing.video', { fps: formatNumber(fps) }) : t('timing.notAvailable');
    }
    if (typeof ms === 'number') return t('results.timing.image', { ms: formatNumber(ms), count: Number(timing['repeats'] ?? 0) });
    return t('timing.notAvailable');
  };
  return { operator, input, speed };
}

interface RowProps {
  readonly view: ExperimentView;
  readonly onNavigate: (tab: Tab) => void;
}

function ResultRow({ view, onNavigate }: RowProps): ReactNode {
  const { t } = useContent();
  const labels = useLabels();
  return (
    <tr>
      <th scope="row">{labels.operator(view.operator)}</th>
      <td>{labels.input(view)}</td>
      <td>{t(`status.${view.status}`)}</td>
      <td className="num">{labels.speed(view)}</td>
      <ActionsCell view={view} onNavigate={onNavigate} />
    </tr>
  );
}

/** Open, manifest, and a two-step delete that says so when the server did not delete. */
function ActionsCell({ view, onNavigate }: RowProps): ReactNode {
  const { t, has } = useContent();
  const { api, openExperiment, removeExperiment } = useLab();
  const labels = useLabels();
  const [confirming, setConfirming] = useState(false);
  const [deleteFailure, setDeleteFailure] = useState<{ readonly error: unknown } | null>(null);
  const subject = { operator: labels.operator(view.operator), input: labels.input(view) }; // names each row's buttons
  const confirmDelete = (): void => {
    setConfirming(false);
    setDeleteFailure(null);
    removeExperiment(view.experimentId).catch((error: unknown) => setDeleteFailure({ error }));
  };

  return (
    <td>
      <div className="row">
        {view.status === 'completed' ? (
          <>
            <button
              type="button"
              aria-label={t('results.openLabel', subject)}
              onClick={() => {
                openExperiment(view);
                onNavigate(view.kind === 'video' ? 'video' : 'inspector');
              }}
            >
              {t('results.open')}
            </button>
            <a href={api.manifestUrl(view.experimentId)} download aria-label={t('results.manifestLabel', subject)}>
              {t('results.manifest')}
            </a>
          </>
        ) : null}
        {confirming ? (
          <>
            <button type="button" className="danger" onClick={confirmDelete}>
              {t('results.deleteConfirm')}
            </button>
            <button type="button" onClick={() => setConfirming(false)}>
              {t('results.deleteKeep')}
            </button>
          </>
        ) : (
          <button type="button" aria-label={t('results.deleteLabel', subject)} onClick={() => setConfirming(true)}>
            {t('common.delete')}
          </button>
        )}
      </div>
      {deleteFailure ? (
        <p className="field-error" role="alert">
          {t('results.deleteFailed', { problem: describeError(deleteFailure.error, t, has) })}
        </p>
      ) : null}
    </td>
  );
}

/** Shown above the list when it could not be refreshed: the rows may describe results the server no longer has. */
function StaleListNotice(): ReactNode {
  const { t, has } = useContent();
  const { listProblem, refreshExperiments } = useLab();
  if (!listProblem) return null;
  return (
    <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: refreshExperiments }}>
      {t('results.refreshFailed', { problem: describeError(listProblem.error, t, has) })}
    </StatusMessage>
  );
}

export function ResultsView({ onNavigate }: { onNavigate: (tab: Tab) => void }): ReactNode {
  const { t } = useContent();
  const { experiments, refreshExperiments } = useLab();
  useEffect(refreshExperiments, [refreshExperiments]); // runs still working, or finished in another tab, are listed
  const columns = ['operator', 'input', 'status', 'timing', 'actions'];
  return (
    <section aria-labelledby="results-heading" className="stack">
      <div>
        <h2 id="results-heading" tabIndex={-1}>
          {t('results.heading')}
        </h2>
        <p>{t('results.intro')}</p>
      </div>
      <StaleListNotice />
      {experiments.length === 0 ? (
        <p>{t('results.empty')}</p>
      ) : (
        <div className="scroll-x card">
          <table>
            <caption>{t('results.caption', { count: experiments.length })}</caption>
            <thead>
              <tr>
                {columns.map((c) => (
                  <th key={c} scope="col">
                    {t(`results.col.${c}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {experiments.map((view) => (
                <ResultRow key={view.experimentId} view={view} onNavigate={onNavigate} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
