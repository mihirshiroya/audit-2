import { useEffect, useRef, useState } from 'react';
import { toast } from 'react-toastify';
import { API_BASE_URL } from '../api/config';
import type { User } from '../types';

const popupTimeout = 10 * 60 * 1000;

export function useGooglePopup() {
  const [googleLoading, setGoogleLoading] = useState(false);
  const closePopup = useRef<(() => void) | null>(null);

  useEffect(() => () => closePopup.current?.(), []);

  function openGooglePopup(mode: 'sign-in' | 'link', onSuccess: (user: User) => void) {
    if (closePopup.current) return;

    const flow = window.crypto.randomUUID();
    const path = mode === 'link' ? '/auth/google/link' : '/auth/google';
    const channel = new BroadcastChannel(`oauth_channel:${flow}`);
    const popup = window.open(
      `${API_BASE_URL}${path}?flow=${flow}`,
      `Google Login ${flow}`,
      'width=500,height=600',
    );
    if (!popup) {
      channel.close();
      toast.error('Allow pop-ups to continue with Google.');
      return;
    }

    const timeout = window.setTimeout(() => {
      finish();
      toast.error('Google sign-in expired. Please try again.');
    }, popupTimeout);

    closePopup.current = () => {
      window.clearTimeout(timeout);
      channel.close();
      popup.close();
      closePopup.current = null;
    };

    function finish() {
      closePopup.current?.();
      setGoogleLoading(false);
    }

    channel.onmessage = (event) => {
      if (event.data?.type === 'OAUTH_SUCCESS') {
        finish();
        onSuccess(event.data.user);
      } else if (event.data?.type === 'OAUTH_ERROR') {
        finish();
        toast.error(event.data.error || 'Google authentication failed.');
      }
    };
    setGoogleLoading(true);
  }

  return { googleLoading, openGooglePopup };
}
