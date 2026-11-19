# Simulador de AGV autônomo

Aplicação Python/Pygame para estudar locomoção diferencial, encoders, odometria,
ultrassom, mapa de ocupação, exploração por fronteiras e A*. Arena de 1,5 × 1,5 m;
mapa de 30 × 30 células de 5 cm; tabuleiro lógico independente de 5 × 5 posições.

**Interface refatorada:** painel monocromático com temas claro/escuro, seções
Visão geral, Missão, Telemetria, Ambiente e Guia de uso. A vista 3D tem câmera
orbital, zoom e chassi com esteiras; suas alturas são ilustrativas e a física
continua planar. Controles e detalhes: [`UI.md`](UI.md).

```powershell
.\run_simulator.cmd --theme light --view 3d
```

**Atualização de 16/11/2026:** o modo clássico foi preservado e agora convive
com sala desconhecida, mapa expansível, câmera geométrica, blocos móveis e
missões de entrega por contato. Veja [`MISSIONS.md`](MISSIONS.md) para arquitetura,
controles novos, validação e limitações. A grade do operador nesses modos usa
células de **15 cm**, com coordenadas negativas e origem no início do AGV.

Para a demonstração nova, abra normalmente e pressione **F2**, depois **G**.
Isso carrega a sala demonstrativa sem revelar sua geometria ao robô e solicita
o bloco azul quadrado em `(4,0)`. **F1** volta ao clássico; **F3** seleciona missão.

```powershell
# Da raiz D:\AgilV, demonstração completa sem interface:
.\run_simulator.cmd --mode mission --headless
```

## Executar no computador preparado

```powershell
cd D:\AgilV
.\run_simulator.cmd
```

Pressione **E** para explorar. O robô começa parado. A janela apresenta o ambiente
verdadeiro à esquerda, o mapa estimado ao centro e a telemetria à direita.
Os sensores também atualizam o mapa quando o robô está parado ou em modo manual.
Pausa congela física, relógio e sensores.

```powershell
# Demonstração automática estática, sem janela
.\run_simulator.cmd --headless --scenario static --seconds 180

# Os três cenários, mapas, histórico de estados e CSV
.\run_simulator.cmd --headless --all --seconds 180

# Testes e repetição com diferentes sementes
.\.venv\Scripts\python.exe -m pytest simulator -q
.\.venv\Scripts\python.exe simulator\evaluate.py --seeds 1 7 42

# Imagem da interface após uma missão (sem abrir janela)
.\run_simulator.cmd --headless --scenario static --screenshot simulator\outputs\dashboard.png
```

O comando `python` não estava no PATH deste Windows. Foi instalado Python 3.12.10
em `D:\AgilV\.tools\python` e criado um ambiente isolado em `D:\AgilV\.venv`.
O lançador `.cmd` usa esse ambiente; não depende de ativação ou mudanças no PATH.

## Instalação em outro Windows ou Raspberry Pi OS

Requer Python 3.11 ou superior. No Windows, instale Python com suporte a `pip`
e ao comando `python`, depois:

```powershell
cd simulator
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Com o ambiente ativado: `python main.py`. No Linux/Raspberry Pi OS, use
`python3 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt` e
`.venv/bin/python main.py`. O modo headless dispensa display e não importa Pygame.
O modo gráfico necessita SDL/display; não foi testado em um Raspberry Pi físico.

`requirements.txt` define as faixas suportadas. `requirements-lock.txt` registra
as versões exatas validadas neste Windows; não inclui drivers ou bibliotecas GPIO.

## Arquitetura e fluxo de dados

```text
main.py                       CLI, execução gráfica/headless, exportação
config/robot.json              geometria, limites, ruído, sensores, seed
simulation/
  engine.py                   relógio fixo, composição dos dispositivos, CSV
  world.py                    verdade física, colisões e cenários JSON
  physics.py                  integração diferencial e varredura de colisão
  scenarios.py                carregamento dos três cenários
hardware/
  interfaces.py               MotorDriver, EncoderReader, DistanceSensor,
                              PoseEstimator, RobotController
  simulated_motors.py         motores independentes e PID anti-windup
  simulated_encoders.py       quantização, quadratura, perdas e ruído
  simulated_ultrasonic.py     cone multirraio, eco, sem eco, inválido
  raspberry_pi.py             stubs que falham explicitamente sem configuração
