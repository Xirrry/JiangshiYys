import {ref} from 'vue'
export const historyRows=ref([])
let request=null,last=0,cached
export async function windowSample(){
 if(request)return request
 if(cached&&Date.now()-last<1450)return Promise.resolve(cached)
 request=window.pywebview.api.usage_metrics('windows').then(reply=>{
   if(reply.ok){
     const rows=reply.data.rows
     const total=k=>rows.length&&rows.every(r=>r[k]!=null)?rows.reduce((n,r)=>n+r[k],0):null
     const now=Date.now()
     if(now-last>6000)historyRows.value=[]
     historyRows.value=[...historyRows.value.filter(x=>now-x.time<=60000),{time:now,cpu:total('cpu'),memory:total('memory')}]
     last=now;cached=reply
   }
   return reply
 }).finally(()=>request=null)
 return request
}
