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

## Reaproveitamento de conexões e lotes adaptativos

O coordenador faz fork/join: divide as linhas em lotes independentes, distribui para os workers e reúne todos os resultados. A partir desta otimização, reutiliza um canal gRPC por worker. Com `--batch-size auto`, calcula o tamanho do lote para cerca de quatro lotes por worker, limitado a 3–256 linhas. Um número explícito mantém a configuração anterior. A configuração padrão do Compose continua servindo à demonstração de falhas; para medir sem atraso artificial, inicie um cluster isolado com:

    DEBUGMESH_BATCH_SIZE=auto DEBUGMESH_WORKER_DELAY=0 docker compose up --build -d

### Medição preliminar (uma máquina)

Um coordenador e dois workers em processos distintos, todos em loopback e sem atraso artificial. A entrada foi `samples/ci_pipeline.log` repetida 20, 200 ou 500 vezes, com dois aquecimentos e sete repetições por configuração. O cliente consultou o status a cada 1 ms. Os dois workers produziram achados, e todos os diagnósticos foram equivalentes ao sequencial. Tempos em ms, mediana de ponta a ponta.

| Linhas | Sequencial | gRPC anterior, lote 12 | Canal reutilizado, lote 12 | Canal reutilizado, lote auto |
|---:|---:|---:|---:|---:|
| 240 | 1,73 | 16,18 | 12,56 | 8,98 |
| 2.400 | 17,84 | 150,19 | 127,77 | 27,97 |
| 6.000 | 43,57 | 367,74 | 295,88 | 56,05 |

A coluna sequencial é da execução da variante auto. Com 6.000 linhas, a rota distribuída ficou 6,56× mais rápida que a rota distribuída anterior, mas ainda 1,29× mais lenta que o sequencial. A medição não comprova speedup em LAN. Nesse analisador barato, serialização, transporte, escalonamento e polling pesam; a distribuição se justifica principalmente pela reatribuição após falha de worker e pela capacidade de espalhar processamento. Logs que já estão em várias máquinas ou análises mais pesadas são cenários a testar, não ganhos já demonstrados.

Parar no primeiro resultado não preserva o contrato da análise completa: os lotes contêm linhas distintas e podem produzir diagnósticos diferentes. Um modo de triagem poderia retornar o primeiro achado crítico e cancelar cooperativamente o trabalho restante, mas seria uma métrica separada de tempo até o primeiro achado, não um speedup do mesmo resultado.

## Validação automatizada da segunda entrega

O GitHub Actions executa o benchmark contra dois coordenadores e três workers em Docker Compose, com atraso artificial zero e lotes adaptativos. São coletadas cargas de 240, 2.400 e 6.000 linhas, com duas rodadas de aquecimento e sete medições, no mesmo host. Os JSONs, informações da máquina e logs ficam no artefato `entrega2-benchmark`. Não há limiar obrigatório de speedup; o CI exige equivalência semântica dos diagnósticos e pelo menos dois workers observados. A comparação não mede escalabilidade entre máquinas físicas.

## Resultados coletados — CI da Entrega 2

[Execução 49191502831](https://github.com/GhrCastro/TP01-Computacao-Distribuida/actions/runs/49191502831), [artefato benchmark](https://github.com/GhrCastro/TP01-Computacao-Distribuida/actions/runs/49191502831/artifacts/16708592459). Commit `7662a8ce3e73a83d44ead0de72daf0982c34487a`; um host Linux x86-64 (runner GitHub), Python 3.12.16, gRPC 1.86.0, dois coordenadores e três workers em Compose, lotes adaptativos, atraso zero, polling de 1 ms, dois aquecimentos e sete medições por carga. SHA-256 do arquivo-base: `69835eae8df31c39993c2d6f8ec32562a4011ab252a8dc98d0a972e973df57f5`. CPU e RAM do runner e amostras brutas estão no artefato.

| Linhas | Mediana sequencial (ms) | Mediana distribuída (ms) | Speedup |
|---:|---:|---:|---:|
| 240 | 1,444 | 11,133 | 0,130 |
| 2.400 | 14,158 | 22,280 | 0,635 |
| 6.000 | 35,135 | 48,074 | 0,731 |

Todos os diagnósticos coincidiram em todas as rodadas; o requisito de pelo menos dois workers observados também foi satisfeito. As medidas incluem comunicação e coordenação e não demonstram ganho de velocidade sobre o sequencial nem execução em máquinas físicas distintas. A análise de desempenho está concluída para esta topologia de teste, aceita para demonstração em Docker conforme registro da primeira entrega.
