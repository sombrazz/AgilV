# AgilV — site e estação de operação

A apresentação utiliza uma paleta monocromática e um modelo conceitual construído com base nas duas esteiras, câmera, garra e três ultrassons. A rolagem muda o ângulo de observação. A inspeção 360° e a vista explodida ficam em Tecnologia. O painel e a missão virtual têm interface em português e inglês.

## Iniciar

Com Node.js 22 ou 24, execute na pasta deste arquivo:

```sh
npm ci
npm run dev
```

Abra o endereço impresso pelo Next.js. A rota `/demo/` inicia no modo Missão e `/dashboard/` inicia em Manual. Clique em **Iniciar exploração** para descobrir a arena virtual por leituras de alcance e acompanhar as células observadas.

## Hospedar no notebook e controlar o Raspberry Pi

No notebook Windows, a partir de `site/site`, inicie o Next.js na rede local. Execute `npm.cmd ci` se precisar instalar as dependências.

```powershell
npm.cmd run dev -- --hostname 0.0.0.0 --port 3000
```

No Pi, copie o controlador, seus módulos e a configuração. Com o robô parado, habilite I²C, instale `python3-lgpio` e confira a configuração conforme o README do controlador. Na pasta `raspberry`, execute:

```sh
python3 agv.py checar
python3 painel.py --hardware --api-only --bind 0.0.0.0
```

Abra `http://localhost:3000/dashboard/` no notebook ou `http://IP_DO_NOTEBOOK:3000/dashboard/` em outro dispositivo na mesma rede. Selecione **Raspberry Pi** como fonte de telemetria e informe `http://IP_DO_PI:8080` em **Servidor do Pi**. O navegador consulta diretamente o Pi. Qualquer dispositivo que alcance a API pode enviar comandos. Use o servidor na rede local de operação.

Cada passo de direção tem duração limitada. **Parar** cancela a aproximação e os passos em andamento. Se os servos já receberam um pulso, a movimentação mecânica desse pulso pode terminar. Encerre o servidor com Ctrl+C.

Para hospedar a interface no próprio Pi, gere `out` com `npm run build` e copie a pasta para `site/out` ao lado de `painel.py`. Execute `python3 painel.py --hardware --bind 0.0.0.0` e abra `http://IP_DO_PI:8080/dashboard/`.

O modo **Manual** movimenta o robô e aciona a garra. Com a fonte **Raspberry Pi**, selecione **Assistido** em **Visão geral → Missão e operação** para confirmar a pose e comandar coleta e entrega por casas na arena de 150 × 150 cm. O modo **Missão** começa um mapa novo e explora passagens observadas. Para explorar com o Pi, calibre o encoder e o raio do chassi. A câmera e as detecções usam os pesos `best.pt` do projeto de visão. [Calibração do tabuleiro](../../raspberry/docs/TABULEIRO.md)

No modo Manual do painel, use **W** para avançar, **A** e **D** para girar, **S** para recuar, **Q** para abrir a garra e **E** para fechar. Cada toque envia um comando. O painel ignora os atalhos enquanto você digita em um campo ou mantém uma tecla pressionada.

### Mapa físico

Meça a distância percorrida em linha reta, em centímetros, e divida pelo incremento do encoder. Passe o valor obtido com `--cm-por-pulso VALOR`. O chassi deve estar imóvel durante a calibração inicial do giroscópio. O eixo Z da IMU deve estar perpendicular ao piso. Se o giro à esquerda der ângulo negativo, use `--sinal-giro -1`.

O servidor toma o ponto inicial como origem, com X positivo à frente e Y à esquerda. Combina o giro com os pulsos durante translação comandada, estima a pose e projeta os ecos recentes em uma grade de 15 cm. Assume sensores laterais a ±90° e aproxima as origens dos feixes pelo centro do chassi. Escorregamento, folgas, deslocamento dos sensores e o encoder único limitam a precisão. Durante o transporte, a garra fechada oculta o feixe frontal do mapa. Sem escala calibrada, a telemetria continua disponível e o mapa indica que aguarda posição.

