import { HomePanelPreference } from "@/components/HomePanelPreference";
import { ConnectedAccountPopup } from "@/components/ConnectedAccountPopup";
import { ReleaseNotices } from "@/components/ReleaseNotices";
import { CookieConsent } from "@/components/CookieConsent";
import { CompleteProfileGate } from "@/features/auth/CompleteProfileGate";
import { SubscriptionGate } from "@/features/subscription/SubscriptionGate";
import { homePath } from "@/features/auth/homePanel";
import { ContactsPage } from "@/pages/ContactsPage";
import { CollaboratorInvitePage } from "@/features/auth/CollaboratorInvitePage";
import { ConnectPage } from "@/pages/ConnectPage";
import { ConnectSuccessPage } from "@/pages/ConnectSuccessPage";
import { ConnectInvalidPage } from "@/pages/ConnectInvalidPage";
import React, { Suspense, lazy, type ComponentType } from "react";
import {
  BrowserRouter,
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";

import { ErrorState, LoadingState } from "@/components/PageState";
import { ConfirmHost } from "@/lib/confirm";
import { AuthProvider, useAuth } from "@/features/auth/AuthProvider";
import { welcomeLabel } from "@/features/auth/welcomeName";
import { LoginPage } from "@/features/auth/LoginPage";
import { RegisterPage } from "@/features/auth/RegisterPage";
import { usePartnerMe } from "@/features/partners/api";
import { AppShell } from "@/layouts/AppShell";
import { FeaturePlaceholderPage } from "@/pages/FeaturePlaceholderPage";
import { importWithReload } from "@/lib/chunkReload";

const lazyPage = <K extends string>(
  load: () => Promise<Record<K, ComponentType>>,
  name: K,
) => lazy(importWithReload(() => load().then((module) => ({ default: module[name] }))));

const NotificationsPage = lazyPage(() => import("@/pages/NotificationsPage"), "NotificationsPage");
const RankingPage = lazyPage(() => import("@/pages/RankingPage"), "RankingPage");
const InstagramAccountsPage = lazyPage(() => import("@/pages/InstagramAccountsPage"), "InstagramAccountsPage");
const LoopsPage = lazyPage(() => import("@/pages/LoopsPage"), "LoopsPage");
const AutomationsPage = lazyPage(() => import("@/pages/AutomationsPage"), "AutomationsPage");
const PublicationsPage = lazyPage(() => import("@/pages/PublicationsPage"), "PublicationsPage");
const ErrorLogsPage = lazyPage(() => import("@/pages/ErrorLogsPage"), "ErrorLogsPage");
const BotHealthPage = lazyPage(() => import("@/pages/BotHealthPage"), "BotHealthPage");
const EmailsPage = lazyPage(() => import("@/pages/EmailsPage"), "EmailsPage");
const IntegrationsPage = lazyPage(() => import("@/pages/IntegrationsPage"), "IntegrationsPage");
const ProfilePage = lazyPage(() => import("@/pages/ProfilePage"), "ProfilePage");
const SettingsPage = lazyPage(() => import("@/pages/SettingsPage"), "SettingsPage");
const NoticesPage = lazyPage(() => import("@/pages/NoticesPage"), "NoticesPage");
const NovidadesPage = lazyPage(() => import("@/pages/NovidadesPage"), "NovidadesPage");
const ProfileFoldersPage = lazyPage(() => import("@/pages/ProfileFoldersPage"), "ProfileFoldersPage");
const MetaAppsPage = lazyPage(() => import("@/pages/MetaAppsPage"), "MetaAppsPage");
const CollaboratorsPage = lazyPage(() => import("@/pages/CollaboratorsPage"), "CollaboratorsPage");
const AffiliatesPage = lazyPage(() => import("@/pages/AffiliatesPage"), "AffiliatesPage");
const ExtensionsPage = lazyPage(() => import("@/pages/ExtensionsPage"), "ExtensionsPage");
const SupportPage = lazyPage(() => import("@/pages/SupportPage"), "SupportPage");
const GlobalChatPage = lazyPage(() => import("@/pages/GlobalChatPage"), "GlobalChatPage");
const FeedPage = lazyPage(() => import("@/pages/FeedPage"), "FeedPage");
const BotsPage = lazyPage(() => import("@/pages/BotsPage"), "BotsPage");
const LegacyBotsRedirect = lazyPage(() => import("@/pages/BotsPage"), "LegacyBotsRedirect");
const WalletPage = lazyPage(() => import("@/pages/WalletPage"), "WalletPage");
const AdminOverviewPage = lazyPage(() => import("@/pages/admin/AdminOverviewPage"), "AdminOverviewPage");
const AdminNotificationsPage = lazyPage(() => import("@/pages/admin/AdminNotificationsPage"), "AdminNotificationsPage");
const AdminPartnerWalletsPage = lazyPage(() => import("@/pages/admin/AdminPartnerWalletsPage"), "AdminPartnerWalletsPage");
const AdminSystemPage = lazyPage(() => import("@/pages/admin/AdminSystemPage"), "AdminSystemPage");
const AdminOperationsPage = lazyPage(() => import("@/pages/admin/AdminOperationsPage"), "AdminOperationsPage");
const AdminFlowsPage = lazyPage(() => import("@/pages/admin/AdminFlowsPage"), "AdminFlowsPage");
const AdminAwardsPage = lazyPage(() => import("@/pages/admin/AdminAwardsPage"), "AdminAwardsPage");
const AdminFeesPage = lazyPage(() => import("@/pages/admin/AdminFeesPage"), "AdminFeesPage");
const AdminSubscriptionsPage = lazyPage(() => import("@/pages/admin/AdminSubscriptionsPage"), "AdminSubscriptionsPage");
const LinksPage = lazyPage(() => import("@/pages/LinksPage"), "LinksPage");
const AdminUsersPage = lazyPage(() => import("@/pages/admin/AdminUsersPage"), "AdminUsersPage");
const AdminWorkspacesPage = lazyPage(() => import("@/pages/admin/AdminWorkspacesPage"), "AdminWorkspacesPage");
const AdminDevilPostPage = lazyPage(() => import("@/pages/admin/AdminDevilPostPage"), "AdminDevilPostPage");
const AdminLandingPage = lazyPage(() => import("@/pages/admin/AdminLandingPage"), "AdminLandingPage");
const AdminLandingEditor = lazyPage(() => import("@/pages/admin/AdminLandingEditor"), "AdminLandingEditor");

const DashboardPage = lazyPage(() => import("@/pages/DashboardPage"), "DashboardPage");
const PartnerDashboardPage = lazyPage(() => import("@/pages/PartnerDashboardPage"), "PartnerDashboardPage");
const AnalyticsPage = lazyPage(() => import("@/pages/AnalyticsPage"), "AnalyticsPage");
const FinancePage = lazyPage(() => import("@/pages/FinancePage"), "FinancePage");

// Flash X pages
const XDashboardPage = lazyPage(() => import("@/pages/x/XDashboardPage"), "XDashboardPage");
const XAccountsPage = lazyPage(() => import("@/pages/x/XAccountsPage"), "XAccountsPage");
const XFoldersPage = lazyPage(() => import("@/pages/x/XFoldersPage"), "XFoldersPage");
const XLoopsPage = lazyPage(() => import("@/pages/x/XLoopsPage"), "XLoopsPage");
const XScheduledPage = lazyPage(() => import("@/pages/x/XScheduledPage"), "XScheduledPage");
const XPublicationsPage = lazyPage(() => import("@/pages/x/XPublicationsPage"), "XPublicationsPage");
const XMetricsPage = lazyPage(() => import("@/pages/x/XMetricsPage"), "XMetricsPage");
const XSettingsPage = lazyPage(() => import("@/pages/x/XSettingsPage"), "XSettingsPage");
const CollaboratorDashboardPage = lazyPage(() => import("@/pages/CollaboratorDashboardPage"), "CollaboratorDashboardPage");
const ChiefPartnersPage = lazyPage(() => import("@/pages/ChiefPartnersPage"), "ChiefPartnersPage");

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <ConfirmHost />
        <CookieConsent />
        <Suspense fallback={<LoadingState fullscreen label="Carregando página" />}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/convite/:token" element={<CollaboratorInvitePage />} />
          <Route path="/connect/success" element={<ConnectSuccessPage />} />
          <Route path="/connect/invalid" element={<ConnectInvalidPage />} />
          <Route path="/connect/:token" element={<ConnectPage />} />
          <Route element={<RequireAuth />}>
            <Route element={<RequireWorkspaceUser />}>
              <Route element={<RequireCollaboratorAccess />}>
                <Route element={<AppShell />}>
                  <Route path="/dashboard" element={<WorkspaceDashboard />} />
                  <Route path="/profile" element={<ProfilePage />} />
                  <Route path="/configuracoes" element={<SettingsPage />} />
                  <Route path="/avisos" element={<NoticesPage />} />
                  <Route path="/novidades" element={<NovidadesPage />} />
                  <Route path="/feature/accounts" element={<InstagramAccountsPage />} />
                  <Route path="/feature/loops" element={<LoopsPage />} />
                  <Route element={<RequireSuperAdmin />}>
                    <Route path="/feature/error-logs" element={<ErrorLogsPage />} />
                  </Route>
                  <Route path="/feature/emails" element={<EmailsPage />} />
                  <Route path="/feature/extensions" element={<ExtensionsPage />} />
                  <Route path="/feature/support" element={<SupportPage />} />
                  <Route path="/feature/chat" element={<GlobalChatPage />} />
                  <Route path="/feature/contacts" element={<ContactsPage />} />
                  <Route path="/feature/profile-folders" element={<ProfileFoldersPage />} />
                  <Route path="/feature/meta-apps" element={<MetaAppsPage />} />
                  <Route element={<RequireWorkspaceOwner />}>
                    <Route path="/feature/automations" element={<AutomationsPage />} />
                    <Route path="/feature/publications" element={<PublicationsPage />} />
                    <Route path="/feature/health" element={<BotHealthPage />} />
                    <Route
                      path="/feature/analytics"
                      element={
                        <Suspense fallback={<LoadingState fullscreen label="Carregando Analytics" />}>
                          <AnalyticsPage />
                        </Suspense>
                      }
                    />
                    <Route path="/feature/affiliates" element={<AffiliatesPage />} />
                    <Route path="/feature/chief-partners" element={<ChiefPartnersPage />} />
                    <Route path="/feature/feed" element={<FeedPage />} />
                    <Route path="/feature/bots" element={<LegacyBotsRedirect />} />
                    <Route path="/bot/:section?" element={<BotsPage />} />
                    <Route path="/carteira" element={<WalletPage />} />
                    <Route path="/feature/collaborators" element={<CollaboratorsPage />} />
                    <Route path="/feature/notifications" element={<NotificationsPage />} />
                    <Route path="/feature/ranking" element={<RankingPage />} />
                    <Route path="/feature/settings" element={<Navigate replace to="/configuracoes" />} />
                    <Route path="/feature/integrations" element={<IntegrationsPage />} />
                    <Route path="/feature/links" element={<LinksPage />} />
                    <Route
                      path="/feature/finance"
                      element={
                        <Suspense fallback={<LoadingState fullscreen label="Carregando Financeiro" />}>
                          <FinancePage />
                        </Suspense>
                      }
                    />
                    <Route path="/feature/:slug" element={<FeaturePlaceholderPage />} />
                    {/* Flash X routes — Em breve para usuários comuns, liberado para super admin */}
                    <Route path="/x" element={<XComingSoonGate><XDashboardPage /></XComingSoonGate>} />
                    <Route path="/x/contas" element={<XComingSoonGate><XAccountsPage /></XComingSoonGate>} />
                    <Route path="/x/pastas" element={<XComingSoonGate><XFoldersPage /></XComingSoonGate>} />
                    <Route path="/x/loops" element={<XComingSoonGate><XLoopsPage /></XComingSoonGate>} />
                    <Route path="/x/agendamentos" element={<XComingSoonGate><XScheduledPage /></XComingSoonGate>} />
                    <Route path="/x/publicacoes" element={<XComingSoonGate><XPublicationsPage /></XComingSoonGate>} />
                    <Route path="/x/metricas" element={<XComingSoonGate><XMetricsPage /></XComingSoonGate>} />
                    <Route path="/x/configuracoes" element={<XComingSoonGate><XSettingsPage /></XComingSoonGate>} />
                  </Route>
                </Route>
            </Route>
            </Route>
            <Route element={<RequireSuperAdmin />}>
              <Route element={<AppShell />}>
                <Route path="/admin" element={<AdminOverviewPage />} />
                <Route path="/admin/users" element={<AdminUsersPage />} />
                <Route path="/admin/fees" element={<AdminFeesPage />} />
                <Route path="/admin/subscriptions" element={<AdminSubscriptionsPage />} />
                <Route path="/admin/workspaces" element={<AdminWorkspacesPage />} />
                <Route path="/admin/system" element={<AdminSystemPage />} />
                <Route path="/admin/operations" element={<AdminOperationsPage />} />
                <Route path="/admin/flows" element={<AdminFlowsPage />} />
                <Route path="/admin/awards" element={<AdminAwardsPage />} />
                <Route path="/admin/notifications" element={<AdminNotificationsPage />} />
                <Route path="/admin/partner-wallets" element={<AdminPartnerWalletsPage />} />
                <Route path="/admin/devilpost" element={<AdminDevilPostPage />} />
                <Route path="/admin/landing" element={<AdminLandingPage />} />
                <Route path="/admin/landing/:projectId" element={<AdminLandingEditor />} />
              </Route>
            </Route>
          </Route>
          <Route path="/" element={<HomeRedirect />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
        </Suspense>
      </AuthProvider>
    </BrowserRouter>
  );
}

