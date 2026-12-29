import { RouterProvider } from 'react-router';
import { router } from './routes';
import { useEffect } from 'react';
import { LanguageProvider } from './components/LanguageContext';

function App() {
  useEffect(() => {
    document.documentElement.classList.remove('dark');
    try { localStorage.removeItem('darkMode'); } catch { /* Storage may be disabled. */ }
  }, []);
  return (
      <LanguageProvider>
        <RouterProvider router={router} />
      </LanguageProvider>
  );
}

export default App;
