/**
 * React Bits Orb 背景（与 @react-bits/Orb-JS-CSS 同源着色器），vanilla + ogl。
 * 见：https://github.com/DavidHDev/react-bits/blob/main/src/content/Backgrounds/Orb/Orb.jsx
 */
import { Mesh, Program, Renderer, Triangle, Vec3 } from 'https://cdn.jsdelivr.net/npm/ogl@1.0.0/+esm';

const VERT = /* glsl */ `
  precision highp float;
  attribute vec2 position;
  attribute vec2 uv;
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4(position, 0.0, 1.0);
  }
`;

const FRAG = /* glsl */ `
  precision highp float;

  uniform float iTime;
  uniform vec3 iResolution;
  uniform float hue;
  uniform float hover;
  uniform float rot;
  uniform float hoverIntensity;
  uniform vec3 backgroundColor;
  varying vec2 vUv;

  vec3 rgb2yiq(vec3 c) {
    float y = dot(c, vec3(0.299, 0.587, 0.114));
    float i = dot(c, vec3(0.596, -0.274, -0.322));
    float q = dot(c, vec3(0.211, -0.523, 0.312));
    return vec3(y, i, q);
  }

  vec3 yiq2rgb(vec3 c) {
    float r = c.x + 0.956 * c.y + 0.621 * c.z;
    float g = c.x - 0.272 * c.y - 0.647 * c.z;
    float b = c.x - 1.106 * c.y + 1.703 * c.z;
    return vec3(r, g, b);
  }

  vec3 adjustHue(vec3 color, float hueDeg) {
    float hueRad = hueDeg * 3.14159265 / 180.0;
    vec3 yiq = rgb2yiq(color);
    float cosA = cos(hueRad);
    float sinA = sin(hueRad);
    float i = yiq.y * cosA - yiq.z * sinA;
    float q = yiq.y * sinA + yiq.z * cosA;
    yiq.y = i;
    yiq.z = q;
    return yiq2rgb(yiq);
  }

  vec3 hash33(vec3 p3) {
    p3 = fract(p3 * vec3(0.1031, 0.11369, 0.13787));
    p3 += dot(p3, p3.yxz + 19.19);
    return -1.0 + 2.0 * fract(vec3(
      p3.x + p3.y,
      p3.x + p3.z,
      p3.y + p3.z
    ) * p3.zyx);
  }

  float snoise3(vec3 p) {
    const float K1 = 0.333333333;
    const float K2 = 0.166666667;
    vec3 i = floor(p + (p.x + p.y + p.z) * K1);
    vec3 d0 = p - (i - (i.x + i.y + i.z) * K2);
    vec3 e = step(vec3(0.0), d0 - d0.yzx);
    vec3 i1 = e * (1.0 - e.zxy);
    vec3 i2 = 1.0 - e.zxy * (1.0 - e);
    vec3 d1 = d0 - (i1 - K2);
    vec3 d2 = d0 - (i2 - K1);
    vec3 d3 = d0 - 0.5;
    vec4 h = max(0.6 - vec4(
      dot(d0, d0),
      dot(d1, d1),
      dot(d2, d2),
      dot(d3, d3)
    ), 0.0);
    vec4 n = h * h * h * h * vec4(
      dot(d0, hash33(i)),
      dot(d1, hash33(i + i1)),
      dot(d2, hash33(i + i2)),
      dot(d3, hash33(i + 1.0))
    );
    return dot(vec4(31.316), n);
  }

  vec4 extractAlpha(vec3 colorIn) {
    float a = max(max(colorIn.r, colorIn.g), colorIn.b);
    return vec4(colorIn.rgb / (a + 1e-5), a);
  }

  const vec3 baseColor1 = vec3(0.611765, 0.262745, 0.996078);
  const vec3 baseColor2 = vec3(0.298039, 0.760784, 0.913725);
  const vec3 baseColor3 = vec3(0.062745, 0.078431, 0.600000);
  const float innerRadius = 0.54;
  const float noiseScale = 0.65;

  float light1(float intensity, float attenuation, float dist) {
    return intensity / (1.0 + dist * attenuation);
  }
  float light2(float intensity, float attenuation, float dist) {
    return intensity / (1.0 + dist * dist * attenuation);
  }

  float gaussRing(float len, float center, float width) {
    float x = (len - center) / max(width, 1e-4);
    return exp(-x * x);
  }

  vec4 draw(vec2 uv) {
    vec3 color1 = adjustHue(baseColor1, hue);
    vec3 color2 = adjustHue(baseColor2, hue);
    vec3 color3 = adjustHue(baseColor3, hue);

    float ang = atan(uv.y, uv.x);
    float len = length(uv);
    float invLen = len > 0.0 ? 1.0 / len : 0.0;

    float bgLuminance = dot(backgroundColor, vec3(0.299, 0.587, 0.114));

    float n0 = snoise3(vec3(uv * noiseScale, iTime * 0.5)) * 0.5 + 0.5;
    float r0 = mix(mix(innerRadius, 1.0, 0.4), mix(innerRadius, 1.0, 0.6), n0);
    float d0 = distance(uv, (r0 * invLen) * uv);
    float v0 = light1(1.0, 18.0, d0);

    v0 *= smoothstep(r0 * 1.04, r0 * 0.94, len);
    float innerFade = smoothstep(r0 * 0.78, r0 * 0.91, len);
    v0 *= mix(innerFade, 1.0, bgLuminance * 0.7);
    float cl = cos(ang + iTime * 2.0) * 0.5 + 0.5;

    float a = iTime * -1.0;
    vec2 pos = vec2(cos(a), sin(a)) * r0;
    float d = distance(uv, pos);
    float v1 = light2(1.5, 5.0, d);
    v1 *= light1(1.0, 50.0, d0);

    float v2 = smoothstep(1.0, mix(innerRadius, 1.0, n0 * 0.5), len);
    float v3 = smoothstep(innerRadius, mix(innerRadius, 1.0, 0.5), len);

    vec3 colBase = mix(color1, color2, cl);
    float fadeAmount = mix(1.0, 0.1, bgLuminance);

    vec3 darkCol = mix(color3, colBase, v0);
    darkCol = (darkCol + v1) * v2 * v3;
    darkCol = clamp(darkCol, 0.0, 1.0);

    vec3 lightCol = (colBase + v1) * mix(1.0, v2 * v3, fadeAmount);
    lightCol = mix(backgroundColor, lightCol, v0);
    lightCol = clamp(lightCol, 0.0, 1.0);

    vec3 finalCol = mix(darkCol, lightCol, bgLuminance);

    float edgeJitter = n0 * 0.008;
    float voidInner = r0 * (0.855 + edgeJitter);
    float voidOuter = r0 * (0.888 + edgeJitter * 0.35);
    float voidCore = 1.0 - smoothstep(voidInner, voidOuter, len);
    finalCol *= mix(1.0, 0.08, voidCore);

    float horizonEdge = smoothstep(r0 * 0.968, r0 * 0.993, len)
      * (1.0 - smoothstep(r0 * 1.002, r0 * 1.06, len));
    vec3 accretionRim = vec3(0.28, 0.72, 1.0) * horizonEdge * 2.85;
    finalCol += accretionRim;

    float breathe = 0.5 + 0.5 * sin(iTime * 1.12);
    float breathe2 = 0.5 + 0.5 * sin(iTime * 0.95 + 2.1);
    float ringR1 = mix(0.62, 0.84, breathe);
    float ringR2 = mix(0.58, 0.80, breathe2);
    float w = 0.015;
    float g1 = gaussRing(len, ringR1, w);
    float g2 = gaussRing(len, ringR2, w * 1.2) * 0.48;
    float g3 = gaussRing(len, ringR1 + 0.068, w * 1.25) * 0.32;

    float sweep = fract(iTime * 0.48);
    float sweepEase = sweep * sweep * (3.0 - 2.0 * sweep);
    float sweepR = mix(0.88, 0.54, sweepEase);
    float gSweep = gaussRing(len, sweepR, 0.011);

    vec3 outerBlue = vec3(0.06, 0.42, 1.0) * (g1 + g2 + g3 + gSweep * 1.15);
    float outerMask = smoothstep(0.42, 0.98, len);
    float angPulse = 0.5 + 0.5 * sin(ang * 4.0 + iTime * 1.65);
    finalCol += outerBlue * outerMask * (0.9 + angPulse * 0.4);

    finalCol = clamp(finalCol, 0.0, 1.0);
    return extractAlpha(finalCol);
  }

  vec4 mainImage(vec2 fragCoord) {
    vec2 center = iResolution.xy * 0.5;
    float size = min(iResolution.x, iResolution.y);
    vec2 uv = (fragCoord - center) / size * 2.0;

    float angle = rot;
    float s = sin(angle);
    float c = cos(angle);
    uv = vec2(c * uv.x - s * uv.y, s * uv.x + c * uv.y);

    uv.x += hover * hoverIntensity * 0.1 * sin(uv.y * 10.0 + iTime);
    uv.y += hover * hoverIntensity * 0.1 * sin(uv.x * 10.0 + iTime);

    return draw(uv);
  }

  void main() {
    vec2 fragCoord = vUv * iResolution.xy;
    vec4 col = mainImage(fragCoord);
    gl_FragColor = vec4(col.rgb * col.a, col.a);
  }
`;

