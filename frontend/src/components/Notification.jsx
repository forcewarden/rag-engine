import { useApp } from '../contexts/AppContext';
import { useEffect, useState } from 'react';

const Notification = () => {
  const { notification, hideNotification } = useApp();
  const [isVisible, setIsVisible] = useState(false);
  const [isExiting, setIsExiting] = useState(false);

  useEffect(() => {
    if (notification) {
      setIsVisible(true);
      setIsExiting(false);
    } else {
      setIsExiting(true);
      const timer = setTimeout(() => {
        setIsVisible(false);
      }, 300);
      return () => clearTimeout(timer);
    }
  }, [notification]);

  if (!notification || !isVisible) return null;

  const getNotificationStyles = (type) => {
    switch (type) {
      case 'success':
        return {
          bg: 'bg-white/95 backdrop-blur-md',
          accent: 'bg-emerald-500/10',
          accentBorder: 'border-emerald-500/20',
          titleColor: 'text-emerald-700',
          title: 'Успішно'
        };
      case 'error':
        return {
          bg: 'bg-white/95 backdrop-blur-md',
          accent: 'bg-red-500/10',
          accentBorder: 'border-red-500/20',
          titleColor: 'text-red-700',
          title: 'Помилка'
        };
      case 'info':
        return {
          bg: 'bg-white/95 backdrop-blur-md',
          accent: 'bg-blue-500/10',
          accentBorder: 'border-blue-500/20',
          titleColor: 'text-blue-700',
          title: 'Інформація'
        };
      default:
        return {
          bg: 'bg-white/95 backdrop-blur-md',
          accent: 'bg-gray-500/10',
          accentBorder: 'border-gray-500/20',
          titleColor: 'text-gray-700',
          title: 'Повідомлення'
        };
    }
  };

  const styles = getNotificationStyles(notification.type || 'success');

  return (
    <div
      className={`fixed top-6 right-6 z-50 max-w-md transform transition-all duration-300 ease-out ${
        isExiting
          ? 'translate-x-full opacity-0 scale-95'
          : 'translate-x-0 opacity-100 scale-100 animate-slideInRight'
      }`}
    >
      <div className={`${styles.bg} ${styles.accentBorder} rounded-2xl shadow-2xl border overflow-hidden`}
           style={{
             boxShadow: '0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04)'
           }}>
        <div className="relative">
          <div className={`absolute left-0 top-0 bottom-0 w-1 ${styles.accent}`}></div>
          <div className="pl-5 pr-4 py-4">
            <div className="flex items-start justify-between gap-4">
              <div className="flex-1 min-w-0">
                <div className={`inline-block px-2.5 py-1 rounded-md ${styles.accent} mb-2`}>
                  <span className={`text-xs font-medium ${styles.titleColor}`}>
                    {styles.title}
                  </span>
                </div>
                <p className="text-sm text-gray-900 leading-relaxed font-normal">
                  {notification.message}
                </p>
              </div>
              <button
                onClick={hideNotification}
                className="flex-shrink-0 text-gray-400 hover:text-gray-600 transition-all duration-200 p-1.5 rounded-lg hover:bg-gray-100/80 -mt-0.5 -mr-1"
                aria-label="Close notification"
              >
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default Notification;

