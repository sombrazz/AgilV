"""Coordena a aquisição de sensores e a execução exclusiva de movimentos."""

import json
import math
import threading
import time
import urllib.request
from collections import deque
from contextlib import contextmanager

from .calibracao_encoder import CalibradorEncoder, salvar_calibracao_encoder
from .calibracao_imu import CalibradorImu, correcao_reta, salvar_calibracao_imu
from .configuracao import DIMENSOES_TABULEIRO, DIRECOES, PADRAO
from .controle import ASSENTAR_TRACAO_S, Bloqueado, Controle, COMANDOS
from .hardware import Encoder, Garra, Mpu6050, PonteH, Ultrassons, abrir_gpio, distancias
from .navegacao.exploracao import Explorador
from .navegacao.localizacao_paredes import LocalizadorParedes, TOLERANCIA_PAREDES_CM
from .navegacao.missao import Navegador, TOLERANCIA_CM
from .navegacao.missao_autonoma import MissaoAutonoma
from .navegacao.odometria import Odometria, erro_angular
from .navegacao.tabuleiro import APROXIMACAO_CM, MARGEM_CM, RUMOS, Tabuleiro, deslocar, rumo_cardinal


SEGURAR_TIMEOUT_S = 0.55
ZUPT_ESPERA_S = 0.45
ZUPT_LIMITE_GRAUS_S = 3.5
ZUPT_ALPHA = 0.06
GYRO_MAPA_MAX_GRAUS_S = 8.0
VEL_NOMINAL_PADRAO_CM_S = 22.0


