import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import '@fontsource/inter/400.css';
import '@fontsource/inter/500.css';
import '@fontsource/inter/600.css';
import '@fontsource/space-grotesk/500.css';
import '@fontsource/space-grotesk/600.css';
import '@fontsource/literata/400.css';
import '@fontsource/literata/600.css';

import './styles/tokens.css';
import './styles/base.css';
import './styles/prose.css';

import { App } from './app/App';

const root = document.getElementById('root');
if (!root) throw new Error('index.html has no #root to mount into');

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
