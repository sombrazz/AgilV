"""Origin bottom-left, +X right, +Y up, theta CCW from +X.

Grid coordinates are (column, row); arrays are indexed [row, column].
The board uses A-E along X and 1-5 along Y. Conversions return cell centers.
"""
import math


def world_to_grid(x: float, y: float, resolution=0.05, size=1.5) -> tuple[int, int]:
    if resolution <= 0 or not (0 <= x < size and 0 <= y < size):
        raise ValueError("Position outside the half-open arena [0, size)")
    return math.floor(x / resolution), math.floor(y / resolution)


def grid_to_world(col: int, row: int, resolution=0.05, size=1.5) -> tuple[float, float]:
    n = round(size / resolution)
    if not (isinstance(col, int) and isinstance(row, int) and 0 <= col < n and 0 <= row < n):
        raise ValueError("Invalid grid cell")
    return (col + 0.5) * resolution, (row + 0.5) * resolution


def chess_to_world(address: str) -> tuple[float, float]:
    address = address.strip().upper()
    if len(address) != 2 or address[0] not in "ABCDE" or address[1] not in "12345":
        raise ValueError("Board address must be A1 through E5")
    return grid_to_world(ord(address[0]) - ord("A"), int(address[1]) - 1, 0.3)


def world_to_chess(x: float, y: float) -> str:
    col, row = world_to_grid(x, y, 0.3)
    return f"{chr(ord('A') + col)}{row + 1}"
