"""Draw clipped Spine geometry into the Qt Quick render pass using QRhi."""

import ctypes as ct
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QTimer
from PySide6.QtGui import (
    QMatrix4x4, QRhiBuffer, QRhiCommandBuffer, QRhiGraphicsPipeline, QRhiSampler,
    QRhiScissor, QRhiShaderResourceBinding, QRhiShaderStage, QRhiTexture, QRhiVertexInputAttribute,
    QRhiVertexInputBinding, QRhiVertexInputLayout, QRhiViewport, QShader,
)
from PySide6.QtQuick import QQuickItem, QSGRenderNode
from shiboken6 import Shiboken, VoidPtr

from deskpet import ROOT


@lru_cache(maxsize=2)
def shader(name):
    path = ROOT / "assets" / "shaders" / f"pet_mesh.{name}.qsb"
    result = QShader.fromSerialized(QByteArray(path.read_bytes()))
    if not result.isValid():
        raise RuntimeError(f"Invalid Qt shader: {path.name}")
    return result


def created(resource):
    if not resource.create():
        name = type(resource).__name__
        discard(resource)
        raise RuntimeError(f"Unable to create {name}")
    return resource


def discard(resource):
    if resource is not None and Shiboken.isValid(resource):
        resource.destroy()
        Shiboken.delete(resource)


def update_buffer(updates, buffer, data, size):
    updates.updateDynamicBuffer(buffer, 0, size, VoidPtr(ct.addressof(data), size, False))


