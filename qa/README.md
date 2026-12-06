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
