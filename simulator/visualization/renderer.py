"""Representação do simulador, sem decisões de navegação.

A verdade física aparece somente à esquerda. O painel direito usa apenas
mapa, objetos, trajetórias e planos disponíveis ao robô.
"""
import math

import pygame

from robotics.models import sensor_pose
from visualization.theme import DARK, COLOR_LABELS, SHAPE_LABELS
from visualization.scene3d import Scene3D

# Compatibilidade com importações existentes. O desenho usa self.theme.
BG, PANEL, TEXT, MUTED = DARK.background, DARK.panel, DARK.text, DARK.muted
TEAL = BLUE = ORANGE = DARK.map_ink
RED, UNKNOWN, FREE = DARK.occupied, DARK.unknown, DARK.free


class ArenaRenderer:
    def __init__(self, surface, engine):
        self.surface, self.engine = surface, engine
        self.theme = DARK
        self.left = pygame.Rect(28, 130, 480, 480)
        self.right = pygame.Rect(540, 130, 480, 480)
        self.preview_destination = None
        # point/metric permanecem conversões da vista superior.
        # A projeção opcional é apenas de inspeção do ambiente verdadeiro.
        self.isometric = False
        self.scene = Scene3D()
        self.label_font = pygame.font.SysFont("Segoe UI", 12)

    def bounds(self, rect):
        grid = self.engine.robot.grid
        if rect == self.right and grid.dynamic:
            return grid.origin_x, grid.origin_y, grid.size
        return 0, 0, self.engine.world.size

    def point(self, rect, x, y):
        ox, oy, size = self.bounds(rect)
        return (
            round(rect.x + (x - ox) / size * rect.w),
            round(rect.bottom - (y - oy) / size * rect.h),
        )

    def metric(self, rect, pixel):
        ox, oy, size = self.bounds(rect)
        return (
            ox + (pixel[0] - rect.x) / rect.w * size,
            oy + (rect.bottom - pixel[1]) / rect.h * size,
        )

    def label(self, rect, position, text):
        """Etiqueta monocromática com fundo próprio, inclusive sobre ocupação."""
        image = self.label_font.render(str(text), True, self.theme.text)
        box = image.get_rect(topleft=position).inflate(8, 4)
        box.clamp_ip(rect)
        pygame.draw.rect(self.surface, self.theme.panel, box)
        pygame.draw.rect(self.surface, self.theme.border, box, 1)
        self.surface.blit(image, (box.x + 4, box.y + 2))

    def block(self, rect, x, y, width, height, shape, color, theta=0):
        scale = rect.w / self.bounds(rect)[2]
        center = self.point(rect, x, y)
        if shape == "circle":
            radius = max(3, round(max(width, height) / 2 * scale))
            pygame.draw.circle(self.surface, color, center, radius)
            pygame.draw.circle(self.surface, self.theme.free, center, radius, 1)
        else:
            vertices = []
            for lx, ly in (
                (-width / 2, -height / 2), (width / 2, -height / 2),
                (width / 2, height / 2), (-width / 2, height / 2),
            ):
                vertices.append(self.point(
                    rect,
                    x + lx * math.cos(theta) - ly * math.sin(theta),
                    y + lx * math.sin(theta) + ly * math.cos(theta),
                ))
            pygame.draw.polygon(self.surface, color, vertices)
            pygame.draw.polygon(self.surface, self.theme.free, vertices, 1)

    def trail(self, rect, points, color, dashed=False):
        pixels = [self.point(rect, *point) for point in points]
        if len(pixels) < 2:
            return
        # Halo mantém a trajetória legível em células claras e escuras.
        pygame.draw.lines(self.surface, self.theme.free, False, pixels, 4)
        for start, end in zip(pixels, pixels[1:]):
            if not dashed:
                pygame.draw.line(self.surface, color, start, end, 2)
                continue
            delta = pygame.Vector2(end) - start
            length = delta.length()
            if length == 0:
                continue
            direction = delta / length
            for offset in range(0, math.ceil(length), 12):
                a = pygame.Vector2(start) + direction * offset
                b = pygame.Vector2(start) + direction * min(offset + 6, length)
                pygame.draw.line(self.surface, color, a, b, 2)

    def robot(self, rect, pose, color):
        cfg = self.engine.config
        self.block(
            rect, pose.x, pose.y, cfg.chassis_length, cfg.chassis_width,
            "rectangle", color, pose.theta,
        )
        center = self.point(rect, pose.x, pose.y)
        tip = self.point(
            rect, pose.x + 0.075 * math.cos(pose.theta),
            pose.y + 0.075 * math.sin(pose.theta),
        )
        pygame.draw.line(self.surface, self.theme.free, center, tip, 4)
        pygame.draw.line(self.surface, self.theme.map_ink, center, tip, 2)
        self.label(rect, (center[0] + 9, center[1] + 9), "AGV")

    def draw_objects(self, rect, objects, estimated=False):
        for obj in objects:
            x, y = obj.estimated_position if estimated else (obj.x, obj.y)
            width, height = obj.dimensions if estimated else (obj.width, obj.height)
            self.block(
                rect, x, y, width, height, obj.shape, self.theme.occupied,
                0 if estimated else obj.theta,
            )
            position = self.point(rect, x, y)
            self.label(
                rect, (position[0] + 6, position[1] - 22),
                f"{COLOR_LABELS.get(obj.color, obj.color)} · "
                f"{SHAPE_LABELS.get(obj.shape, obj.shape)}",
            )

    def draw(self, sensors=True, planning=True):
        world, robot, theme = self.engine.world, self.engine.robot, self.theme
        previous_clip = self.surface.get_clip()
        try:
            for rect in (self.left, self.right):
                self.surface.set_clip(previous_clip.clip(rect))
                known = rect == self.right
                if not known and self.isometric:
                    self.draw_isometric(rect, sensors)
                    continue
                pygame.draw.rect(
                    self.surface, theme.unknown if known else theme.free, rect
                )
                if known:
                    classes = robot.grid.classify()
                    scale_x, scale_y = rect.w / robot.grid.n, rect.h / robot.grid.n
                    for row in range(robot.grid.n):
                        for col in range(robot.grid.n):
                            value = classes[row, col]
                            color = (
                                theme.free if value == -1 else
                                theme.occupied if value == 1 else theme.unknown
                            )
                            pygame.draw.rect(self.surface, color, (
                                rect.x + col * scale_x,
                                rect.bottom - (row + 1) * scale_y,
                                math.ceil(scale_x), math.ceil(scale_y),
                            ))
                else:
                    for obstacle in world.obstacles:
                        if obstacle.kind == "circle":
                            pygame.draw.circle(
                                self.surface, theme.occupied,
                                self.point(rect, obstacle.x, obstacle.y),
                                max(1, round(obstacle.radius / world.size * rect.w)),
                            )
                        else:
                            x, y = self.point(
                                rect, obstacle.x, obstacle.y + obstacle.height
                            )
                            pygame.draw.rect(self.surface, theme.occupied, (
                                x, y, obstacle.width / world.size * rect.w,
                                obstacle.height / world.size * rect.h,
                            ))
                ox, oy, size = self.bounds(rect)
                for i in range(6):
                    x = rect.x + rect.w * i / 5
                    y = rect.y + rect.h * i / 5
                    pygame.draw.line(
                        self.surface, theme.grid, (x, rect.top), (x, rect.bottom)
                    )
                    pygame.draw.line(
                        self.surface, theme.grid, (rect.left, y), (rect.right, y)
                    )
                if known:
                    self.trail(rect, self.engine.estimated_trail, theme.map_ink)
                    if planning:
                        self.draw_planning(rect)
                    self.draw_objects(
                        rect, robot.objects.objects.values(), estimated=True
                    )
                    self.robot(rect, robot.odometry.pose, theme.map_ink)
                else:
                    if sensors:
                        self.draw_sensors(rect)
                    self.trail(rect, self.engine.true_trail, theme.map_ink)
                    self.draw_objects(rect, world.blocks)
                    self.robot(rect, self.engine.physics.pose, theme.map_ink)
                self.label(
                    rect, (rect.x + 5, rect.y + 5),
                    f"X [{ox:.2f}, {ox + size:.2f}] m · "
                    f"Y [{oy:.2f}, {oy + size:.2f}] m",
                )
                self.label(
                    rect, (rect.x + 5, rect.bottom - 24),
                    "Trajetória contínua · Plano - - · Destino: alvo"
                    if known else "Referencial global · X → · Y ↑",
                )
        finally:
            self.surface.set_clip(previous_clip)
        for rect in (self.left, self.right):
            pygame.draw.rect(self.surface, theme.border, rect, 2)

    def draw_isometric(self, rect, sensors=True):
        self.scene.draw(self, rect, sensors)

    def draw_sensors(self, rect):
        overlay = pygame.Surface(rect.size, pygame.SRCALPHA)
        for sensor in self.engine.sensors:
            origin = sensor_pose(self.engine.physics.pose, sensor.spec)
            length = (
                sensor.latest.distance
                if sensor.latest and sensor.latest.distance is not None
                else sensor.spec.maximum
            )
            coordinates = [
                self.point(rect, origin.x, origin.y),
                *[
                    self.point(
                        rect,
                        origin.x + length * math.cos(origin.theta + angle),
                        origin.y + length * math.sin(origin.theta + angle),
                    )
                    for angle in (-sensor.spec.aperture / 2, sensor.spec.aperture / 2)
                ],
            ]
            local = [(x - rect.x, y - rect.y) for x, y in coordinates]
            pygame.draw.polygon(overlay, (*self.theme.map_ink, 24), local)
            pygame.draw.lines(overlay, (*self.theme.map_ink, 110), True, local, 1)
        self.surface.blit(overlay, rect.topleft)

    def draw_planning(self, rect):
        robot, theme = self.engine.robot, self.theme
        for group in robot.controller.explorer.groups:
            for cell in group:
                point = self.point(rect, *robot.grid.center(cell))
                pygame.draw.circle(self.surface, theme.free, point, 4)
                pygame.draw.circle(self.surface, theme.map_ink, point, 3, 1)
        self.trail(rect, robot.controller.motion.path, theme.map_ink, dashed=True)
        if robot.controller.goal:
            pygame.draw.circle(
                self.surface, theme.map_ink,
                self.point(rect, *robot.grid.center(robot.controller.goal)), 8, 2,
            )
        mission = robot.mission
        if mission.active:
            self.trail(rect, mission.motion.path, theme.map_ink, dashed=True)
            for action in mission.actions[mission.action_index:]:
                self.trail(rect, (action.start, action.end), theme.map_ink, dashed=True)
            if mission.action_index < len(mission.actions):
                pygame.draw.circle(
                    self.surface, theme.map_ink,
                    self.point(rect, *mission.actions[mission.action_index].support),
                    6, 2,
                )
        destination = (
            mission.request.destination if mission.request
            else self.preview_destination
        )
        if destination is not None:
            point = self.point(rect, *destination)
            if rect.collidepoint(point):
                pygame.draw.circle(self.surface, theme.free, point, 11, 3)
                pygame.draw.circle(self.surface, theme.map_ink, point, 9, 2)
                pygame.draw.circle(self.surface, theme.map_ink, point, 3)
