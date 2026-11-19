# Relatório de validação — 15/11/2026

## Atualização de missões — 16/11/2026

Suíte ampliada: **57 testes aprovados**, cobrindo também referencial local,
coordenadas negativas, expansão/timestamps/limites de mapa, câmera/oclusão,
observações estimadas, empurrão contínuo, proibição de tração, busca com apoio,
missões completas, bloqueios, replanejamento, cancelamento e controles novos.
O XML atualizado está em `outputs/tests.xml`.

`evaluate_missions.py --seeds 1 7 42` executou 18 missões: **12 entregas
confirmadas e seis bloqueios esperados**, sem timeout e sem falso sucesso.
Todas as entregas ficaram fisicamente a menos de 2 cm do destino e não tiveram
colisão bloqueante. A conferência física é feita apenas pelo avaliador.

| Cenário | Destino | Resultado nas três sementes | Tempo, seed 42 |
|---|---|---|---:|
| room_simple | (4,0) | Entrega confirmada | 30,22 s |
| room_hidden | (5,2) | Entrega confirmada após encontrar bloco oculto | 88,72 s |
| room_unknown_goal | (8,0) | Entrega confirmada após explorar destino | 79,32 s |
| room_negative | (2,-2) | Entrega confirmada em referencial girado | 43,22 s |
| room_replan | (4,0) | Bloqueio por sobrecarga e localização incerta | 26,36 s |
| room_impossible | (4,0) | Bloqueio por falta de rota/apoio seguro | 98,88 s |

No cenário de obstáculo inesperado, a parede nova surge aos 15 s atrás do bloco.
Houve 2–3 episódios de contato resistido antes do alarme; nada atravessou a parede.
O AGV não confirmou entrega nem prosseguiu com odometria comprometida. Replanejamento
de aproximação após nova evidência é exercitado separadamente por teste automatizado.

A regressão clássica foi repetida nas nove combinações de cenário/semente: os
resultados abaixo foram preservados, sem colisões ou timeout. A imagem nova da
interface foi renderizada e inspecionada em `outputs/mission_demo.png`.

**Limitação adicional testada:** destino `(3,7)` em room_simple terminou bloqueado
após 20 empurrões, aproximadamente 5,6 cm antes do destino, porque o mapa conservador
não validou o último trecho. Esse caso não é contado como entrega bem-sucedida.
Os sensores traseiro e de esforço adicionados à simulação, e os requisitos para
hardware, estão documentados em `MISSIONS.md`.

O restante deste relatório registra a validação original do modo clássico.

Ambiente: Windows x64, Python 3.12.10, NumPy 2.5.5, Pygame 2.6.1 e Pytest 9.2.0.
As versões instaladas estão registradas em `requirements-lock.txt`.

## Testes automatizados

Comando executado a partir de `D:\AgilV`:

```powershell
.\.venv\Scripts\python.exe -m pytest simulator -q --junitxml=simulator/outputs/tests.xml
```

**28 testes passaram em 2,01 s.** Relatório estruturado: `outputs/tests.xml`.
Inclui testes de renderização/eventos Pygame com vídeo dummy, sem depender de
interação humana, e execução completa da exploração nos três cenários.

## Demonstração dos três cenários

```powershell
cd D:\AgilV\simulator
..\.venv\Scripts\python.exe main.py --headless --all --seconds 180 --screenshot outputs/complex_dashboard.png
```

Seed 42, configuração `config/robot.json`, saída 0:

| Cenário | Tempo simulado | Células classificadas | Cobertura | Distância estimada | Metas alcançadas | Replanos | Colisões |
|---|---:|---:|---:|---:|---:|---:|---:|
| Vazio | 57,00 s | 887/900 | 98,56% | 2,047 m | 3 | 1 | 0 |
| Estático | 52,46 s | 673/900 | 74,78% | 2,290 m | 2 | 4 | 0 |
| Complexo | 41,30 s | 518/900 | 57,56% | 1,412 m | 2 | 3 | 0 |

Todos terminaram em `COMPLETED` com motivo `no_reachable_frontiers` e sem timeout.
Os motores estavam parados ao final. O erro de posição, sem deslizamento
adicionado, foi inferior a 0,15 mm nas três missões. Esse erro pequeno reflete o
modelo ideal sem SLAM, não uma previsão de precisão para o robô físico.

Arquivos: `outputs/summary.json`, `outputs/{empty,static,complex}_map.json`,
`outputs/{empty,static,complex}_telemetry.csv` e os respectivos `*_states.json`.

## Variação de sementes

```powershell
..\.venv\Scripts\python.exe evaluate.py --seeds 1 7 42
```

Nove missões completadas, nenhuma colisão e nenhum timeout; saída 0.
Cobertura observada:

| Cenário | Mínima | Máxima |
|---|---:|---:|
| Vazio | 98,56% | 98,67% |
| Estático | 74,78% | 77,67% |
| Complexo | 57,44% | 57,56% |

Resultado detalhado: `outputs/validation.json`. A semente afeta os sensores e
dispositivos por geradores separados. Um teste adicional repete exatamente
duas execuções com ruído de motor, encoder e perda de pulsos ativados.

## Interface

As imagens `outputs/dashboard.png` (estático) e
`outputs/complex_dashboard.png` (complexo) foram geradas pela própria aplicação.
A interface foi inspecionada visualmente: painéis, mapa, trajetória, estado,
telemetria, legenda e motivo de encerramento aparecem sem sobreposição.
Os testes exercitaram iniciar, pausar, alternar modo, editar obstáculos, salvar
e carregar cenário, exportar dados e reiniciar. Não houve teste de bancada
nem execução em Raspberry Pi.

## Interpretação dos resultados

Cobertura significa células classificadas usando somente leituras e odometria.
Não é a porcentagem de área realmente acessível nem de acertos contra o mundo.
Uma missão pode encerrar corretamente com regiões desconhecidas porque a
inflação conservadora e os arcos do ultrassom impedem rotas no mapa estimado.
O cenário complexo demonstra essa limitação. O simulador não declara exploração
integral da arena e não preenche regiões oclusas artificialmente.

Blocos empurráveis, câmera/YOLO, fusão IMU, SLAM e drivers GPIO não fazem parte
desta versão. Os contratos para percepção e adaptação ao Raspberry Pi estão
implementados e documentados no README.
