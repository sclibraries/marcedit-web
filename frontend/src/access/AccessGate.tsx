import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type RefObject,
  type ReactNode,
} from 'react';
import { apiGet, type ApiResult } from '../api/client';
import type { SmithMetadataStudioAPIIdentity } from '../api/generated/me';
import {
  accessStateAfterCall,
  accessStateAfterFocus,
  accessStateFromMe,
  type AccessState,
} from './accessState';

type AccessContextValue = {
  access: Extract<AccessState, { kind: 'approved' | 'covered' }>;
  call: <T>(request: () => Promise<ApiResult<T>>) => Promise<ApiResult<T> | null>;
};

const AccessContext = createContext<AccessContextValue | null>(null);

function bumpFocusCheckVersion(version: { current: number }): number {
  version.current += 1;
  return version.current;
}

export function useAccess(): AccessContextValue {
  const context = useContext(AccessContext);
  if (!context) {
    throw new Error('useAccess must be used inside AccessGate');
  }
  return context;
}

function SignInAgain({ buttonRef }: { buttonRef?: RefObject<HTMLButtonElement | null> }) {
  return (
    <button
      ref={buttonRef}
      type="button"
      onClick={() => window.open(import.meta.env.BASE_URL + 'signed-in', '_blank', 'noopener,noreferrer')}
    >
      Sign in again
    </button>
  );
}

function AccessMessage({ children }: { children: ReactNode }) {
  return <main className="access-message">{children}</main>;
}

export default function AccessGate({ children }: { children: ReactNode }) {
  const [access, setAccess] = useState<AccessState>({ kind: 'checking' });
  const accessRef = useRef(access);
  const pageEnded = useRef(false);
  const checkingMe = useRef(false);
  const focusCheckVersion = useRef(0);
  const signInButton = useRef<HTMLButtonElement>(null);

  const replaceAccess = (next: AccessState) => {
    if (next.kind === 'ended') {
      pageEnded.current = true;
    }
    accessRef.current = next;
    setAccess(next);
  };

  const checkInitialAccess = useCallback(async () => {
    if (checkingMe.current) {
      return;
    }
    checkingMe.current = true;
    replaceAccess({ kind: 'checking' });
    try {
      const result = await apiGet<SmithMetadataStudioAPIIdentity>('me');
      if (!pageEnded.current) {
        replaceAccess(accessStateFromMe(result));
      }
    } finally {
      checkingMe.current = false;
    }
  }, []);

  useEffect(() => {
    void checkInitialAccess();
  }, [checkInitialAccess]);

  useEffect(() => {
    async function checkOnFocus() {
      const current = accessRef.current;
      if (current.kind !== 'covered' && current.kind !== 'sign-in-needed') {
        return;
      }

      const versionAtStart = bumpFocusCheckVersion(focusCheckVersion);
      const result = await apiGet<SmithMetadataStudioAPIIdentity>('me');
      if (versionAtStart !== focusCheckVersion.current) {
        return;
      }

      const latest = accessRef.current;
      let next = latest;
      if (latest.kind === 'covered') {
        next = accessStateAfterFocus(latest, result);
      } else if (latest.kind === 'sign-in-needed') {
        next = accessStateFromMe(result);
      }
      if (next !== latest) {
        replaceAccess(next);
      }
    }

    function invalidateOnBlur() {
      bumpFocusCheckVersion(focusCheckVersion);
    }

    function invalidateWhenHidden() {
      if (document.hidden) {
        bumpFocusCheckVersion(focusCheckVersion);
      }
    }

    window.addEventListener('focus', checkOnFocus);
    window.addEventListener('blur', invalidateOnBlur);
    document.addEventListener('visibilitychange', invalidateWhenHidden);
    return () => {
      window.removeEventListener('focus', checkOnFocus);
      window.removeEventListener('blur', invalidateOnBlur);
      document.removeEventListener('visibilitychange', invalidateWhenHidden);
    };
  }, []);

  useEffect(() => {
    if (access.kind === 'covered') {
      signInButton.current?.focus();
    }
  }, [access.kind]);

  const call = useCallback(async <T,>(request: () => Promise<ApiResult<T>>) => {
    if (pageEnded.current) {
      return null;
    }
    const result = await request();
    if (result.kind === 'session-ended') {
      bumpFocusCheckVersion(focusCheckVersion);
    }
    if (pageEnded.current) {
      return null;
    }
    replaceAccess(accessStateAfterCall(accessRef.current, result));
    return pageEnded.current ? null : result;
  }, []);

  function containDialogKeys(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault();
    }
    if (event.key === 'Tab') {
      event.preventDefault();
      signInButton.current?.focus();
    }
  }

  if (access.kind === 'checking') {
    return <AccessMessage><h1>Checking your access</h1></AccessMessage>;
  }
  if (access.kind === 'pending') {
    return <AccessMessage><h1>Your access request is pending.</h1></AccessMessage>;
  }
  if (access.kind === 'revoked') {
    return <AccessMessage><h1>Your access has been revoked.</h1></AccessMessage>;
  }
  if (access.kind === 'sign-in-needed') {
    return (
      <AccessMessage>
        <h1>Sign in to continue</h1>
        <SignInAgain />
      </AccessMessage>
    );
  }
  if (access.kind === 'cannot-check') {
    return (
      <AccessMessage>
        <h1>We couldn't check your access</h1>
        <button type="button" onClick={() => void checkInitialAccess()}>Retry</button>
      </AccessMessage>
    );
  }
  if (access.kind === 'ended') {
    return (
      <AccessMessage>
        <h1>Your access has changed</h1>
        <button type="button" onClick={() => window.location.reload()}>Reload</button>
      </AccessMessage>
    );
  }

  const contextValue: AccessContextValue = {
    access,
    call,
  };

  return (
    <AccessContext.Provider value={contextValue}>
      <div
        className="access-gated-content"
        hidden={access.kind === 'covered'}
        inert={access.kind === 'covered'}
        aria-hidden={access.kind === 'covered' ? true : undefined}
      >
        {children}
      </div>
      {access.kind === 'covered' && (
        <div className="access-cover">
          <div
            className="access-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="access-dialog-title"
            onKeyDown={containDialogKeys}
          >
            <h1 id="access-dialog-title">Your sign-in ended. This change was not saved.</h1>
            <SignInAgain buttonRef={signInButton} />
          </div>
        </div>
      )}
    </AccessContext.Provider>
  );
}
