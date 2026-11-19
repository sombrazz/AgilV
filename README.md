# AgilV

O simulador funcional está em [`simulator/`](simulator/README.md). As pastas
`hardware/`, `train_NN/` e `website/` da raiz foram preservadas para o restante do projeto.

O laboratório tem interface monocromática, temas claro/escuro, seções de missão,
telemetria e edição, além de vista 3D interativa. Veja [`simulator/UI.md`](simulator/UI.md).

Agora inclui exploração de salas desconhecidas e missões de entrega por
empurrão. Abra o simulador, pressione **F2** e depois **G** para a demonstração.
Controles e limitações: [`simulator/MISSIONS.md`](simulator/MISSIONS.md).

Neste computador, execute no PowerShell:

```powershell
cd D:\AgilV
.\run_simulator.cmd
```

O ambiente Python já está instalado em `.venv/`; a instalação local do Python
fica em `.tools/python/`. Não foi necessário alterar o PATH global do Windows.
Com um Python disponível no PATH, `python simulator/main.py` também funciona na raiz.

Para a demonstração automática:

```powershell
.\run_simulator.cmd --headless --all
```

Instalação em outro computador, arquitetura, controles, resultados e limitações:
[`simulator/README.md`](simulator/README.md).
