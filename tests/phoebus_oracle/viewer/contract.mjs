// What the viewer runtime's own code loads and opens for a converted screen under the
// macros a caller hands it: the counterpart of test_contract.py.
//
// Usage: node --import ./register.mjs contract.mjs <runtime-checkout> <jobs.json>
//
// <jobs.json> is a list of {out, dir, screen, macros}. For each job the screen is
// expanded with `expandScreen` (every embedded display the runtime asks for is recorded
// in `loaded`), and every open_display action of the top screen is run through
// `dispatchActions`. Its `resolveManifest` looks the name up in the screens under `dir`
// as the viewer app's action host does (the name, then the name beside the top screen,
// each with `.` and `..` folded); `asked` records the names, `urls` what the action
// navigated to or opened, `errors` what it showed.
import { readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { join, normalize, relative } from 'node:path';
import { pathToFileURL } from 'node:url';

const [runtime, jobsFile] = process.argv.slice(2);
const src = join(runtime, 'packages', 'runtime', 'src');
const load = (path) => import(pathToFileURL(join(src, path)).href);
const { expandScreen } = await load('render/collectPVs.ts');
const { topScreenMacros } = await load('macros.ts');
const { dispatchActions } = await load('actions/dispatch.ts');

function screens(dir, root = dir, out = []) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) screens(path, root, out);
    else if (name.endsWith('.screen.json')) out.push(relative(root, path).split('\\').join('/'));
  }
  return out;
}

// The viewer app's `normalizePath` (apps/viewer/src/actionHost.ts).
function normalizePath(path) {
  const out = [];
  for (const segment of path.split('/')) {
    if (segment === '' || segment === '.') continue;
    if (segment === '..' && out.length > 0 && out[out.length - 1] !== '..') out.pop();
    else out.push(segment);
  }
  return out.join('/');
}

const jobs = JSON.parse(readFileSync(jobsFile, 'utf8'));
for (const job of jobs) {
  const out = { loaded: [], asked: [], urls: [], errors: [] };
  try {
    const top = JSON.parse(readFileSync(join(job.dir, job.screen), 'utf8'));
    const known = screens(job.dir);
    const macros = topScreenMacros(top, job.macros ?? {}, 'WD1');
    const resolveScreen = async (ref) => {
      out.loaded.push(ref);
      return JSON.parse(readFileSync(normalize(join(job.dir, ref.replace(/^\//, ''))), 'utf8'));
    };
    const { nodes } = await expandScreen(top, {
      macros: job.macros ?? {},
      resolveScreen,
      screenPath: job.screen,
      displayId: 'WD1',
    });
    const directory = job.screen.includes('/') ? job.screen.slice(0, job.screen.lastIndexOf('/') + 1) : '';
    const ctx = {
      macros,
      pvService: { put: () => undefined },
      resolveManifest: (file) => {
        out.asked.push(file);
        for (const candidate of [normalizePath(file), normalizePath(directory + file)]) {
          if (known.includes(candidate)) return `/s/contract/${candidate}`;
        }
        return null;
      },
      navigate: (url) => out.urls.push(url),
      openWindow: (url) => out.urls.push(url),
      close: () => undefined,
      showError: (message) => out.errors.push(message),
    };
    for (const node of nodes) {
      if (node.instance !== '' || !Array.isArray(node.props.actions)) continue;
      const opens = node.props.actions.filter((action) => action?.type === 'open_display');
      for (const action of opens) await dispatchActions([action], ctx);
    }
  } catch (error) {
    out.error = String(error?.stack ?? error);
  }
  writeFileSync(job.out, JSON.stringify(out, null, 1));
}
