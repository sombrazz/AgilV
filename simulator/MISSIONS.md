# Salas desconhecidas e missões de entrega

Atualização integrada ao AGV LAB em 16/11/2026. O motor de simulação, a física,
os encoders, o PID, a odometria, o mapa, o A* e a interface originais foram
reaproveitados. Não há um segundo simulador nem roteiros de movimento.

## Como usar

```powershell
cd D:\AgilV
.\run_simulator.cmd
```

1. **F2** seleciona sala desconhecida. Ao sair do clássico sem blocos, a interface
   carrega uma sala demonstrativa com bloco azul. Suas dimensões/obstáculos não
   são entregues ao robô.
2. Opcional: **O**, ajuste orientação com **[ / ]** e clique na arena esquerda
   para posicionar o AGV. A pose torna-se `(0,0,0)` no mapa local. **J** redefine
   a origem na pose física atual, reiniciando mapa, estimativas e missão.
3. **E** explora; **G** inicia a missão selecionada, explorando quando necessário.
   Para a primeira demonstração, mantenha azul, quadrado e destino `(4,0)`.
4. Clique nos botões de cor/forma para alternar. Clique em X/Y, use Backspace e
   digite inteiros, inclusive negativos. Enter encerra edição; Tab troca campo.
   Um clique em célula conhecida livre do mapa também seleciona o destino,
   arredondado à grade do operador e validado novamente.
5. **U** cancela e para; **E** cancela a missão e retoma exploração. **F1** volta
   ao clássico; **F3** seleciona missão. Trocar modo reinicia o mapa/referencial.

Controles anteriores preservados: Espaço pausa, R reset, M/Setas manual, +/-
velocidade, V/P sensores/planejamento, B/C + clique obstáculos, direito remove,
S/T mapa/CSV, F5/F9 cenário. **N** + clique insere bloco com cor/forma selecionadas.
**F4** percorre as seis salas de validação. A demonstração padrão dispensa seleção
prévia de uma sala.

```powershell
# Demonstração padrão, sem janela
.\run_simulator.cmd --mode mission --headless

# Exploração com pose inicial arbitrária (m, m, rad globais)
.\run_simulator.cmd --mode unknown --headless --start-pose 0.4 1.0 1.2

# Bloco inicialmente oculto e entrega com mudança de direção
.\run_simulator.cmd --mode mission --scenario room_hidden --destination 5 2 --headless

# Coordenadas negativas e referencial inicialmente girado 90 graus
.\run_simulator.cmd --mode mission --scenario room_negative --destination 2 -2 --headless

# Validações
.\.venv\Scripts\python.exe simulator\evaluate_missions.py --seeds 1 7 42
.\.venv\Scripts\python.exe simulator\evaluate.py
.\.venv\Scripts\python.exe -m pytest simulator -q
```

CLI: `--color` blue/red/green/yellow; `--shape` square/rectangle/circle;
`--destination X Y` recebe inteiros do operador. Sem `--scenario`, modos novos
usam room_simple; clássico continua em static. `--load-scenario` aceita JSON.
Saída 1 indica bloqueio/falha/timeout; 2 indica configuração ou arquivo inválido.

## Referencial e mapa

`robotics/frames.py` aplica translação e rotação matematicamente inversas entre
global/local. O transformador físico fica no simulador para visualização e testes;
a odometria nova começa apenas com `Pose(0,0,0)`. X aponta à frente inicial,
Y à esquerda e theta é anti-horário.

`operator_to_metric(i,j)` retorna `(0.15*i, 0.15*j)`. A célula i cobre o intervalo
`[0.15*i-0.075, 0.15*i+0.075)`. A inversa usa `floor(valor/0.15+0.5)`; empates
vão ao índice mais positivo, inclusive para negativos. `(0,0)` é o centro da origem.

`ExpandingOccupancyGrid` mantém resolução de 5 cm e começa com 11 × 11 células.
Cresce em blocos de dez células por lado necessário, usando apenas pose estimada
e alcance observado. A matriz quadrada alocada não representa o tamanho real
da sala. Células novas permanecem desconhecidas; sua borda não vira parede física.