class Estacao:
    def __init__(self, recursos, cfg, escala, sentido, caminho_config=PADRAO):
        if cfg["ponte_h"]["habilitacao"] is None or any(
            cfg["ultrassons"][lado]["trig"] is None for lado in DIRECOES
        ):
            raise ValueError("Complete a pinagem em agv.json antes de conectar o painel.")
        gpio, chip = abrir_gpio(recursos, cfg["gpiochip"])
        ponte = PonteH(gpio, chip, cfg["ponte_h"])
        recursos.callback(ponte.parar)
        garra = Garra(gpio, chip, cfg["garra"])
        recursos.callback(garra.desligar)
        self.encoder = Encoder(gpio, chip, recursos, cfg["encoder"])
        self.us = Ultrassons(gpio, chip, recursos, cfg["ultrassons"])
        self.imu = Mpu6050(gpio, recursos, cfg["imu"])
        self.stop = threading.Event()
        self.fim = threading.Event()
        self.lock = threading.RLock()
        self.controle = Controle(ponte, garra, self.us, cfg, self.stop.is_set)
        self.modo = "manual"
        self.acao = None
        self.aviso = ""
        self.worker = None
        self.segurando = False
        self.segurar_ate = 0.0
        self.segurar_seq = 0
        self.dados = None
        self.falha = None
        self.caminho_config = caminho_config
        imu_cfg = cfg["imu"]
        self.eixo_giro = imu_cfg.get("eixo_giro", 2)
        self.bias_giro = list(imu_cfg.get("bias_giro") or [0.0, 0.0, 0.0])
        self.bias_acel = list(imu_cfg.get("bias_acel") or [0.0, 0.0, 0.0])
        self.imu_calibrado = imu_cfg.get("bias_giro") is not None
        self.estabilizar_reto = imu_cfg.get("estabilizar_reto", True)
        self.rumo_alvo = None
        self.calibrador = CalibradorImu()
        self.calibrador_encoder = CalibradorEncoder()
        arena = cfg.get("tabuleiro", {})
        self.encoder_ativo = cfg["encoder"]["gpio"] is not None
        self.escala = escala if escala is not None else arena.get("cm_por_pulso")
        if not self.encoder_ativo:
            self.escala = None
        sensores_cm = arena.get("localizacao_paredes")
        self.localizador_paredes = LocalizadorParedes(sensores_cm) if sensores_cm is not None else None
        sentido = sentido if sentido is not None else arena.get("sinal_giro", 1)
        self.tabuleiro = Tabuleiro(arena.get("divisoes", 8), arena.get("bloqueadas", []),
                                   rotas_cardinais=self.localizador_paredes is not None)
        self.dimensoes = tuple(arena.get(nome) for nome in DIMENSOES_TABULEIRO)
        self.pronto_exploracao = (self.escala is not None and 0 < self.escala <= 25
                                 and self.dimensoes[0] is not None)
        coleta_por_eco = self.pronto_exploracao and all(
            cfg["coleta"][chave] is not None for chave in ("encaixe_min_cm", "encaixe_max_cm")
        )
        self.pronto_tabuleiro = ((coleta_por_eco or self.localizador_paredes is not None)
                                and None not in self.dimensoes
                                and cfg["garra"]["aberta_us"] is not None
                                and cfg["garra"]["fechada_us"] is not None)
        self.referenciado = False
        self.marcha_missao = 0
        self.missao = dict(fase="pronto", origem=None, destino=None)
        self.fase_exploracao = "idle"
        self.livre, self.ocupado = set(), set()
        self.trilha = deque([(0, 0)], maxlen=2000)
        self.cubo_missao = None
        self._visao = None
        self._visao_seq = 0
        self._visao_cond = threading.Condition()
        self._visao_ip = None
        self._ultimo_tick_valor = None
        self._ultimo_tick_mov_t = 0.0
        self._ultimo_amostra_t = None
        self.distancia_cm = 0.0
        self.ticks_inicio_mapa = self.encoder.contar()
        self.vel_potencia_cm_s = VEL_NOMINAL_PADRAO_CM_S
        self._motores_parados_desde = None
        # Referência de giro medida com o chassi parado no início da sessão.
        amostras = []
        for _ in range(40):
            amostras.append(self.ler_imu_calibrado(self.imu.ler())["giro_graus_s"][self.eixo_giro])
            time.sleep(.02)
        self.odom = Odometria(self.escala, sentido, sum(amostras) / len(amostras))
        self.pose = self.odom.pose
        self.leitor = threading.Thread(target=self.amostrar, daemon=True)
        self.leitor.start()
        recursos.callback(self.encerrar)

    def registrar_cliente(self, ip_origem):
        if ip_origem and ip_origem not in ("127.0.0.1", "::1", "localhost"):
            self._visao_ip = ip_origem

    def atualizar_visao(self, dados, ip_origem=None):
        self.registrar_cliente(ip_origem)
        cond = getattr(self, "_visao_cond", None)
        if cond is None:
            cond = threading.Condition()
            self._visao_cond = cond
        snapshot = {
            "pronto": bool(dados.get("pronto", True)),
            "sequencia": dados.get("sequencia"),
            "largura": int(dados.get("largura") or 640),
            "altura": int(dados.get("altura") or 480),
            "conf": dados.get("conf"),
            "deteccoes": list(dados.get("deteccoes") or []),
            "pistas": list(dados.get("pistas") or []),
            "instante_mono": time.monotonic(),
        }
        with cond:
            self._visao = snapshot
            self._visao_seq = getattr(self, "_visao_seq", 0) + 1
            cond.notify_all()
        return snapshot

    def ler_visao(self, *, apos_mono=None, espera_s=0.35):
        cond = getattr(self, "_visao_cond", None)
        if cond is None:
            cond = threading.Condition()
            self._visao_cond = cond
        if espera_s > 0 and apos_mono is not None:
            prazo = time.monotonic() + espera_s
            with cond:
                while time.monotonic() < prazo:
                    if self.stop.is_set():
                        break
                    snap = getattr(self, "_visao", None)
                    if snap is not None and snap.get("instante_mono", 0.0) > apos_mono:
                        break
                    cond.wait(timeout=min(0.05, max(0.0, prazo - time.monotonic())))
        with cond:
            snap = getattr(self, "_visao", None)
        agora = time.monotonic()
        if snap is not None and (agora - snap.get("instante_mono", 0.0)) <= 1.5:
            if apos_mono is None or snap.get("instante_mono", 0.0) > apos_mono or (agora - snap.get("instante_mono", 0.0)) <= 0.6:
                return snap if snap.get("pronto") else None

        ip = getattr(self, "_visao_ip", None)
        if ip and (snap is None or (agora - snap.get("instante_mono", 0.0)) > 0.6):
            try:
                with urllib.request.urlopen(f"http://{ip}:8090/deteccoes", timeout=0.45) as resp:
                    dados = json.loads(resp.read().decode("utf-8"))
                idade = dados.get("idade_s")
                if isinstance(dados, dict) and dados.get("pronto") and (idade is None or idade <= 1.5):
                    return self.atualizar_visao(dados, ip)
            except Exception:
                pass
        if snap is not None and snap.get("pronto") and (time.monotonic() - snap.get("instante_mono", 0.0)) <= 1.5:
            return snap
        return None

    def ler_imu_calibrado(self, bruto):
        bias_g = getattr(self, "bias_giro", (0.0, 0.0, 0.0))
        bias_a = getattr(self, "bias_acel", (0.0, 0.0, 0.0))
        return {
            "acel_g": [round(a - b, 5) for a, b in zip(bruto["acel_g"], bias_a)],
            "giro_graus_s": [round(g - b, 5) for g, b in zip(bruto["giro_graus_s"], bias_g)],
            "temperatura_c": bruto.get("temperatura_c"),
        }

    def aplicar_segurar(self, direcao, omega_z=None):
        if (
            direcao in ("w", "s")
            and getattr(self, "estabilizar_reto", False)
            and getattr(self, "odom", None) is not None
            and getattr(self, "rumo_alvo", None) is not None
        ):
            marcha = 1 if direcao == "w" else -1
            potencia = self.controle.mov["potencia"]
            erro = erro_angular(self.rumo_alvo, self.pose[2])
            taxa = 0.0 if omega_z is None else omega_z
            esq, dir_ = correcao_reta(marcha, potencia, erro, taxa)
            self.controle.dirigir_potencias(esq, dir_)
        else:
            self.controle.dirigir_livre(direcao)

    def atualizar_trilha(self):
        celula = tuple(round(coord / 15) for coord in self.pose[:2])
        if celula != self.trilha[-1]:
            self.trilha.append(celula)
        return celula

    def atualizar_mapa(self, us):
        x, y, ang = self.pose
        celula = self.atualizar_trilha()
        for lado, deslocamento in (("frente", 0), ("esquerda", 90), ("direita", -90)):
            eco = us[lado]
            if eco["estado"] != "ok" or eco["idade_s"] > .45:
                continue
            if lado == "frente" and self.controle.garra.posicao == "fechada":
                continue
            rad = math.radians(ang + deslocamento)
            def ponto(d):
                return round((x + d*math.cos(rad))/15), round((y + d*math.sin(rad))/15)
            for d in range(0, int(eco["cm"]), 6):
                livre = ponto(d)
                if livre != celula:
                    self.livre.add(livre)
                    self.ocupado.discard(livre)
            fim = ponto(eco["cm"])
            if fim != celula and eco["cm"] >= 10.0:
                self.ocupado.add(fim)
                self.livre.discard(fim)

    def amostrar(self):
        try:
            while not self.fim.is_set():
                agora = time.monotonic()
                bruto, us = self.imu.ler(), distancias(self.us)
                atual = self.encoder.contar()
                with self.lock:
                    cal = getattr(self, "calibrador", None)
                    eixo = getattr(self, "eixo_giro", 2)
                    if cal is not None and cal.ativa:
                        res = cal.amostra(agora, bruto, eixo, self.odom.sentido)
                        if res is not None:
                            self.eixo_giro = res["eixo_giro"]
                            self.bias_giro = list(res["bias_giro"])
                            self.bias_acel = list(res["bias_acel"])
                            self.imu_calibrado = True
                            self.odom.sentido = res["sinal_giro"]
                            self.odom.bias = 0.0
                            eixo = self.eixo_giro
                            caminho = getattr(self, "caminho_config", None)
                            if caminho is not None:
                                salvar_calibracao_imu(
                                    caminho,
                                    eixo_giro=res["eixo_giro"],
                                    bias_giro=res["bias_giro"],
                                    bias_acel=res["bias_acel"],
                                    sinal_giro=res["sinal_giro"] if cal.modo == "completo" else None,
                                )
                    imu = self.ler_imu_calibrado(bruto)
                    giro_eixo = imu["giro_graus_s"][eixo]
                    sinal = {"w": 1, "s": -1, "pegar": 1, "t w": 1,
                             "entregar": self.marcha_missao, "explorar": self.marcha_missao,
                             "calibrar_encoder": self.marcha_missao}.get(self.acao, 0)
                    modo_paredes = self.modo == "assistido" and getattr(self, "localizador_paredes", None) is not None
                    ult = getattr(self.controle.ponte, "ultimas", {})
                    pot_med = (
                        (abs(float(ult.get("esquerda", 0.0))) + abs(float(ult.get("direita", 0.0)))) * 0.5
                        if isinstance(ult, dict)
                        else 0.0
                    )
                    if pot_med < 0.01 and sinal == 0 and (cal is None or not cal.ativa):
                        parado_desde = getattr(self, "_motores_parados_desde", None)
                        if parado_desde is None:
                            self._motores_parados_desde = agora
                        elif (agora - parado_desde) >= ZUPT_ESPERA_S and abs(giro_eixo - self.odom.bias) <= ZUPT_LIMITE_GRAUS_S:
                            self.odom.bias = self.odom.bias * (1.0 - ZUPT_ALPHA) + giro_eixo * ZUPT_ALPHA
                    else:
                        self._motores_parados_desde = None
                    omega_z = (giro_eixo - self.odom.bias) * self.odom.sentido
                    ultimo_t = getattr(self, "_ultimo_amostra_t", None)
                    dt = max(0.0, min(0.25, agora - ultimo_t)) if ultimo_t is not None else 0.0
                    self._ultimo_amostra_t = agora
                    prev_x, prev_y = self.pose[0], self.pose[1]
                    self.odom.atualizar(agora, atual, giro_eixo, 0 if modo_paredes else sinal)
                    if self.acao != "explorar" or sinal == 0:
                        self._ultimo_tick_valor = atual
                        self._ultimo_tick_mov_t = agora
                    elif getattr(self, "_ultimo_tick_valor", None) is None or atual != self._ultimo_tick_valor:
                        self._ultimo_tick_valor = atual
                        self._ultimo_tick_mov_t = agora
                    elif (agora - getattr(self, "_ultimo_tick_mov_t", agora)) >= 0.35 and dt > 0.0:
                        if pot_med >= 0.25:
                            vel_unit = getattr(self, "vel_potencia_cm_s", VEL_NOMINAL_PADRAO_CM_S)
                            avanco_dr = sinal * (vel_unit * pot_med) * dt
                            rad = math.radians(self.pose[2])
                            self.pose[0] += avanco_dr * math.cos(rad)
                            self.pose[1] += avanco_dr * math.sin(rad)
                    if self.escala:
                        self.distancia_cm = getattr(self, "distancia_cm", 0.0) + math.hypot(
                            self.pose[0] - prev_x,
                            self.pose[1] - prev_y,
                        )
                    if getattr(self, "segurando", False) and self.acao in ("w", "s") and getattr(self, "estabilizar_reto", False):
                        self.aplicar_segurar(self.acao, omega_z)
                    if self.acao == "explorar":
                        self.atualizar_trilha()
                    elif self.escala and self.modo != "missao":
                        self.atualizar_trilha()
                        if abs(omega_z) < GYRO_MAPA_MAX_GRAUS_S:
                            self.atualizar_mapa(us)
                    self.dados = dict(us=us, ticks=atual, gyro=omega_z, imu=imu,
                                      pose=list(self.pose) if self.escala or (modo_paredes and self.referenciado) else None)
                self.fim.wait(.05)
        except Exception as exc:
            with self.lock:
                self.falha = str(exc)
                self.stop.set()

    def estado(self):
        with self.lock:
            if self.falha or self.dados is None:
                raise RuntimeError(self.falha or "Aguardando sensores.")
            potencias = getattr(self.controle.ponte, "ultimas", {})
            if not isinstance(potencias, dict):
                potencias = {}
            cal = getattr(self, "calibrador", None)
            odom = getattr(self, "odom", None)
            rumo_alvo = getattr(self, "rumo_alvo", None)
            imu_cal = {
                "ativa": cal.ativa if cal is not None else False,
                "modo": cal.modo if cal is not None else "completo",
                "etapa": cal.etapa if cal is not None else "inativa",
                "progresso": cal.progresso if cal is not None else 0,
                "instrucao": cal.instrucao if cal is not None else "",
                "angulo_detectado": cal.angulo_detectado if cal is not None else 0.0,
                "calibrado": getattr(self, "imu_calibrado", False),
                "eixo_giro": getattr(self, "eixo_giro", 2),
                "sinal_giro": odom.sentido if odom is not None else 1,
                "estabilizar_reto": getattr(self, "estabilizar_reto", True),
                "rumo_alvo": round(rumo_alvo, 1) if rumo_alvo is not None else None,
            }
            cubo_missao = getattr(self, "cubo_missao", None)
            snap_v = getattr(self, "_visao", None)
            visao_ativa = bool(
                snap_v
                and snap_v.get("pronto")
                and (time.monotonic() - snap_v.get("instante_mono", 0.0)) <= 2.0
            )
            ticks_atual = self.dados.get("ticks", 0)
            ticks_inicio = getattr(self, "ticks_inicio_mapa", None)
            enc_cal = getattr(self, "calibrador_encoder", None)
            pose_paredes = (getattr(self, "localizador_paredes", None) is not None
                            and self.modo == "assistido" and self.referenciado)
            encoder_cal = (
                enc_cal.estado(self.escala)
                if enc_cal is not None
                else {
                    "ativa": False,
                    "etapa": "inativa",
                    "progresso": 0,
                    "instrucao": "",
                    "d0_cm": None,
                    "d_atual_cm": None,
                    "d1_cm": None,
                    "variacao_cm": None,
                    "pulsos": 0,
                    "cm_por_pulso": self.escala,
                }
            )
            return dict(**self.dados, mode=self.modo, busy=self.acao is not None,
                        claw=self.controle.garra.posicao, message=self.aviso,
                        power={
                            "esquerda": round(potencias.get("esquerda", 0.0) * 100, 1),
                            "direita": round(potencias.get("direita", 0.0) * 100, 1),
                            "nominal": round(self.controle.mov["potencia"] * 100, 1),
                        },
                        imu_cal=imu_cal,
                        encoder_cal=encoder_cal,
                        free=list(self.livre), walls=list(self.ocupado),
                        path=list(self.trilha) if self.escala or pose_paredes else [], tabuleiro=self.estado_tabuleiro(),
                        exploracao={"pronto": self.pronto_exploracao, "fase": self.fase_exploracao},
                        visao_ativa=visao_ativa,
                        cube=list(cubo_missao) if cubo_missao is not None else None,
                        phase=self.fase_exploracao if self.modo == "missao" else None,
                        distance_cm=round(getattr(self, "distancia_cm", 0.0), 1) if self.escala or pose_paredes else None,
                        odometer_ticks=max(0, int(ticks_atual) - int(ticks_inicio)) if ticks_inicio is not None else None,
                        cm_por_pulso=self.escala)

    def estado_tabuleiro(self):
        eco = self.dados["us"]["frente"]
        paredes = getattr(self, "localizador_paredes", None) is not None
        casa_eco = None
        if (not paredes and self.referenciado and self.pronto_tabuleiro and self.controle.garra.posicao == "aberta"
                and eco["estado"] == "ok" and eco["idade_s"] <= 0.45):
            cfg = self.controle.coleta
            encaixe = (cfg["encaixe_min_cm"] + cfg["encaixe_max_cm"]) / 2
            ponto = deslocar(self.pose[:2], self.pose[2], self.dimensoes[1] + eco["cm"] - encaixe)
            casa_eco = self.tabuleiro.casa(ponto)
        return dict(self.missao, pronto=self.pronto_tabuleiro, referenciado=self.referenciado,
                    divisoes=self.tabuleiro.divisoes, bloqueadas=sorted(self.tabuleiro.bloqueadas),
                    celula=self.tabuleiro.casa(self.pose[:2]) if self.referenciado else None,
                    localizacao="paredes" if paredes else "encoder",
                    referencia_automatica=paredes,
                    casa_eco_frontal=casa_eco)

    def pose_recente(self):
        self.controle.conferir_parada()
        with self.lock:
            if self.falha or self.odom.instante is None or time.monotonic() - self.odom.instante > 0.25:
                raise Bloqueado("Odometria indisponível ou desatualizada.")
            return tuple(self.pose)

    def localizar_tabuleiro(self, rumo, *, depois=None):
        prazo = time.monotonic() + 0.7 if depois is not None else 0
        while True:
            with self.lock:
                pose = self.pose_recente()
                leituras = self.us.atual(bruto=True)
                agora = time.monotonic()
                try:
                    posicao = self.localizador_paredes.medir(pose, rumo, leituras, agora, depois=depois)
                except Bloqueado:
                    if agora >= prazo:
                        raise
                else:
                    self.pose[:2] = posicao
                    self.dados["pose"] = list(self.pose)
                    self.distancia_cm += math.dist(posicao, pose[:2])
                    self.atualizar_trilha()
                    return tuple(self.pose)
            self.stop.wait(.02)

    @contextmanager
    def marcha(self, sentido=1):
        with self.lock:
            self.marcha_missao = sentido
        try:
            yield
        finally:
            self.fim.wait(ASSENTAR_TRACAO_S)
            with self.lock:
                self.marcha_missao = 0

    def referenciar(self, casa, rumo):
        if rumo not in RUMOS:
            raise ValueError("Escolha o rumo E, N, O ou S.")
        angulo = RUMOS[rumo]
        localizador = getattr(self, "localizador_paredes", None)
        automatica = casa == "AUTO"
        folga = self.dimensoes[0] + MARGEM_CM
        if automatica:
            if localizador is None:
                raise ValueError("A detecção automática exige a localização por paredes.")
        else:
            x, y = self.tabuleiro.centro(casa)
            if not self.tabuleiro.segmento((x, y), (x, y), folga):
                raise ValueError(f"A casa {casa} não tem a folga de {folga:g} cm para iniciar. Escolha uma casa mais interna.")
        if localizador is not None:
            self.referenciado = False
            try:
                if automatica:
                    x, y = self.detectar_posicao_inicial(angulo)
                else:
                    leituras = self.us.atual(bruto=True)
                    x, y = localizador.medir((x, y, angulo), angulo, leituras, time.monotonic())
            except Bloqueado as exc:
                raise ValueError(str(exc)) from exc
            if not self.tabuleiro.segmento((x, y), (x, y), folga):
                raise ValueError("A posição medida não tem folga para o chassi. Afaste o AGV das paredes e dos obstáculos.")
        self.reiniciar_mapa(x, y, angulo)
        self.referenciado = True
        self.missao = dict(fase="pronto", origem=None, destino=None)
        self.aviso = ""

    def detectar_posicao_inicial(self, angulo):
        depois = time.monotonic()
        prazo = depois + 1.2
        posicoes = []
        while True:
            leituras = self.us.atual(bruto=True)
            agora = time.monotonic()
            try:
                ponto = self.localizador_paredes.estimar(angulo, leituras, agora, depois=depois)
            except Bloqueado:
                if agora >= prazo:
                    raise
            else:
                posicoes.append(ponto)
                if len(posicoes) == 2:
                    break
                depois = max(leitura.instante for leitura in leituras.values())
            if self.fim.wait(.02):
                raise Bloqueado("Detecção da posição interrompida.")
        primeiro, segundo = posicoes
        if math.dist(primeiro, segundo) > TOLERANCIA_PAREDES_CM:
            raise Bloqueado("Os ecos variaram durante a detecção. Deixe o AGV parado e tente novamente.")
        return tuple((a + b) / 2 for a, b in zip(primeiro, segundo))

    def reiniciar_mapa(self, x, y, rumo):
        ticks_agora = self.encoder.contar()
        self.odom.referenciar(x, y, rumo, time.monotonic(), ticks_agora)
        self.dados["pose"] = list(self.pose)
        self.livre.clear()
        self.ocupado.clear()
        self.trilha.clear()
        self.trilha.append((round(x / 15), round(y / 15)))
        self.cubo_missao = None
        self.distancia_cm = 0.0
        self.ticks_inicio_mapa = ticks_agora

    def fase_missao(self, fase):
        with self.lock:
            self.missao["fase"] = fase

    def entregar(self, origem, destino):
        paredes = getattr(self, "localizador_paredes", None) is not None
        localizar = self.localizar_tabuleiro if paredes else None
        if paredes:
            chassi, alcance, bloco = self.dimensoes
            folga_bloco = chassi + MARGEM_CM + bloco + TOLERANCIA_PAREDES_CM
            aproximacao = max(APROXIMACAO_CM, folga_bloco - alcance)
        else:
            cfg = self.controle.coleta
            tolerancia = max(TOLERANCIA_CM, (self.escala or 0) * 0.65)
            eco_encaixe = (cfg["encaixe_min_cm"] + cfg["encaixe_max_cm"]) / 2
            eco_inicial = self.controle.mov["folga_frente_cm"] + tolerancia + 1
            aproximacao = max(APROXIMACAO_CM, eco_inicial - eco_encaixe)
            if eco_encaixe + aproximacao + tolerancia > cfg["inicio_max_cm"]:
                raise Bloqueado("A faixa de coleta não comporta a folga frontal de navegação.")
        pose = self.pose_recente()
        if localizar is not None:
            pose = localizar(rumo_cardinal(pose[2]))
        plano = self.tabuleiro.planejar(pose[:2], origem, destino, *self.dimensoes,
                                      aproximacao=aproximacao)
        self.fase_missao("indo_ao_bloco")
        navegador = Navegador(self.controle, self.tabuleiro, self.dimensoes, self.pose_recente, self.marcha,
                              escala=self.escala or 0, localizar=localizar)
        navegador.executar(plano, origem, destino, self.fase_missao)

    def corrigir_pose(self, dx_cm, dy_cm):
        with self.lock:
            self.pose[0] += float(dx_cm)
            self.pose[1] += float(dy_cm)
            self.atualizar_trilha()
            if isinstance(self.dados, dict) and self.escala:
                self.dados["pose"] = list(self.pose)

    def atualizar_vel_nominal(self, vel_unit_cm_s):
        v = max(8.0, min(55.0, float(vel_unit_cm_s)))
        with self.lock:
            atual = getattr(self, "vel_potencia_cm_s", VEL_NOMINAL_PADRAO_CM_S)
            self.vel_potencia_cm_s = round(atual * 0.65 + v * 0.35, 3)

    def explorar(self):
        def publicar(mapa, *, fase=None, cubo=None, atualizar_cubo=False):
            with self.lock:
                self.livre = mapa.livres.copy()
                self.ocupado = mapa.ocupadas.copy()
                if fase is not None:
                    self.fase_exploracao = fase
                if atualizar_cubo:
                    self.cubo_missao = tuple(cubo) if cubo is not None else None

        missao = MissaoAutonoma(
            self.controle,
            self.dimensoes[0],
            self.pose_recente,
            self.marcha,
            self.ler_visao,
            publicar,
            corrigir_reta=correcao_reta,
            imu_estabilizado=lambda: getattr(self, "estabilizar_reto", True),
            ler_gyro=lambda: self.dados.get("gyro", 0.0) if isinstance(self.dados, dict) else 0.0,
            escala=self.escala or 0,
            alcance_garra=self.dimensoes[1] or 18.0,
            corrigir_pose=self.corrigir_pose,
            atualizar_vel_nominal=self.atualizar_vel_nominal,
        )
        fase = missao.executar()
        self.controle.conferir_parada()
        with self.lock:
            self.fase_exploracao = fase

    def calibrar_encoder(self):
        cal_enc = getattr(self, "calibrador_encoder", None)
        if cal_enc is None:
            cal_enc = CalibradorEncoder()
            self.calibrador_encoder = cal_enc
        res = cal_enc.executar(
            self.controle,
            self.encoder,
            self.marcha,
            ler_rumo=lambda: self.pose_recente()[2],
            ler_gyro=lambda: self.dados.get("gyro", 0.0) if isinstance(self.dados, dict) else 0.0,
            corrigir_reta=correcao_reta,
        )
        if res is not None:
            with self.lock:
                nova_escala = res["cm_por_pulso"]
                self.escala = nova_escala
                if getattr(self, "odom", None) is not None:
                    self.odom.escala = nova_escala
                dims = getattr(self, "dimensoes", (None, None, None))
                self.pronto_exploracao = (
                    self.escala is not None
                    and 0 < self.escala <= 25
                    and dims[0] is not None
                )
                garra_cfg = getattr(self.controle.garra, "cfg", {}) or {}
                coleta_cfg = getattr(self.controle, "coleta", {}) or {}
                coleta_por_eco = self.pronto_exploracao and all(
                    coleta_cfg.get(chave) is not None for chave in ("encaixe_min_cm", "encaixe_max_cm")
                )
                self.pronto_tabuleiro = (
                    (coleta_por_eco or getattr(self, "localizador_paredes", None) is not None)
                    and None not in dims
                    and garra_cfg.get("aberta_us") is not None
                    and garra_cfg.get("fechada_us") is not None
                )
                self.reiniciar_mapa(0, 0, 0)
                caminho = getattr(self, "caminho_config", None)
                if caminho is not None:
                    salvar_calibracao_encoder(caminho, cm_por_pulso=nova_escala)

    def comando(self, cmd):
        with self.lock:
            if cmd == "stop":
                self.stop.set()
                self.rumo_alvo = None
                cal = getattr(self, "calibrador", None)
                if cal is not None and cal.ativa:
                    cal.cancelar()
                if getattr(self, "segurando", False):
                    self.segurar_seq = getattr(self, "segurar_seq", 0) + 1
                    self.segurando = False
                    self.segurar_ate = 0.0
                    self.acao = None
                    self.controle.ponte.parar()
                return
            if cmd == "calibrar_imu_cancelar":
                cal = getattr(self, "calibrador", None)
                if cal is not None:
                    cal.cancelar()
                return
            if cmd == "calibrar_encoder_cancelar":
                enc_cal = getattr(self, "calibrador_encoder", None)
                if self.acao == "calibrar_encoder":
                    self.stop.set()
                    self.rumo_alvo = None
                elif enc_cal is not None:
                    enc_cal.limpar()
                    self.aviso = ""
                return
            if cmd in ("imu_reto_on", "imu_reto_off"):
                self.estabilizar_reto = (cmd == "imu_reto_on")
                if not self.estabilizar_reto:
                    self.rumo_alvo = None
                caminho = getattr(self, "caminho_config", None)
                if caminho is not None:
                    salvar_calibracao_imu(caminho, estabilizar_reto=self.estabilizar_reto)
                return
            if self.falha or self.fim.is_set():
                raise ValueError(self.falha or "Controle ocupado.")
            if cmd in ("calibrar_imu", "calibrar_imu_rapido"):
                if self.acao:
                    raise ValueError("Controle ocupado.")
                self.controle.ponte.parar()
                self.rumo_alvo = None
                self.aviso = ""
                cal = getattr(self, "calibrador", None)
                if cal is None:
                    cal = CalibradorImu()
                    self.calibrador = cal
                cal.iniciar(time.monotonic(), "rapido" if cmd.endswith("rapido") else "completo")
                return
            cal = getattr(self, "calibrador", None)
            if cal is not None and cal.ativa:
                raise ValueError("Aguarde ou cancele a calibração do MPU-6050.")
            if self.acao and not (
                self.modo == "manual"
                and getattr(self, "segurando", False)
                and cmd.startswith("segurar ")
            ):
                raise ValueError("Controle ocupado.")
            if cmd == "calibrar_encoder":
                if not getattr(self, "encoder_ativo", True):
                    raise ValueError("O encoder está desativado na configuração.")
                if self.dados is None:
                    raise ValueError("Aguardando leituras dos sensores.")
                self.modo = "manual"
                self.referenciado = False
                self.rumo_alvo = None
                argumentos = ()
            elif cmd in ("manual", "assistido", "missao", "tabuleiro"):
                modo = "assistido" if cmd == "tabuleiro" else cmd
                if getattr(self, "localizador_paredes", None) is not None and modo != self.modo:
                    self.referenciado = False
                self.modo = modo
                self.aviso = ""
                return
            argumentos = ()
            if self.modo == "missao":
                if cmd != "start":
                    raise ValueError("Use Iniciar exploração ou Parar no modo Missão.")
                if not self.pronto_exploracao or self.dados is None:
                    raise ValueError("Calibre o encoder e o raio do chassi antes da exploração.")
                self.cubo_missao = None
                self.reiniciar_mapa(0, 0, 0)
                self.livre.add((0, 0))
                self.referenciado = False
                self.fase_exploracao = "explorando"
                cmd = "explorar"
            elif self.modo == "assistido":
                partes = cmd.upper().split()
                if len(partes) != 3 or partes[0] not in ("REFERENCIA", "ENTREGAR"):
                    raise ValueError("Use referência de pose ou entrega por casas no modo Assistido.")
                if not self.pronto_tabuleiro or self.dados is None:
                    raise ValueError("Configure a localização, as dimensões e a garra antes de usar o tabuleiro.")
                if partes[0] == "REFERENCIA":
                    self.referenciar(partes[1], partes[2])
                    return
                if not self.referenciado or self.controle.garra.posicao == "fechada":
                    raise ValueError("Referencie a pose e confirme que a garra está vazia e aberta.")
                origem, destino = map(self.tabuleiro.endereco, partes[1:])
                if origem == destino or {origem, destino} & self.tabuleiro.bloqueadas:
                    raise ValueError("Escolha casas livres e diferentes para o bloco e o destino.")
                cmd, argumentos = "entregar", (origem, destino)
                self.missao = dict(fase="planejando", origem=origem, destino=destino)
            elif cmd != "calibrar_encoder":
                if cmd.startswith("segurar "):
                    direcao = cmd.split(maxsplit=1)[1]
                    if direcao not in COMANDOS:
                        raise ValueError("Comando indisponível no Raspberry.")
                    self.referenciado = False
                    self.aviso = ""
                    self.stop.clear()
                    if direcao in ("w", "s"):
                        if (not getattr(self, "segurando", False) or self.acao != direcao) and getattr(self, "pose", None) is not None:
                            self.rumo_alvo = self.pose[2]
                    else:
                        self.rumo_alvo = None
                    dados = getattr(self, "dados", None)
                    omega_z = dados.get("gyro", 0.0) if isinstance(dados, dict) else 0.0
                    self.aplicar_segurar(direcao, omega_z)
                    self.acao = direcao
                    self.segurar_ate = time.monotonic() + SEGURAR_TIMEOUT_S
                    if not getattr(self, "segurando", False):
                        self.segurando = True
                        self.segurar_seq = getattr(self, "segurar_seq", 0) + 1
                        seq = self.segurar_seq
                        self.worker = threading.Thread(
                            target=self.executar_segurar, args=(seq,), daemon=True
                        )
                        self.worker.start()
                    return
                if cmd not in (*COMANDOS, "abrir", "fechar", "soltar"):
                    raise ValueError("Comando indisponível no Raspberry.")
                if cmd in COMANDOS:
                    self.referenciado = False
            self.stop.clear()
            self.acao, self.aviso = cmd, ""
            self.worker = threading.Thread(target=self.executar, args=(cmd, *argumentos), daemon=True)
            self.worker.start()

    def executar_segurar(self, seq):
        try:
            while True:
                with self.lock:
                    if getattr(self, "segurar_seq", 0) != seq:
                        return
                    if self.stop.is_set() or self.fim.is_set() or self.falha:
                        self.controle.ponte.parar()
                        self.segurando = False
                        self.segurar_ate = 0.0
                        self.rumo_alvo = None
                        self.acao = None
                        return
                    restante = self.segurar_ate - time.monotonic()
                    if restante <= 0:
                        self.controle.ponte.parar()
                        self.segurando = False
                        self.segurar_ate = 0.0
                        self.rumo_alvo = None
                        self.acao = None
                        return
                self.stop.wait(min(0.05, restante))
        except Exception as exc:
            with self.lock:
                if getattr(self, "segurar_seq", 0) != seq:
                    return
                self.aviso = str(exc)
                try:
                    self.controle.ponte.parar()
                finally:
                    self.segurando = False
                    self.segurar_ate = 0.0
                    self.rumo_alvo = None
                    self.acao = None

    def executar(self, cmd, *argumentos):
        try:
            self.controle.conferir_parada()
            if cmd == "entregar":
                self.entregar(*argumentos)
            elif cmd == "explorar":
                self.explorar()
            elif cmd == "calibrar_encoder":
                self.calibrar_encoder()
            elif cmd in ("abrir", "fechar", "soltar"):
                self.controle.garra.posicionar("aberta" if cmd in ("abrir", "soltar") else "fechada")
            else:
                self.controle.manual(cmd, protegido=False)
        except Exception as exc:
            with self.lock:
                if cmd == "calibrar_encoder" and self.stop.is_set() and not self.falha:
                    self.aviso = ""
                else:
                    self.aviso = str(exc)
                if cmd == "entregar":
                    self.referenciado = False
                    self.missao["fase"] = "cancelada" if self.stop.is_set() else "bloqueada"
                elif cmd == "explorar":
                    self.fase_exploracao = "cancelada" if self.stop.is_set() and not self.falha else "bloqueada"
        finally:
            try:
                self.controle.ponte.parar()
            finally:
                with self.lock:
                    self.acao = None

    def encerrar(self):
        with self.lock:
            self.fim.set()
            self.stop.set()
            worker = self.worker
        if worker:
            worker.join()
        self.leitor.join()
