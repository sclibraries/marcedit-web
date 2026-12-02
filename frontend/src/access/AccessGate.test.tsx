// @vitest-environment jsdom

import { useState } from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { apiChange, apiGet } from '../api/client';
import App from '../App';
import AccessGate, { useAccess } from './AccessGate';

const email = 'cataloger@example.invalid';
const otherEmail = 'other@example.invalid';

function apiResponse(status: number, marker: string | null, body: unknown): Response {
  const headers = new Headers();
  if (marker) {
    headers.set('X-MarcEdit-Api', marker);
  }
  return {
    type: 'basic',
    status,
    headers,
    json: async () => body,
  } as Response;
}

function opaqueRedirect(): Response {
  return { type: 'opaqueredirect', status: 0, headers: new Headers() } as Response;
}

function approved(role: 'admin' | 'cataloger' = 'cataloger', identityEmail = email): Response {
  return apiResponse(200, '1', { email: identityEmail, outcome: 'approved', role });
}

function errorResponse(status: number, code: string): Response {
  return apiResponse(status, '1', { error: { code, message: 'Request refused.' } });
}

function TestPage() {
  const { access, call } = useAccess();
  const [draft, setDraft] = useState('');
  const [savedCount, setSavedCount] = useState(0);
  const [refusal, setRefusal] = useState<string | null>(null);

  async function save() {
    const result = await call(() => apiChange('test-change', { draft }, access.email));
    if (result?.kind === 'saved') {
      setSavedCount((count) => count + 1);
    } else if (result?.kind === 'refused') {
      setRefusal(result.code);
    }
  }

  return (
    <main>
      <p>Signed in as {access.email}</p>
      <p>Role: {access.role}</p>
      <label>
        Draft
        <input value={draft} onChange={(event) => setDraft(event.target.value)} />
      </label>
      <button type="button" onClick={() => void save()}>Save</button>
      <button type="button" onClick={() => void call(() => apiGet('expire'))}>Expire</button>
      <button type="button" onClick={() => void call(() => apiChange('lose-access', {}, access.email))}>
        Lose access
      </button>
      {savedCount > 0 && <p>Saved {savedCount}</p>}
      {refusal && <p>Refused: {refusal}</p>}
    </main>
  );
}

function renderProtected() {
  return render(<AccessGate><TestPage /></AccessGate>);
}

function queueFocusResponse(fetchMock: ReturnType<typeof vi.fn<typeof fetch>>, response: string) {
  if (response === 'unknown') {
    fetchMock.mockRejectedValueOnce(new Error('API unavailable'));
  } else if (response === 'session-ended') {
    fetchMock.mockResolvedValueOnce(opaqueRedirect());
  } else if (response === 'other-email') {
    fetchMock.mockResolvedValueOnce(approved('cataloger', otherEmail));
  } else if (response === 'pending' || response === 'revoked') {
    fetchMock.mockResolvedValueOnce(apiResponse(200, '1', {
      email,
      outcome: response,
      role: null,
    }));
  } else {
    fetchMock.mockResolvedValueOnce(approved());
  }
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
  window.history.replaceState({}, '', '/marcedit-next/');
});