Para servir a exportação apenas como demonstração, use `python3 painel.py`. Por padrão ela abre em `http://127.0.0.1:8080/`, sem acessar GPIO. A rota `/api/saude` informa se o servidor está com hardware ativo; sem `--hardware`, o painel permanece no simulador e os comandos reais respondem com aviso de GPIO desabilitado.

### Câmera do Raspberry e YOLO best.pt

Em **Câmera e visão**, selecione **FPV** e clique em **Ativar câmera** para ver a imagem crua. O painel usa o endereço do Raspberry já configurado e abre o stream na porta `8000`. O modo **YOLO** usa o servidor de visão no notebook para mostrar o vídeo anotado e as detecções.

A dashboard exibe o vídeo anotado, as classes/confianças e os FPS em **Visão da câmera**. O processo do Pi transmite a imagem; o notebook executa o modelo de `ready_nn/train/runs/shapes_yolo11n/weights/best.pt`. O servidor HTTP de visão já existe em `ready_nn/servidor_visao.py`. Os inicializadores desta pasta usam seu caminho absoluto, independentemente da pasta atual, e recusam pesos ausentes. Mantenha as pastas `raspberry` e `ready_nn` lado a lado. A pasta externa `ready_nn` não foi modificada por esta integração.

No Pi, instale `python3-picamera2` para câmera CSI e execute em terminais separados, a partir da pasta `raspberry`:

```sh
python3 -m visao.iniciar_camera
python3 painel.py --hardware --api-only --bind 0.0.0.0 --cm-por-pulso VALOR_CALIBRADO
```

Para câmera USB use `python3 -m visao.iniciar_camera --usb 0` e instale OpenCV. O stream fica em `http://IP_DO_PI:8000/stream.mjpg`. Copie `ready_nn/raspberry_stream.py` para o Pi, preservando a estrutura indicada.

No notebook Windows, use o ambiente de `ready_nn` com OpenCV, PyTorch e Ultralytics instalados:

```bat
visao\abrir_visao.bat --fonte http://IP_DO_PI:8000/stream.mjpg
```

Alternativa com o Python do ambiente ativo:

```sh
python -m visao.iniciar_visao --fonte http://IP_DO_PI:8000/stream.mjpg
```

O inicializador aceita `--ready-nn CAMINHO` para outra localização e repassa `--conf`, `--imgsz`, `--porta`, `--bind` e `--usb` ao servidor existente. No painel selecione **Raspberry Pi** e configure o servidor do Pi. Em **Servidor de visão**, use `http://localhost:8090` se o navegador estiver no notebook. Se abrir em outro dispositivo, inicie a visão com `--bind 0.0.0.0` e informe `http://IP_DO_NOTEBOOK:8090`. Ative a câmera. `/deteccoes` retorna o JSON e `/stream.mjpg` transmite os quadros anotados; `/saude` informa a disponibilidade. Imagens com análise há mais de três segundos deixam de ser marcadas ao vivo. Para reconectar, desligue e ative a câmera. Use HTTP na rede local para evitar bloqueio de conteúdo HTTP por páginas HTTPS.

### Motores e espaço virtual

A potência por esteira representa o PWM comandado em porcentagem: positivo para frente, negativo para ré e zero após parar. Não é medição elétrica em watts. A potência nominal vem de `movimento.potencia` no Pi e vale 35% no simulador. A simulação mostra a potência durante um passo e zera no próximo ciclo, em até 400 ms.

**Espaço virtual do AGV · 2D / 3D** alterna entre o mapa superior e a cena 3D com órbita e zoom. Ambos usam a mesma pose, obstáculos e trajeto; quando não houver WebGL, a vista 3D mostra uma projeção isométrica identificada. O mapa físico depende da escala calibrada do encoder. A detecção YOLO fornece caixas na imagem; não estima posição métrica dos cubos no mapa. No simulador, o cubo tem posição geométrica conhecida.

### Verificação

Na pasta `raspberry`, execute `python -m unittest discover -v`. `python -m visao.validar_visao` executa o checkpoint real em uma imagem do conjunto de teste e verifica os endpoints HTTP e MJPEG. Salva a imagem anotada e o JSON em `.runtime/best-validacao.*`. Essa validação não acessa GPIO nem substitui o teste da câmera ao vivo. Na pasta `site/site`, execute `npm run check` e `npm run build`. A exportação fica em `site/site/out`.
