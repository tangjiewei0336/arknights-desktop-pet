#version 440

layout(location = 0) in vec2 uv;
layout(location = 1) in vec4 tint;
layout(location = 2) flat in vec4 tile;
layout(location = 3) in vec4 effect;
layout(location = 0) out vec4 fragColor;
layout(binding = 1) uniform sampler2D atlas;

vec4 readTile(ivec2 point, ivec2 low, ivec2 high) {
    if (any(lessThan(point, low)) || any(greaterThanEqual(point, high)))
        return vec4(0.0);
    return texelFetch(atlas, point, 0);
}

void main() {
    vec2 sampleUV = uv + (effect.x * effect.x - 0.28) * effect.zw;
    vec2 pixel = sampleUV * vec2(textureSize(atlas, 0)) - vec2(0.5);
    ivec2 point = ivec2(floor(pixel));
    ivec2 low = ivec2(tile.xy);
    ivec2 high = ivec2(tile.zw);
    vec4 color;
    if (all(greaterThanEqual(point, low)) && all(lessThan(point + 1, high))) {
        color = texture(atlas, sampleUV);
    } else {
        // Mesh UVs can enter a trimmed margin. Interpolate with transparent black there.
        vec2 f = fract(pixel);
        vec4 top = mix(readTile(point, low, high), readTile(point + ivec2(1, 0), low, high), f.x);
        vec4 bottom = mix(readTile(point + ivec2(0, 1), low, high), readTile(point + 1, low, high), f.x);
        color = mix(top, bottom, f.y);
    }
    if (effect.y < -0.5)
        color.rgb *= 0.4;
    else if (effect.y > 0.5)
        color.rgb = mix(color.rgb, vec3(color.a), 0.38);
    fragColor = color * tint;
}