robotics/
  models.py, config.py         dados padronizados e validação
  coordinates.py              conversões da arena e tabuleiro
  kinematics.py, odometry.py   cinemática e pose estimada somente por encoders
  mapping.py                  log-odds e modelo inverso de ultrassom
  pathfinding.py              inflação, A* e verificação de diagonais
  exploration.py              grupos de fronteiras e seleção de metas
  motion_controller.py        waypoints e parada de segurança
  state_machine.py            coordenação de autonomia
  robot.py                    fachada reutilizável: observações -> comandos
perception/detector_interface.py  contrato de detector e objetos detectados
visualization/                renderização e controles Pygame
scenarios/                    empty.json, static.json, complex.json
tests/                        testes físicos, robóticos, integrados e gráficos
evaluate.py                   nove missões com sementes 1, 7 e 42
outputs/                      mapas JSON, telemetria CSV, estados e relatórios
```

O fluxo é: comando de velocidade → PID usando velocidade medida pelos encoders →
motor com resposta temporal e aceleração limitada → rotação das rodas → física
verdadeira e encoders → odometria. Os ultrassônicos consultam a geometria verdadeira;
o mapa recebe **somente** suas leituras e a pose estimada. O controlador recebe
mapa, leituras e pose estimada. A verdade física só entra na simulação e na
comparação visual/telemetria; não corrige a odometria.

`Robot.observe()` e `Robot.control()` são pontos de integração com um loop físico:
entregue contagens acumuladas, novas leituras com timestamp monotônico e `dt`,
depois aplique as velocidades angulares retornadas aos drivers reais. O módulo
`robotics` não importa `simulation`, dispositivos simulados nem Pygame; há teste
automático desse isolamento.

## Modelos, coordenadas e segurança

- Todas as unidades internas são SI. Origem no canto inferior esquerdo; +X para
  a direita, +Y para cima; theta positivo anti-horário a partir de +X.
  Arrays usam `[linha_y, coluna_x]`; células são `(coluna, linha)`.
- `grid_to_world`/`world_to_grid` usam 5 cm por padrão. `chess_to_world` e
  `world_to_chess` usam células de 30 cm: A1 é (0,15; 0,15) m e E5 é
  (1,35; 1,35) m. A borda superior/direita é exclusiva nas conversões.
- O chassi retangular é envolvido por um círculo de raio ≈ 6,73 cm para colisões
  e planejamento. Isso é conservador e permite giro seguro sem colisão de cantos.
  A massa é metadado: não há simulação de força, torque ou inércia multicorpos.
- Timestep de 20 ms, independente da taxa de renderização. A interface usa
  acumulador; a escala de tempo muda quantos passos são executados. A física
  nunca recebe pixels. Sob travamentos longos da janela, o tempo de parede é
  limitado por quadro; a simulação fica mais lenta, sem aumentar o timestep.
- Colisões usam subpassos de no máximo 2 mm e 0,03 rad. Uma tentativa bloqueada
  não atravessa a geometria. As rodas ainda podem girar contra o obstáculo,
  produzindo deriva de odometria realista para essa simplificação.
- Motores têm saturação, ganho distinto, resposta de primeira ordem, aceleração
  limitada, PID discreto com integração condicional e frenagem sem integral
  acumulada. Uma pequena zona de repouso representa atrito estático.
- Encoders derivam exclusivamente da rotação da roda. `encoder_ppr` ×
  `encoder_quadrature` é a contagem efetiva por volta. O sentido é assinado;
  a implementação também aceita polaridade invertida.
- `slip_left/right` multiplicam o deslocamento físico, mantendo a rotação medida.
  `odometry_radius_scale` e `odometry_track_scale` simulam má calibração.
  Nenhum desses erros é corrigido usando a pose verdadeira.
- Ultrassom: nove raios por cone de 16°, 10 Hz, 0,65 m de alcance e ruído padrão
  de 2 mm. A leitura é o menor eco do cone; **não** inclui o ângulo do raio que
  atingiu o obstáculo. Leituras abaixo da distância mínima são inválidas.
  Ausência de eco retorna alcance máximo com status próprio.
- O mapa acumula log-odds em [-4, 4]. Livre ≤ -0,45; ocupado ≥ 0,65;
  intermediário/não observado permanece desconhecido. O modelo atualiza células
  que intersectam o cone e distribui ocupação em um arco com incerteza radial.
  Uma célula parcialmente observada pode ser classificada, conforme a resolução
  de 5 cm. Sem eco não limpa além do alcance máximo. Inválidos não alteram o mapa.
- A* usa oito direções e distância euclidiana admissível, sem cortar cantos.
  Infla obstáculos pelo raio do chassi + margem + meia diagonal da célula.
  Células desconhecidas são bloqueadas. Há uma exceção explícita apenas para
  sair da célula atual já ocupada pelo robô, caso ainda não observada; ela não
  altera o mapa e nunca libera célula marcada ocupada ou dentro da inflação.
- A parada de segurança considera alcance, montagem, latência e distância de
  frenagem. Falta de sensor central, leitura inválida ou vencida bloqueia translação
  naquela direção. Com três sensores frontais, **ré manual fica bloqueada**;
  para habilitá-la com segurança, adicione sensor traseiro ao JSON (ângulo pi,
  montagem X negativa). A física suporta ré e possui testes para esse movimento.

## Exploração e estados

| Estado | Processamento e saída |
|---|---|
| IDLE | Aguarda E; motores sem comando de movimento |
| SCANNING | Gira medindo rotação pela odometria; passa a MAPPING após uma volta |
| MAPPING | As amostras novas atualizam o mapa; aguarda estabilização dos motores |
| SELECTING_FRONTIER | Agrupa células livres adjacentes a desconhecidas e busca meta segura |
| PLANNING | A* até a meta; destino inválido volta à seleção |
| NAVIGATING | Segue waypoints pela pose estimada; chegada inicia nova observação |
| REPLANNING | Evidência nova bloqueou célula ou diagonal da rota; recalcula A* |
| STUCK | Parada por alcance ou falta de progresso; descarta meta e tenta nova observação |
| COMPLETED | Não há novas metas seguras segundo o mapa e a política de visitas |
| ERROR | Pose fora da arena, falha de giro/sensores ou cinco falhas consecutivas |

A meta se mantém enquanto a rota for válida, evitando oscilação a cada leitura.
O custo considera distância percorrível e quantidade de células desconhecidas
próximas. Pontos de observação a menos de 12 cm de uma varredura anterior são
evitados. Metas que falharam não são escolhidas novamente antes de outra
varredura; novas observações permitem reconsiderá-las. Após uma rota interrompida,
o robô observa o local novo antes de concluir que não há mais metas.

O motivo de término é exportado e exibido: `no_frontiers`,
`no_reachable_frontiers` ou `no_new_safe_frontier_viewpoints`. **COMPLETED não
significa que 100% da arena foi mapeada**, nem prova que toda área fisicamente
acessível foi explorada. O último motivo corresponde à política de visitas
esgotada, mesmo que restem células de fronteira. Ausência total de leituras válidas
na primeira varredura gera ERROR, não sucesso.

## Controles

| Atalho | Ação |
|---|---|
| E | Iniciar/reiniciar exploração a partir da pose/mapa atuais |
| Espaço | Pausar/continuar |
| R | Reiniciar cenário, pose, mapa, relógio, RNG, encoders e missão |
| M | Alternar manual/autônomo |
| Setas | Avançar/recuar/girar no modo manual; respeita parada de segurança |
| + / - | Escala de simulação entre 0,25× e 8× |
| V / P | Mostrar sensores / planejamento |
| 1 / 2 / 3 | Arena vazia / estática / complexa |
| B / C, depois clique esquerdo | Inserir retângulo / círculo no painel verdadeiro |
| Clique direito | Remover obstáculo do painel verdadeiro |
| S / T | Salvar mapa JSON / telemetria CSV |
| F5 / F9 | Salvar / carregar `outputs/scenario.json` |
| Esc | Sair |

Obstáculos sobre o robô atual, sobre sua posição inicial ou fora da arena são
rejeitados. Editar o ambiente não edita o mapa interno. Obstáculos removidos
desaparecem do mapa progressivamente com novas leituras. R restaura o cenário
selecionado/carregado, descartando edições não salvas. F9 reinicia a simulação
com o cenário salvo. Arquivos de exportação com o mesmo nome são substituídos.

Um exemplo de sensor traseiro para adicionar a `sensors` em `config/robot.json`:

```json
{"name":"rear","x":-0.045,"y":0,"angle":3.141592653589793,
 "minimum":0.015,"maximum":0.65,"aperture":0.27925268,
 "frequency":10,"rays":9,"noise":0.002,"invalid_probability":0.0}