function WorkspaceDashboard() {
  const { user } = useAuth();
  const workspaceRole =
    user?.role === "SUPER_ADMIN" ? user.workspace_role : user?.role;
  const partner = usePartnerMe(
    { period: "today" },
    workspaceRole === "OWNER",
  );
  if (workspaceRole === "COLLABORATOR") {
    return (
      <Suspense fallback={<LoadingState fullscreen label="Carregando seu painel" />}>
        <CollaboratorDashboardPage />
      </Suspense>
    );
  }
  if (workspaceRole === "OWNER" && partner.data?.role === "partner") {
    return (
      <Suspense fallback={<LoadingState fullscreen label="Carregando seu painel" />}>
        <PartnerDashboardPage />
      </Suspense>
    );
  }
  if (workspaceRole === "OWNER" && partner.isLoading) {
    return <LoadingState fullscreen label="Carregando seu painel" />;
  }
  if (workspaceRole === "OWNER" && partner.error) {
    return (
      <ErrorState
        message="Não foi possível verificar seu perfil de sócio."
        onRetry={() => void partner.refetch()}
      />
    );
  }
  return (
    <Suspense fallback={<LoadingState fullscreen label="Carregando painel" />}>
      <DashboardPage />
    </Suspense>
  );
}

function RequireWorkspaceUser() {
  const { user, isLoading } = useAuth();
  if (isLoading) return <LoadingState fullscreen label="Verificando permissões" />;
  const workspaceRole =
    user?.role === "SUPER_ADMIN" ? user.workspace_role : user?.role;
  if (workspaceRole !== "OWNER" && workspaceRole !== "COLLABORATOR") {
    return <Navigate to="/" replace />;
  }
  return <Outlet />;
}

