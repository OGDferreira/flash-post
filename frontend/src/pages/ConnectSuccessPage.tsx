import { CheckCircle2, XCircle } from "lucide-react";
import { useSearchParams } from "react-router-dom";

export function ConnectSuccessPage() {
  const [params] = useSearchParams();
  const outcome = params.get("instagram");
  const account = params.get("account");

  const isSuccess = outcome === "connected";
  const isCancelled = outcome === "cancelled";

  return (
    <div className="flex min-h-screen items-center justify-center bg-background p-4">
      <div className="w-full max-w-sm rounded-2xl border border-line bg-surface p-8 text-center shadow-lg space-y-5">
        {isSuccess ? (
          <>
            <CheckCircle2 className="mx-auto text-success" size={48} />
            <div>
              <h1 className="text-xl font-semibold text-fg">Conta conectada!</h1>
              {account && (
                <p className="mt-1 text-sm text-muted">
                  @{account} foi conectada com sucesso.
                </p>
              )}
            </div>
            <p className="text-sm text-muted">
              Pode fechar esta aba. A conta já está disponível na plataforma.
            </p>
          </>
        ) : isCancelled ? (
          <>
            <XCircle className="mx-auto text-warning" size={48} />
            <div>
              <h1 className="text-xl font-semibold text-fg">Conexão cancelada</h1>
              <p className="mt-1 text-sm text-muted">Você cancelou a autorização no Instagram.</p>
            </div>
          </>
        ) : (
          <>
            <XCircle className="mx-auto text-danger" size={48} />
            <div>
              <h1 className="text-xl font-semibold text-fg">Erro na conexão</h1>
              <p className="mt-1 text-sm text-muted">
                Não foi possível conectar a conta. Tente novamente pelo link original.
              </p>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
