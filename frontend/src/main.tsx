import React from 'react';
import ReactDOM from 'react-dom/client';
import { createBrowserRouter, RouterProvider } from 'react-router';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import App from './app/App';
import { AuthProvider } from './modules/accounts/AuthProvider';
import './app/styles.css';
import { MotionProvider } from './shared/MotionProvider';

const router = createBrowserRouter([{ path: '*', element: <AuthProvider><App /></AuthProvider> }], {
  basename: import.meta.env.BASE_URL,
});
const queryClient = new QueryClient({ defaultOptions: { mutations: { retry: false } } });

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <MotionProvider><QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider></MotionProvider>
  </React.StrictMode>,
);
