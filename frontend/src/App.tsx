import { useEffect, useState } from 'react';
import { BrowserRouter, Link, Route, Routes } from 'react-router-dom';

type IdentityResponse = {
  email?: unknown;
};

function Home() {
  return (
    <section aria-labelledby="page-title">
      <h1 id="page-title">Home</h1>
      <p>Manage your MARC metadata work in Smith Metadata Studio.</p>
    </section>
  );
}

function NotFound() {
  return (
    <section aria-labelledby="page-title">
      <h1 id="page-title">Page not found</h1>
      <Link to="/">Return to Home</Link>
    </section>
  );
}

export default function App() {
  const [email, setEmail] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function loadIdentity() {
      try {
        const response = await fetch(import.meta.env.BASE_URL + 'api/v1/me', {
          redirect: 'manual',
          cache: 'no-store',
          credentials: 'same-origin',
        });
        if (response.status !== 200 || response.headers.get('X-MarcEdit-Api') !== '1') {
          return;
        }

        const body = (await response.json()) as IdentityResponse;
        if (active && typeof body?.email === 'string') {
          setEmail(body.email);
        }
      } catch {
        // The shell remains useful if the API is unavailable or returns invalid JSON.
      }
    }

    void loadIdentity();
    return () => {
      active = false;
    };
  }, []);

  return (
    <BrowserRouter basename={import.meta.env.BASE_URL.replace(/\/$/, '')}>
      <div className="studio-shell">
        <aside className="sidebar">
          <div className="brand">
            <span className="brand-mark" aria-hidden="true">S</span>
            <span>Smith Metadata Studio</span>
          </div>
          <nav aria-label="Main navigation">
            <Link className="nav-link" to="/">Home</Link>
          </nav>
          {email && (
            <div className="signed-in" aria-label="Signed-in account">
              <span>Signed in</span>
              <strong>{email}</strong>
            </div>
          )}
        </aside>
        <main className="main-content">
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}
