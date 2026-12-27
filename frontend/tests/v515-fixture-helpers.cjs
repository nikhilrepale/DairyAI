// Helpers for legacy unit tests that intentionally evaluate small source slices
// outside the complete application. Exercise the real pure validation policy.
const pricing=require('../ecosystem/offline-pricing.js');
function attachQuality(context){
 context.v515QualityIssues=(args,basis)=>pricing.qualityIssues(null,args,basis);
 context.v515Guard=(args,basis)=>{const issues=context.v515QualityIssues(args,basis);if(Object.keys(issues).length)throw Error(pricing.qualityMessage(issues,true));};
 return context;
}
module.exports={attachQuality};
