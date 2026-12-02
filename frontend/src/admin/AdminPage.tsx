import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
} from 'react';
import { apiChange, apiGet, type ApiResult } from '../api/client';
import type { AdminAccess } from '../api/generated/admin-access';
import { useAccess } from '../access/AccessGate';
import {
  actionsForUser,
  domainChange,
  orderedUsers,
  userChange,
  type AdminChange,
  type AdminUser,
  type UserAction,
} from './adminAccess';

type LoadStatus = 'loading' | 'ready' | 'failed' | 'denied';
type RowFocus = { section: 'people' | 'domains'; value: string };
type ConfirmChange = AdminChange & { key: string; prompt: string; focus: RowFocus };

export default function AdminPage() {
  const { access, call } = useAccess();
  const [adminAccess, setAdminAccess] = useState<AdminAccess | null>(null);
  const [loadStatus, setLoadStatus] = useState<LoadStatus>('loading');
  const [loadMessage, setLoadMessage] = useState('');
  const [messages, setMessages] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [domain, setDomain] = useState('');
  const [confirmation, setConfirmation] = useState<ConfirmChange | null>(null);
  const [focusTarget, setFocusTarget] = useState<RowFocus | null>(null);
  const userLabels = useRef(new Map<string, HTMLElement>());
  const domainLabels = useRef(new Map<string, HTMLElement>());
  const peopleHeading = useRef<HTMLHeadingElement>(null);
  const domainsHeading = useRef<HTMLHeadingElement>(null);

  const loadAccess = useCallback(async (): Promise<void> => {
    setLoadStatus('loading');
    setLoadMessage('');
    const result = await call(() => apiGet<AdminAccess>('admin/access'));
    if (result === null || result.kind === 'session-ended') {
      setLoadStatus('failed');
      return;
    }
    if (result.kind === 'saved') {
      setAdminAccess(result.data);
      setLoadStatus('ready');
      return;
    }
    if (result.kind === 'refused' && result.code === 'admin-only') {
      setAdminAccess(null);
      setLoadMessage(result.message);
      setLoadStatus('denied');
      return;
    }
    setLoadStatus('failed');
    setLoadMessage(result.kind === 'refused' ? result.message : "We couldn't load the access list.");
  }, [call]);

  useEffect(() => {
    void loadAccess();
  }, [loadAccess]);

  useLayoutEffect(() => {
    if (!focusTarget || access.kind === 'covered') {
      return;
    }
    const labels = focusTarget.section === 'people' ? userLabels.current : domainLabels.current;
    const label = labels.get(focusTarget.value);
    if (label) {
      label.focus();
    } else if (focusTarget.section === 'people') {
      peopleHeading.current?.focus();
    } else {
      domainsHeading.current?.focus();
    }
    setFocusTarget(null);
  }, [access.kind, adminAccess, focusTarget]);

  async function saveChange(
    change: AdminChange,
    key: string,
    focus: RowFocus | null,
    selfChange = false,
    clearDomain = false,
  ): Promise<void> {
    setBusy(true);
    setMessages((current) => ({ ...current, [key]: '' }));
    try {
      const result: ApiResult<AdminAccess> | null = await call(() =>
        apiChange<AdminAccess>(change.path, change.body, access.email));
      if (result === null || result.kind === 'session-ended') {
        return;
      }
      if (result.kind === 'saved') {
        setAdminAccess(result.data);
        if (focus) {
          setFocusTarget(focus);
        }
        if (clearDomain) {
          setDomain('');
        }
        if (selfChange) {
          window.location.assign(import.meta.env.BASE_URL);
        }
        return;
      }
      if (result.kind === 'refused') {
        setMessages((current) => ({ ...current, [key]: result.message }));
        if (focus) {
          setFocusTarget(focus);
        }
        return;
      }

      setMessages((current) => ({
        ...current,
        [key]: "We couldn't confirm whether this was saved.",
      }));
      if (focus) {
        setFocusTarget(focus);
      }
      await loadAccess();
      if (focus) {
        setFocusTarget(focus);
      }
    } finally {
      setBusy(false);
    }
  }

  function requestUserChange(user: AdminUser, action: UserAction): void {
    const change = userChange(user.email, action);
    const selfChange = user.email.toLowerCase() === access.email.toLowerCase()
      && (action.kind === 'revoke' || (action.kind === 'role' && action.role === 'cataloger'));
    if (selfChange) {
      setConfirmation({
        ...change,
        key: user.email,
        focus: { section: 'people', value: user.email },
        prompt: action.kind === 'revoke'
          ? 'Revoke your own access?'
          : 'Remove your administrator role?',
      });
      return;
    }
    void saveChange(change, user.email, { section: 'people', value: user.email });
  }

  function addDomain(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const normalizedDomain = domain.trim().toLowerCase();
    if (normalizedDomain) {
      void saveChange(domainChange('add', normalizedDomain), normalizedDomain, null, false, true);
    }
  }

  const canChange = loadStatus === 'ready' && !busy && adminAccess !== null;

  return (
    <section className="admin-page" aria-labelledby="admin-title">
      <h1 id="admin-title">Admin</h1>
      {loadStatus === 'loading' && <p role="status">Loading access list…</p>}
      {loadStatus === 'denied' && <p role="alert">{loadMessage}</p>}
      {loadStatus === 'failed' && (
        <div className="admin-load-error" role="alert">
          {loadMessage && <p>{loadMessage}</p>}
          <button type="button" disabled={busy} onClick={() => void loadAccess()}>
            Load again
          </button>
        </div>
      )}
      {adminAccess && (
        <>
          <section className="admin-section" aria-labelledby="admin-people-title">
            <h2 id="admin-people-title" ref={peopleHeading} tabIndex={-1}>People</h2>
            <ul className="admin-list">
              {orderedUsers(adminAccess.users).map((user) => (
                <li className="admin-entry" key={user.email}>
                  <div className="admin-entry-details">
                    <strong
                      ref={(element) => {
                        if (element) {
                          userLabels.current.set(user.email, element);
                        } else {
                          userLabels.current.delete(user.email);
                        }
                      }}
                      tabIndex={-1}
                    >
                      {user.email}
                    </strong>
                    <span>{user.role} · {user.status}</span>
                    {user.from_settings && <span className="admin-source">From settings</span>}
                  </div>
                  <div className="admin-actions">
                    {actionsForUser(user).map((action) => (
                      <button
                        key={`${action.kind}-${action.kind === 'role' ? action.role : ''}`}
                        type="button"
                        disabled={!canChange}
                        onClick={() => requestUserChange(user, action)}
                      >
                        {action.label}
                      </button>
                    ))}
                  </div>
                  {messages[user.email] && (
                    <p className="admin-inline-message" role="alert">{messages[user.email]}</p>
                  )}
                  {confirmation?.key === user.email && (
                    <div className="admin-confirm" role="group" aria-label="Confirm your access change">
                      <p>{confirmation.prompt}</p>
                      <button
                        type="button"
                        onClick={() => {
                          setConfirmation(null);
                          setFocusTarget(confirmation.focus);
                        }}
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          const confirmed = confirmation;
                          setConfirmation(null);
                          void saveChange(confirmed, confirmed.key, confirmed.focus, true);
                        }}
                      >
                        Confirm
                      </button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </section>

          <section className="admin-section" aria-labelledby="admin-domains-title">
            <h2 id="admin-domains-title" ref={domainsHeading} tabIndex={-1}>Domains</h2>
            <ul className="admin-list">
              {adminAccess.domains.map((item) => (
                <li className="admin-entry" key={item.domain}>
                  <div className="admin-entry-details">
                    <strong
                      ref={(element) => {
                        if (element) {
                          domainLabels.current.set(item.domain, element);
                        } else {
                          domainLabels.current.delete(item.domain);
                        }
                      }}
                      tabIndex={-1}
                    >
                      {item.domain}
                    </strong>
                    {item.from_settings && <span className="admin-source">From settings</span>}
                  </div>
                  {!item.from_settings && (
                    <div className="admin-actions">
                      <button
                        type="button"
                        disabled={!canChange}
                        onClick={() => void saveChange(
                          domainChange('remove', item.domain),
                          item.domain,
                          { section: 'domains', value: item.domain },
                        )}
                      >
                        Remove
                      </button>
                    </div>
                  )}
                  {messages[item.domain] && (
                    <p className="admin-inline-message" role="alert">{messages[item.domain]}</p>
                  )}
                </li>
              ))}
            </ul>
            <form className="admin-add-domain" onSubmit={addDomain}>
              <label htmlFor="admin-domain">Add a domain</label>
              <div className="admin-domain-controls">
                <input
                  id="admin-domain"
                  name="domain"
                  value={domain}
                  onChange={(event) => setDomain(event.target.value)}
                />
                <button type="submit" disabled={!canChange || !domain.trim()}>
                  Add
                </button>
              </div>
              {messages[domain.trim().toLowerCase()] && (
                <p className="admin-inline-message" role="alert">
                  {messages[domain.trim().toLowerCase()]}
                </p>
              )}
            </form>
          </section>
        </>
      )}
    </section>
  );
}
