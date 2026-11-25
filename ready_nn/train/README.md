# Treinamento do Detector de Formas 3D (`YOLO11n`)

Esta pasta documenta e reproduz o treinamento do modelo local utilizado pelo **AgilV** para reconhecer sólidos geométricos (`ball` / esfera, `cube` / cubo e `cylinder` / cilindro) a partir de imagens 2D da câmera.

> **Nota sobre pesos e dataset:** arquivos de pesos (`.pt`) e as imagens brutas dos splits (`train/`, `valid/`, `test/`) não são versionados no Git para manter o repositório leve. Todo o pipeline, hiperparâmetros, métricas e gráficos de validação estão preservados aqui.

## Estrutura

- `train_yolo.py` — script principal de treinamento e validação com Ultralytics (`YOLO11n`).
- `detect_shapes_color.py` — inferência combinando detecção de forma (YOLO) + classificação de cor no espaço HSV.
- `3D shapes.v2i.yolov8/` — configuração (`data.yaml`) e atribuição do dataset exportado do Roboflow.
- `runs/shapes_yolo11n/` — hiperparâmetros completos (`args.yaml`), histórico por época (`results.csv`) e curvas/matrizes de confusão da execução final.

## Dataset

- **Fonte:** [3D shapes v2 — Roboflow Universe](https://universe.roboflow.com/yolo-eqchw/3d-shapes-aerrd/dataset/2) (Licença **CC BY 4.0**)
- **Tamanho:** 422 imagens anotadas no formato YOLOv8 (`640×480`), com augmentations de brilho (`±15%`), exposição (`±15%`) e ruído sal-e-pimenta (`1.09%`).
- **Classes (`nc: 3`):** `ball`, `cube`, `cylinder` (mapeadas em `detector.py` para `esfera`, `cubo` e `cilindro`).

## Configuração de treinamento

| Parâmetro | Valor |
| --- | --- |
| Modelo base | `yolo11n.pt` (pré-treinado) |
| Épocas | `60` (`patience=20`, `close_mosaic=10`) |
| Resolução (`imgsz`) | `640` |
| Batch size | `16` |
| Scheduler | `cos_lr=True` |
| Reprodutibilidade | `seed=0`, `deterministic=True` |

## Resultados de validação (`runs/shapes_yolo11n`)

Métricas obtidas no conjunto de validação (ver [results.csv](runs/shapes_yolo11n/results.csv)):

| Métrica | Época 60 (final) | Melhor época |
| --- | ---: | ---: |
| **Precision (B)** | `99,61%` | `99,85%` |
| **Recall (B)** | `99,54%` | `99,54%` |
| **mAP@50** | `99,17%` | `99,17%` |
| **mAP@50-95** | `93,78%` | `94,63%` (época 45) |

![Curvas de treinamento e validação](runs/shapes_yolo11n/results.png)

![Matriz de confusão normalizada](runs/shapes_yolo11n/confusion_matrix_normalized.png)

## Como reproduzir o treinamento

1. Crie o ambiente virtual em `ready_nn/` e instale as dependências:

   ```powershell
   cd ready_nn
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

2. Baixe o dataset no formato **YOLOv8** pelo [link do Roboflow Universe](https://universe.roboflow.com/yolo-eqchw/3d-shapes-aerrd/dataset/2) e extraia as pastas `train/`, `valid/` e `test/` dentro de `ready_nn/train/3D shapes.v2i.yolov8/`.

3. Execute o treinamento:

   ```powershell
   .\.venv\Scripts\python.exe train\train_yolo.py
   ```

   Os pesos gerados serão salvos em `train/runs/shapes_yolo11n/weights/best.pt` e carregados automaticamente por `detector.py` e `servidor_visao.py`.
