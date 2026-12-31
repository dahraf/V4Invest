import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Link,
  NavLink,
  Outlet,
  RouterProvider,
  ScrollRestoration,
  createBrowserRouter,
  createMemoryRouter,
} from 'react-router';
import Home from './Home';
import Search from './Search';
import SymbolPage from './Symbol';
import { Notice } from './ui';
import './style.css';

const Logo = () => (
  <svg viewBox="4 10 86 86" fill="none" strokeLinecap="round" strokeWidth="11" aria-hidden="true">
    <path d="M10 22 40 84M70 22v62M47.7 68H83" stroke="#fff" />
    <path d="M40 84 70 22" stroke="#2ec4b6" />
  </svg>
);
const Lens = () => (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <circle cx="10.5" cy="10.5" r="6.5" />
    <path d="m15.5 15.5 5 5" />
  </svg>
);
type Theme = 'auto' | 'light' | 'dark';

function Shell() {
  const [finding, setFinding] = useState(false);
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      return (localStorage.getItem('v4invest.theme') as Theme) || 'auto';
    } catch {
      return 'auto';
    }
  });
  useEffect(() => {
    if (theme === 'auto') delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem('v4invest.theme', theme);
    } catch {
      // The choice lasts for this visit only.
    }
  }, [theme]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && /INPUT|TEXTAREA/.test(e.target.tagName);
      if (!typing && (e.key === '/' || (e.key === 'k' && (e.metaKey || e.ctrlKey)))) {
        e.preventDefault();
        setFinding(true);
      }
    };
    addEventListener('keydown', key);
    return () => removeEventListener('keydown', key);
  }, []);
  const dark = theme === 'dark' || (theme === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches);
  return (
    <>
      <header className="top">
        <div className="in">
          <Link to="/" className="brand" aria-label="V4 Invest، صفحه‌ی اول">
            <Logo /> Invest
          </Link>
          <nav aria-label="بخش‌ها">
            <NavLink to="/" end viewTransition>
              بازار
            </NavLink>
          </nav>
          <button type="button" className="find" onClick={() => setFinding(true)}>
            <Lens /> جست‌وجوی نماد
          </button>
          <button
            type="button"
            className="theme"
            aria-label={dark ? 'حالت روشن' : 'حالت تیره'}
            onClick={() => setTheme(dark ? 'light' : 'dark')}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <circle cx="12" cy="12" r="8" />
              <path d="M12 4a8 8 0 0 1 0 16z" />
            </svg>
          </button>
        </div>
      </header>
      <main>
        <Outlet />
      </main>
      <footer>
        <div className="in">
          <p>عددها از TSETMC، بورس کالا و کدال می‌آیند و پس از پایان معاملات به‌روز می‌شوند.</p>
          <p>امتیاز V4 مقایسه‌ی آماری است، نه توصیه‌ی خرید یا فروش.</p>
        </div>
      </footer>
      {finding ? <Search onClose={() => setFinding(false)} /> : null}
      <ScrollRestoration />
    </>
  );
}

const Lost = () => (
  <Notice
    title="این صفحه وجود ندارد"
    text="شاید آدرس عوض شده باشد."
    action={
      <Link className="primary" to="/">
        رفتن به بازار
      </Link>
    }
  />
);
const routes = [
  {
    element: <Shell />,
    children: [
      { path: '/', element: <Home /> },
      { path: '/s/:symbol', element: <SymbolPage /> },
      { path: '*', element: <Lost /> },
    ],
  },
];
const router = import.meta.env.VITE_PREVIEW
  ? createMemoryRouter(routes)
  : createBrowserRouter(routes, { basename: import.meta.env.BASE_URL.replace(/\/$/, '') || '/' });
createRoot(document.getElementById('root') as HTMLElement).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
