# Portal de Inventario (prototipo)

Dashboard que junta inventario do **Microsoft Intune** (hardware, compliance,
usuario) com **Vicarius vRx** (risco, vulnerabilidades, patch status) num
unico lugar, em vez de reconstruir um sistema de agentes do zero (como o
OCS Inventory NG faz). A ideia: voces ja pagam por Intune e Vicarius para
coletar esses dados nas maquinas -- este portal so consome o que ja existe.

Estado atual: **prototipo funcional com dados de exemplo** (mock), com cache
+ atualizacao quase em tempo real, autenticacao Entra ID (opcional/pronta
pra ligar) e acoes basicas no dispositivo. Ele roda sem nenhuma credencial.
Quando estiver pronto pra conectar aos dados reais, basta preencher o `.env`
(ver abaixo) que o backend passa a chamar as APIs de verdade automaticamente
-- nenhum codigo precisa mudar.

## Estrutura

```
inventory-portal/
  backend/
    app.py                  API REST (FastAPI): cache + SSE + rotas + acoes
    cache.py                 Cache em memoria + scheduler de refresh em background
    auth.py                  Validacao do login Entra ID (SSO) da API
    models.py                Modelo unico de dispositivo (inclui impressoras instaladas)
    alerts.py                 Motor de regras de alertas
    printer_reports.py        Store (arquivo JSON) dos relatorios de impressoras instaladas
    connectors/
      intune.py               Le sample_data OU chama Microsoft Graph (+ acoes: sync/remediacao)
      vicarius.py             Le sample_data OU chama a API do Vicarius vRx
      signals.py               Sinais usados pelo motor de alertas (mock ate integrar cada fonte)
    sample_data/              Dados de exemplo (6 maquinas fake + relatorios de impressoras)
    requirements.txt
  scripts/
    Get-InstalledPrinters.ps1 Descobre impressoras instaladas em cada maquina e reporta pro backend
  frontend/
    index.html               Dashboard HTML/JS puro (sem build step), com stream ao vivo e paginacao
  REMOTE_ACCESS.md            Decisao e arquitetura do acesso remoto (MeshCentral)
  .env.example
```

## Rodando localmente (com dados de exemplo)

```bash
cd backend
pip install -r requirements.txt
uvicorn app:app --reload --port 8000
```

Depois sirva `frontend/index.html` por HTTP (ex: `python -m http.server 8090`
dentro de `frontend/`, ou qualquer servidor estatico) -- nao abra o arquivo
direto como `file://`, porque a leitura do stream ao vivo (`fetch` +
`ReadableStream`) e mais confiavel servida via HTTP. Ele busca os dados em
`http://localhost:8000` por padrao (ver `API_BASE` no topo do `<script>`).

## Quase tempo real: cache + Server-Sent Events

Antes, cada request a `/api/devices` chamava Intune e Vicarius do zero
(lento, e arriscava rate limit se o frontend desse refresh com frequencia).
Agora:

- `backend/cache.py` mantem os dados em memoria, atualizados por um
  scheduler em background a cada `REFRESH_INTERVAL_SECONDS` (`.env`,
  padrao 20s). `/api/devices` e `/api/alerts` leem esse cache -- resposta
  instantanea, sem chamar Graph/Vicarius por requisicao.
- `GET /api/stream` (Server-Sent Events) manda o snapshot atual assim que
  conecta, e um novo assim que cada ciclo de refresh termina -- e o que da
  o efeito de tempo real no frontend, sem precisar de websocket/fila/Redis.
  O frontend le esse stream via `fetch` + `ReadableStream` (nao o
  `EventSource` nativo do navegador, que nao deixa mandar o header
  `Authorization` -- e essa rota exige login como as outras).
- Botao "Atualizar agora" no topo do frontend chama `POST /api/refresh`,
  que forca um ciclo imediato (o resultado chega pelo proprio stream).
- Se a conexao do stream cair (rede, restart do backend), o frontend
  reconecta sozinho com backoff (2s -> 15s), mostrando "reconectando..."
  no indicador de status.

Isso resolve os dois itens "cache/scheduler" e "quase tempo real" da lista
de proximos passos anterior. Pra reduzir ainda mais a latencia, so diminuir
`REFRESH_INTERVAL_SECONDS` -- o limite real e o rate limit do Graph/Vicarius,
nao o backend em si.

## Conectando aos dados reais

Copie `.env.example` para `.env` dentro de `inventory-portal/` e preencha:

