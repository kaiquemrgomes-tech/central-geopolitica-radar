# Moderador IA — Central Geopolítica

Bot independente em Python 3.11+ para identificar notícias duplicadas no canal. Não publica notícias. A IA semântica multilíngue roda localmente em CPU (MiniLM); não exige API paga de IA.

## Instalação

1. Crie um bot **novo** no [@BotFather](https://t.me/BotFather) com /newbot. Não reutilize o token do bot de postagem.
2. Adicione-o ao canal como administrador. Para exclusão automática, conceda a permissão de excluir mensagens. Não é necessário permitir que publique no canal.
3. Em um computador ou servidor com Python 3.11+, execute:

```sh
git clone https://github.com/kaiquemrgomes-tech/central-geopolitica-radar.git
cd central-geopolitica-radar/moderador_ia
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

No Windows, use `.venv\Scripts\activate` e `copy .env.example .env`.

4. Edite o arquivo local .env, preencha BOT_TOKEN e confira CHANNEL_ID. Não compartilhe o token, não faça commit do .env.
5. Opcionalmente, preencha LOG_CHAT_ID com seu ID numérico de chat privado após iniciar uma conversa com o moderador. Informe em PROTECTED_IDS todos os IDs de posts que nunca devem ser excluídos, inclusive fixações antigas.
6. Teste as regras com `python -m unittest -v`, depois execute `python bot.py`. O primeiro uso da análise semântica baixa o modelo do Hugging Face.

## Modos

- MODE=audit (padrão): identifica e registra possíveis duplicatas, sem apagar nada.
- MODE=exact: apaga automaticamente apenas duplicatas textuais idênticas após normalização de caixa, espaços e Unicode.
- MODE=semantic: permite também exclusão textual por alta similaridade semântica (0,97 por padrão), com filtros conservadores de vocabulário, números, links e termos de negação ou atualização. O limiar não é uma probabilidade de acerto.

Para ativar a exclusão, valide as notificações em audit, altere MODE e reinicie o processo. Nunca execute duas instâncias simultâneas com o mesmo token e banco. Mantenha SQLite em armazenamento persistente e use um supervisor de processo para reinício automático. Não use GitHub Actions como hospedagem permanente.

## Política de segurança

O bot mantém a publicação mais antiga que conhece, compara novas publicações com até sete dias de histórico local e registra o ID original. Textos com números diferentes, novas palavras relevantes, negações, correções ou links diferentes não são automaticamente excluídos pela análise semântica. Mudanças factuais mais sutis ainda podem escapar aos filtros. Não há garantia de ausência de falsos positivos; comece em audit.

Legendas de fotos e vídeos são analisadas e notificadas, mas publicações com mídia, álbuns, encaminhamentos e respostas não são excluídas automaticamente, para preservar material editorial potencialmente distinto. Posts editados e textos com menos de 100 caracteres não são candidatos à exclusão. A API permite consultar a fixação mais recente, não a lista completa de fixações: informe as demais manualmente em PROTECTED_IDS. A Bot API também não oferece consulta arbitrária de posts antigos nem confirma que um original não foi removido por outro administrador. Evite excluir manualmente originais sem atualizar o histórico; em caso de dúvida, mantenha audit.

A API do Telegram limita a exclusão a mensagens com menos de 48 horas; o bot usa margem de 47 horas. O histórico começa quando o bot recebe atualizações e não importa retroativamente o canal. Teste se publicações do seu outro bot são recebidas como channel_post antes de confiar na automação. Não use outro webhook ou consumidor getUpdates com o mesmo token.

O modelo local é gratuito quanto a tokens, mas requer memória, armazenamento e CPU. Para manter o processo 24h, é necessário computador ligado ou hospedagem contínua (eventualmente paga). Nenhuma infraestrutura de execução está incluída.

Referências: https://core.telegram.org/bots/api#deletemessage e https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 .