Cada célula possui log-odds, estado observado e timestamp. A probabilidade é
`1/(1+exp(-log_odds))`. A exportação inclui esses dados e a origem métrica.
`layout_revision` invalida planos indexados quando a matriz muda de origem;
objetos/metas mantêm coordenadas métricas estáveis.

Limites configuráveis: 241 células por lado (58.081 no total), exploração 600 s,
sem progresso 120 s e missão 240 s. Exceder memória para com `map_memory_limit`.
O percentual exibido é conhecido/alocado; pode diminuir ao expandir e **não**
representa a porcentagem conhecida da sala física.

## Câmera, objetos e separação de dados

`hardware/simulated_camera.py` simula montagem, campo de visão de 105°, alcance
1,2 m, 12 Hz, ruído e oclusão por paredes/obstáculos/outros blocos. A saída
`VisualObservation` possui ID, cor, forma, direção, distância, confiança,
dimensões e timestamp. Não contém posição global verdadeira.

`perception/object_map.py` converte observações com a **pose estimada** e mantém
um histórico limitado de posições. Erros de classe configuráveis retornam baixa
confiança e são rejeitados. IDs persistentes são uma simplificação de rastreamento;
YOLO/OpenCV reais precisarão de tracking e estimativa de distância.

Ecos compatíveis com um objeto observado são associados à camada móvel: liberam
o espaço medido antes dele, sem convertê-lo em parede estática. Objetos estimados
entram separadamente como obstáculos no A*. Para manipulação, o bloco selecionado
e suas posições previamente observadas são separados da camada estática. Evidência
estática posterior prevalece sobre inferências de regiões anteriormente ocupadas.

Os módulos `robotics` e `perception` não importam simulação nem Pygame. Só os
adaptadores simulados consultam física para gerar observações. Os testes usam
verdade física separadamente como verificador, nunca como entrada do planejador.

## Física e planejamento de empurrões

Blocos possuem identidade, cor/forma, dimensões, pose, movimento e velocidade
máxima. Quadrados/retângulos usam disco circunscrito; círculos usam o raio.
Orientação é preservada, sem torque ou rotação de contato.

Em subpassos de até 2 mm, `World.try_robot_motion` verifica contato frontal,
movimento na direção do bloco e espaço para o deslocamento mínimo necessário.
Não há tração de blocos, empurrão em cadeia nem sobreposição permitida com
paredes/obstáculos/outros blocos. O planejador só comanda rodas; não edita poses.

`PushSearch` busca estados `(célula do bloco, lado do robô)` em quatro direções,
com passos de 5 cm. Cada transição exige um A* de acesso ao apoio atrás do bloco,
considerando os dois corpos e outros objetos. O destino e o disco do bloco
precisam de região conhecida livre. O plano guarda apoios, rotas do AGV e segmentos
do bloco. São até duas expansões por atualização e no máximo 2.000 estados.

A aproximação termina com tolerância de 4 mm no apoio. Depois o robô alinha,
empurra a até 4,5 cm/s e acompanha a câmera. Antes de trocar o lado do empurrão,
afasta-se do contato e recalcula acesso. Mudanças de mapa no caminho/próxima
célula, perda visual, desvio lateral e falta de progresso causam parada e
recuperação/replanejamento, sujeitos a limites finitos.

A parada ultrassônica permite contato somente com eco fresco compatível com o
bloco selecionado, em baixa velocidade. Outros ecos e leituras inválidas/vencidas
continuam bloqueando translação.

## Estados e confirmação de entrega

A máquina clássica é chamada para exploração e cede os comandos durante a missão:

`INITIALIZING → SEARCHING_OBJECT → OBJECT_DETECTED → CHECKING_DESTINATION`.

Informação insuficiente leva a `EXPLORING`, priorizando fronteiras próximas ao
destino. Informação suficiente leva a `PLANNING_PUSHES → APPROACHING_OBJECT →
ALIGNING_FOR_PUSH → EXECUTING_PUSH → VERIFYING_OBJECT_POSITION`.

Mudança de lado usa `REPOSITIONING`; problemas usam `RECOVERING/REPLANNING`.
Terminais: `MISSION_COMPLETED`, `MISSION_BLOCKED`, `MISSION_FAILED`, com motivo.
O sucesso exige parar e obter **três frames distintos posteriores à chegada**,
com posição estimada a menos de **2,5 cm** do destino. Dados antigos não confirmam
entrega. Os testes verificam a posição física de forma independente.

