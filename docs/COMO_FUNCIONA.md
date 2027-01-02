# Como funciona o marketing automático do Bem na Mosca

*Atualizado em 02/01/2027. Documento interno: como cada série é criada, publicada e acompanhada.*
*Lições de plataforma (o que já deu errado e por quê): `..\..\LICOES_PLATAFORMAS.md` (pasta PYTHON).*

---

## 1. Visão geral

São **três séries** de conteúdo, todas geradas e publicadas sozinhas no GitHub Actions. O YouTube e o Instagram recebem tudo automaticamente. TikTok, LinkedIn e Facebook são postados à mão, com o pacote que o sistema deixa pronto.

| Série | Frequência | O que é | Automático | À mão |
|---|---|---|---|---|
| **Vídeo diário** (carrossel) | todo dia | a notícia de saúde do dia em um Short de ~55 s, com 5 slides | YouTube (agendado) + Reel | TikTok, LinkedIn (perfil e página), Facebook |
| **Radar de preços** (campanha) | 4 por semana: seg, qua, sex, dom | um remédio, os preços reais de cada marca e o que isso muda no bolso; Short de ~60 s + carrossel + post único | YouTube 18h + Reel ~18h (canetas: só YouTube) | TikTok, LinkedIn, Facebook |
| **Radar explica** (semanal) | sábado | vídeo de 60–90 s: a doença, como o remédio age, as marcas, os preços por marca, o custo | YouTube 18h + Reel ~18h | TikTok, LinkedIn |

**O produto divulgado:** o app Bem na Mosca, um buscador de preços de farmácia. No plano grátis a pessoa vê **quanto** economiza; na assinatura, **onde** está o preço. O app nunca é chamado de "grátis". Todo texto leva o selo *"Bem na Mosca é um buscador de preços. A compra é feita na farmácia."*

### Calendário da semana (horário de Brasília)

| Dia | Manhã (gera) | 12:00 | 18:00 | Fim da tarde |
|---|---|---|---|---|
| seg, qua, sex, dom | diário (08–11h) + campanha (09–14h) | diário no YouTube* | campanha no YouTube | Reel da campanha (17:47–19:17) |
| sábado | diário + Radar explica | diário no YouTube* | Radar explica no YouTube | Reel do Radar explica |
| ter, qui | diário | diário no YouTube* | — | — |

\* O diário vai para o próximo horário livre do YouTube (12:00; se ocupado, 18:00 ou a próxima hora cheia). O Reel do diário sai no Instagram **na hora em que o vídeo fica pronto**, de manhã: o Instagram não tem agendamento pela API.

---

## 2. Vídeo diário (carrossel)

Comando: `python main.py daily` (workflow `daily.yml`). Código principal: `src/carousel.py`.

### 2.1 Etapas da rotina

A rotina tem 3 etapas, e cada uma fica registrada em `output/daily_state.json`:

1. **oneuse:** promos avulsos colocados em `videos/oneuse/` (normalmente vazio).
2. **loop:** o rodízio de 16 promos. **Desligado em todas as plataformas:** no YouTube desde 17/12 e no Instagram desde 01/01 (repetição derrubou o alcance, ver LICOES §1.1).
3. **carrossel:** o conteúdo do dia, descrito abaixo.

O workflow dispara às **08:07, 08:37, 09:07, 09:37, 10:07 e 11:07**. O primeiro disparo que dá certo faz tudo; os seguintes veem o estado e terminam em segundos. Se algo falhar antes de publicar, o próximo disparo tenta de novo.

### 2.2 Escolha da notícia

