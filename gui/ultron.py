"""Lightweight GPU-rendered Ultron character for the HUD."""
from __future__ import annotations

import json
import math
import struct
import time
from pathlib import Path

import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter

from core.qt.QtGui import QImage, QOffscreenSurface, QOpenGLContext
from core.qt.QtOpenGL import (
    QOpenGLBuffer,
    QOpenGLFramebufferObject,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLVersionFunctionsFactory,
    QOpenGLVersionProfile,
)


_PATH = Path(__file__).resolve().parent.parent / "models" / "ultron_mua3.glb"
_VS = """
attribute vec3 pos;
attribute vec3 normal;
uniform float mouth;
uniform float turn;
uniform float pitch;
varying vec3 v_normal;
void main() {
    vec3 p = pos;
    float jaw = clamp((-0.08 - p.y) / 0.42, 0.0, 1.0);
    p.y -= jaw * mouth * 0.11;
    p.z += jaw * mouth * 0.10;
    float c = cos(turn);
    float s = sin(turn);
    p.xz = mat2(c, -s, s, c) * p.xz;
    float cp = cos(pitch);
    float sp = sin(pitch);
    p.yz = mat2(cp, -sp, sp, cp) * p.yz;
    v_normal = normal;
    gl_Position = vec4(p.x * 1.02, p.y * 1.02, p.z * 0.12, 1.0);
}
"""
_FS = """
uniform vec3 accent;
uniform float mouth;
varying vec3 v_normal;
void main() {
    vec3 n = normalize(v_normal);
    vec3 light = normalize(vec3(-0.45, 0.65, 0.60));
    float diffuse = max(dot(n, light), 0.0);
    float rim = pow(1.0 - max(n.z, 0.0), 2.0);
    vec3 base = mix(vec3(0.22, 0.24, 0.27), accent, 0.68);
    vec3 color = base * (0.42 + 0.58 * diffuse) + accent * rim * (0.22 + mouth * 0.28);
    gl_FragColor = vec4(color, 0.92);
}
"""


def _component(component_type: int) -> tuple[int, str]:
    return {
        5120: (1, "b"), 5121: (1, "B"), 5122: (2, "h"),
        5123: (2, "H"), 5125: (4, "I"), 5126: (4, "f"),
    }[component_type]


