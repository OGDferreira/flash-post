// botão flutuante, canto superior esquerdo, discreto (shadow DOM isola do CSS da página)
(() => {
  if (window.top !== window || document.getElementById("__reset_signup_host")) return;

  const host = document.createElement("div");
  host.id = "__reset_signup_host";
  host.style.cssText = "all:initial;position:fixed;top:8px;left:8px;z-index:2147483647;";
  const root = host.attachShadow({ mode: "closed" });

  root.innerHTML = `
    <style>
      button {
        all: unset;
        box-sizing: border-box;
        width: 22px; height: 22px;
        border-radius: 50%;
        background: #8e8e8e;
        color: #fff;
        font: 700 12px/22px system-ui, sans-serif;
        text-align: center;
        cursor: pointer;
        opacity: .18;
        transition: opacity .15s, transform .15s;
      }
      button:hover { opacity: .9; transform: scale(1.15); }
      button[disabled] { opacity: .6; cursor: progress; }
    </style>
    <button title="Fecha as outras abas, limpa cookies/cache e abre o cadastro do Instagram (Alt+Shift+R)">↻</button>
  `;

  const btn = root.querySelector("button");
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    btn.textContent = "…";
    try {
      const res = await chrome.runtime.sendMessage({ type: "wipe_and_go" });
      if (!res?.ok) throw new Error(res?.error || "falhou");
    } catch (e) {
      btn.disabled = false;
      btn.textContent = "!";
      console.error("[Reset & Signup]", e);
    }
  });

  document.documentElement.appendChild(host);
})();
