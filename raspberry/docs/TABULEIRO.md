# Arena física e modo Tabuleiro

A arena mede **150 × 150 cm**. A configuração padrão divide cada lado em oito casas de **18,75 cm**. Marque **A1** no canto inferior esquerdo ao olhar o tabuleiro, com as letras crescendo para a direita e os números para cima. Se a arena tiver menos divisões, ajuste `tabuleiro.divisoes` em `config/agv.json` para o número de casas em cada lado, de 2 a 8.

## Calibrar

| Campo em `config/agv.json` | Como preencher |
| --- | --- |
| `tabuleiro.bloqueadas` | Casas ocupadas por obstáculos fixos, por exemplo `["C4", "C5"]`. A lista vazia representa uma arena livre. |
| `tabuleiro.cm_por_pulso` | Desloque o chassi em linha reta e divida a distância medida em centímetros pela diferença de pulsos. |
| `tabuleiro.sinal_giro` | Use `1` se um giro à esquerda produzir valor Z positivo no painel. Use `-1` se produzir valor negativo. Mantenha o chassi parado ao iniciar o servidor para medir o viés. |
| `tabuleiro.raio_chassi_cm` | Meça a distância do centro de giro até a extremidade mais distante do chassi com garra aberta. |
| `tabuleiro.alcance_garra_cm` | Meça do mesmo centro de giro até o centro do bloco retido na garra. |
| `tabuleiro.raio_bloco_cm` | Meça do centro do bloco até seu canto mais distante na vista superior. |
| `garra` e `coleta` | Calibre os pulsos e a faixa do ultrassom na posição de encaixe. O máximo de encaixe precisa ser maior que o mínimo. `inicio_max_cm` também precisa acomodar a aproximação a partir da folga frontal. |

`--cm-por-pulso` e `--sinal-giro` substituem os valores do JSON para a sessão. Calibre também a potência e as folgas laterais para a arena real e confira a retenção do bloco com a garra comandada. [Controle do Raspberry](../README.md)

## Entregar de D5 para A1

1. Na pasta `raspberry`, rode `python3 agv.py checar` e depois `python3 painel.py --hardware --api-only --bind 0.0.0.0`. No notebook, abra o painel e conecte ao Pi.
2. Posicione o centro do AGV em uma casa inicial livre com espaço para o chassi, por exemplo C3. Aponte a frente para uma das quatro direções do tabuleiro. Para usar a sugestão da câmera, abra a garra no modo Manual. Em **Visão geral → Missão e operação**, selecione **Assistido**, escolha a casa e a direção e clique em **Confirmar pose inicial**.
3. Escolha **D5** como casa do bloco e **A1** como entrega. Se a câmera reconhecer um cubo centralizado e houver eco frontal recente, o painel pode sugerir a casa estimada. Confira a casa e clique em **Coletar e entregar**.
4. O Pi valida a rota, procura o eco na aproximação prevista e comanda a garra. A posição de soltura considera o alcance da garra para colocar o bloco na casa escolhida. A indicação de conclusão usa a pose estimada e o comando de abertura. Confira a entrega visualmente.

Posicione o bloco perto do centro de sua casa e mantenha a arena livre durante a missão. A odometria de um encoder e da IMU acumula erro com derrapagem. Reconfirme a pose após mover o chassi à mão ou retomar uma missão cancelada. O alcance útil diminui quando o chassi ou a carga exigem folga maior que o espaço ao redor do destino. Durante o transporte, o bloco pode ocultar o ultrassom frontal. O controlador usa as folgas laterais e a rota conhecida nessa etapa. Supervisione a execução e mantenha o corte físico dos motores acessível.

### Comandos HTTP

Envie objetos JSON com o campo `command` a `POST /api/comando`.

| Comando | Função |
| --- | --- |
| `assistido` | Seleciona o mapa conhecido. |
| `referencia C3 E` | Declara o centro do chassi em C3, à frente de D3. Rumos disponíveis são `E`, `N`, `O` e `S`. |
| `entregar D5 A1` | Solicita coleta em D5 e entrega em A1. |
| `stop` | Solicita parada e cancela a missão em andamento. |

`GET /api/estado` mostra a fase da missão, a casa estimada do AGV e os endereços da coleta e da entrega no campo `tabuleiro`.
