// Expands converted screens with the viewer runtime's own code and writes, per screen,
// what each node resolves to: the counterpart of oracle/PhoebusOracle.java.
//
// Usage: node --import ./register.mjs expand.mjs <runtime-checkout> <jobs.json>
//
// <jobs.json> is a list of {out, dir, screen, macros}: `screen` is the top screen's
// path under `dir`, `macros` what the viewer is opened with. A node is reported when
// it has a `hoverLabel` (a converted tooltip), or is a placeholder that kept a tooltip: that is the key the comparison matches
// on. `chain` names the embedded screens (by their embed node's hoverLabel) and the
// screens opened by an action (`<hoverLabel>#open<n>`) a node sits in. `present`
// lists, per chain, every hoverLabel the screen holds, mounted or not.
import { readFileSync, writeFileSync } from 'node:fs';
import { join, normalize } from 'node:path';
import { pathToFileURL } from 'node:url';

const [runtime, jobsFile] = process.argv.slice(2);
const src = join(runtime, 'packages', 'runtime', 'src');
const load = (path) => import(pathToFileURL(join(src, path)).href);
const { expandScreen, nodeChannels } = await load('render/collectPVs.ts');
const { topScreenMacros } = await load('macros.ts');
const { openDisplayTarget } = await load('actions/dispatch.ts');

// A placeholder (`unknown-widget`) keeps the source's tooltip among its original props.
function keyOf(props) {
  const label = props?.hoverLabel ?? props?.originalProps?.tooltip;
  return typeof label === 'string' && label !== '' ? label : null;
}

function findNode(node, id) {
  if (node.id === id) return node;
  for (const child of node.children ?? []) {
    const found = findNode(child, id);
    if (found) return found;
  }
  return null;
}

function allKeys(node, out) {
  const key = keyOf(node.props);
  if (key !== null) out.push(key);
  for (const child of node.children ?? []) allKeys(child, out);
  return out;
}

async function expand(job, top, screenPath, macros, displayId, chain0, out) {
  const docs = new Map();
  const resolveScreen = async (ref) => {
    const doc = JSON.parse(readFileSync(normalize(join(job.dir, ref.replace(/^\//, ''))), 'utf8'));
    docs.set(ref, doc);
    return doc;
  };
  docs.set(screenPath, top);
  const { nodes } = await expandScreen(top, { macros, resolveScreen, screenPath, displayId });
  const byInstance = new Map();
  for (const node of nodes) {
    if (!byInstance.has(node.instance)) byInstance.set(node.instance, new Map());
    byInstance.get(node.instance).set(node.nodeId, node);
  }
  const chains = new Map([['', chain0]]);
  const chainOf = (instance) => {
    if (chains.has(instance)) return chains.get(instance);
    const cut = instance.lastIndexOf('/');
    const parent = instance.slice(0, cut);
    const nodeId = instance.slice(instance.indexOf(':', cut) + 1);
    const embed = byInstance.get(parent)?.get(nodeId);
    const chain = [...chainOf(parent), keyOf(embed?.props) ?? `?${nodeId}`];
    chains.set(instance, chain);
    return chain;
  };
  for (const node of nodes) {
    const chain = chainOf(node.instance);
    const name = JSON.stringify(chain);
    if (!(name in out.present)) out.present[name] = allKeys(docs.get(node.screenRef)?.root ?? {}, []);
    const key = keyOf(node.props);
    if (key === null) continue;
    const text = typeof node.props.text === 'string' ? node.props.text : node.props.label;
    out.records.push({
      chain,
      key,
      type: node.type,
      pvs: [...new Set(nodeChannels(node.type, node.props))],
      text: typeof text === 'string' ? text : null,
      enabled: node.props.enabled !== false,
      font_size: typeof node.props.fontSize === 'number' ? node.props.fontSize : null,
      geometry: findNode(docs.get(node.screenRef)?.root ?? {}, node.nodeId)?.geometry ?? null,
    });
  }
  return nodes;
}

const jobs = JSON.parse(readFileSync(jobsFile, 'utf8'));
for (const job of jobs) {
  const out = { records: [], present: {} };
  try {
    const top = JSON.parse(readFileSync(join(job.dir, job.screen), 'utf8'));
    const macros = topScreenMacros(top, job.macros ?? {}, 'WD1');
    const nodes = await expand(job, top, job.screen, job.macros ?? {}, 'WD1', [], out);
    // The screens the top screen's open_display actions open, as the action opens them.
    let opened = 1;
    for (const node of nodes) {
      const key = keyOf(node.props);
      if (node.instance !== '' || key === null || !Array.isArray(node.props.actions)) continue;
      let index = 0;
      for (const action of node.props.actions) {
        if (action?.type !== 'open_display') continue;
        index += 1;
        const target = openDisplayTarget(action, macros);
        let doc;
        try {
          doc = JSON.parse(readFileSync(normalize(join(job.dir, target.file.replace(/^\//, ''))), 'utf8'));
        } catch {
          continue;
        }
        opened += 1;
        await expand(job, doc, target.file, target.macros, `WD${opened}`, [`${key}#open${index}`], out);
      }
    }
  } catch (error) {
    out.error = String(error?.stack ?? error);
  }
  writeFileSync(job.out, JSON.stringify(out, null, 1));
}