it.each([
  { name: 'approved identity', response: 'approved' },
  { name: 'pending identity', response: 'pending' },
  { name: 'revoked identity', response: 'revoked' },
  { name: 'expired session', response: 'session-ended' },
  { name: 'unknown response', response: 'unknown' },
  { name: 'non-string email', response: 'bad-email' },
  { name: 'unknown outcome', response: 'bad-outcome' },
])('shows the correct first-load screen for $name', async ({ response }) => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  window.history.replaceState({}, '', '/marcedit-next/');
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);

  if (response === 'approved') {
    fetchMock.mockResolvedValueOnce(approved());
  } else if (response === 'pending' || response === 'revoked') {
    fetchMock.mockResolvedValueOnce(apiResponse(200, '1', {
      email,
      outcome: response,
      role: null,
    }));
  } else if (response === 'session-ended') {
    fetchMock.mockResolvedValueOnce(opaqueRedirect());
  } else if (response === 'bad-email') {
    fetchMock.mockResolvedValueOnce(apiResponse(200, '1', { email: 7, outcome: 'approved' }));
  } else if (response === 'bad-outcome') {
    fetchMock.mockResolvedValueOnce(apiResponse(200, '1', { email, outcome: 'unknown' }));
  } else {
    fetchMock.mockRejectedValueOnce(new Error('API unavailable'));
  }

  render(<App />);

  if (response === 'approved') {
    expect(await screen.findByRole('heading', { name: 'Home' })).toBeTruthy();
    expect(screen.getByText(email)).toBeTruthy();
  } else if (response === 'pending' || response === 'revoked') {
    expect(await screen.findByRole('heading', {
      name: response === 'pending' ? 'Your access request is pending.' : 'Your access has been revoked.',
    })).toBeTruthy();
    expect(screen.queryByRole('navigation')).toBeNull();
  } else if (response === 'session-ended') {
    const signIn = await screen.findByRole('button', { name: 'Sign in again' });
    const open = vi.spyOn(window, 'open').mockImplementation(() => null);
    fireEvent.click(signIn);
    expect(open).toHaveBeenCalledWith('/marcedit-next/signed-in', '_blank', 'noopener,noreferrer');
    expect(screen.queryByRole('navigation')).toBeNull();
    fetchMock.mockResolvedValueOnce(approved());
    fireEvent.focus(window);
    expect(await screen.findByRole('heading', { name: 'Home' })).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  } else {
    expect(await screen.findByRole('heading', { name: "We couldn't check your access" })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
    fetchMock.mockResolvedValueOnce(approved());
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText(email)).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  }
});

it('keeps the draft through expiry, returns a late save after uncovering, and waits for another press to send again', async () => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  let resolveFirstSave!: (response: Response) => void;
  const firstSave = new Promise<Response>((resolve) => { resolveFirstSave = resolve; });
  let resolveFocusCheck!: (response: Response) => void;
  const focusCheck = new Promise<Response>((resolve) => { resolveFocusCheck = resolve; });

  fetchMock.mockResolvedValueOnce(approved());
  fetchMock.mockReturnValueOnce(firstSave);
  fetchMock.mockResolvedValueOnce(opaqueRedirect());
  renderProtected();

  const input = await screen.findByLabelText('Draft') as HTMLInputElement;
  fireEvent.change(input, { target: { value: 'typed work' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  fireEvent.click(screen.getByRole('button', { name: 'Expire' }));

  const signIn = await screen.findByRole('button', { name: 'Sign in again' });
  expect(input.value).toBe('typed work');
  const coveredContent = document.querySelector('.access-gated-content');
  expect(coveredContent?.hasAttribute('hidden')).toBe(true);
  expect(coveredContent?.hasAttribute('inert')).toBe(true);
  expect(coveredContent?.getAttribute('aria-hidden')).toBe('true');
  expect(screen.getByRole('dialog').getAttribute('aria-modal')).toBe('true');
  expect(document.activeElement).toBe(signIn);
  fireEvent.keyDown(signIn, { key: 'Escape' });
  expect(screen.getByRole('dialog')).toBeTruthy();
  fireEvent.keyDown(signIn, { key: 'Tab' });
  expect(document.activeElement).toBe(signIn);

  await act(async () => { resolveFirstSave(apiResponse(200, '1', { saved: true })); });
  fetchMock.mockReturnValueOnce(focusCheck);
  fireEvent.focus(window);
  fireEvent.focus(window);
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(4));
  await act(async () => { resolveFocusCheck(approved('admin')); });

  expect(await screen.findByText('Role: admin')).toBeTruthy();
  expect(screen.getByText('Saved 1')).toBeTruthy();
  expect(input.value).toBe('typed work');
  expect(fetchMock.mock.calls.filter(([url]) => String(url).includes('/test-change')).length).toBe(1);

  fetchMock.mockResolvedValueOnce(apiResponse(200, '1', { saved: true }));
  fireEvent.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(
    fetchMock.mock.calls.filter(([url]) => String(url).includes('/test-change')).length,
  ).toBe(2));
  expect(await screen.findByText('Saved 2')).toBeTruthy();
  expect(fetchMock).toHaveBeenCalledTimes(5);
});