class MeshNode(QSGRenderNode):
    def __init__(self, item, failed):
        super().__init__()
        self.item = item
        self.failed = failed
        self.vertex_buffer = None
        self.index_buffer = None
        self.uniform = None
        self.atlas = None
        self.sampler = None
        self.bindings = None
        self.pipeline = None
        self.source = None
        self.target_key = None
        self.index_count = 0

    def rect(self):
        return QRectF(0, 0, self.item.width(), self.item.height())

    def flags(self):
        return self.RenderingFlag.BoundedRectRendering | self.RenderingFlag.NoExternalRendering

    def changedStates(self):
        return self.StateFlag.ViewportState | self.StateFlag.ScissorState

    def _dynamic_buffer(self, buffer, usage, size, rhi):
        if buffer is None or buffer.size() < size:
            discard(buffer)
            return created(rhi.newBuffer(QRhiBuffer.Type.Dynamic, usage, size))
        return buffer

    def _resources(self, mesh, rhi, updates):
        self.vertex_buffer = self._dynamic_buffer(self.vertex_buffer, QRhiBuffer.UsageFlag.VertexBuffer,
                                                 mesh.vertex_capacity * mesh.vertex_stride, rhi)
        self.index_buffer = self._dynamic_buffer(self.index_buffer, QRhiBuffer.UsageFlag.IndexBuffer,
                                                mesh.index_capacity * mesh.index_stride, rhi)
        if self.source is not mesh:
            discard(self.pipeline)
            discard(self.bindings)
            discard(self.atlas)
            self.pipeline = self.bindings = self.atlas = None
            self.atlas = created(rhi.newTexture(QRhiTexture.Format.RGBA8, mesh.atlas.size()))
            updates.uploadTexture(self.atlas, mesh.atlas)
            if self.sampler is None:
                linear = QRhiSampler.Filter.Linear
                clamp = QRhiSampler.AddressMode.ClampToEdge
                self.sampler = created(rhi.newSampler(linear, linear, QRhiSampler.Filter.None_, clamp, clamp))
                self.uniform = created(rhi.newBuffer(QRhiBuffer.Type.Dynamic, QRhiBuffer.UsageFlag.UniformBuffer, 80))
            binding = QRhiShaderResourceBinding
            self.bindings = rhi.newShaderResourceBindings()
            self.bindings.setBindings([binding.uniformBuffer(0, binding.StageFlag.VertexStage, self.uniform),
                                       binding.sampledTexture(1, binding.StageFlag.FragmentStage, self.atlas, self.sampler)])
            created(self.bindings)
            self.source = mesh

    def _pipeline(self, rhi, target, stride):
        descriptor = target.renderPassDescriptor()
        key = (Shiboken.getCppPointer(descriptor)[0], target.sampleCount())
        if self.pipeline is not None and key == self.target_key:
            return
        discard(self.pipeline)
        self.pipeline = rhi.newGraphicsPipeline()
        cls = QRhiGraphicsPipeline
        blend = cls.TargetBlend()
        blend.enable = True
        blend.srcColor = blend.srcAlpha = cls.BlendFactor.One
        blend.dstColor = blend.dstAlpha = cls.BlendFactor.OneMinusSrcAlpha
        self.pipeline.setTargetBlends([blend])
        self.pipeline.setFlags(cls.Flag.UsesScissor)
        self.pipeline.setTopology(cls.Topology.Triangles)
        self.pipeline.setSampleCount(target.sampleCount())
        stage = QRhiShaderStage
        self.pipeline.setShaderStages([stage(stage.Type.Vertex, shader("vert")),
                                       stage(stage.Type.Fragment, shader("frag"))])
        layout = QRhiVertexInputLayout()
        layout.setBindings([QRhiVertexInputBinding(stride)])
        attr = QRhiVertexInputAttribute
        layout.setAttributes([attr(0, i, attr.Format.Float4, 16*i) for i in range(4)])
        self.pipeline.setVertexInputLayout(layout)
        self.pipeline.setShaderResourceBindings(self.bindings)
        self.pipeline.setRenderPassDescriptor(descriptor)
        created(self.pipeline)
        self.target_key = key

    def prepare(self):
        mesh = self.item.mesh
        self.index_count = 0
        if mesh is None or not mesh.counts[1]:
            return
        rhi = self.item.window().rhi()
        updates = rhi.nextResourceUpdateBatch()
        try:
            self._resources(mesh, rhi, updates)
            self._pipeline(rhi, self.renderTarget(), mesh.vertex_stride)
            matrix = self.projectionMatrix() * self.matrix() * QMatrix4x4(self.item.pose)
            uniform = (ct.c_float * 20)(*matrix.data(), self.inheritedOpacity())
            update_buffer(updates, self.uniform, uniform, ct.sizeof(uniform))
            update_buffer(updates, self.vertex_buffer, mesh.vertices, mesh.counts[0] * mesh.vertex_stride)
            update_buffer(updates, self.index_buffer, mesh.indices, mesh.counts[1] * mesh.index_stride)
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            updates.release()
            QTimer.singleShot(0, lambda reason=str(error): self.failed(reason))
            return
        self.commandBuffer().resourceUpdate(updates)
        self.index_count = mesh.counts[1]

    def render(self, state):
        if not self.index_count:
            return
        commands = self.commandBuffer()
        target = self.renderTarget().pixelSize()
        commands.setGraphicsPipeline(self.pipeline)
        commands.setViewport(QRhiViewport(0, 0, target.width(), target.height()))
        clip = state.scissorRect() if state.scissorEnabled() else None
        commands.setScissor(QRhiScissor(clip.x(), clip.y(), clip.width(), clip.height()) if clip is not None
                            else QRhiScissor(0, 0, target.width(), target.height()))
        commands.setShaderResources()
        commands.setVertexInput(0, [(self.vertex_buffer, 0)], self.index_buffer, 0,
                                QRhiCommandBuffer.IndexFormat.IndexUInt32)
        commands.drawIndexed(self.index_count)

    def releaseResources(self):
        for resource in (self.pipeline, self.bindings, self.sampler, self.atlas,
                         self.uniform, self.index_buffer, self.vertex_buffer):
            discard(resource)
        self.pipeline = self.bindings = self.sampler = self.atlas = None
        self.uniform = self.index_buffer = self.vertex_buffer = None
        self.source = self.target_key = None
        self.index_count = 0


class MeshItem(QQuickItem):
    def __init__(self, parent, failed):
        super().__init__(parent)
        self.setFlag(QQuickItem.Flag.ItemHasContents)
        self.failed = failed
        self.mesh = None
        self.pose = None
        self._node = None

    def submit(self, mesh, pose):
        self.mesh, self.pose = mesh, pose
        self.update()

    def updatePaintNode(self, node, _data):
        if node is None:
            self.release_resources()
            node = MeshNode(self, self.failed)
        self._node = node
        return node

    def release_resources(self):
        if self._node is not None:
            self._node.releaseResources()
            self._node = None