```

## Validação e resultados

Os testes cobrem conversões, curvas/retas/giro/ré, PID/anti-windup, encoders,
odometria, perdas, deriva por deslizamento, ultrassom, limites de atualização do
mapa, A* ótimo em grade aberta, cantos, inflação, inacessibilidade, fronteiras,
paradas de segurança, replanejamento, falha dos sensores, determinismo, pausa,
reset, cenários JSON, exportações, controle e renderização da interface.

A demonstração usa decisões reais baseadas no mapa e sensores: não há lista
pré-programada de movimentos nem cópia do ambiente verdadeiro. A validação com
seeds 1, 7 e 42 executa nove missões e salva `outputs/validation.json`. Resultados
numéricos finais e comandos executados ficam em [`VALIDATION.md`](VALIDATION.md).

O CSV inclui tempo, estado, motivo, duas poses, erro, velocidades, contagens,
leituras/status de todos os sensores, células conhecidas, distância, objetivo,
colisões, replanejamentos e metas alcançadas. O percentual usa apenas as células
classificadas do mapa interno, inclusive ocupadas; não mede uma comparação com
o mundo verdadeiro. Logs de transições estão disponíveis com `--verbose`.
Headless retorna código 1 em ERROR/timeout e 2 para configuração/arquivo inválido.

## Limitações conhecidas

1. O mapa não é SLAM: deriva de encoders deforma a geometria e pode comprometer
   navegação. Não há correção por câmera, IMU ou fechamento de ciclo.
2. Ultrassom não modela reflexão especular, material, multipercurso ou interferência
   entre sensores. Ecos geram arcos e paredes espessas; com inflação conservadora,
   podem bloquear passagens fisicamente abertas. Regiões oclusas permanecem
   desconhecidas. A cobertura não é garantida, principalmente no cenário complexo.
3. A política de evitar observações muito próximas é uma heurística finita;
   pode encerrar com fronteiras conhecidas já visitadas e sem ganho de informação.
4. O modelo cinemático não estima torque, consumo, força de contato ou deformação.
   A parada de emergência simulada não substitui dispositivo de segurança real.
5. Os três cenários originais continuam estáticos. Seis salas adicionais contêm
   blocos móveis e missões de empurrão, descritas em `MISSIONS.md`. Não há YOLO
   real, fusão de IMU, dinâmica de forças completa ou validação física.
6. A interface foi verificada por renderização e eventos Pygame automatizados
   no Windows. O comportamento em hardware real/Raspberry Pi permanece não validado.

## Próximos passos para Raspberry Pi 4

1. Confirmar dimensões, raio efetivo, distância entre rodas, CPR dos encoders,
   modelo da ponte H, alimentação e níveis elétricos dos sensores. Nenhum pino
   foi presumido.
2. Implementar os contratos `MotorDriver`, `EncoderReader` e `DistanceSensor`
   em `hardware/raspberry_pi.py`; os stubs atuais recusam execução.
3. Medir velocidade por incrementos reais, ajustar PID em bancada com rodas
   suspensas e configurar limites/watchdog e parada física independente.
4. Alimentar `Robot.observe()`/`Robot.control()` com timestamps monotônicos;
   escalonar ultrassônicos para reduzir interferência e calibrar montagem/ruído.
5. Validar odometria em distâncias e giros conhecidos. Depois adicionar IMU ou
   câmera com um novo `PoseEstimator`, sem introduzir acesso à verdade simulada.
6. Implementar `ObjectDetector.detect()` para cor/forma/pose/confiança/dimensões;
   só então desenvolver planejamento de contato e empurrão dos blocos.
