# AI Prototype - RAG Chat Application

Веб-приложение для работы с Google Vertex AI RAG (Retrieval-Augmented Generation) корпусами. Позволяет создавать RAG корпуса, загружать документы из различных источников (URL, Google Drive, ClickUp) и общаться с ними через чат-интерфейс.

## Содержание

- [Требования](#требования)
- [Настройка Python Backend](#настройка-python-backend)
- [Настройка Frontend](#настройка-frontend)
- [Настройка Google Cloud](#настройка-google-cloud)
- [Настройка переменных окружения](#настройка-переменных-окружения)
- [Запуск приложения](#запуск-приложения)
- [Структура проекта](#структура-проекта)

## Требования

- Python 3.8 или выше
- Node.js 22 или выше и npm
- Аккаунт Google Cloud Platform с включенными необходимыми API
- Google Cloud SDK (gcloud CLI) установлен и настроен

## Настройка Python Backend

### 1. Создание виртуального окружения

Рекомендуется использовать виртуальное окружение для изоляции зависимостей проекта:

```bash
# Создание виртуального окружения
python3 -m venv venv

# Активация виртуального окружения
# На macOS/Linux:
source venv/bin/activate

# На Windows:
# venv\Scripts\activate
```

### 2. Установка зависимостей

После активации виртуального окружения установите необходимые пакеты:

```bash
pip install -r requirements.txt
```

Это установит следующие основные зависимости:
- `google-cloud-aiplatform` - для работы с Vertex AI
- `vertexai` - SDK для Vertex AI
- `Flask` - веб-фреймворк для backend
- `google-cloud-storage` - для работы с Google Cloud Storage
- `google-api-python-client` - для работы с Google APIs (Drive, Docs)
- `google-auth-oauthlib` - для OAuth аутентификации
- И другие зависимости (см. `requirements.txt`)

### 3. Проверка установки

Убедитесь, что все пакеты установлены корректно:

```bash
pip list
```

## Настройка Frontend

### 1. Переход в директорию frontend

```bash
cd frontend
```

### 2. Установка зависимостей

```bash
npm install
```

Это установит все необходимые зависимости, включая:
- React 19
- React Router DOM
- Vite (сборщик)
- Tailwind CSS
- И другие зависимости (см. `frontend/package.json`)

### 3. Возврат в корневую директорию

```bash
cd ..
```

## Настройка Google Cloud

### 1. Установка Google Cloud SDK

Если gcloud CLI еще не установлен:

**macOS:**
```bash
# Используя Homebrew
brew install --cask google-cloud-sdk

# Или скачайте установщик с официального сайта
# https://cloud.google.com/sdk/docs/install
```

**Linux:**
```bash
# Скачайте и установите согласно официальной документации
# https://cloud.google.com/sdk/docs/install
```

**Windows:**
Скачайте установщик с [официального сайта](https://cloud.google.com/sdk/docs/install)

### 2. Инициализация gcloud

```bash
gcloud init
```

Это запустит интерактивный процесс:
- Выбор или создание проекта
- Выбор региона
- Настройка учетных данных

### 3. Аутентификация

```bash
# Вход в аккаунт Google Cloud
gcloud auth login

# Настройка Application Default Credentials (ADC)
gcloud auth application-default login
```

### 4. Создание проекта (если необходимо)

```bash
# Создание нового проекта
gcloud projects create YOUR_PROJECT_ID --name="Your Project Name"

# Установка проекта по умолчанию
gcloud config set project YOUR_PROJECT_ID
```

### 5. Включение необходимых API

Включите следующие API в вашем проекте Google Cloud:

```bash
# Vertex AI API (обязательно)
gcloud services enable aiplatform.googleapis.com

# Cloud Storage API (обязательно)
gcloud services enable storage.googleapis.com

# Google Drive API (для работы с Google Drive/Docs)
gcloud services enable drive.googleapis.com

# Google Docs API (для работы с Google Docs)
gcloud services enable docs.googleapis.com
```

Или через [Google Cloud Console](https://console.cloud.google.com/apis/library):
- Vertex AI API
- Cloud Storage API
- Google Drive API
- Google Docs API

### 6. Настройка сервисного аккаунта (опционально, для production)

Для production окружения рекомендуется использовать сервисный аккаунт:

```bash
# Создание сервисного аккаунта
gcloud iam service-accounts create rag-service-account \
    --display-name="RAG Service Account"

# Получение email сервисного аккаунта
SERVICE_ACCOUNT_EMAIL="rag-service-account@YOUR_PROJECT_ID.iam.gserviceaccount.com"

# Назначение необходимых ролей
gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
    --member="serviceAccount:${SERVICE_ACCOUNT_EMAIL}" \
    --role="roles/aiplatform.user"

gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
    --member="serviceAccount:${SERVICE_ACCOUNT_EMAIL}" \
    --role="roles/storage.admin"

gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
    --member="serviceAccount:${SERVICE_ACCOUNT_EMAIL}" \
    --role="roles/storage.objectAdmin"

# Создание ключа для сервисного аккаунта
gcloud iam service-accounts keys create credentials.json \
    --iam-account=${SERVICE_ACCOUNT_EMAIL}

# Установка переменной окружения для использования ключа
export GOOGLE_APPLICATION_CREDENTIALS="credentials.json"
```

### 7. Требуемые права (IAM роли)

Для работы приложения требуются следующие права:

**Для пользователя/сервисного аккаунта:**

1. **Vertex AI User** (`roles/aiplatform.user`)
   - Создание и управление RAG корпусами
   - Запросы к моделям Vertex AI
   - Работа с векторными базами данных

2. **Storage Admin** (`roles/storage.admin`) или **Storage Object Admin** (`roles/storage.objectAdmin`)
   - Создание и управление Cloud Storage buckets
   - Загрузка и удаление объектов в buckets
   - Управление правами доступа к объектам

3. **Storage Object Viewer** (`roles/storage.objectViewer`) - опционально
   - Просмотр объектов в buckets

**Минимальный набор ролей для работы:**
```bash
# Для вашего аккаунта или сервисного аккаунта
gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
    --member="user:YOUR_EMAIL@example.com" \
    --role="roles/aiplatform.user"

gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
    --member="user:YOUR_EMAIL@example.com" \
    --role="roles/storage.admin"
```

### 8. Получение API ключа

Для работы с Vertex AI нужен API ключ:

1. Перейдите в [Google Cloud Console](https://console.cloud.google.com/)
2. Выберите ваш проект
3. Перейдите в **APIs & Services** → **Credentials**
4. Нажмите **Create Credentials** → **API Key**
5. Скопируйте созданный API ключ (он понадобится для `.env` файла)
6. (Рекомендуется) Ограничьте использование API ключа:
   - Нажмите на созданный ключ
   - В разделе **API restrictions** выберите **Restrict key**
   - Выберите только необходимые API (Vertex AI API, Cloud Storage API)

### 9. Настройка OAuth для Google Drive (опционально)

Для работы с Google Drive и Google Docs через веб-интерфейс:

1. Перейдите в [Google Cloud Console](https://console.cloud.google.com/)
2. Выберите ваш проект
3. Перейдите в **APIs & Services** → **Credentials**
4. Нажмите **Create Credentials** → **OAuth client ID**
5. Если запросит, настройте OAuth consent screen:
   - Выберите **External** (для тестирования) или **Internal** (для Workspace)
   - Заполните необходимые поля
   - Добавьте scopes: `https://www.googleapis.com/auth/drive.readonly`, `https://www.googleapis.com/auth/documents.readonly`
6. Выберите тип приложения: **Web application**
7. Добавьте **Authorized redirect URIs**:
   - `http://localhost:5000/auth/google/callback` (для разработки)
   - `https://yourdomain.com/auth/google/callback` (для production)
8. Скопируйте **Client ID** и **Client Secret** (понадобятся для `.env` файла)

## Настройка переменных окружения

### 1. Создание .env файла

Создайте файл `.env` в корневой директории проекта на основе `.env.example`:

```bash
cp .env.example .env
```

### 2. Заполнение переменных окружения

Откройте `.env` и заполните следующие переменные:

#### Обязательные переменные:

```env
# Google Cloud настройки
GOOGLE_API_KEY=your_api_key_here
GOOGLE_CLOUD_PROJECT=your-project-id
LOCATION=us-central1  # или другой регион, где доступен Vertex AI

# Модель для использования (опционально, по умолчанию gemini-1.5-flash-002)
MODEL_NAME=gemini-1.5-flash-002
```

#### Опциональные переменные:

```env
# Flask настройки
FLASK_SECRET_KEY=your-secret-key-change-in-production

# Google OAuth (для работы с Google Drive/Docs)
GOOGLE_OAUTH_CLIENT_ID=your-oauth-client-id.apps.googleusercontent.com
GOOGLE_OAUTH_CLIENT_SECRET=your-oauth-client-secret

# Frontend URL (по умолчанию http://localhost:5173)
FRONTEND_URL=http://localhost:5173

# ClickUp API (опционально, для работы с ClickUp)
CLICKUP_API_TOKEN=your-clickup-api-token
CLICKUP_TEAM_ID=your-team-id
CLICKUP_WORKSPACE_ID=your-workspace-id

# RAG логирование (опционально)
RAG_ENABLE_LOGGING=true
RAG_LOGS_DIR=logs

# Worker настройки (опционально)
WORKER_MAX_THREADS=5
```

### 3. Создание .env для frontend (если необходимо)

Если frontend требует отдельные переменные окружения, создайте `frontend/.env`:

```bash
cd frontend
# Создайте .env файл при необходимости
cd ..
```

## Запуск приложения

### 1. Запуск Backend (Flask)

В корневой директории проекта, с активированным виртуальным окружением:

```bash
# Убедитесь, что виртуальное окружение активировано
source venv/bin/activate  # на macOS/Linux

# Запуск Flask приложения
python app.py
```

Backend будет доступен по адресу `http://localhost:5000`

### 2. Запуск Frontend (Vite)

В отдельном терминале:

```bash
cd frontend

# Запуск dev сервера
npm run dev
```

Frontend будет доступен по адресу `http://localhost:5173`

### 3. Запуск Worker (опционально)

Worker обрабатывает фоновые задачи (создание RAG, загрузка документов и т.д.):

```bash
# В корневой директории, с активированным venv
python worker.py
```

### 4. Проверка работы

1. Откройте браузер и перейдите на `http://localhost:5173`
2. Зарегистрируйтесь или войдите в систему
3. Создайте новый RAG корпус
4. Загрузите документы из различных источников
5. Начните чат с вашими документами

## Структура проекта

```
ai-prototype/
├── app.py                 # Flask backend приложение
├── main.py                # CLI версия приложения
├── worker.py              # Worker для фоновых задач
├── rag_client.py          # Клиент для работы с Vertex AI RAG
├── database.py            # SQLite база данных для управления RAG
├── task_handlers.py       # Обработчики задач для worker
├── google_docs_fetcher.py # Интеграция с Google Drive/Docs
├── clickup_fetcher.py     # Интеграция с ClickUp API
├── url_fetcher.py         # Загрузка контента с URL
├── requirements.txt       # Python зависимости
├── .env                   # Переменные окружения (создайте из .env.example)
├── rag_management.db      # SQLite база данных (создается автоматически)
├── logs/                  # Логи RAG запросов
└── frontend/              # React frontend приложение
    ├── src/
    │   ├── components/    # React компоненты
    │   ├── contexts/      # React контексты
    │   └── services/      # API сервисы
    ├── package.json       # Node.js зависимости
    └── vite.config.js     # Vite конфигурация
```

## Дополнительная информация

### Регионы Vertex AI

Убедитесь, что выбранный регион поддерживает Vertex AI RAG. Доступные регионы:
- `us-central1` (Iowa)
- `us-east1` (South Carolina)
- `us-east4` (Northern Virginia)
- `us-west1` (Oregon)
- `europe-west1` (Belgium)
- `europe-west4` (Netherlands)
- `asia-northeast1` (Tokyo)
- `asia-southeast1` (Singapore)

### Troubleshooting

**Ошибка аутентификации Google Cloud:**
```bash
# Проверьте, что ADC настроены
gcloud auth application-default login

# Или установите переменную окружения для сервисного аккаунта
export GOOGLE_APPLICATION_CREDENTIALS="path/to/credentials.json"
```

**Ошибка доступа к API:**
- Убедитесь, что все необходимые API включены
- Проверьте, что у вашего аккаунта есть необходимые IAM роли
- Проверьте правильность API ключа в `.env`

**Ошибка при создании RAG корпуса:**
- Убедитесь, что у проекта есть квота на Vertex AI
- Проверьте, что регион поддерживает RAG
- Убедитесь, что у аккаунта есть права `roles/aiplatform.user`

**Проблемы с Google Drive:**
- Убедитесь, что OAuth credentials настроены правильно
- Проверьте, что redirect URI совпадает с настройками в Google Cloud Console
- Убедитесь, что OAuth consent screen настроен

