import { ExternalLink } from "lucide-react";

import { Modal } from "@/components/ui/Modal";

const instagramLoginSteps: { title: string; body: string }[] = [
  {
    title: "Crie o app na Meta",
    body: "Em developers.facebook.com, abra Meus apps → Criar app e escolha o tipo Business. A conta precisa ter o 2FA ativo.",
  },
  {
    title: "Adicione o produto Instagram",
    body: "No painel do app, adicione Instagram → API setup with Instagram login (login com Instagram).",
  },
  {
    title: "Cadastre a URL de callback",
    body: "Em Business login settings → OAuth redirect URIs, cole exatamente a URL de callback mostrada no Flash e salve. Ela precisa ser idêntica, inclusive o https. Confira se o painel não acrescentou uma barra no final.",
  },
  {
    title: "Copie o App ID e o App Secret do Instagram",
    body: "Na mesma tela (Business login settings) use o Instagram App ID e o Instagram App Secret. Não use os de Configurações básicas do app.",
  },
  {
    title: "Adicione a conta como testadora do app",
    body: "Em Funções do app, adicione o perfil do Instagram como Instagram Tester e aceite o convite no Instagram (Configurações → Apps e sites → Convites de testador). Em modo de desenvolvimento só contas com função no app conseguem conectar.",
  },
  {
    title: "Use uma conta profissional",
    body: "O perfil do Instagram precisa ser Profissional (Empresa ou Criador). Perfil pessoal não é aceito pela API.",
  },
  {
    title: "Cole os dados no Flash e conecte",
    body: "Salve o aplicativo aqui, volte em Contas e clique em Conectar conta. Autorize todas as permissões pedidas.",
  },
];

const unifiedLoginSteps: { title: string; body: string }[] = [
  {
    title: "Crie o app na Meta",
    body: "Em developers.facebook.com, abra Meus apps → Criar app. Escolha o caso de uso Gerenciar mensagens e conteúdo no Instagram — esse tipo já usa o Facebook Login for Business automaticamente. Vincule o app a um Portfólio empresarial.",
  },
  {
    title: "Acesse a configuração de Login Unificado",
    body: "No painel do app, vá em Casos de uso → Gerenciar mensagens e conteúdo no Instagram → Personalizar → Configuração da API com login unificado.",
  },
  {
    title: "Crie uma configuração e copie o config_id",
    body: "Clique em Criar nova configuração. A configuração padrão já inclui as permissões essenciais (instagram_basic, instagram_content_publish, instagram_manage_messages, instagram_manage_comments). Você pode adicionar instagram_manage_insights. Copie o config_id gerado.",
  },
  {
    title: "Registre a URL de callback",
    body: "Na prévia da configuração, em URL de redirecionamento, cole exatamente a URL de callback mostrada no Flash e salve. É diferente do Login do Instagram: a URL fica na configuração, não nos OAuth redirect URIs gerais.",
  },
  {
    title: "Copie o Meta App ID e o Meta App Secret",
    body: "Em Configurações → Básico, copie o App ID e a Chave Secreta do app (não do Instagram — são os da seção principal).",
  },
  {
    title: "Adicione a conta como testadora do app",
    body: "Em modo de desenvolvimento, convide a conta do Instagram em Gerar tokens de acesso → Add account e aceite o convite no Instagram (Configurações → Permissões do site → Apps e sites → Convites para testar).",
  },
  {
    title: "Solicite Acesso Avançado para produção",
    body: "Para conectar contas de outros usuários é preciso Acesso Avançado. Vá em Concluir análise do app e solicite o Advanced Access para cada permissão. Se o app já tiver acesso avançado nessas permissões, não é necessário solicitar novamente.",
  },
  {
    title: "Cole os dados no Flash e conecte",
    body: "Salve o app Unificado aqui (Meta App ID, Meta App Secret e config_id), volte em Contas e clique em Conectar conta.",
  },
];