- **Fontes:** Google Notícias (RSS), Serper/SerpAPI (busca de notícias da última semana) e NewsAPI. As buscas ficam em `theme.search_queries` no `config.yaml`: estudos clínicos, terapias novas, diabetes, câncer, Alzheimer, suplementos (creatina, vitamina D, ômega 3, colágeno), protetor solar.
- **Sem repetição:** descarta o que o canal já cobriu (`output/history.json`).
- **Se tudo já foi coberto:** amplia para temas de saúde e ciência (`theme.fallback_queries`) em vez de pular o dia.
- **Ordem por procura:** põe na frente o que as pessoas estão buscando (`keywords.py`, com autocompletar do Google e cache diário).
- **Filtro de sensibilidade:** história sobre uma pessoa em sofrimento (vaquinha, doença de alguém) é **pulada**. Se todas forem assim, o dia fica sem post.
- **Material real:** lê o texto das matérias (`story_facts.gather`). Se uma manchete não tem cobertura legível, procura algumas posições abaixo uma com material.

### 2.3 Formato e abertura (rodízio feito no código)

- **6 formatos:**
  - `estudo`: pesquisa → achado → limite → fecho;
  - `lista`: 3 pontos;
  - `pergunta`: resposta → detalhe → prática;
  - `mito`: o que parece → o que é de fato → prática → fecho;
  - `conta`: diferença → motivo, só para notícia de preço;
  - `noticia`: o que mudou → impacto → app → como usar.
- **5 aberturas:** número, pergunta, o que mudou, quem é afetado, contraste.
- O código escolhe o **formato menos usado recentemente** e alterna a abertura dentro do formato. Pedir para a IA "variar" não funcionou: ela voltava sempre ao mesmo padrão.
- **O app** pode ficar fora de no máximo **2 vídeos seguidos**. Depois disso, só entram formatos com o app.
- **Histórico:** `output/format_history.json` guarda formato, abertura, manchete, **ID do YouTube** e convite de cada vídeo, para comparar a retenção por formato.

### 2.4 Roteiro

- **Modelo:** LLM Gemini (`gemini-3.6-flash`, várias chaves); se falhar, Groq (`gpt-oss-120b`).
- **5 partes.** A primeira frase **é a notícia e diz o assunto**. Nada de "você sabia", "no fim eu te mostro" ou saudação.
- **Verificado no código, com até 4 tentativas.** Cada recusa volta para a IA com o motivo:
  - gancho com até 14 palavras e sem aberturas proibidas;
  - mínimo de 90 palavras narradas;
  - números que não estão no material são recusados;
  - **checagem de fatos:** uma segunda chamada de IA compara cada afirmação com o material.
- **Tom (regra do dono do canal):** útil, sem sensacionalismo. Proibido "cuidado", "urgente", "chocante", "compartilhe", "se inscreva".
- **Fecho:** uma pergunta da vida da pessoa.
- **Convite para comentar** ("Me conta aqui nos comentários"): no máximo **1 vídeo sim, 1 não**, com frases em rodízio.

### 2.5 Imagens

- **Fotos geradas por IA:** Gemini Image (`gemini-3.1-flash-image`, saldo pago do AI Studio, ~US$ 0,04 por imagem), 3 por notícia, sem texto nem logos. Toda imagem gerada vai para a **biblioteca** `assets/images/ai/` (versionada). Quando o crédito acaba, a biblioteca é a reserva, pela imagem mais parecida e menos usada.
- **Telas reais do app** nas partes que falam do app:
  - lista curada em `linkedin.screens`;
  - 11 telas em PT-BR, escolhidas pelo tema da notícia (`screens_for_story`): notícia de creatina mostra a tela de creatina, remédio de receita nunca mostra creme;
  - injetáveis ficam fora.
- **Banco de imagens (Pexels):** desligado (`stock_photos: false`). Errava o sentido, por exemplo um maço de cigarro para "rótulo de advertência".

### 2.6 Voz

- **ElevenLabs, voz Alice, modelo `eleven_v4`** com marcações de tom, aprovado pelo usuário em 29/12.
- **Uma segunda chamada de IA coloca 4 a 6 marcações** ([curious], [warmly], [thoughtful], [pause], no máximo 1 [whispers]). A resposta só é aceita se **as palavras forem exatamente as do roteiro aprovado**. As marcações nunca aparecem na legenda nem nos textos.
- **Pool de chaves** com rodízio quando o crédito acaba. Se não houver crédito, cai para a voz edge-tts (Thalita).
- Números são normalizados para a fala.