### Intune (Microsoft Graph)
1. Entra ID > App registrations > New registration.
2. API permissions > Microsoft Graph > Application permissions >
   `DeviceManagementManagedDevices.Read.All` > Grant admin consent.
3. Certificates & secrets > gere um Client secret.
4. Preencha `INTUNE_TENANT_ID`, `INTUNE_CLIENT_ID`, `INTUNE_CLIENT_SECRET`.

### Vicarius vRx
1. No vRx: Settings > API Keys > gere uma chave.
2. Preencha `VICARIUS_BASE_URL` e `VICARIUS_API_KEY`.
3. **Atencao:** o endpoint usado em `connectors/vicarius.py`
   (`/api/v1/assets`) e um palpite razoavel, mas o path exato pode variar
   conforme a versao/plano do vRx de voces. Confira a API reference da
   conta e ajuste a funcao `_fetch_from_api()`.

Depois disso, defina `USE_MOCK_DATA=false` (ou simplesmente preencha as
credenciais -- o backend detecta sozinho e para de usar os dados de
exemplo assim que achar um client secret / API key configurado).

## Login (Entra ID SSO) da API do portal

Isso e diferente das credenciais do Intune/Vicarius acima: aquelas sao o
**backend chamando outra API**; isto e a **pessoa logando no portal**. O
codigo (`backend/auth.py` + bloco `AUTH_CONFIG` no topo do
`frontend/index.html`) ja esta pronto; falta so a parte que so o time de
infra consegue fazer no Azure Portal (eu nao tenho acesso ao tenant da
Unicred pra criar isso):

1. Entra ID > App registrations > New registration -- "Portal UniControl".
2. Expose an API > Add a scope (ex: `access_as_user`).
3. Enterprise Applications > (o mesmo app) > Properties > **"Assignment
   required = Yes"**, depois Users and groups > atribuir o grupo de
   seguranca autorizado (**so TI central e Gestao**, mesma decisao ja
   registrada acima e em `REMOTE_ACCESS.md` pro MeshCentral). Isso sozinho
   ja restringe quem consegue logar, sem precisar de logica de grupo no
   codigo.
4. (Opcional) Token configuration > Add groups claim, se tambem quiser
   validar o grupo dentro do proprio token (`AUTH_REQUIRED_GROUP_ID`).
5. Preencher no `.env` do backend: `AUTH_TENANT_ID` e `AUTH_API_CLIENT_ID`
   (Application ID do app criado no passo 1).
6. Preencher `AUTH_CONFIG` no topo do `<script>` de `frontend/index.html`
   (`clientId`, `tenantId`, `apiScope`) e trocar `enabled: false` para
   `enabled: true`.

Enquanto essas duas pontas (backend `.env` e `AUTH_CONFIG` do frontend) nao
estiverem preenchidas, a API continua respondendo sem exigir login -- mesmo
comportamento do prototipo original, pra nao travar quem esta testando
localmente.

**Nota sobre a biblioteca de login (MSAL.js):** o frontend carrega
`msal-browser` via CDN (`alcdn.msauth.net`). Como a decisao de rede do
portal e acesso **somente interno/VPN** (ver secao abaixo), confirme com o
time de infra se esse dominio tem saida liberada; se nao tiver, baixe o
arquivo `msal-browser.min.js` uma vez e sirva ele localmente junto do resto
do frontend, trocando o `src` da tag `<script>`.

## Acoes no dispositivo

Na tela de detalhe, dispositivos com origem Intune (`sources` inclui
`"intune"`) ganham dois botoes:

- **Sincronizar agora** -- chama `POST /api/devices/{id}/actions/sync`, que
  aciona `syncDevice` no Graph. Acao real e documentada oficialmente pela
  Microsoft.
- **Rodar rotina de limpeza** -- chama `POST /api/devices/{id}/actions/remediation`,
  que tenta rodar a Proactive Remediation configurada em
  `INTUNE_CLEANUP_REMEDIATION_ID` (o `Remediate.ps1` citado nas notas do
  projeto). **Atencao:** ao contrario do sync, nao ha hoje um endpoint
  publico do Graph documentado e estavel pra "rodar agora" uma remediation
  especifica num device especifico -- o endpoint usado em
  `connectors/intune.py::run_remediation()` e um palpite razoavel (mesmo
  padrao de aviso ja usado no conector do Vicarius). Confirme contra a
  documentacao mais recente do Graph beta antes de confiar nessa acao em
  producao.

Em modo mock (ou sem `INTUNE_CLEANUP_REMEDIATION_ID` configurado), as duas
acoes retornam `"status": "simulado"` sem fazer nenhuma chamada real.

