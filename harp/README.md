# HARP multicanal
Bot independente, executado continuamente em servidor ou computador com Python 3.11+. Detecta automaticamente publicações em canais onde possui permissão de exclusão. Não exige ID de canal. Compara apenas mensagens recebidas no mesmo canal nas últimas 12 horas. Não lê histórico anterior à instalação.
Instale: pip install -r harp/requirements.txt
Defina HARP_BOT_TOKEN no ambiente (token exclusivo do BotFather) e execute python harp/main.py. Por padrão apenas simula. HARP_DRY_RUN=false permite apagar duplicatas exatas; HARP_SEMANTIC_DELETE=true permite também paráfrases com verificação contextual. Use uma única instância e disco persistente. Não publique token ou banco SQLite.
Adicione o bot como administrador com permissão de apagar mensagens. A API pode não entregar todas as mensagens de outros bots; valide com seu publicador. Não há análise visual. Mensagens com mídia, álbuns, respostas, fixadas e #harp_proteger são preservadas. A IA pode errar. Logs locais não recuperam mensagens apagadas.
A execução contínua exige hospedagem; publicar no GitHub não inicia o serviço. O workflow de CI não utiliza credenciais nem realiza exclusões.

## Publicidade protegida
Magfi, mag.fi, publicidade paga, parcerias patrocinadas, afiliados e cupons identificados por marcadores são preservados antes da comparação, inclusive quando repetidos. O detector inspeciona texto, legendas, links ocultos e botões. Para outros anunciantes, configure HARP_PROTECTED_AD_TERMS com nomes e domínios separados por vírgula. Use #harp_proteger para garantir a proteção explícita de um post. A heurística é conservadora e pode preservar notícias comuns ou não identificar anúncios sem marcadores. Modo de teste permanece padrão.