function RequireWorkspaceOwner() {
  const { user, isLoading } = useAuth();
  if (isLoading) return <LoadingState fullscreen label="Verificando permissões" />;
  const isWorkspaceOwner =
    user?.role === "OWNER" ||
    (user?.role === "SUPER_ADMIN" && user.workspace_role === "OWNER");
  if (!isWorkspaceOwner) return <Navigate to="/dashboard" replace />;
  return <Outlet />;
}

function RequireCollaboratorAccess() {
  const { user } = useAuth();
  const location = useLocation();
  const workspaceRole =
    user?.role === "SUPER_ADMIN" ? user.workspace_role : user?.role;
  const collaboratorRoutes = [
    "/dashboard",
    "/feature/accounts",
    "/feature/profile-folders",
    "/feature/loops",
    "/feature/meta-apps",
    "/feature/emails",
    "/feature/extensions",
    "/feature/support",
    "/feature/chat",
    "/feature/contacts",
    "/configuracoes",
    "/avisos",
    "/novidades",
  ];
  if (
    workspaceRole === "COLLABORATOR" &&
    !collaboratorRoutes.includes(location.pathname)
  ) {
    return <Navigate to="/feature/accounts" replace />;
  }
  return <Outlet />;
}

function RequireAuth() {
  const { user, isLoading } = useAuth();
  const location = useLocation();
  if (isLoading) return <LoadingState fullscreen label={welcomeLabel()} />;
  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <><CompleteProfileGate /><SubscriptionGate /><HomePanelPreference prompt /><ReleaseNotices /><ConnectedAccountPopup /><Outlet /></>;
}

