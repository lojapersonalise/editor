# Edição de vídeo no Codex Cloud

Este fluxo usa o Editonny pré-instalado no ambiente de vídeo, FFmpeg e FFprobe, Python e Whisper local. O modelo Small multilíngue roda em CPU com o idioma `pt` explícito e transcreve a fala em português sem traduzi-la. A montagem usa os tempos de cada palavra para sincronizar o destaque das legendas.

## Restaurar em uma nova tarefa

Selecione o ambiente que contém o Editonny e o checkout de `lojapersonalise/editor`. No repositório, execute:

```bash
bash tools/video/preparar.sh
```

O script verifica as ferramentas, prepara um ambiente Python separado, verifica o hash do modelo e instala a versão do HyperFrames indicada pelo Editonny. O diretório de trabalho padrão é `/workspace/work/video-editor`. Para usar outro caminho, defina `EDITOR_WORKDIR` com um caminho absoluto antes do preparo e da transcrição. O primeiro preparo baixa cerca de 466 MiB de pesos. Uma execução futura reaproveita o modelo verificado.

Para incluir o preparo na configuração publicada, abra **Configurações → Codex Cloud → Ambientes**, edite o ambiente e use esse comando na configuração de instalação a partir do repositório. Salve e publique a revisão. Depois selecione o ambiente ao iniciar outra tarefa. [Ambientes do Codex Cloud](https://developers.openai.com/codex/environments/cloud-environments)

## Habilidade de edição

Abra uma nova tarefa no mesmo ambiente com este repositório e peça: “Use `$editor-de-videos-profissional` para editar o MP4 ou MOV anexo. Quero um Reels 9:16 com legendas e entrega em MP4 e SRT.” Também é possível indicar o caminho do `SKILL.md` no pedido. A habilidade analisa a mídia, aplica o plano e renderiza os arquivos. [Habilidade no repositório](../../.agents/skills/editor-de-videos-profissional/SKILL.md)

A validação da habilidade usou o mesmo original sintético de 14,1 s. A edição Reels gerou 7,47 s em 1080 × 1920 a 30 fps, com três trechos, duas dissoluções, título animado e 21 palavras legendadas. [MP4 da habilidade](../../videos/teste-habilidade-pt-br.mp4) · [SRT](../../videos/teste-habilidade-pt-br.srt)

Em uma revisão, retome a pasta da edição e diga a frase ou o tempo do trecho. O pedido gera uma nova versão. Para desfazer, peça “Volte para a versão anterior”. O histórico guarda os MP4, os planos, a montagem e as legendas de cada entrega. [Fluxo de revisões](../../.agents/skills/editor-de-videos-profissional/references/revisoes.md)

Na revisão do teste sintético, a frase “A legenda destaca” recebeu letra menor, fonte Liberation Sans e destaque âmbar. O título inicial passou a entrar em fade. A revisão reutilizou a composição e manteve a faixa de áudio e o SRT originais. [MP4 v2](../../videos/teste-habilidade-pt-br-v2.mp4) · [MP4 v1](../../videos/teste-habilidade-pt-br.mp4)

## Rotina de edição

1. Inspecione o vídeo com FFprobe e escreva os trechos selecionados no EDL do Editonny. Use `waveform_cut.py` para refinar as pausas com base na gravação e `render_cut.py` para aplicar os cortes e normalizar o áudio.
2. Transcreva o corte com o modelo local. Revise o texto e use `align_words.py` para refinar as marcações antes de animar as legendas.

   ```bash
   editor_dir=${EDITOR_WORKDIR:-/workspace/work/video-editor}
   "$editor_dir/whisper-env/bin/python" tools/video/transcrever.py \
     /caminho/da/edicao/cut.mp4 /caminho/da/edicao/transcripts/cut.json
   ```

3. Crie a composição do Editonny e aplique a cena `text-karaoke` para destacar a palavra falada. Configure os zooms em `project.json` e posicione as transições nos tempos da sequência de cortes. Use `build.py prepare`, `build.py compose`, `build.py hf lint` e `build.py hf check`.
4. Ao renderizar, use o Chromium do ambiente e a versão do HyperFrames selecionada pelo Editonny. Verifique o MP4 com FFprobe e analise o áudio final depois da codificação.

   ```bash
   editor_dir=${EDITOR_WORKDIR:-/workspace/work/video-editor}
   export npm_config_cache="$editor_dir/cache/npm"
   export XDG_CACHE_HOME="$editor_dir/cache"
   export HYPERFRAMES_BROWSER_PATH="$(command -v chromium)"
   export PUPPETEER_SKIP_DOWNLOAD=true HYPERFRAMES_NO_TELEMETRY=1
   cd /caminho/da/composicao
   python3 build.py hf render --quality looks --fps 30 --output renders/final.mp4
   ```

## Enviar e baixar

Se o seletor do Codex web aceitar vídeo, anexe o MP4 ou MOV à tarefa. Você também pode indicar o caminho de um original em um repositório privado conectado ou fornecer uma URL direta com acesso de leitura no ambiente. Para baixar o exemplo, abra o arquivo e clique em **Download raw file**. [MP4 de teste](../../videos/teste-edicao-pt-br.mp4)

O MP4 de teste tem imagens originais e voz sintética pt-BR gerada no ambiente. A amostra exercita cortes, remoção de silêncio, normalização, transcrição, destaque por palavra, zoom e transição. O MP4 foi exportado em 1080 × 1920 a 30 fps, com vídeo H.264 e áudio AAC.

Na verificação, o original de 14,12 s virou um MP4 de 8,07 s. O Whisper reconheceu as 21 palavras da amostra, inclusive depois da exportação. O áudio final mediu −14,43 LUFS e −1,29 dBTP. O arquivo passou pela decodificação completa e pelas verificações de imagem e áudio do Editonny.
