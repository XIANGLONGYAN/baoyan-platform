import React from 'react';
import ReactDOM from 'react-dom/client';
import { createBrowserRouter, RouterProvider } from 'react-router';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import App from './app/App';
import { AuthProvider } from './modules/accounts/AuthProvider';
import './app/styles.css';

const router = createBrowserRouter([{ path: '*', element: <AuthProvider><App /></AuthProvider> }]);
const queryClient = new QueryClient({ defaultOptions: { mutations: { retry: false } } });

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </React.StrictMode>,
);
