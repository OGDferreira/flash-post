import { Unlink } from "lucide-react";

export function ConnectInvalidPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background p-4">
      <div className="w-full max-w-sm rounded-2xl border border-line bg-surface p-8 text-center shadow-lg space-y-5">
        <Unlink className="mx-auto text-danger" size={48} />
        <div>
          <h1 className="text-xl font-semibold text-fg">Link inválido</h1>
          <p className="mt-1 text-sm text-muted">
            Este link de conexão não existe ou expirou. Solicite um novo link ao dono da conta.
          </p>
        </div>
      </div>
    </div>
  );
}