### 2.7 Montagem do vídeo

- **Formato:** 1080×1920, até **58 s**.
- **Legenda:** karaokê por frase (ASS), com palavras-chave em laranja e chip de seção no topo ("O QUE MUDOU", "BEM NA MOSCA"…).
- **Imagens:** 2 por parte, com zoom lento (ken burns) e transições.
- **Som:** whoosh na troca de parte e trilha em rodízio (`assets/music/`) que abaixa sob a voz. Volume normalizado a −14 LUFS.
- **Extras:** barra de progresso e marca d'água.

### 2.8 Publicação e textos

- **YouTube:** privado com data de publicação (`publishAt`), no próximo horário livre.
  - O título é feito para a **busca**: assunto na primeira metade, 35–60 caracteres. Um validador recusa títulos que inventam ou generalizam.
  - Marcado como **conteúdo sintético** quando usa imagem de IA.
  - A descrição é o `post.txt`, com o link `utm_source=youtube`.
- **Instagram:** Reel publicado na hora, com legenda `carousel.txt`. O vídeo fica num endereço público temporário (repo `bemnamosca-media`).
- **Pacote do dia** (`output/carousels/carousel_<data>/`). Desde 02/01, no formato com emoji por etapa, gancho sozinho na 1ª linha e **a pergunta do próprio vídeo** no fim (antes era uma pergunta fixa todo dia):

| Arquivo | Para | Detalhe |
|---|---|---|
| `video.mp4` | TikTok, LinkedIn página, Facebook | — |
| `carousel.txt` | legenda do Reel / carrossel | história inteira, um slide por linha, links e hashtags |
| `post.txt` | post único / descrição do YouTube | tudo por extenso, com a fonte e o link da matéria |
| `linkedin.jpg` + `linkedin.txt` | LinkedIn **perfil** | link no 1º comentário (no fim do arquivo) |
| `linkedin_page.txt` | LinkedIn **página** | texto e pergunta **diferentes** do perfil (LinkedIn derruba um dos dois se repetir) |
| `tiktok.txt` | TikTok | sem link e sem hashtag de marca de remédio (o TikTok bloqueou posts assim) |
| `facebook.txt` | Reels da página | com link |
| `slide_1..5.jpg` | carrossel manual | 1080×1350 |

---

## 3. Radar de preços (campanha)

Comandos: `python main.py campaign plan | build | video <pasta> | publish <pasta> | daily | linkedin <pasta>`. Código: `src/campaign*.py`.

### 3.1 Dados

- **Origem:** o repositório **privado** `bemnamosca-campaign-data`, alimentado por outro projeto do usuário. Acesso pelo token `CAMPAIGN_DATA_TOKEN`.
  - `semana/latest.json`: itens da semana.
  - `pool/latest.json`: grupos extras, como outras doses do mesmo remédio.
- **Campos de cada produto:** preço mediano entre redes, faixa p25–p75, quantas redes vendem, variação em 90 dias (`var_90d_pct`), desde quando aparece, se é a referência ou a alternativa.
- **Regras no código:**
  - fica fora o produto marcado `comparavel=false` ou com código de barras (EAN) inválido;
  - tendência só com **3 ou mais redes**;
  - faixa larga vira "cerca de";
  - **variação é sempre da marca, nunca do princípio ativo**: "o Glempa caiu 13%, enquanto o Jardiance ficou estável", nunca "a empagliflozina caiu".
- **Problemas nos dados** são corrigidos **na origem**, pelo outro projeto, não filtrados aqui.
- **Sigilo:** os dados nunca entram no repositório público nem nos logs do GitHub. O modo silencioso (`CAMPAIGN_CI=1`) não imprime preços.

