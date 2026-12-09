#version 440

layout(location = 0) in vec4 positionUV;
layout(location = 1) in vec4 vertexTint;
layout(location = 2) in vec4 vertexTile;
layout(location = 3) in vec4 vertexEffect;

layout(location = 0) out vec2 uv;
layout(location = 1) out vec4 tint;
layout(location = 2) flat out vec4 tile;
layout(location = 3) out vec4 effect;

layout(std140, binding = 0) uniform Scene {
    mat4 transform;
    float opacity;
};

void main() {
    gl_Position = transform * vec4(positionUV.xy, 0.0, 1.0);
    uv = positionUV.zw;
    tint = vertexTint * opacity;
    tile = vertexTile;
    effect = vertexEffect;
}
