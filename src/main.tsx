import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createApiClient } from './api/client';
import { App } from './App';
import { ContentProvider } from './content/ContentProvider';
import { LabProvider } from './lab/LabProvider';
import './styles/tokens.css';
import './styles/base.css';
import './styles/layout.css';

const root = document.getElementById('root');
if (!root) throw new Error('missing #root element');
const api = createApiClient();

createRoot(root).render(
  <StrictMode>
    <ContentProvider>
      <LabProvider api={api}>
        <App />
      </LabProvider>
    </ContentProvider>
  </StrictMode>,
);
