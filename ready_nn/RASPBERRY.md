# Câmera do Raspberry, detecção no notebook

O Raspberry Pi 4 transmite MJPEG pela rede local. O notebook recebe os
quadros e roda o YOLO ou envia ao Roboflow, conforme a seleção do painel.
O Raspberry não precisa de YOLO, PyTorch ou chave de API.

## No Raspberry Pi

Use Raspberry Pi OS com suporte à câmera. Para câmera CSI (cabo flat),
instale o Picamera2 pelo gerenciador de pacotes do sistema:

```bash
sudo apt update
sudo apt install -y python3-picamera2
rpicam-hello --list-cameras
hostname -I
```

Para webcam USB, instale `sudo apt install -y python3-opencv`.

Copie `raspberry_stream.py` desta pasta para o Raspberry. Pode usar um
pendrive ou, se o SSH estiver habilitado, executar no PowerShell do notebook:

```powershell
scp .\raspberry_stream.py USUARIO@IP_DO_RASPBERRY:~/
```

Substitua usuário e IP pelos seus dados. No terminal do Raspberry:

```bash
python3 raspberry_stream.py
```

Se for webcam USB em vez de CSI:

```bash
python3 raspberry_stream.py --usb 0
```

A transmissão começa em 640×480, com solicitação de 15 FPS. Para ajustar:

```bash
python3 raspberry_stream.py --width 1280 --height 720 --fps 15
```

## No notebook

Conecte os dois computadores à mesma rede (Wi-Fi ou Ethernet). Abra no
navegador `http://IP_DO_RASPBERRY:8000/` para conferir se a câmera transmite.

Execute:

```powershell
.\abrir_painel.bat
```

1. Selecione **Raspberry / stream de rede**.
2. Digite `http://IP_DO_RASPBERRY:8000/stream.mjpg` no endereço.
3. No combo **Modelo**, escolha YOLO local, Roboflow ou somente câmera.
4. Clique em **Iniciar**. Para trocar modelo/câmera, clique em **Parar** primeiro.

O endereço inicial `raspberrypi.local` só funciona se esse for o hostname
do aparelho e sua rede resolver nomes `.local`. O IP costuma ser mais direto.
Se o stream não abrir, confira o processo no Pi, o IP, a porta 8000 e se a
rede permite comunicação entre os dispositivos. O painel também aceita RTSP
caso você já tenha outro servidor de câmera configurado.

O painel mostra o vídeo ao vivo à esquerda e a última imagem analisada à
direita, com caixas, classes e pontuações. A idade exibida conta a partir
do recebimento no notebook, não do instante de exposição do sensor.
A visualização não espera a inferência, e o próximo processamento usa o
quadro mais recente recebido. A latência da rede ainda afeta os resultados.

**Salvar foto do ambiente** grava o quadro original, sem caixas, em `capturas/`.
Isso permite coletar fotos nas posições reais das peças. O botão salva uma
foto por clique. O modo somente câmera serve para isso sem rodar detecção.

O servidor MJPEG é para uso na rede local e não possui autenticação.
Não é necessário abrir portas no roteador ou publicar a câmera na internet.

## Referências

- [Câmeras e Picamera2 — documentação Raspberry Pi](https://www.raspberrypi.com/documentation/accessories/camera-software.html)
- [Manual Picamera2](https://datasheets.raspberrypi.com/camera/picamera2-manual.pdf)
