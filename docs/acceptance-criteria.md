# Critérios de aceite — Leitor Rápido

- O modo opcional permite fazer perguntas sobre o PDF selecionado e preserva o fluxo atual quando não está ativo.
- Respostas com evidência incluem trecho de apoio e número da página a partir de 1; a citação é clicável e abre a página correspondente.
- Quando o documento não sustenta uma resposta, o sistema informa: “não encontrei evidência no documento”.
- PDFs sem texto não geram respostas inventadas; a limitação é apresentada de forma clara. OCR e login ficam fora do piloto.
- Ao trocar de documento, respostas e evidências do documento anterior não aparecem no novo contexto.
- A validação usa 3 PDFs sintéticos e 24 casos: 16 respondíveis com página esperada e 8 sem evidência; casos reservados não entram no ajuste e são usados na avaliação final.
- O relatório registra acerto de página e abstenção com denominadores, latência p50/p95 e falhas observadas, sem estimativas apresentadas como medições.
- Se houver implementação semântica local sem API, ela é comparada com o baseline lexical na mesma amostra; caso contrário, a comparação fica explicitamente pendente e o baseline é entregue primeiro.
