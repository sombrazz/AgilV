# Controle do AGILV no Raspberry Pi 4

O programa em `agv.py` controla as duas esteiras pelo L298N, aciona os dois servos da garra e lê os três ultrassons, o encoder e a IMU MPU-6050. O modo interativo tem direção manual e coleta assistida. O painel web também oferece uma missão por casas na arena física. [Modo Tabuleiro](docs/TABULEIRO.md)

## Estrutura

```text
raspberry/
├── agv.py e painel.py     # Entradas da CLI e do servidor HTTP
├── agilv_pi/              # Drivers, controle, estação e API
│   └── navegacao/         # Odometria, mapa conhecido e execução da missão
├── config/                # Pinagem, movimentos e calibração do tabuleiro
├── docs/                  # Ligações e guia de operação
├── tests/                 # Testes de software e hardware simulado
└── visao/                 # Inicializadores da câmera e do YOLO
```

## Ligações

Os números em `config/agv.json` são BCM. A tabela reproduz os sinais de `docs/ligacoes.txt`.

| Sinal | GPIO BCM | Pino físico |
| --- | --- | --- |
| MPU-6050 SDA / SCL | 2 / 3 | 3 / 5 |
| L298N IN1 / IN2 | 5 / 6 | 29 / 31 |
| L298N IN3 / IN4 | 7 / 1 | 26 / 28 |
| Encoder | 13 | 33 |
| Servo esquerdo / direito | 23 / 24 | 16 / 18 |
| Ultrassom dianteiro TRIG / ECHO | 21 / 20 | 40 / 38 |
| Ultrassom esquerdo TRIG / ECHO | 26 / 19 | 37 / 35 |
| Ultrassom direito TRIG / ECHO | 27 / 17 | 13 / 11 |

