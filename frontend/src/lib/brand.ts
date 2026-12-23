/** Flash Post (Instagram, blue), Flash Bot (funnels, purple) and Flash X (X/Twitter, mono):
 * three tools, one login. Paths decide which tool a screen belongs to. */
export type AppId = "post" | "bot" | "x";

export const APPS: Record<AppId, { name: string; short: string; home: string; emblem: string; tagline: string }> = {
  post: {
    name: "Flash Post",
    short: "Post",
    home: "/dashboard",
    emblem: "/brand/flash-emblem.svg",
    tagline: "Contas, pastas, loops e métricas",
  },
  bot: {
    name: "Flash Bot",
    short: "Bot",
    home: "/bot",
    emblem: "/brand/flash-emblem-bot.svg",
    tagline: "Funis, vendas, gateways e comissões",
  },
  x: {
    name: "Flash X",
    short: "X",
    home: "/x",
    emblem: "/brand/flash-x-emblem.png",
    tagline: "Contas X, loops e agendamentos",
  },
};

const BOT_PREFIXES = ["/bot", "/carteira", "/feature/affiliates", "/feature/bots"];
const X_PREFIXES = ["/x"];

export function appForPath(pathname: string): AppId {
  if (X_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`))) return "x";
  return BOT_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`)) ? "bot" : "post";
}

const isAdminPath = (path: string) => path === "/admin" || path.startsWith("/admin/") || path.startsWith("/admin?");

export const otherApp = (app: AppId): AppId => (app === "bot" ? "post" : app === "x" ? "post" : "bot");

const LAST_KEY = "falcon-last-path-";

/** Where the switcher sends you back to: the last screen you used in that tool. */
export function rememberPath(app: AppId, path: string) {
  if (isAdminPath(path)) return; // Flash Adm screens belong to neither tool
  try {
    sessionStorage.setItem(LAST_KEY + app, path);
  } catch {
    /* storage unavailable */
  }
}

export function lastPath(app: AppId): string {
  try {
    const saved = sessionStorage.getItem(LAST_KEY + app);
    if (saved && !isAdminPath(saved) && appForPath(saved) === app) return saved;
  } catch {
    /* storage unavailable */
  }
  return APPS[app].home;
}