### 3.2 Plano da semana

- **4 posts:** seg, qua, sex e dom, às 18h.
- **Regras:** nunca duas canetas seguidas; temas misturados (diabetes, oncologia, canetas, fitas de glicose); um remédio da semana anterior só volta se houver novidade ou queda de preço.

### 3.3 Pesquisa e texto

- **Pesquisa:** notícias do **último ano** sobre o princípio ativo (a busca de uma semana voltava vazia). Lê até 2 matérias.
- **Divisão de trabalho:** a IA escreve **só as palavras**. Todo preço e percentual vem do código (`brl()`), e **os valores são exatos**: o usuário quer "valores certinhos, que dão credibilidade".
- **Checagens no código, com nova tentativa a cada recusa:**
  - número fora dos dados ou do material;
  - palavras proibidas, incluindo ângulo regulatório (Anvisa, governo, SUS, plano de saúde) e "você sabia", "oferta", "garantido", "cuidado";
  - "princípio subiu/caiu";
  - links e hashtags escritos pela IA;
  - tamanho do texto;
  - o texto precisa **caber na imagem** sem cortar;
  - checagem de fatos.
- **Canetas (tema vigiado no Meta e no TikTok):** os textos de TikTok e Instagram saem sem marca e sem palavras de corpo ou peso.

### 3.4 Entregáveis por post (`output/campanha/<semana>/<NN_data_item>/`)

- **Imagens:** `slide_1..6.jpg` (carrossel 1080×1350) e `post_unico.jpg`. O post único tem todos os preços e **nunca corta texto**: a fonte diminui até caber.
- **Textos:** `youtube.txt`, `instagram_post.txt`, `instagram_carrossel.txt`, `tiktok.txt`, `facebook.txt`, `linkedin.txt`, `linkedin_pagina.txt` e `linkedin_comentario.txt`.
  - Cada rede tem um texto diferente. A lista de preços, o aviso médico, a fonte, o link com rastreio (`utm_campaign=radar`) e as hashtags são acrescentados pelo código.
  - **LinkedIn**, no formato que deu muito mais alcance no perfil pessoal:
    - gancho com emoji sozinho na 1ª linha;
    - parágrafos de até 2 frases;
    - lista com ✅ menor preço, 🏷️ referência e ▫️ demais;
    - blocos ⚕️ (aviso), 💬 (pergunta), 🔎 (fontes) e 👇 (link no comentário).
  - Para reformatar um pacote pronto **sem recalcular preços**, use `python main.py campaign linkedin <pasta>`. Os dados mudam durante o dia, e recalcular faria texto e vídeo discordarem.
- **Vídeo:** `video.mp4`, com ~60 s.

### 3.5 Vídeo da campanha

- **6 cenas:**
  1. gancho com o número;
  2. contexto;
  3. **preços com barras animadas que crescem quando a voz diz cada marca**;
  4. significado (anel que enche + contador);
  5. cuidado (troca só com o médico);
  6. fecho com o celular mostrando a tela do app.
- **Imagens:** 4 fotos de IA novas por vídeo, sem texto e sem agulha, com zoom lento.
- **Legenda e efeitos:** legenda palavra por palavra, transição suave com whoosh e trilha `bed_upbeat_acoustic` baixa.
- **Voz:** Alice v4, com 6–9 marcações de pelo menos 4 tipos.
  - **No máximo 1 sussurro** (imposto no código); o usuário achou forçado quando havia mais.
  - **Respirações** ([inhales]) entre frases, nunca no começo do bloco (o começo é cortado).
  - **Sem risada** ([chuckles]) desde 02/01: uma risadinha caiu em cima de um valor em reais.
  - A voz fica em cache (`video/voz.json`): se o render falhar, não cobra de novo.
- **Convite para comentar** depois da pergunta final: **1 vídeo sim, 1 não**, alternando junto com o semanal.

