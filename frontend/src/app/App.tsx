import { MotionConfig } from "motion/react";
import { lazy, Suspense } from "react";

import { I18nProvider } from "@/i18n";
import { ThemeProvider } from "@/lib/theme";
import { ToastProvider } from "@/components/ui/Toast";
import { isKnownRoute, RouterProvider, useRouter } from "@/app/router";
import { HomePage } from "@/features/home/HomePage";
import { NotFoundPage } from "@/app/NotFoundPage";

// The desk pulls in pdf.js (about 1 MB). Load it only when the desk opens,
// so the home page stays light on slow connections.
const DeskPage = lazy(() => import("@/features/desk/DeskPage"));
const AdminPage = lazy(() => import("@/features/admin/AdminPage"));
const FormSearchPage = lazy(() => import("@/features/forms/FormSearchPage"));
const UploadForm = lazy(() => import("@/features/desk/UploadForm"));
const VerifyPage = lazy(() => import("@/features/verify/VerifyPage"));

function Routes() {
  const { path } = useRouter();
  if (!isKnownRoute(path)) return <NotFoundPage />;
  if (path === "/desk") {
    return (
      <Suspense fallback={<div className="fixed inset-0 grid place-items-center bg-band text-band-muted">…</div>}>
        <DeskPage />
      </Suspense>
    );
  }
  if (path === "/admin") {
    return (
      <Suspense fallback={<div className="grid min-h-screen place-items-center bg-bg text-ink-3">…</div>}>
        <AdminPage />
      </Suspense>
    );
  }
  if (path === "/forms") {
    return (
      <Suspense fallback={<div className="grid min-h-screen place-items-center bg-bg text-ink-3">…</div>}>
        <FormSearchPage />
      </Suspense>
    );
  }
  if (path === "/verify") {
    return (
      <Suspense fallback={<div className="grid min-h-screen place-items-center bg-bg text-ink-3">…</div>}>
        <VerifyPage />
      </Suspense>
    );
  }
  if (path === "/upload") {
    return (
      <Suspense fallback={<div className="grid min-h-screen place-items-center bg-bg text-ink-3">…</div>}>
        <UploadForm />
      </Suspense>
    );
  }
  return <HomePage />;
}

export function App() {
  return (
    <MotionConfig reducedMotion="user">
      <ThemeProvider>
        <I18nProvider>
          <ToastProvider>
            <RouterProvider>
              <Routes />
            </RouterProvider>
          </ToastProvider>
        </I18nProvider>
      </ThemeProvider>
    </MotionConfig>
  );
}