## Profundidade de hardware e software

- **Software**: `installed_apps` junta o `detectedApps` do Intune com o
  `installedApps` do Vicarius, deduplicado por string exata. Na pratica,
  os dois lados as vezes nomeiam o mesmo app de forma diferente (ex:
  "Chrome 118" vs "Google Chrome 118.0") e aparecem como duas entradas.
  Resolver isso direito exige normalizacao/fuzzy matching -- deixado como
  proximo passo, nao vale a complexidade ainda num prototipo.
- **Hardware (CPU/RAM/BIOS)**: o Graph API classico nao expoe isso. O
  conector tenta o endpoint beta `deviceInventories` (Intune Device
  Inventory, hoje limitado a Windows 11) e retorna `None` quando
  indisponivel -- o que vai acontecer com frequencia ate a Microsoft
  expandir essa cobertura. Alternativa mais confiavel no curto prazo: um
  script de deteccao via Intune que grava CPU/RAM/BIOS como Extension
  Attribute, que ai o conector le em vez do endpoint beta.

## Alertas

Motor de regras em `backend/alerts.py`, exposto em `GET /api/alerts`
(lista os alertas disparados agora) e `GET /api/alerts/rules` (catalogo
das regras). O frontend mostra um painel "Alertas" no topo da pagina,
com uma tag indicando se o dado por tras da regra e real hoje ou
simulado ate uma integracao futura:

| Regra | Acao | Fonte de dado |
|---|---|---|
| Disco abaixo de 15% | Abre chamado | **Real hoje** -- Intune (total/free storage) |
| Notebook sem BitLocker | Abre chamado | **Real hoje** -- Intune (encryption/compliance) |
| Offline ha mais de 30 min | Notifica | Simulado -- fica real quando o MeshCentral entrar no ar (status de conexao do agente) |
| Servico NDD parado | Notifica | Simulado -- fica real com um Intune Remediation checando o servico (mesmo padrao do `Remediate.ps1` que ja fizemos) |
| CPU acima de 90% por 10 min | Notifica | Simulado -- **sem fonte definida**; Intune nao tem telemetria continua, precisaria de Azure Monitor Agent (ou equivalente) |
| RAM acima de 95% | Notifica | Simulado -- mesma observacao do item acima |
| Backup falhou | Notifica | Simulado -- **sem fonte definida**; depende de qual ferramenta de backup a Unicred usa |
| Impressora sem toner | Notifica | Simulado -- **sem fonte definida**; precisa de Universal Print ou API/SNMP do fabricante das impressoras |
| Impressora fora da rede corporativa instalada | Notifica | **Real hoje** -- `scripts/Get-InstalledPrinters.ps1` (ver secao "Descoberta de impressoras instaladas" abaixo) |

"Abre chamado" hoje so marca o alerta com essa acao -- ainda nao chama
nenhum sistema de chamados de verdade (GLPI ou outro, a definir junto
com o restante do cenario atual). Quando isso for decidido, e so
trocar um `if` por uma chamada de webhook/API dentro de `alerts.py`.

## Descoberta de impressoras instaladas

Impressoras de rede cadastradas por IP nao cobrem um caso comum: usuario
instala uma impressora pessoal/externa (ex: impressora de casa) pelas
proprias configuracoes do Windows, fora da rede corporativa. Nenhum
inventario de rede (SNMP, Universal Print) enxerga isso -- so rodando algo
na propria maquina.

**Como funciona:**

1. `scripts/Get-InstalledPrinters.ps1` roda na maquina (via Intune Platform
   Script ou Remediation, como SYSTEM). Ele lista todas as impressoras
   instaladas (`Get-Printer`), acha o IP de cada uma (`Get-PrinterPort`) e
   classifica cada IP como rede corporativa ou nao, comparando contra as
   faixas configuradas em `$CorporateRanges` no topo do script (hoje com
   valores de exemplo -- **trocar pelas faixas reais da Unicred antes de
   usar**).
2. O script faz `POST` do resultado pra
   `POST /api/devices/report-printers`, autenticado com
   `Authorization: Bearer <PRINTER_REPORT_API_KEY>` (chave configurada via
   `.env`, ver `.env.example`; trocar por algo mais forte -- ex: token do
   Entra ID -- antes de producao).
3. O backend guarda o relatorio em
   `backend/sample_data/installed_printers_store.json`
   (`backend/printer_reports.py`), indexado por nome da maquina. **Isso e
   um arquivo JSON so pra prototipo -- em producao deveria ser uma tabela
   num banco de verdade (Postgres/SQLite)**, ja que agora o backend recebe
   dado alem de so consultar Intune/Vicarius.
