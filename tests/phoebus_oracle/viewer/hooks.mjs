// Module hooks for running the viewer runtime's TypeScript sources under node.
// A relative `./x.js` import resolves to `./x.ts(x)` beside it, as the bundler does. The
// two workspace packages the expansion code imports resolve to the real ones when the
// runtime checkout has its dependencies installed, else to stubs/ (the values it uses).
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const STUBS = {
  '@slaclab/canopy-screen-ir': 'screen-ir.mjs',
  '@slaclab/canopy-screen-widgets': 'screen-widgets.mjs',
};

export async function resolve(spec, ctx, next) {
  if (spec.startsWith('.') && spec.endsWith('.js') && ctx.parentURL?.startsWith('file:')) {
    for (const ext of ['.ts', '.tsx']) {
      const url = new URL(spec.slice(0, -3) + ext, ctx.parentURL);
      if (existsSync(fileURLToPath(url))) return { url: url.href, shortCircuit: true };
    }
  }
  if (spec in STUBS) {
    try {
      return await next(spec, ctx);
    } catch {
      return { url: new URL(`./stubs/${STUBS[spec]}`, import.meta.url).href, shortCircuit: true };
    }
  }
  return next(spec, ctx);
}