### 3.6 Publicação

- **YouTube:** privado com `publishAt` às **18h** do dia. Marcado como sintético.
- **Instagram:**
  1. De manhã, o vídeo e a legenda ficam guardados no release `campanha-ig` do GitHub.
  2. Nos disparos da noite (17:47, 18:17, 19:17), o primeiro que funcionar publica o Reel, marca no estado e apaga os arquivos.
  3. **Canetas ficam só no YouTube** (`campaign.instagram_skip_temas`).
- **Estado:** `output/campanha_estado.json`, versionado e sem preços. Garante que nada sai duas vezes e é compartilhado com o semanal.
- **Workflow `campaign.yml`:**
  - manhã às **09:17, 10:47, 12:17 e 13:47**; depois das 17h o dia é pulado;
  - noite às **17:47, 18:17 e 19:17** (só Instagram);
  - disparo manual com `dia` (força uma data) e `dry_run` (gera sem publicar).

---

## 4. Radar explica (semanal, sábado)

Comandos: `python main.py explainer weekly | storyboard <principio> | video <pasta>`. Código: `src/explainer.py`. Roda no mesmo workflow da campanha, depois do post do dia.

- **Tema:**
  - escolhido no código entre os remédios da semana, pelos que têm mais história nos dados (mais marcas, mais variações de preço por marca);
  - **nunca repete os últimos 12**;
  - ficam fora as canetas (tema vigiado) e as fitas (não há "como age").
- **Pesquisa:** as notícias da campanha mais **páginas de saúde** sobre a doença e o mecanismo, com prioridade para fontes confiáveis (gov.br, Fiocruz, Einstein, SBD, MSD Manuals e outras).
- **Roteiro em 9 cenas:**
  1. o fato;
  2. a doença;
  3. como age;
  4. as marcas;
  5. os preços;
  6. a tendência por marca;
  7. o custo;
  8. o médico;
  9. o app + a pergunta.
  - **140–165 palavras:** o piloto com 184 palavras deu 100 s, porque preço falado é longo.
  - Doença e mecanismo **só com o que o material diz**, com checagem de fatos.
  - Mesmas regras de números e palavras da campanha, mais a proibição de promessa para o fim ("no fim", "até o final").
- **Imagens (4 por vídeo):** 2 ilustrações em estilo infográfico (corpo, órgão) e 2 fotos (farmácia, consulta), todas sem texto.
- **Animações:**
  - **barra de capítulos** no topo (O fato, A doença, Como age, Preços, Cuidado);
  - rótulos e passos aparecem **quando a voz diz cada um**;
  - pontinhos de glicose flutuam sobre as ilustrações;
  - as marcas entram como selos coloridos por tipo;
  - **gráfico de tendência marca por marca** (barras para a esquerda = caiu, para a direita = subiu, ponto = estável);
  - barras de preço, anel e contador;
  - transições alternadas (fusão e empurrão).
- **Áudio:**
  - voz Alice v4, com as mesmas regras da campanha;
  - **trilha própria** (`bed_modern_pop`) que **abaixa sozinha quando a voz fala**;
  - efeitos sintetizados: "pop" em cada rótulo e barra de tendência, "tick" em cada selo e barra de preço, "ding" no selo de economia, baque grave no número do gancho, whoosh nas trocas;
  - volume normalizado.
- **Proteções:**
  - se o vídeo passar de **95 s**, não publica, e o próximo disparo da manhã reescreve;
  - depois das 17h não agenda;
  - 1 por sábado (estado compartilhado).
- **Publicação:** YouTube às 18h (agendado, sintético) e Reel no fim da tarde pelo mesmo release da campanha.
- **Pacote** em `output/explica/<data>_<item>/`:
  - vídeo e storyboard: `video.mp4`, `storyboard.jpg`, `quadros/`;
  - roteiro: `roteiro.md` e `roteiro.json`;
  - textos: `youtube.txt`, `instagram_post.txt`, `facebook.txt`, `tiktok.txt`, `linkedin.txt` e `linkedin_comentario.txt`.
