# SMS Bower — painel flutuante

extensão chrome (MV3), sem build, sem deps. Funciona **somente** em `https://smsbower.app/*` (e `smsbower.page`, domínio real dos links `getCodeBySignature`). Qualquer outro domínio, inclusive parecido (`smsbower.app.evil.com`, `evilsmsbower.app`), é ignorado pelo content script e recusado pelo background.

## instalar
1. `chrome://extensions`
2. ativa "Modo do desenvolvedor"
3. "Carregar sem compactação" → aponta pra pasta `extension/`
4. clica no ícone da extensão numa aba do smsbower.app pra mostrar/ocultar o painel (ele volta minimizado num botão ⚡)

## uso
- **Código**: escaneia a página atrás de `{"status":1,"code":"090075","all_codes":[...]}`. 1 clique copia.
- **Gmail**: abaixo do código. 1 clique copia.
- **Url**: 2 cliques no input lê a área de transferência (ou Enter com o valor digitado) e processa **1 a 4** conjuntos `GMAIL----LINK`:
  - um por linha, ou
  - concatenados sem separador (reconhece onde cada link termina pelo tamanho do token `?s=` repetido nos demais conjuntos colados).
  - gmail inválido, link fora do domínio, caminho diferente de `/api/mail/getCodeBySignature`, duplicata exata ou mais de 4 conjuntos → mensagem de erro no painel, nada é aberto.
- **Abertura**: 1 conjunto abre na própria aba. 2+ conjuntos: a 1ª aba vira a página 1, e a extensão chama a API nativa `chrome.tabs.createSplit` (Chrome 155+) pra abrir as demais **em divisão de abas real**, sempre em primeiro plano. Com 3-4 conjuntos, como o Chrome só divide 2 por vez, a extensão abre uma segunda janela (também com split nativo dentro dela) e posiciona as duas janelas lado a lado pra ficarem todas visíveis ao mesmo tempo — isso é avisado no painel, não é passado como "nativo" por engano. Em Chrome sem essa API (<155), cai para janelas lado a lado de verdade (não abas soltas) e avisa que não é a divisão nativa.
- **Atualizar**: intervalo mínimo agora é **1 segundo** (por conjunto, independente entre os Gmail+link monitorados). Botão Iniciar/Parar liga o auto-reload; estado persiste em `chrome.storage.local`.
- **ATUALIZAR AGORA**: ao lado do Iniciar. Recarrega na hora todas as páginas do conjunto atual, sem parar nem alterar o timer configurado. Clique repetido rápido é absorvido (debounce ~700ms) pra não disparar reloads duplicados/conflitantes.

## arquitetura
- `parser.js`: único lugar que decide domínio permitido e como separar `GMAIL----LINK` (1 a 4 conjuntos, por linha ou concatenados). Compartilhado por background e content script.
- `background.js`: dono da sessão multi-aba (`chrome.storage.local["sb_session"]`), abre/organiza as abas/janelas, confirma o split via `tab.splitViewId`, atualiza tudo sob pedido.
- `content.js`: UI do painel + scan de código. Quando a aba faz parte de uma sessão multi-conjunto, o timer e os controles ficam sincronizados entre as abas via `chrome.storage.onChanged` (iniciar/parar/mudar intervalo em qualquer uma aplica em todas); cada aba recarrega a si mesma no seu próprio ciclo.

## limitação conhecida do Chrome
A API `tabs.createSplit` (Chrome 155+) só junta **2** abas por split view. Não existe split nativo de 3 ou 4 páginas no Chrome hoje. Por isso 3-4 conjuntos usam 2 janelas (cada uma com split nativo de 2) lado a lado — é a melhor aproximação real disponível, não uma simulação.
