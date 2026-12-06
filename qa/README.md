# QA sintético do endpoint de perguntas

Requer Python 3.10+ e as dependências do projeto. Execute na raiz do piloto com a API local ativa:

```sh
python -m venv qa/.venv
qa/.venv/bin/pip install -r requirements.txt
qa/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
# em outro terminal
qa/.venv/bin/python qa/eval.py
qa/.venv/bin/python qa/eval.py --final
```

O runner gera `atlas.pdf`, `bruma.pdf`, `mosaico.pdf` e `sem_texto.pdf` (PDFs artificiais com texto ou sem camada textual), faz upload apenas desses arquivos e grava `report.json`. Os casos 1–20 são desenvolvimento (16 respondíveis e 4 sem evidência). Os quatro casos 21–24 são holdouts sem evidência e só entram com `--final`; não use seus resultados para ajuste. A execução final soma 16 casos respondíveis e 8 sem evidência. `report.json` é sobrescrito a cada execução. Latência é medida localmente no cliente, incluindo HTTP, em milissegundos; p95 usa interpolação linear. Não há limpeza automática dos uploads da API, que grava os arquivos no diretório de uploads e registra documentos no armazenamento local.

O script compara somente o baseline lexical implementado. Comparação semântica pendente: não há segunda implementação local de embeddings/semântica no escopo, e chamadas externas estão vedadas.

## Regressão de restart e UI

Com o venv pronto, execute `qa/.venv314/bin/python3.14 qa/regression.py`. O runner cria uma cópia descartável de `app/` e `web/` em `qa/disposable-regression-*`, com diretórios de dados/cache/uploads novos. Faz upload somente das fixtures sintéticas, executa dois reinícios reais do backend, roda a matriz 16 respondíveis/8 sem evidência e inicia API/Vite em portas livres locais. As dependências web são ligadas por symlink somente para leitura; o cache Vite fica dentro da cópia descartável. Os resultados de API ficam em `regression-report.json`; o processo termina deixando os dois serviços ativos para inspeção no navegador e imprime URL/portas e PIDs.

No navegador privado, confirme upload sintético, pergunta, resposta/citação, clique na citação e página indicada; selecione outro PDF e confirme que resposta/citação antigas desaparecem; use `Reproduzir` e confirme que o controle vira `Pausar`. Verifique as mensagens de erro para PDF sem texto, formato não compatível, extração falha e serviço indisponível. Registre o resultado manual em `browser-e2e.json`. Encerre apenas os PIDs listados em `regression-report.json` quando acabar; não toque em serviços de fora da cópia descartável. Os casos 21–24 são holdout de abstenção e só são reportados, nunca usados para ajuste.
