# Radar Central Geopolítica

Bot editorial para o canal `@CentralGeopolitica`, em Python 3 sem dependências externas. O fluxo normal está preparado para checar a cada 15 minutos. A publicação agendada está ativada neste repositório; defina `RADAR_ENABLED=false` para pausá-la. O detector leve intercalado checa extraordinários a cada cinco minutos, sujeito ao agendamento do GitHub. Não há IA nem serviço externo.

## Estrutura

```text
.github/workflows/radar.yml  Testes, validação da conexão, baseline e agenda
bot.py                      Bot API, persistência, fila e envio
feeds.py                    RSS do Google News e índice retrospectivo do Shin
editorial.py                Regras de seleção, formato HTML e bandeiras
media/reviewed.json         Mídia aprovada manualmente, vazia por padrão
tests/test_bot.py           Testes sem token e sem rede
.gitignore                  Exclusões de arquivos locais
README.md                   Instalação e operação
```

O `state.json` é criado na primeira baseline. Não apague esse arquivo depois de ativar.

## Instalação

1. Crie um [novo repositório](https://github.com/new) que você controle. Para rodar com agenda contínua sem consumir a franquia de um repositório privado, escolha **Public** se estiver confortável em expor o código e o estado editorial. Use a branch padrão `main`. Não coloque o token no código, no README, no terminal, nas variáveis comuns ou no chat.
2. Extraia o ZIP preservando a pasta oculta `.github`. Envie os arquivos para a **raiz** do repositório, incluindo exatamente `.github/workflows/radar.yml`. Se o upload pelo navegador ignorar essa pasta, crie o arquivo pelo botão **Add file → Create new file**, com o caminho completo. Alternativa: clone o repositório, copie os arquivos descompactados para dentro dele sem sobrescrever `.git`, então rode `git add . && git commit -m "Instala o radar" && git push`.
3. Em **Settings → Secrets and variables → Actions → Secrets**, clique em **New repository secret**, nomeie `TELEGRAM_BOT_TOKEN` e cole diretamente no campo seguro. Use o bot já administrador do canal ou um bot separado para esta integração. Para este código, basta a permissão **Publicar mensagens**; não é necessário dar permissão para editar ou apagar.
4. Abra **Actions → Radar Central Geopolítica → Run workflow** na branch padrão. Rode **checks** primeiro. Depois, rode **validate** para conferir, sem publicação, se o bot é administrador com permissão de postar no canal. Para testar a publicação primeiro em outro canal, adicione o bot como administrador do canal de teste e crie a variável `TELEGRAM_TEST_CHAT` em **Settings → Secrets and variables → Actions → Variables**, com o @ do canal ou seu ID.
5. Rode **test**. Isso envia **uma publicação real de teste** para `TELEGRAM_TEST_CHAT` ou, se ela não estiver definida, para **@CentralGeopolitica**. Confira a mensagem no Telegram e o `message_id` no resultado. Para postar só em nome do canal, mantenha **Assinar mensagens** desativado. O teste não altera a fila de notícias.
6. Rode **baseline** e confirme que terminou com sucesso **sem publicar**. Os itens que já estavam no RSS são marcados como vistos. Se um RSS estiver fora do ar, o teste falha como baseline parcial: repita antes de ativar.
7. A agenda está habilitada. Para pausar, defina `RADAR_ENABLED` como `false` em **Settings → Secrets and variables → Actions → Variables** ou desative o workflow. Para retomar, defina a variável como `true` e habilite o workflow se tiver sido desativado. Não mantenha o Muse e este radar publicando as mesmas pautas em paralelo, pois os sistemas não compartilham o histórico.

Se o GitHub bloquear a gravação do estado, verifique em **Settings → Actions → General** se a política da conta permite a permissão `contents: write` declarada pelo workflow. Confirme também se regras da branch padrão permitem o push do GitHub Actions. Não exponha o Secret nem enfraqueça regras de um projeto compartilhado para contornar isso; use um repositório dedicado.

## O que entra no canal

- O detector consulta três RSS em português e inglês. A varredura de 15 minutos adiciona duas buscas globais de diplomacia, defesa, comércio e minerais. A lista de veículos reconhecidos é maior, mas o Google News decide o que indexar. A data do RSS nunca vale como data do fato.
- Notícias brasileiras graves têm prioridade. Um comunicado do órgão competente ou dois grupos de mídia aceitos podem liberar uma notícia. Para fatos internacionais, o código exige duas fontes de grupos distintos com a mesma classificação em uma janela comum. Uma republicação de agência pode não ser identificada como tal pelo RSS; é uma proteção aproximada, não checagem jornalística perfeita.
- Até uma publicação por varredura e uma notícia normal por janela móvel de 60 minutos. Notícias normais não selecionadas não ficam na fila. Extraordinários elegíveis não entram nessa cota e saem na próxima execução disponível. Não há publicação vazia. Durante um conflito, o programa só publica fatos retrospectivos, já noticiados publicamente, e consequências confirmadas, como resgate ou reabertura. **Não transmite alertas operacionais em tempo real, posições, rotas, alvos, interceptações ou lançamentos em curso.** A visita a `sh1n.org` só contabiliza novos itens explicitamente retrospectivos; não republica relatos nem transforma uma fonte anônima em confirmação. Se a página mudar, essa contagem pode deixar de funcionar.
- Posts em PT-BR por modelos, até 600 caracteres visíveis, com bandeiras, marcação HTML e um único link de notícia. Para ataques, as bandeiras exigem atribuição explícita de país atacante e afetado; casos ambíguos e bases de terceiros ficam fora da publicação automática. Sem IA, o modelo não traduz matérias completas nem infere autoria, horário, número de vítimas ou danos.
- Identificadores de artigos e tipos de fato evitam repetições. O encadeamento usa os países na ordem atacante/afetado e a última mensagem da sequência: tipos de atualização distintos podem sair como respostas. A sequência expira após 24 h sem atualização. Incidentes distintos entre o mesmo par podem ser agrupados; para evitar postar dados incertos, o código não tenta separá-los com localizações precisas. Repetições do mesmo tipo de fato na mesma cadeia são suprimidas; resgates, evacuações e balanços isolados não saem automaticamente.
- Foto e vídeo não são adivinhados nem baixados de links externos. O padrão é texto. Para liberar mídia manualmente, coloque um JPG ou MP4 revisado em `media/` e anote em `media/reviewed.json` a chave editorial estável da alegação, o arquivo, o tipo e a relação. Exemplo para uso estritamente editorial, não um item real:

```json
{
  "diplomacia:IL:IR:cessar-fogo": {
    "reviewed": true,
    "kind": "photo",
    "file": "local.jpg",
    "relation": "landmark"
  }
}
```

Use `event` somente quando conferir autoria, data, contexto e direito de reutilização do registro do próprio fato. `landmark` adiciona uma legenda de referência. Remova a entrada após uso e não reutilize uma chave de uma notícia anterior. Em repositório público, a mídia enviada ao repositório também é pública.

## Verificação da data do fato

O radar se cala se só souber a data de publicação. Para liberar uma notícia, dois grupos devem corroborar a mesma hora explícita do fato no formato reconhecido pelo parser (por exemplo, “ocorreu em AAAA-MM-DD HH:MM UTC”), ou o editor registra a hora confirmada, em epoch UTC, e um link público auditável em `eventos-verificados.json` sob a chave do fato. Exemplo de estrutura: `{"diplomacia:IL:IR:cessar-fogo":{"event_at":0,"source_url":"https://example.invalid/registro"}}`. O valor zero é só ilustrativo e é rejeitado por estar fora das 24h. O registro editorial não substitui o filtro de fontes. Sem verificação, não há publicação. Isso é deliberadamente conservador: o filtro sem IA não reconhece todas as formas de descrever eventos e não substitui a revisão de matérias.

## Estado, segurança e falhas

O estado contém hashes de itens vistos, metadados de candidatos reduzidos e IDs de mensagens; é público em repositórios públicos. O código não grava ou imprime o token, não imprime o URL autenticado e não segue redirecionamentos em requisições ao Telegram. Em uma falha depois de reservar uma publicação, o radar **pausa para não repetir**. Para recuperar: defina `RADAR_ENABLED=false`, confira se o post existe no canal, e só então resolva a entrada `pending` no `state.json`. Se foi publicado, adicione em `facts` o par `pending.fact: pending.at`, em `chains` o par `pending.chain: {"at": pending.at, "message_id": ID_REAL}`, atualize `last_normal` para `pending.at` se `pending.normal` for verdadeiro e remova o fato de `pool`. Depois defina `pending` como `null`. Se não foi publicado e você quer permitir nova tentativa, basta limpar `pending`; confirme o canal antes. Reative apenas depois de salvar. Isso não é garantia de entrega exatamente uma vez: as gravações no Git e a publicação no Telegram são serviços separados.

## Limites do gratuito

- Cinco minutos é o **intervalo mínimo do agendador** do GitHub, não um SLA. Pode atrasar ou pular em períodos de carga. O RSS também pode demorar, omitir notícias ou bloquear temporariamente; “urgente” não significa envio instantâneo. Repositórios públicos podem ter seu agendamento desativado após 60 dias sem atividade.
- Runners padrão do GitHub são gratuitos em repositórios públicos. Repositórios privados têm franquia conforme o plano; com o detector de cinco minutos são até 288 execuções por dia, então não conte com custo zero em um repositório privado.
- Esta versão não usa IA nem API paga de texto. Para resumo semântico com IA hospedada, seria preciso integrar um provedor, sujeito à franquia e à cobrança dele. Não há promessa de API gratuita.
- Testes locais: `python3 -m unittest discover -s tests -v`. O envio real só é confirmado executando **test** com o seu Secret, no seu repositório.

Documentação oficial: [agendamento](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule), [custos do Actions](https://docs.github.com/en/actions/concepts/billing-and-usage), [Secrets](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets), [Bot API](https://core.telegram.org/bots/api).

