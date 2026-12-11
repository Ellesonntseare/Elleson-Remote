"""Validated shared drawing state and platform-independent overlay rasterizer."""
import math
import re
import threading
import time

class InkStore:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.viewers = {}

    def update(self, owner, packet):
        if not isinstance(packet, dict):
            raise ValueError('Invalid drawing packet')
        sequence, raw = packet.get('seq'), packet.get('strokes')
        if type(sequence) is not int or not 0 <= sequence <= 2**53 or not isinstance(raw, list) or len(raw) > 60:
            raise ValueError('Invalid drawing packet')
        retain = packet.get('retain') is True
        clear = packet.get('clear') is True
        now, total, strokes = self.clock(), 0, []
        for stroke in raw:
            if not isinstance(stroke, dict):
                raise ValueError('Invalid stroke')
            color, delay, age = stroke.get('color'), stroke.get('delay'), stroke.get('age')
            points = stroke.get('points')
            if not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
                raise ValueError('Invalid ink color')
            if type(delay) is not int or delay not in (1000, 2000, 4000):
                raise ValueError('Invalid fade delay')
            if age is not None and (type(age) not in (int, float) or not math.isfinite(age) or not 0 <= age <= 10000):
                raise ValueError('Invalid stroke age')
            if not isinstance(points, list) or not 1 <= len(points) <= 2000:
                raise ValueError('Invalid stroke points')
            total += len(points)
            if total > 12000:
                raise ValueError('Too many stroke points')
            normalized = []
            for point in points:
                if not isinstance(point, list) or len(point) != 2 or any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in point):
                    raise ValueError('Invalid point coordinates')
                normalized.append(tuple(point))
            stroke_id = stroke.get('id')
            if retain and (type(stroke_id) is not int or not 0 <= stroke_id <= 2**53):
                raise ValueError('Invalid stroke ID')
            strokes.append({'id': stroke_id, 'points': normalized, 'color': color, 'delay': delay / 1000,
                            'ended': None if age is None else now - age / 1000})
        with self.lock:
            previous = self.viewers.get(owner)
            if previous and sequence <= previous['seq']:
                return False
            if owner not in self.viewers and len(self.viewers) >= 60:
                raise ValueError('Too many drawing viewers. Try again in a minute.')
            if retain and not clear:
                existing = {s['id']: s for s in previous['strokes']} if previous else {}
                received = set()
                for stroke in strokes:
                    ident = stroke['id']
                    if ident in received:
                        raise ValueError('Duplicate stroke ID')
                    received.add(ident)
                    old = existing.get(ident)
                    # Fade from first host receipt, not the phone's clock. Later
                    # updates must never restart a completed stroke's lifetime.
                    if old and old['ended'] is not None:
                        stroke['ended'] = old['ended']
                    elif stroke['ended'] is not None:
                        stroke['ended'] = now
                for ident, old in existing.items():
                    if ident not in received:
                        kept = dict(old)
                        if kept['ended'] is None:
                            kept['ended'] = now
                        if now - kept['ended'] < kept['delay'] + .6:
                            strokes.append(kept)
                strokes = strokes[:60]
            if clear:
                strokes = []
            self.viewers[owner] = {'seq': sequence, 'seen': now, 'strokes': strokes}
        return True

    def remove(self, owner):
        with self.lock:
            self.viewers.pop(owner, None)

    def remove_session(self, session):
        with self.lock:
            for owner in list(self.viewers):
                if owner.startswith(session + ":"):
                    del self.viewers[owner]

    def snapshot(self):
        now, result = self.clock(), []
        with self.lock:
            for owner, viewer in list(self.viewers.items()):
                if now - viewer['seen'] > 1:
                    for stroke in viewer['strokes']:
                        if stroke['ended'] is None:
                            stroke['ended'] = viewer['seen'] + 1
                viewer['strokes'] = [s for s in viewer['strokes'] if s['ended'] is None or now - s['ended'] < s['delay'] + .6]
                result.extend(dict(s) for s in viewer['strokes'])
                # Preserve recent sequence counters so delayed packets cannot resurrect cleared ink.
                if now - viewer['seen'] > 60:
                    del self.viewers[owner]
        return result


def render_ink(size, strokes, now, width=4):
    from PIL import Image, ImageColor, ImageDraw
    image = Image.new('RGBA', size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    w, h = size
    for stroke in strokes:
        alpha = 1 if stroke['ended'] is None else max(0, 1 - max(0, now-stroke['ended']-stroke['delay']) / .6)
        color = (*ImageColor.getrgb(stroke['color']), round(255 * alpha))
        points = [(round(x*(w-1)), round(y*(h-1))) for x, y in stroke['points']]
        if len(points) > 1:
            draw.line(points, fill=color, width=width, joint='curve')
        radius = width / 2
        for x, y in (points if len(points) == 1 else (points[0], points[-1])):
            draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=color)
    return image
