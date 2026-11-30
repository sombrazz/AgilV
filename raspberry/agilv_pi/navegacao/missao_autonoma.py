"""Missao autonoma: explorar ambiente desconhecido, localizar cubo via visao, coletar e retornar a origem."""

import math
import time
from collections import deque

from ..controle import ASSENTAR_TRACAO_S
from .odometria import erro_angular
from .tabuleiro import cruza_retangulo, deslocar, distancia_ao_segmento, rumo_ate


CELULA_CM = 15
LIMITE_SONDAGENS = 24
LIMITE_CELULAS = 400
LIMITE_EXPLORACAO_S = 180.0
PRAZO_ALINHAMENTO_S = 35.0
AMOSTRAS_CONFIRMACAO = 6
MIN_HITS_CONFIRMACAO = 3
COOLDOWN_FP_S = 22.0
RAIO_FP_CM = 22.0
GYRO_MAPA_MAX_GRAUS_S = 8.0
CONF_PISTA_MIN = 0.28
CONF_CONFIRMACAO_MIN = 0.58


class MapaAutonomo:
    """Mapa incremental em grade de 15 cm seguro contra ecos falsos laterais."""

    def __init__(self):
        self.livres = {(0, 0)}
        self.ocupadas = set()
        self.visitadas = {(0, 0)}
        self.exploradas = set()

    @staticmethod
    def celula(ponto):
        return tuple(round(coord / CELULA_CM) for coord in ponto[:2])

    @staticmethod
    def centro(celula):
        return tuple(coord * CELULA_CM for coord in celula)

    def marcar_visitada(self, ponto):
        cel = self.celula(ponto)
        self.visitadas.add(cel)
        self.livres.add(cel)
        self.ocupadas.discard(cel)
        return cel

    def atualizar_frente(self, pose, leitura, ang_offset=0.0):
        if leitura is None or leitura.estado not in ("ok", "fora de alcance", "muito perto"):
            return
        rumo_raio = pose[2] + ang_offset
        alcance = 180.0 if leitura.estado == "fora de alcance" else min(180.0, float(leitura.cm or 0.0))
        origem_cel = self.celula(pose)
        fim = self.celula(deslocar(pose[:2], rumo_raio, alcance))
        for d in range(6, max(6, int(alcance) - 4), 6):
            casa = self.celula(deslocar(pose[:2], rumo_raio, d))
            if casa != fim:
                self.ocupadas.discard(casa)
                self.livres.add(casa)
        if leitura.estado == "ok" and leitura.cm is not None and 10.0 <= leitura.cm <= 165.0:
            if fim != origem_cel and fim != (0, 0):
                self.ocupadas.add(fim)
                self.livres.discard(fim)

    def atualizar_sensores(self, pose, leituras, *, garra_fechada=False):
        if not isinstance(leituras, dict):
            return
        agora = time.monotonic()
        for lado, offset in (("frente", 0.0), ("esquerda", 90.0), ("direita", -90.0)):
            if lado == "frente" and garra_fechada:
                continue
            leitura = leituras.get(lado)
            if leitura is not None and (agora - leitura.instante) <= 0.45:
                self.atualizar_frente(pose, leitura, ang_offset=offset)

    def marcar_bloqueada(self, celula):
        if celula != (0, 0) and celula not in self.visitadas:
            self.ocupadas.add(celula)
            self.livres.discard(celula)

    def segmento_livre(self, inicio, fim, margem_cm=9.0):
        for cx, cy in map(self.centro, self.ocupadas):
            if distancia_ao_segmento((cx, cy), inicio, fim) <= margem_cm:
                return False
            if cruza_retangulo(
                inicio,
                fim,
                ((cx - margem_cm, cx + margem_cm), (cy - margem_cm, cy + margem_cm)),
            ):
                return False
        return True

    def rota_bfs(self, inicio, destino, *, permitir_desconhecidas=False):
        if inicio == destino:
            return []
        permitidas = (self.visitadas | self.livres) - self.ocupadas
        permitidas.add(inicio)
        permitidas.add(destino)
        fila = deque([(inicio, [])])
        vistos = {inicio}
        vizinhos = ((1, 0), (0, 1), (-1, 0), (0, -1))
        while fila:
            atual, caminho = fila.popleft()
            for dx, dy in vizinhos:
                prox = (atual[0] + dx, atual[1] + dy)
                if prox in vistos or prox in self.ocupadas:
                    continue
                if not permitir_desconhecidas and prox not in permitidas:
                    continue
                novo = [*caminho, prox]
                if prox == destino:
                    return novo
                vistos.add(prox)
                fila.append((prox, novo))
        return None

    def marcar_sondada(self, celula_central, raio_celulas=2):
        cx, cy = celula_central
        limite_sq = raio_celulas * raio_celulas + 1
        for dx in range(-raio_celulas, raio_celulas + 1):
            for dy in range(-raio_celulas, raio_celulas + 1):
                if dx * dx + dy * dy <= limite_sq:
                    self.exploradas.add((cx + dx, cy + dy))

    def proximo_alvo(self, inicio):
        transitaveis = (self.livres | self.visitadas) - self.ocupadas
        transitaveis.add(inicio)
        vizinhos = ((1, 0), (0, 1), (-1, 0), (0, -1))

        def buscar(criterio):
            fila = deque([(inicio, [])])
            vistos = {inicio}
            while fila:
                atual, caminho = fila.popleft()
                if atual != inicio and criterio(atual):
                    return caminho
                candidatos = sorted(
                    ((atual[0] + dx, atual[1] + dy) for dx, dy in vizinhos),
                    key=lambda p: -(p[0] * p[0] + p[1] * p[1]),
                )
                for prox in candidatos:
                    if prox in vistos or prox not in transitaveis:
                        continue
                    vistos.add(prox)
                    fila.append((prox, [*caminho, prox]))
            return None

        caminho = buscar(lambda c: c not in self.exploradas and c not in self.visitadas)
        if caminho is not None:
            return caminho
        return buscar(
            lambda c: c not in self.visitadas
            and (abs(c[0] - inicio[0]) + abs(c[1] - inicio[1]) >= 2)
        )


