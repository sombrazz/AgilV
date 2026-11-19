"""Tokens monocromáticos da interface. Não altera classes semânticas do motor."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Theme:
    name: str
    label: str
    background: tuple[int, int, int]
    panel: tuple[int, int, int]
    control: tuple[int, int, int]
    hover: tuple[int, int, int]
    text: tuple[int, int, int]
    muted: tuple[int, int, int]
    border: tuple[int, int, int]
    accent: tuple[int, int, int]
    on_accent: tuple[int, int, int]
    arena: tuple[int, int, int]
    unknown: tuple[int, int, int]
    free: tuple[int, int, int]
    occupied: tuple[int, int, int]
    grid: tuple[int, int, int]
    map_ink: tuple[int, int, int]


DARK = Theme(
    name="dark",
    label="Escuro",
    background=(13, 13, 13),
    panel=(21, 21, 21),
    control=(31, 31, 31),
    hover=(46, 46, 46),
    text=(245, 245, 245),
    muted=(164, 164, 164),
    border=(55, 55, 55),
    accent=(245, 245, 245),
    on_accent=(15, 15, 15),
    arena=(27, 27, 27),
    unknown=(70, 70, 70),
    free=(200, 200, 200),
    occupied=(38, 38, 38),
    grid=(95, 95, 95),
    map_ink=(8, 8, 8),
)

LIGHT = Theme(
    name="light",
    label="Claro",
    background=(243, 243, 243),
    panel=(255, 255, 255),
    control=(245, 245, 245),
    hover=(232, 232, 232),
    text=(20, 20, 20),
    muted=(99, 99, 99),
    border=(217, 217, 217),
    accent=(20, 20, 20),
    on_accent=(255, 255, 255),
    arena=(250, 250, 250),
    unknown=(160, 160, 160),
    free=(250, 250, 250),
    occupied=(40, 40, 40),
    grid=(190, 190, 190),
    map_ink=(12, 12, 12),
)

THEMES = {"dark": DARK, "light": LIGHT}

# As chaves continuam sendo as classes originais da percepção.
# A interface apresenta os nomes sem modificar os dados da missão.
COLOR_LABELS = {
    "blue": "Azul",
    "red": "Vermelho",
    "green": "Verde",
    "yellow": "Amarelo",
}

SHAPE_LABELS = {
    "square": "Quadrado",
    "rectangle": "Retângulo",
    "circle": "Círculo",
}
