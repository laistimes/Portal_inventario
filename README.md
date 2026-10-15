# Portal UniControl — Python

Portal de inventário com FastAPI e painel HTML/JavaScript. Esta revisão corrige a
separação entre demonstração e produção, alertas, controle de acesso e apresentação
dos resultados. O agente próprio e o suporte por comandos ainda não existem.

## Executar a demonstração local

Requer Python 3.12. No Windows, a partir da pasta do projeto:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir backend --host 127.0.0.1 --port 8000
```

Em outro terminal, a partir da mesma pasta:

```powershell
.\.venv\Scripts\python.exe -m http.server 8090 --bind 127.0.0.1 --directory frontend
```

Abra http://localhost:8090. O modo padrão é demonstração, sem login, sem chamadas
aos fornecedores e sem execução de ações reais, mesmo se houver credenciais no ambiente.
Os dados de exemplo não representam computadores da empresa.

## O que está implementado

- Inventário, busca, filtros, paginação e detalhes.
- Cache e envio de snapshots ao navegador por SSE.
- Consulta Intune de dispositivos e aplicativos, incluindo paginação.
- Solicitação de sincronização Intune com permissão de operador.
- Alertas exibidos no painel, com identificação da origem dos dados.
- Login Entra ID no servidor e inicialização assíncrona MSAL no painel.
- Registro de solicitações de sincronização no log do servidor (não substitui
  auditoria persistente com retenção e proteção).
- Recepção de relatórios de impressoras apenas para teste, com validação e SQLite.
  O painel de demonstração mantém os exemplos fixos; os relatórios de teste ficam
  no banco separado. A coleta em produção permanece bloqueada até ter identidade
  por dispositivo, em vez de uma chave compartilhada.

## O que permanece pendente

- Agente Python instalado como serviço, identificação segura, heartbeat,
  métricas, atualização e desinstalação.
- Fila e execução de comandos, limites, aprovação conforme política e auditoria.
- Fontes reais de CPU/RAM, presença online, BitLocker, serviço NDD, backup e toner.
- Mapeamento verificado da API Vicarius, incluindo autenticação, campos e paginação.
- CPU/RAM/BIOS do inventário estendido Intune: retornam indisponível, sem chamada
  a endpoint presumido.
- Rotina de limpeza: bloqueada com HTTP 501 até validar a integração.
- Abertura automática de chamados, notificações externas e histórico dos alertas.
- Validação com o tenant real, teste de carga, revisão de dependências e implantação.
  Esta revisão não certifica o sistema para produção.

## Regras e origem dos dados

Disco abaixo de 15%, RAM acima de 95%, serviço parado, backup com falha, toner baixo,
BitLocker desabilitado em Windows e impressoras externas geram registros no painel.
O campo action é exibir_no_painel: não significa que um chamado foi aberto.

- CPU exige leitura acima de 90%, duração contínua informada pelo coletor de pelo
  menos 600 segundos e amostra com no máximo 120 segundos. Não se infere duração
  repetindo a mesma leitura. Sem coletor, esta regra não tem dados reais.
- RAM também exige timestamp recente.
- Offline exige online=false e last_seen válido, com fuso horário, há mais de
  1800 segundos. Datas ausentes, inválidas ou futuras não geram o alerta.
- O rótulo real/simulado depende da origem da observação, não da disponibilidade
  teórica de uma API. Produção nunca carrega fixtures como fallback.
- As métricas antigas das fixtures não geram alertas de CPU/RAM recentes.
- A hora exibida é a consulta do portal. Ela não representa a hora de coleta no
  computador; consulte também o último sync do dispositivo.

## Preparação da produção

1. Configure HTTPS, origens CORS explícitas e USE_MOCK_DATA=false.
2. Preencha credenciais Intune e AUTH_TENANT_ID, AUTH_API_CLIENT_ID,
   AUTH_REQUIRED_GROUP_ID. A aplicação recusa iniciar com configuração incompleta.
3. No Entra ID, exponha o escopo access_as_user, configure a emissão de tokens v2
   e a claim groups. Atribua acesso apenas ao grupo autorizado. Tokens sem o
   escopo ou o grupo exigidos são recusados; group overage não é resolvido nesta versão.
4. AUTH_OPERATOR_GROUP_ID autoriza sincronização e atualização manual. Sem esse
   grupo, usuários autorizados têm somente leitura. Operadores também precisam
   pertencer ao grupo de acesso.
5. Configure API_BASE e AUTH_CONFIG em frontend/app.js e registre a URL de retorno
   do painel. A autenticação do backend é independente da configuração do painel.
6. Para leitura Intune, conceda DeviceManagementManagedDevices.Read.All. A ação
   syncDevice exige DeviceManagementManagedDevices.PrivilegedOperations.All,
   com consentimento administrativo. A interface mostra solicitação enviada,
   sem afirmar que o dispositivo concluiu a ação.
7. Mantenha VICARIUS_ENABLED=false até conferir o contrato real. Para ativar,
   preencha URL HTTPS, chave e caminho. O adaptador atual espera data como lista
   e assetId/hostname por ativo; isso precisa ser ajustado à resposta da conta.
8. Inicie um único worker. Cache em memória não é compartilhado entre processos.
   Configure captura e retenção dos logs; esta versão não oferece auditoria durável.

Falhas das fontes preservam o último snapshot válido e aparecem no painel e em
/api/health. Uma falha impede a atualização conjunta das fontes; não há isolamento
por fornecedor nesta versão. O inventário de aplicativos ainda faz consultas por
dispositivo, exigindo teste de capacidade e estratégia de rate limit antes de escala.

## Estrutura

- backend/app.py: rotas, montagem dos dados e stream.
- backend/settings.py: modos e validação de configuração.
- backend/auth.py: login, escopo, grupo de acesso e grupo operador.
- backend/alerts.py: avaliação das regras.
- backend/cache.py: atualização, preservação do último resultado e falhas.
- backend/connectors/: Intune, Vicarius e sinais ainda simulados.
- backend/printer_reports.py: armazenamento SQLite dos relatórios de teste.
- frontend/app.js: painel; dados externos inseridos como texto, sem HTML dinâmico.
- tests/: regressões de alertas, autorização, erros e integração em demonstração.

## Testes

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node --test tests/frontend.test.cjs
```

Os testes não consultam máquinas ou contas reais. Não inclua .env, banco, logs ou
.venv em pacotes de entrega.

Base desta revisão: ad3500447f61c2083fce0b24bd5ba40a09302669.
