---
name: editor-de-videos-profissional
description: Edite arquivos MP4 ou MOV a partir de instruções em português e entregue um MP4 final e, quando houver fala, SRT. Use para montagem, cortes de erros e pausas, legendas sincronizadas por palavra, Reels, comerciais de produto e vídeos cinematográficos com tratamento de áudio, cor, zooms e transições. Retome entregas para revisões conversacionais por frase ou tempo e restaure versões anteriores.
---

# Editor de vídeos profissional

Execute a edição até obter um MP4 conferido. Use FFmpeg, FFprobe, Whisper.cpp local e os componentes de corte e composição do Editonny deste ambiente. Trabalhe em português e preserve a língua e o sentido da gravação.

## Analise o material

1. Localize os MP4 ou MOV anexados ou já acessíveis ao ambiente. Preserve os originais. Use uma pasta de trabalho fora do repositório, como `/workspace/work/edicao-NOME`.
2. No repositório `lojapersonalise/editor`, rode `bash tools/video/preparar.sh` se o ambiente precisar do preparo. Execute a análise por fonte:

   ```bash
   CLI=.agents/skills/editor-de-videos-profissional/scripts/editar.py
   python3 -B "$CLI" analisar --trabalho /workspace/work/edicao-NOME \
     "/caminho/original.mp4" "/caminho/segunda-cena.mov"
   ```

3. Leia `analise.json`, abra as folhas de contato e consulte os JSONs das falas. Use os tempos de cena, pausas, níveis e transcrições para escolher intervalos. Confira trechos ambíguos, palavras de baixa confiança, nomes, números, negações, erros e reinícios na mídia. Candidatos a repetição pedem julgamento editorial, pois podem ser intencionais.

## Monte e renderize

1. Ajuste o `plano.json` gerado usando [o esquema e os estilos](references/plano.md). Interprete o pedido em português e escreva os trechos que ficam na ordem de montagem. Exclua erros e tomadas repetidas que você confirmou, preserve finais de palavras e pausas expressivas. Escolha a proporção solicitada. Sem preferência de estilo, use Reels para fala curta e vertical, comercial para demonstração com foco em produto e cinematográfico para cenas contemplativas, narrativas ou com música e ambiente importantes.
2. Use títulos, zooms e transições para acompanhar a fala ou o assunto. Escolha termos-chave do pedido e da gravação para destacar em cores na legenda. Confira rostos, produto e texto visível antes de reenquadrar. Use correções de luz discretas e mantenha a aparência e o tom de pele. Use redução de ruído conforme a gravação e as instruções.
3. Renderize com o plano escolhido. O comando executa os cortes, ajusta o áudio, transcreve o novo corte, refina o tempo das palavras, compõe a imagem e exporta. A primeira entrega registra o plano e a versão no histórico.

   ```bash
   python3 -B "$CLI" renderizar --trabalho /workspace/work/edicao-NOME \
     --saida /workspace/work/edicao-NOME/final.mp4
   ```

   `editar` executa as duas etapas com o plano padrão. Use as etapas separadas para decisões de conteúdo e ajustes pedidos pelo usuário.
4. Confira `resultado.json`, a transcrição do corte, o SRT, a imagem, as junções e a fala em playback. Revise sincronismo, acentos, legibilidade, áreas seguras, timbre, volume e cor. Corrija o plano e renderize outra versão se necessário. As marcações do Whisper são estimativas e a revisão usa a gravação.

## Revise em conversa

1. Quando já houver uma entrega, retome a pasta de trabalho e leia a versão ativa. Siga [o fluxo de revisões](references/revisoes.md). Use as palavras faladas, o tempo ou o contexto do pedido para localizar o alvo. Quando sobrar ambiguidade, apresente os tempos das opções e faça uma pergunta curta.
2. Traduza o pedido em uma alteração localizada. Preserve o plano aprovado, o volume, o enquadramento e os limites dos cortes fora do ajuste. Use `revisar` para reaproveitar a montagem, a transcrição e o plano. Revise a nova imagem, o áudio e o trecho adjacente e entregue o novo MP4 com o ID da versão.
3. Quando o usuário pedir “volte para a versão anterior”, use `voltar` e entregue o arquivo registrado. Retome futuras mudanças a partir da versão escolhida. Siga as mesmas regras de entrega privada em toda revisão.

## Entregue

Entregue o MP4 validado e o SRT quando ele tiver falas legíveis. Indique o formato, o estilo e qualquer limitação observada. Para vídeo sem fala, entregue o MP4 e informe a ausência de SRT.

Mantenha mídia, transcrições, planos preenchidos e arquivos intermediários locais. Entregue material privado pelo canal de arquivo da tarefa, quando disponível, ou por um destino privado que o usuário tenha autorizado. Restrinja o GitHub público a amostras sintéticas e arquivos que o usuário tenha autorizado como públicos.
