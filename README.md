<div align="center">

# AGILV — Autonomia em Movimento

**Plataforma educacional de robótica móvel autônoma com tração por esteiras, baseada em Raspberry Pi 4, com simulador físico desktop, estação web 3D e visão computacional.**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Next.js](https://img.shields.io/badge/Next.js-15-000000?style=flat-square&logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6?style=flat-square&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Three.js](https://img.shields.io/badge/Three.js-R3F-000000?style=flat-square&logo=threedotjs&logoColor=white)](https://threejs.org/)
[![Raspberry Pi 4](https://img.shields.io/badge/Raspberry%20Pi-4%20Model%20B-A22846?style=flat-square&logo=raspberrypi&logoColor=white)](https://www.raspberrypi.com/)
[![YOLO](https://img.shields.io/badge/Vis%C3%A3o-YOLO%20%7C%20OpenCV-111F68?style=flat-square&logo=opencv&logoColor=white)](https://docs.ultralytics.com/)

</div>

---

## Sumário

- [Visão Geral](#visão-geral)
- [Arquitetura do Ecossistema](#arquitetura-do-ecossistema)
- [Estrutura do Repositório](#estrutura-do-repositório)
- [Módulos do Projeto](#módulos-do-projeto)
  - [1. Controlador Embarcado (`raspberry/`)](#1-controlador-embarcado-raspberry)
  - [2. Simulador e Laboratório Desktop (`simulator/`)](#2-simulador-e-laboratório-desktop-simulator)
  - [3. Site e Estação de Operação Web (`site/`)](#3-site-e-estação-de-operação-web-site)
  - [4. Visão Computacional (`ready_nn/`)](#4-visão-computacional-ready_nn)
- [Hardware e Pinagem de Referência](#hardware-e-pinagem-de-referência)
- [Como Executar](#como-executar)
- [Testes e Validação](#testes-e-validação)
- [Status, Limitações e Próximos Passos](#status-limitações-e-próximos-passos)
- [Documentação Detalhada](#documentação-detalhada)

---

## Visão Geral

O **AGILV** é um protótipo educacional de veículo terrestre autônomo (AGV/AMR) com **duas esteiras laterais**, garra frontal, sensores ultrassônicos, encoder, IMU e câmera, desenvolvido em torno de um **Raspberry Pi 4 Model B**.

O objetivo do projeto é permitir que o veículo opere em ambientes internos — desde uma arena conhecida (modo tabuleiro de 150 × 150 cm) até espaços inicialmente desconhecidos — construindo um mapa incremental de ocupação, desviando de obstáculos, identificando um objeto-alvo por visão computacional e executando sua coleta/deslocamento até uma área de entrega.

> [!IMPORTANT]
> **Separação entre software, simulação e hardware físico:** este repositório documenta e entrega o código do controlador embarcado, o simulador desktop, a estação web 3D e o pipeline de visão computacional. Telemetria simulada e validações de software **não** substituem ensaios elétricos, mecânicos e de navegação no protótipo físico. Consulte [Status, Limitações e Próximos Passos](#status-limitações-e-próximos-passos) para o estado real de cada frente.

---

## Arquitetura do Ecossistema

Na operação integrada em rede local, o **Raspberry Pi 4** concentra o acionamento de motores/servos, leitura de sensores e transmissão de vídeo, enquanto o **notebook** hospeda a estação web e executa a inferência de visão computacional — evitando sobrecarregar o loop de controle embarcado com YOLO/PyTorch.

```mermaid
flowchart LR
    subgraph PI["Raspberry Pi 4 (Robô Físico)"]
        HW["Hardware<br/>L298N · 2 Servos · 3× HC-SR04<br/>Encoder · MPU-6050 · Câmera"]
        CTRL["Controlador & API<br/>raspberry/painel.py<br/>HTTP :8080"]
        CAM["Stream de Câmera<br/>visao.iniciar_camera<br/>MJPEG :8000"]
        HW <--> CTRL
        HW --> CAM
    end

    subgraph NOTEBOOK["Notebook / Estação Local"]
        VISION["Servidor de Visão<br/>ready_nn/servidor_visao.py<br/>YOLO11n best.pt · HTTP :8090"]
        WEB["Site & Dashboard Web<br/>site/ (Next.js + Three.js)<br/>HTTP :3000"]
        SIM["Simulador Desktop<br/>simulator/ (Python + Pygame)<br/>Offline / Independente"]
    end

    CAM -- "GET /stream.mjpg" --> VISION
    WEB <-- "GET /api/estado<br/>POST /api/comando" --> CTRL
    WEB <-- "GET /deteccoes<br/>GET /stream.mjpg" --> VISION
```

| Serviço | Onde executa | Porta padrão | Responsabilidade |
| --- | --- | :---: | --- |
| **Controlador & API do Pi** | Raspberry Pi 4 (`raspberry/painel.py`) | `8080` | Controle de motores/garra, sensores, odometria, modos de operação (`/api/saude`, `/api/estado`, `/api/comando`) |
| **Stream de Câmera** | Raspberry Pi 4 (`visao.iniciar_camera`) | `8000` | Transmissão MJPEG da câmera CSI (Picamera2) ou USB (`/stream.mjpg`) |
| **Servidor de Visão** | Notebook (`ready_nn/servidor_visao.py`) | `8090` | Inferência YOLO local (`best.pt`), vídeo anotado e JSON de detecções (`/deteccoes`, `/stream.mjpg`, `/saude`) |
| **Site & Estação Web** | Notebook (`site/`) ou estático no Pi (`site/out`) | `3000` | Apresentação 3D, documentação MDX, simulador web e dashboard de operação em tempo real |
| **Simulador Desktop** | PC / Windows / Linux (`simulator/`) | — | Laboratório offline de física 2D, sensores simulados, exploração por fronteiras, A* e planejamento de empurrão |

---

## Estrutura do Repositório

```text
AgilV/
├── raspberry/                  # Controlador embarcado no Raspberry Pi 4 (Python + lgpio)
│   ├── agv.py                  # Entrada CLI (checar, sensores, calibração, operação manual)
│   ├── painel.py               # Servidor HTTP da API de telemetria e comandos
│   ├── agilv_pi/               # Drivers (L298N, servos, HC-SR04, encoder, MPU-6050) e controle
│   │   └── navegacao/          # Odometria, modo tabuleiro (150×150 cm) e exploração (15 cm)
│   ├── config/agv.json         # Mapa de pinagem BCM, parâmetros de movimento e calibração
│   ├── visao/                  # Inicializadores da câmera do Pi e ponte com o servidor YOLO
│   ├── docs/                   # Ligações elétricas e guia do Modo Tabuleiro
│   └── tests/                  # Testes unitários do controlador sem depender de GPIO
├── simulator/                  # Laboratório e simulador autônomo (Python + Pygame + NumPy)
│   ├── main.py                 # CLI gráfica (2D/3D) e headless com exportação JSON/CSV
│   ├── robotics/               # Cinemática, odometria, grade expansível, A*, fronteiras e PushSearch
│   ├── perception/             # Contrato de detector, observações visuais e mapa de objetos
│   ├── simulation/             # Motor de passo fixo (20 ms), física de contato e cenários JSON
│   ├── hardware/               # Sensores/atuadores simulados e stubs de integração para Pi
│   ├── visualization/          # Interface monocromática claro/escuro e vista 3D orbital por software
│   ├── scenarios/              # Cenários clássicos e 6 salas desconhecidas de validação
│   └── tests/                  # Suíte Pytest (física, autonomia, missões, câmera e interface)
├── site/                       # Website de apresentação e Estação de Operação (Next.js + Three.js)
│   ├── app/                    # Rotas: /, /tecnologia, /demo, /dashboard, /docs, /sobre, /setup
│   ├── components/             # Dashboard, modelo 3D, mapa 2D/3D, simulador web e controles
│   └── content/                # Documentação técnica bilíngue em MDX (pt.mdx / en.mdx)
├── ready_nn/                   # Pipeline de visão computacional e treino YOLO (módulo local)*
│   ├── servidor_visao.py       # Servidor HTTP/MJPEG de inferência para integração com o painel
│   ├── detector.py             # Detecção local (YOLO11n treinado, YOLO-World) e Roboflow
│   ├── raspberry_stream.py     # Script de transmissão MJPEG para execução no Raspberry Pi
│   └── train/                  # Scripts de treinamento YOLO e pesos locais (best.pt)
├── AGILV_CONTEXT.md            # Documento-mestre de contexto técnico e histórico do projeto
├── AGILV_CONTEXT_RAPIDO.txt    # Resumo condensado do contexto do projeto
└── run_simulator.cmd           # Atalho Windows para executar o simulador desktop
```

> \*Nota: `ready_nn/` armazena o pipeline de visão, pesos treinados e scripts de treinamento mantidos lado a lado com `raspberry/` na estação local (pode não estar versionado integralmente no Git devido ao tamanho dos pesos/datasets).

---

## Módulos do Projeto

### 1. Controlador Embarcado (`raspberry/`)

Responsável por comandar o hardware real no Raspberry Pi 4 usando `lgpio` (Python 3.10+) e fornecer tanto uma interface de linha de comando quanto uma API HTTP local para a estação web.

- **Atuadores e sensores suportados:** ponte H **L298N** (duas esteiras), **2 servos** para a garra frontal, **3 sensores ultrassônicos HC-SR04** (frontal, esquerdo e direito), **1 encoder de canal único** e **IMU MPU-6050** via I²C.
- **Modos de operação:**
  - **Manual:** direção por passos curtos (`w`, `a`, `s`, `d`) e comando da garra (`abrir`, `fechar`, `pegar`, `soltar`).
  - **Assistido (Tabuleiro):** navegação em arena física conhecida de **150 × 150 cm** (divisões configuráveis de 2×2 até 8×8, casas `A1`–`H8`), com coleta e entrega por coordenadas (ex.: `referencia C3 E` → `entregar D5 A1`).
  - **Missão (Exploração):** inicia na pose atual como origem `(0, 0, 0)`, constrói mapa incremental em células de **15 cm** combinando encoder + giroscópio da IMU e projeta ecos ultrassônicos para percorrer passagens observadas.
- **Documentação dedicada:** [`raspberry/README.md`](raspberry/README.md) e [`raspberry/docs/TABULEIRO.md`](raspberry/docs/TABULEIRO.md).

### 2. Simulador e Laboratório Desktop (`simulator/`)

Aplicação Python/Pygame construída para desenvolver, depurar e validar algoritmos de navegação autônoma com **isolamento rigoroso** entre a verdade física do ambiente e o que o robô efetivamente percebe.

- **Arquitetura limpa:** os pacotes `robotics/` e `perception/` não importam física simulada nem interface gráfica; o controlador consome apenas leituras de sensores e pose estimada pela odometria.
- **Modo Clássico:** arena de 1,5 × 1,5 m, grade de ocupação *log-odds* (células de 5 cm), exploração por fronteiras, planejamento **A\*** com inflação de obstáculos e cenários `empty`, `static` e `complex`.
- **Modo Sala Desconhecida e Missões de Entrega:** grade expansível dinâmica (`ExpandingOccupancyGrid`), referencial local arbitrário `(0, 0, 0)` com coordenadas de operador em **15 cm** (incluindo negativas), câmera geométrica simulada (FOV 105°, alcance 1,2 m, oclusão), blocos móveis e busca de empurrão (`PushSearch`), além de sensor traseiro e alarme simulado de sobrecarga (`DriveFeedbackReader`).
- **Interface:** painel monocromático (temas claro/escuro), vista **2D e 3D orbital por software** (sem depender de OpenGL), gráficos de telemetria dos últimos 60 s, editor interativo de obstáculos/blocos e modo `--headless` com exportação JSON/CSV.
- **Documentação dedicada:** [`simulator/README.md`](simulator/README.md), [`simulator/MISSIONS.md`](simulator/MISSIONS.md), [`simulator/UI.md`](simulator/UI.md) e [`simulator/VALIDATION.md`](simulator/VALIDATION.md).

### 3. Site e Estação de Operação Web (`site/`)

Interface web construída com **Next.js 15 (App Router)**, **React 19**, **TypeScript**, **Tailwind CSS**, **Three.js / React Three Fiber / Drei**, **GSAP**, **Framer Motion** e **MDX** (suporte em português e inglês).

| Rota | Descrição |
| --- | --- |
| `/` | Página inicial de apresentação com narrativa visual e modelo 3D interativo |
| `/tecnologia` | Arquitetura, inspeção 360° do protótipo conceitual e vista explodida |
| `/demo` | Simulação interativa de missão no navegador (inicia no modo Missão) |
| `/dashboard` | Estação de operação em tempo real (conecta ao simulador local ou ao Raspberry Pi via HTTP + servidor de visão) |
| `/docs` | Documentação técnica completa em MDX (PT/EN) |
| `/sobre` | Contexto, propósito e evolução do projeto |
| `/setup` | Interface de diagnóstico para futuro bootstrap local do Raspberry Pi |

- **Recursos do Dashboard:** alternância entre fonte **Simulador local** e **Raspberry Pi**, controle manual por teclado (`W/A/S/D` + `Q/E`), operação assistida no tabuleiro, espaço virtual **2D / 3D / Dividido**, exibição de PWM comandado por esteira e painel **Visão da câmera** com stream anotado e FPS.
- **Documentação dedicada:** [`site/README.md`](site/README.md).

### 4. Visão Computacional (`ready_nn/`)

Pipeline desacoplado para detecção de sólidos geométricos em tempo real, executado no notebook para manter o Raspberry Pi leve e responsivo.

- **Backends suportados:**
  - **YOLO11n treinado localmente (`best.pt`):** reconhece `ball`, `cube` e `cylinder` sem depender de internet ou API paga.
  - **YOLO-World (`yolov8s-worldv2.pt`):** detecção por vocabulário aberto configurável por texto.
  - **Roboflow (`3d-shapes-aerrd/2`):** backend opcional via API serverless para testes comparativos.
- **Integração com o painel:** publica `/saude`, `/deteccoes` (JSON com classe, confiança, `bbox`, `erro_horizontal` e timestamp) e `/stream.mjpg` (vídeo anotado).
- **Estimativa do alvo no painel:** a caixa 2D não mede profundidade sozinha; o cubo só é marcado como estimado no mapa físico quando há pose calibrada, detecção `cube` recente (`≤ 1,5 s`) e centralizada (`|erro_horizontal| ≤ 0,15`), eco frontal válido (`≤ 0,45 s`) e garra aberta.

---

## Hardware e Pinagem de Referência

Os pinos abaixo reproduzem a configuração padrão definida em [`raspberry/config/agv.json`](raspberry/config/agv.json) (numeração **GPIO BCM**):

| Componente | Sinal | GPIO BCM | Pino físico |
| --- | --- | :---: | :---: |
| **IMU MPU-6050 (I²C 1, `0x68`)** | `SDA` / `SCL` | `2` / `3` | `3` / `5` |
| **Ponte H L298N (Canal A)** | `IN1` / `IN2` | `5` / `6` | `29` / `31` |
| **Ponte H L298N (Canal B)** | `IN3` / `IN4` | `7` / `1` | `26` / `28` |
| **Encoder (canal único)** | Sinal de pulsos | `13` | `33` |
| **Garra (2× Servos)** | Esquerdo / Direito | `23` / `24` | `16` / `18` |
| **HC-SR04 Dianteiro** | `TRIG` / `ECHO` | `21` / `20` | `40` / `38` |
| **HC-SR04 Esquerdo** | `TRIG` / `ECHO` | `26` / `19` | `37` / `35` |
| **HC-SR04 Direito** | `TRIG` / `ECHO` | `27` / `17` | `13` / `11` |

> [!CAUTION]
> **Cuidados elétricos e mecânicos obrigatórios:**
> - **Nunca conecte o pino `ECHO` (5 V) do HC-SR04 diretamente aos GPIOs (3,3 V) do Raspberry Pi.** Utilize divisor resistivo ou conversor de nível lógico em cada `ECHO` e verifique também o nível elétrico do encoder.
> - **GPIO 1 e GPIO 7:** desabilite o `SPI0` no `raspi-config` e verifique conflitos com EEPROM de HAT (`force_eeprom_read=0` / `disable_poe_fan=1` no `config.txt`, se aplicável).
> - **Alimentação e segurança:** mantenha `GND` comum entre Raspberry Pi, ponte H, servos e sensores, alimente motores/servos por fonte dedicada e faça os primeiros testes com as **esteiras suspensas** e corte físico de energia acessível.

---

## Como Executar

### Simulador Desktop (Python 3.11+)

**No Windows (usando o atalho da raiz):**

```powershell
# Interface gráfica padrão (tema escuro, vista 3D)
.\run_simulator.cmd

# Demonstração de missão em sala desconhecida sem abrir janela
.\run_simulator.cmd --mode mission --headless

# Executar os três cenários clássicos e exportar mapas + CSV
.\run_simulator.cmd --headless --all --seconds 180
```

**Em outro computador (Windows / Linux / macOS):**

```bash
cd simulator
python -m venv .venv
# Windows: .\.venv\Scripts\python.exe -m pip install -r requirements.txt
# Linux/macOS: .venv/bin/python -m pip install -r requirements.txt
python main.py
```

> [!TIP]
> Na interface do simulador, pressione **F2** e depois **G** para carregar a demonstração de sala desconhecida e iniciar a missão de busca e entrega por empurrão. Pressione **E** para exploração livre, **D** para alternar entre vista 2D/3D e **F1** para voltar ao modo clássico.

### Site e Estação Web (Node.js 22 ou 24)

```bash
cd site
npm ci
npm run dev
```

Para expor a estação web na rede local (para controle do Raspberry Pi por outros dispositivos):

```bash
npm run dev -- --hostname 0.0.0.0 --port 3000
```

Acesse `http://localhost:3000` (apresentação), `http://localhost:3000/demo/` (simulação web) ou `http://localhost:3000/dashboard/` (painel de operação).

### Operação com o Raspberry Pi 4 + Visão no Notebook

**1. No Raspberry Pi 4** (com `python3-lgpio`, I²C habilitado e `python3-picamera2` para câmera CSI):

```bash
cd raspberry

# Validar configuração e ler sensores antes de mover o robô
python3 agv.py checar
python3 agv.py sensores --amostras 10

# Terminal 1: iniciar stream da câmera (porta 8000)
python3 -m visao.iniciar_camera

# Terminal 2: iniciar API de controle com hardware ativo (porta 8080)
python3 painel.py --hardware --api-only --bind 0.0.0.0 --cm-por-pulso VALOR_CALIBRADO
```

**2. No Notebook Windows** (com o ambiente do `ready_nn` configurado):

```powershell
cd raspberry
visao\abrir_visao.bat --fonte http://IP_DO_PI:8000/stream.mjpg
```

**3. No Dashboard Web (`http://localhost:3000/dashboard/`):**
- Selecione **Raspberry Pi** como fonte de telemetria.
- Informe `http://IP_DO_PI:8080` em **Servidor do Pi**.
- Informe `http://localhost:8090` em **Servidor de visão** e ative a câmera.

---

## Testes e Validação

Todos os módulos de software contam com rotinas automatizadas de verificação que executam sem depender de hardware físico conectado:

```bash
# 1. Simulador desktop (57 testes unitários, física, missões e interface)
pytest simulator -q
python simulator/evaluate.py --seeds 1 7 42
python simulator/evaluate_missions.py --seeds 1 7 42

# 2. Controlador do Raspberry Pi (testes sem GPIO)
cd raspberry
python3 -m unittest discover -v

# 3. Estação web e site (checagem TypeScript e build estático em site/out)
cd site
npm run check
npm run build
```

**Resumo de validação do simulador** (detalhes completos em [`simulator/VALIDATION.md`](simulator/VALIDATION.md)):
- **57/57 testes** aprovados (cinemática, PID, odometria, ultrassom, A*, fronteiras, câmera, oclusão, `PushSearch` e interface Pygame).
- **18 missões avaliadas** (`seeds 1, 7, 42` em 6 salas desconhecidas): 12 entregas confirmadas (erro físico < 2 cm, sem colisões bloqueantes) e 6 bloqueios esperados (cenários impossíveis ou com obstáculo inesperado), sem falsos positivos.

---

## Status, Limitações e Próximos Passos

| Frente | Estado atual | Observações |
| --- | :---: | --- |
| **Simulador desktop (`simulator/`)** | Implementado e validado em software | Física planar 2D, sem SLAM, sem torque/inércia multicorpos |
| **Site e Dashboard Web (`site/`)** | Implementado | Build estático e checagem TypeScript integrados; `/setup` aguarda API de bootstrap |
| **Controlador embarcado (`raspberry/`)** | Implementado (testado em software) | Requer preenchimento dos campos `null` em `agv.json` e calibração física na bancada |
| **Visão computacional (`ready_nn/`)** | Implementado em notebook | Detecção 2D via YOLO11n (`best.pt`), YOLO-World ou Roboflow; não mede profundidade 3D sozinha |
| **Hardware físico (chassi, energia, arena)** | Em montagem / validação pendente | Pendente validação sob carga da alimentação 2S + buck, retenção dos eixos, calibração de encoder/IMU/servos e ensaio completo na arena real |

### Limitações técnicas conhecidas
- **Sem SLAM:** a localização física combina 1 encoder sem direção independente + giroscópio da IMU (MPU-6050); derrapagem das esteiras e deriva acumulam erro ao longo do percurso.
- **Sem sensor traseiro no robô físico:** manobras em ré exigem supervisão visual direta.
- **Garra sem realimentação:** os servos recebem pulsos de abertura/fechamento sem sensor de força ou posição; a retenção do bloco precisa ser confirmada visualmente.
- **Segurança de rede:** as APIs HTTP do Pi (`:8080`, `:8000`) e da visão (`:8090`) foram projetadas exclusivamente para **rede local de operação**, sem autenticação.

---

## Documentação Detalhada

| Documento | Conteúdo |
| --- | --- |
| [`raspberry/README.md`](raspberry/README.md) | Instalação no Raspberry Pi 4, pinagem detalhada, calibração de motores/servos e CLI |
| [`raspberry/docs/TABULEIRO.md`](raspberry/docs/TABULEIRO.md) | Calibração e operação assistida na arena física de 150 × 150 cm |
| [`simulator/README.md`](simulator/README.md) | Arquitetura, modelos físicos/sensoriais, controles e limites do simulador |
| [`simulator/MISSIONS.md`](simulator/MISSIONS.md) | Sala desconhecida, mapa expansível, câmera simulada e planejamento de empurrão |
| [`simulator/UI.md`](simulator/UI.md) | Guia da interface desktop, vista 3D orbital e interpretação de telemetria |
| [`simulator/VALIDATION.md`](simulator/VALIDATION.md) | Relatório numérico de testes automatizados e validação por sementes |
| [`site/README.md`](site/README.md) | Hospedagem do site, conexão com o Raspberry Pi e integração com a visão |
| [`AGILV_CONTEXT.md`](AGILV_CONTEXT.md) | Documento-mestre de contexto histórico, requisitos e restrições do projeto |
