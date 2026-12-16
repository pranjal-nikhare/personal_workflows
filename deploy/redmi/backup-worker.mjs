export default {async fetch(request,env){
 const deny=()=>new Response(null,{status:403});
 if(request.method!=="PUT" || new URL(request.url).pathname!=="/mi_attendance") return deny();
 const enc=new TextEncoder(), a=enc.encode(request.headers.get("Authorization")||""),b=enc.encode("Bearer "+await env.KEY.get());
 if(a.length!==b.length||!crypto.subtle.timingSafeEqual(a,b)) return deny();
 const hash=request.headers.get("X-Sha256");
 if(!/^[a-f0-9]{64}$/.test(hash)||!request.body)return deny();
 const name="mi_attendance/"+new Date().toISOString().replaceAll(":","-")+"-"+crypto.randomUUID()+".dump";
 const obj=await env.DB.put(name,request.body,{sha256:hash,onlyIf:{etagDoesNotMatch:"*"}});
 if(!obj)return deny();
 return Response.json({name,size:obj.size,sha256:obj.checksums.toJSON().sha256})
}}