function hslToRgb(h, s, l) {
  let r;
  let g;
  let b;
  if (s === 0) {
    r = g = b = l;
  } else {
    const hue2rgb = (p, q, t) => {
      let tt = t;
      if (tt < 0) tt += 1;
      if (tt > 1) tt -= 1;
      if (tt < 1 / 6) return p + (q - p) * 6 * tt;
      if (tt < 1 / 2) return q;
      if (tt < 2 / 3) return p + (q - p) * (2 / 3 - tt) * 6;
      return p;
    };
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
    const p = 2 * l - q;
    r = hue2rgb(p, q, h + 1 / 3);
    g = hue2rgb(p, q, h);
    b = hue2rgb(p, q, h - 1 / 3);
  }
  return new Vec3(r, g, b);
}

function hexToVec3(color) {
  if (color.startsWith('#')) {
    const r = parseInt(color.slice(1, 3), 16) / 255;
    const g = parseInt(color.slice(3, 5), 16) / 255;
    const b = parseInt(color.slice(5, 7), 16) / 255;
    return new Vec3(r, g, b);
  }
  const rgbMatch = color.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
  if (rgbMatch) {
    return new Vec3(
      parseInt(rgbMatch[1], 10) / 255,
      parseInt(rgbMatch[2], 10) / 255,
      parseInt(rgbMatch[3], 10) / 255
    );
  }
  const hslMatch = color.match(/hsla?\((\d+),\s*(\d+)%,\s*(\d+)%/);
  if (hslMatch) {
    const h = parseInt(hslMatch[1], 10) / 360;
    const s = parseInt(hslMatch[2], 10) / 100;
    const l = parseInt(hslMatch[3], 10) / 100;
    return hslToRgb(h, s, l);
  }
  return new Vec3(0, 0, 0);
}

/**
 * @param {HTMLElement} container
 * @param {{ hue?: number, hoverIntensity?: number, rotateOnHover?: boolean, forceHoverState?: boolean, backgroundColor?: string }} opts
 */
export function initOrbBackground(container, opts) {
  const hue = opts.hue != null ? opts.hue : 0;
  const hoverIntensity = opts.hoverIntensity != null ? opts.hoverIntensity : 0.2;
  const rotateOnHover = opts.rotateOnHover !== false;
  const forceHoverState = !!opts.forceHoverState;
  const backgroundColor = opts.backgroundColor || '#000000';

  let renderer;
  try {
    renderer = new Renderer({ alpha: true, premultipliedAlpha: false });
  } catch (e) {
    console.warn('Orb background: WebGL unavailable', e);
    return function noop() {};
  }
  const gl = renderer.gl;
  gl.clearColor(0, 0, 0, 0);
  container.appendChild(gl.canvas);

  const geometry = new Triangle(gl);
  const program = new Program(gl, {
    vertex: VERT,
    fragment: FRAG,
    uniforms: {
      iTime: { value: 0 },
      iResolution: {
        value: new Vec3(gl.canvas.width, gl.canvas.height, gl.canvas.width / gl.canvas.height)
      },
      hue: { value: hue },
      hover: { value: 0 },
      rot: { value: 0 },
      hoverIntensity: { value: hoverIntensity },
      backgroundColor: { value: hexToVec3(backgroundColor) }
    }
  });

  const mesh = new Mesh(gl, { geometry, program });

  function resize() {
    const dpr = window.devicePixelRatio || 1;
    const width = container.clientWidth;
    const height = container.clientHeight;
    renderer.setSize(width * dpr, height * dpr);
    gl.canvas.style.width = width + 'px';
    gl.canvas.style.height = height + 'px';
    program.uniforms.iResolution.value.set(gl.canvas.width, gl.canvas.height, gl.canvas.width / gl.canvas.height);
  }

  window.addEventListener('resize', resize);
  resize();

  let targetHover = 0;
  let lastTime = 0;
  let currentRot = 0;
  const rotationSpeed = 0.3;

  function handlePointer(e) {
    const rect = container.getBoundingClientRect();
    if (
      e.clientX < rect.left ||
      e.clientX > rect.right ||
      e.clientY < rect.top ||
      e.clientY > rect.bottom
    ) {
      targetHover = 0;
      return;
    }
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    const width = rect.width;
    const height = rect.height;
    const size = Math.min(width, height);
    const centerX = width / 2;
    const centerY = height / 2;
    const uvX = ((x - centerX) / size) * 2.0;
    const uvY = ((y - centerY) / size) * 2.0;
    if (Math.sqrt(uvX * uvX + uvY * uvY) < 0.8) {
      targetHover = 1;
    } else {
      targetHover = 0;
    }
  }

  function clearHover() {
    targetHover = 0;
  }

  window.addEventListener('mousemove', handlePointer);
  document.documentElement.addEventListener('mouseleave', clearHover);
  window.addEventListener('blur', clearHover);

  let rafId;
  const update = (t) => {
    rafId = requestAnimationFrame(update);
    const dt = lastTime ? (t - lastTime) * 0.001 : 0;
    lastTime = t;
    program.uniforms.iTime.value = t * 0.001;
    program.uniforms.hue.value = hue;
    program.uniforms.hoverIntensity.value = hoverIntensity;
    program.uniforms.backgroundColor.value = hexToVec3(backgroundColor);

    const effectiveHover = forceHoverState ? 1 : targetHover;
    program.uniforms.hover.value += (effectiveHover - program.uniforms.hover.value) * 0.1;

    if (rotateOnHover && effectiveHover > 0.5) {
      currentRot += dt * rotationSpeed;
    }
    program.uniforms.rot.value = currentRot;

    renderer.render({ scene: mesh });
  };
  rafId = requestAnimationFrame(update);

  return function destroy() {
    cancelAnimationFrame(rafId);
    window.removeEventListener('resize', resize);
    window.removeEventListener('mousemove', handlePointer);
    document.documentElement.removeEventListener('mouseleave', clearHover);
    window.removeEventListener('blur', clearHover);
    if (gl.canvas.parentNode === container) {
      container.removeChild(gl.canvas);
    }
    try {
      gl.getExtension('WEBGL_lose_context')?.loseContext();
    } catch (e) {
      /* ignore */
    }
  };
}

const el = document.getElementById('orbBackground');
if (el) {
  initOrbBackground(el, {
    hue: 0,
    hoverIntensity: 0.5,
    rotateOnHover: true,
    forceHoverState: false,
    backgroundColor: '#0f0f1a'
  });
}