- Em um HC-SR04 de 5 V, use um divisor ou conversor de nível em **cada ECHO** para entregar até 3,3 V ao Pi. Confira também a tensão do sinal do encoder. [GPIO Zero](https://gpiozero.readthedocs.io/en/v1.6.2/api_input.html#distancesensor-hc-sr04)
- Em `ponte_h.habilitacao`, use `"jumpers"` se ambos os jumpers de ENA e ENB estiverem instalados. Nesse modo o PWM vai ao IN da direção escolhida. Use `"gpio"` se ambos os jumpers foram retirados e os enables vão a GPIOs. Nesse caso, preencha `ena` e `enb`. [Datasheet do L298](https://www.st.com/resource/en/datasheet/l298.pdf)
- O GPIO1 é o clock da EEPROM de HAT. O GPIO7 pode ser usado pelo SPI0. Para manter essas ligações, deixe o SPI0 desativado e confira se o GPIO1 está livre de HAT. No arquivo `config.txt` do Pi (em `/boot/firmware/` nas versões recentes), `force_eeprom_read=0` desativa a leitura da EEPROM de HAT no boot, e `disable_poe_fan=1` desativa a sondagem do PoE HAT. Use essas opções se o Pi estiver sem HAT que dependa delas e reinicie com a alimentação dos motores desligada. [GPIO do Raspberry Pi](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html) e [config.txt](https://www.raspberrypi.com/documentation/computers/config_txt.html)
- Alimente os servos pela fonte adequada aos modelos, com GND comum entre Raspberry, sensores, servos e ponte H. Faça os primeiros testes com as esteiras suspensas e mantenha acessível o corte da alimentação dos motores.

## Instalação no Pi

Copie a pasta `raspberry` mantendo a estrutura. Se você já calibrava uma cópia antiga de `agv.json`, transfira os valores para `config/agv.json` ou informe o arquivo existente com `--config`. Use o Python do sistema (3.10 ou mais recente).

```bash
sudo apt update
sudo apt install python3-lgpio
sudo raspi-config
```

Em `Interface Options`, habilite I²C para o MPU-6050 e desabilite SPI0 se mantiver o IN3 no GPIO7. O endereço padrão é 104 (`0x68`). Para AD0 alto, configure 105 (`0x69`). O comando `checar` funciona também no computador, sem bibliotecas de GPIO. [Raspberry Pi OS](https://www.raspberrypi.com/documentation/computers/configuration.html) e [MPU-6050](https://invensense.tdk.com/wp-content/uploads/2015/02/MPU-6000-Register-Map.pdf)

```bash
python3 agv.py checar
python3 agv.py sensores --amostras 10
```

Cubra ou aproxime um objeto de um ultrassom por vez e veja se o lado correspondente muda. O estado `fora de alcance` indica que houve pulso de ECHO completo além do alcance. Ausência de pulso, ECHO preso e amostras antigas bloqueiam movimentos que dependam daquela leitura. Se precisar isolar a IMU para testar os outros sensores, use `sensores --sem-imu`. O encoder informa pulsos de um único canal. Preencha `pulsos_por_volta` para obter RPM sem sinal de direção.

## Calibração

1. Com o chassi suspenso, rode `python3 agv.py teste-motor esquerdo` e `python3 agv.py teste-motor direito`. O lado esquerdo começa configurado no canal A, com IN1 e IN2. Se as esteiras estiverem trocadas, ajuste `canal_esquerdo`. Se uma esteira girar para trás, altere o `inverter_...` correspondente. Use `--re` para conferir o outro sentido.
2. Calibre os servos individualmente com a garra sem carga. Com o braço desacoplado e se o servo aceitar o pulso, use o ponto inicial `python3 agv.py teste-servo esquerdo 1500` e repita para `direito`. Varie pouco a pouco até descobrir os pulsos que abrem e fecham sem forçar os batentes. Grave `aberta_us` e `fechada_us` como pares `[esquerdo, direito]`. Cada servo tem seu próprio pulso, o que permite montar os braços espelhados. `manter_fechada` vem em `false` e pode ser ligado se a garra precisar de PWM contínuo para reter o bloco durante a sessão. Confira a temperatura e a vibração ao usar PWM por software. [lgpio](https://github.com/joan2937/lg/blob/master/PY_LGPIO/lgpio_extra.py)
3. Com a garra aberta, posicione manualmente o bloco na janela física em que ele pode ser agarrado. Observe `status` ou `sensores` e grave os limites `encaixe_min_cm` e `encaixe_max_cm`. A medida começa no transdutor instalado dentro da garra. Calibre também potência, duração dos passos e folgas com base no deslocamento real do chassi.

## Operação

```bash
python3 agv.py operar
```

Digite um comando e pressione Enter.

| Comando | Ação |
| --- | --- |
| `w`, `a`, `d` | Dá um passo para frente ou gira, com verificação dos ultrassons. |
| `s` | Recua até 200 ms com supervisão visual, pois o chassi não tem sensor traseiro. |
| `abrir` / `fechar` | Comanda os dois servos com a tração parada. |
| `pegar` | Abre a garra e avança em passos curtos. Para antes de fechar e confirma três leituras dianteiras dentro da faixa de encaixe. |
| `t w`, `t a`, `t d` | Transporta com a garra comandada para fechar. Cada passo dura até 200 ms. O bloco pode tapar o sensor dianteiro, então esses comandos usam só a proteção lateral e exigem supervisão visual. |
| `soltar` | Abre a garra na área de entrega com a tração parada. |
| `status` | Mostra as distâncias, a idade das medidas, o contador de pulsos e a última posição comandada para a garra. |
| `parar` / `sair` | Para a tração / encerra a sessão. Ctrl+C interrompe um comando e encerra. |

Para coletar, comece com o bloco alinhado e visível pelo ultrassom de frente, dentro de `inicio_max_cm`. Confira visualmente se a garra reteve o bloco antes de transportar. O fechamento dos servos é um comando sem realimentação de força ou posição. A proteção ultrassônica cobre as regiões observadas pelos sensores.

## Painel web

`painel.py` oferece as rotas `/api/estado`, `/api/comando` e `/api/saude`. Para hospedar o site no notebook e deixar a API no Pi, rode o comando abaixo na pasta `raspberry`, onde fica o script de entrada do painel.

```bash
python3 painel.py --hardware --api-only --bind 0.0.0.0
```

O script de entrada carrega `agilv_pi/painel.py` como parte do pacote, o que permite os imports relativos. No painel, selecione **Raspberry Pi** e informe o endereço do Pi. Para hospedar também a interface no Pi, coloque a exportação em `site/out` e omita `--api-only`. A opção `--hardware` habilita o GPIO. Qualquer dispositivo que alcance a API pode enviar comandos. Use o servidor na rede local de operação.

Em **Visão geral → Missão e operação → Modo de operação**, selecione **Manual** para dirigir por passos, **Assistido** para entregar blocos no tabuleiro conhecido ou **Missão** para explorar uma área desconhecida. Em Missão, calibre `tabuleiro.cm_por_pulso`, `tabuleiro.sinal_giro` e `tabuleiro.raio_chassi_cm`, posicione o chassi parado com a garra aberta e clique em **Iniciar exploração**. Cada início usa a pose atual como origem e cria um mapa novo. A aba **Mapa** mostra as células observadas, os obstáculos e o trajeto.

O Pi gira para medir o alcance dianteiro e avança por passagens observadas com folga. O percurso termina por falta de novas passagens alcançáveis, bloqueio, parada ou limite de 64 posições sondadas ou 180 segundos. O mapa é uma estimativa em células de 15 cm e pode ficar incompleto por deriva, ausência de eco ou folga insuficiente. Supervisione os ensaios e mantenha o corte físico dos motores acessível.

Com `--hardware`, o painel inicia automaticamente o vídeo da câmera CSI na porta `8000`, inclusive com `--api-only`. Abra `http://IP_DO_PI:8000/stream.mjpg` no notebook. Use `--camera-usb 0` para uma webcam USB, `--sem-camera` para dispensar o vídeo ou `--camera` para testar a câmera CSI com o GPIO desativado. O inicializador usa `ready_nn/raspberry_stream.py`, que deve ficar na pasta `ready_nn` ao lado de `raspberry`. O vídeo fica disponível aos dispositivos que alcançam a porta `8000` do Pi.

O painel também integra o vídeo com o servidor YOLO de `ready_nn`, mostra PWM por esteira e permite alternar o espaço virtual entre 2D e 3D. Veja o guia do site para hospedar a interface no notebook e iniciar a inferência. [Guia do site](../site/site/README.md)

Execute `python3 -m unittest discover -v` a partir de `raspberry` para testar o software sem GPIO.
