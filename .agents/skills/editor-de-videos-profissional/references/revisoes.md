# Revisões conversacionais

## Retomar a entrega

Use a pasta de trabalho existente. As primeiras renderizações registram a versão `v001` automaticamente. Para retomar uma entrega criada antes do histórico, execute `registrar` com o plano daquela entrega. Ele confere os cortes e a composição de texto antes de registrar a versão.

~~~bash
REV=.agents/skills/editor-de-videos-profissional/scripts/revisoes.py
WORK=/workspace/work/edicao-NOME
python3 -B "$REV" historico --trabalho "$WORK"
python3 -B "$REV" registrar --trabalho "$WORK"  # apenas para uma entrega antiga
python3 -B "$REV" localizar --trabalho "$WORK" --frase "a legenda destaca"
python3 -B "$REV" localizar --trabalho "$WORK" --tempo 00:01.10
~~~

Para fala repetida, o resultado lista as ocorrências e seus tempos. Use o contexto da conversa, a versão ativa e os planos que contêm cada ocorrência. Pergunte apenas quando as opções ainda representarem mudanças diferentes. Use os tempos da montagem ativa, em segundos numéricos ou em `mm:ss.ms` ou `hh:mm:ss.ms`.

## Aplicar só o pedido

Crie um JSON na pasta de trabalho. Use `base` com o ID que serviu para localizar os trechos e `resumo` com a mudança solicitada. Cada `alvo` aceita `{"frase":"..." }`, `{"frase":"...","ocorrencia":2}`, `{"tempo":"00:12.20"}` ou `{"inicio":12.20,"fim":13.10}`. As alterações de um pedido usam o relógio da mesma versão base.

| Tipo | Aplicação |
| --- | --- |
| `legenda` | Ajuste `tamanho` como fator entre 0,5 e 1,5, `fonte` instalada, `cor` do texto, `cor_ativa` da palavra falada ou `animacao` como `dinamica`, `suave` ou `fixa`. Um ponto escolhe a legenda naquele tempo. Omita o alvo para um ajuste de todas as legendas. |
| `animacao` | Use `camada: "titulo"` e `efeito` como `deslizar`, `fundir`, `pulso` ou `fixa`. Para `camada: "transicao"`, escolha `dissolver` ou `corte` e, se solicitado, ajuste `duracao` em segundos. |
| `zoom` | Use `efeito: "remover"`. Um tempo ou frase escolhe o plano correspondente. Um intervalo explícito limita o ajuste a esse intervalo. |
| `corte` | Retire o intervalo localizado. Para avançar ou encurtar uma junção, escolha a pequena faixa a retirar de um dos lados. Confira o áudio nos limites antes de cortar. |
| `pausa` | Acrescente `segundos` no ponto ou depois da frase localizada, usando o quadro imediatamente anterior e silêncio na faixa de áudio. Escolha uma pausa ou final de frase onde a breve sustentação de imagem seja natural. |

Para destacar uma frase, ajuste a cor ativa e a animação só no trecho localizado. Para deixar um trecho mais dinâmico ou delicado, traduza o pedido em ajustes de movimento das legendas, títulos ou transições que já existem ali. Mantenha o andamento da fala e as outras escolhas aprovadas. Quando o pedido envolver alterar uma tomada ou restaurar material cortado, consulte o EDL e os originais para identificar os limites na fonte.

~~~json
{
  "base": "v001",
  "resumo": "Legenda menor na frase destacada e entrada suave do título inicial",
  "alteracoes": [
    {
      "tipo": "legenda",
      "alvo": {"frase": "a legenda destaca"},
      "tamanho": 0.82,
      "cor_ativa": "#FFBC66"
    },
    {
      "tipo": "animacao",
      "camada": "titulo",
      "alvo": {"tempo": "00:01.10"},
      "efeito": "fundir"
    }
  ]
}
~~~

~~~bash
python3 -B "$REV" revisar --trabalho "$WORK" --pedido "$WORK/pedido.json"
python3 -B "$REV" voltar --trabalho "$WORK"               # ativa a versão base
python3 -B "$REV" voltar --trabalho "$WORK" --versao v002  # seleciona uma entrega específica
~~~

Na revisão visual, o comando reutiliza o corte, a composição e as palavras alinhadas. O novo MP4 passa pela codificação final e o SRT de texto conserva seu conteúdo. A revisão de tempo reaproveita a montagem e ajusta as marcações e os efeitos que mudaram de posição. Confira o alvo e uma região fora dele antes de entregar. Para o usuário, descreva a mudança e apresente o link do novo arquivo.

## Guardar a edição

`historico.json` registra a versão ativa, o vínculo entre versões e as restaurações. Em `versoes/vNNN/`, `plano.json` guarda o plano completo daquela entrega e `resultado.json` localiza MP4, SRT e a montagem. As pastas de montagem guardam o EDL original, a linha do tempo efetiva, a composição, as legendas alinhadas e os efeitos. Cada entrega continua disponível após uma restauração.

Guarde a pasta de trabalho e os originais juntos em um destino privado para continuar depois. Se retomar em outra máquina, torne os arquivos acessíveis no workspace. Para aplicar um ajuste nas fontes, restabeleça os caminhos dos originais. Para ajustes da montagem já renderizada, use os arquivos de composição salvos. Entregue mídia privada pelo canal de arquivos da tarefa ou pelo destino privado autorizado.
