import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Provider } from 'react-redux';
import { ToastContainer } from 'react-toastify';
import { PersistGate } from 'redux-persist/integration/react';
import 'react-toastify/dist/ReactToastify.css';
import { store, persistor } from './store';
import Layout from './components/Layout/Layout';
import { WorkspaceLayout } from './components/Layout/WorkspaceLayout';
import { workspaceRoutes } from './components/Layout/workspaceRoutes';
import ProtectedRoute from './components/ProtectedRoute';
import AdminRoute from './components/AdminRoute';
import { PageSkeleton } from './components/workspace/Feedback';
import Home from './pages/Home';
import Login from './pages/Login';
import Register from './pages/Register';
import Dashboard from './pages/Dashboard';
import Profile from './pages/Profile';
import Security from './pages/Security';
import ForgotPassword from './pages/ForgetPassword';
import ResetPassword from './pages/ResetPassword';
import VerifyEmail from './pages/VerifyEmail';
import AuthSuccess from './pages/AuthSuccess';
import AdminDashboard from './pages/AdminDashboard';
import UsersManagement from './pages/UsersManagement';
import UserDetail from './pages/UserDetail';
import { WorkspaceSection } from './pages/WorkspaceSection';
import AuditLogs from './pages/AuditLogs';
import EngagementDetail from './pages/engagements/EngagementDetail';
import EngagementFormPage from './pages/engagements/EngagementFormPage';
import EngagementsList from './pages/engagements/EngagementsList';
import DataSources from './pages/data/DataSources';
import TransactionExplorer from './pages/transactions/TransactionExplorer';
import FindingDetail from './pages/findings/FindingDetail';
import FindingsList from './pages/findings/FindingsList';
import Policies from './pages/policies/Policies';
import Reports from './pages/reports/Reports';
import AIEvaluation from './pages/assurance/AIEvaluation';
import AgentTrace from './pages/assistant/AgentTrace';
import Assistant from './pages/assistant/Assistant';
import { ControlDetail, Controls } from './pages/assurance/Controls';
import { InvestigationDetail, Investigations, NewCase } from './pages/assurance/Investigations';
import { ActionDetail, NewAction, Remediation } from './pages/assurance/Remediation';
import RuleSettings from './pages/assurance/RuleSettings';
import { VendorDetail, Vendors } from './pages/assurance/Vendors';

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
});

const dedicatedPages = new Set([
  '/dashboard', '/admin', '/engagements', '/audit-logs', '/data', '/transactions', '/findings', '/policies', '/reports',
  '/vendors', '/investigations', '/controls', '/remediation', '/settings', '/ai',
  '/assistant',
]);
const sections = workspaceRoutes.filter(route => !dedicatedPages.has(route.path));

function AppRoutes() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/auth/success" element={<AuthSuccess />} />
        <Route element={<Layout />}>
          <Route index element={<Home />} />
          <Route element={<ProtectedRoute requireAuth={false}><Outlet /></ProtectedRoute>}>
            <Route path="/login" element={<Login />} />
            <Route path="/register" element={<Register />} />
            <Route path="/forgot-password" element={<ForgotPassword />} />
            <Route path="/reset-password" element={<ResetPassword />} />
          </Route>
          <Route path="/verify-email" element={<VerifyEmail />} />
        </Route>
        <Route element={<ProtectedRoute><WorkspaceLayout /></ProtectedRoute>}>
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/profile" element={<Profile />} />
          <Route path="/security" element={<Security />} />
          <Route element={<ProtectedRoute anyOf={['run_audit']}><Outlet /></ProtectedRoute>}>
            <Route path="/engagements" element={<EngagementsList />} />
            <Route path="/engagements/new" element={<EngagementFormPage />} />
            <Route path="/engagements/:id" element={<EngagementDetail />} />
            <Route path="/engagements/:id/edit" element={<EngagementFormPage />} />
          </Route>
          <Route path="/audit-logs" element={<ProtectedRoute anyOf={['manage_users']}><AuditLogs /></ProtectedRoute>} />
          <Route path="/data" element={<ProtectedRoute anyOf={['upload_data']}><DataSources /></ProtectedRoute>} />
          <Route path="/transactions" element={<ProtectedRoute anyOf={['investigate']}><TransactionExplorer /></ProtectedRoute>} />
          <Route element={<ProtectedRoute anyOf={['investigate']}><Outlet /></ProtectedRoute>}>
            <Route path="/findings" element={<FindingsList />} />
            <Route path="/findings/:id" element={<FindingDetail />} />
            <Route path="/vendors" element={<Vendors />} />
            <Route path="/vendors/:id" element={<VendorDetail />} />
            <Route path="/investigations" element={<Investigations />} />
            <Route path="/investigations/new" element={<NewCase />} />
            <Route path="/investigations/:id" element={<InvestigationDetail />} />
            <Route path="/ai" element={<AIEvaluation />} />
            <Route path="/assistant" element={<Assistant />} />
            <Route path="/assistant/runs/:id" element={<AgentTrace />} />
          </Route>
          <Route element={<ProtectedRoute anyOf={['run_audit']}><Outlet /></ProtectedRoute>}>
            <Route path="/controls" element={<Controls />} />
            <Route path="/controls/:id" element={<ControlDetail />} />
          </Route>
          <Route element={<ProtectedRoute anyOf={['assign_remediation', 'submit_evidence']}><Outlet /></ProtectedRoute>}>
            <Route path="/remediation" element={<Remediation />} />
            <Route path="/remediation/:id" element={<ActionDetail />} />
          </Route>
          <Route path="/remediation/new" element={<ProtectedRoute anyOf={['assign_remediation']}><NewAction /></ProtectedRoute>} />
          <Route path="/settings" element={<ProtectedRoute anyOf={['manage_users']}><RuleSettings /></ProtectedRoute>} />
          <Route path="/policies" element={<ProtectedRoute anyOf={['run_audit']}><Policies /></ProtectedRoute>} />
          <Route path="/reports" element={<ProtectedRoute anyOf={['view_reports']}><Reports /></ProtectedRoute>} />
          {sections.map(route => (
            <Route key={route.path} path={route.path} element={
              <ProtectedRoute anyOf={route.anyOf}><WorkspaceSection route={route} /></ProtectedRoute>
            } />
          ))}
          <Route element={<AdminRoute><Outlet /></AdminRoute>}>
            <Route path="/admin" element={<AdminDashboard />} />
            <Route path="/admin/users" element={<UsersManagement />} />
            <Route path="/admin/users/:id" element={<UserDetail />} />
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default function App() {
  return (
    <Provider store={store}>
      <PersistGate loading={<PageSkeleton label="Restoring session" />} persistor={persistor}>
        <QueryClientProvider client={queryClient}>
          <AppRoutes />
          <ToastContainer position="top-right" />
        </QueryClientProvider>
      </PersistGate>
    </Provider>
  );
}
