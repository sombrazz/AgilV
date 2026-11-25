# Visão Computacional — Detector de Sólidos 3D (`ready_nn`)

Módulo de percepção visual do **AgilV** para detecção 2D de formas geométricas (`cubo`, `esfera`, `cilindro`), integração via stream HTTP/MJPEG com o dashboard do site e pipeline completo de treinamento local com **YOLO11n**.

> **Pesos não versionados:** arquivos `.pt` são ignorados no `.gitignore`. Para gerar `train/runs/shapes_yolo11n/weights/best.pt`, consulte o guia em [train/README.md](train/README.md).

## Estrutura da pasta

```text
ready_nn/
├── detector.py            # CLI de inferência (YOLO11n treinado, YOLO-World ou Roboflow)
├── servidor_visao.py      # Servidor HTTP (:8090) com /stream.mjpg e /deteccoes para a dashboard
├── painel.py              # Interface desktop local para selecionar modelo e fonte de vídeo
├── camera_source.py       # Leitura assíncrona de webcam USB ou stream MJPEG/RTSP
├── raspberry_stream.py    # Transmissão MJPEG da câmera no Raspberry Pi 4 (ver RASPBERRY.md)
├── roboflow_backend.py    # Cliente opcional para inferência serverless no Roboflow
├── scripts/               # Atalhos .bat para Windows (iniciar, painel, servidor de visão)
├── train/                 # Pipeline de treinamento YOLO11n, dataset config e métricas
│   ├── README.md          # Documentação completa do treino e métricas de validação
│   ├── train_yolo.py      # Script de treino Ultralytics YOLO11n
│   ├── detect_shapes_color.py # Detecção de forma + classificação de cor HSV
│   ├── 3D shapes.v2i.yolov8/  # data.yaml e créditos do dataset (Roboflow CC BY 4.0)
│   └── runs/shapes_yolo11n/   # args.yaml, results.csv, curvas PR/F1 e matriz de confusão
├── requirements.txt
├── .env.example
└── RASPBERRY.md
```

## Instalação

```powershell
cd ready_nn
python -m venv --system-site-packages .venv
.\.venv\Scripts\python.exe -m pip install --no-cache-dir wheel
.\.venv\Scripts\python.exe -m pip install --no-cache-dir -r requirements.txt
```

## Execução rápida (Windows)

- **Servidor de visão para a dashboard web (`http://localhost:8090`):**
  ```powershell
  .\scripts\abrir_visao.bat
  ```
- **Painel desktop com seleção de modelo e câmera:**
  ```powershell
  .\scripts\abrir_painel.bat
  ```
- **Detector via CLI com modelo treinado em imagem:**
  ```powershell
  .\scripts\iniciar.bat --backend treinado --imgsz 640 --imagem sua_foto.jpg
  ```
- **Modo opcional Roboflow API** (copie `.env.example` para `.env` e informe `ROBOFLOW_API_KEY`):
  ```powershell
  .\scripts\iniciar_roboflow.bat
  ```

## Integração com a dashboard e AGV

O `servidor_visao.py` expõe os endpoints consumidos pela aba **Câmera e visão** da dashboard:
- `GET /stream.mjpg` — vídeo anotado em tempo real.
- `GET /deteccoes` — JSON com `timestamp`, `idade_s`, `fps_camera`, `fps_deteccao` e lista de detecções (`forma`, `confianca`, `bbox`, `centro_px`, `erro_horizontal`, `area_relativa`).
- `GET /saude` — status de prontidão do pipeline.

Consulte [RASPBERRY.md](RASPBERRY.md) para configurar o stream de câmera no Raspberry Pi 4 (CSI ou USB) e [train/README.md](train/README.md) para detalhes do treinamento do modelo.
