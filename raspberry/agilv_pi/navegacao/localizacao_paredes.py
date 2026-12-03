"""Localiza o chassi com ecos das paredes e rumo medido pelo giroscópio."""

import math

from ..controle import Bloqueado, verificar
from .odometria import erro_angular
from .tabuleiro import TAMANHO_CM, rumo_cardinal


TOLERANCIA_PAREDES_CM = 2.0
LIMITE_CORRECAO_CM = 7.0
LIMITE_RUMO_GRAUS = 7.0


class LocalizadorParedes:
    def __init__(self, sensores_cm):
        self.sensores_cm = sensores_cm

    def medir(self, pose, rumo, leituras, agora, *, depois=None):
        posicao = self.estimar(rumo, leituras, agora, angulo=pose[2], depois=depois)
        if math.dist(posicao, pose[:2]) > LIMITE_CORRECAO_CM:
            raise Bloqueado("Os ecos não confirmam a posição do AGV no tabuleiro.")
        return posicao

    def estimar(self, rumo, leituras, agora, *, angulo=None, depois=None):
        angulo = rumo if angulo is None else angulo
        desvio = erro_angular(rumo, angulo)
        if rumo != rumo_cardinal(rumo) or abs(desvio) > LIMITE_RUMO_GRAUS:
            raise Bloqueado("Alinhe o chassi com uma parede para localizar o AGV.")

        eixo = 0 if rumo in (0, 180) else 1
        transversal = 1 - eixo
        frente = 1 if rumo in (0, 90) else -1
        esquerda = 1 if rumo in (0, 270) else -1
        ang = math.radians(angulo)
        cos, sen = math.cos(ang), math.sin(ang)
        projecao = math.cos(math.radians(desvio))

        def medir_eco(lado, indice, sinal):
            leitura = leituras.get(lado)
            verificar(leitura, lado, 2, agora, exigir_distancia=True)
            if depois is not None and leitura.instante <= depois:
                raise Bloqueado(f"{lado}: aguardando eco após alinhar o chassi.")
            x, y = self.sensores_cm[lado]
            offset = (x * cos - y * sen, x * sen + y * cos)
            parede = TAMANHO_CM if sinal == 1 else 0
            return parede - sinal * leitura.cm * projecao - offset[indice]

        p_esquerda = medir_eco("esquerda", transversal, esquerda)
        p_direita = medir_eco("direita", transversal, -esquerda)
        if abs(p_esquerda - p_direita) > 2 * TOLERANCIA_PAREDES_CM:
            largura = TAMANHO_CM - esquerda * (p_esquerda - p_direita)
            raise Bloqueado(
                f"Os ecos laterais indicam {largura:.1f} cm entre as paredes. "
                f"A arena está configurada para {TAMANHO_CM:g} cm. "
                "Alinhe o AGV com as paredes e confira se os sensores laterais estão livres."
            )
        lateral = (p_esquerda + p_direita) / 2
        frontal = medir_eco("frente", eixo, frente)

        posicao = [0.0, 0.0]
        posicao[eixo], posicao[transversal] = frontal, lateral
        if not all(0 < coord < TAMANHO_CM for coord in posicao):
            raise Bloqueado("Os ecos colocam o AGV fora da arena.")
        return tuple(posicao)