- **1º vídeo:** dapagliflozina, publicado em 02/01/2027 às 18:30 (piloto aprovado: "muito top"). **1ª rodada automática: sábado 09/01/2027.**

---

## 5. O que você faz à mão

```powershell
python scripts\fetch_today.py          # todo dia
```

- **Vídeo diário:** baixa o pacote do dia para `output/carousels/carousel_<data>/`.
- **Campanha e semanal:**
  - verifica **todas** as execuções dos últimos 14 dias e baixa todo pacote que ainda não está no computador, **mesmo de dias em que o script não rodou**;
  - no fim mostra `*** N VIDEO(S) NOVO(S) para postar no TikTok/LinkedIn ***`, com data, tipo e pasta;
  - o que já foi verificado fica em `output/fetch_estado.json`.
- **Atenção:** o pacote diário do dia é sempre substituído pela versão do GitHub.

| Rede | Diário | Campanha | Semanal |
|---|---|---|---|
| TikTok | `video.mp4` + `tiktok.txt` | `video.mp4` + `tiktok.txt` | `video.mp4` + `tiktok.txt` |
| LinkedIn perfil | `linkedin.jpg` + `linkedin.txt` | `post_unico.jpg` + `linkedin.txt` + `linkedin_comentario.txt` | `video.mp4` + `linkedin.txt` + `linkedin_comentario.txt` |
| LinkedIn página | `video.mp4` + `linkedin_page.txt` | `linkedin_pagina.txt` | — |
| Facebook | `video.mp4` + `facebook.txt` | `facebook.txt` | `facebook.txt` |

- **TikTok:** a automação está **desligada de propósito**. Posta-se à mão.
- **Carrossel de imagens:** fica em disco para postar à mão, por decisão do usuário; não é automatizado.

---

## 6. Peças técnicas

- **Secrets no GitHub (só os nomes):**
  - IA e busca: `GEMINI_API_KEYS`, `GEMINI_API_KEY_IMG`, `GROQ_API_KEYS`, `SERPER_API_KEYS`, `SERPAPI_API_KEYS`;
  - voz: `ELEVENLABS_API_KEYS`;
  - YouTube: `CLIENT_SECRET_JSON`, `TOKEN_JSON`;
  - Instagram: `INSTAGRAM_*`, `META_*`, `INSTAGRAM_TOKEN_JSON`;
  - GitHub: `DB_ARCHIVE_GITHUB_TOKEN`, `GH_PAT` (grava o token renovado do Instagram);
  - dados da campanha: `CAMPAIGN_DATA_TOKEN`.
  - `scripts/ci_bootstrap.py` monta `.env` e os arquivos de token no runner.
- **Cota do YouTube:** 10 mil unidades por dia, **dividida com o canal utb-ch** (mesmo app do Google Cloud). Dá ~6 uploads por dia; hoje usamos 1 ou 2.
- **Estado versionado** (`output/`, devolvido ao repositório a cada execução):
  - rotina diária: `daily_state.json` (etapas do dia), `history.json` (notícias usadas), `format_history.json` (formato e ID), `schedule_state.json` (horários do YouTube), `media_usage.json` (rodízio de imagens), `loop_rotation.json`;
  - campanha e semanal: `campanha_estado.json`.
- **Artefatos:** `pacote-<id>` (diário) e `campanha-<id>` (campanha + semanal), guardados por 14 dias.
- **Backup:** tarefa do Windows `BemNaMoscaDaily`, **desabilitada**. Nunca rodar PC e GitHub no mesmo dia.

---

## 7. Regras que valem para tudo