## Sensores adicionais necessários à segurança

Os modos novos ativam um ultrassom traseiro virtual (`mission_rear_sensor`) para
afastamento seguro antes de mudar de apoio. O clássico conserva seus três sensores.
Sem leitura traseira válida, ré permanece bloqueada.

Foi adicionado `DriveFeedbackReader`: alarme de esforço/sobrecarga do acionamento.
O adaptador simulado aproxima um alarme de corrente após 60 ms de movimento
resistido. Entrega apenas booleano e timestamp, nunca pose ou geometria. O alarme
interrompe a missão com `drive_overload_localization_uncertain`; não corrige odometria.

Isso evita o falso sucesso observado quando um bloco preso faz as rodas girarem
sem deslocamento: encoders e câmera próxima podem aparentar progresso no mapa
estimado. **O hardware físico precisará de sensor de corrente, alarme de stall
do driver ou recurso equivalente calibrado.** Essa proteção não deve ser presumida
em um robô sem a instrumentação correspondente.

## Arquivos adicionados e adaptados

| Área | Arquivos principais |
|---|---|
| Coordenadas | novo `robotics/frames.py` |
| Mapa/navegação | adaptados `mapping.py`, `pathfinding.py`, `exploration.py`, `state_machine.py` |
| Missões | novos `robotics/missions.py`, `push_planning.py`; adaptado `robot.py` |
| Visão | novos `perception/observations.py`, `object_map.py`, `hardware/simulated_camera.py`; ampliado `detector_interface.py` |
| Contato | novo `simulation/blocks.py`; adaptados `world.py`, `physics.py` |
| Segurança | novos `hardware/drive_feedback.py`, `simulated_drive_feedback.py`; adaptado `motion_controller.py` |
| Integração | adaptados `engine.py`, `main.py`, `robotics/config.py`, `config/robot.json` |
| Interface | novo `visualization/mission_panel.py`; ampliados `renderer.py`, `dashboard.py` |
| Validação | seis `scenarios/room_*.json`, `evaluate_missions.py`, quatro módulos novos de testes e testes gráficos ampliados |

CSV e estados por cenário/seed: `outputs/missions/`; resumo: `validation.json`.
Imagem da demonstração: `outputs/mission_demo.png`. Resultados em `VALIDATION.md`.

## Limitações explícitas

- Não há garantia de entrega para qualquer ambiente/destino. Inflação conservadora,
  arcos de ultrassom, regiões oclusas, busca limitada e resolução de 5 cm podem
  rejeitar soluções fisicamente possíveis ou impedir a tolerância de 2,5 cm.
- No teste adicional `(3,7)` na sala simples, o AGV parou após 20 empurrões perto
  do destino, porque o trecho final passou a ser considerado ocupado/desconhecido.
  Essa combinação terminou bloqueada; não é apresentada como entrega validada.
- Quando um obstáculo novo fica oculto atrás do bloco, pode haver contato resistido
  antes do alarme. A missão para e informa localização incerta; não tenta continuar
  usando uma odometria possivelmente comprometida.
- Sem SLAM ou referência absoluta, deslizamento/calibração incorreta acumulam erro.
  O alarme não detecta toda forma de deriva. Não há YOLO/OpenCV real, IMU, torque,
  rotação de blocos, empurrão simultâneo ou validação em Raspberry Pi.
- A interface foi verificada por renderização/eventos automatizados no Windows.
  Grades muito grandes e buscas difíceis ainda podem reduzir a taxa de quadros.

## Raspberry Pi 4

Reutilize `Robot.observe`/`Robot.control` com encoders, ultrassom,
`VisualObservation` e `DriveFeedback` reais. Os stubs em `hardware/raspberry_pi.py`
recusam execução até que câmera, corrente e demais dispositivos sejam especificados.

Calibre raio/bitola/CPR, PID, limites, posição/orientação/latência dos sensores,
intrínsecos/extrínsecos da câmera, estimativa de distância/dimensões, tracking de
IDs, classificação/confiança, corrente normal/bloqueada e limiar/tempo do alarme.
Valide primeiro com rodas suspensas e parada física independente. A execução
no robô real não foi validada.
