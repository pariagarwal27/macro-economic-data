import correctionText from '../../nfp_model/results/runtime-text/full_direction_corrections.json';
import adpText from '../../nfp_model/results/runtime-text/adp_breadth_override.json';
import baseText from '../../nfp_model/results/runtime-text/base-runtime.json';
import numericText from '../../nfp_model/results/runtime-text/nfp-numeric-runtime.json';
import type correctionShape from '../../nfp_model/results/full_direction_corrections.json';
import type adpShape from '../../nfp_model/results/adp_breadth_override.json';
import type baseShape from '../../nfp_model/results/unified_main_nfp/runtime.json';
import type numericShape from '../../nfp_model/results/nfp-numeric-runtime.json';

// JSON.parse preserves the source decimal-to-binary conversion in both Node and
// browser bundles; generated numeric literals may be rounded by the bundler.
export const frozenCorrections=JSON.parse(correctionText.json) as typeof correctionShape;
export const frozenAdp=JSON.parse(adpText.json) as typeof adpShape;
export const baseRuntime=JSON.parse(baseText.json) as typeof baseShape;
export const numericRuntime=JSON.parse(numericText.json) as typeof numericShape;
