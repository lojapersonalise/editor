# Entrega de vídeos

Amostras sintéticas e vídeos autorizados para publicação podem ser entregues pelo
GitHub, na pasta `videos/` do repositório `lojapersonalise/editor`.
Os links locais `/workspace/...` falharam na interface; o download pelo GitHub
foi testado pelo usuário e funcionou.

Ao entregar um vídeo autorizado para publicação:

1. Preserve os arquivos originais e as alterações existentes.
2. Salve o MP4 final em `videos/`, com nome claro. Preserve versões anteriores
   quando a nova entrega for uma revisão.
3. Valide o arquivo. Faça commit somente dos arquivos da entrega e envie para
   `main` sem force-push, preservando mudanças remotas. Se houver bloqueio de
   acesso ou proteção da branch, informe-o sem declarar que o envio ocorreu.
4. Confirme o envio antes de apresentar o link de download:
   `https://github.com/lojapersonalise/editor/raw/refs/heads/main/videos/NOME.mp4`
5. Inclua, se necessário, o link da página do arquivo:
   `https://github.com/lojapersonalise/editor/blob/main/videos/NOME.mp4`
   Oriente a usar **Download raw file** e entrar no GitHub se o repositório
   for privado.

Mantenha vídeos privados, originais, transcrições e dados intermediários fora de
commits públicos. Para mídia privada, use o canal de arquivo da tarefa, quando
disponível, ou um destino privado que o usuário tenha autorizado.

## Ambiente de edição

Para edições no Codex Cloud, use a habilidade [editor-de-videos-profissional](.agents/skills/editor-de-videos-profissional/SKILL.md).
Consulte o [preparo e a rotina de vídeo](tools/video/README.md) para restaurar as ferramentas.
Execute `bash tools/video/preparar.sh` quando for preciso restaurar a instalação.
Para fala em português brasileiro, use `tools/video/transcrever.py` com o Python
preparado pelo script. Ele fornece as marcações de palavras para as legendas do Editonny.
