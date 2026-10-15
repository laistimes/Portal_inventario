# Escopo atual: suporte por comandos em Python

A orientação atual é manter o servidor e o futuro agente em Python.
Rust pertence a outro projeto. A integração com MeshCentral e o controle de tela
não fazem parte desta entrega; as referências anteriores eram planejamento,
não implementação.

## Etapas futuras do agente

1. Cadastro e identidade individual do dispositivo, comunicação autenticada por HTTPS.
2. Heartbeat, estado de conexão e horário de coleta.
3. Métricas com timestamp e janela temporal comprovada.
4. Comandos permitidos com autorização de operador, prazo de validade e execução
   limitada; registrar solicitante, destino, saída, resultado e duração.
5. Empacotamento como serviço, piloto, atualização e desinstalação.

Não distribuir o coletor de impressoras com chave compartilhada como se fosse o
agente de produção. O endpoint desse coletor foi limitado à demonstração.

O portal desta revisão não executa comandos arbitrários e não instala software
nos computadores. A sincronização Intune é apenas uma solicitação à API do Intune.
