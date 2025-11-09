import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { googleAuthAPI } from '../services/api';
import { useApp } from '../contexts/AppContext';

const GoogleAuthCallback = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { showNotification } = useApp();
  const [status, setStatus] = useState('processing');

  useEffect(() => {
    const handleCallback = async () => {
      const code = searchParams.get('code');
      const state = searchParams.get('state');
      const error = searchParams.get('error');

      if (error) {
        setStatus('error');
        showNotification(`Authentication failed: ${error}`, 'error');
        setTimeout(() => {
          navigate('/notebooks');
        }, 2000);
        return;
      }

      if (!code) {
        setStatus('error');
        showNotification('No authorization code received', 'error');
        setTimeout(() => {
          navigate('/notebooks');
        }, 2000);
        return;
      }

      try {
        setStatus('processing');
        
        // Get stored state from localStorage for verification
        const storedState = localStorage.getItem('google_oauth_state');
        const stateToVerify = state || storedState;
        
        console.log('Exchanging token with code:', code ? 'present' : 'missing', 'state:', stateToVerify ? 'present' : 'missing');
        
        // Clean up stored state
        if (storedState) {
          localStorage.removeItem('google_oauth_state');
        }
        
        const result = await googleAuthAPI.exchangeToken(code, stateToVerify);
        
        console.log('Token exchange result:', result);
        
        if (result.success) {
          setStatus('success');
          showNotification('Google account connected successfully!', 'success');
          setTimeout(() => {
            navigate('/settings?google_auth=success');
          }, 1500);
        } else {
          setStatus('error');
          const errorMessage = result.error || 'Failed to connect Google account';
          console.error('Token exchange failed:', errorMessage);
          showNotification(errorMessage, 'error');
          setTimeout(() => {
            navigate('/notebooks');
          }, 2000);
        }
      } catch (err) {
        console.error('Auth error:', err);
        const errorMessage = err.message || err.toString() || 'Unknown error';
        setStatus('error');
        showNotification(`Failed to complete authentication: ${errorMessage}`, 'error');
        // Clean up stored state on error
        localStorage.removeItem('google_oauth_state');
        setTimeout(() => {
          navigate('/notebooks');
        }, 2000);
      }
    };

    handleCallback();
  }, [searchParams, navigate, showNotification]);

  return (
    <div className="min-h-screen w-full bg-white flex items-center justify-center">
      <div className="text-center">
        {status === 'processing' && (
          <>
            <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-gray-900 mx-auto mb-4"></div>
            <p className="text-gray-600">Completing authentication...</p>
          </>
        )}
        {status === 'success' && (
          <>
            <div className="text-green-500 text-5xl mb-4">✓</div>
            <p className="text-gray-600">Authentication successful!</p>
            <p className="text-sm text-gray-500 mt-2">Redirecting...</p>
          </>
        )}
        {status === 'error' && (
          <>
            <div className="text-red-500 text-5xl mb-4">✗</div>
            <p className="text-gray-600">Authentication failed</p>
            <p className="text-sm text-gray-500 mt-2">Redirecting...</p>
          </>
        )}
      </div>
    </div>
  );
};

export default GoogleAuthCallback;

