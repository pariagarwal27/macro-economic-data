import { createHash } from 'node:crypto';

/** JSON module loaders may reorder object keys; model identity must not depend on them. */
export function nfpArtifactHash(value: unknown): string {
  const normalize=(item:unknown):unknown=> {
    if(Array.isArray(item)) return item.map(normalize);
    if(item!==null&&typeof item==='object') return Object.fromEntries(Object.entries(item)
      .sort(([a],[b])=>a<b?-1:a>b?1:0).map(([key,child])=>[key,normalize(child)]));
    return item;
  };
  return createHash('sha256').update(JSON.stringify(normalize(value))).digest('hex');
}