1. **Nunca repetir vídeo nem legenda** na mesma plataforma (LICOES §1.1–1.2).
2. **O fato vem nos primeiros segundos**, com o assunto nomeado (§2.1).
3. **Sem sensacionalismo**: utilidade e fato concreto, nunca medo (§2.3).
4. **Número vem do código**, e a IA só escreve em volta. Tudo que importa é **checado no código**, não só pedido no prompt (§3.2, §3.4).
5. **Troca de marca só com o médico**; não mandar comprar; o app não é grátis.
6. **Temas sensíveis** perdem alcance: regulação, governo, justiça e plano de saúde ficam fora; ciência, estudos, terapias e suplementos são mais seguros (§1.5).
7. **Sempre marcar conteúdo sintético** no YouTube quando houver imagem de IA (§1.6).

---

## 8. Acompanhamento (próximas semanas)

**Por enquanto só acompanhamos.** Mudanças no vídeo diário, se houver, virão depois de comparar os números.

| O que comparar | Onde olhar | Quando |
|---|---|---|
| Retenção por **formato** do diário | YouTube Studio + `format_history.json` (tem o ID de cada vídeo) | meados de jan/2027 |
| Views depois das duplicatas ficarem privadas (18/12) | Studio → Shorts → **"Exibidos no feed"** (não existe na API) | a partir de jan/2027 |
| **Campanha × diário** (views, comentários, tempo assistido) | Studio + Instagram Insights | semanal |
| **Radar explica** (vídeo mais longo: assistiram até o fim?) | retenção no Studio | após 3–4 sábados |
| **LinkedIn** (post de dados teve muito mais alcance que o modelo antigo) | estatísticas dos posts no LinkedIn | a cada post |
| Cliques no site por série | analytics do site: `utm_campaign=conteudo-diario`, `radar`, `explica`; `utm_source` por rede | semanal |
| Efeito do **convite para comentar** | comentários nos vídeos com e sem convite (campo `convite` no estado) | após ~10 vídeos |

**Pontos de atenção conhecidos:**
- **Primeiro comentário do YouTube:** o texto configurado (`youtube.first_comment`) contém "se inscreve 🔔", contra a regra do canal. Hoje ele **não é postado**, porque os vídeos sobem agendados e o YouTube bloqueia comentário antes de ficarem públicos. Se algum dia for usado, revisar o texto.
- **Voz do vídeo diário:** ainda aceita [chuckles] (a regra nova vale só para a campanha e o semanal). Avaliar se vale estender.
- **README:** a descrição do vídeo diário está parcialmente desatualizada (cita o loop ativo e a voz turbo). **Este documento é o retrato atual.**

---

## 9. Mapa rápido

```
main.py                   daily · campaign · explainer · carousel · news · setup ...
src/carousel.py           vídeo diário: notícia -> roteiro -> slides -> vídeo -> uploads -> textos
src/formats.py            formatos, aberturas e convites em rodízio (+ format_history.json)
src/voice_tags.py         marcações de voz do diário (palavras conferidas)
src/caption_style.py      emoji por etapa e pergunta do vídeo nos textos diários
src/social_captions.py    TikTok / Facebook / LinkedIn página
src/linkedin_card.py      card e texto do LinkedIn perfil; telas do app por tema
src/campaign_data.py      leitura dos dados privados, regras de produto, fatos
src/campaign.py           plano, pesquisa, texto + checagens, textos por rede, publicação, rotina
src/campaign_render.py    slides, post único, barras (nunca corta texto)
src/campaign_video.py     vídeo da campanha: cenas, voz, legenda, áudio
src/explainer.py          Radar explica: tema, pesquisa, roteiro, cenas, som, publicação
src/youtube_upload.py     upload agendado (publishAt), sintético
src/instagram_upload.py   Reels (endereço público temporário)
scripts/fetch_today.py    baixa pacotes (diário do dia + tudo que faltar de campanha/semanal)
.github/workflows/        daily.yml · campaign.yml
config.yaml               tudo que é ajustável (blocos carousel, campaign, explainer, tts, youtube...)
```
