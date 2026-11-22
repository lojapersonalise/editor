# Plano de edição

`analisar` gera `analise.json`, `plano.json`, folhas de contato e transcrições por fonte. `renderizar` lê o plano padrão dessa pasta ou um JSON passado em `--plano`. A análise usa IDs `v1`, `v2` e assim por diante na ordem de entrada. Reuse a análise quando os arquivos originais forem os mesmos.

## Estilos

| Estilo | Ritmo e imagem | Legendas |
| --- | --- | --- |
| `reels` | Cortes mais próximos da fala, zooms leves entre trechos e dissoluções em mudanças selecionadas | Grupos curtos e destaque mais visível |
| `comercial` | Tempo para ler e ver o produto, inserção de títulos curtos e enquadramento estável | Cor de destaque configurável, útil para nomes e benefícios |
| `cinematografico` | Pausas mais longas, aproximações discretas, transições suaves | Grupos mais longos com movimento sutil |
| `auto` | Usa Reels para vídeo curto e vertical e cinematográfico nos demais casos. Escolha comercial quando o pedido ou a imagem indicar foco em produto | Segue o estilo selecionado |

## Campos

`trechos` é a lista ordenada de intervalos a manter, em segundos da fonte. Use a própria gravação para conferir cortes difíceis. `preservar_pausas` protege todo o trecho. Se só uma pausa importa, delimite uma faixa em torno dela. Para material sem fala, a remoção automática de pausas fica desativada. `foco_x` e `foco_y` opcionais vão de 0 a 1 e podem identificar onde o produto está se for necessário reenquadrar.

`formato` aceita `original`, `9:16`, `16:9`, `4:5` e `1:1`. `resolucao` opcional recebe `[largura, altura]` em pixels pares. `fps` aceita 24, 25, 30, 48, 50 e 60. Quando omitido, use a taxa mais próxima da primeira fonte.

`cor` aceita `natural` e `original`. `luz` é uma correção de brilho entre −0,05 e 0,05. `reducao_ruido` aceita `auto`, `leve`, `forte` e `nenhuma`. Use os valores de ruído e a escuta para proteger a voz e a ambiência. `ganho_db` pode equilibrar um trecho antes da normalização final.

`legendas` aceita `ambas`, `embutidas`, `srt` e `nenhuma`. `destaques` associa palavras ou expressões faladas a cores RGB. `cor_legenda` altera a cor da palavra ativa comum. `correcoes` corrige grafias na legenda e no SRT sem mudar o áudio. Confira nomes e dados no original.

`titulos` aceita texto, início e fim em segundos **da montagem**, após os cortes. Use a fração opcional `altura` de 0,13 a 0,80 para posicionar o centro do título. Use no máximo o necessário para explicar o material. `zooms` e `transicoes` são booleanos. Em transições, poucos quadros da imagem anterior se dissolvem sobre a seguinte e a duração e o áudio permanecem alinhados.

```json
{
  "estilo": "comercial",
  "formato": "9:16",
  "fps": 30,
  "remover_pausas": true,
  "trechos": [
    {"fonte": "v1", "inicio": 1.2, "fim": 6.8, "foco_x": 0.52},
    {"fonte": "v2", "inicio": 0.4, "fim": 4.9, "preservar_pausas": true}
  ],
  "titulos": [{"texto": "Detalhes do acabamento", "inicio": 0.3, "fim": 2.4}],
  "legendas": "ambas",
  "destaques": {"acabamento": "#FFC777", "personalizado": "#6BE5D4"},
  "correcoes": {},
  "zooms": true,
  "transicoes": true,
  "cor": "natural",
  "reducao_ruido": "auto"
}
```

Se o vídeo já tiver legendas visíveis, verifique se o pedido exige outra camada. `legendas: "srt"` entrega a faixa separada sem sobreposição visual. Para controlar um trecho com pausa deliberada ou fala inexata, revise o trecho original e edite a seleção. Use `resultado.json` para localizar o corte, a composição, a checagem de áudio e os resultados finais.

Depois da entrega, use [as revisões conversacionais](revisoes.md) para aplicar mudanças à versão ativa.
