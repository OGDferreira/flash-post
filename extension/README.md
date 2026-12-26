# Flash Post — painel flutuante

extensão chrome (MV3), sem build, sem deps.

## instalar
1. `chrome://extensions`
2. ativa "Modo do desenvolvedor"
3. "Carregar sem compactação" → aponta pra pasta `extension/`
4. clica no ícone da extensão em qualquer página pra mostrar/ocultar o painel (ele volta minimizado num botão ⚡ no canto)

## uso
- **Código**: a extensão escaneia o texto/html da página atrás do padrão `{"status":1,"code":"090075","all_codes":["090075"]}` e mostra o primeiro código achado (o mais recente). 1 clique copia.
- **Gmail**: fica logo abaixo do código. populado quando você cola o combo `email----url` no campo Url. 1 clique copia.
- **Url**: 2 cliques no input lê a área de transferência, separa em `email----resto`, prefixa `https://` se faltar esquema e navega pra lá automaticamente. Enter também navega com o valor atual do campo.
- **Configuração do atualizar**: define os segundos, botão alterna Iniciar/Parar. Contagem regressiva visível; ao zerar, recarrega a página sozinha e continua o ciclo (estado persiste em `chrome.storage.local`, sobrevive a reload e navegação).

mínimo de 3s no intervalo pra não entrar em loop de reload.
