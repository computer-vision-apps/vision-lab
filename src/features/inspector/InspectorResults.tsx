import type { ReactNode } from 'react';
import type { ExperimentView } from '../../api/schemas';
import { useContent } from '../../content/context';
import { useLab } from '../../lab/labContext';
import { Histogram } from './Histogram';
import { ImagePane } from './ImagePane';
import { Measurements } from './Measurements';
import { PixelControls } from './PixelControls';
import { PixelReadout } from './PixelReadout';
import { TimingPanel } from './TimingPanel';
import { useInspectorView } from './useInspectorView';

function InfoCard({ view }: { view: ExperimentView }): ReactNode {
  const { t, has, formatNumber } = useContent();
  const { input } = view;
  const known = input.source === 'sample' && has(`samples.${input.name}.title`);
  return (
    <section className="card stack" aria-labelledby="info-heading">
      <h3 id="info-heading">{t('info.heading')}</h3>
      <dl className="kv">
        <dt>{t('info.source')}</dt>
        <dd>{known ? t(`samples.${input.name}.title`) : t('inspector.uploadName')}</dd>
        <dt>{t('info.size')}</dt>
        <dd className="num">{t('info.sizeValue', { width: input.width ?? 0, height: input.height ?? 0 })}</dd>
        <dt>{t('info.channels')}</dt>
        <dd className="num">{input.channels ?? 0}</dd>
        <dt>{t('info.dtype')}</dt>
        <dd className="num">{input.dtype ?? ''}</dd>
        <dt>{t('info.bytes')}</dt>
        <dd className="num">{formatNumber(input.bytes)}</dd>
        <dt>{t('info.sha256')}</dt>
        <dd className="mono">{input.sha256}</dd>
      </dl>
    </section>
  );
}

/** The panes, pixel tools, numbers and charts for one finished still-image experiment. */
export function InspectorResults({ current }: { current: ExperimentView }): ReactNode {
  const { t, has } = useContent();
  const { api } = useLab();
  const view = useInspectorView();
  const operator = has(`operators.${current.operator}.name`) ? t(`operators.${current.operator}.name`) : current.operator;
  const known = has(`samples.${current.input.name}.title`) && current.input.source === 'sample';
  const name = known ? t(`samples.${current.input.name}.title`) : t('inspector.uploadName');
  const pane = { zoom: view.zoom, cursor: view.here, onSize: view.onSize, onPick: view.pick, onNudge: view.nudge };

  return (
    <>
      <div className="panes">
        <ImagePane
          {...pane}
          layer="source"
          src={api.pictureUrl(current.experimentId, 'source')}
          alt={t('inspector.sourceAlt', { name })}
          heading={t('inspector.source')}
          selected={view.layer === 'source'}
        />
        <ImagePane
          {...pane}
          layer="output"
          src={api.pictureUrl(current.experimentId, 'output')}
          alt={t('inspector.outputAlt', { operator, name })}
          heading={t('inspector.output', { operator })}
          selected={view.layer === 'output'}
        />
      </div>
      <PixelControls
        layer={view.layer}
        cursor={view.here}
        max={view.size}
        zoom={view.zoom}
        onLayer={view.setLayer}
        onCursor={(c) => view.pick(view.layer, c)}
        onZoom={view.setZoom}
      />
      <PixelReadout api={api} experimentId={current.experimentId} layer={view.layer} x={view.here.x} y={view.here.y} />
      {current.result?.measurements['alignmentFound'] === false ? (
        <p className="banner" role="status">{t('matching.insufficient')}</p>
      ) : null}
      {current.result ? <Measurements measurements={current.result.measurements} /> : null}
      {current.result ? <TimingPanel timing={current.result.timing} /> : null}
      <Histogram api={api} experimentId={current.experimentId} layer={view.layer} />
      <InfoCard view={current} />
    </>
  );
}
