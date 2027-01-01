const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict')
const html=fs.readFileSync(__dirname+'/index.html','utf8'),source=html.split('<script>')[1].split('</script>')[0]
assert.doesNotMatch(source,/fetch|XMLHttpRequest|navigator|localStorage|WebSocket|sendBeacon|document.cookie|sessionStorage/)
let focus
const nodes=Object.fromEntries([...html.matchAll(/ id="([a-z]+)"/g)].map(([,id])=>[id,{selectedIndex:0,setAttribute(k,v){this[k]=v},focus(){focus=id}}]))
vm.runInNewContext(source,{document:{getElementById:id=>nodes[id]}},{timeout:1000})
const n=nodes
for(let prior=0;prior<3;prior++)for(let i=0;i<3;i++)for(let j of [0,1]){
 n.topic.selectedIndex=prior;n.topic.onchange();n.first.onclick()
 n.topic.selectedIndex=i;n.topic.onchange()
 assert.equal(n.answer.textContent,'')
 assert.ok(n.app.textContent.startsWith(['Voice notes','Scanner','Weather'][i]))
 const b=[n.first,n.second]
 b[j].onclick();b[j].onclick()
 assert.equal(n.answer.textContent.startsWith('Good choice.'),j===[1,0,1][i])
 assert.equal(b[j]['aria-pressed'],'true');assert.equal(b[1-j]['aria-pressed'],'false')
 b[1-j].onclick();assert.equal(n.answer.textContent.startsWith('Good choice.'),j!==[1,0,1][i])
 n.reset.onclick();assert.equal(n.topic.selectedIndex,0);assert.equal(focus,'topic');assert.equal(n.answer.textContent,'')
}
console.log('18 case transitions, answers, retries, pressed states and reset passed')
