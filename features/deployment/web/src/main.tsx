import React from 'react';
import ReactDOM from 'react-dom/client';
import '@astryxdesign/core/reset.css';
import '@astryxdesign/core/astryx.css';
import '@astryxdesign/theme-neutral/theme.css';
import './styles.css';
import { registerIcons } from '@astryxdesign/core';
import { neutralIconRegistry } from '@astryxdesign/theme-neutral/built';
import App from './App';

registerIcons(neutralIconRegistry);

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