it.each([
  { response: 'session-ended', retry: true },
  { response: 'unknown', retry: true },
  { response: 'other-email', retry: false },
  { response: 'pending', retry: false },
  { response: 'revoked', retry: false },
])('handles focus recheck result $response while covered', async ({ response, retry }) => {
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockResolvedValueOnce(approved());
  fetchMock.mockResolvedValueOnce(opaqueRedirect());
  renderProtected();

  await screen.findByLabelText('Draft');
  fireEvent.click(screen.getByRole('button', { name: 'Expire' }));
  await screen.findByRole('dialog');
  queueFocusResponse(fetchMock, response);
  fireEvent.focus(window);

  if (retry) {
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
    expect(screen.getByRole('dialog')).toBeTruthy();
    queueFocusResponse(fetchMock, 'approved');
    fireEvent.focus(window);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(4));
    expect(screen.queryByRole('dialog')).toBeNull();
    const draft = screen.getByRole('textbox', { name: 'Draft' }) as HTMLInputElement;
    fireEvent.change(draft, { target: { value: 'resumed draft' } });
    expect(draft.value).toBe('resumed draft');
  } else {
    expect(await screen.findByRole('button', { name: 'Reload' })).toBeTruthy();
    expect(screen.queryByLabelText('Draft')).toBeNull();
  }
});

it.each([
  { status: 403, code: 'not-approved', ends: true },
  { status: 409, code: 'identity-changed', ends: true },
  { status: 403, code: 'admin-only', ends: false },
])('applies ordinary call refusal $code to access state', async ({ status, code, ends }) => {
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockResolvedValueOnce(approved());
  fetchMock.mockResolvedValueOnce(errorResponse(status, code));
  renderProtected();

  await screen.findByLabelText('Draft');
  fireEvent.click(screen.getByRole('button', { name: 'Save' }));

  if (ends) {
    expect(await screen.findByRole('button', { name: 'Reload' })).toBeTruthy();
    expect(screen.queryByLabelText('Draft')).toBeNull();
  } else {
    expect(await screen.findByText('Refused: admin-only')).toBeTruthy();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByLabelText('Draft')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Reload' })).toBeNull();
  }
});

it('drops an earlier call result after another call ends the page', async () => {
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  let resolveEarlier!: (response: Response) => void;
  const earlierCall = new Promise<Response>((resolve) => { resolveEarlier = resolve; });
  fetchMock.mockResolvedValueOnce(approved());
  fetchMock.mockReturnValueOnce(earlierCall);
  fetchMock.mockResolvedValueOnce(errorResponse(403, 'not-approved'));
  renderProtected();

  await screen.findByLabelText('Draft');
  fireEvent.change(screen.getByLabelText('Draft'), { target: { value: 'private draft' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  fireEvent.click(screen.getByRole('button', { name: 'Lose access' }));
  expect(await screen.findByRole('button', { name: 'Reload' })).toBeTruthy();

  await act(async () => { resolveEarlier(apiResponse(200, '1', { saved: true })); });
  expect(screen.getByRole('button', { name: 'Reload' })).toBeTruthy();
  expect(screen.queryByText(/Saved/)).toBeNull();
});

it('shows one dialog when two calls end the session', async () => {
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockResolvedValueOnce(approved());
  fetchMock.mockResolvedValueOnce(opaqueRedirect());
  fetchMock.mockResolvedValueOnce(opaqueRedirect());
  renderProtected();

  await screen.findByLabelText('Draft');
  fireEvent.click(screen.getByRole('button', { name: 'Expire' }));
  fireEvent.click(screen.getByRole('button', { name: 'Expire' }));
  await screen.findByRole('dialog');
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
  expect(screen.getAllByRole('dialog')).toHaveLength(1);
});
