set -eu
export PATH=/usr/bin:/bin
cd /work/projects/monaco
NODE=/work/projects/node-source/node-v26.15.1/out/Release/node
test -x "$NODE"
echo 'd3e0b225932a8520df5c6da90d74725fc1e2e2e6484f1359c447dd362425fb02  dependencies.tar.gz' | sha256sum -c - >/dev/null
if [ ! -f .installed ]; then
  tar -xzf dependencies.tar.gz --no-same-owner >extract.log 2>&1 || { tail -c 900 extract.log >&2; exit 1; }
  touch .installed
fi
cat >client.js <<'JS'
import * as monaco from 'monaco-editor/esm/vs/editor/editor.main.js';
self.MonacoEnvironment = {getWorker(_, label) {
  return new Worker((label==='typescript'||label==='javascript')?'ts.worker.js':'editor.worker.js');
}};
monaco.editor.create(document.querySelector('main'), {
  language:'typescript', value:'const answer: number = 42;', theme:'vs-dark',automaticLayout:true
});
JS
cat >build.cjs <<'JS'
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
assert.equal(process.version,'v26.15.1');
assert(fs.realpathSync(process.execPath)===fs.realpathSync(process.argv[2]));
const hash=p=>crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const webpack=require('webpack'), TerserPlugin=require('terser-webpack-plugin');
const config={
 mode:'production',cache:false,devtool:false,target:'web',
 entry:{app:'./client.js','editor.worker':'monaco-editor/esm/vs/editor/editor.worker.js','ts.worker':'monaco-editor/esm/vs/language/typescript/ts.worker.js'},
 output:{path:path.resolve('dist'),filename:'[name].js',clean:true},
 module:{rules:[{test:/\.css$/,use:['style-loader','css-loader']},{test:/\.ttf$/,type:'asset/resource'}]},
 optimization:{minimize:true,minimizer:[new TerserPlugin({parallel:false})]},performance:false
};
webpack(config,(err,stats)=>{
 if(err)throw err;
 if(stats.hasErrors())throw Error(stats.toString({all:false,errors:true}).slice(0,1000));
 const info=stats.toJson({all:false,assets:true,modules:true,nestedModules:true,warnings:true});
 const files=fs.readdirSync('dist'),sizes={};
 for(const f of ['app.js','editor.worker.js','ts.worker.js']){
   const p='dist/'+f;sizes[f]=fs.statSync(p).size;assert(sizes[f]>50000);new (require('node:vm').Script)(fs.readFileSync(p,'utf8'));
 }
 fs.writeFileSync('dist/index.html','<!doctype html><meta charset="utf-8"><main style="height:95vh"></main><script src="app.js"></script>');
 console.error(JSON.stringify({version:process.version,binary:process.execPath,sha256:hash(process.execPath),webpack:webpack.version,monaco:require('./node_modules/monaco-editor/package.json').version,ms:stats.endTime-stats.startTime,modules:stats.compilation.modules.size,assets:files.length,sizes,warnings:stats.compilation.warnings.length,maxRSSKiB:process.resourceUsage().maxRSS,appHash:hash('dist/app.js')}));
 console.log('webpack=ok');
});
JS
exec "$NODE" --max-old-space-size=2304 build.cjs "$NODE"
