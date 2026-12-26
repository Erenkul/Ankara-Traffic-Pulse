import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './index.css';
import App from './App';
import { STATIC_MODE } from './constants';
import { installStaticApi } from './staticApi';

if (STATIC_MODE) installStaticApi();

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>
);