const instagramLoginPermissions: [string, string][] = [
  ["instagram_business_basic", "Ler perfil e dados básicos da conta; renova o token."],
  ["instagram_business_content_publish", "Publicar Reels e fotos pelo Flash."],
  ["instagram_business_manage_insights", "Ler métricas (visualizações, alcance, interações)."],
];

const unifiedLoginPermissions: [string, string][] = [
  ["instagram_basic", "Ler perfil e dados básicos da conta."],
  ["instagram_content_publish", "Publicar Reels e fotos pelo Flash."],
  ["instagram_manage_insights", "Ler métricas (visualizações, alcance, interações)."],
  ["instagram_manage_messages", "Enviar e receber DMs (usado pelas automações)."],
  ["instagram_manage_comments", "Moderar e responder comentários."],
];

export function MetaSetupModal({
  open,
  onClose,
  callbackUrl,
  kind = "instagram_business_login",
}: {
  open: boolean;
  onClose: () => void;
  callbackUrl?: string;
  kind?: "instagram_business_login" | "instagram_unified_login";
}) {
  const isUnified = kind === "instagram_unified_login";
  const steps = isUnified ? unifiedLoginSteps : instagramLoginSteps;
  const permissions = isUnified ? unifiedLoginPermissions : instagramLoginPermissions;
  const callbackStepIndex = isUnified ? 3 : 2;

  return (
    <Modal
      description={
        isUnified
          ? "Passo a passo para configurar um app Meta com Login Unificado (Facebook Login for Business)."
          : "Passo a passo curto para conectar contas do Instagram ao Flash."
      }
      footer={
        <button className="btn-primary" onClick={onClose} type="button">
          Entendi
        </button>
      }
      onClose={onClose}
      open={open}
      title={
        isUnified
          ? "Como configurar o app Meta Unificado"
          : "Como configurar o app da Meta"
      }
    >
      <ol className="space-y-3">
        {steps.map((step, index) => (
          <li className="flex gap-3" key={step.title}>
            <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-brand/25 text-xs font-semibold text-accent">
              {index + 1}
            </span>
            <div className="min-w-0">
              <p className="text-sm font-medium text-fg">{step.title}</p>
              <p className="mt-0.5 text-xs leading-5 text-muted">{step.body}</p>
              {index === callbackStepIndex && callbackUrl && (
                <code className="mt-1.5 block break-all rounded-lg border border-line-soft bg-surface-inset px-2 py-1.5 text-[11px] text-fg-2">
                  {callbackUrl}
                </code>
              )}
            </div>
          </li>
        ))}
      </ol>
      <div className="mt-4 rounded-xl border border-line-soft bg-surface-inset p-3">
        <p className="text-xs font-semibold uppercase tracking-wide text-accent">Permissões pedidas na autorização</p>
        <ul className="mt-2 space-y-1.5">
          {permissions.map(([name, why]) => (
            <li className="text-xs leading-5 text-muted" key={name}>
              <code className="text-accent">{name}</code> — {why}
            </li>
          ))}
        </ul>
        {isUnified ? (
          <p className="mt-2 text-[11px] leading-5 text-muted">
            O token gerado é do tipo Business Integration System User e não expira — mais robusto para automações. Com Acesso Padrão, funciona com contas que você possui ou adicionou como testador. Para contas de terceiros é preciso Acesso Avançado (App Review da Meta).
          </p>
        ) : (
          <p className="mt-2 text-[11px] leading-5 text-muted">
            Com acesso Padrão, o app atende contas que você possui ou administra e adicionou ao app. Para contas de terceiros é
            preciso Acesso Avançado (App Review da Meta).
          </p>
        )}
      </div>
      <a
        className="mt-3 inline-flex items-center gap-1.5 text-xs text-accent hover:text-white"
        href={
          isUnified
            ? "https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login"
            : "https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login"
        }
        rel="noreferrer"
        target="_blank"
      >
        Documentação oficial da Meta <ExternalLink size={12} />
      </a>
    </Modal>
  );
}
