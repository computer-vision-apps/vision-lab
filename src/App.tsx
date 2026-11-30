import { useEffect, useRef, useState, type ReactNode } from 'react';
import { LanguagePicker } from './components/LanguagePicker';
import { MainNav } from './components/MainNav';
import { StatusMessage } from './components/StatusMessage';
import { useContent } from './content/context';
import { useLab } from './lab/labContext';
import { Gallery } from './features/gallery/Gallery';
import { HarnessPanel } from './features/harness/HarnessPanel';
import { HelpView } from './features/help/HelpView';
import { Inspector, type Tab } from './features/inspector/Inspector';
import { ResultsView } from './features/results/ResultsView';
import { VideoExplorer } from './features/video/VideoExplorer';

const TABS: readonly Tab[] = ['gallery', 'inspector', 'video', 'results', 'harness', 'help'];

function currentView(tab: Tab, setTab: (tab: Tab) => void): ReactNode {
  switch (tab) {
    case 'gallery':
      return <Gallery onChosen={(kind) => setTab(kind === 'video' ? 'video' : 'inspector')} />;
    case 'inspector':
      return <Inspector onNavigate={setTab} />;
    case 'video':
      return <VideoExplorer onNavigate={setTab} />;
    case 'results':
      return <ResultsView onNavigate={setTab} />;
    case 'harness':
      return <HarnessPanel />;
    case 'help':
      return <HelpView />;
  }
}

/** Move focus to the new section's heading when the user switches sections (but not on first load). */
function useFocusHeading(tab: Tab): void {
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    document.getElementById(`${tab}-heading`)?.focus();
  }, [tab]);
}

/** In demo mode, a notice above every section that the server is public and keeps nothing. */
function DemoBanner(): ReactNode {
  const { t } = useContent();
  const { catalog } = useLab();
  if (catalog.status !== 'ready' || catalog.limits.mode !== 'demo') return null;
  return (
    <p className="demo-banner" role="note">
      {t('demo.banner')}
    </p>
  );
}

export function App(): ReactNode {
  const { t, loadProblem, retryLoad } = useContent();
  const [tab, setTab] = useState<Tab>('gallery');
  useFocusHeading(tab);

  return (
    <>
      <DemoBanner />
      <a
        className="skip-link"
        href="#main"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById('main')?.focus();
        }}
      >
        {t('app.skip')}
      </a>
      <header className="app-header">
        <div>
          <h1>{t('app.title')}</h1>
          <p className="tagline">{t('app.tagline')}</p>
        </div>
        <LanguagePicker />
      </header>
      <MainNav tabs={TABS} active={tab} onSelect={setTab} />
      <main id="main" tabIndex={-1}>
        {loadProblem ? (
          <div style={{ marginBlockEnd: 'var(--space-4)' }}>
            <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: retryLoad }}>
              {t('content.loadFailed')}
            </StatusMessage>
          </div>
        ) : null}
        {currentView(tab, setTab)}
      </main>
    </>
  );
}