4. `GET /api/devices` inclui esse relatorio em `installed_printers` de cada
   maquina, e o frontend mostra a lista na tela de detalhe, com uma tag
   vermelha "fora da rede" pra cada impressora externa.
5. A regra de alerta `impressora_externa` (ver tabela acima) dispara pra
   qualquer impressora de rede reportada com `is_corporate: false` -- essa
   ja e **dado real hoje**, assim que o script for implantado nas maquinas.

**Deploy do script:** mesmo padrao ja usado pro `Remediate.ps1` de limpeza
-- Intune > Devices > Scripts and remediations > Platform scripts,
recorrente (o proprio check-in do Intune ja define a frequencia).

## Acesso e hospedagem (decidido)

- **Hospedagem**: Azure App Service (ou Container Apps), dentro da
  assinatura Azure que a Unicred ja tem. Backend e frontend podem subir
  no mesmo App Service (frontend como estatico servido pelo proprio
  FastAPI, ou como Azure Static Web App separado).
- **Rede**: acesso **somente interno/VPN** -- nada de IP publico exposto.
  Na pratica: App Service com **VNET integration + private endpoint**,
  acessivel apenas de dentro da rede corporativa das cooperativas/UBR ou
  via VPN. Ponto a validar com o time de infra: qual VNET/subnet usar e
  se o DNS interno ja resolve nomes de App Service privados.
- **Autenticacao**: Entra ID SSO (nao criar login/senha proprio). Restrito
  a um grupo de seguranca especifico -- **so TI central e Gestao** têm
  acesso, nao TI de cada cooperativa (pode ser revisto depois se o
  publico do portal crescer). Isso se configura no App Registration como
  "Assignment required = Yes" + atribuicao do grupo na Enterprise
  Application correspondente, sem precisar de logica de permissao dentro
  do proprio codigo do portal.

## Proximos passos sugeridos (ja pra levar pro Claude Code)

Feito nesta rodada:

- ~~Cache/scheduler~~ -- `backend/cache.py`, refresh em background a cada
  `REFRESH_INTERVAL_SECONDS`.
- ~~Quase tempo real~~ -- `GET /api/stream` (SSE) + reconexao automatica no
  frontend.
- ~~Paginacao da tabela~~ -- client-side, 25 dispositivos por pagina (o
  dataset de um inventario de estacoes cabe inteiro na memoria do
  navegador; se o parque crescer pra dezenas de milhares de maquinas, ai
  sim vale trocar por paginacao real no backend via cursor).
- ~~Botao de acao no dispositivo~~ -- sync (real) + rotina de limpeza
  (best-effort, ver aviso acima).
- ~~Autenticacao Entra ID~~ -- codigo pronto (`backend/auth.py` +
  `AUTH_CONFIG` no frontend); falta so o App Registration no Azure Portal
  (passo manual, ver secao acima).
- Corrigido bug pre-existente: o campo `sources` nunca tinha sido
  declarado em `models.py::Device`, entao o rodape "Fontes:" da tela de
  detalhe sempre aparecia vazio (o pydantic descartava o campo
  silenciosamente). Agora aparece corretamente.

Ainda pendente (passos manuais que so o time de infra/seguranca da Unicred
consegue fazer, nao sao codigo):

- Criar o App Registration do Entra ID pro portal (ver secao "Login").
- Confirmar o `INTUNE_CLEANUP_REMEDIATION_ID` real e validar o endpoint
  beta de `run_remediation()` antes de habilitar essa acao em producao.
- Deploy: como e uma API + estatico, sobe facil num App Service /
  Container Apps do Azure, reaproveitando a mesma assinatura do Intune.
- Trocar o store de impressoras (arquivo JSON) por uma tabela de verdade
  se o volume de maquinas crescer.

## Por que Nosso Unicontrol? "

Ja temos dois agentes rodando (Intune + Vicarius) fazendo essa coleta de dados, podemos usar eles para conectar no nosso portal.
Construir um terceiro agente do zero seria
redundante, mais trabalho de manutencao (agente para w indows/linux/mac,
protocolo de comunicacao, servidor de coleta) e mais um software rodando
em cada endpoint. Este portal entrega a mesma experiencia de "um lugar so
pra ver o parque de maquinas" sem esse custo.
Irá ser implementado um banco de dados, para que sejam salvas informações de notas fiscais, garantia e outras informações
referentes ao valor venal e cuidados administradivos do parque de máquinas.
