import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import AuthProvider from "./AuthProvider.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import AuthPage from "./pages/AuthPage.jsx";
import LandingPage from "./pages/LandingPage.jsx";
import NotFoundPage from "./pages/NotFoundPage.jsx";
import WorkspacePage from "./pages/WorkspacePage.jsx";
import useAuth from "./useAuth.js";

function ProtectedWorkspace() {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="grid min-h-[100dvh] place-items-center bg-[#080b10] text-sm text-gray-400" role="status">
        Securing your workspace…
      </div>
    );
  }
  return user ? <WorkspacePage /> : <AuthPage />;
}

export default function App() {
  return (
    <ErrorBoundary>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/app/:chatId?" element={<ProtectedWorkspace />} />
            <Route path="/MainApp" element={<Navigate to="/app" replace />} />
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </ErrorBoundary>
  );
}
