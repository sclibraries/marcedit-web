import { BrowserRouter, Link, Route, Routes } from 'react-router-dom';
import AccessGate, { useAccess } from './access/AccessGate';
import SignedIn from './access/SignedIn';
import AdminPage from './admin/AdminPage';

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
  return (
    <BrowserRouter basename={import.meta.env.BASE_URL.replace(/\/$/, '')}>
      <Routes>
        <Route path="/signed-in" element={<SignedIn />} />
        <Route path="*" element={<AccessGate><StudioShell /></AccessGate>} />
      </Routes>
    </BrowserRouter>
  );
}

function StudioShell() {
  const { access } = useAccess();

  return (
    <div className="studio-shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">S</span>
          <span>Smith Metadata Studio</span>
        </div>
        <nav aria-label="Main navigation">
          <Link className="nav-link" to="/">Home</Link>
          {access.role === 'admin' && <Link className="nav-link" to="/admin">Admin</Link>}
        </nav>
        <div className="signed-in" aria-label="Signed-in account">
          <span>Signed in</span>
          <strong>{access.email}</strong>
        </div>
      </aside>
      <main className="main-content">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/admin" element={<AdminPage />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
    </div>
  );
}
