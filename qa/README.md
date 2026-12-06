# QA sintético do Leitor Rápido

Instale as dependências Python declaradas e execute a regressão do restart com o Python ativo no ambiente. O runner não depende de caminho de venv específico do Mac:

```sh
python -m pip install -r requirements.txt
python qa/restart_regression.py
node web/test-ask-race.mjs
npm --prefix web ci
npm --prefix web run build
```

`restart_regression.py` copia apenas o código de `app/` para um diretório temporário, gera PDFs sintéticos em memória, escolhe uma porta localhost livre e cria SQLite, cache e uploads dentro da cópia. Confirma dois reinícios reais: upload → restart → GET `/words` → pergunta factual/citação; e segundo restart → `/ask` antes de `/words`. Também verifica as duas formas de pedir assunto em português, isolamento por documento, PDF sem texto, formato incompatível e falha de extração após corromper um PDF sintético. O runner encerra o servidor e remove a cópia temporária mesmo em caso de falha. Resultados são JSON no stdout; nenhum PDF ou relatório fica no checkout.

`web/test-ask-race.mjs` exercita A→B com resposta de A atrasada após B e C→D com erro atrasado. Inspecione também o fluxo manual no navegador depois de iniciar a API com dados sintéticos: título “Buscar no PDF”, ajuda que descreve busca de palavras/trechos sem alegar entendimento semântico, link de citação abrindo a página correta, troca de documento limpando a resposta, mensagens de erro classificadas e controles do leitor. Não use a demo nem dados persistidos do projeto.

Para a inspeção ponta a ponta da UI, execute `python qa/ui_smoke_server.py`, abra a URL que ele imprime e siga a lista de verificações. Ele pré-carrega somente PDFs sintéticos numa cópia temporária; um deles é corrompido após processamento e o backend reinicia antes de servir a página para provocar falha de extração reproduzível. Pressione Ctrl-C ao terminar; API/Vite, PDFs, SQLite, cache e uploads são encerrados e removidos.

O `eval.py` e os relatórios/PDFs que já existiam em `qa/` pertencem à rodada anterior e não fazem parte do runner portátil desta rodada; não os use para reproduzir os checks novos porque esse runner legado grava fixtures e relatórios em `qa/` e requer API em execução.
