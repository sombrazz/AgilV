"""Cena ortográfica interativa. A extrusão é visual; a física continua planar."""
import math

import pygame

from robotics.models import sensor_pose
from visualization.theme import COLOR_LABELS


class Scene3D:
    def __init__(self):
        self.reset()

    def reset(self):
        self.yaw = math.radians(-48)
        self.elevation = math.radians(53)
        self.zoom = 1.0
        self.pan = pygame.Vector2()

    def orbit(self, dx, dy):
        self.yaw += dx * 0.008
        self.elevation = max(0.30, min(1.40, self.elevation + dy * 0.006))

    def zoom_by(self, steps):
        self.zoom = max(0.55, min(2.4, self.zoom * 1.12 ** steps))

    def focus(self, pose, size, rect):
        self.zoom = 2.2
        scale = min(rect.w,rect.h)*0.68/size*self.zoom
        x,y = pose.x-size/2,pose.y-size/2
        u = x*math.cos(self.yaw)-y*math.sin(self.yaw)
        v = (x*math.sin(self.yaw)+y*math.cos(self.yaw))*math.sin(self.elevation)
        self.pan = pygame.Vector2(-u*scale,v*scale-rect.h*0.10)

    def draw(self, renderer, rect, sensors):
        surface, engine, theme = renderer.surface, renderer.engine, renderer.theme
        world, size = engine.world, engine.world.size
        dark = theme.name == "dark"
        surface.fill(theme.arena, rect)
        scale = min(rect.w, rect.h) * 0.68 / size * self.zoom
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        se, ce = math.sin(self.elevation), math.cos(self.elevation)

        def camera(x, y, z=0):
            x, y = x - size / 2, y - size / 2
            u, v = x * c - y * s, x * s + y * c
            return u, v * se + z * ce, v * ce - z * se

        def project(x, y, z=0):
            u, v, _ = camera(x, y, z)
            return (round(rect.centerx + self.pan.x + u * scale),
                    round(rect.centery + rect.h * 0.10 + self.pan.y - v * scale))

        def poly(points, color, outline=None):
            pixels = [project(*p) for p in points]
            pygame.draw.polygon(surface, color, pixels)
            if outline:
                pygame.draw.polygon(surface, outline, pixels, 1)

        def footprint(x, y, width, height, theta=0, circle=False):
            points = ([(math.cos(i * math.tau / 32) * width / 2,
                        math.sin(i * math.tau / 32) * height / 2) for i in range(32)]
                      if circle else [(-width/2, -height/2), (width/2, -height/2),
                                      (width/2, height/2), (-width/2, height/2)])
            ct, st = math.cos(theta), math.sin(theta)
            return [(x + dx * ct - dy * st, y + dx * st + dy * ct) for dx, dy in points]

        faces, shadows, labels = [], [], []

        def face(points, gray, outline=True):
            depth = sum(camera(*p)[2] for p in points) / len(points)
            faces.append((depth, points, (gray, gray, gray), outline))

        def volume(vertices, z, height, gray, shadow=False):
            if shadow:
                offset = height * 0.38
                shadows.append([(x + offset, y - offset, 0.001) for x, y in vertices])
            for i, (x, y) in enumerate(vertices):
                nx, ny = vertices[(i+1) % len(vertices)]
                # Only outward-facing walls are visible to the orthographic camera.
                normal_x, normal_y = ny-y, x-nx
                view_x, view_y = -s*ce, -c*ce
                if normal_x * view_x + normal_y * view_y <= 0:
                    continue
                length = max(math.hypot(normal_x, normal_y), 1e-9)
                lighting = 0.70 + 0.22 * (normal_x*0.6 + normal_y*0.8) / length
                shade = max(20, min(245, round(gray * lighting)))
                face([(x,y,z), (nx,ny,z), (nx,ny,z+height), (x,y,z+height)], shade)
            face([(x,y,z+height) for x,y in vertices], gray)

        # Floating slab, soft projected shadows and fine floor grid.
        floor = [(0,0), (size,0), (size,size), (0,size)]
        volume(floor, -size*0.028, size*0.028, 49 if dark else 224)
        for _, points, color, outline in sorted(faces, key=lambda f:f[0], reverse=True):
            poly(points, color, theme.border if outline else None)
        faces.clear()
        floor_gray = 55 if dark else 239
        poly([(x,y,0) for x,y in floor], (floor_gray,)*3, theme.border)
        for i in range(21):
            v = size * i / 20
            color = (72,)*3 if dark else (220,)*3
            pygame.draw.aaline(surface, color, project(v,0), project(v,size))
            pygame.draw.aaline(surface, color, project(0,v), project(size,v))

        # The world's physical boundary is shown as a low perimeter lip.
        rim = size*0.012
        for x,y,width,height in [(-rim/2,size/2,rim,size),
                                 (size+rim/2,size/2,rim,size),
                                 (size/2,-rim/2,size+2*rim,rim),
                                 (size/2,size+rim/2,size+2*rim,rim)]:
            volume(footprint(x,y,width,height),0,size*0.035,120 if dark else 196)

        for obstacle in world.obstacles:
            circle = obstacle.kind == "circle"
            x = obstacle.x if circle else obstacle.x + obstacle.width/2
            y = obstacle.y if circle else obstacle.y + obstacle.height/2
            width = obstacle.radius*2 if circle else obstacle.width
            height = obstacle.radius*2 if circle else obstacle.height
            volume(footprint(x,y,width,height,circle=circle), 0, size*0.065,
                   165 if dark else 188, shadow=True)
        for obj in world.blocks:
            height = max(obj.width, obj.height) * 0.72
            volume(footprint(obj.x,obj.y,obj.width,obj.height,obj.theta,obj.shape=="circle"),
                   0, height, 235 if dark else 100, shadow=True)
            labels.append((project(obj.x,obj.y,height), COLOR_LABELS.get(obj.color,obj.color)))

        pose, cfg = engine.physics.pose, engine.config
        length, width = cfg.chassis_length, cfg.chassis_width

        def local(dx,dy):
            return (pose.x + dx*math.cos(pose.theta)-dy*math.sin(pose.theta),
                    pose.y + dx*math.sin(pose.theta)+dy*math.cos(pose.theta))

        def part(dx,dy,l,w,z,h,gray,shadow=False):
            x,y = local(dx,dy)
            volume(footprint(x,y,l,w,pose.theta),z,h,gray,shadow)

        # Two independent tracks, visible tread segments, deck, camera and bumper.
        for side in (-1,1):
            part(0,side*width*0.39,length,width*0.25,0,width*0.25,52,True)
            for i in range(9):
                part(length*(i/9-0.45),side*width*0.39,length*0.036,
                     width*0.26,width*0.25,width*0.015,112)
        part(0,0,length*0.84,width*0.60,width*0.18,width*0.35,225,True)
        part(-length*0.15,0,length*0.28,width*0.40,width*0.53,width*0.10,112)
        part(length*0.26,0,length*0.13,width*0.25,width*0.53,width*0.16,45)
        part(length*0.48,0,length*0.06,width*0.73,0,width*0.25,175)
        # Shadows are ground-only and precede all volumes.
        shadow_layer = pygame.Surface(rect.size, pygame.SRCALPHA)
        for points in shadows:
            pixels = [(x-rect.x,y-rect.y) for x,y in [project(*p) for p in points]]
            pygame.draw.polygon(shadow_layer, (0,0,0,65 if dark else 35), pixels)
        surface.blit(shadow_layer, rect.topleft)
        if len(engine.true_trail) > 1:
            pygame.draw.lines(surface, (170,)*3 if dark else (110,)*3, False,
                              [project(x,y,0.002) for x,y in engine.true_trail], 2)
        if sensors:
            overlay = pygame.Surface(rect.size, pygame.SRCALPHA)
            for sensor in engine.sensors:
                reading = sensor.latest
                if reading is None or reading.distance is None:
                    continue
                origin = sensor_pose(pose,sensor.spec)
                points = [project(origin.x,origin.y,0.003)]
                for i in range(13):
                    angle = origin.theta + sensor.spec.aperture*(i/12-0.5)
                    points.append(project(origin.x+reading.distance*math.cos(angle),
                                          origin.y+reading.distance*math.sin(angle),0.003))
                points = [(x-rect.x,y-rect.y) for x,y in points]
                pygame.draw.polygon(overlay,(255,255,255,25) if dark else (0,0,0,18),points)
                pygame.draw.lines(overlay,(180,180,180,130),True,points,1)
            surface.blit(overlay,rect.topleft)
        for _, points, color, outline in sorted(faces,key=lambda f:f[0],reverse=True):
            poly(points,color,(85,)*3 if outline else None)
        x,y = local(length*0.16,0)
        tip_x,tip_y = local(length*0.37,0)
        pygame.draw.line(surface,(45,)*3,project(x,y,width*0.54),
                         project(tip_x,tip_y,width*0.54),2)
        labels.append((project(pose.x,pose.y,width*0.8),"AGILV"))
        for (x,y),label in labels:
            renderer.label(rect,(x+10,y-24),label)
        # World axes remain tied to the scene while orbiting.
        origin = project(0,0,0.005)
        for endpoint,label in [((size*0.18,0,0.005),"X"),((0,size*0.18,0.005),"Y")]:
            end = project(*endpoint)
            pygame.draw.line(surface,theme.text,origin,end,2)
            renderer.label(rect,end,label)
