import { useEffect } from "react";
import { useParams } from "react-router-dom";

export function ConnectPage() {
  const { token } = useParams<{ token: string }>();

  useEffect(() => {
    if (!token) return;
    // Redirect immediately to the backend public endpoint which builds the OAuth URL
    window.location.href = `/api/instagram/public/connect/${encodeURIComponent(token)}`;
  }, [token]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-background">
      <div className="text-center space-y-3">
        <div className="mx-auto size-12 animate-spin rounded-full border-4 border-brand border-t-transparent" />
        <p className="text-sm text-muted">Redirecionando para o Instagram...</p>
      </div>
    </div>
  );
}
