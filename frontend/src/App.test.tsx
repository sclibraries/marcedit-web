// @vitest-environment jsdom

import { act, cleanup, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import App from './App';

const email = 'cataloger@example.invalid';

function apiResponse(status: number, marker: string | null, body: unknown): Response {
  return {
    status,
    headers: {
      get: (name: string) => name.toLowerCase() === 'x-marcedit-api' ? marker : null,
    },
    json: async () => body,
  } as Response;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  window.history.replaceState({}, '', '/marcedit-next/');
});

it('opens the shell only after /me confirms access', async () => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  window.history.replaceState({}, '', '/marcedit-next/');
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);

  fetchMock.mockResolvedValueOnce(apiResponse(200, '1', {
    email,
    outcome: 'approved',
    role: 'cataloger',
  }));
  render(<App />);

  expect(await screen.findByText(email)).toBeTruthy();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(fetchMock).toHaveBeenCalledWith('/marcedit-next/api/v1/me', {
    redirect: 'manual',
    cache: 'no-store',
    credentials: 'same-origin',
  });
  expect(within(screen.getByRole('navigation')).getAllByRole('link').map((link) => link.textContent))
    .toEqual(['Home']);

  cleanup();
  fetchMock.mockResolvedValueOnce(apiResponse(200, null, { email }));
  render(<App />);
  await act(async () => { await Promise.resolve(); });
  expect(screen.getByRole('heading', { name: 'Sign in to continue' })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Sign in again' })).toBeTruthy();
  expect(screen.queryByRole('link', { name: 'Home' })).toBeNull();
  expect(screen.queryByText(email)).toBeNull();

  cleanup();
  fetchMock.mockResolvedValueOnce(apiResponse(403, '1', {
    error: { code: 'not-approved', message: 'Your access is not approved.' },
  }));
  render(<App />);
  await act(async () => { await Promise.resolve(); });
  expect(screen.getByRole('heading', { name: "We couldn't check your access" })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
  expect(screen.queryByText(email)).toBeNull();
  expect(screen.queryByRole('link', { name: 'Home' })).toBeNull();

  cleanup();
  fetchMock.mockRejectedValueOnce(new Error('API unavailable'));
  render(<App />);
  await act(async () => { await Promise.resolve(); });
  expect(screen.getByRole('heading', { name: "We couldn't check your access" })).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
  expect(screen.queryByRole('link', { name: 'Home' })).toBeNull();
  expect(screen.queryByText(email)).toBeNull();

  cleanup();
  window.history.replaceState({}, '', '/marcedit-next/unknown');
  fetchMock.mockResolvedValueOnce(apiResponse(200, '1', {
    email,
    outcome: 'approved',
    role: 'cataloger',
  }));
  render(<App />);
  expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeTruthy();
  expect(screen.getByRole('link', { name: 'Return to Home' })).toBeTruthy();

  cleanup();
  window.history.replaceState({}, '', '/marcedit-next');
  fetchMock.mockResolvedValueOnce(apiResponse(200, '1', {
    email,
    outcome: 'approved',
    role: 'cataloger',
  }));
  render(<App />);
  expect(await screen.findByRole('heading', { name: 'Home' })).toBeTruthy();
  expect(within(screen.getByRole('main')).getByRole('heading', { name: 'Home' })).toBeTruthy();
});

it('renders the signed-in landing page without the access gate or shell', () => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  window.history.replaceState({}, '', '/marcedit-next/signed-in');
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);

  render(<App />);

  expect(screen.getByRole('heading', { name: "You're signed in. You can close this tab." })).toBeTruthy();
  expect(screen.queryByRole('navigation')).toBeNull();
  expect(fetchMock).not.toHaveBeenCalled();
});