def selecionar_cubo(visao, *, incluir_pistas=False, conf_min=0.0):
    """Valida e seleciona a melhor deteccao geometrica de cubo no quadro."""
    if not isinstance(visao, dict) or not visao.get("pronto"):
        return None
    deteccoes = list(visao.get("deteccoes") or [])
    if incluir_pistas:
        for item in visao.get("pistas") or []:
            if isinstance(item, dict):
                copia = dict(item)
                copia["eh_pista"] = True
                deteccoes.append(copia)
    if not deteccoes:
        return None
    largura = max(1, int(visao.get("largura") or 640))
    altura = max(1, int(visao.get("altura") or 480))
    melhor = None
    melhor_chave = None
    for det in deteccoes:
        if not isinstance(det, dict):
            continue
        forma = str(det.get("forma", "")).lower()
        orig = str(det.get("classe_original", "")).lower()
        if forma not in ("cubo", "cube") and orig not in ("cubo", "cube"):
            continue
        bbox = det.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            continue
        try:
            x1, y1, x2, y2 = (float(v) for v in bbox)
            conf = float(det.get("confianca", 0.0))
        except (TypeError, ValueError):
            continue
        if conf < conf_min:
            continue
        bw = x2 - x1
        bh = y2 - y1
        if bw <= 0 or bh <= 0:
            continue
        y1_rel = y1 / altura
        y2_rel = y2 / altura
        cy = (y1 + y2) / 2.0
        cy_rel = cy / altura
        min_y1 = 0.24 if y2_rel >= 0.76 else 0.30
        if y1_rel < min_y1 or not (0.20 <= cy_rel <= 0.86):
            continue
        aspect = bw / bh
        max_aspect = 2.10 if y2_rel >= 0.58 else 1.65
        if not (0.52 <= aspect <= max_aspect):
            continue
        area_rel = det.get("area_relativa")
        if area_rel is None:
            area_rel = (bw * bh) / (largura * altura)
        else:
            area_rel = float(area_rel)
        if not (0.0007 <= area_rel <= 0.38):
            continue
        cx = (x1 + x2) / 2.0
        tam_rel = max(bw / largura, bh / altura)
        max_tam_rel = min(0.46, 0.13 + max(0.0, y2_rel - 0.38) * 0.90)
        if tam_rel > max_tam_rel:
            continue
        if y2_rel > 0.66 and tam_rel < 0.045:
            continue
        erro_h = det.get("erro_horizontal")
        if erro_h is None:
            erro_h = (cx - largura / 2.0) / (largura / 2.0)
        else:
            erro_h = float(erro_h)
        dist_est_cm = max(6.0, min(180.0, 3.6 / max(tam_rel, 0.02)))
        candidato = {
            "confianca": conf,
            "erro_h": erro_h,
            "area_rel": area_rel,
            "y2_rel": y2_rel,
            "tam_rel": tam_rel,
            "dist_est_cm": dist_est_cm,
            "eh_pista": bool(det.get("eh_pista", False)),
            "bbox": [x1, y1, x2, y2],
        }
        chave = (conf, -abs(erro_h), area_rel)
        if melhor_chave is None or chave > melhor_chave:
            melhor_chave = chave
            melhor = candidato
    return melhor


