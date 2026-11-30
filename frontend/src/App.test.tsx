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

it('shows only an API-verified identity and keeps Home navigation available', async () => {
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
  expect(screen.getByRole('link', { name: 'Home' })).toBeTruthy();
  expect(within(screen.getByRole('main')).getByRole('heading', { name: 'Home' })).toBeTruthy();
  expect(screen.queryByText(email)).toBeNull();

  cleanup();
  fetchMock.mockResolvedValueOnce(apiResponse(403, '1', { email }));
  render(<App />);
  await act(async () => { await Promise.resolve(); });
  expect(screen.queryByText(email)).toBeNull();
  expect(within(screen.getByRole('main')).getByRole('heading', { name: 'Home' })).toBeTruthy();

  cleanup();
  fetchMock.mockRejectedValueOnce(new Error('API unavailable'));
  render(<App />);
  await act(async () => { await Promise.resolve(); });
  expect(screen.getByRole('link', { name: 'Home' })).toBeTruthy();
  expect(within(screen.getByRole('main')).getByRole('heading', { name: 'Home' })).toBeTruthy();
  expect(screen.queryByText(email)).toBeNull();

  cleanup();
  window.history.replaceState({}, '', '/marcedit-next/unknown');
  fetchMock.mockRejectedValueOnce(new Error('API unavailable'));
  render(<App />);
  await act(async () => { await Promise.resolve(); });
  expect(screen.getByRole('heading', { name: 'Page not found' })).toBeTruthy();
  expect(screen.getByRole('link', { name: 'Home' })).toBeTruthy();

  cleanup();
  window.history.replaceState({}, '', '/marcedit-next');
  fetchMock.mockRejectedValueOnce(new Error('API unavailable'));
  render(<App />);
  await act(async () => { await Promise.resolve(); });
  expect(within(screen.getByRole('main')).getByRole('heading', { name: 'Home' })).toBeTruthy();
});