function RequireSuperAdmin() {
  const { user, isLoading } = useAuth();
  if (isLoading) return <LoadingState fullscreen label="Verificando permissões" />;
  if (user?.role !== "SUPER_ADMIN") {
    return <Navigate to="/dashboard" replace />;
  }
  return <Outlet />;
}

function XComingSoonGate({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  if (user?.role === "SUPER_ADMIN") return <>{children}</>;
  return (
    <div className="flex flex-col items-center justify-center h-full min-h-[60vh] gap-4 text-center">
      <div className="text-5xl">🐦</div>
      <h2 className="text-2xl font-semibold text-white">Em breve</h2>
      <p className="text-zinc-400 max-w-sm">
        O Flash X está em desenvolvimento. Em breve você poderá gerenciar suas contas X, loops e agendamentos diretamente aqui.
      </p>
    </div>
  );
}

function HomeRedirect() {
  const { user, isLoading } = useAuth();
  if (isLoading) return <LoadingState fullscreen label={welcomeLabel()} />;
  if (!user) return <Navigate to="/login" replace />;
  return (
    <Navigate
      to={homePath(user)}
      replace
    />
  );
}

function NotFound() {
  return (
    <main className="grid min-h-screen place-items-center bg-transparent px-4 text-center text-muted">
      <div>
        <p className="text-sm font-medium text-accent">404</p>
        <h1 className="mt-2 text-2xl font-semibold text-fg">
          Página não encontrada
        </h1>
        <a
          className="mt-5 inline-block text-sm text-accent hover:text-white"
          href="/"
        >
          Voltar ao início
        </a>
      </div>
    </main>
  );
}
