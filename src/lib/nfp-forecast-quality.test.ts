import assert from 'node:assert/strict';
import test from 'node:test';
import {assessNfpForecastQuality} from './nfp-forecast-quality';
import {predictNfpNumber} from './nfp-numeric-model';

test('conflicting employment signals qualify a weak classifier without flipping its call',()=>{
 const values={ism_services_employment_latest:48.9,adp_current_surprise:-4,jolts_hires_change:-37,continuing_claims_4week_change:7.5};
 const quality=assessNfpForecastQuality(values,.573,predictNfpNumber(values,92));
 assert.equal(quality.directionCaution,true);assert.equal(quality.signalWarnings.length,4);
 assert.equal(quality.numericPublishable,false);
 assert.equal(assessNfpForecastQuality(values,.8,null).directionCaution,false);
 assert.equal(assessNfpForecastQuality({},.573,null).directionCaution,false);
});
