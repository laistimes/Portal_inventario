# Acesso remoto — nota para continuar no Claude Code

Este documento existe pra nao perder o contexto da decisao quando esse
projeto for aberto no Claude Code. O pedido original foi: adicionar uma
parte de acesso remoto ao portal, "como o Quick Assist da Microsoft, mas
sem usar ele, criar um proprio acesso remoto".

## Por que isso e diferente do resto do portal

O portal de inventario (Intune + Vicarius) e so leitura de API — baixo
risco. Acesso remoto e controle de tela em maquinas de producao de um
banco e outra categoria de projeto: envolve captura de tela, injecao de
input, transporte criptografado, travessia de NAT/relay, fluxo de
consentimento na maquina remota e auditoria de sessao. Construir isso do
zero equivale a construir um TeamViewer/AnyDesk proprio, com toda a
superficie de ataque que isso implica. Nao e um item de escopo pequeno —
merece uma decisao deliberada, de preferencia com o time de seguranca
envolvido, antes de comecar a implementar.

## Opcoes avaliadas (ainda em aberto)

1. **Intune Remote Help** (Microsoft) — a resposta oficial da Microsoft
   ao Quick Assist "de verdade": RBAC, integracao com identidade do Entra
   ID, acesso nao assistido, log de auditoria completo. Hoje e add-on
   pago (avulso ou via Intune Suite); a partir de meados de 2026 passa a
   vir incluso no M365 E3 — vale checar a licenca da Unicred antes de
   decidir.
   Docs: https://learn.microsoft.com/en-us/intune/remote-help/

2. **MeshCentral** — open source (Apache 2.0), self-hosted, sem
   telemetria pra terceiros, sem custo por usuario. Cobre remote desktop,
   terminal remoto, transferencia de arquivo, Wake-on-LAN, **e ja traz
   inventario de hardware/software por agente** — ou seja, pode inclusive
   substituir/absorver parte do que construimos no portal, nao so
   complementar. Precisa hospedar o servidor (Node.js + MongoDB ou NeDB)
   e instalar um agente leve nas maquinas.
   Repo: https://github.com/Ylianst/MeshCentral

3. **Construir do zero** — so faz sentido se as duas opcoes acima nao
   servirem por algum motivo especifico (ex: exigencia regulatoria que
   nenhuma delas atende). Antes de ir por esse caminho, mapear com
   seguranca da informacao: protocolo de transporte, biblioteca de
   criptografia, modelo de consentimento/notificacao ao usuario final,
   retencao e protecao dos logs de sessao, e quem vai manter isso
   atualizado contra vulnerabilidades no longo prazo.

## Decisao (atualizada)

**MeshCentral foi escolhido.** Motivo: cobre remote desktop + inventario
num produto so, open source, maduro, sem custo por usuario, e sem enviar
dado nenhum pra fora da infraestrutura da Unicred (self-hosted).

## Arquitetura

```
Tecnico (navegador)              MeshCentral Server                Maquina do cliente
      |  HTTPS/WSS                 (self-hosted,                   (endpoint gerenciado)
      | ------------------------->  mesma VNET interna    <------------------ |
      |                             do portal UniControl)         MeshAgent  |
      |                                    |                      instalado  |
      |                             MongoDB / NeDB                via Intune |
```

- **Servidor MeshCentral**: uma VM (ou Container Instance) pequena, Node.js
  + MongoDB (ou NeDB pra ate ~mil dispositivos, mais simples de manter),
  dentro da mesma VNET interna definida pro portal UniControl -- mesmo
  padrao de acesso (**so rede interna/VPN, sem IP publico**). Faz sentido
  literalmente rodar ao lado do portal, ja que a decisao de rede/acesso e
  a mesma.
- **Agente (MeshAgent)**: um executavel leve que fica rodando como
  servico em cada maquina, mantendo conexao permanente (outbound) com o
  servidor. Nao precisa abrir porta nenhuma no firewall do cliente --
  a conexao sempre parte do agente pro servidor.
- **Console web**: onde o tecnico entra pra ver a lista de maquinas e
  abrir uma sessao. O MeshCentral tem login proprio, mas da pra integrar
  com Entra ID via SAML/OIDC -- recomendado, pra nao criar mais uma base
  de senha separada, seguindo a mesma logica de SSO que ja decidimos pro
  portal UniControl.

## Como funciona o acesso a maquina do cliente, na pratica

1. O tecnico abre o console do MeshCentral (URL interna) e faz login
   (via Entra ID, se integrado).
2. Localiza o dispositivo na lista -- pode ser organizado nos mesmos
   grupos/tags que ja usamos no portal de inventario (por cooperativa,
   por exemplo).
3. Clica em "Desktop" (tambem existe "Terminal" pra linha de comando e
   "Files" pra transferencia de arquivo, sem precisar abrir uma sessao
   de tela cheia).
4. Aqui existem dois modos, configuraveis por dispositivo/grupo:
   - **Com consentimento**: aparece uma notificacao na tela do usuario
     perguntando se ele autoriza o acesso. Recomendado como padrao --
     mantem o usuario ciente e da transparencia ao processo, igual ao
     Quick Assist.
   - **Sem consentimento (unattended)**: conecta direto, sem perguntar
     nada pro usuario. Uteis pra manutencao fora do horario ou quando a
     maquina esta sem ninguem na frente, mas deve ser usado com criterio
     e permissao restrita (grupo pequeno de tecnicos), ja que e um acesso
     mais sensivel.
5. A sessao roda direto no navegador (nao precisa instalar nada do lado
   do tecnico), com controle total ou so visualizacao, dependendo da
   permissao configurada.
6. Toda sessao fica registrada no log de auditoria do MeshCentral --
   quem acessou, quando, qual maquina -- importante pra compliance de
   instituicao financeira.

## Como instalar o agente nas maquinas

Mesma logica que ja usamos pro script de limpeza: empacotar o MeshAgent
como **Win32 app no Intune** (o proprio MeshCentral gera um instalador
`.exe`/MSI customizado por grupo de dispositivos direto no console),
assinar a atribuicao pro grupo "Todos os dispositivos gerenciados", e
pronto -- toda maquina passa a ter o agente disponivel sem esforco de
rollout manual.

## Seguranca -- pontos a fechar antes de ir pra producao

- 2FA obrigatorio pras contas de tecnico no MeshCentral (TOTP ou chave
  de hardware -- suportado nativamente).
- Definir por politica quais grupos de maquina permitem acesso
  unattended (sem consentimento) e quais exigem consentimento sempre.
- Retencao e protecao dos logs de sessao (quem acessou o que).
- Revisar com seguranca da informacao antes do primeiro piloto -- mesmo
  sendo uma ferramenta madura e auditada pela comunidade, e uma
  ferramenta que da controle total de tela em maquinas de producao.