class MissaoAutonoma:
    """Executa busca autonoma por visao, alinhamento, coleta por garra e retorno a (0,0)."""

    def __init__(
        self,
        controle,
        raio_cm,
        ler_pose,
        marcha,
        ler_visao,
        publicar,
        *,
        corrigir_reta=None,
        imu_estabilizado=None,
        ler_gyro=None,
        escala=0,
        alcance_garra=18.0,
        corrigir_pose=None,
        atualizar_vel_nominal=None,
    ):
        self.controle = controle
        self.raio = float(raio_cm or 10.5)
        self.ler_pose = ler_pose
        self.marcha = marcha
        self.ler_visao = ler_visao
        self.publicar_cb = publicar
        self.corrigir_reta = corrigir_reta
        self.imu_estabilizado = imu_estabilizado or (lambda: False)
        self.ler_gyro = ler_gyro or (lambda: 0.0)
        self.escala = float(escala or 0.0)
        self.alcance_garra = float(alcance_garra or 18.0)
        self.corrigir_pose = corrigir_pose
        self.atualizar_vel_nominal = atualizar_vel_nominal
        self.mapa = MapaAutonomo()
        self.prazo_missao = time.monotonic() + LIMITE_EXPLORACAO_S
        self.falsos_positivos = []
        self.sondagens_realizadas = 0
        self.max_dist_origem = 0.0
        self.referencia_origem = None
        self._pista_giro = None

    def _estimar_ponto_cubo(self, cubo, frente_cm=None):
        pose = self.ler_pose()
        if frente_cm is not None and abs(cubo["erro_h"]) <= 0.25 and frente_cm <= 120.0:
            dist = frente_cm
        else:
            dist = cubo["dist_est_cm"]
        ang_mundo = pose[2] - cubo["erro_h"] * 28.0
        return deslocar(pose[:2], ang_mundo, dist)

    def _registrar_falso_positivo(self, cubo, frente_cm=None):
        if cubo is None:
            return
        agora = time.monotonic()
        self.falsos_positivos = [fp for fp in self.falsos_positivos if fp[2] > agora]
        x_cm, y_cm = self._estimar_ponto_cubo(cubo, frente_cm)
        self.falsos_positivos.append((x_cm, y_cm, agora + COOLDOWN_FP_S))

    def _eh_falso_positivo(self, cubo, frente_cm=None):
        if cubo is None:
            return False
        if cubo["confianca"] >= 0.96 and cubo["tam_rel"] >= 0.18:
            return False
        agora = time.monotonic()
        self.falsos_positivos = [fp for fp in self.falsos_positivos if fp[2] > agora]
        if not self.falsos_positivos:
            return False
        ponto = self._estimar_ponto_cubo(cubo, frente_cm)
        return any(math.dist(ponto, (fx, fy)) <= RAIO_FP_CM for fx, fy, _ in self.falsos_positivos)

    def _publicar(self, fase=None, *, cubo=None, atualizar_cubo=False):
        try:
            self.publicar_cb(
                self.mapa,
                fase=fase,
                cubo=cubo,
                atualizar_cubo=atualizar_cubo,
            )
        except TypeError:
            self.publicar_cb(self.mapa)

    def _esperar_seguro(self, duracao):
        fim = time.monotonic() + max(0.0, duracao)
        while time.monotonic() < fim:
            self.controle.conferir_parada()
            restante = fim - time.monotonic()
            if restante <= 0:
                break
            time.sleep(min(0.04, restante))

    def _ler_frente_suave(self):
        try:
            leituras = self.controle.ultrassons.atual()
        except Exception:
            return None
        if not isinstance(leituras, dict):
            return None
        frente = leituras.get("frente")
        if frente is None or time.monotonic() - frente.instante > 0.45:
            return None
        return frente

    def _ler_frente_fresco(self):
        agora = time.monotonic()
        try:
            leitura = self.controle._frente_nova(agora, min(self.prazo_missao, agora + 0.35))
            if leitura is not None:
                return leitura
        except Exception:
            pass
        return self._ler_frente_suave()

    def _lado_mais_livre(self):
        try:
            leituras = self.controle.ultrassons.atual() or {}
        except Exception:
            return 1
        esq = leituras.get("esquerda")
        dir_ = leituras.get("direita")
        d_esq = 400.0 if (esq and esq.estado == "fora de alcance") else (esq.cm if esq and esq.estado == "ok" else 0.0)
        d_dir = 400.0 if (dir_ and dir_.estado == "fora de alcance") else (dir_.cm if dir_ and dir_.estado == "ok" else 0.0)
        return 1 if d_esq >= d_dir else -1

    def _pot_avanco(self):
        coleta_pot = float(self.controle.coleta.get("potencia", 0.85))
        mov_pot = float(self.controle.mov.get("potencia", 0.85))
        return max(0.30, min(1.0, min(coleta_pot, mov_pot)))

    def _pot_giro(self):
        coleta_pot = float(self.controle.coleta.get("potencia", 0.85))
        mov_pot = float(self.controle.mov.get("potencia", 0.85))
        return max(0.75, min(1.0, max(coleta_pot, mov_pot * 0.9)))

    def _pulso_motor(self, esq, dir_, duracao):
        self.controle.conferir_parada()
        try:
            self.controle.ponte.pulso(esq, dir_, duracao)
            self._esperar_seguro(duracao)
        finally:
            self.controle.ponte.parar()

    def girar_para(self, rumo_alvo, *, tolerancia=6.5, prazo_s=6.0, vigiar_pista=False):
        self.controle.ponte.parar()
        self._pista_giro = None
        t_giro = time.monotonic()
        fim = t_giro + prazo_s
        base_pot = self._pot_giro()
        sinal_atual = None
        correcoes = 0
        try:
            while time.monotonic() < fim:
                self.controle.conferir_parada()
                _, _, atual = self.ler_pose()
                if vigiar_pista:
                    vis = self.ler_visao(espera_s=0.0)
                    inst = vis.get("instante_mono") if isinstance(vis, dict) else None
                    if inst is None or inst >= t_giro - 0.12:
                        cand = selecionar_cubo(
                            vis, incluir_pistas=True, conf_min=CONF_PISTA_MIN
                        )
                        if cand is not None and not self._eh_falso_positivo(cand):
                            self._pista_giro = (cand, atual)
                            self.controle.ponte.parar()
                            self._esperar_seguro(0.10)
                            return True
                erro = erro_angular(rumo_alvo, atual)
                if abs(erro) <= tolerancia:
                    self.controle.ponte.parar()
                    self._esperar_seguro(0.10)
                    return True
                sinal = 1 if erro > 0 else -1
                if sinal_atual is not None and sinal != sinal_atual:
                    self.controle.ponte.parar()
                    self._esperar_seguro(0.08)
                    erro_pos = erro_angular(rumo_alvo, self.ler_pose()[2])
                    if abs(erro_pos) <= tolerancia * 1.3 or correcoes >= 1:
                        return abs(erro_pos) <= tolerancia * 1.5
                    correcoes += 1
                    sinal = 1 if erro_pos > 0 else -1
                sinal_atual = sinal
                pot = max(0.65, base_pot * 0.82) if abs(erro) <= 18.0 else base_pot
                esq, dir_ = (-1, 1) if sinal > 0 else (1, -1)
                self.controle.dirigir_potencias(esq * pot, dir_ * pot)
                time.sleep(min(0.025, max(0.0, fim - time.monotonic())))
        finally:
            self.controle.ponte.parar()
        self._esperar_seguro(0.08)
        return abs(erro_angular(rumo_alvo, self.ler_pose()[2])) <= tolerancia * 1.5

    def _aplicar_fusao_us(
        self,
        ix,
        iy,
        rumo_alvo,
        pot_base,
        d_us_ini,
        ultimo_us_cm,
        t_mov_ini,
    ):
        if d_us_ini is None or ultimo_us_cm is None:
            return
        if self.corrigir_pose is None and self.atualizar_vel_nominal is None:
            return
        dt_mov = time.monotonic() - t_mov_ini
        if dt_mov < 0.20:
            return
        frente_fim = self._ler_frente_suave()
        if (
            frente_fim is None
            or frente_fim.estado != "ok"
            or frente_fim.cm is None
            or abs(float(frente_fim.cm) - ultimo_us_cm) > 14.0
        ):
            return
        px_f, py_f, ang_f = self.ler_pose()
        cosseno = max(0.97, math.cos(math.radians(erro_angular(rumo_alvo, ang_f))))
        delta_us = (d_us_ini - float(frente_fim.cm)) / cosseno
        if not (2.0 <= delta_us <= 120.0):
            return
        if (delta_us / dt_mov) > 65.0:
            return
        if self.atualizar_vel_nominal is not None and dt_mov >= 0.35 and delta_us >= 8.0:
            self.atualizar_vel_nominal((delta_us / dt_mov) / max(0.35, pot_base))
        if self.corrigir_pose is not None:
            rad_alvo = math.radians(rumo_alvo)
            x_us = ix + delta_us * math.cos(rad_alvo)
            y_us = iy + delta_us * math.sin(rad_alvo)
            dx = (x_us - px_f) * 0.85
            dy = (y_us - py_f) * 0.85
            if math.hypot(dx, dy) >= 1.2:
                self.corrigir_pose(dx, dy)
                self.mapa.marcar_visitada(self.ler_pose())

    def avancar_reto(
        self,
        distancia_cm,
        *,
        parar_frente_cm=20.0,
        vigiar_cubo=False,
        rumo_fixo=None,
        prazo_s=8.0,
    ):
        self.controle.conferir_parada()
        ix, iy, irumo = self.ler_pose()
        rumo_alvo = irumo if rumo_fixo is None else rumo_fixo
        d_us_ini = None
        ultimo_us_cm = None
        us_continuo = False
        if parar_frente_cm is not None:
            frente_ini = self._ler_frente_suave()
            if frente_ini is not None:
                self.mapa.atualizar_frente((ix, iy, irumo), frente_ini)
                if frente_ini.estado == "muito perto" or (
                    frente_ini.estado == "ok" and frente_ini.cm is not None and frente_ini.cm <= parar_frente_cm
                ):
                    return ("obstaculo", None)
                if frente_ini.estado == "ok" and frente_ini.cm is not None and 12.0 <= frente_ini.cm <= 210.0:
                    d_us_ini = float(frente_ini.cm)
                    ultimo_us_cm = d_us_ini
                    us_continuo = True

        pot_base = self._pot_avanco()
        dist_min_parada = max(0.0, distancia_cm - 0.8)
        ultima_dist = 0.0
        t_mov_ini = time.monotonic()
        ultimo_progresso_t = t_mov_ini
        ultima_celula = self.mapa.celula((ix, iy))
        hits_movimento = 0
        tempo_estimado = 0.45 + (distancia_cm / max(10.0, 18.0 * pot_base)) * 1.85
        fim = t_mov_ini + min(prazo_s, max(0.85, tempo_estimado))
        garra_ocupada = parar_frente_cm is None

        def finalizar(motivo, cubo=None):
            self.controle.ponte.parar()
            if parar_frente_cm is not None and us_continuo:
                self._aplicar_fusao_us(
                    ix,
                    iy,
                    rumo_alvo,
                    pot_base,
                    d_us_ini,
                    ultimo_us_cm,
                    t_mov_ini,
                )
            return (motivo, cubo)

        with self.marcha(1):
            try:
                while time.monotonic() < fim:
                    self.controle.conferir_parada()
                    px, py, ang = self.ler_pose()
                    cel = self.mapa.marcar_visitada((px, py))
                    if cel != ultima_celula:
                        ultima_celula = cel
                        self._publicar()

                    if abs(erro_angular(rumo_alvo, ang)) > 10.0:
                        us_continuo = False

                    self._atualizar_mapa_sensores(garra_fechada=garra_ocupada)
                    frente = self._ler_frente_suave()
                    if us_continuo and frente is not None:
                        if frente.estado == "ok" and frente.cm is not None:
                            if abs(float(frente.cm) - ultimo_us_cm) > 16.0:
                                us_continuo = False
                            else:
                                ultimo_us_cm = float(frente.cm)
                        elif frente.estado != "ok":
                            us_continuo = False

                    if frente is not None and parar_frente_cm is not None:
                        if frente.estado == "muito perto" or (
                            frente.estado == "ok" and frente.cm is not None and frente.cm <= parar_frente_cm
                        ):
                            return finalizar("obstaculo")

                    if vigiar_cubo:
                        vis = self.ler_visao(espera_s=0.0)
                        inst = vis.get("instante_mono") if isinstance(vis, dict) else None
                        if inst is None or inst >= t_mov_ini - 0.12:
                            cubo = selecionar_cubo(
                                vis, incluir_pistas=True, conf_min=CONF_PISTA_MIN
                            )
                            if cubo is not None and not self._eh_falso_positivo(cubo):
                                return finalizar("cubo", cubo)

                    percorrido = math.dist((ix, iy), (px, py))
                    if percorrido >= dist_min_parada:
                        return finalizar("ok")

                    if percorrido > ultima_dist + 0.5:
                        ultima_dist = percorrido
                        ultimo_progresso_t = time.monotonic()
                    elif time.monotonic() - ultimo_progresso_t >= 2.2:
                        return finalizar("ok")

                    if self.imu_estabilizado() and self.corrigir_reta is not None:
                        erro = erro_angular(rumo_alvo, ang)
                        esq, dir_ = self.corrigir_reta(1, pot_base, erro, self.ler_gyro())
                    else:
                        esq, dir_ = pot_base, pot_base
                    self.controle.dirigir_potencias(esq, dir_)
                    time.sleep(min(0.04, max(0.0, fim - time.monotonic())))
                return finalizar("ok")
            finally:
                self.controle.ponte.parar()

    def recuar_curto(self, distancia_cm=9.0, duracao_max_s=0.45):
        self.controle.conferir_parada()
        ix, iy, rumo_alvo = self.ler_pose()
        pot_re = min(0.75, self._pot_avanco())
        fim = time.monotonic() + duracao_max_s
        with self.marcha(-1):
            try:
                while time.monotonic() < fim:
                    self.controle.conferir_parada()
                    px, py, ang = self.ler_pose()
                    if math.dist((ix, iy), (px, py)) >= distancia_cm:
                        break
                    if self.imu_estabilizado() and self.corrigir_reta is not None:
                        erro = erro_angular(rumo_alvo, ang)
                        esq, dir_ = self.corrigir_reta(-1, pot_re, erro, self.ler_gyro())
                    else:
                        esq, dir_ = -pot_re, -pot_re
                    self.controle.dirigir_potencias(esq, dir_)
                    time.sleep(min(0.04, max(0.0, fim - time.monotonic())))
            finally:
                self.controle.ponte.parar()

    def _atualizar_mapa_sensores(self, *, leitura_frente=None, garra_fechada=False):
        pose = self.ler_pose()
        self.max_dist_origem = max(self.max_dist_origem, math.hypot(pose[0], pose[1]))
        if leitura_frente is None and abs(float(self.ler_gyro())) >= GYRO_MAPA_MAX_GRAUS_S:
            return {}
        try:
            leituras = dict(self.controle.ultrassons.atual() or {})
        except Exception:
            leituras = {}
        if leitura_frente is not None:
            leituras["frente"] = leitura_frente
        self.mapa.atualizar_sensores(pose, leituras, garra_fechada=garra_fechada)
        return leituras

    def _checar_visao_parado(self, tentativas=2, *, incluir_pistas=False, conf_min=0.0):
        for i in range(max(1, tentativas)):
            self.controle.conferir_parada()
            t_ant = time.monotonic()
            if i > 0:
                self._esperar_seguro(0.12)
            visao = self.ler_visao(apos_mono=t_ant, espera_s=0.30)
            cubo = selecionar_cubo(
                visao, incluir_pistas=incluir_pistas, conf_min=conf_min
            )
            if cubo is not None and not self._eh_falso_positivo(cubo):
                return cubo
        return None

    def _confirmar_cubo_estavel(
        self, referencia_inicial=None, *, conf_min=CONF_CONFIRMACAO_MIN
    ):
        self.controle.ponte.parar()
        self._esperar_seguro(0.20)
        frente = self._ler_frente_suave()
        frente_cm = frente.cm if frente is not None and frente.estado == "ok" else None
        ancora = None
        hits = []
        falhas = 0
        saltos = 0
        max_falhas = AMOSTRAS_CONFIRMACAO - MIN_HITS_CONFIRMACAO

        for i in range(AMOSTRAS_CONFIRMACAO):
            self.controle.conferir_parada()
            t_ant = time.monotonic()
            if i > 0:
                self._esperar_seguro(0.08)
            visao = self.ler_visao(apos_mono=t_ant, espera_s=0.25)
            cand = selecionar_cubo(visao, incluir_pistas=True, conf_min=conf_min)
            if cand is not None and not self._eh_falso_positivo(cand, frente_cm):
                if ancora is None:
                    ancora = cand
                    hits.append(cand)
                else:
                    mesmo_h = abs(cand["erro_h"] - ancora["erro_h"]) <= 0.18
                    razao_tam = cand["tam_rel"] / max(ancora["tam_rel"], 0.01)
                    if mesmo_h and 0.60 <= razao_tam <= 1.65:
                        hits.append(cand)
                    else:
                        saltos += 1
                        falhas += 1
            else:
                falhas += 1
            if falhas > max_falhas or saltos >= 2:
                break

        if len(hits) >= MIN_HITS_CONFIRMACAO and saltos < 2:
            estabilizado = dict(hits[-1])
            ultimos = hits[-min(3, len(hits)):]
            estabilizado["erro_h"] = sum(h["erro_h"] for h in ultimos) / len(ultimos)
            return estabilizado

        return None

    def _investigar_pista(self, pista, *, rumo_avistado=None):
        """Da uma checadinha rapida na piscada; descarta na hora se sumir, aproxima se persistir."""
        self.controle.ponte.parar()
        rumo_base = self.ler_pose()[2] if rumo_avistado is None else float(rumo_avistado)
        rumo_pista = (rumo_base - pista["erro_h"] * 28.0) % 360
        if abs(erro_angular(rumo_pista, self.ler_pose()[2])) > 4.5:
            self.girar_para(rumo_pista, tolerancia=4.5, prazo_s=2.8)
            self._esperar_seguro(0.15)

        frente = self._ler_frente_suave()
        frente_cm = frente.cm if frente is not None and frente.estado == "ok" else None

        fortes = []
        fracos = []
        ancora = None
        for i in range(5):
            self.controle.conferir_parada()
            t_ant = time.monotonic()
            if i > 0:
                self._esperar_seguro(0.08)
            visao = self.ler_visao(apos_mono=t_ant, espera_s=0.25)
            cand = selecionar_cubo(visao, incluir_pistas=True, conf_min=CONF_PISTA_MIN)
            if cand is None or self._eh_falso_positivo(cand, frente_cm):
                continue
            if ancora is None:
                ancora = cand
            else:
                mesmo_h = abs(cand["erro_h"] - ancora["erro_h"]) <= 0.20
                razao_tam = cand["tam_rel"] / max(ancora["tam_rel"], 0.01)
                if not (mesmo_h and 0.55 <= razao_tam <= 1.80):
                    continue
            if cand["confianca"] >= CONF_CONFIRMACAO_MIN:
                fortes.append(cand)
            else:
                fracos.append(cand)
            if len(fortes) >= 3:
                estabilizado = dict(fortes[-1])
                ultimos = fortes[-min(3, len(fortes)):]
                estabilizado["erro_h"] = sum(h["erro_h"] for h in ultimos) / len(ultimos)
                return estabilizado

        if len(fortes) + len(fracos) < 2:
            self._registrar_falso_positivo(pista, frente_cm)
            return None

        ultimo = fortes[-1] if fortes else fracos[-1]
        rumo_aprox = self.ler_pose()[2]
        if abs(ultimo["erro_h"]) > 0.14:
            rumo_aprox = (rumo_aprox - ultimo["erro_h"] * 26.0) % 360
            self.girar_para(rumo_aprox, tolerancia=4.5, prazo_s=2.5)

        frente_f = self._ler_frente_fresco()
        if frente_f is not None and (
            frente_f.estado == "muito perto"
            or (frente_f.estado == "ok" and frente_f.cm is not None and frente_f.cm < 32.0)
        ):
            self._registrar_falso_positivo(
                ultimo, frente_f.cm if frente_f.estado == "ok" else None
            )
            return None

        folga_f = (
            float(frente_f.cm) - 20.0
            if (frente_f is not None and frente_f.estado == "ok" and frente_f.cm is not None)
            else 25.0
        )
        passo_inv = min(26.0, max(15.0, folga_f))
        self.avancar_reto(
            passo_inv,
            parar_frente_cm=16.0,
            vigiar_cubo=False,
            rumo_fixo=rumo_aprox,
            prazo_s=2.8,
        )
        self.mapa.marcar_visitada(self.ler_pose())
        self._publicar()
        self._esperar_seguro(0.15)

        cand_perto = self._checar_visao_parado(
            tentativas=2, incluir_pistas=True, conf_min=CONF_PISTA_MIN
        )
        if cand_perto is not None and abs(cand_perto["erro_h"]) > 0.15:
            rumo_aj = (self.ler_pose()[2] - cand_perto["erro_h"] * 26.0) % 360
            self.girar_para(rumo_aj, tolerancia=4.5, prazo_s=2.2)
            self._esperar_seguro(0.12)

        confirmado = self._confirmar_cubo_estavel(cand_perto or ultimo)
        if confirmado is not None:
            return confirmado

        f_fim = self._ler_frente_suave()
        self._registrar_falso_positivo(
            cand_perto or ultimo,
            f_fim.cm if (f_fim is not None and f_fim.estado == "ok") else None,
        )
        return None

    def _sondar_e_procurar(self, celula_atual):
        self.sondagens_realizadas += 1
        _, _, rumo_ini = self.ler_pose()
        sentido = self._lado_mais_livre()
        offsets = [sentido * i * 60 for i in range(6)]
        for i, off in enumerate(offsets):
            rumo = (rumo_ini + off) % 360
            if i > 0 or abs(erro_angular(rumo, self.ler_pose()[2])) > 5.5:
                self.girar_para(rumo, vigiar_pista=True)
                if self._pista_giro is not None:
                    pista_g, rumo_g = self._pista_giro
                    self._pista_giro = None
                    confirmado = self._investigar_pista(pista_g, rumo_avistado=rumo_g)
                    if confirmado is not None:
                        return confirmado
                    if abs(erro_angular(rumo, self.ler_pose()[2])) > 5.5:
                        self.girar_para(rumo, vigiar_pista=False)
                self._esperar_seguro(0.14)
            leitura = self._ler_frente_fresco()
            self._atualizar_mapa_sensores(leitura_frente=leitura)
            self._publicar()

            pista_p = self._checar_visao_parado(
                tentativas=2, incluir_pistas=True, conf_min=CONF_PISTA_MIN
            )
            if pista_p is not None:
                confirmado = self._investigar_pista(pista_p)
                if confirmado is not None:
                    return confirmado
                if abs(erro_angular(rumo, self.ler_pose()[2])) > 5.5:
                    self.girar_para(rumo, vigiar_pista=False)
        self.mapa.marcar_sondada(celula_atual)
        return None

    def _escolher_escape_ao_vivo(self):
        leitura_f = self._ler_frente_fresco()
        leituras = self._atualizar_mapa_sensores(leitura_frente=leitura_f)

        def dist_lado(lado):
            lei = leituras.get(lado)
            if lei is None:
                return 0.0
            if lei.estado == "fora de alcance":
                return 240.0
            if lei.estado == "ok" and lei.cm is not None:
                return float(lei.cm)
            return 0.0

        f_cm = dist_lado("frente")
        e_cm = dist_lado("esquerda")
        d_cm = dist_lado("direita")
        bonus_lat = 5.0 if f_cm < 30.0 else 0.0
        opcoes = [
            (f_cm, 0.0, f_cm),
            (e_cm + bonus_lat, 90.0, e_cm),
            (d_cm + bonus_lat, -90.0, d_cm),
        ]
        _, best_offset, best_cm = max(opcoes, key=lambda item: item[0])
        return best_offset, best_cm, f_cm, e_cm, d_cm

    def _fase_exploracao(self):
        self._publicar("explorando", cubo=None, atualizar_cubo=True)
        escapes_canto = 0
        total_escapes = 0
        while self.sondagens_realizadas < LIMITE_SONDAGENS and len(self.mapa.visitadas) < LIMITE_CELULAS:
            if time.monotonic() >= self.prazo_missao:
                return ("fim", "limite_exploracao")
            self.controle.conferir_parada()
            pose = self.ler_pose()
            atual = self.mapa.marcar_visitada(pose)

            if atual not in self.mapa.exploradas:
                cubo = self._sondar_e_procurar(atual)
                if cubo is not None:
                    return ("cubo", cubo)

            caminho = self.mapa.proximo_alvo(atual)
            if not caminho:
                self._atualizar_mapa_sensores()
                self._publicar()
                caminho = self.mapa.proximo_alvo(atual)
            if not caminho:
                if total_escapes >= 12:
                    return ("fim", "sem_passagens")
                best_offset, best_cm, f_cm, e_cm, d_cm = self._escolher_escape_ao_vivo()
                if best_cm >= 35.0:
                    total_escapes += 1
                    escapes_canto = 0
                    rumo_esp = (self.ler_pose()[2] + best_offset) % 360
                    pos_agora = self.ler_pose()[:2]
                    for step_idx in (1, 2, 3, 4):
                        cel_dir = self.mapa.celula(deslocar(pos_agora, rumo_esp, step_idx * CELULA_CM))
                        self.mapa.exploradas.discard(cel_dir)
                        self.mapa.ocupadas.discard(cel_dir)
                        self.mapa.livres.add(cel_dir)
                    self.girar_para(rumo_esp)
                    self._esperar_seguro(0.12)
                    leitura_esc = self._ler_frente_fresco()
                    self._atualizar_mapa_sensores(leitura_frente=leitura_esc)
                    self._publicar()
                    cubo_esc = self._checar_visao_parado(
                        tentativas=2, incluir_pistas=True, conf_min=CONF_PISTA_MIN
                    )
                    if cubo_esc is not None:
                        confirmado = self._investigar_pista(cubo_esc)
                        if confirmado is not None:
                            return ("cubo", confirmado)
                        if abs(erro_angular(rumo_esp, self.ler_pose()[2])) > 6.5:
                            self.girar_para(rumo_esp)
                    dist_esp = min(45.0, max(15.0, best_cm - 22.0))
                    alvo_esc = deslocar(self.ler_pose()[:2], rumo_esp, dist_esp)
                    for _tent in range(3):
                        restante_esc = math.dist(self.ler_pose()[:2], alvo_esc)
                        if restante_esc < 10.0:
                            break
                        rumo_e = rumo_ate(self.ler_pose()[:2], alvo_esc)
                        if abs(erro_angular(rumo_e, self.ler_pose()[2])) > 8.0:
                            self.girar_para(rumo_e)
                            self._esperar_seguro(0.10)
                        motivo, cubo_achado = self.avancar_reto(
                            restante_esc,
                            parar_frente_cm=20.0,
                            vigiar_cubo=True,
                            rumo_fixo=rumo_e,
                            prazo_s=max(4.0, restante_esc / 5.0),
                        )
                        self.mapa.marcar_visitada(self.ler_pose())
                        self._publicar()
                        if motivo == "cubo" and cubo_achado is not None:
                            confirmado = self._investigar_pista(cubo_achado)
                            if confirmado is not None:
                                return ("cubo", confirmado)
                            continue
                        break
                    continue
                if f_cm < 28.0 and e_cm < 35.0 and d_cm < 35.0 and escapes_canto < 3:
                    escapes_canto += 1
                    total_escapes += 1
                    self.recuar_curto(12.0, 0.55)
                    self.girar_para((self.ler_pose()[2] + 180.0) % 360)
                    self._atualizar_mapa_sensores()
                    self._publicar()
                    continue
                return ("fim", "sem_passagens")

            pos_atual = self.ler_pose()[:2]
            proxima = caminho[0]
            rumo_base = rumo_ate(pos_atual, self.mapa.centro(proxima))
            destino_cel = proxima
            for cand in caminho[1:4]:
                alvo_cand = self.mapa.centro(cand)
                if abs(erro_angular(rumo_base, rumo_ate(pos_atual, alvo_cand))) > 15.0:
                    break
                if not self.mapa.segmento_livre(pos_atual, alvo_cand, margem_cm=8.5):
                    break
                destino_cel = cand
            alvo_cm = self.mapa.centro(destino_cel)
            rumo = rumo_ate(pos_atual, alvo_cm)
            self.girar_para(rumo)
            self._esperar_seguro(0.12)

            leitura = self._ler_frente_fresco()
            self._atualizar_mapa_sensores(leitura_frente=leitura)
            self._publicar()

            # Checa rapidamente se um cubo apareceu ao virar para a passagem.
            cubo_virada = self._checar_visao_parado(
                tentativas=2, incluir_pistas=True, conf_min=CONF_PISTA_MIN
            )
            if cubo_virada is not None:
                confirmado = self._investigar_pista(cubo_virada)
                if confirmado is not None:
                    return ("cubo", confirmado)
                if abs(erro_angular(rumo, self.ler_pose()[2])) > 6.5:
                    self.girar_para(rumo)
                    self._esperar_seguro(0.10)
                    leitura = self._ler_frente_fresco()
                    self._atualizar_mapa_sensores(leitura_frente=leitura)
                    self._publicar()

            if leitura is not None and (
                leitura.estado == "muito perto"
                or (leitura.estado == "ok" and leitura.cm is not None and leitura.cm < 13.0)
            ):
                self.recuar_curto(9.0, 0.40)
                continue
            if leitura is not None and leitura.estado == "ok" and leitura.cm is not None and leitura.cm < 28.0:
                self.mapa.marcar_bloqueada(proxima)
                self._publicar()
                continue

            for _tent in range(3):
                pos_agora = self.ler_pose()[:2]
                dist_alvo = math.dist(pos_agora, alvo_cm)
                if dist_alvo < 10.0:
                    break
                rumo_seg = rumo_ate(pos_agora, alvo_cm)
                if abs(erro_angular(rumo_seg, self.ler_pose()[2])) > 8.0:
                    self.girar_para(rumo_seg)
                    self._esperar_seguro(0.10)
                leitura_seg = self._ler_frente_suave() if _tent > 0 else leitura
                dist_max_us = (
                    max(15.0, float(leitura_seg.cm) - 22.0)
                    if (leitura_seg is not None and leitura_seg.estado == "ok" and leitura_seg.cm is not None)
                    else 65.0
                )
                dist = min(dist_alvo, dist_max_us)
                motivo, cubo_achado = self.avancar_reto(
                    dist,
                    parar_frente_cm=20.0,
                    vigiar_cubo=True,
                    rumo_fixo=rumo_seg,
                    prazo_s=max(4.0, dist / 5.0),
                )
                self.mapa.marcar_visitada(self.ler_pose())
                self._publicar()
                if motivo == "cubo" and cubo_achado is not None:
                    confirmado = self._investigar_pista(cubo_achado)
                    if confirmado is not None:
                        return ("cubo", confirmado)
                    continue
                if motivo == "obstaculo":
                    frente_obs = self._ler_frente_suave()
                    self._atualizar_mapa_sensores(leitura_frente=frente_obs)
                    self._publicar()
                break
        return ("fim", "limite_exploracao")

    def _publicar_estimativa_cubo(self, cubo, frente_cm):
        pose = self.ler_pose()
        if frente_cm is not None and abs(cubo["erro_h"]) <= 0.25 and frente_cm <= 120.0:
            dist = frente_cm
        else:
            dist = cubo["dist_est_cm"]
        cel = self.mapa.celula(deslocar(pose[:2], pose[2], dist))
        self._publicar(cubo=cel, atualizar_cubo=True)

    def _fase_alinhar_e_coletar(self, cubo_inicial):
        self._publicar("align")
        if self.controle.garra.posicao != "aberta":
            self.controle.garra.posicionar("aberta")

        prazo = time.monotonic() + PRAZO_ALINHAMENTO_S
        ultimo_cubo = cubo_inicial
        ultimo_cubo_t = time.monotonic()
        ultimo_frente_cm = None
        quadros_vistos = 1
        passos_avanco = 0
        perdas_seguidas = 0
        tentativas_busca = 0
        acabou_de_girar = False

        while time.monotonic() < prazo:
            self.controle.conferir_parada()
            self._esperar_seguro(0.12)
            t_frame = time.monotonic()
            visao = self.ler_visao(apos_mono=t_frame, espera_s=0.35)
            cubo = selecionar_cubo(visao, incluir_pistas=True, conf_min=0.35)
            frente = self._ler_frente_suave()
            frente_cm = frente.cm if frente is not None and frente.estado == "ok" else None
            if frente_cm is not None:
                ultimo_frente_cm = frente_cm

            if cubo is not None and (passos_avanco > 0 or not self._eh_falso_positivo(cubo, frente_cm)):
                salto_suspeito = (
                    ultimo_cubo is not None
                    and not acabou_de_girar
                    and abs(cubo["erro_h"] - ultimo_cubo["erro_h"]) > 0.45
                )
                acabou_de_girar = False
                if salto_suspeito:
                    perdas_seguidas += 1
                    continue

                quadros_vistos += 1
                perdas_seguidas = 0
                tentativas_busca = 0
                ultimo_cubo = cubo
                ultimo_cubo_t = time.monotonic()
                self._publicar_estimativa_cubo(cubo, frente_cm)

                perto_por_frame = cubo["y2_rel"] >= 0.55 or (ultimo_frente_cm is not None and ultimo_frente_cm <= 25.0)
                tol_h = 0.20 if perto_por_frame else 0.15
                if abs(cubo["erro_h"]) > tol_h:
                    self._publicar("align")
                    esq, dir_ = (-1, 1) if cubo["erro_h"] < 0 else (1, -1)
                    pot = self._pot_giro()
                    dur = max(0.08, min(0.15, 0.07 + abs(cubo["erro_h"]) * 0.09))
                    acabou_de_girar = True
                    self._pulso_motor(esq * pot, dir_ * pot, dur)
                    self._esperar_seguro(0.18)
                    continue

                self._publicar("coletando")
                perto_us = (frente is not None) and (
                    frente.estado == "muito perto"
                    or (frente.estado == "ok" and frente.cm is not None and frente.cm <= 7.0)
                )
                if perto_us:
                    encaixe_cm = (
                        5.0
                        if frente.estado == "muito perto"
                        else max(4.0, float(frente.cm) + 1.5)
                    )
                    self.avancar_reto(encaixe_cm, parar_frente_cm=3.0, prazo_s=1.5)
                    self._esperar_seguro(0.15)
                    self.controle.garra.posicionar("fechada")
                    return True

                passos_avanco += 1
                if cubo["dist_est_cm"] > 45.0:
                    self.avancar_reto(16.0, parar_frente_cm=3.5, prazo_s=2.4)
                elif cubo["dist_est_cm"] > 25.0:
                    self.avancar_reto(11.0, parar_frente_cm=3.5, prazo_s=1.8)
                else:
                    self.avancar_reto(9.0, parar_frente_cm=3.2, prazo_s=1.5)
                continue

            acabou_de_girar = False
            perdas_seguidas += 1

            # Oclusao pelo deck frontal so apos prova real de aproximacao.
            provado_aproximacao = (
                (passos_avanco >= 1 and quadros_vistos >= 3)
                or (quadros_vistos >= 4 and ultimo_cubo is not None and ultimo_cubo["y2_rel"] >= 0.68)
            )
            perto_antes = (
                provado_aproximacao
                and ultimo_cubo is not None
                and (time.monotonic() - ultimo_cubo_t) <= 1.2
                and abs(ultimo_cubo["erro_h"]) <= 0.20
                and (
                    ultimo_cubo["y2_rel"] >= 0.63
                    or ultimo_cubo["tam_rel"] >= 0.18
                    or (ultimo_frente_cm is not None and ultimo_frente_cm <= 16.0)
                )
            )
            if perto_antes:
                reapareceu = False
                for _ in range(2):
                    t_oc = time.monotonic()
                    self._esperar_seguro(0.12)
                    if selecionar_cubo(
                        self.ler_visao(apos_mono=t_oc, espera_s=0.25),
                        incluir_pistas=True,
                        conf_min=0.35,
                    ) is not None:
                        reapareceu = True
                        break
                if not reapareceu:
                    self._publicar("coletando")
                    frente_oc = self._ler_frente_suave()
                    frente_oc_cm = (
                        frente_oc.cm
                        if frente_oc is not None and frente_oc.estado == "ok"
                        else ultimo_frente_cm
                    )
                    if frente_oc is not None and frente_oc.estado == "muito perto":
                        avanco_final = 5.0
                    elif frente_oc_cm is not None and frente_oc_cm <= 26.0:
                        avanco_final = max(6.0, float(frente_oc_cm) + 2.0)
                    else:
                        avanco_final = 20.0
                    self.avancar_reto(avanco_final, parar_frente_cm=3.0, prazo_s=2.5)
                    self._esperar_seguro(0.15)
                    self.controle.garra.posicionar("fechada")
                    return True
                continue

            if perdas_seguidas <= 3:
                continue

            if passos_avanco >= 1 and quadros_vistos >= 3 and tentativas_busca < 1 and ultimo_cubo is not None:
                tentativas_busca += 1
                direcao_busca = 18.0 if ultimo_cubo["erro_h"] < 0 else -18.0
                acabou_de_girar = True
                self.girar_para((self.ler_pose()[2] + direcao_busca) % 360, tolerancia=4.5, prazo_s=2.0)
                continue

            if ultimo_cubo is not None:
                self._registrar_falso_positivo(ultimo_cubo, ultimo_frente_cm)
            return False

        return False

    def _podar_atalhos(self, pontos):
        if len(pontos) <= 2:
            return pontos
        podados = [pontos[0]]
        idx = 0
        while idx < len(pontos) - 1:
            proximo = idx + 1
            for j in range(len(pontos) - 1, idx + 1, -1):
                if self.mapa.segmento_livre(pontos[idx], pontos[j], margem_cm=9.0):
                    proximo = j
                    break
            podados.append(pontos[proximo])
            idx = proximo
        return podados

    def _fase_retornar_e_soltar(self):
        self._publicar("return", cubo=None, atualizar_cubo=True)
        pose = self.ler_pose()
        origem = (0.0, 0.0)
        dist_direta = math.dist(pose[:2], origem)
        if dist_direta <= 22.0:
            waypoints = [origem]
        else:
            cel_atual = self.mapa.celula(pose)
            caminho = self.mapa.rota_bfs(cel_atual, (0, 0), permitir_desconhecidas=False)
            if caminho is None:
                caminho = self.mapa.rota_bfs(cel_atual, (0, 0), permitir_desconhecidas=True)
            if not caminho:
                waypoints = [origem]
            else:
                pontos = [pose[:2], *(self.mapa.centro(c) for c in caminho)]
                waypoints = self._podar_atalhos(pontos)[1:]
                if not waypoints:
                    waypoints = [origem]

        for destino in waypoints:
            self.controle.conferir_parada()
            pos_atual = self.ler_pose()[:2]
            alvo_dist = math.dist(pos_atual, destino)
            if alvo_dist <= 1.5:
                continue
            rumo = rumo_ate(pos_atual, destino)
            self.girar_para(rumo)
            self.avancar_reto(
                alvo_dist,
                parar_frente_cm=None,
                vigiar_cubo=False,
                rumo_fixo=rumo,
                prazo_s=max(3.5, alvo_dist / 5.0),
            )
            self.mapa.marcar_visitada(self.ler_pose())
            self._publicar()

        if self.referencia_origem is not None and self.max_dist_origem >= 55.0:
            self._refinar_chegada_origem()

        self._publicar("soltando")
        self.controle.ponte.parar()
        self.controle.garra.posicionar("aberta")
        self.recuar_curto(8.0, 0.35)
        self._publicar("done", cubo=(0, 0), atualizar_cubo=True)
        return "done"

    def _capturar_referencia_origem(self):
        pose = self.ler_pose()
        try:
            leituras = dict(self.controle.ultrassons.atual() or {})
        except Exception:
            return
        ref = {"rumo": pose[2], "frente_cm": None, "esquerda_cm": None}
        for lado in ("frente", "esquerda"):
            lei = leituras.get(lado)
            if lei is not None and lei.estado == "ok" and lei.cm is not None and 18.0 <= lei.cm <= 140.0:
                ref[f"{lado}_cm"] = float(lei.cm)
        if ref["frente_cm"] is not None or ref["esquerda_cm"] is not None:
            self.referencia_origem = ref

    def _refinar_chegada_origem(self):
        ref = self.referencia_origem
        if not ref:
            return
        rumo_0 = float(ref["rumo"])
        erro_lat = 0.0
        erro_lon = 0.0
        if ref["esquerda_cm"] is not None:
            self.girar_para(rumo_0, tolerancia=5.5, prazo_s=3.5)
            self._esperar_seguro(0.12)
            try:
                esq = (self.controle.ultrassons.atual() or {}).get("esquerda")
            except Exception:
                esq = None
            if esq is not None and esq.estado == "ok" and esq.cm is not None:
                diff = float(esq.cm) - ref["esquerda_cm"]
                if 3.5 <= abs(diff) <= 26.0:
                    erro_lat = diff
        if ref["frente_cm"] is not None:
            self.girar_para((rumo_0 - 90.0) % 360, tolerancia=5.5, prazo_s=3.5)
            self._esperar_seguro(0.12)
            try:
                esq_f = (self.controle.ultrassons.atual() or {}).get("esquerda")
            except Exception:
                esq_f = None
            if esq_f is not None and esq_f.estado == "ok" and esq_f.cm is not None:
                esperado = ref["frente_cm"] + 2.0
                diff = float(esq_f.cm) - esperado
                if 3.5 <= abs(diff) <= 26.0:
                    erro_lon = diff
        rad = math.radians(rumo_0)
        vx = erro_lon * math.cos(rad) - erro_lat * math.sin(rad)
        vy = erro_lon * math.sin(rad) + erro_lat * math.cos(rad)
        dist = math.hypot(vx, vy)
        if 3.5 <= dist <= 28.0:
            rumo_corr = rumo_ate((0.0, 0.0), (vx, vy))
            self.girar_para(rumo_corr, tolerancia=5.5, prazo_s=3.5)
            self.avancar_reto(
                min(28.0, dist),
                parar_frente_cm=None,
                vigiar_cubo=False,
                rumo_fixo=rumo_corr,
                prazo_s=2.5,
            )

    def executar(self):
        self.controle.conferir_parada()
        if self.controle.garra.posicao != "aberta":
            self.controle.garra.posicionar("aberta")
        self.mapa.marcar_visitada(self.ler_pose())
        self._atualizar_mapa_sensores()
        self._publicar("explorando", cubo=None, atualizar_cubo=True)

        cubo_ini = self._checar_visao_parado(
            tentativas=4, incluir_pistas=True, conf_min=CONF_PISTA_MIN
        )
        if cubo_ini is not None:
            confirmado = self._investigar_pista(cubo_ini)
            if confirmado is not None and self._fase_alinhar_e_coletar(confirmado):
                return self._fase_retornar_e_soltar()
            self._publicar("explorando", cubo=None, atualizar_cubo=True)

        self._capturar_referencia_origem()

        while time.monotonic() < self.prazo_missao:
            status, dado = self._fase_exploracao()
            if status == "fim":
                self._publicar(dado, cubo=None, atualizar_cubo=True)
                return dado
            capturou = self._fase_alinhar_e_coletar(dado)
            if capturou:
                return self._fase_retornar_e_soltar()
            self._publicar("explorando", cubo=None, atualizar_cubo=True)
        self._publicar("limite_exploracao", cubo=None, atualizar_cubo=True)
        return "limite_exploracao"
