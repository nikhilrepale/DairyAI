const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const read=file=>fs.readFileSync(path.join(__dirname,'..',file),'utf8');

test('shared register enters one quality digit as a whole value and two as a decimal',()=>{
 const window={};
 vm.runInNewContext(read('ecosystem/register-v486.js'),{window});
 const digits=window.DairyAIRegister486.qualityDigits;
 assert.equal(digits('3'),'3.0');
 assert.equal(digits('35'),'3.5');
 assert.equal(digits('8'),'8.0');
 assert.equal(digits('85'),'8.5');
 assert.equal(digits('105'),'10.5');
 assert.equal(digits('355',2),'3.55');
});

test('native keyboard fallback reveals hidden inputs, restores chrome and ignores custom keypad',()=>{
 const viewportEvents={},windowEvents={},docEvents={};
 const classes=new Set(),properties=new Map(),callbacks=[];
 let scrolls=0,custom=false,coarse=true;
 const input={matches:()=>!custom,getBoundingClientRect:()=>({top:510,bottom:552}),scrollIntoView(){scrolls++;}};
 const document={
  documentElement:{clientHeight:800,classList:{toggle:(key,enabled)=>enabled?classes.add(key):classes.delete(key)},style:{setProperty:(k,v)=>properties.set(k,v),removeProperty:k=>properties.delete(k)}},
  activeElement:input,querySelectorAll:()=>[],
  addEventListener:(event,fn)=>{(docEvents[event]??=[]).push(fn);}
 };
 const vv={height:800,offsetTop:0,scale:1,addEventListener:(event,fn)=>viewportEvents[event]=fn};
 const window={document,visualViewport:vv,innerWidth:390,matchMedia:()=>({matches:coarse}),requestAnimationFrame:fn=>callbacks.push(fn),addEventListener:(event,fn)=>windowEvents[event]=fn};
 vm.runInNewContext(read('ecosystem/milk-decimal.js'),{window,document});
 const resize=h=>{vv.height=h;viewportEvents.resize();while(callbacks.length)callbacks.shift()();};
 resize(450);
 assert(classes.has('dai-native-keyboard'));
 assert.equal(properties.get('--dai-keyboard-visible'),'450px');
 assert.equal(properties.get('--dai-keyboard-occlusion'),'350px');
 assert.equal(scrolls,1);
 resize(800);
 assert(!classes.has('dai-native-keyboard'));
 assert(!properties.has('--dai-keyboard-visible'));
 custom=true;resize(450);assert(!classes.has('dai-native-keyboard'));assert.equal(scrolls,1);
 custom=false;coarse=false;resize(440);assert(!classes.has('dai-native-keyboard'));assert.equal(scrolls,1);
});
