import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../contexts/AppContext';

const SettingsModal = ({ isOpen, onClose, notebook, onUpdate }) => {
  const { showNotification } = useApp();
  const navigate = useNavigate();
  
  // Basic info
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  
  // RAG settings
  const [topK, setTopK] = useState(10);
  const [temperature, setTemperature] = useState(0.4);
  const [enableReranking, setEnableReranking] = useState(true);
  const [customSystemPrompt, setCustomSystemPrompt] = useState('');
  const [useCustomPrompt, setUseCustomPrompt] = useState(false);
  
  const [isSaving, setIsSaving] = useState(false);
  
  // Tab management
  const [activeTab, setActiveTab] = useState('general'); // 'general' or 'api'

  // Load notebook data when modal opens
  useEffect(() => {
    if (isOpen && notebook) {
      setName(notebook.name || '');
      setDescription(notebook.description || '');
      
      // Load settings from notebook
      let settings = {};
      if (notebook.settings) {
        try {
          settings = typeof notebook.settings === 'string' 
            ? JSON.parse(notebook.settings) 
            : notebook.settings;
        } catch (e) {
          console.error('Error parsing settings:', e);
        }
      }
      
      setTopK(settings.top_k ?? 10);
      setTemperature(settings.temperature ?? 0.4);
      setEnableReranking(settings.enable_reranking ?? true);
      setCustomSystemPrompt(settings.custom_system_prompt || '');
      setUseCustomPrompt(settings.use_custom_prompt ?? false);
    }
  }, [isOpen, notebook]);
  
  const copyToClipboard = (text) => {
    navigator.clipboard.writeText(text).then(() => {
      showNotification('Скопійовано в буфер обміну', 'success');
    }).catch(() => {
      showNotification('Не вдалося скопіювати', 'error');
    });
  };
  
  const handleGoToApiKeys = () => {
    onClose();
    navigate('/settings');
  };

  const handleClose = () => {
    if (!isSaving) {
      onClose();
    }
  };

  const handleSave = async (e) => {
    e.preventDefault();
    
    if (!name.trim()) {
      showNotification('Назва блокноту не може бути порожньою', 'error');
      return;
    }

    setIsSaving(true);
    
    try {
      const settings = {
        top_k: topK,
        temperature: temperature,
        enable_reranking: enableReranking,
        custom_system_prompt: useCustomPrompt ? customSystemPrompt : null,
        use_custom_prompt: useCustomPrompt,
      };

      const updateData = {
        name: name.trim(),
        description: description.trim() || null,
        settings: settings,
      };

      await onUpdate(updateData);
      showNotification('Налаштування збережено успішно', 'success');
      onClose();
    } catch (error) {
      showNotification(`Помилка збереження: ${error.message}`, 'error');
    } finally {
      setIsSaving(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div 
      className="fixed inset-0 bg-gray-900/20 z-50 flex items-center justify-center p-4"
      onClick={handleClose}
    >
      <div 
        className="bg-white rounded-lg shadow-xl max-w-3xl w-full max-h-[90vh] overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between p-6 border-b border-gray-200">
          <h2 className="text-xl font-normal text-gray-900">Налаштування блокноту</h2>
          <button 
            className="text-gray-400 hover:text-gray-600 transition-colors cursor-pointer disabled:cursor-not-allowed"
            onClick={handleClose}
            disabled={isSaving}
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Tabs */}
        <div className="border-b border-gray-200 px-6">
          <div className="flex gap-6">
            <button
              type="button"
              onClick={() => setActiveTab('general')}
              className={`px-4 py-3 text-sm font-medium border-b-2 transition-colors cursor-pointer ${
                activeTab === 'general'
                  ? 'border-gray-900 text-gray-900'
                  : 'border-transparent text-gray-500 hover:text-gray-700'
              }`}
            >
              Основні налаштування
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('api')}
              className={`px-4 py-3 text-sm font-medium border-b-2 transition-colors cursor-pointer ${
                activeTab === 'api'
                  ? 'border-gray-900 text-gray-900'
                  : 'border-transparent text-gray-500 hover:text-gray-700'
              }`}
            >
              API
            </button>
          </div>
        </div>

        <form onSubmit={handleSave} className="p-6">
          {activeTab === 'general' && (
          <div className="space-y-8">
            {/* Basic Information */}
            <div>
              <h3 className="text-lg font-normal text-gray-900 mb-4">Основна інформація</h3>
              <div className="space-y-4">
                <div>
                  <label htmlFor="notebook-name" className="block text-sm font-normal text-gray-900 mb-2">
                    Назва <span className="text-gray-500">*</span>
                  </label>
                  <input
                    type="text"
                    id="notebook-name"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    required
                    disabled={isSaving}
                    className="w-full px-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:border-gray-400 disabled:bg-gray-50 text-sm"
                  />
                </div>
                
                <div>
                  <label htmlFor="notebook-description" className="block text-sm font-normal text-gray-900 mb-2">
                    Опис
                  </label>
                  <textarea
                    id="notebook-description"
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    rows="3"
                    disabled={isSaving}
                    placeholder="Опис блокноту..."
                    className="w-full px-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:border-gray-400 disabled:bg-gray-50 text-sm"
                  />
                </div>
              </div>
            </div>

            {/* RAG Query Settings */}
            <div>
              <h3 className="text-lg font-normal text-gray-900 mb-4">Налаштування пошуку</h3>
              <div className="space-y-4">
                <div>
                  <label htmlFor="top-k" className="block text-sm font-normal text-gray-900 mb-2">
                    Кількість документів для пошуку (top_k)
                  </label>
                  <input
                    type="number"
                    id="top-k"
                    min="1"
                    max="50"
                    value={topK}
                    onChange={(e) => setTopK(parseInt(e.target.value) || 10)}
                    disabled={isSaving}
                    className="w-full px-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:border-gray-400 disabled:bg-gray-50 text-sm"
                  />
                  <p className="mt-1 text-xs text-gray-500">
                    Скільки документів використовувати для формування відповіді (1-50)
                  </p>
                </div>

                <div>
                  <label htmlFor="temperature" className="block text-sm font-normal text-gray-900 mb-2">
                    Температура (Temperature)
                  </label>
                  <input
                    type="number"
                    id="temperature"
                    min="0"
                    max="2"
                    step="0.1"
                    value={temperature}
                    onChange={(e) => setTemperature(parseFloat(e.target.value) || 0.4)}
                    disabled={isSaving}
                    className="w-full px-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:border-gray-400 disabled:bg-gray-50 text-sm"
                  />
                  <p className="mt-1 text-xs text-gray-500">
                    Контролює випадковість відповідей (0 = детерміновано, 2 = дуже креативно)
                  </p>
                </div>

                <div className="flex items-center gap-3">
                  <input
                    type="checkbox"
                    id="enable-reranking"
                    checked={enableReranking}
                    onChange={(e) => setEnableReranking(e.target.checked)}
                    disabled={isSaving}
                    className="w-4 h-4 text-gray-900 border-gray-300 rounded focus:ring-gray-500"
                  />
                  <label htmlFor="enable-reranking" className="text-sm font-normal text-gray-900 cursor-pointer">
                    Увімкнути переранжування результатів
                  </label>
                </div>
                <p className="text-xs text-gray-500 ml-7">
                  Переранжування покращує релевантність знайдених документів
                </p>
              </div>
            </div>

            {/* System Prompt */}
            <div>
              <h3 className="text-lg font-normal text-gray-900 mb-4">Системний промпт</h3>
              <div className="space-y-4">
                <div className="flex items-center gap-3">
                  <input
                    type="checkbox"
                    id="use-custom-prompt"
                    checked={useCustomPrompt}
                    onChange={(e) => setUseCustomPrompt(e.target.checked)}
                    disabled={isSaving}
                    className="w-4 h-4 text-gray-900 border-gray-300 rounded focus:ring-gray-500"
                  />
                  <label htmlFor="use-custom-prompt" className="text-sm font-normal text-gray-900 cursor-pointer">
                    Використовувати власний системний промпт
                  </label>
                </div>

                {useCustomPrompt && (
                  <div>
                    <label htmlFor="custom-prompt" className="block text-sm font-normal text-gray-900 mb-2">
                      Власний системний промпт
                    </label>
                    <textarea
                      id="custom-prompt"
                      value={customSystemPrompt}
                      onChange={(e) => setCustomSystemPrompt(e.target.value)}
                      rows="8"
                      disabled={isSaving}
                      placeholder="Введіть системний промпт, який буде використовуватися для формування відповідей..."
                      className="w-full px-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:border-gray-400 disabled:bg-gray-50 text-sm font-mono"
                    />
                    <p className="mt-1 text-xs text-gray-500">
                      Системний промпт визначає поведінку AI при формуванні відповідей на основі знайдених документів
                    </p>
                  </div>
                )}
              </div>
            </div>
          </div>
          )}

          {activeTab === 'api' && (
          <div className="space-y-6">
            {/* Notebook UUID Display */}
            {notebook?.uuid && (
              <div className="p-4 bg-gray-50 border border-gray-200 rounded-lg">
                <div className="flex items-center justify-between">
                  <div className="flex-1">
                    <label className="block text-sm font-medium text-gray-900 mb-2">
                      Ідентифікатор блокноту (UUID)
                    </label>
                    <p className="text-xs text-gray-600 mb-3">
                      Використовуйте цей UUID для доступу до блокноту через API
                    </p>
                    <div className="flex items-center gap-2">
                      <code className="flex-1 px-3 py-2 bg-white border border-gray-300 rounded text-sm font-mono text-gray-900 break-all">
                        {notebook.uuid}
                      </code>
                      <button
                        type="button"
                        onClick={() => copyToClipboard(notebook.uuid)}
                        className="px-3 py-2 text-sm font-medium text-gray-700 bg-white border border-gray-300 rounded hover:bg-gray-50 transition-colors cursor-pointer"
                        title="Копіювати UUID"
                      >
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                        </svg>
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* API Keys Section */}
            <div>
              <h3 className="text-lg font-normal text-gray-900 mb-2">API ключі</h3>
              <p className="text-sm text-gray-600 mb-6">
                Для створення та управління API ключами перейдіть до налаштувань користувача.
              </p>
              
              <div className="mb-6 p-4 border border-gray-200 rounded-lg bg-gray-50">
                <div className="flex items-center justify-between">
                  <div className="flex-1">
                    <p className="text-sm font-medium text-gray-900 mb-1">
                      Керування API ключами
                    </p>
                    <p className="text-xs text-gray-600">
                      Створюйте та видаляйте API ключі для доступу до всіх ваших блокнотів через API
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={handleGoToApiKeys}
                    className="px-4 py-2 text-sm font-medium text-white bg-gray-900 rounded-lg hover:bg-gray-800 transition-colors cursor-pointer flex items-center gap-2"
                  >
                    Перейти до налаштувань
                    <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                    </svg>
                  </button>
                </div>
              </div>
              
              {/* API Usage Example */}
              {notebook?.uuid && (() => {
                // Get backend URL from environment or use relative path
                // VITE_API_BASE_URL should be the full backend base URL (e.g., https://api.example.com)
                // For API examples, we need to append /api to the base URL
                const backendUrl = import.meta.env.VITE_API_BASE_URL || '';
                // If backendUrl is set, append /api; otherwise use relative /api
                const apiBase = backendUrl ? `${backendUrl}/api` : '/api';
                
                return (
                <div className="mt-8 space-y-6">
                  <div className="p-4 bg-gray-50 border border-gray-200 rounded-lg">
                    <h4 className="text-sm font-medium text-gray-900 mb-3">Приклад використання API</h4>
                    {!backendUrl && (
                      <div className="mb-3 p-2 bg-yellow-50 border border-yellow-200 rounded text-xs text-yellow-800">
                        <strong>Примітка:</strong> Замініть <code className="bg-yellow-100 px-1 py-0.5 rounded font-mono">/api</code> на повний URL вашого бекенд сервера (наприклад: <code className="bg-yellow-100 px-1 py-0.5 rounded font-mono">https://api.example.com</code>)
                      </div>
                    )}
                    <div className="space-y-3">
                      <div>
                        <p className="text-xs text-gray-600 mb-2">З X-API-Key header:</p>
                        <pre className="text-xs bg-white p-3 rounded border border-gray-200 overflow-x-auto">
{`curl -X POST ${apiBase}/notebooks/${notebook.uuid}/chat \\
  -H "Content-Type: application/json" \\
  -H "X-API-Key: ваш_api_ключ" \\
  -d '{
    "query": "Ваше питання",
    "history": []
  }'`}
                        </pre>
                      </div>
                      <div>
                        <p className="text-xs text-gray-600 mb-2">Або з Authorization header:</p>
                        <pre className="text-xs bg-white p-3 rounded border border-gray-200 overflow-x-auto">
{`curl -X POST ${apiBase}/notebooks/${notebook.uuid}/chat \\
  -H "Content-Type: application/json" \\
  -H "Authorization: Bearer ваш_api_ключ" \\
  -d '{
    "query": "Ваше питання",
    "history": []
  }'`}
                        </pre>
                      </div>
                    </div>
                  </div>

                  {/* History Structure Examples */}
                  <div className="p-4 bg-gray-50 border border-gray-200 rounded-lg">
                    <h4 className="text-sm font-medium text-gray-900 mb-3">Структура повідомлень у history</h4>
                    <p className="text-xs text-gray-600 mb-3">
                      Параметр <code className="bg-gray-200 px-1 py-0.5 rounded text-xs font-mono">history</code> містить масив повідомлень для підтримки контексту розмови. Кожне повідомлення має наступну структуру:
                    </p>
                    
                    <div className="space-y-4">
                      <div>
                        <p className="text-xs font-medium text-gray-900 mb-2">Формат повідомлення:</p>
                        <pre className="text-xs bg-white p-3 rounded border border-gray-200 overflow-x-auto">
{`{
  "role": "user" | "assistant",
  "content": "Текст повідомлення"
}`}
                        </pre>
                      </div>

                      <div>
                        <p className="text-xs font-medium text-gray-900 mb-2">Приклад з історією розмови:</p>
                        <pre className="text-xs bg-white p-3 rounded border border-gray-200 overflow-x-auto">
{`{
  "query": "Що це означає?",
  "history": [
    {
      "role": "user",
      "content": "Що таке RAG?"
    },
    {
      "role": "assistant",
      "content": "RAG (Retrieval-Augmented Generation) - це техніка..."
    },
    {
      "role": "user",
      "content": "Як це працює?"
    },
    {
      "role": "assistant",
      "content": "RAG працює в два етапи..."
    }
  ]
}`}
                        </pre>
                      </div>

                      <div>
                        <p className="text-xs font-medium text-gray-900 mb-2">Приклад з Python (requests):</p>
                        <pre className="text-xs bg-white p-3 rounded border border-gray-200 overflow-x-auto">
{`import requests

url = "${apiBase}/notebooks/${notebook.uuid}/chat"
headers = {
    "Content-Type": "application/json",
    "X-API-Key": "ваш_api_ключ"
}
data = {
    "query": "Продовж розмову",
    "history": [
        {"role": "user", "content": "Привіт!"},
        {"role": "assistant", "content": "Привіт! Чим можу допомогти?"}
    ]
}

response = requests.post(url, json=data, headers=headers)
print(response.json())`}
                        </pre>
                      </div>

                      <div>
                        <p className="text-xs font-medium text-gray-900 mb-2">Приклад з JavaScript (fetch):</p>
                        <pre className="text-xs bg-white p-3 rounded border border-gray-200 overflow-x-auto">
{`const response = await fetch(
  "${apiBase}/notebooks/${notebook.uuid}/chat",
  {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": "ваш_api_ключ"
    },
    body: JSON.stringify({
      query: "Продовж розмову",
      history: [
        { role: "user", content: "Привіт!" },
        { role: "assistant", content: "Привіт! Чим можу допомогти?" }
      ]
    })
  }
);

const data = await response.json();
console.log(data);`}
                        </pre>
                      </div>

                      <div className="mt-4 p-3 bg-blue-50 border border-blue-200 rounded">
                        <p className="text-xs font-medium text-blue-900 mb-1">📝 Важливо:</p>
                        <ul className="text-xs text-blue-800 space-y-1 list-disc list-inside">
                          <li>Роль може бути тільки <code className="bg-blue-100 px-1 py-0.5 rounded font-mono">"user"</code> або <code className="bg-blue-100 px-1 py-0.5 rounded font-mono">"assistant"</code></li>
                          <li>Повідомлення мають чергуватися: user → assistant → user → assistant</li>
                          <li>Поле <code className="bg-blue-100 px-1 py-0.5 rounded font-mono">content</code> обов'язкове і не може бути порожнім</li>
                          <li>Для першого запиту можна передати порожній масив <code className="bg-blue-100 px-1 py-0.5 rounded font-mono">history: []</code></li>
                        </ul>
                      </div>
                    </div>
                  </div>
                </div>
                );
              })()}
            </div>
          </div>
          )}

          {/* Actions */}
          {activeTab === 'general' && (
            <div className="flex items-center justify-end gap-3 mt-8 pt-6 border-t border-gray-200">
              <button
                type="button"
                onClick={handleClose}
                disabled={isSaving}
                className="px-4 py-2 text-sm font-normal text-gray-700 border border-gray-200 rounded-lg hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer transition-colors"
              >
                Скасувати
              </button>
              <button
                type="submit"
                disabled={isSaving}
                className="px-6 py-2 text-sm font-normal text-white bg-gray-900 rounded-lg hover:bg-gray-800 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer transition-colors flex items-center gap-2"
              >
                {isSaving && (
                  <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin"></div>
                )}
                Зберегти
              </button>
            </div>
          )}
          {activeTab === 'api' && (
            <div className="flex items-center justify-end gap-3 mt-8 pt-6 border-t border-gray-200">
              <button
                type="button"
                onClick={handleClose}
                className="px-4 py-2 text-sm font-normal text-gray-700 border border-gray-200 rounded-lg hover:bg-gray-50 transition-colors cursor-pointer"
              >
                Закрити
              </button>
            </div>
          )}
        </form>
      </div>
    </div>
  );
};

export default SettingsModal;

