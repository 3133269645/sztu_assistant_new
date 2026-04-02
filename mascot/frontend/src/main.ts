import * as PIXI from 'pixi.js';
import { Live2DModel, config as live2dDisplayConfig } from 'pixi-live2d-display/cubism4';

/**
 * 打包后没有 window.PIXI，库读不到 Ticker，会导致永不调用 model.update → 动作像静态图。
 * 必须在创建模型前注册。
 */
Live2DModel.registerTicker(PIXI.Ticker);

/** 略短于默认叠化时间，减少 idle 切换时两帧叠在一起的「虚影」感 */
live2dDisplayConfig.motionFadingDuration = 380;
live2dDisplayConfig.idleMotionFadingDuration = 720;
live2dDisplayConfig.expressionFadingDuration = 420;

export type MascotLive2DApi = {
  app: PIXI.Application;
  model: Live2DModel;
  canvas: HTMLCanvasElement;
  destroy: () => void;
};

async function mountMascotLive2D(
  container: HTMLElement,
  modelUrl: string,
  opts?: { width?: number; height?: number }
): Promise<MascotLive2DApi> {
  const w = opts?.width ?? 200;
  const h = opts?.height ?? 260;

  const canvas = document.createElement('canvas');
  canvas.className = 'chat-mascot-live2d-canvas';
  container.appendChild(canvas);

  const app = new PIXI.Application({
    view: canvas,
    width: w,
    height: h,
    backgroundAlpha: 0,
    antialias: true,
    resolution: typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1,
    autoDensity: true,
    /** 默认 false 时用独立 Ticker；Live2D 只挂在 Ticker.shared 上，会导致 shared 永不 start、动作不推进 */
    sharedTicker: true,
  });

  const model = await Live2DModel.from(modelUrl, {
    autoInteract: true,
    /** 预加载全部 motion，避免首次播动作时卡顿 */
    motionPreload: 'ALL',
  });

  const motionManager = model.internalModel.motionManager as {
    definitions: Record<string, unknown[] | undefined>;
    groups: { idle: string };
  };
  /** SDK 默认 idle 组名为 "Idle"；Haru 等模型只有 "" 组，不改正则永远不会自动接 idle */
  if (
    motionManager.definitions &&
    Object.prototype.hasOwnProperty.call(motionManager.definitions, '') &&
    Array.isArray(motionManager.definitions[''])
  ) {
    motionManager.groups.idle = '';
  }

  app.stage.addChild(model as unknown as PIXI.DisplayObject);
  model.anchor.set(0.5, 0.5);
  /** 略下移锚点，脚底贴画布底，头部给气泡留空 */
  model.position.set(w / 2, h * 0.535);

  const sw = model.width;
  const sh = model.height;
  const scale = Math.min((w * 0.97) / Math.max(sw, 1), (h * 0.94) / Math.max(sh, 1));
  model.scale.set(scale);

  /** 首帧即播 haru_g_idle（索引 0）；结束后由 motionManager 在 idle 组内随机接下一个 */
  try {
    await model.motion('', 0);
  } catch {
    /* ignore */
  }

  const destroy = () => {
    try {
      model.destroy();
      app.destroy(true, { children: true, texture: true });
    } catch {
      /* ignore */
    }
    canvas.remove();
  };

  return { app, model, canvas, destroy };
}

declare global {
  interface Window {
    mountMascotLive2D: typeof mountMascotLive2D;
  }
}

window.mountMascotLive2D = mountMascotLive2D;
