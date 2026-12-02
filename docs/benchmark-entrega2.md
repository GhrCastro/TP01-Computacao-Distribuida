# Benchmark de desempenho | Entrega 2

O script compara **o mesmo analisador determinístico** em dois modos: sequencial (chamada direta, uma máquina) e distribuído (cliente gRPC envia ao líder e espera o resultado completo). Usa as mesmas linhas, compara todos os diagnósticos por conteúdo e quantidade, e só emite resultados se forem equivalentes. IDs de execução/worker e timestamps de Lamport são metadados e não entram na igualdade.

## Teste rápido local

    python -m pip install -e '.[dev]'
    python scripts/benchmark_entrega2.py --local-smoke --repeats 3 --min-workers 2

Isso usa coordenador e workers reais via gRPC em portas de loopback, todos no **mesmo processo e na mesma máquina**. Valida o fluxo e a janela de medição; não é evidência de execução em máquinas diferentes, nem deve ser apresentado como medição de escalabilidade.

## Experimento contra um cluster já iniciado

1. Suba o cluster da entrega. Para Docker Compose no mesmo host, espere a eleição e use o líder (normalmente 127.0.0.1:50051). Para duas ou mais máquinas na LAN, configure endereços alcançáveis em todas as máquinas, execute a mesma revisão e preencha no relatório o mapa de onde cada processo rodou.
2. Execute o script no mesmo cliente durante todas as repetições:

    python scripts/benchmark_entrega2.py --coordinator 127.0.0.1:50051 --layout single-host --input-copies 20 --warmups 2 --repeats 10 --min-workers 2 --output resultados-1host.json

3. Em um cluster validado em hosts distintos, use o endereço do líder na LAN e troque para --layout multi-host. O rótulo descreve o que o operador declarou, não uma comprovação da topologia pelo script. Não use logs reais com segredos; professor/testadores devem poder reproduzir com entradas sintéticas.

As duas medidas excluem leitura do arquivo, inicialização dos serviços e a verificação de igualdade. O sequencial mede uma chamada ao analisador local. O distribuído mede o caminho **fim a fim**, incluindo serialização da solicitação, envio, fila, análise, agregação, RPCs, consultas de status e atraso de polling. O canal do cliente é criado antes das medições; o processo não é reiniciado por amostra. A ordem alterna de rodada a rodada, os aquecimentos são descartados e são informados tempos brutos, medianas e speedup (mediana sequencial / mediana distribuída). Valores abaixo de 1 são válidos e indicam que a execução local foi mais rápida no cenário medido.

## O que registrar no relatório

- Hash SHA-256 da entrada retornado no JSON, quantidade de linhas/cópias, commit, CPUs/memória, SO, versão Python, tamanho de lote, workers configurados e topologia real.
- Rode pequenos e médios arquivos sem alterar simultaneamente a topologia, além de uma configuração com menos workers se o grupo quiser investigar a escala. Evite cargas cujo envio/resposta superem os limites definidos pelo gRPC. Fixe o intervalo de polling; para cargas muito rápidas ele pode dominar.
- Informe tempo sequencial e distribuído em cada configuração e explique o custo de comunicação, sobretudo quando não há ganho. O campo workers_with_findings identifica workers que retornaram diagnósticos; lotes sem diagnósticos não são contabilizados nessa métrica.
- Se comparar contêineres num mesmo computador, declare isso. Se o requisito de demonstração em LAN não tiver sido validado, não marque o ensaio como multi-host. Não há promessa de speedup na ferramenta.
