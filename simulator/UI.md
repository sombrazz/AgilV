# Interface do laboratório AGILV

A interface é o cliente Pygame do simulador Python. Os valores exibidos são
simulados; não há conexão com o veículo físico.

Da raiz `D:\AgilV`:

```powershell
.\run_simulator.cmd
.\run_simulator.cmd --mode unknown --scenario room_simple
.\run_simulator.cmd --theme light --view 2d
```

O tema escuro e a vista 3D são os padrões. O botão **Tema** alterna claro/escuro
durante a execução. `--theme` e `--view` escolhem a aparência inicial.

## Seções

| Seção | Uso |
| --- | --- |
| Visão geral | Operar e comparar ambiente verdadeiro com mapa estimado. |
| Missão | Selecionar cor/forma, informar destino X/Y e acompanhar o controlador. |
| Telemetria | Gráficos dos últimos 60 s, poses, erro, tração, encoders e sensores. |
| Ambiente | Escolher modo/cenário, editar geometria, colocar o AGV e exportar dados. |
| Guia de uso | Roteiro e atalhos disponíveis dentro da aplicação. |

Navegação, exploração, pausa, reinício e escala de tempo permanecem acessíveis
durante a rolagem. A barra inferior apresenta o resultado das ações. Em janelas
estreitas, os painéis se empilham; use a roda fora da cena 3D para rolar.

## Vista 3D

- Botões **2D / 3D**, ou **D**, alternam a vista do ambiente verdadeiro.
- Arraste com o botão esquerdo para orbitar.
- Use a roda sobre a cena para aproximar/afastar.
- Arraste com o botão central para deslocar a câmera.
- **Focar AGV** aproxima e centraliza a posição atual; a câmera não o segue.
- **Redefinir**, ou **H**, restaura a câmera.

A cena usa projeção ortográfica por software, volumes sombreados, sombras no
chão, esteiras, sensores e trajetória. Não depende de GPU/OpenGL nem de novos
pacotes. As alturas, detalhes do chassi e bordas elevadas são ilustrativos.
A física e o planejamento continuam em 2D; não há reconstrução 3D por câmera.
A ordenação de faces é aproximada, sem buffer de profundidade.

O mapa à direita usa exclusivamente dados disponíveis ao robô. Orbitar a cena
não altera sensores, evidências, odometria ou decisões de navegação.

## Edição e missões

Selecionar retângulo, círculo, bloco ou posicionamento do AGV volta à vista 2D.
Clique no ambiente verdadeiro para aplicar a ferramenta. **Cursor**, ou **Esc**,
encerra a edição; **Esc** sem ferramenta ativa fecha a aplicação. A orientação
de colocação pode ser ajustada pelo botão em Ambiente ou por **[ / ]**.
Edições físicas só entram no mapa por novas observações dos sensores.

Na seção Missão, os seletores de cor e forma percorrem as classes disponíveis.
X/Y aceitam valores assinados em células de 15 cm. Também é possível clicar em
uma célula conhecida e livre do mapa. **Enter** confirma; **Tab** troca o campo.
**Iniciar missão / G** começa a busca e **Cancelar e parar / U** interrompe-a.
A faixa de etapas acompanha o estado atual do controlador e pode voltar a uma
etapa anterior durante replanejamentos. Ela não é um percentual de conclusão.

## Interpretação da telemetria

- As poses verdadeira e estimada têm referenciais identificados. O erro de
  posição é calculado pelo motor no mesmo referencial.
- O percentual do mapa significa células classificadas / células alocadas.
  No mapa expansível, a base pode crescer e o percentual diminuir.
- Sem eco, inválido e aguardando são estados distintos, não distância zero.
  Os detalhes mostram distância reportada, estado e idade da leitura.
- Os gráficos usam registros reais do motor da simulação; pausa congela os
  dados e reinício descarta o histórico do experimento.
- As cores semânticas dos objetos são preservadas nos dados e escritas nas
  etiquetas; o desenho da interface permanece monocromático.

## Organização e validação

`dashboard.py` trata eventos; `workbench.py` organiza a apresentação;
`mission_form.py` apresenta a configuração da missão; `renderer.py` desenha os
painéis; `scene3d.py` contém a câmera e a extrusão visual; `theme.py` define os
tokens claro/escuro. A lógica de física, percepção e navegação foi preservada.

```powershell
.\.venv\Scripts\python.exe -m pytest simulator -q
```

Os testes de interface usam SDL dummy e eventos Pygame, incluindo câmera,
isolamento do mapa, cabeçalho fixo, temas e layouts de 420, 800 e 1440 pixels.
Capturas locais da revisão visual ficam em `outputs/ui_review/`.
