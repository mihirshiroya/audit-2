import { useEffect, useState } from 'react';
import { API_BASE_URL } from '../api/config';

export default function AuthSuccess() {
  const [message, setMessage] = useState('Completing Google sign-in…');

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const flow = params.get('flow');
    const channel = new BroadcastChannel(flow ? `oauth_channel:${flow}` : 'oauth_channel');
    const controller = new AbortController();

    async function finishSignIn() {
      try {
        const error = params.get('error');
        if (error) throw new Error(error);

        const response = await fetch(`${API_BASE_URL}/auth/profile`, {
          credentials: 'include',
          signal: controller.signal,
        });
        if (!response.ok) throw new Error('Failed to fetch your account.');

        const profile = await response.json();
        if (controller.signal.aborted) return;
        channel.postMessage({ type: 'OAUTH_SUCCESS', user: profile.data.user });
        setMessage('Google sign-in complete.');
      } catch (error) {
        if (controller.signal.aborted) return;
        const failure = error instanceof Error ? error.message : 'Google authentication failed.';
        channel.postMessage({ type: 'OAUTH_ERROR', error: failure });
        setMessage(failure);
      }
      window.close();
    }

    void finishSignIn();
    return () => {
      controller.abort();
      channel.close();
    };
  }, []);

  return <p role="status">{message}</p>;
}