def _dimension(type_name: str) -> int:
    return {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[type_name]


class UltronGpu:
    def __init__(self) -> None:
        self.context = QOpenGLContext()
        if not self.context.create():
            raise RuntimeError("Ultron: no OpenGL context")
        self.surface = QOffscreenSurface()
        self.surface.setFormat(self.context.format())
        self.surface.create()
        if not self.surface.isValid() or not self.context.makeCurrent(self.surface):
            raise RuntimeError("Ultron: no offscreen surface")

        self.fbo = None
        self.buffer = None
        self.count = 0
        self.program = None
        self.image = None
        self.last_render = 0.0
        self.last_key = None
        try:
            profile = QOpenGLVersionProfile()
            profile.setVersion(2, 0)
            self.functions = QOpenGLVersionFunctionsFactory.get(profile, self.context)
            if self.functions is None or not self.functions.initializeOpenGLFunctions():
                raise RuntimeError("Ultron: OpenGL 2.0 unavailable")

            self.program = QOpenGLShaderProgram()
            ok = (
                self.program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, _VS)
                and self.program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, _FS)
            )
            if not ok:
                raise RuntimeError("Ultron shader: " + self.program.log()[:300])
            self.program.bindAttributeLocation("pos", 0)
            self.program.bindAttributeLocation("normal", 1)
            if not self.program.link():
                raise RuntimeError("Ultron shader: " + self.program.log()[:300])

            vertices = self._load_vertices()
            if vertices is None:
                raise RuntimeError("Ultron: GLB mesh unavailable")
            self.buffer = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
            if not self.buffer.create():
                raise RuntimeError("Ultron: vertex buffer unavailable")
            raw = np.ascontiguousarray(vertices, dtype=np.float32).tobytes()
            self.buffer.bind()
            self.buffer.allocate(raw, len(raw))
            self.buffer.release()
            self.count = len(vertices)
        finally:
            self.context.doneCurrent()

    def _read_accessor(self, gltf: dict, blob: bytes, index: int) -> np.ndarray:
        accessor = gltf["accessors"][index]
        view = gltf["bufferViews"][accessor["bufferView"]]
        size, fmt = _component(accessor["componentType"])
        count = _dimension(accessor["type"])
        offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        stride = view.get("byteStride", size * count)
        dtype = {
            "b": np.int8, "B": np.uint8, "h": np.int16,
            "H": np.uint16, "I": np.uint32, "f": np.float32,
        }[fmt]
        raw = np.frombuffer(blob, dtype=dtype)
        out = np.empty((accessor["count"], count), dtype=np.float32)
        for i in range(accessor["count"]):
            pos = (offset + i * stride) // size
            out[i] = raw[pos:pos + count]
        return out

    def _load_vertices(self) -> np.ndarray | None:
        if not _PATH.exists():
            return None
        raw = _PATH.read_bytes()
        magic, version, length = struct.unpack_from("<4sII", raw, 0)
        if magic != b"glTF" or version != 2:
            return None
        json_length, json_type = struct.unpack_from("<II", raw, 12)
        gltf = json.loads(raw[20:20 + json_length].decode("utf-8").strip("\0 "))
        bin_offset = 20 + json_length
        bin_length, bin_type = struct.unpack_from("<II", raw, bin_offset)
        blob = raw[bin_offset + 8:bin_offset + 8 + bin_length]

        triangles = []
        normals_all = []
        for mesh in gltf.get("meshes", []):
            for primitive in mesh.get("primitives", []):
                if primitive.get("mode", 4) != 4 or "POSITION" not in primitive["attributes"]:
                    continue
                positions = self._read_accessor(gltf, blob, primitive["attributes"]["POSITION"])
                if "NORMAL" in primitive["attributes"]:
                    normals = self._read_accessor(gltf, blob, primitive["attributes"]["NORMAL"])
                else:
                    normals = np.tile([0.0, 0.0, 1.0], (len(positions), 1)).astype(np.float32)
                if "indices" in primitive:
                    indices = self._read_accessor(gltf, blob, primitive["indices"])[:, 0].astype(np.uint32)
                else:
                    indices = np.arange(len(positions), dtype=np.uint32)
                for i in range(0, len(indices) - 2, 3):
                    a, b, c = indices[i:i + 3]
                    triangles.append(positions[[a, b, c]])
                    normals_all.append(normals[[a, b, c]])

        if not triangles:
            return None
        mesh_positions = np.vstack(triangles)
        mesh_normals = np.vstack(normals_all)
        low = mesh_positions.reshape(-1, 3).min(axis=0)
        high = mesh_positions.reshape(-1, 3).max(axis=0)
        centre = (low + high) * 0.5
        scale = 2.0 / max(high - low)
        positions = (mesh_positions - centre) * scale
        keep = positions[:, 1] > -0.12
        positions = positions[keep]
        normals = mesh_normals[keep]
        if len(positions) > 12000:
            step = max(1, len(positions) // 12000)
            positions = positions[::step]
            normals = normals[::step]
        return np.ascontiguousarray(
            np.hstack([positions, normals]),
            dtype=np.float32,
        )

    def render(self, size: int, mouth: float, turn: float, pitch: float,
               accent: QColor) -> QImage:
        if not self.context.makeCurrent(self.surface):
            raise RuntimeError("Ultron: context lost")
        try:
            key = (size, round(mouth, 2), round(turn, 2), round(pitch, 2), accent.name())
            now = time.monotonic()
            if self.image is not None and key == self.last_key and now - self.last_render < 0.10:
                return self.image
            if self.fbo is None or self.fbo.width() != size or self.fbo.height() != size:
                self.fbo = QOpenGLFramebufferObject(size, size)
            f = self.functions
            self.fbo.bind()
            f.glViewport(0, 0, size, size)
            f.glDisable(0x0B44)
            f.glEnable(0x0BE2)
            f.glBlendFunc(0x0302, 0x0303)
            f.glClearColor(0.0, 0.0, 0.0, 0.0)
            f.glClear(0x4000)

            self.program.bind()
            self.program.setUniformValue("mouth", float(mouth))
            self.program.setUniformValue("turn", float(turn))
            self.program.setUniformValue("pitch", float(pitch))
            self.program.setUniformValue("accent", float(accent.redF()), float(accent.greenF()), float(accent.blueF()))
            self.buffer.bind()
            stride = 6 * 4
            self.program.enableAttributeArray(0)
            self.program.setAttributeBuffer(0, 0x1406, 0, 3, stride)
            self.program.enableAttributeArray(1)
            self.program.setAttributeBuffer(1, 0x1406, 12, 3, stride)
            f.glDrawArrays(0x0004, 0, self.count)
            self.program.disableAttributeArray(0)
            self.program.disableAttributeArray(1)
            self.buffer.release()
            self.program.release()
            f.glDisable(0x0BE2)
            self.fbo.release()
            self.image = self.fbo.toImage()
            self.last_key = key
            self.last_render = now
            return self.image
        finally:
            self.context.doneCurrent()


_GPU = None
_GPU_FAILED = False
_MOUTH = 0.0
_LAST_T = time.monotonic()


def paint(p: QPainter, cx: float, cy: float, r: float, t: float,
          energy: float, accent: QColor, yaw: float = 0.0,
          pitch: float = 0.0) -> None:
    global _GPU, _GPU_FAILED, _MOUTH, _LAST_T
    try:
        if _GPU is None and not _GPU_FAILED:
            _GPU = UltronGpu()
        if _GPU is None:
            raise RuntimeError("Ultron GPU unavailable")
        now = time.monotonic()
        dt = min(0.10, now - _LAST_T)
        _LAST_T = now
        target = min(1.0, max(0.0, energy * 1.7)) if energy > 0 else 0.0
        speed = 18.0 if target > _MOUTH else 6.0
        _MOUTH += (target - _MOUTH) * min(1.0, dt * speed)
        mouth = _MOUTH * (0.55 + 0.45 * (0.5 + 0.5 * math.sin(t * 8.7)))
        size = max(256, min(384, int(r * 1.5)))
        image = _GPU.render(size, mouth, yaw, pitch, accent)
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(
            int(cx - r), int(cy - r),
            image.scaled(
                int(r * 2), int(r * 2),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ),
        )
        p.restore()
    except Exception:
        _GPU_FAILED = True
        p.save()
        p.translate(cx, cy)
        p.rotate(math.degrees(yaw))
        p.translate(-cx, -cy)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent.darker(180))
        p.drawEllipse(int(cx - r * 0.48), int(cy - r * 0.62),
                      int(r * 0.96), int(r * 1.24))
        p.setBrush(accent)
        p.drawEllipse(int(cx - r * 0.19), int(cy - r * 0.52),
                      int(r * 0.38), int(r * 0.18))
        mouth_h = int(r * (0.03 + 0.09 * _MOUTH))
        p.setBrush(QColor(8, 12, 18))
        p.drawEllipse(int(cx - r * 0.18), int(cy + r * 0.02),
                      int(r * 0.36), mouth_h)
        p.restore()
