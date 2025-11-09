import { BrowserRouter, Routes, Route, useLocation, Navigate } from 'react-router-dom';
import { AppProvider, useApp } from './contexts/AppContext';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import Sidebar from './components/Sidebar';
import Notification from './components/Notification';
import ChatTab from './components/ChatTab';
import CreateNotebookTab from './components/CreateNotebookTab';
import ManagementTab from './components/ManagementTab';
import NotebookPage from './components/NotebookPage';
import GoogleAuthCallback from './components/GoogleAuthCallback';
import Login from './components/Login';
import Register from './components/Register';

// Protected Route component
function ProtectedRoute({ children }) {
  const { isAuthenticated, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-gray-600">Завантаження...</div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  return children;
}

// Public Route component (redirects to home if authenticated)
function PublicRoute({ children }) {
  const { isAuthenticated, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-gray-600">Завантаження...</div>
      </div>
    );
  }

  if (isAuthenticated) {
    return <Navigate to="/notebooks" replace />;
  }

  return children;
}

function MainLayout() {
  const location = useLocation();
  
  // Don't show sidebar on notebook pages
  const isNotebookPage = location.pathname.startsWith('/notebooks/');

  return (
    <div className="min-h-screen w-full bg-white flex">
      {!isNotebookPage && <Sidebar />}
      <div className="flex-1 flex flex-col">
        <Notification />
        
        <Routes>
          <Route path="/login" element={
            <PublicRoute>
              <Login />
            </PublicRoute>
          } />
          <Route path="/register" element={
            <PublicRoute>
              <Register />
            </PublicRoute>
          } />
          <Route path="/auth/google/callback" element={
            <ProtectedRoute>
              <GoogleAuthCallback />
            </ProtectedRoute>
          } />
          <Route path="/notebooks/:id" element={
            <ProtectedRoute>
              <NotebookPage />
            </ProtectedRoute>
          } />
          <Route path="/create-notebook" element={
            <ProtectedRoute>
              <div className="flex-1 overflow-y-auto bg-white">
                <CreateNotebookTab />
              </div>
            </ProtectedRoute>
          } />
          <Route path="/settings" element={
            <ProtectedRoute>
              <div className="flex-1 overflow-y-auto bg-white">
                <ManagementTab />
              </div>
            </ProtectedRoute>
          } />
          <Route path="/notebooks" element={
            <ProtectedRoute>
              <div className="flex-1 overflow-y-auto bg-white">
                <ChatTab />
              </div>
            </ProtectedRoute>
          } />
          <Route path="/" element={
            <ProtectedRoute>
              <Navigate to="/notebooks" replace />
            </ProtectedRoute>
          } />
        </Routes>
      </div>
    </div>
  );
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppProvider>
          <MainLayout />
        </AppProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
